import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from minisweagent.exceptions import FormatError, LimitsExceeded

from pfm.agent import model as model_mod
from pfm.agent.model import (
    MeteredMiniModel,
    estimate_prompt_tokens,
    extraction_completer,
    summarize,
    usage_from_response,
)
from pfm.config import RunConfig
from pfm.llm import BudgetExceeded, BudgetGuard, UsageLedger


def response(prompt: int = 1000, cached: int = 400, out: int = 50, cost: float | None = 0.01):
    usage: dict[str, Any] = {
        "prompt_tokens": prompt,
        "completion_tokens": out,
        "prompt_tokens_details": {"cached_tokens": cached},
        "completion_tokens_details": {"reasoning_tokens": 7},
    }
    if cost is not None:
        usage["cost"] = cost
    return {"usage": usage, "choices": [{"message": {"content": "SUMMARY " * 50}}]}


class FakeInner:
    def __init__(self, raise_format: bool = False) -> None:
        self.calls = 0
        self.raise_format = raise_format
        self.config = SimpleNamespace(model_name="openrouter/x", model_kwargs={"drop_params": True})

    def query(self, messages: list[dict], **kwargs: Any) -> dict:
        self.calls += 1
        if self.raise_format:
            raise FormatError({"role": "user", "content": "bad", "extra": {"response": response()}})
        return {"role": "assistant", "content": "ok", "extra": {"response": response()}}

    def _prepare_messages_for_api(self, messages: list[dict]) -> list[dict]:
        return [{k: v for k, v in m.items() if k != "extra"} for m in messages]


@pytest.fixture
def cfg(tmp_path: Path) -> RunConfig:
    return RunConfig(ledger_path=tmp_path / "ledger.jsonl", max_context_tokens=10_000)


def metered(cfg: RunConfig, inner: FakeInner, per_run: float = 1.0) -> MeteredMiniModel:
    ledger = UsageLedger(cfg.ledger_path, "run", cfg)
    return MeteredMiniModel(inner, ledger, BudgetGuard(ledger, per_run, 100))


def test_usage_prefers_reported_cost(cfg: RunConfig) -> None:
    usage, source = usage_from_response(response(cost=0.42), cfg)
    assert (usage.cost_usd, source, usage.cached_tokens, usage.reasoning_tokens) == (
        0.42,
        "reported",
        400,
        7,
    )


def test_usage_estimates_cost_from_prices(cfg: RunConfig) -> None:
    usage, source = usage_from_response(response(1_000_000, 600_000, 1_000_000, None), cfg)
    expected = 0.4 * cfg.price_input_per_m + 0.6 * cfg.price_cached_per_m + cfg.price_output_per_m
    assert source == "estimated"
    assert usage.cost_usd == pytest.approx(expected)


def test_estimate_uses_last_reported_usage_plus_new_messages() -> None:
    msgs = [
        {"role": "assistant", "content": "x", "extra": {"response": response(prompt=1000, out=50)}},
        {"role": "tool", "content": "y" * 400},
    ]
    assert estimate_prompt_tokens(msgs) == 1050 + (400 + len('""')) // 4


def test_query_records_usage_and_passes_through(cfg: RunConfig) -> None:
    inner = FakeInner()
    m = metered(cfg, inner)
    out = m.query([{"role": "user", "content": "hi"}])
    assert out["content"] == "ok"
    assert m.ledger.by_purpose["agent"].calls == 1
    assert m.config is inner.config  # stock attributes are delegated


def served_by(model: str) -> FakeInner:
    inner = FakeInner()
    reply = response() | {"model": model, "provider": "DeepSeek"}
    inner.query = lambda messages, **kw: {
        "role": "assistant",
        "content": "ok",
        "extra": {"response": reply},
    }
    return inner


def test_ledger_records_served_model_and_provider(cfg: RunConfig) -> None:
    m = metered(cfg, served_by(cfg.model))
    m.query([{"role": "user", "content": "hi"}])
    line = json.loads(cfg.ledger_path.read_text().splitlines()[-1])
    assert (line["served_model"], line["provider"]) == (cfg.model, "DeepSeek")


