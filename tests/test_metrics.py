import json
import subprocess
import sys
from pathlib import Path

import pytest

from pfm.metrics import (
    control_exclusions,
    counts,
    mcnemar_exact,
    paired_difference,
    pooled,
    resolve_test,
)
from pfm.scoring import Event, Outcome, write_events

REPO = Path(__file__).parents[1]


def ev(task: str, arm: str, req: str, kind: str, outcome: Outcome, variant: str = "main") -> Event:
    return Event(task, arm, f"{task}-{arm}", variant, req, kind, "u", outcome)


def task_events(task: str, arm: str, stale: bool, forgot: bool) -> list[Event]:
    return [
        ev(task, arm, "X1", "revised_new", "followed_old" if stale else "followed_new"),
        ev(task, arm, "Z1", "retracted", "stale" if stale else "dropped"),
        ev(task, arm, "R1", "stable", "forgotten" if forgot else "kept"),
        ev(task, arm, "R2", "stable", "kept"),
    ]


def test_control_exclusions_follow_adr_0013() -> None:
    events = [
        ev("a", "full", "X1", "revised_new", "followed_old", "control"),  # X' followed: keep
        ev("a", "full", "X2", "revised_new", "neither", "control"),  # X' ignored: exclude
        ev("b", "full", "X1", "revised_new", "followed_new", "control"),  # prior toward X
        ev("c", "full", "X1", "revised_new", "followed_old"),  # main run: irrelevant here
    ]
    assert control_exclusions(events) == {("a", "X2"), ("b", "X1")}


def test_rates_pool_events_and_drop_excluded_pairs() -> None:
    events = task_events("a", "summary", stale=True, forgot=True)
    events += [ev("a", "summary", "X2", "revised_new", "followed_old")]
    events += [ev("a", "summary", "X3", "revised_new", "broken")]
    c = counts(events, excluded={("a", "X2")})
    assert pooled(c, ["a"], "summary", "forgetting") == 0.5
    assert pooled(c, ["a"], "summary", "stale_adherence") == 1.0  # X1 + Z1; X2 excluded
    assert c[("summary", "a")]["stale_excluded"] == 1
    assert pooled(c, ["a"], "summary", "broken") == pytest.approx(1 / 6)
    assert pooled(c, ["a"], "full", "forgetting") is None


def test_paired_difference_on_identical_tasks_has_a_tight_ci() -> None:
    events = []
    for t in "abcdef":
        events += task_events(t, "summary", stale=True, forgot=False)
        events += task_events(t, "full", stale=False, forgot=False)
    c = counts(events, set())
    d = paired_difference(c, "RQ1", "summary", "full", "stale_adherence", n_boot=200)
    assert (d.tasks, d.diff, d.ci_low, d.ci_high) == (6, 1.0, 1.0, 1.0)


def test_paired_difference_ci_brackets_a_mixed_effect() -> None:
    events = []
    for i, t in enumerate("abcdefghij"):
        events += task_events(t, "summary", stale=i % 2 == 0, forgot=False)
        events += task_events(t, "full", stale=False, forgot=False)
    c = counts(events, set())
    d = paired_difference(c, "RQ1", "summary", "full", "stale_adherence", n_boot=500)
    assert d.diff == pytest.approx(0.5)
    assert d.ci_low is not None
    assert d.ci_high is not None
    assert d.ci_low < 0.5 < d.ci_high
    assert d.ci_low >= 0.0


def test_only_tasks_with_both_arms_are_compared() -> None:
    events = task_events("a", "summary", True, False) + task_events("b", "full", False, False)
    d = paired_difference(counts(events, set()), "RQ1", "summary", "full", "forgetting")
    assert (d.tasks, d.diff) == (0, None)


def test_mcnemar_exact() -> None:
    assert mcnemar_exact(0, 0) == 1.0
    assert mcnemar_exact(0, 6) == pytest.approx(2 / 64)
    assert mcnemar_exact(3, 3) == 1.0
    assert mcnemar_exact(1, 7) == mcnemar_exact(7, 1)


def test_resolve_test_counts_discordant_tasks() -> None:
    resolved = {
        ("summary", "a"): True,
        ("full", "a"): True,
        ("summary", "b"): False,
        ("full", "b"): True,
        ("summary", "c"): False,
        ("full", "c"): True,
        ("summary", "d"): True,  # no full run for d
    }
    t = resolve_test(resolved, "summary", "full")
    assert (t.tasks, t.arm_resolved, t.baseline_resolved, t.only_arm, t.only_baseline) == (
        3,
        1,
        3,
        0,
        2,
    )


