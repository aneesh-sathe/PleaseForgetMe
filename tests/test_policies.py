import pytest

from pfm.agent.policies import (
    SLOT_HEADER,
    SUMMARY_PREFIX,
    CompactionContext,
    SlotEntry,
    compacted_task,
    get_policy,
    render_slot,
)
from pfm.config import RunConfig
from pfm.schemas import CompactionPoint

SYSTEM = {"role": "system", "content": "stock system"}
HISTORY = [
    SYSTEM,
    {"role": "user", "content": "Please solve this issue: rule: lowercase. Add slugify."},
    {"role": "assistant", "content": "done"},
]


def ctx(summaries: list[str], calls: list[int], **cfg_kwargs) -> CompactionContext:
    def summarize(messages: list[dict], cap: int) -> str:
        calls.append(cap)
        assert messages == HISTORY
        return summaries.pop(0)

    def render_instance(task: str) -> dict:
        return {"role": "user", "content": f"Please solve this issue: {task}"}

    point = CompactionPoint("mid", 2, "T2")
    return CompactionContext(point, summarize, render_instance, RunConfig(**cfg_kwargs))


def test_full_context_keeps_history() -> None:
    calls: list[int] = []
    policy = get_policy("full")
    assert not policy.compacts
    assert policy.compact(HISTORY, ctx(["unused"], calls)) == HISTORY
    assert calls == []


def test_summary_keeps_stock_system_and_instance_with_summary() -> None:
    calls: list[int] = []
    out = get_policy("summary").compact(HISTORY, ctx(["S1"], calls, b_sum=100, b_slot=50))
    assert out[0] == SYSTEM
    assert out[1] == {
        "role": "user",
        "content": f"Please solve this issue: {SUMMARY_PREFIX}\n\nS1",
    }
    assert len(out) == 2
    assert calls == [150]  # summary-only gets B_sum + B_slot


def test_compacted_task_wraps_slot() -> None:
    text = compacted_task("sum", slot="slot body")
    assert text.endswith("sum\n\n<requirements>\nslot body\n</requirements>")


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


def test_unknown_arm_is_rejected() -> None:
    with pytest.raises(ValueError, match="unknown arm 'nope'"):
        get_policy("nope")
