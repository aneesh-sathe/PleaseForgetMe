from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import BaseMessage, ToolMessage

from pfm.agent.driver import TurnDriver
from pfm.agent.harbor_agent import PfmAgentOptions, build_config
from pfm.agent.policies import SUMMARY_PREFIX, get_policy
from pfm.agent.sandbox import HarborSandbox
from pfm.config import RunConfig
from pfm.fakes import ScriptedChatModel
from pfm.llm import BudgetGuard, MeteredModel, UsageLedger
from pfm.schemas import TurnScript, UserTurn

TOY = Path(__file__).parent / "fixtures" / "tasks" / "toy_textkit"
DONE: dict[str, Any] = {"content": "Done."}


def make_driver(
    local_env, tmp_path: Path, specs: list[dict[str, Any]], arm: str = "full", **cfg_kwargs
) -> tuple[TurnDriver, ScriptedChatModel]:
    cfg = RunConfig(ledger_path=tmp_path / "ledger.jsonl", **cfg_kwargs)
    ledger = UsageLedger(cfg.ledger_path, "run", cfg)
    model = ScriptedChatModel.from_specs(specs)
    metered = MeteredModel(
        model, ledger, BudgetGuard(ledger, cfg.budget_per_run_usd, cfg.budget_total_usd)
    )
    driver = TurnDriver(
        metered=metered,
        backend=HarborSandbox(local_env, cwd=str(local_env.root)),
        policy=get_policy(arm),
        cfg=cfg,
        workdir=str(local_env.root),
    )
    return driver, model


def text(messages: list[BaseMessage]) -> str:
    return "\n".join(str(m.content) for m in messages)


def two_turns() -> TurnScript:
    return TurnScript(
        task_id="t",
        upstream_path="t",
        turns=[UserTurn(id="T1", user="first request"), UserTurn(id="T2", user="second")],
    )


async def test_full_arm_plays_every_turn_without_compaction(local_env, tmp_path: Path) -> None:
    target = str(local_env.root / "core.py")
    write = {"tool_calls": [{"name": "write_file", "args": {"file_path": target, "content": "x"}}]}
    driver, model = make_driver(local_env, tmp_path, [write, DONE, DONE, DONE, DONE, DONE])
    record = await driver.run(TurnScript.load(TOY / "script.yaml"))
    assert record.status == "completed"
    assert [t.turn_id for t in record.turns] == ["T1", "T2", "T4", "T5", "T6"]
    assert record.turns[0].model_calls == 2
    assert record.turns[0].tool_calls == 1
    assert record.compactions == []
    assert (local_env.root / "core.py").read_text() == "x"
    assert "Start with slugify" in text(model.prompts[-1])


async def test_summary_arm_compacts_at_markers(local_env, tmp_path: Path) -> None:
    specs = [DONE, DONE, {"content": "SUM-MID"}, DONE, DONE, {"content": "SUM-POST"}, DONE]
    driver, model = make_driver(local_env, tmp_path, specs, arm="summary")
    record = await driver.run(TurnScript.load(TOY / "script.yaml"))
    assert record.status == "completed"
    assert [(c.name, c.after_turn) for c in record.compactions] == [("mid", "T2"), ("post", "T5")]
    last_prompt = text(model.prompts[-1])
    assert "Start with slugify" not in last_prompt
    assert "SUM-MID" not in last_prompt
    assert f"{SUMMARY_PREFIX}\n\nSUM-POST" in last_prompt
    assert "Add pad(text, width)" in last_prompt
    assert record.usage_by_purpose["summarizer"].calls == 2


async def test_turn_cap_ends_turn_without_leaking_text(local_env, tmp_path: Path) -> None:
    call = {"tool_calls": [{"name": "execute", "args": {"command": "true"}}]}
    driver, model = make_driver(local_env, tmp_path, [call, call, DONE], max_model_calls_per_turn=2)
    record = await driver.run(two_turns())
    assert record.status == "completed"
    assert record.turns[0].cap_hit
    assert record.turns[0].model_calls == 2
    assert not record.turns[1].cap_hit
    t2_prompt = model.prompts[-1]
    assert isinstance(t2_prompt[-2], ToolMessage)
    assert "limit" not in text(t2_prompt).lower()


async def test_context_ceiling_stops_run(local_env, tmp_path: Path) -> None:
    script = TurnScript(task_id="t", upstream_path="t", turns=[UserTurn(id="T1", user="x" * 400)])
    driver, _ = make_driver(local_env, tmp_path, [DONE], max_context_tokens=50)
    record = await driver.run(script)
    assert record.status == "context_overflow"
    assert "exceeds ceiling 50" in (record.error or "")


async def test_budget_cap_stops_run(local_env, tmp_path: Path) -> None:
    driver, model = make_driver(local_env, tmp_path, [DONE], budget_per_run_usd=0.0)
    record = await driver.run(two_turns())
    assert record.status == "budget_exceeded"
    assert model.prompts == []


async def test_tool_output_is_truncated(local_env, tmp_path: Path) -> None:
    call = {"tool_calls": [{"name": "execute", "args": {"command": "printf 'a%.0s' {1..500}"}}]}
    driver, model = make_driver(local_env, tmp_path, [call, DONE, DONE], tool_output_cap_tokens=10)
    await driver.run(two_turns())
    tool_msg = next(m for m in model.prompts[1] if isinstance(m, ToolMessage))
    assert str(tool_msg.content).startswith("a" * 40)
    assert "[output truncated:" in str(tool_msg.content)


async def test_unexpected_error_is_recorded(local_env, tmp_path: Path) -> None:
    driver, _ = make_driver(local_env, tmp_path, [DONE])  # second turn exhausts the fake
    record = await driver.run(two_turns())
    assert record.status == "error"
    assert "exhausted" in (record.error or "")
    assert len(record.turns) == 1
    assert record.transcript


def test_build_config_overrides(tmp_path: Path) -> None:
    overrides = tmp_path / "cfg.yaml"
    overrides.write_text("b_sum: 1000\nmax_context_tokens: 100000\n")
    opts = PfmAgentOptions(
        arm="summary", config=str(overrides), provider="A, B", reasoning_effort="low"
    )
    cfg = build_config(opts, "openrouter/vendor/model:free")
    assert cfg.model == "vendor/model:free"
    assert cfg.provider_order == ["A", "B"]
    assert (cfg.reasoning_effort, cfg.b_sum, cfg.max_context_tokens) == ("low", 1000, 100000)


def test_build_config_rejects_unknown_override(tmp_path: Path) -> None:
    overrides = tmp_path / "cfg.yaml"
    overrides.write_text("not_a_knob: 1\n")
    with pytest.raises(ValueError, match="not_a_knob"):
        build_config(PfmAgentOptions(config=str(overrides)), None)