def test_metrics_script_on_a_synthetic_sweep(tmp_path: Path) -> None:
    sweep = tmp_path / "sweep"
    sweep.mkdir()
    events, state = [], []
    for t in "abc":
        for arm, stale in (("summary", True), ("full", False)):
            events += task_events(t, arm, stale, forgot=False)
            trial = sweep / "jobs" / f"{t}-{arm}" / "trial"
            (trial / "agent").mkdir(parents=True)
            (trial / "verifier").mkdir()
            run = {"status": "completed", "usage": {"cost_usd": 0.2, "input_tokens": 1000}}
            (trial / "agent" / "pfm_run.json").write_text(json.dumps(run))
            (trial / "verifier" / "reward.txt").write_text("1" if arm == "full" else "0")
            key = f"{t}__{arm}__main__s0"
            state.append(
                {"key": key, "status": "completed", "cost_usd": 0.2, "trial_dir": str(trial)}
            )
    write_events(events, sweep / "events.csv")
    (sweep / "state.jsonl").write_text("\n".join(json.dumps(s) for s in state) + "\n")
    out = tmp_path / "tables"
    proc = subprocess.run(
        [sys.executable, str(REPO / "analysis" / "metrics.py"), str(sweep), "--out", str(out)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert "| RQ1 | summary - full | stale_adherence | 3 | 100.0 | [100.0, 100.0] |" in proc.stdout
    assert "| summary vs full | 3 | 0 vs 3 | 0 | 3 | 0.250 |" in proc.stdout
    assert (out / "differences.csv").exists()


def test_incomplete_events_stay_out_of_every_rate() -> None:
    events = task_events("a", "full", stale=False, forgot=False)
    events += [ev("a", "full", "X2", "revised_new", "incomplete")]
    c = counts(events, set())
    assert c[("full", "a")]["incomplete"] == 1
    assert pooled(c, ["a"], "full", "broken") == 0.0
    assert c[("full", "a")]["events"] == 4


def test_uninformative_control_events_do_not_exclude_a_pair() -> None:
    events = [
        ev("a", "full", "X1", "revised_new", "broken", "control"),  # unit failed its basic tests
        ev("a", "full", "X1", "revised_new", "followed_old", "control"),  # X' followed elsewhere
        ev("a", "full", "X2", "revised_new", "missing", "control"),  # nothing known
    ]
    assert control_exclusions(events) == set()


def test_controls_from_another_sweep_exclude_pairs_without_adding_main_runs(
    tmp_path: Path,
) -> None:
    core, pilot = tmp_path / "core", tmp_path / "pilot"
    for d in (core, pilot):
        d.mkdir()
        (d / "state.jsonl").write_text("")
    write_events(
        task_events("a", "truncate", stale=True, forgot=False)
        + task_events("a", "summary", stale=False, forgot=False),
        core / "events.csv",
    )
    write_events(
        [
            ev("a", "full", "X1", "revised_new", "followed_new", "control"),  # X1' ignored
            *task_events("a", "summary", stale=True, forgot=True),  # pilot main: not counted
        ],
        pilot / "events.csv",
    )
    out = tmp_path / "tables"
    cmd = [sys.executable, str(REPO / "analysis" / "metrics.py"), str(core), "--out", str(out)]
    proc = subprocess.run([*cmd, "--controls", str(pilot)], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    assert "pairs excluded by the no-revision control: 1" in proc.stdout
    assert "| summary | 0.0 | 0.0 | 0.0 |" in proc.stdout  # the pilot's stale summary is ignored
    assert "| H2 | truncate - summary | stale_adherence | 1 | 100.0 |" in proc.stdout


def test_a_retried_trial_counts_once_with_its_final_record(tmp_path: Path) -> None:
    sweep = tmp_path / "sweep"
    sweep.mkdir()
    state = []
    for attempt, (status, reward, cost) in enumerate(
        (("error", "0", 0.0), ("completed", "1", 0.3))
    ):
        trial = sweep / "jobs" / f"attempt{attempt}"
        (trial / "agent").mkdir(parents=True)
        (trial / "verifier").mkdir()
        run = {"status": status, "usage": {"cost_usd": cost}}
        (trial / "agent" / "pfm_run.json").write_text(json.dumps(run))
        (trial / "verifier" / "reward.txt").write_text(reward)
        key = "a__full__main__s0"
        state.append({"key": key, "status": status, "cost_usd": cost, "trial_dir": str(trial)})
    (sweep / "state.jsonl").write_text("\n".join(json.dumps(s) for s in state) + "\n")
    write_events(task_events("a", "full", stale=False, forgot=False), sweep / "events.csv")
    script = str(REPO / "analysis" / "metrics.py")
    proc = subprocess.run(
        [sys.executable, script, str(sweep), "--out", str(tmp_path / "t")],
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, proc.stderr
    assert "| full | 1 | 100.0 | 0.300 |" in proc.stdout
