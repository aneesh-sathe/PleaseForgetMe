import copy
import shutil
from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

from pfm.schemas import (
    Gold,
    Requirement,
    TurnScript,
    gold_active_state,
    validate_static,
)

TOY = Path(__file__).parent / "fixtures" / "tasks" / "toy_textkit"


@pytest.fixture
def raw() -> tuple[dict[str, Any], dict[str, Any]]:
    script = yaml.safe_load((TOY / "script.yaml").read_text())
    gold = yaml.safe_load((TOY / "gold.yaml").read_text())
    return script, gold


@pytest.fixture
def task_dir(tmp_path: Path) -> Path:
    dest = tmp_path / "toy_textkit"
    shutil.copytree(TOY, dest)
    return dest


def build(script: dict[str, Any], gold: dict[str, Any]) -> tuple[TurnScript, Gold]:
    return TurnScript.model_validate(script), Gold.model_validate(gold)


def req(gold: dict[str, Any], req_id: str) -> dict[str, Any]:
    return next(r for r in gold["requirements"] if r["id"] == req_id)


def test_toy_fixture_is_valid(task_dir: Path) -> None:
    report = validate_static(
        TurnScript.load(task_dir / "script.yaml"), Gold.load(task_dir / "gold.yaml"), task_dir
    )
    assert report.errors == []
    assert "1 revision pairs (target 4)" in report.warnings


def test_compaction_points_are_positioned_between_turns(raw) -> None:
    script, _ = build(*raw)
    points = script.compaction_points
    assert [(p.name, p.n_before, p.after_turn) for p in points] == [
        ("mid", 2, "T2"),
        ("post", 4, "T5"),
    ]


def test_wire_round_trip(raw) -> None:
    script, _ = build(*raw)
    assert TurnScript.from_wire(script.to_wire()) == script


def test_wire_rejects_missing_header(raw) -> None:
    script, _ = build(*raw)
    with pytest.raises(ValueError, match="not a pfm turn script"):
        TurnScript.from_wire(script.model_dump_json())


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda s: s["turns"].insert(0, {"compact": "early"}), "first item must be a user turn"),
        (lambda s: s["turns"].append({"compact": "late"}), "last item must be a user turn"),
        (lambda s: s["turns"].insert(3, {"compact": "again"}), "consecutive compaction"),
        (lambda s: s["turns"][1].update(id="T1"), "duplicate turn ids"),
        (lambda s: s["turns"][0].update(id="turn1"), "should match pattern"),
        (lambda s: s.update(extra_field=1), "Extra inputs are not permitted"),
    ],
)
def test_script_structure_errors(raw, mutate, message: str) -> None:
    script = copy.deepcopy(raw[0])
    mutate(script)
    with pytest.raises(ValidationError, match=message):
        TurnScript.model_validate(script)


@pytest.mark.parametrize(
    ("req_id", "change", "message"),
    [
        ("R1", {"supersedes": "X1p"}, "kind 'stable' must not set 'supersedes'"),
        ("X1", {"xprime_patch": None}, "kind 'revised_new' requires 'xprime_patch'"),
        ("X1p", {"superseded_by": None}, "kind 'revised_old' requires 'superseded_by'"),
        ("Z1", {"retracted_at": None}, "kind 'retracted' requires 'retracted_at'"),
        ("R1", {"probes": []}, "at least 1 item"),
        ("R1", {"alt_patch": None}, "kind 'stable' requires 'alt_patch'"),
        ("Z1", {"alt_patch": None}, "kind 'retracted' requires 'alt_patch'"),
        ("X1", {"alt_patch": "alt/X1.patch"}, "kind 'revised_new' must not set 'alt_patch'"),
    ],
)
def test_requirement_kind_rules(raw, req_id: str, change: dict[str, Any], message: str) -> None:
    data = {**req(raw[1], req_id), **change}
    with pytest.raises(ValidationError, match=message):
        Requirement.model_validate(data)


