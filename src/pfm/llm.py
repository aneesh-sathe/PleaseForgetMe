"""Model construction, usage accounting, and budget enforcement (SPEC §5.3, §5.5).

Every paid call goes through a `MeteredModel`: agent calls via `MeteringMiddleware`, and direct
calls (summarizer, extractor) via `MeteredModel.ainvoke`. Each call is checked against the
`BudgetGuard` first and recorded in the append-only ledger afterwards.
"""

import asyncio
import json
import logging
import os
import time
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from langchain.agents.middleware import AgentMiddleware, ModelRequest, ModelResponse
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage

from pfm.config import RunConfig

logger = logging.getLogger(__name__)

TRANSIENT_ERROR_NAMES = frozenset(
    {
        # OpenRouter SDK (openrouter.errors). ResponseValidationError covers 200 responses whose
        # body is an error payload such as `provider_unavailable`.
        "ResponseValidationError",
        "ProviderOverloadedResponseError",
        "ServiceUnavailableResponseError",
        "BadGatewayResponseError",
        "InternalServerResponseError",
        "RequestTimeoutResponseError",
        "EdgeNetworkTimeoutResponseError",
        "TooManyRequestsResponseError",
        "NoResponseError",
        # httpx transport failures
        "ConnectError",
        "ReadError",
        "ReadTimeout",
        "RemoteProtocolError",
    }
)


QUOTA_MARKERS = ("per-day", "per day")
"""Rate-limit messages that will not clear within a retry window (e.g. free-models-per-day)."""


def is_transient(exc: BaseException) -> bool:
    """Provider hiccups worth retrying (not auth, payment, bad-request, or daily-quota errors)."""
    if any(marker in str(exc).lower() for marker in QUOTA_MARKERS):
        return False
    return any(cls.__name__ in TRANSIENT_ERROR_NAMES for cls in type(exc).__mro__)


async def with_transient_retries[T](
    call: Callable[[], Awaitable[T]],
    cfg: RunConfig,
    on_retry: Callable[[BaseException], None] | None = None,
    sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
) -> T:
    """Run `call`, retrying transient errors with capped exponential backoff."""
    for attempt in range(1, cfg.transient_retry_attempts + 1):
        try:
            return await call()
        except Exception as exc:
            if not is_transient(exc) or attempt == cfg.transient_retry_attempts:
                raise
            if on_retry is not None:
                on_retry(exc)
            delay = min(
                cfg.transient_retry_base_delay_sec * 2 ** (attempt - 1),
                cfg.transient_retry_max_delay_sec,
            )
            logger.warning(
                "transient %s (attempt %d), retrying in %.0fs", type(exc).__name__, attempt, delay
            )
            await sleep(delay)
    raise AssertionError("unreachable")


class BudgetExceeded(RuntimeError):
    """Raised before a call that would run past the per-run or global budget."""


class MissingApiKey(RuntimeError):
    """Raised when a paid model is requested without OPENROUTER_API_KEY."""


def make_chat_model(cfg: RunConfig, api_key: str | None = None) -> BaseChatModel:
    """OpenRouter chat model pinned to one provider with fallbacks disabled (ADR-0004)."""
    from langchain_openrouter import ChatOpenRouter
    from pydantic import SecretStr

    key = api_key or os.environ.get("OPENROUTER_API_KEY")
    if not key:
        raise MissingApiKey("OPENROUTER_API_KEY is not set; paid runs need it in .env")
    return ChatOpenRouter(
        model=cfg.model,
        api_key=SecretStr(key),
        openrouter_provider={"order": cfg.provider_order, "allow_fallbacks": False},
        reasoning={"effort": cfg.reasoning_effort},
        temperature=cfg.temperature,
        max_retries=cfg.max_retries,
        timeout=cfg.request_timeout_sec * 1000,  # ChatOpenRouter takes milliseconds
        app_title="PleaseForgetMe",
    )


@dataclass
class Usage:
    input_tokens: int = 0
    cached_tokens: int = 0
    output_tokens: int = 0
    reasoning_tokens: int = 0
    cost_usd: float = 0.0
    calls: int = 0

    def add(self, other: "Usage") -> None:
        self.input_tokens += other.input_tokens
        self.cached_tokens += other.cached_tokens
        self.output_tokens += other.output_tokens
        self.reasoning_tokens += other.reasoning_tokens
        self.cost_usd += other.cost_usd
        self.calls += other.calls


