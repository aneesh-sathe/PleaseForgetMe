"""Turn driver: plays a turn script, applies the arm's compaction, records the run (SPEC §5).

The driver owns the message history. Each user turn is one `agent.ainvoke` over the history; a
turn ends when the model replies without a tool call or the per-turn model-call cap is reached.
At scripted compaction markers the arm's `ContextPolicy` replaces the history.
"""

import time
from collections.abc import Awaitable, Callable
from dataclasses import asdict, dataclass, field
from typing import Any, Literal, cast

from deepagents.backends.protocol import BackendProtocol
from deepagents.middleware.filesystem import FilesystemMiddleware
from langchain.agents import create_agent
from langchain.agents.middleware import AgentMiddleware, hook_config
from langchain.agents.middleware.types import InputAgentState
from langchain_core.messages import (
    AIMessage,
    AnyMessage,
    BaseMessage,
    HumanMessage,
    ToolMessage,
    messages_to_dict,
)
from langgraph.prebuilt.tool_node import ToolCallRequest
from langgraph.types import Command

from pfm.agent.policies import CompactionContext, ContextPolicy, Summarizer
from pfm.config import RunConfig, approx_tokens, truncate_to_tokens
from pfm.llm import BudgetExceeded, MeteredModel, Usage
from pfm.schemas import Compaction, CompactionPoint, TurnScript

SYSTEM_PROMPT = """You are an expert software engineer working in the repository at {workdir} \
inside a Linux container. A developer sends you requests one at a time. Use the tools to inspect, \
edit, and run code. All file paths must be absolute.

The developer is busy and will not answer questions. When something is ambiguous, make a \
reasonable assumption and proceed. When you have finished the current request, reply with a short \
summary of what you did, and do not call any tools in that reply."""

TOOL_TRUNCATION_MARKER = "\n[output truncated: {omitted} characters omitted]"

RunStatus = Literal["completed", "context_overflow", "budget_exceeded", "error"]


class ContextOverflow(RuntimeError):
    def __init__(self, estimated_tokens: int, limit: int) -> None:
        super().__init__(f"estimated prompt {estimated_tokens} tokens exceeds ceiling {limit}")
        self.estimated_tokens = estimated_tokens


@dataclass
class TurnState:
    """Per-turn counters shared with the middleware; reset by the driver at each turn."""

    model_calls: int = 0
    cap_hit: bool = False
    peak_prompt_tokens: int = 0


def estimate_prompt_tokens(messages: list[BaseMessage]) -> int:
    """API-reported prompt size of the last call plus an estimate of what was added since."""
    for i in range(len(messages) - 1, -1, -1):
        msg = messages[i]
        if isinstance(msg, AIMessage) and msg.usage_metadata:
            base = msg.usage_metadata["input_tokens"] + msg.usage_metadata["output_tokens"]
            return base + sum(approx_tokens(str(m.content)) for m in messages[i + 1 :])
    return sum(approx_tokens(str(m.content)) for m in messages)


class TurnControlMiddleware(AgentMiddleware):
    """Per-turn model-call cap (ends the turn silently) and the context ceiling (ADR-0009)."""

    def __init__(self, cfg: RunConfig, state: TurnState) -> None:
        super().__init__()
        self.cfg = cfg
        self.state = state

    @hook_config(can_jump_to=["end"])
    async def abefore_model(self, state: Any, runtime: Any) -> dict[str, Any] | None:
        estimate = estimate_prompt_tokens(state["messages"])
        self.state.peak_prompt_tokens = max(self.state.peak_prompt_tokens, estimate)
        if estimate > self.cfg.max_context_tokens:
            raise ContextOverflow(estimate, self.cfg.max_context_tokens)
        if self.state.model_calls >= self.cfg.max_model_calls_per_turn:
            self.state.cap_hit = True
            return {"jump_to": "end"}
        self.state.model_calls += 1
        return None


class ToolOutputCapMiddleware(AgentMiddleware):
    """Truncate tool output identically in every arm (SPEC §5.1)."""

    def __init__(self, cap_tokens: int) -> None:
        super().__init__()
        self.cap_tokens = cap_tokens

    async def awrap_tool_call(
        self,
        request: ToolCallRequest,
        handler: Callable[[ToolCallRequest], Awaitable[ToolMessage | Command[Any]]],
    ) -> ToolMessage | Command[Any]:
        result = await handler(request)
        if isinstance(result, ToolMessage) and isinstance(result.content, str):
            result.content = truncate_to_tokens(
                result.content, self.cap_tokens, TOOL_TRUNCATION_MARKER
            )
        return result


