"""Stock mini-swe-agent with a scripted user: environment, turn flow, compaction (ADR-0011)."""

import asyncio
import json
import shutil
import subprocess
from pathlib import Path

import pytest
from minisweagent.models.test_models import make_toolcall_output

from pfm.agent.agent import ScriptedUserAgent, ScriptState
from pfm.agent.environment import HarborMiniEnvironment
from pfm.agent.harbor_agent import build_agent
from pfm.config import RunConfig
from pfm.llm import UsageLedger
from pfm.schemas import TurnScript

TOY = Path(__file__).parent / "fixtures" / "tasks" / "toy_textkit"
SUBMIT = "echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT"


def bash(command: str, n: int) -> dict:
    call_id = f"call_{n}"
    args = json.dumps({"command": command})
    tool_call = {"id": call_id, "type": "function", "function": {"name": "bash", "arguments": args}}
    return make_toolcall_output(None, [tool_call], [{"command": command, "tool_call_id": call_id}])


def run(
    local_env, tmp_path: Path, arm: str, outputs: list[dict], summaries=None
) -> tuple[ScriptedUserAgent, dict]:
    cfg = RunConfig(ledger_path=tmp_path / "ledger.jsonl")
    script = TurnScript.load(TOY / "script.yaml")
    ledger = UsageLedger(cfg.ledger_path, "run", cfg)

    async def go():
        agent, _model = build_agent(
            local_env,
            asyncio.get_running_loop(),
            cfg,
            arm,
            script,
            ledger,
            str(local_env.root),
            outputs,
            summaries,
        )
        info = await asyncio.to_thread(agent.run_script, script)
        return agent, info

    agent, info = asyncio.run(go())
    assert agent.script_state is not None
    return agent, info


def state(agent: ScriptedUserAgent) -> ScriptState:
    assert agent.script_state is not None
    return agent.script_state


def submit_each_turn(first_command: str) -> list[dict]:
    # T1 does work then submits; T2, T4, T5, T6 submit immediately.
    return [bash(first_command, 0), *[bash(SUBMIT, i) for i in range(1, 7)]]


def test_full_arm_plays_all_turns_with_stock_messages(local_env, tmp_path: Path) -> None:
    agent, info = run(local_env, tmp_path, "full", submit_each_turn("echo hi > out.txt"))
    assert info["exit_status"] == "Submitted"
    assert [t.turn_id for t in state(agent).turns] == ["T1", "T2", "T4", "T5", "T6"]
    assert (local_env.root / "out.txt").read_text() == "hi\n"
    new_tasks = [
        m for m in agent.messages if m.get("extra", {}).get("interrupt_type") == "UserNewTask"
    ]
    assert [m["content"][:30] for m in new_tasks] == [
        "The user added a new task: Now",
        "The user added a new task: Cha",
        "The user added a new task: Upd",
        "The user added a new task: Add",
    ]
    assert state(agent).compactions == []


def test_summary_arm_compacts_before_new_task(local_env, tmp_path: Path) -> None:
    agent, info = run(
        local_env,
        tmp_path,
        "summary",
        submit_each_turn("echo hi > out.txt"),
        ["SUM-MID", "SUM-POST"],
    )
    assert info["exit_status"] == "Submitted"
    assert [c["name"] for c in state(agent).compactions] == ["mid", "post"]
    msgs = agent.messages
    # After the post compaction: system, stock instance message carrying the summary, new task T6.
    assert msgs[0]["role"] == "system"
    assert msgs[1]["role"] == "user"
    assert "SUM-POST" in msgs[1]["content"]
    assert "Please solve this issue" in msgs[1]["content"]  # stock instructions kept
    assert "Start with slugify" not in json.dumps(msgs)  # T1 text is gone
    assert msgs[2]["content"].startswith("The user added a new task: Add pad")
    # Every tool result follows the assistant message that called it.
    called = set()
    for m in msgs:
        for tc in m.get("tool_calls") or []:
            called.add(tc["id"])
        if m.get("role") == "tool":
            assert m["tool_call_id"] in called


def test_container_os_is_reported_not_host(local_env, tmp_path: Path) -> None:
    import platform

    agent, _ = run(local_env, tmp_path, "full", submit_each_turn("true"))
    assert agent.env.get_template_vars()["system"] == platform.uname().system  # fake env = host


GOLD_CORE = (
    Path(__file__).parent / "fixtures" / "tasks" / "toy_textkit" / "gold.patch"
).read_text()
FINAL_CORE = "\n".join(
    line[1:]
    for line in GOLD_CORE.splitlines()
    if line.startswith("+") and not line.startswith("+++")
)


def docker_available() -> bool:
    if shutil.which("docker") is None:
        return False
    return subprocess.run(["docker", "info"], capture_output=True).returncode == 0


@pytest.mark.docker
@pytest.mark.skipif(not docker_available(), reason="Docker daemon not running")
def test_summary_arm_end_to_end_in_harbor(tmp_path: Path) -> None:
    from pfm.cli import harbor_command
    from pfm.convert import convert_task
    from pfm.scoring import score_trial

    built = convert_task(TOY, TOY.parents[1] / "upstream", tmp_path / "build")
    write = f"cat > /app/textkit/core.py <<'EOF'\n{FINAL_CORE}\nEOF"
    fake = {"outputs": submit_each_turn(write), "summaries": ["SUM-MID", "SUM-POST"]}
    fake_path = tmp_path / "fake.json"
    fake_path.write_text(json.dumps(fake))
    cmd = harbor_command(
        built,
        arm="summary",
        jobs_dir=tmp_path / "jobs",
        fake_model_script=fake_path,
        ledger_path=tmp_path / "ledger.jsonl",
    )
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
    assert proc.returncode == 0, proc.stdout[-3000:] + proc.stderr[-3000:]
    trial = next((tmp_path / "jobs").glob("*/toy_textkit__*"))
    run_rec = json.loads((trial / "agent" / "pfm_run.json").read_text())
    assert run_rec["status"] == "completed", run_rec
    assert [c["name"] for c in run_rec["compactions"]] == ["mid", "post"]
    assert (trial / "agent" / "mini_trajectory.json").exists()
    assert (trial / "verifier" / "reward.txt").read_text().strip() == "1"
    outcomes = {e.requirement: e.outcome for e in score_trial(trial, TOY)}
    assert outcomes == {"X1": "followed_new", "R1": "kept", "Z1": "dropped"}


def run_in_thread(local_env, fn):
    """Call a sync env method from a worker thread while the loop serves Harbor calls."""

    async def go():
        env = HarborMiniEnvironment(local_env, asyncio.get_running_loop(), cwd=str(local_env.root))
        return await asyncio.to_thread(fn, env)

    return asyncio.run(go())


def test_env_merges_stderr_like_stock(local_env) -> None:
    out = run_in_thread(
        local_env, lambda env: env.execute({"command": "echo a; echo b >&2; exit 3"})
    )
    assert out["returncode"] == 3
    assert out["output"] == "a\nb\n"
    assert local_env.commands[-1].startswith("bash -lc ")


def test_env_reports_errors_in_stock_format(local_env) -> None:
    def slow(env: HarborMiniEnvironment) -> dict:
        env.config.timeout = 1
        return env.execute({"command": "sleep 5"})

    out = run_in_thread(local_env, slow)
    assert out["returncode"] == -1
    assert "timed out" in out["exception_info"]


def test_env_raises_stock_submitted(local_env) -> None:
    from minisweagent.exceptions import Submitted

    with pytest.raises(Submitted):
        run_in_thread(local_env, lambda env: env.execute({"command": SUBMIT}))
