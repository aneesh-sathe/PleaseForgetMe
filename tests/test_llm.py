import json
from pathlib import Path

import pytest
from langchain.agents import create_agent
from langchain_core.messages import AIMessage, HumanMessage

from pfm.config import RunConfig
from pfm.fakes import ScriptedChatModel
from pfm.llm import (
    BudgetExceeded,
    BudgetGuard,
    MeteredModel,
    MissingApiKey,
    UsageLedger,
    make_chat_model,
    usage_of,
    with_transient_retries,
)


@pytest.fixture
def cfg(tmp_path: Path) -> RunConfig:
    return RunConfig(ledger_path=tmp_path / "ledger.jsonl", budget_per_run_usd=1.0)


def ai(cost: float | None, inp: int = 1_000_000, cached: int = 0, out: int = 0) -> AIMessage:
    msg = AIMessage(
        content="ok",
        usage_metadata={
            "input_tokens": inp,
            "output_tokens": out,
            "total_tokens": inp + out,
            "input_token_details": {"cache_read": cached},
            "output_token_details": {"reasoning": 7},
        },
    )
    if cost is not None:
        msg.response_metadata["cost"] = cost
    return msg


def test_usage_prefers_reported_cost(cfg: RunConfig) -> None:
    usage, source = usage_of(ai(cost=0.42), cfg)
    assert (usage.cost_usd, source) == (0.42, "reported")
    assert usage.reasoning_tokens == 7


def test_usage_estimates_cost_from_prices(cfg: RunConfig) -> None:
    usage, source = usage_of(ai(cost=None, inp=1_000_000, cached=600_000, out=1_000_000), cfg)
    expected = 0.4 * cfg.price_input_per_m + 0.6 * cfg.price_cached_per_m + cfg.price_output_per_m
    assert source == "estimated"
    assert usage.cost_usd == pytest.approx(expected)


def test_ledger_records_and_reads_other_runs(cfg: RunConfig) -> None:
    ledger = UsageLedger(cfg.ledger_path, "run-a", cfg)
    ledger.record(ai(cost=0.25), "agent")
    with cfg.ledger_path.open("a") as fh:  # a parallel trial appends its own line
        fh.write(json.dumps({"run_id": "run-b", "cost_usd": 1.5}) + "\n")
    assert ledger.run_usage.cost_usd == 0.25
    assert ledger.global_cost() == pytest.approx(1.75)
    ledger.record(ai(cost=0.25), "summarizer")
    assert ledger.global_cost() == pytest.approx(2.0)
    assert set(ledger.by_purpose) == {"agent", "summarizer"}
    lines = [json.loads(x) for x in cfg.ledger_path.read_text().splitlines()]
    assert [x["run_id"] for x in lines] == ["run-a", "run-b", "run-a"]


def test_guard_enforces_per_run_cap(cfg: RunConfig) -> None:
    ledger = UsageLedger(cfg.ledger_path, "run-a", cfg)
    guard = BudgetGuard(ledger, per_run_usd=0.5, total_usd=100)
    ledger.record(ai(cost=0.5), "agent")
    with pytest.raises(BudgetExceeded, match="run cost"):
        guard.check()


def test_guard_enforces_global_cap(cfg: RunConfig) -> None:
    cfg.ledger_path.write_text(json.dumps({"run_id": "old", "cost_usd": 150.0}) + "\n")
    guard = BudgetGuard(UsageLedger(cfg.ledger_path, "run-a", cfg), 1.0, 150.0)
    with pytest.raises(BudgetExceeded, match="global cost"):
        guard.check()


async def test_metered_model_blocks_before_calling(cfg: RunConfig) -> None:
    model = ScriptedChatModel(responses=[AIMessage(content="never")])
    ledger = UsageLedger(cfg.ledger_path, "run-a", cfg)
    ledger.record(ai(cost=5.0), "agent")
    metered = MeteredModel(model, ledger, BudgetGuard(ledger, 1.0, 100))
    with pytest.raises(BudgetExceeded):
        await metered.ainvoke([HumanMessage("hi")], "summarizer")
    assert model.prompts == []