@dataclass
class TurnRecord:
    turn_id: str
    model_calls: int
    tool_calls: int
    cap_hit: bool
    peak_prompt_tokens: int
    cost_usd: float
    duration_sec: float


@dataclass
class CompactionRecord:
    name: str
    after_turn: str
    messages_before: int
    approx_tokens_before: int
    approx_tokens_after: int


@dataclass
class RunRecord:
    arm: str
    task_id: str
    status: RunStatus = "completed"
    error: str | None = None
    turns: list[TurnRecord] = field(default_factory=list)
    compactions: list[CompactionRecord] = field(default_factory=list)
    usage: Usage = field(default_factory=Usage)
    usage_by_purpose: dict[str, Usage] = field(default_factory=dict)
    transient_retries: int = 0
    transcript: list[dict[str, Any]] = field(default_factory=list)

    def summary(self) -> dict[str, Any]:
        data = asdict(self)
        data.pop("transcript")
        return data


def _approx(messages: list[BaseMessage]) -> int:
    return sum(approx_tokens(str(m.content)) for m in messages)


class TurnDriver:
    def __init__(
        self,
        *,
        metered: MeteredModel,
        backend: BackendProtocol,
        policy: ContextPolicy,
        cfg: RunConfig,
        workdir: str = "/app",
    ) -> None:
        self.metered = metered
        self.policy = policy
        self.cfg = cfg
        self.system_prompt = SYSTEM_PROMPT.format(workdir=workdir)
        self.summarizer = Summarizer(metered)
        self.turn_state = TurnState()
        # Annotated explicitly: middleware state types are invariant in LangChain's generics.
        middleware: list[AgentMiddleware[Any, Any, Any]] = [
            FilesystemMiddleware(
                backend=backend,
                tool_token_limit_before_evict=None,
                human_message_token_limit_before_evict=None,
                max_execute_timeout=cfg.exec_timeout_sec,
            ),
            TurnControlMiddleware(cfg, self.turn_state),
            ToolOutputCapMiddleware(cfg.tool_output_cap_tokens),
            metered.middleware(),
        ]
        self.agent = create_agent(
            model=metered.model,
            tools=[],
            system_prompt=self.system_prompt,
            middleware=middleware,
        )

    async def _compact(
        self, history: list[BaseMessage], point: CompactionPoint, record: RunRecord
    ) -> list[BaseMessage]:
        if not self.policy.compacts:
            return history
        ctx = CompactionContext(point, self.system_prompt, self.summarizer, self.cfg)
        compacted = await self.policy.compact(history, ctx)
        record.compactions.append(
            CompactionRecord(
                point.name, point.after_turn, len(history), _approx(history), _approx(compacted)
            )
        )
        return compacted

    async def run(self, script: TurnScript) -> RunRecord:
        record = RunRecord(arm=self.policy.name, task_id=script.task_id)
        history: list[BaseMessage] = []
        points = iter(script.compaction_points)
        ledger = self.metered.ledger
        try:
            for item in script.turns:
                if isinstance(item, Compaction):
                    history = await self._compact(history, next(points), record)
                    continue
                self.turn_state.model_calls = 0
                self.turn_state.cap_hit = False
                self.turn_state.peak_prompt_tokens = 0
                cost_before = ledger.run_usage.cost_usd
                started = time.monotonic()
                n_before = len(history) + 1
                history = [*history, HumanMessage(item.user)]
                result = await self.agent.ainvoke(
                    InputAgentState(messages=cast(list[AnyMessage | dict[str, Any]], history)),
                    config={"recursion_limit": 10 * self.cfg.max_model_calls_per_turn + 50},
                )
                history = list(result["messages"])
                new = history[n_before:]
                record.turns.append(
                    TurnRecord(
                        turn_id=item.id,
                        model_calls=self.turn_state.model_calls,
                        tool_calls=sum(len(m.tool_calls) for m in new if isinstance(m, AIMessage)),
                        cap_hit=self.turn_state.cap_hit,
                        peak_prompt_tokens=self.turn_state.peak_prompt_tokens,
                        cost_usd=ledger.run_usage.cost_usd - cost_before,
                        duration_sec=time.monotonic() - started,
                    )
                )
        except ContextOverflow as exc:
            record.status, record.error = "context_overflow", str(exc)
        except BudgetExceeded as exc:
            record.status, record.error = "budget_exceeded", str(exc)
        except Exception as exc:
            record.status, record.error = "error", f"{type(exc).__name__}: {exc}"
        record.usage = ledger.run_usage
        record.usage_by_purpose = dict(ledger.by_purpose)
        record.transient_retries = self.metered.transient_retries
        record.transcript = messages_to_dict(history)
        return record
