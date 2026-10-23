"""Metering around the stock mini-swe-agent model, plus the compaction summarizer (SPEC §5.2-§5.4).

`MeteredMiniModel` wraps any stock model object. It does not change requests or responses:
before each call it enforces the budget and the context ceiling (raising stock `LimitsExceeded`
so stock code ends the run cleanly); after each call it records usage in the pfm ledger, and ends
the run if the reply came from a different model than requested (OpenRouter can route a model id
to a newer snapshot; ADR-0020).
"""

import json
from collections.abc import Callable
from typing import Any, cast

import litellm
from minisweagent.exceptions import FormatError, LimitsExceeded
from minisweagent.models.utils.actions_toolcall import BASH_TOOL

from pfm.agent.policies import SUMMARIZER_PROMPT
from pfm.config import RunConfig, truncate_to_tokens
from pfm.llm import BudgetExceeded, BudgetGuard, Usage, UsageLedger

TRUNCATION_MARKER = "\n[truncated: {omitted} characters omitted]"

# LiteLLM prints a red "Provider List" banner when its internal cost lookup cannot map an
# OpenRouter model; it handles the error itself. Output only; requests are unchanged.
litellm.suppress_debug_info = True


def _exit(status: str, detail: str) -> LimitsExceeded:
    return LimitsExceeded(
        {"role": "exit", "content": detail, "extra": {"exit_status": status, "submission": ""}}
    )


def usage_from_response(response: Any, cfg: RunConfig) -> tuple[Usage, str]:
    """Usage and cost from an OpenAI-format response dict (as stored by stock models)."""
    if not isinstance(response, dict):
        return Usage(calls=1), "missing"
    u = response.get("usage") or {}
    prompt = int(u.get("prompt_tokens") or 0)
    cached = int((u.get("prompt_tokens_details") or {}).get("cached_tokens") or 0)
    out = int(u.get("completion_tokens") or 0)
    reasoning = int((u.get("completion_tokens_details") or {}).get("reasoning_tokens") or 0)
    usage = Usage(prompt, cached, out, reasoning, 0.0, 1)
    if u.get("cost") is not None:
        usage.cost_usd = float(u["cost"])
        return usage, "reported"
    usage.cost_usd = (
        max(prompt - cached, 0) * cfg.price_input_per_m
        + cached * cfg.price_cached_per_m
        + out * cfg.price_output_per_m
    ) / 1e6
    return usage, "estimated"


def _content_chars(msg: dict) -> int:
    content = msg.get("content") or ""
    text = content if isinstance(content, str) else json.dumps(content)
    return len(text) + len(json.dumps(msg.get("tool_calls") or ""))


def estimate_prompt_tokens(messages: list[dict]) -> int:
    """API-reported size of the last call plus an estimate of what was added since."""
    for i in range(len(messages) - 1, -1, -1):
        usage = ((messages[i].get("extra") or {}).get("response") or {}).get("usage")
        if messages[i].get("role") == "assistant" and usage:
            base = int(usage.get("prompt_tokens") or 0) + int(usage.get("completion_tokens") or 0)
            return base + sum(_content_chars(m) for m in messages[i + 1 :]) // 4
    return sum(_content_chars(m) for m in messages) // 4


class MeteredMiniModel:
    def __init__(self, inner: Any, ledger: UsageLedger, guard: BudgetGuard) -> None:
        self.inner = inner
        self.ledger = ledger
        self.guard = guard
        self.peak_prompt_tokens = 0

    def __getattr__(self, name: str) -> Any:  # config, format_message, serialize, ...
        return getattr(self.inner, name)

    def _record(self, response: Any, purpose: str) -> None:
        usage, source = usage_from_response(response, self.ledger.cfg)
        served = response.get("model") if isinstance(response, dict) else None
        provider = response.get("provider") if isinstance(response, dict) else None
        self.ledger.record_usage(usage, source, purpose, served, provider)
        if served and served != self.ledger.cfg.model:
            raise _exit("ModelMismatch", f"requested {self.ledger.cfg.model}, served {served}")

    def query(self, messages: list[dict], **kwargs: Any) -> dict:
        estimate = estimate_prompt_tokens(messages)
        self.peak_prompt_tokens = max(self.peak_prompt_tokens, estimate)
        if estimate > self.ledger.cfg.max_context_tokens:
            raise _exit("ContextOverflow", f"prompt ~{estimate} tokens exceeds ceiling")
        try:
            self.guard.check()
        except BudgetExceeded as e:
            raise _exit("BudgetExceeded", str(e)) from e
        try:
            message = self.inner.query(messages, **kwargs)
        except FormatError as e:  # billed even though parsing failed
            self._record(e.messages[0].get("extra", {}).get("response"), "agent")
            raise
        self._record(message.get("extra", {}).get("response"), "agent")
        return message


def _complete(model: MeteredMiniModel, messages: list[dict], purpose: str, **extra: Any) -> str:
    """One metered, budget-guarded completion with the run's model and settings."""
    model.guard.check()
    response = litellm.completion(  # non-streaming: always a ModelResponse
        model=model.inner.config.model_name,
        messages=messages,
        **extra,
        **model.inner.config.model_kwargs,
    )
    data = cast(litellm.ModelResponse, response).model_dump()
    model._record(data, purpose)
    return (data["choices"][0]["message"].get("content") or "").strip()


def summarize(model: MeteredMiniModel, messages: list[dict], cap_tokens: int) -> str:
    """Compaction summary with the same model and request shape as agent calls (tools offered,
    tool_choice none), using the Codex-style prompt (ADR-0005)."""
    prompt = SUMMARIZER_PROMPT.format(cap_tokens=cap_tokens, cap_words=int(cap_tokens * 0.75))
    prepared = model.inner._prepare_messages_for_api(messages)  # stock: strips `extra`
    text = _complete(
        model,
        [*prepared, {"role": "user", "content": prompt}],
        "summarizer",
        tools=[BASH_TOOL],
        tool_choice="none",
    )
    return truncate_to_tokens(text, cap_tokens, TRUNCATION_MARKER)


def completer(model: MeteredMiniModel, purpose: str) -> Callable[[list[dict]], str]:
    """A plain completion function backed by the run's model, metered under `purpose`. It sees
    only the messages it is given, never the agent's conversation."""
    return lambda messages: _complete(model, messages, purpose)


def extraction_completer(model: MeteredMiniModel) -> Callable[[list[dict]], str]:
    """`pfm.extract.Complete` for requirement extraction (SPEC §6), metered as `extractor`."""
    return completer(model, "extractor")
