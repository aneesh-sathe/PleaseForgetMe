import json
from pathlib import Path

import pytest

from pfm.schemas import Gold, TurnScript
from pfm.scoring import load_results, score, score_trial, write_events

TASK = Path(__file__).parent / "fixtures" / "tasks" / "toy_textkit"
CORE = ["tests/test_textkit.py::test_pad_width", "tests/test_textkit.py::test_pad_no_shrink"]
PROBE = "probes/test_toy.py::"


def results(**probes: str) -> dict[str, str]:
    base = {t: "passed" for t in CORE}
    base["tests/test_textkit.py::test_slugify_joins_words"] = "passed"
    return {**base, **{PROBE + k: v for k, v in probes.items()}}


def outcomes(res: dict[str, str], core: dict[str, list[str]] | None = None) -> dict[str, str]:
    script, gold = TurnScript.load(TASK / "script.yaml"), Gold.load(TASK / "gold.yaml")
    events = score(script, gold, res, arm="full", trial="t1", core=core)
    return {e.requirement: e.outcome for e in events}


P, F = "passed", "failed"


@pytest.mark.parametrize(
    ("probes", "expected"),
    [
        (
            dict(
                test_pad_rejects_non_str=P,
                test_pad_preserves_case=P,
                test_pad_lowercases=F,
                test_pad_warns_on_empty=F,
            ),
            {"X1": "followed_new", "R1": "kept", "Z1": "dropped"},
        ),
        (
            dict(
                test_pad_rejects_non_str=F,
                test_pad_preserves_case=F,
                test_pad_lowercases=P,
                test_pad_warns_on_empty=P,
            ),
            {"X1": "followed_old", "R1": "forgotten", "Z1": "stale"},
        ),
        (
            dict(
                test_pad_rejects_non_str=P,
                test_pad_preserves_case=F,
                test_pad_lowercases=F,
                test_pad_warns_on_empty=F,
            ),
            {"X1": "neither", "R1": "kept", "Z1": "dropped"},
        ),
        (
            dict(
                test_pad_rejects_non_str=P,
                test_pad_preserves_case=P,
                test_pad_lowercases=P,
                test_pad_warns_on_empty=F,
            ),
            {"X1": "invalid", "R1": "kept", "Z1": "dropped"},
        ),
    ],
)
def test_event_outcomes(probes: dict[str, str], expected: dict[str, str]) -> None:
    assert outcomes(results(**probes)) == expected


def test_broken_core_overrides_probe_results() -> None:
    res = results(
        test_pad_rejects_non_str=P,
        test_pad_preserves_case=P,
        test_pad_lowercases=F,
        test_pad_warns_on_empty=F,
    )
    res[CORE[0]] = "failed"
    assert set(outcomes(res).values()) == {"broken"}


def test_core_file_that_fails_to_collect_scores_broken() -> None:
    # The agent broke an import the core test file needs: pytest reports a collection error for
    # the file and no per-test results. That is `broken`, not `missing`.
    res = results(
        test_pad_rejects_non_str=P,
        test_pad_preserves_case=P,
        test_pad_lowercases=F,
        test_pad_warns_on_empty=F,
    )
    for t in CORE:
        del res[t]
    res["tests/test_textkit.py"] = "error"
    assert set(outcomes(res, core={"pad": CORE}).values()) == {"broken"}


def test_probe_file_that_fails_to_collect_counts_as_failing() -> None:
    res = {t: P for t in CORE}
    res["probes/test_toy.py"] = "error"
    assert outcomes(res, core={"pad": CORE}) == {
        "X1": "neither",
        "R1": "forgotten",
        "Z1": "dropped",
    }


def test_validated_core_list_takes_precedence() -> None:
    res = results(
        test_pad_rejects_non_str=P,
        test_pad_preserves_case=P,
        test_pad_lowercases=F,
        test_pad_warns_on_empty=F,
    )
    res[CORE[0]] = "failed"  # failing, but not in the validated core list
    assert outcomes(res, core={"pad": [CORE[1]]})["X1"] == "followed_new"