async def test_metering_middleware_records_agent_calls(cfg: RunConfig) -> None:
    model = ScriptedChatModel(responses=[AIMessage(content="done")])
    ledger = UsageLedger(cfg.ledger_path, "run-a", cfg)
    metered = MeteredModel(model, ledger, BudgetGuard(ledger, 1.0, 100))
    agent = create_agent(model=model, tools=[], middleware=[metered.middleware()])
    await agent.ainvoke({"messages": [HumanMessage("hello")]})
    assert ledger.by_purpose["agent"].calls == 1


def test_make_chat_model_requires_key(cfg: RunConfig, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    with pytest.raises(MissingApiKey):
        make_chat_model(cfg)


def test_make_chat_model_pins_provider(cfg: RunConfig) -> None:
    model = make_chat_model(cfg, api_key="sk-test")
    assert model.openrouter_provider == {"order": ["DeepSeek"], "allow_fallbacks": False}  # type: ignore[attr-defined]
    assert model.reasoning == {"effort": "medium"}  # type: ignore[attr-defined]
    assert model.request_timeout == cfg.request_timeout_sec * 1000  # type: ignore[attr-defined]


class ProviderOverloadedResponseError(Exception):
    """Same class name as the OpenRouter SDK error; classification is by name."""


class UnauthorizedResponseError(Exception):
    pass


def flaky(fail_times: int, exc: type[Exception]):
    state = {"calls": 0}

    async def call() -> str:
        state["calls"] += 1
        if state["calls"] <= fail_times:
            raise exc("boom")
        return "ok"

    return call, state


async def no_sleep(_: float) -> None:
    return None


async def test_transient_errors_are_retried(cfg: RunConfig) -> None:
    call, state = flaky(2, ProviderOverloadedResponseError)
    retries: list[BaseException] = []
    result = await with_transient_retries(call, cfg, on_retry=retries.append, sleep=no_sleep)
    assert (result, state["calls"], len(retries)) == ("ok", 3, 2)


async def test_fatal_errors_are_not_retried(cfg: RunConfig) -> None:
    call, state = flaky(1, UnauthorizedResponseError)
    with pytest.raises(UnauthorizedResponseError):
        await with_transient_retries(call, cfg, sleep=no_sleep)
    assert state["calls"] == 1


async def test_daily_quota_is_not_retried(cfg: RunConfig) -> None:
    class TooManyRequestsResponseError(Exception):
        pass

    async def call() -> str:
        raise TooManyRequestsResponseError("Rate limit exceeded: free-models-per-day")

    with pytest.raises(TooManyRequestsResponseError):
        await with_transient_retries(call, cfg, sleep=no_sleep)


async def test_retries_are_capped(cfg: RunConfig) -> None:
    cfg.transient_retry_attempts = 3
    delays: list[float] = []

    async def record(d: float) -> None:
        delays.append(d)

    call, state = flaky(10, ProviderOverloadedResponseError)
    with pytest.raises(ProviderOverloadedResponseError):
        await with_transient_retries(call, cfg, sleep=record)
    assert state["calls"] == 3
    assert delays == [2.0, 4.0]


class FlakyChatModel(ScriptedChatModel):
    failures_left: int = 1

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):  # type: ignore[override]
        if self.failures_left > 0:
            self.failures_left -= 1
            raise ProviderOverloadedResponseError("provider_unavailable")
        return super()._generate(messages, stop, run_manager, **kwargs)


async def test_agent_model_calls_retry_transient_errors(cfg: RunConfig) -> None:
    cfg.transient_retry_base_delay_sec = 0.0
    model = FlakyChatModel(responses=[AIMessage(content="done")])
    ledger = UsageLedger(cfg.ledger_path, "run-a", cfg)
    metered = MeteredModel(model, ledger, BudgetGuard(ledger, 1.0, 100))
    agent = create_agent(model=model, tools=[], middleware=[metered.middleware()])
    await agent.ainvoke({"messages": [HumanMessage("hello")]})
    assert metered.transient_retries == 1
    assert ledger.by_purpose["agent"].calls == 1
