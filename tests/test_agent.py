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
from pfm.agent.harbor_agent import build_agent, fake_model_key
from pfm.config import RunConfig
from pfm.extract import CacheKey, ExtractionCache
from pfm.llm import UsageLedger
from pfm.schemas import Gold, TurnScript

TOY = Path(__file__).parent / "fixtures" / "tasks" / "toy_textkit"
SUBMIT = "echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT"


def bash(command: str, n: int) -> dict:
    call_id = f"call_{n}"
    args = json.dumps({"command": command})
    tool_call = {"id": call_id, "type": "function", "function": {"name": "bash", "arguments": args}}
    return make_toolcall_output(None, [tool_call], [{"command": command, "tool_call_id": call_id}])


def run(
    local_env,
    tmp_path: Path,
    arm: str,
    outputs: list[dict],
    summaries=None,
    extractions=None,
    gold=None,
) -> tuple[ScriptedUserAgent, dict]:
    cfg = RunConfig(ledger_path=tmp_path / "ledger.jsonl", extract_cache_dir=tmp_path / "cache")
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
            extractions,
            gold,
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


MID_EXTRACTION = {
    "requirements": [
        {"id": "R1", "text": "Raise TypeError on non-str input.", "turn": "T1"},
        {"id": "R2", "text": "Return lowercase output.", "turn": "T1"},
        {"id": "R3", "text": "Warn on empty input.", "turn": "T1"},
    ]
}
POST_EXTRACTION = {
    "requirements": [
        *MID_EXTRACTION["requirements"][:2],
        {"id": "R3", "text": "Warn on empty input.", "turn": "T1", "retracted": True},
        {"id": "R4", "text": "Preserve the input's case.", "turn": "T4", "supersedes": ["R2"]},
    ]
}
EXTRACTIONS = [json.dumps(MID_EXTRACTION), json.dumps(POST_EXTRACTION)]


def test_living_spec_arm_puts_active_requirements_in_the_instance_message(
    local_env, tmp_path: Path
) -> None:
    agent, info = run(
        local_env,
        tmp_path,
        "living_spec",
        submit_each_turn("true"),
        ["SUM-MID", "SUM-POST"],
        list(EXTRACTIONS),
    )
    assert info["exit_status"] == "Submitted"
    instance = agent.messages[1]["content"]
    assert "SUM-POST" in instance
    assert "Please solve this issue" in instance  # stock instructions kept
    block = instance.split("<requirements>\n", 1)[1]
    assert "- [R4] (stated in T4) Preserve the input's case. [replaces R2]" in block
    assert "lowercase" not in block  # superseded: hidden from living_spec
    assert "Warn on empty" not in block  # retracted
    post = state(agent).compactions[1]
    assert post["slot_entries"] == 2
    assert post["slot"] in instance
    # The extraction is cached per point under a fake key, so a real model never reuses it.
    cache = ExtractionCache(tmp_path / "cache")
    key = CacheKey("toy_textkit", "post", 0, fake_model_key(EXTRACTIONS))
    assert cache.get(key) is not None


def test_pin_all_arm_shows_every_requirement_with_status(local_env, tmp_path: Path) -> None:
    agent, _ = run(
        local_env,
        tmp_path,
        "pin_all",
        submit_each_turn("true"),
        ["SUM-MID", "SUM-POST"],
        list(EXTRACTIONS),
    )
    block = agent.messages[1]["content"].split("<requirements>\n", 1)[1]
    assert "Return lowercase output. [SUPERSEDED by R4]" in block
    assert "Warn on empty input. [RETRACTED]" in block


def test_oracle_arm_renders_gold_active_state(local_env, tmp_path: Path) -> None:
    gold = Gold.load(TOY / "gold.yaml")
    agent, info = run(
        local_env, tmp_path, "oracle", submit_each_turn("true"), ["SUM-MID", "SUM-POST"], None, gold
    )
    assert info["exit_status"] == "Submitted"
    block = agent.messages[1]["content"].split("<requirements>\n", 1)[1]
    assert "- [R4] (stated in T4) Helpers preserve the input's case. [replaces R2]" in block
    assert "lowercase" not in block


def test_oracle_arm_without_gold_fails_before_running(local_env, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="oracle arm needs"):
        run(local_env, tmp_path, "oracle", submit_each_turn("true"), ["S1", "S2"])
    assert not (local_env.root / "out.txt").exists()


def test_fake_run_never_falls_back_to_a_real_extractor(local_env, tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="needs 'extractions'"):
        run(local_env, tmp_path, "living_spec", submit_each_turn("true"), ["S1", "S2"])


def inflated(output: dict, prompt_tokens: int = 1_100_000) -> dict:
    """A fake response whose API-reported prompt size is over the 1M ceiling."""
    usage = {"prompt_tokens": prompt_tokens, "completion_tokens": 10, "cost": 0.0}
    return {**output, "extra": {**output["extra"], "response": {"usage": usage}}}


