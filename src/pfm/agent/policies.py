"""Context policies: what the agent sees after a compaction point (SPEC §3, §5.2, ADR-0005).

Arms differ ONLY here. Messages are stock mini-swe-agent message dicts. A compacted history is
always `[stock system message, stock instance message]`, where the instance message is rendered
from the stock template with the compacted state as its `{{task}}`: stock instructions survive,
the earlier conversation does not. Every compacting arm uses the same summarizer; slot arms add a
requirement block rendered by `render_slot`.
"""

import json
from abc import ABC, abstractmethod
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any, ClassVar, Literal

from pfm.config import CHARS_PER_TOKEN, RunConfig, truncate_to_tokens
from pfm.schemas import CompactionPoint, Gold, TurnScript, gold_active_state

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

Summarize = Callable[[list[dict], int], str]
"""(messages, cap_tokens) -> summary text, using the run's model (metered)."""
RenderInstance = Callable[[str], dict]
"""task text -> stock instance message."""
RequirementView = Literal["all", "active", "gold"]
Requirements = Callable[[RequirementView], list["SlotEntry"]]
"""view -> slot entries at this compaction point. `all`/`active` come from the cached extraction
(SPEC §6), `gold` from the gold labels. Called only by slot arms, so other arms never extract."""


def compacted_task(summary: str, slot: str | None = None) -> str:
    """Text placed in the stock instance template's {{task}} after compaction."""
    text = f"{SUMMARY_PREFIX}\n\n{summary}"
    if slot is not None:
        text += f"\n\n<requirements>\n{slot}\n</requirements>"
    return text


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


def gold_slot_entries(script: TurnScript, gold: Gold, upto_turn: str) -> list[SlotEntry]:
    """Gold active state as living_spec-style entries (oracle arm). Ids are renumbered R1.. in
    the order requirements were stated, so gold ids (X1p, Z1, ...) never reveal the design."""
    upto = script.turn_index(upto_turn)
    stated = [r for r in gold.requirements if script.turn_index(r.introduced) <= upto]
    stated.sort(key=lambda r: script.turn_index(r.introduced))  # stable: gold order within a turn
    ids = {r.id: f"R{i}" for i, r in enumerate(stated, 1)}
    active = {r.id for r in gold_active_state(script, gold, upto_turn)}
    return [
        SlotEntry(ids[r.id], r.text, r.introduced, supersedes=(ids[r.supersedes],))
        if r.supersedes in ids
        else SlotEntry(ids[r.id], r.text, r.introduced)
        for r in stated
        if r.id in active
    ]


@dataclass
class CompactionContext:
    point: CompactionPoint
    summarize: Summarize
    render_instance: RenderInstance
    cfg: RunConfig
    requirements: Requirements | None = None
    log: dict[str, Any] = field(default_factory=dict)
    """What the policy rendered (e.g. the slot); saved with the compaction record."""


class ContextPolicy(ABC):
    name: ClassVar[str]
    compacts: ClassVar[bool] = True

    @abstractmethod
    def compact(self, messages: list[dict], ctx: CompactionContext) -> list[dict]: ...


class FullContext(ContextPolicy):
    """Reference arm: never compacts (SPEC §3)."""

    name = "full"
    compacts = False

    def compact(self, messages: list[dict], ctx: CompactionContext) -> list[dict]:
        return list(messages)


class SummaryOnly(ContextPolicy):
    """Summary of earlier turns, capped at B_sum + B_slot so totals match slot arms."""

    name = "summary"

    def compact(self, messages: list[dict], ctx: CompactionContext) -> list[dict]:
        summary = ctx.summarize(messages, ctx.cfg.b_sum + ctx.cfg.b_slot)
        return [messages[0], ctx.render_instance(compacted_task(summary))]


def _recent_tail(messages: list[dict], budget_chars: int) -> list[dict]:
    """The most recent messages (after the first two) that fit `budget_chars`, never starting with
    a tool result whose call was dropped."""
    start, size = len(messages), 0
    for i in range(len(messages) - 1, 1, -1):
        m = messages[i]
        n = len(json.dumps(m.get("content") or "")) + len(json.dumps(m.get("tool_calls") or ""))
        if size + n > budget_chars:
            break
        size, start = size + n, i
    while start < len(messages) and messages[start].get("role") == "tool":
        start += 1
    return messages[start:]


class Truncate(ContextPolicy):
    """Crude recency-based context management, as many agents do: keep the stock system message
    and the first user message (T1), then the most recent messages that fit the same budget as
    `summary` (B_sum + B_slot); drop everything in between. No summary, no requirement list."""

    name = "truncate"

    def compact(self, messages: list[dict], ctx: CompactionContext) -> list[dict]:
        tail = _recent_tail(messages, (ctx.cfg.b_sum + ctx.cfg.b_slot) * CHARS_PER_TOKEN)
        ctx.log.update(kept_recent=len(tail), dropped=len(messages) - 2 - len(tail))
        return [*messages[:2], *tail]


RECENT_TASK = (
    "Continue the work in this repository. The developer's earlier messages are no longer "
    "available; the repository holds the work so far."
)