def test_reply_from_another_model_stops_run_after_billing(cfg: RunConfig) -> None:
    m = metered(cfg, served_by(cfg.model + "-newer"))
    with pytest.raises(LimitsExceeded) as exc:
        m.query([{"role": "user", "content": "hi"}])
    assert exc.value.messages[0]["extra"]["exit_status"] == "ModelMismatch"
    assert m.ledger.by_purpose["agent"].calls == 1


def test_format_errors_are_still_billed(cfg: RunConfig) -> None:
    m = metered(cfg, FakeInner(raise_format=True))
    with pytest.raises(FormatError):
        m.query([{"role": "user", "content": "hi"}])
    assert m.ledger.by_purpose["agent"].calls == 1


def test_budget_stops_run_with_stock_exit_before_calling(cfg: RunConfig) -> None:
    inner = FakeInner()
    m = metered(cfg, inner, per_run=0.0)
    with pytest.raises(LimitsExceeded) as exc:
        m.query([{"role": "user", "content": "hi"}])
    assert exc.value.messages[0]["extra"]["exit_status"] == "BudgetExceeded"
    assert inner.calls == 0


def test_context_ceiling_stops_run(cfg: RunConfig) -> None:
    m = metered(cfg, FakeInner())
    with pytest.raises(LimitsExceeded) as exc:
        m.query([{"role": "user", "content": "x" * 50_000}])
    assert exc.value.messages[0]["extra"]["exit_status"] == "ContextOverflow"


def test_summarize_uses_same_model_and_is_capped(
    cfg: RunConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: dict[str, Any] = {}

    def fake_completion(**kwargs: Any) -> Any:
        seen.update(kwargs)
        return SimpleNamespace(model_dump=lambda: response())

    monkeypatch.setattr(model_mod.litellm, "completion", fake_completion)
    m = metered(cfg, FakeInner())
    text = summarize(m, [{"role": "user", "content": "hi", "extra": {"x": 1}}], cap_tokens=10)
    assert seen["model"] == "openrouter/x"
    assert seen["tool_choice"] == "none"
    assert seen["drop_params"] is True
    assert seen["messages"][0] == {"role": "user", "content": "hi"}  # stock extra stripped
    assert "under 10 tokens" in seen["messages"][-1]["content"]
    assert text.startswith("SUMMARY")
    assert "[truncated:" in text
    assert m.ledger.by_purpose["summarizer"].calls == 1


def test_extraction_completer_is_metered_and_sees_only_its_prompt(
    cfg: RunConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: dict[str, Any] = {}

    def fake_completion(**kwargs: Any) -> Any:
        seen.update(kwargs)
        return SimpleNamespace(model_dump=lambda: response())

    monkeypatch.setattr(model_mod.litellm, "completion", fake_completion)
    m = metered(cfg, FakeInner())
    prompt = [{"role": "user", "content": "extract"}]
    assert extraction_completer(m)(prompt).startswith("SUMMARY")
    assert seen["messages"] == prompt
    assert "tools" not in seen
    assert seen["drop_params"] is True  # same model kwargs (provider pinning) as agent calls
    assert m.ledger.by_purpose["extractor"].calls == 1


def test_extraction_completer_respects_budget(
    cfg: RunConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(model_mod.litellm, "completion", lambda **_: pytest.fail("called"))
    m = metered(cfg, FakeInner(), per_run=0.0)
    with pytest.raises(BudgetExceeded):
        extraction_completer(m)([{"role": "user", "content": "extract"}])


def test_openrouter_model_sends_effort_where_it_is_not_dropped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from pfm.agent.harbor_agent import build_model, stock_config

    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-test")
    model = build_model(RunConfig(reasoning_effort="high"), stock_config(), None)
    kwargs = model.config.model_kwargs
    assert kwargs["extra_body"]["reasoning"] == {"effort": "high"}
    assert kwargs["extra_body"]["provider"] == {"order": ["DeepSeek"], "allow_fallbacks": False}
    # LiteLLM rejects a top-level reasoning_effort for this model and stock drop_params drops it.
    assert "reasoning_effort" not in kwargs
    assert "sk-test" not in json.dumps(model.config.model_dump(), default=str)