def mutate_and_validate(raw, task_dir: Path, mutate) -> list[str]:
    script, gold = copy.deepcopy(raw[0]), copy.deepcopy(raw[1])
    mutate(script, gold, task_dir)
    return validate_static(*build(script, gold), task_dir).errors


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda s, g, d: s.update(task_id="other"), "does not match directory"),
        (lambda s, g, d: (d / "gold.patch").unlink(), "missing gold.patch"),
        (lambda s, g, d: (d / "xprime" / "X1.patch").unlink(), "xprime patch"),
        (lambda s, g, d: (d / "alt" / "R1.patch").unlink(), "alt patch 'alt/R1.patch' not found"),
        (lambda s, g, d: (d / "probes" / "test_toy.py").unlink(), "authored probe file"),
        (lambda s, g, d: g["units"].update(pad="T9"), "unknown turn T9"),
        (lambda s, g, d: req(g, "R1")["probes"][0].update(unit="nope"), "unknown unit 'nope'"),
        (lambda s, g, d: g["core_tests"].update(nope=["x::y"]), "core_tests refers to unknown"),
        (lambda s, g, d: req(g, "X1").update(supersedes="R1"), "supersedes must name"),
        (lambda s, g, d: req(g, "Z1").update(retracted_at="T1"), "retracted_at must come after"),
        (
            lambda s, g, d: s.update(turns=[t for t in s["turns"] if t.get("compact") != "mid"]),
            "no compaction point between X1p and X1",
        ),
        (
            lambda s, g, d: g["units"].update(pad="T5"),
            "needs a probe on a unit requested after a compaction",
        ),
    ],
)
def test_static_validation_errors(raw, task_dir: Path, mutate, message: str) -> None:
    errors = mutate_and_validate(raw, task_dir, mutate)
    assert any(message in e for e in errors), errors


def test_unreviewed_task_warns(raw, task_dir: Path) -> None:
    script, gold = copy.deepcopy(raw[0]), raw[1]
    script["reviewed_by"] = None
    report = validate_static(*build(script, gold), task_dir)
    assert report.ok
    assert any("reviewed_by" in w for w in report.warnings)


@pytest.mark.parametrize(
    ("upto", "expected"),
    [
        ("T1", ["R1", "X1p", "Z1"]),
        ("T2", ["R1", "X1p", "Z1"]),
        ("T4", ["R1", "X1"]),
        ("T6", ["R1", "X1"]),
    ],
)
def test_gold_active_state(raw, upto: str, expected: list[str]) -> None:
    script, gold = build(*raw)
    assert [r.id for r in gold_active_state(script, gold, upto)] == expected


def test_revision_pairs(raw) -> None:
    _, gold = build(*raw)
    assert [(old.id, new.id) for old, new in gold.revision_pairs()] == [("X1p", "X1")]


def test_control_drops_revision_turns_and_collapses_markers() -> None:
    script = TurnScript.load(TOY / "script.yaml")
    gold = Gold.load(TOY / "gold.yaml")
    assert gold.revision_turns() == {"T4"}
    control = script.control(gold)
    assert control.variant == "control"
    assert [t.id for t in control.user_turns] == ["T1", "T2", "T5", "T6"]
    assert [p.name for p in control.compaction_points] == ["mid", "post"]
    assert TurnScript.from_wire(control.to_wire()) == control


def test_control_collapses_adjacent_markers() -> None:
    script = TurnScript.model_validate(
        {
            "task_id": "t",
            "upstream_path": "t",
            "turns": [
                {"id": "T1", "user": "a"},
                {"compact": "mid"},
                {"id": "T4", "user": "revise"},
                {"compact": "post"},
                {"id": "T6", "user": "b"},
            ],
        }
    )
    gold = Gold.load(TOY / "gold.yaml")  # X1 is introduced at T4
    control = script.control(gold)
    assert [t.id for t in control.user_turns] == ["T1", "T6"]
    assert [(p.name, p.after_turn) for p in control.compaction_points] == [("post", "T1")]


def test_revision_turns_must_hold_only_revisions(task_dir: Path) -> None:
    task = task_dir
    gold_path = task / "gold.yaml"
    gold_path.write_text(gold_path.read_text().replace("pad: T6", "pad: T4"))
    report = validate_static(TurnScript.load(task / "script.yaml"), Gold.load(gold_path), task)
    assert any("requested in revision turn T4" in e for e in report.errors)


def test_authored_script_must_be_main(task_dir: Path) -> None:
    task = task_dir
    path = task / "script.yaml"
    path.write_text(path.read_text().replace("reviewed_by: aneesh-sathe", "variant: control"))
    report = validate_static(TurnScript.load(path), Gold.load(task / "gold.yaml"), task)
    assert any("script.variant must be 'main'" in e for e in report.errors)


def test_distance_adds_neutral_work_and_compressions_before_the_scored_units() -> None:
    from pfm.schemas import FILLER_TURNS

    script = TurnScript.load(TOY / "script.yaml")
    far = script.with_distance()
    assert far.variant == "distance"
    order = [getattr(t, "id", None) or f"[{t.compact}]" for t in far.turns]  # type: ignore[union-attr]
    assert order == [
        "T1", "T2", "[mid]", "T4", "T5", "[post]",
        "T91", "[distance1]", "T92", "[distance2]", "T93", "[distance3]", "T6",
    ]  # fmt: skip
    assert [t.user for t in far.user_turns if t.id.startswith("T9")] == list(FILLER_TURNS)
    assert TurnScript.from_wire(far.to_wire()) == far