class RecentOnly(ContextPolicy):
    """Cut-off that keeps only recent work: the stock system message, the stock instance message
    with a neutral task (no earlier developer message), and the most recent messages within the
    same budget as `summary`. Rules can then only come from the recent tail or the project
    (ADR-0015 amendment)."""

    name = "recent"

    def compact(self, messages: list[dict], ctx: CompactionContext) -> list[dict]:
        tail = _recent_tail(messages, (ctx.cfg.b_sum + ctx.cfg.b_slot) * CHARS_PER_TOKEN)
        ctx.log.update(kept_recent=len(tail), dropped=len(messages) - 2 - len(tail))
        return [messages[0], ctx.render_instance(RECENT_TASK), *tail]


class TruncateSpec(ContextPolicy):
    """`truncate` plus the current-requirements list (the `living_spec` view): recent messages fill
    B_sum, the list fills B_slot and is appended to the first user message, so the total budget
    equals every other compacting arm (ADR-0015 rescue condition)."""

    name = "truncate_spec"

    def compact(self, messages: list[dict], ctx: CompactionContext) -> list[dict]:
        if ctx.requirements is None:
            raise ValueError("arm 'truncate_spec' needs a requirement source")
        tail = _recent_tail(messages, ctx.cfg.b_sum * CHARS_PER_TOKEN)
        entries = ctx.requirements("active")
        slot = render_slot(entries, ctx.cfg.b_slot)
        first = {
            **messages[1],
            "content": f"{messages[1]['content']}\n\n<requirements>\n{slot}\n</requirements>",
        }
        ctx.log.update(
            kept_recent=len(tail),
            dropped=len(messages) - 2 - len(tail),
            slot=slot,
            slot_entries=len(entries),
        )
        return [messages[0], first, *tail]


CHECK_CODE_NOTE = (
    "Note: The developer's requirements may have changed since this message; "
    "the code in the repository reflects the latest decisions."
)


class TruncateNudge(ContextPolicy):
    """Causal test (#142, ADR-0021): `truncate` with one note appended to the first message
    telling the agent that requirements may have changed and the repository holds the latest
    decisions. Same tail budget (`B_sum + B_slot`) as `truncate`; idempotent across compactions."""

    name = "truncate_nudge"

    def compact(self, messages: list[dict], ctx: CompactionContext) -> list[dict]:
        tail = _recent_tail(messages, (ctx.cfg.b_sum + ctx.cfg.b_slot) * CHARS_PER_TOKEN)
        base = messages[1]["content"]
        content = base if base.endswith(CHECK_CODE_NOTE) else f"{base}\n\n{CHECK_CODE_NOTE}"
        first = {**messages[1], "content": content}
        ctx.log.update(kept_recent=len(tail), dropped=len(messages) - 2 - len(tail))
        return [messages[0], first, *tail]


SUMMARY_PIN_MARKER = "\n\n<handoff_summary>\n"


class SummaryPin(ContextPolicy):
    """Realistic pinned-instructions case (#143, ADR-0021): keep the original first instance
    message verbatim (standing in for a pinned project conventions file such as CLAUDE.md or
    AGENTS.md) and append the LLM handoff summary (same `B_sum + B_slot` budget as `summary`).
    Replaces any earlier compaction's summary so the original first message is kept once."""

    name = "summary_pin"

    def compact(self, messages: list[dict], ctx: CompactionContext) -> list[dict]:
        summary = ctx.summarize(messages, ctx.cfg.b_sum + ctx.cfg.b_slot)
        base = messages[1]["content"].split(SUMMARY_PIN_MARKER, 1)[0]
        content = f"{base}{SUMMARY_PIN_MARKER}{SUMMARY_PREFIX}\n\n{summary}\n</handoff_summary>"
        first = {**messages[1], "content": content}
        return [messages[0], first]


class SlotPolicy(ContextPolicy):
    """Summary capped at B_sum plus a requirement slot capped at B_slot (SPEC §3, §5.2).
    Subclasses differ only in which requirement view they render."""

    view: ClassVar[RequirementView]

    def compact(self, messages: list[dict], ctx: CompactionContext) -> list[dict]:
        if ctx.requirements is None:
            raise ValueError(f"arm '{self.name}' needs a requirement source")
        summary = ctx.summarize(messages, ctx.cfg.b_sum)
        entries = ctx.requirements(self.view)
        slot = render_slot(entries, ctx.cfg.b_slot)
        ctx.log.update(slot=slot, slot_entries=len(entries))
        return [messages[0], ctx.render_instance(compacted_task(summary, slot))]


class PinAll(SlotPolicy):
    """Every extracted requirement, with provenance, supersedes links, and status."""

    name = "pin_all"
    view = "all"


class LivingSpec(SlotPolicy):
    """Only requirements the harness marks active; superseded ones stay in the hidden cache."""

    name = "living_spec"
    view = "active"


class Oracle(SlotPolicy):
    """Gold active state rendered like living_spec: separates extraction errors from use errors."""

    name = "oracle"
    view = "gold"


POLICIES: dict[str, type[ContextPolicy]] = {
    p.name: p
    for p in (
        FullContext,
        SummaryOnly,
        Truncate,
        RecentOnly,
        TruncateSpec,
        TruncateNudge,
        SummaryPin,
        PinAll,
        LivingSpec,
        Oracle,
    )
}


def get_policy(arm: str) -> ContextPolicy:
    try:
        return POLICIES[arm]()
    except KeyError:
        raise ValueError(f"unknown arm '{arm}'; known: {sorted(POLICIES)}") from None