def usage_of(msg: AIMessage, cfg: RunConfig) -> tuple[Usage, str]:
    """Token usage and cost for one response; cost source is 'reported' or 'estimated'."""
    meta: dict[str, Any] = dict(msg.usage_metadata or {})
    details_in = meta.get("input_token_details") or {}
    details_out = meta.get("output_token_details") or {}
    usage = Usage(
        input_tokens=int(meta.get("input_tokens") or 0),
        cached_tokens=int(details_in.get("cache_read") or 0),
        output_tokens=int(meta.get("output_tokens") or 0),
        reasoning_tokens=int(details_out.get("reasoning") or 0),
        calls=1,
    )
    reported = msg.response_metadata.get("cost")
    if reported is not None:
        usage.cost_usd = float(reported)
        return usage, "reported"
    uncached = max(usage.input_tokens - usage.cached_tokens, 0)
    usage.cost_usd = (
        uncached * cfg.price_input_per_m
        + usage.cached_tokens * cfg.price_cached_per_m
        + usage.output_tokens * cfg.price_output_per_m
    ) / 1e6
    return usage, "estimated"


class UsageLedger:
    """Append-only JSONL ledger shared by all runs (parallel trials append to the same file)."""

    def __init__(self, path: Path, run_id: str, cfg: RunConfig) -> None:
        self.path = path
        self.run_id = run_id
        self.cfg = cfg
        self.run_usage = Usage()
        self.by_purpose: dict[str, Usage] = {}
        self._global_cost = 0.0
        self._offset = 0
        path.parent.mkdir(parents=True, exist_ok=True)

    def record(self, msg: AIMessage, purpose: str) -> Usage:
        usage, source = usage_of(msg, self.cfg)
        return self.record_usage(usage, source, purpose)

    def record_usage(self, usage: Usage, source: str, purpose: str) -> Usage:
        self.run_usage.add(usage)
        self.by_purpose.setdefault(purpose, Usage()).add(usage)
        line = {
            "ts": time.time(),
            "run_id": self.run_id,
            "purpose": purpose,
            "model": self.cfg.model,
            "cost_source": source,
            **asdict(usage),
        }
        with self.path.open("a") as fh:
            fh.write(json.dumps(line) + "\n")
        return usage

    def global_cost(self) -> float:
        """Total cost of every run in the ledger, read incrementally."""
        if not self.path.exists():
            return 0.0
        with self.path.open() as fh:
            fh.seek(self._offset)
            for line in fh:
                if line.endswith("\n"):
                    self._global_cost += float(json.loads(line).get("cost_usd", 0.0))
                    self._offset += len(line.encode())
        return self._global_cost


class BudgetGuard:
    def __init__(self, ledger: UsageLedger, per_run_usd: float, total_usd: float) -> None:
        self.ledger = ledger
        self.per_run_usd = per_run_usd
        self.total_usd = total_usd

    def check(self) -> None:
        run_cost = self.ledger.run_usage.cost_usd
        if run_cost >= self.per_run_usd:
            raise BudgetExceeded(f"run cost ${run_cost:.4f} reached cap ${self.per_run_usd}")
        total = self.ledger.global_cost()
        if total >= self.total_usd:
            raise BudgetExceeded(f"global cost ${total:.4f} reached cap ${self.total_usd}")


class MeteredModel:
    def __init__(self, model: BaseChatModel, ledger: UsageLedger, guard: BudgetGuard) -> None:
        self.model = model
        self.ledger = ledger
        self.guard = guard
        self.transient_retries = 0

    def _count_retry(self, _exc: BaseException) -> None:
        self.transient_retries += 1

    async def retrying[T](self, call: Callable[[], Awaitable[T]]) -> T:
        return await with_transient_retries(call, self.ledger.cfg, on_retry=self._count_retry)

    async def ainvoke(self, messages: Sequence[BaseMessage], purpose: str) -> AIMessage:
        self.guard.check()
        msg = await self.retrying(lambda: self.model.ainvoke(list(messages)))
        if not isinstance(msg, AIMessage):
            raise TypeError(f"expected AIMessage, got {type(msg).__name__}")
        self.ledger.record(msg, purpose)
        return msg

    def middleware(self) -> "MeteringMiddleware":
        return MeteringMiddleware(self)


class MeteringMiddleware(AgentMiddleware):
    """Budget check before, and ledger record after, every agent model call."""

    def __init__(self, metered: MeteredModel) -> None:
        super().__init__()
        self.metered = metered

    async def awrap_model_call(
        self,
        request: ModelRequest,
        handler: Callable[[ModelRequest], Awaitable[ModelResponse]],
    ) -> ModelResponse:
        self.metered.guard.check()
        response = await self.metered.retrying(lambda: handler(request))
        for msg in response.result:
            if isinstance(msg, AIMessage):
                self.metered.ledger.record(msg, "agent")
        return response
