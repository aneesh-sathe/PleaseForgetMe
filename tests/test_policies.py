from pathlib import Path

import pytest
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage

from pfm.agent.policies import (
    SLOT_HEADER,
    SUMMARY_PREFIX,
    CompactionContext,
    SlotEntry,
    Summarizer,
    compacted_message,
    get_policy,
    render_slot,
)
from pfm.config import RunConfig
from pfm.fakes import ScriptedChatModel
from pfm.llm import BudgetGuard, MeteredModel, UsageLedger
from pfm.schemas import CompactionPoint

HISTORY = [HumanMessage("Rule: lowercase output. Add slugify."), AIMessage("Done.")]


def make_ctx(tmp_path: Path, reply: str, **cfg_kwargs) -> tuple[CompactionContext, UsageLedger]:
    cfg = RunConfig(ledger_path=tmp_path / "ledger.jsonl", **cfg_kwargs)
    ledger = UsageLedger(cfg.ledger_path, "run", cfg)
    model = ScriptedChatModel(responses=[AIMessage(reply)])
    summarizer = Summarizer(MeteredModel(model, ledger, BudgetGuard(ledger, 1, 100)))
    ctx = CompactionContext(CompactionPoint("mid", 2, "T2"), "SYS", summarizer, cfg)
    return ctx, ledger


async def test_full_context_keeps_history(tmp_path: Path) -> None:
    ctx, ledger = make_ctx(tmp_path, "unused")
    policy = get_policy("full")
    assert not policy.compacts
    assert await policy.compact(HISTORY, ctx) == HISTORY
    assert ledger.run_usage.calls == 0


async def test_summary_replaces_history_with_one_message(tmp_path: Path) -> None:
    ctx, ledger = make_ctx(tmp_path, "  Progress: slugify done. Constraint: lowercase.  ")
    out = await get_policy("summary").compact(HISTORY, ctx)
    assert len(out) == 1
    assert isinstance(out[0], HumanMessage)
    assert out[0].content == f"{SUMMARY_PREFIX}\n\nProgress: slugify done. Constraint: lowercase."
    assert ledger.by_purpose["summarizer"].calls == 1


async def test_summarizer_sees_system_history_and_cap(tmp_path: Path) -> None:
    ctx, _ = make_ctx(tmp_path, "s", b_sum=100, b_slot=50)
    await get_policy("summary").compact(HISTORY, ctx)
    model = ctx.summarizer.metered.model
    assert isinstance(model, ScriptedChatModel)
    prompt = model.prompts[0]
    assert isinstance(prompt[0], SystemMessage)
    assert prompt[1:3] == HISTORY
    assert "under 150 tokens" in str(prompt[-1].content)


async def test_summary_is_hard_truncated_to_cap(tmp_path: Path) -> None:
    ctx, _ = make_ctx(tmp_path, "x" * 10_000, b_sum=10, b_slot=5)
    out = await get_policy("summary").compact(HISTORY, ctx)
    summary = str(out[0].content).removeprefix(f"{SUMMARY_PREFIX}\n\n")
    assert summary.startswith("x" * 60)
    assert "[truncated: 9940 characters omitted]" in summary


def test_render_slot_marks_status_and_links() -> None:
    entries = [
        SlotEntry("R1", "Raise TypeError on non-str.", "T1"),
        SlotEntry("X1p", "Lowercase output.", "T1", status="superseded", superseded_by="X1"),
        SlotEntry("X1", "Preserve case.", "T4", supersedes=("X1p",)),
        SlotEntry("Z1", "Warn on empty input.", "T1", status="retracted"),
    ]
    assert render_slot(entries, cap_tokens=1000).splitlines() == [
        SLOT_HEADER,
        "- [R1] (stated in T1) Raise TypeError on non-str.",
        "- [X1p] (stated in T1) Lowercase output. [SUPERSEDED by X1]",
        "- [X1] (stated in T4) Preserve case. [replaces X1p]",
        "- [Z1] (stated in T1) Warn on empty input. [RETRACTED]",
    ]


def test_compacted_message_wraps_slot() -> None:
    msg = compacted_message("sum", slot="slot body")
    assert str(msg.content).endswith("sum\n\n<requirements>\nslot body\n</requirements>")


def test_unknown_arm_is_rejected() -> None:
    with pytest.raises(ValueError, match="unknown arm 'nope'"):
        get_policy("nope")
