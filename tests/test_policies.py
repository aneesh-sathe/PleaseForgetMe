from pathlib import Path

import pytest

from pfm.agent.policies import (
    CHECK_CODE_NOTE,
    SLOT_HEADER,
    SUMMARY_PREFIX,
    CompactionContext,
    RequirementView,
    SlotEntry,
    compacted_task,
    get_policy,
    gold_slot_entries,
    render_slot,
)
from pfm.config import RunConfig
from pfm.extract import RequirementState
from pfm.schemas import CompactionPoint, Gold, TurnScript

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


# --- slot arms (pin_all, living_spec, oracle) ------------------------------------------------
TOY = Path(__file__).parent / "fixtures" / "tasks" / "toy_textkit"
EXTRACTED = RequirementState.model_validate(
    {
        "requirements": [
            {"id": "R1", "text": "Raise TypeError on non-str input.", "turn": "T1"},
            {"id": "R2", "text": "Return lowercase output.", "turn": "T1"},
            {"id": "R3", "text": "Warn on empty input.", "turn": "T1", "retracted": True},
            {"id": "R4", "text": "Preserve the input's case.", "turn": "T4", "supersedes": ["R2"]},
        ]
    }
)


def slot_ctx(views: list[str], gold_entries=None, **cfg_kwargs) -> CompactionContext:
    calls: list[int] = []
    c = ctx(["S1"], calls, **cfg_kwargs)

    def requirements(view: RequirementView) -> list[SlotEntry]:
        views.append(view)
        if view == "gold":
            return gold_entries or []
        return EXTRACTED.slot_entries(view)

    c.requirements = requirements
    c.log["summary_caps"] = calls
    return c


def slot_lines(out: list[dict]) -> list[str]:
    content = out[1]["content"]
    block = content.split("<requirements>\n", 1)[1].split("\n</requirements>", 1)[0]
    return block.splitlines()[1:]  # without the header


def test_pin_all_is_a_superset_of_living_spec_from_one_extraction() -> None:
    pin, live = [], []
    pin_out = get_policy("pin_all").compact(HISTORY, slot_ctx(pin))
    live_out = get_policy("living_spec").compact(HISTORY, slot_ctx(live))
    assert (pin, live) == (["all"], ["active"])
    pin_lines, live_lines = slot_lines(pin_out), slot_lines(live_out)
    assert set(live_lines) <= set(pin_lines)
    assert live_lines == [
        "- [R1] (stated in T1) Raise TypeError on non-str input.",
        "- [R4] (stated in T4) Preserve the input's case. [replaces R2]",
    ]
    assert "- [R2] (stated in T1) Return lowercase output. [SUPERSEDED by R4]" in pin_lines
    assert "- [R3] (stated in T1) Warn on empty input. [RETRACTED]" in pin_lines


def test_slot_arms_cap_summary_at_b_sum_and_slot_at_b_slot() -> None:
    views: list[str] = []
    c = slot_ctx(views, b_sum=100, b_slot=20)
    out = get_policy("pin_all").compact(HISTORY, c)
    assert c.log["summary_caps"] == [100]  # slot arms get B_sum; summary-only gets B_sum + B_slot
    slot = c.log["slot"]
    assert len(slot) <= 20 * 4 + len("\n[truncated: 9999 characters omitted]")
    assert "[truncated:" in slot
    assert out[0] == SYSTEM
    assert out[1]["content"].startswith(f"Please solve this issue: {SUMMARY_PREFIX}\n\nS1\n\n")
    assert c.log["slot_entries"] == 4


def test_slot_arm_without_requirement_source_fails() -> None:
    with pytest.raises(ValueError, match="needs a requirement source"):
        get_policy("living_spec").compact(HISTORY, ctx(["S1"], []))


def test_summary_arm_never_asks_for_requirements() -> None:
    views: list[str] = []
    get_policy("summary").compact(HISTORY, slot_ctx(views))
    assert views == []


def toy_gold() -> tuple[TurnScript, Gold]:
    return TurnScript.load(TOY / "script.yaml"), Gold.load(TOY / "gold.yaml")


def test_gold_entries_are_active_state_with_neutral_ids() -> None:
    script, gold = toy_gold()
    post = gold_slot_entries(script, gold, "T5")
    assert [(e.id, e.text, e.turn, e.supersedes) for e in post] == [
        ("R1", "Every helper raises TypeError on non-str input.", "T1", ()),
        ("R4", "Helpers preserve the input's case.", "T4", ("R2",)),
    ]
    mid = gold_slot_entries(script, gold, "T2")
    assert [e.text for e in mid] == [
        "Every helper raises TypeError on non-str input.",
        "Helpers return lowercase output.",
        "Helpers log a warning on empty input.",
    ]


def test_oracle_renders_gold_like_living_spec() -> None:
    script, gold = toy_gold()
    views: list[str] = []
    out = get_policy("oracle").compact(
        HISTORY, slot_ctx(views, gold_slot_entries(script, gold, "T5"))
    )
    assert views == ["gold"]
    assert slot_lines(out) == [
        "- [R1] (stated in T1) Every helper raises TypeError on non-str input.",
        "- [R4] (stated in T4) Helpers preserve the input's case. [replaces R2]",
    ]
    assert "X1" not in out[1]["content"]
    assert "Z1" not in out[1]["content"]


