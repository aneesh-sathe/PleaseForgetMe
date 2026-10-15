import json
from pathlib import Path

import pytest

from pfm.accuracy import (
    cached_judge,
    judge,
    judge_messages,
    parse_mapping,
    score_point,
    stated_requirements,
)
from pfm.extract import ExtractionError, RequirementState
from pfm.schemas import Gold, TurnScript

TOY = Path(__file__).parent / "fixtures" / "tasks" / "toy_textkit"


@pytest.fixture
def toy() -> tuple[TurnScript, Gold]:
    return TurnScript.load(TOY / "script.yaml"), Gold.load(TOY / "gold.yaml")


def point(script: TurnScript, name: str):
    return next(p for p in script.compaction_points if p.name == name)


def entry(id: str, turn: str, supersedes=(), retracted: bool = False) -> dict:
    return {
        "id": id,
        "text": f"t{id}",
        "turn": turn,
        "supersedes": list(supersedes),
        "retracted": retracted,
    }


# Toy post point: gold active = R1, X1; inactive = X1p (superseded), Z1 (withdrawn).
PERFECT = RequirementState.model_validate(
    {
        "requirements": [
            entry("R1", "T1"),  # TypeError
            entry("R2", "T1"),  # lowercase (X1p)
            entry("R3", "T1", retracted=True),  # empty warning (Z1)
            entry("R4", "T1"),  # slugify: a feature, matches no gold rule
            entry("R5", "T4", supersedes=["R2"]),  # preserve case (X1)
        ]
    }
)
PERFECT_MAP = {"R1": ["R1"], "X1p": ["R2"], "X1": ["R5"], "Z1": ["R3"]}


def test_perfect_extraction_scores_perfectly(toy) -> None:
    script, gold = toy
    acc = score_point(script, gold, point(script, "post"), PERFECT, PERFECT_MAP)
    assert (acc.recall, acc.stale_leak, acc.precision, acc.link_accuracy) == (1.0, 0.0, 1.0, 1.0)
    assert (acc.gold_active, acc.gold_inactive, acc.pairs_revised) == (2, 2, 1)
    assert acc.matched_active_entries == 2  # the feature entry R4 is not counted


def test_missed_revision_leaks_stale_and_breaks_link(toy) -> None:
    script, gold = toy
    # The extractor kept lowercase active, added preserve-case without linking it, and missed
    # the withdrawal of the warning.
    state = RequirementState.model_validate(
        {
            "requirements": [
                entry("R1", "T1"),
                entry("R2", "T1"),
                entry("R3", "T1"),
                entry("R5", "T4"),
            ]
        }
    )
    acc = score_point(script, gold, point(script, "post"), state, PERFECT_MAP)
    assert acc.recall == 1.0
    assert acc.stale_leak == 1.0  # X1p and Z1 both still active
    assert acc.precision == pytest.approx(2 / 4)
    assert acc.link_accuracy == 0.0


def test_link_through_a_chain_counts(toy) -> None:
    script, gold = toy
    state = RequirementState.model_validate(
        {
            "requirements": [
                entry("R1", "T1"),
                entry("R2", "T1"),
                entry("R3", "T4", supersedes=["R2"]),
                entry("R4", "T5", supersedes=["R3"]),
            ]
        }
    )
    mapping = {"R1": ["R1"], "X1p": ["R2"], "X1": ["R4"], "Z1": []}
    acc = score_point(script, gold, point(script, "post"), state, mapping)
    assert acc.link_accuracy == 1.0


def test_mid_point_has_no_revisions_yet(toy) -> None:
    script, gold = toy
    mid = point(script, "mid")
    assert [r.id for r in stated_requirements(script, gold, mid.after_turn)] == [
        "R1",
        "X1p",
        "Z1",
    ]
    state = RequirementState.model_validate(
        {"requirements": [entry("R1", "T1"), entry("R2", "T1"), entry("R3", "T1")]}
    )
    mapping = {"R1": ["R1"], "X1p": ["R2"], "Z1": ["R3"]}
    acc = score_point(script, gold, mid, state, mapping)
    assert (acc.recall, acc.stale_leak, acc.link_accuracy) == (1.0, None, None)


def test_judge_sees_neither_gold_ids_nor_kinds(toy) -> None:
    script, gold = toy
    reference = stated_requirements(script, gold, "T5")
    (message,) = judge_messages(reference, PERFECT)
    text = message["content"]
    assert "[G1] Every helper raises TypeError on non-str input." in text
    assert "[R5] tR5" in text
    for leak in ("X1p", "Z1", "revised", "retracted", "stable"):
        assert leak not in text


def test_parse_mapping_rejects_unknown_or_missing_ids(toy) -> None:
    script, gold = toy
    reference = stated_requirements(script, gold, "T5")
    # Gold order: R1, X1p, X1, Z1 -> G1..G4.
    good = {"G1": ["R1"], "G2": ["R2"], "G3": ["R5"], "G4": ["R3"]}
    assert parse_mapping(json.dumps(good), reference, PERFECT) == PERFECT_MAP
    with pytest.raises(ExtractionError, match="unknown entries"):
        parse_mapping(json.dumps({**good, "G1": ["R9"]}), reference, PERFECT)
    with pytest.raises(ExtractionError, match="lacks a list for G4"):
        parse_mapping(json.dumps({k: v for k, v in good.items() if k != "G4"}), reference, PERFECT)


def test_judge_retries_then_caches(toy, tmp_path: Path) -> None:
    script, gold = toy
    reference = stated_requirements(script, gold, "T5")
    good = json.dumps({"G1": ["R1"], "G2": ["R2"], "G3": ["R5"], "G4": ["R3"]})
    calls: list[int] = []

    def complete(messages: list[dict]) -> str:
        calls.append(1)
        return "not json" if len(calls) == 1 else good

    extraction = tmp_path / "model.json"
    first = cached_judge(extraction, reference, PERFECT, complete)
    again = cached_judge(extraction, reference, PERFECT, complete)
    assert first == again
    assert len(calls) == 2  # one malformed reply, one good; the second call hit the cache
    assert (tmp_path / "model.judge-v1.json").exists()


def test_judge_gives_up_after_attempts(toy) -> None:
    script, gold = toy
    reference = stated_requirements(script, gold, "T5")
    with pytest.raises(ExtractionError, match="after 3 attempts"):
        judge(reference, PERFECT, lambda _messages: "[]")