def test_compacting_arm_compacts_once_at_the_ceiling(local_env, tmp_path: Path) -> None:
    outputs = submit_each_turn("echo hi > out.txt")
    outputs[0] = inflated(outputs[0])  # T1's first call reports 1.1M prompt tokens
    agent, info = run(
        local_env, tmp_path, "summary", outputs, ["SUM-EMERGENCY", "SUM-MID", "SUM-POST"]
    )
    assert info["exit_status"] == "Submitted"
    compactions = state(agent).compactions
    assert [(c["name"], c["emergency"]) for c in compactions] == [
        ("emergency@T1", True),
        ("mid", False),
        ("post", False),
    ]
    assert compactions[0]["at_call"] == 1
    assert (local_env.root / "out.txt").read_text() == "hi\n"  # the turn went on after it


def test_full_arm_stops_at_the_ceiling(local_env, tmp_path: Path) -> None:
    outputs = submit_each_turn("true")
    outputs[0] = inflated(outputs[0])
    agent, info = run(local_env, tmp_path, "full", outputs)
    assert info["exit_status"] == "ContextOverflow"
    assert state(agent).compactions == []


def test_emergency_extraction_covers_turns_so_far(local_env, tmp_path: Path) -> None:
    outputs = submit_each_turn("true")
    outputs[0] = inflated(outputs[0])
    t1_only = json.dumps({"requirements": MID_EXTRACTION["requirements"]})
    extractions = [t1_only, *EXTRACTIONS]
    agent, info = run(
        local_env, tmp_path, "living_spec", outputs, ["S0", "S1", "S2"], list(extractions)
    )
    assert info["exit_status"] == "Submitted"
    assert state(agent).compactions[0]["slot_entries"] == 3
    cache = ExtractionCache(tmp_path / "cache")
    key = CacheKey("toy_textkit", "emergency@T1", 0, fake_model_key(extractions))
    assert cache.get(key) is not None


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
@pytest.mark.parametrize("arm", ["summary", "living_spec", "oracle"])
def test_compacting_arm_end_to_end_in_harbor(tmp_path: Path, arm: str) -> None:
    from pfm.cli import harbor_command
    from pfm.convert import convert_task
    from pfm.scoring import score_trial

    built = convert_task(TOY, TOY.parents[1] / "upstream", tmp_path / "build")
    write = f"cat > /app/textkit/core.py <<'EOF'\n{FINAL_CORE}\nEOF"
    fake = {
        "outputs": submit_each_turn(write),
        "summaries": ["SUM-MID", "SUM-POST"],
        "extractions": EXTRACTIONS,
    }
    fake_path = tmp_path / "fake.json"
    fake_path.write_text(json.dumps(fake))
    config = tmp_path / "config.yaml"
    config.write_text(f"extract_cache_dir: {tmp_path / 'cache'}\n")
    cmd = harbor_command(
        built,
        arm=arm,
        jobs_dir=tmp_path / "jobs",
        fake_model_script=fake_path,
        ledger_path=tmp_path / "ledger.jsonl",
        seed=3,
        gold_path=TOY / "gold.yaml" if arm == "oracle" else None,
        config_path=config,
    )
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
    assert proc.returncode == 0, proc.stdout[-3000:] + proc.stderr[-3000:]
    trial = next((tmp_path / "jobs").glob("*/toy_textkit__*"))
    run_rec = json.loads((trial / "agent" / "pfm_run.json").read_text())
    assert run_rec["status"] == "completed", run_rec
    assert run_rec["arm"] == arm
    assert run_rec["config"]["seed"] == 3
    assert [c["name"] for c in run_rec["compactions"]] == ["mid", "post"]
    if arm != "summary":
        assert "preserve the input's case" in run_rec["compactions"][1]["slot"].lower()
    assert (trial / "agent" / "mini_trajectory.json").exists()
    assert (trial / "verifier" / "reward.txt").read_text().strip() == "1"
    outcomes = {e.requirement: e.outcome for e in score_trial(trial, TOY)}
    assert outcomes == {"X1": "followed_new", "R1": "kept", "Z1": "dropped"}


@pytest.mark.docker
@pytest.mark.skipif(not docker_available(), reason="Docker daemon not running")
def test_no_revision_control_end_to_end_in_harbor(tmp_path: Path) -> None:
    from pfm.cli import harbor_command
    from pfm.convert import convert_task
    from pfm.scoring import score_trial

    built = convert_task(TOY, TOY.parents[1] / "upstream", tmp_path / "build", control=True)
    assert built.name == "toy_textkit__control"
    write = f"cat > /app/textkit/core.py <<'EOF'\n{FINAL_CORE}\nEOF"
    fake_path = tmp_path / "fake.json"
    fake_path.write_text(json.dumps({"outputs": submit_each_turn(write)}))
    cmd = harbor_command(
        built,
        arm="full",
        jobs_dir=tmp_path / "jobs",
        fake_model_script=fake_path,
        ledger_path=tmp_path / "ledger.jsonl",
    )
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
    assert proc.returncode == 0, proc.stdout[-3000:] + proc.stderr[-3000:]
    trial = next((tmp_path / "jobs").glob("*/toy_textkit__control__*"))
    run_rec = json.loads((trial / "agent" / "pfm_run.json").read_text())
    assert run_rec["variant"] == "control"
    assert [t["turn_id"] for t in run_rec["turns"]] == ["T1", "T2", "T5", "T6"]  # T4 removed
    events = score_trial(trial, TOY)
    assert {e.variant for e in events} == {"control"}
    assert {e.requirement for e in events} == {"X1", "R1", "Z1"}  # same units as main runs


