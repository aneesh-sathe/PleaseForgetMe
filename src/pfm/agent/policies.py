"""Context policies: what the agent sees after a compaction point (SPEC §3, §5.2, ADR-0005).

Arms differ ONLY here. Every compacting arm uses the same `Summarizer`; slot arms add a
requirement block rendered by `render_slot`.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import ClassVar, Literal

from langchain_core.messages import BaseMessage, HumanMessage, SystemMessage

from pfm.config import RunConfig, truncate_to_tokens
from pfm.llm import MeteredModel
from pfm.schemas import CompactionPoint

# Adapted from Codex CLI (Apache-2.0): codex-rs/prompts/templates/compact/prompt.md
SUMMARIZER_PROMPT_VERSION = "codex-compact-v1"
SUMMARIZER_PROMPT = """You are performing a CONTEXT CHECKPOINT COMPACTION. \
Create a handoff summary for another LLM that will resume the task.

Include:
- Current progress and key decisions made
- Important context, constraints, or user preferences
- What remains to be done (clear next steps)
- Any critical data, examples, or references needed to continue

Be concise, structured, and focused on helping the next LLM seamlessly continue the work.
Keep the summary under {cap_tokens} tokens (about {cap_words} words)."""

# Adapted from Codex CLI (Apache-2.0): codex-rs/prompts/templates/compact/summary_prefix.md
SUMMARY_PREFIX = """Another language model started to solve this problem and produced a summary \
of its thinking process. You also have access to the state of the tools that were used by that \
language model. Use this to build on the work that has already been done and avoid duplicating \
work. Here is the summary produced by the other language model, use the information in this \
summary to assist with your own analysis:"""

SLOT_HEADER = "Current requirements (maintained by the harness):"
TRUNCATION_MARKER = "\n[truncated: {omitted} characters omitted]"


class Summarizer:
    def __init__(self, metered: MeteredModel) -> None:
        self.metered = metered

    async def summarize(
        self, system_prompt: str, history: list[BaseMessage], cap_tokens: int
    ) -> str:
        prompt = SUMMARIZER_PROMPT.format(cap_tokens=cap_tokens, cap_words=int(cap_tokens * 0.75))
        messages = [SystemMessage(system_prompt), *history, HumanMessage(prompt)]
        reply = await self.metered.ainvoke(messages, purpose="summarizer")
        return truncate_to_tokens(reply.text.strip(), cap_tokens, TRUNCATION_MARKER)


@dataclass
class CompactionContext:
    point: CompactionPoint
    system_prompt: str
    summarizer: Summarizer
    cfg: RunConfig
    slot: str | None = None
    """Rendered requirement block for slot arms (filled by the driver in P2)."""


def compacted_message(summary: str, slot: str | None = None) -> HumanMessage:
    content = f"{SUMMARY_PREFIX}\n\n{summary}"
    if slot is not None:
        content += f"\n\n<requirements>\n{slot}\n</requirements>"
    return HumanMessage(content)


@dataclass(frozen=True)
class SlotEntry:
    id: str
    text: str
    turn: str
    status: Literal["active", "superseded", "retracted"] = "active"
    supersedes: tuple[str, ...] = field(default_factory=tuple)
    superseded_by: str | None = None


def render_slot(entries: list[SlotEntry], cap_tokens: int) -> str:
    """Shared requirement-block format for pin_all, living_spec, and oracle."""
    lines = [SLOT_HEADER]
    for e in entries:
        line = f"- [{e.id}] (stated in {e.turn}) {e.text}"
        if e.supersedes:
            line += f" [replaces {', '.join(e.supersedes)}]"
        if e.status == "superseded":
            line += f" [SUPERSEDED by {e.superseded_by}]" if e.superseded_by else " [SUPERSEDED]"
        elif e.status == "retracted":
            line += " [RETRACTED]"
        lines.append(line)
    return truncate_to_tokens("\n".join(lines), cap_tokens, TRUNCATION_MARKER)


class ContextPolicy(ABC):
    name: ClassVar[str]
    compacts: ClassVar[bool] = True

    @abstractmethod
    async def compact(
        self, history: list[BaseMessage], ctx: CompactionContext
    ) -> list[BaseMessage]: ...


class FullContext(ContextPolicy):
    """Reference arm: never compacts (SPEC §3)."""

    name = "full"
    compacts = False

    async def compact(
        self, history: list[BaseMessage], ctx: CompactionContext
    ) -> list[BaseMessage]:
        return list(history)


class SummaryOnly(ContextPolicy):
    """Summary of earlier turns, capped at B_sum + B_slot so totals match slot arms."""

    name = "summary"

    async def compact(
        self, history: list[BaseMessage], ctx: CompactionContext
    ) -> list[BaseMessage]:
        cap = ctx.cfg.b_sum + ctx.cfg.b_slot
        summary = await ctx.summarizer.summarize(ctx.system_prompt, history, cap)
        return [compacted_message(summary)]


POLICIES: dict[str, type[ContextPolicy]] = {p.name: p for p in (FullContext, SummaryOnly)}


def get_policy(arm: str) -> ContextPolicy:
    try:
        return POLICIES[arm]()
    except KeyError:
        raise ValueError(f"unknown arm '{arm}'; known: {sorted(POLICIES)}") from None