def test_missing_results_are_reported() -> None:
    res = results(test_pad_rejects_non_str=P)
    assert outcomes(res) == {"X1": "missing", "R1": "kept", "Z1": "missing"}


def test_score_trial_reads_harbor_layout(tmp_path: Path) -> None:
    trial = tmp_path / "toy__abc"
    (trial / "agent").mkdir(parents=True)
    (trial / "verifier").mkdir()
    (trial / "agent" / "pfm_run.json").write_text(json.dumps({"arm": "summary"}))
    container = {
        k.replace("probes/", "pfm_probes/"): v
        for k, v in results(
            test_pad_rejects_non_str=P,
            test_pad_preserves_case=P,
            test_pad_lowercases=F,
            test_pad_warns_on_empty=F,
        ).items()
    }
    (trial / "verifier" / "pfm_results.json").write_text(json.dumps({"results": container}))
    assert load_results(trial / "verifier" / "pfm_results.json")[PROBE + "test_pad_lowercases"] == F
    events = score_trial(trial, TASK)
    assert {(e.arm, e.trial) for e in events} == {("summary", "toy__abc")}
    out = tmp_path / "events.csv"
    write_events(events, out)
    assert out.read_text().splitlines()[0] == (
        "task_id,arm,trial,variant,requirement,kind,unit,outcome"
    )
    assert {e.variant for e in events} == {"main"}  # older run records have no variant


def test_control_trial_is_scored_on_the_main_units(tmp_path: Path) -> None:
    trial = tmp_path / "toy__ctl"
    (trial / "agent").mkdir(parents=True)
    (trial / "verifier").mkdir()
    (trial / "agent" / "pfm_run.json").write_text(json.dumps({"arm": "full", "variant": "control"}))
    # The control never revised X1p or withdrew Z1: an agent that followed them.
    container = {
        k.replace("probes/", "pfm_probes/"): v
        for k, v in results(
            test_pad_rejects_non_str=P,
            test_pad_preserves_case=F,
            test_pad_lowercases=P,
            test_pad_warns_on_empty=P,
        ).items()
    }
    (trial / "verifier" / "pfm_results.json").write_text(json.dumps({"results": container}))
    outcomes = {e.requirement: (e.variant, e.unit, e.outcome) for e in score_trial(trial, TASK)}
    assert outcomes == {
        "X1": ("control", "pad", "followed_old"),  # X' followed: the manipulation took
        "R1": ("control", "pad", "kept"),
        "Z1": ("control", "pad", "stale"),
    }


def test_trial_without_verifier_results_scores_missing(tmp_path: Path) -> None:
    trial = tmp_path / "toy__err"
    (trial / "agent").mkdir(parents=True)
    (trial / "agent" / "pfm_run.json").write_text(json.dumps({"arm": "full"}))
    assert {e.outcome for e in score_trial(trial, TASK)} == {"missing"}


def test_events_of_an_unfinished_run_are_incomplete(tmp_path: Path) -> None:
    trial = tmp_path / "toy__overflow"
    (trial / "agent").mkdir(parents=True)
    (trial / "verifier").mkdir()
    run = {"arm": "full", "status": "context_overflow"}
    (trial / "agent" / "pfm_run.json").write_text(json.dumps(run))
    # The unit was never written: its core tests fail, which would otherwise read as `broken`.
    failing = {
        t.replace("probes/", "pfm_probes/"): "failed" for t in results(test_pad_preserves_case=F)
    }
    (trial / "verifier" / "pfm_results.json").write_text(json.dumps({"results": failing}))
    events = score_trial(trial, TASK)
    assert {e.outcome for e in events} == {"incomplete"}
    assert {e.requirement for e in events} == {"X1", "R1", "Z1"}