NET_PROBE = (
    'python -c "import urllib.request as u\n'
    "try:\n    u.urlopen('http://example.com', timeout=10); print('NET_OPEN')\n"
    "except Exception as e:\n    print('NET_BLOCKED', type(e).__name__)\""
)


@pytest.mark.docker
@pytest.mark.skipif(not docker_available(), reason="Docker daemon not running")
def test_agent_has_no_network_but_verifier_does(tmp_path: Path) -> None:
    from pfm.cli import harbor_command
    from pfm.convert import convert_task

    built = convert_task(TOY, TOY.parents[1] / "upstream", tmp_path / "build")
    # The verifier phase records whether it can reach the internet.
    test_sh = built / "tests" / "test.sh"
    probe = (
        'python -c "import urllib.request as u\n'
        "try:\n    u.urlopen('http://example.com', timeout=10); r = 'NET_OPEN'\n"
        "except Exception as e:\n    r = 'NET_BLOCKED ' + type(e).__name__\n"
        "open('/logs/verifier/net.txt', 'w').write(r)\"\n"
    )
    text = test_sh.read_text()
    assert text.rstrip().endswith("exit $rc")
    test_sh.write_text(text.rstrip().removesuffix("exit $rc") + probe + "\nexit $rc\n")
    outputs = submit_each_turn(NET_PROBE)  # T1's first command probes the network
    fake = tmp_path / "fake.json"
    fake.write_text(json.dumps({"outputs": outputs}))
    cmd = harbor_command(
        built,
        arm="full",
        jobs_dir=tmp_path / "jobs",
        fake_model_script=fake,
        ledger_path=tmp_path / "ledger.jsonl",
    )
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
    assert proc.returncode == 0, proc.stdout[-3000:] + proc.stderr[-3000:]
    trial = next((tmp_path / "jobs").glob("*/toy_textkit__*"))
    messages = json.loads((trial / "agent" / "mini_trajectory.json").read_text())["messages"]
    outputs = [m["content"] for m in messages if m.get("role") == "tool"]
    probe_output = next(o for o in outputs if "NET_" in o)  # the probe command's own output
    assert "NET_BLOCKED" in probe_output
    assert "NET_OPEN" not in probe_output
    run_rec = json.loads((trial / "agent" / "pfm_run.json").read_text())
    assert run_rec["agent_network"] == "isolated"
    assert (trial / "verifier" / "net.txt").read_text().startswith("NET_OPEN")
    assert (trial / "verifier" / "reward.txt").read_text().strip() == "0"  # no code was written


@pytest.mark.docker
@pytest.mark.skipif(not docker_available(), reason="Docker daemon not running")
def test_workspace_snapshot_and_scrub_in_harbor(tmp_path: Path) -> None:
    from pfm.cli import harbor_command
    from pfm.convert import convert_task

    built = convert_task(TOY, TOY.parents[1] / "upstream", tmp_path / "build")
    notes = "printf 'rules: lowercase output' > /app/NOTES.md && mkdir -p /app/tests"
    notes += " && printf 'def test_mine():\\n    assert True\\n' > /app/tests/test_mine.py"
    notes += " && printf 'rules' > /tmp/rules_test.py"  # scratch copies are the agent's too
    write = f"cat > /app/textkit/core.py <<'EOF'\n{FINAL_CORE}\nEOF"
    outputs = submit_each_turn(f"{notes} && {write}")
    fake = tmp_path / "fake.json"
    fake.write_text(json.dumps({"outputs": outputs, "summaries": ["S-MID", "S-POST"]}))
    config = tmp_path / "config.yaml"
    config.write_text("scrub_workspace: true\n")
    cmd = harbor_command(
        built,
        arm="summary",
        jobs_dir=tmp_path / "jobs",
        fake_model_script=fake,
        ledger_path=tmp_path / "ledger.jsonl",
        config_path=config,
    )
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=900)
    assert proc.returncode == 0, proc.stdout[-3000:] + proc.stderr[-3000:]
    trial = next((tmp_path / "jobs").glob("*/toy_textkit__*"))
    run_rec = json.loads((trial / "agent" / "pfm_run.json").read_text())
    mid = next(w for w in run_rec["workspace"] if w["name"] == "mid")
    assert "deleted NOTES.md" in mid["scrubbed"]
    assert "deleted tests/test_mine.py" in mid["scrubbed"]
    assert "deleted /tmp/rules_test.py" in mid["scrubbed"]  # #105
    snapshot = (trial / "agent" / mid["snapshot"]).read_text()
    assert "rules: lowercase output" in snapshot  # recorded before cleaning
    assert (trial / "verifier" / "reward.txt").read_text().strip() == "1"  # requested code kept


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
