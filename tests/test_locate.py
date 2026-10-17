import json
from pathlib import Path

import pytest

from pfm.extract import ExtractionError
from pfm.locate import (
    judge_text,
    locate_trial,
    requirement_lines,
    scored_requirements,
    trial_texts,
)
from pfm.schemas import Gold, TurnScript

TOY = Path(__file__).parent / "fixtures" / "tasks" / "toy_textkit"


def toy() -> tuple[TurnScript, Gold]:
    return TurnScript.load(TOY / "script.yaml"), Gold.load(TOY / "gold.yaml")


def make_trial(tmp_path: Path, arm: str, with_snapshot: bool = True) -> Path:
    trial = tmp_path / f"toy__{arm}"
    agent = trial / "agent"
    (agent / "workspace").mkdir(parents=True)
    workspace = []
    if with_snapshot:
        (agent / "workspace" / "post.txt").write_text("NOTES: preserve case")
        workspace = [{"name": "mid"}, {"name": "post", "snapshot": "workspace/post.txt"}]
    (agent / "pfm_run.json").write_text(json.dumps({"arm": arm, "workspace": workspace}))
    messages = [
        {"role": "system", "content": "stock system"},
        {"role": "user", "content": "SUMMARY: helpers lowercase output"},
        {"role": "user", "content": "Add pad", "extra": {"interrupt_type": "UserNewTask"}},
        {"role": "assistant", "content": "later work"},
    ]
    (agent / "mini_trajectory.json").write_text(json.dumps({"messages": messages}))
    return trial


def test_judge_sees_versions_but_not_gold_ids() -> None:
    _, gold = toy()
    lines = requirement_lines(scored_requirements(gold), gold)
    text = "\n".join(lines)
    assert "Current: Helpers preserve the input's case. Outdated: Helpers return lowercase" in text
    assert "Withdrawn feature" in text
    for leak in ("X1", "Z1", "stable", "revised"):
        assert leak not in text


def test_context_is_what_compaction_left_before_the_next_task(tmp_path: Path) -> None:
    script, _ = toy()
    texts = trial_texts(make_trial(tmp_path, "summary"), script)
    assert texts.point == "post"
    assert texts.context == "SUMMARY: helpers lowercase output"
    assert texts.project == "NOTES: preserve case"


def test_locate_labels_and_caches(tmp_path: Path) -> None:
    trial = make_trial(tmp_path, "truncate")
    calls: list[str] = []

    def complete(messages: list[dict]) -> str:
        prompt = messages[0]["content"]
        calls.append(prompt)
        # G1 = R1 (stable), G2 = X1 (pair), G3 = Z1 (withdrawn), in gold order
        if "after compaction" in prompt:
            return json.dumps({"G1": "current", "G2": "outdated", "G3": "outdated"})
        return json.dumps({"G1": "absent", "G2": "current", "G3": "absent"})

    out = locate_trial(trial, TOY, complete)
    assert out["X1"] == {"context": "outdated", "project": "current"}
    assert out["Z1"] == {"context": "outdated", "project": "absent"}
    assert len(calls) == 2
    again = locate_trial(trial, TOY, complete)
    assert again == out
    assert len(calls) == 2  # cached


def test_full_history_context_counts_as_current(tmp_path: Path) -> None:
    trial = make_trial(tmp_path, "full", with_snapshot=False)
    out = locate_trial(trial, TOY, lambda _m: pytest.fail("no judge call needed"))
    assert all(v == {"context": "current", "project": None} for v in out.values())


def test_invalid_judge_replies_fail_after_retries() -> None:
    _, gold = toy()
    reqs = scored_requirements(gold)
    with pytest.raises(ExtractionError, match="after 3 attempts"):
        judge_text("text", "kind", reqs, gold, lambda _m: json.dumps({"G1": "maybe"}))