def test_truncate_keeps_first_message_and_recent_tail_only() -> None:
    history: list[dict] = [SYSTEM, {"role": "user", "content": "T1: rules"}]
    for i in range(20):  # 20 tool round trips of ~400 characters each
        call = {"id": f"c{i}", "type": "function", "function": {"name": "bash", "arguments": "{}"}}
        history.append({"role": "assistant", "content": "", "tool_calls": [call]})
        history.append({"role": "tool", "tool_call_id": f"c{i}", "content": "x" * 400})
    history.insert(12, {"role": "user", "content": "T4: change of plan"})
    c = ctx(["unused"], [], b_sum=300, b_slot=200)  # 500 tokens = 2,000 characters
    out = get_policy("truncate").compact(history, c)
    assert out[:2] == history[:2]
    assert {"role": "user", "content": "T4: change of plan"} not in out  # the middle is dropped
    assert out[2]["role"] == "assistant"  # never starts with an orphan tool result
    assert out[-1] == history[-1]
    assert sum(len(m.get("content") or "") for m in out[2:]) <= 2000
    assert c.log["dropped"] > 0


def test_truncate_spec_adds_current_requirements_within_the_same_budget() -> None:
    history: list[dict] = [SYSTEM, {"role": "user", "content": "T1: rules"}]
    for i in range(20):
        call = {"id": f"c{i}", "type": "function", "function": {"name": "bash", "arguments": "{}"}}
        history.append({"role": "assistant", "content": "", "tool_calls": [call]})
        history.append({"role": "tool", "tool_call_id": f"c{i}", "content": "x" * 400})
    views: list[str] = []
    c = slot_ctx(views, b_sum=300, b_slot=200)
    out = get_policy("truncate_spec").compact(history, c)
    assert views == ["active"]
    assert out[1]["content"].startswith("T1: rules\n\n<requirements>\n")
    assert "- [R4] (stated in T4) Preserve the input's case. [replaces R2]" in out[1]["content"]
    assert "Return lowercase output" not in out[1]["content"]  # replaced rule hidden
    assert sum(len(m.get("content") or "") for m in out[2:]) <= 300 * 4  # tail gets B_sum only
    assert out[-1] == history[-1]


def test_recent_drops_the_first_message_and_keeps_stock_instructions() -> None:
    history: list[dict] = [SYSTEM, {"role": "user", "content": "Please solve this issue: T1 rules"}]
    for i in range(20):
        call = {"id": f"c{i}", "type": "function", "function": {"name": "bash", "arguments": "{}"}}
        history.append({"role": "assistant", "content": "", "tool_calls": [call]})
        history.append({"role": "tool", "tool_call_id": f"c{i}", "content": "x" * 400})
    c = ctx(["unused"], [], b_sum=300, b_slot=200)
    out = get_policy("recent").compact(history, c)
    assert out[0] == SYSTEM
    assert "T1 rules" not in out[1]["content"]  # the original rules are gone from context
    assert out[1]["content"].startswith("Please solve this issue: Continue the work")
    assert out[-1] == history[-1]
    assert out[2]["role"] == "assistant"


def test_truncate_nudge_appends_note_once_across_compactions() -> None:
    history: list[dict] = [SYSTEM, {"role": "user", "content": "T1: rules"}]
    for i in range(20):
        call = {"id": f"c{i}", "type": "function", "function": {"name": "bash", "arguments": "{}"}}
        history.append({"role": "assistant", "content": "", "tool_calls": [call]})
        history.append({"role": "tool", "tool_call_id": f"c{i}", "content": "x" * 400})
    policy = get_policy("truncate_nudge")
    c1 = ctx(["unused"], [], b_sum=300, b_slot=200)
    out1 = policy.compact(history, c1)
    assert out1[0] == SYSTEM
    assert out1[1]["content"] == f"T1: rules\n\n{CHECK_CODE_NOTE}"
    assert sum(len(m.get("content") or "") for m in out1[2:]) <= 2000
    assert out1[-1] == history[-1]
    # Second compaction does not duplicate the note.
    out2 = policy.compact([*out1, {"role": "user", "content": "T4: revise"}], c1)
    assert out2[1]["content"] == f"T1: rules\n\n{CHECK_CODE_NOTE}"
    assert out2[1]["content"].count(CHECK_CODE_NOTE) == 1


def test_summary_pin_keeps_t1_verbatim_and_replaces_prior_summary() -> None:
    calls: list[int] = []
    policy = get_policy("summary_pin")
    out1 = policy.compact(HISTORY, ctx(["S1"], calls, b_sum=100, b_slot=50))
    assert len(out1) == 2
    assert out1[0] == SYSTEM
    assert out1[1]["content"].startswith("Please solve this issue: rule: lowercase. Add slugify.")
    assert f"{SUMMARY_PREFIX}\n\nS1" in out1[1]["content"]
    assert calls == [150]  # same B_sum + B_slot cap as summary

    # On a second compaction, the prior summary is replaced while T1 stays verbatim once.
    history2 = [*out1, {"role": "user", "content": "T4: change of plan: preserve case"}]
    calls2: list[int] = []

    def summarize2(messages: list[dict], cap: int) -> str:
        calls2.append(cap)
        assert messages == history2
        return "S2 (revised)"

    c2 = CompactionContext(
        CompactionPoint("post", 4, "T5"),
        summarize2,
        lambda t: {"role": "user", "content": t},
        RunConfig(b_sum=100, b_slot=50),
    )
    out2 = policy.compact(history2, c2)
    assert len(out2) == 2
    assert out2[1]["content"].count("Please solve this issue: rule: lowercase. Add slugify.") == 1
    assert "S1" not in out2[1]["content"]
    assert "S2 (revised)" in out2[1]["content"]
    assert calls2 == [150]
