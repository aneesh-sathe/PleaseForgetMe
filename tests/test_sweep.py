import datetime as dt
import json
import shutil
import threading
from pathlib import Path

import pytest

from pfm.config import RunConfig
from pfm.sweep import (
    MAX_CONSECUTIVE_ERRORS,
    STATE_FILE,
    SweepSpec,
    SweepState,
    Trial,
    TrialResult,
    next_utc,
    plan,
    project,
    read_trial,
    resolve_tasks,
    run_sweep,
)

FIXTURES = Path(__file__).parent / "fixtures"


def spec(**kw) -> SweepSpec:
    base = {"name": "t", "tasks": ["a", "b"], "arms": ["full", "summary"], "budget_usd": 10.0}
    return SweepSpec.model_validate({**base, **kw})


@pytest.fixture
def cfg(tmp_path: Path) -> RunConfig:
    return RunConfig(ledger_path=tmp_path / "ledger.jsonl")


class FakeRunner:
    """Records calls; returns a fixed status and cost per trial."""

    def __init__(self, status: str = "completed", cost: float = 0.1, fail_keys=()) -> None:
        self.calls: list[str] = []
        self.status, self.cost, self.fail_keys = status, cost, set(fail_keys)
        self._lock = threading.Lock()

    def __call__(self, trial: Trial, jobs: Path) -> TrialResult:
        with self._lock:
            self.calls.append(trial.key)
        if trial.key in self.fail_keys:
            raise RuntimeError("harbor crashed")
        return TrialResult(trial.key, self.status, self.cost, str(jobs))


def go(s: SweepSpec, trials, tmp_path: Path, cfg: RunConfig, runner) -> tuple[str, SweepState]:
    state = SweepState(tmp_path / "sweep" / STATE_FILE)
    stop = run_sweep(s, trials, state, cfg, runner, tmp_path / "sweep", lambda _m: None)
    return stop, state


def test_plan_covers_tasks_seeds_arms_and_controls() -> None:
    s = spec(seeds=2, control=True)
    trials = plan(s, ["a", "b"])
    assert len(trials) == 2 * 2 * 2 + 2
    assert len({t.key for t in trials}) == len(trials)
    assert Trial("a", "full", 0, "control") in trials
    assert trials[0].key == "a__full__main__s0"


def test_only_reviewed_tasks_unless_allowed(tmp_path: Path) -> None:
    tasks = tmp_path / "tasks"
    for name, reviewer in (("rev", "someone"), ("unrev", None)):
        shutil.copytree(FIXTURES / "tasks" / "toy_textkit", tasks / name)
        path = tasks / name / "script.yaml"
        text = path.read_text().replace("reviewed_by: aneesh-sathe", f"reviewed_by: {reviewer}")
        path.write_text(text.replace("reviewed_by: None", "reviewed_by: null"))
    assert resolve_tasks(spec(tasks="reviewed"), tasks) == ["rev"]
    with pytest.raises(ValueError, match="unrev is not reviewed"):
        resolve_tasks(spec(tasks=["rev", "unrev"]), tasks)
    assert resolve_tasks(spec(tasks=["unrev"], allow_unreviewed=True), tasks) == ["unrev"]


def test_resume_never_reruns_finished_trials(tmp_path: Path, cfg: RunConfig) -> None:
    s = spec(budget_usd=0.25, est_cost_per_trial_usd=0.1)
    trials = plan(s, ["a", "b"])
    first = FakeRunner()
    stop, _ = go(s, trials, tmp_path, cfg, first)
    assert stop == "sweep_budget"
    assert len(first.calls) == 2  # third would commit 0.3 > 0.25
    # Interrupted here; resume with a bigger budget: only the rest runs, nothing twice.
    s2 = spec(budget_usd=10.0, est_cost_per_trial_usd=0.1)
    second = FakeRunner()
    stop, _ = go(s2, trials, tmp_path, cfg, second)
    assert stop == "done"
    assert set(first.calls).isdisjoint(second.calls)
    assert sorted(first.calls + second.calls) == sorted(t.key for t in trials)
    third = FakeRunner()
    go(s2, trials, tmp_path, cfg, third)
    assert third.calls == []


def test_infra_errors_are_retried_experimental_outcomes_are_not(
    tmp_path: Path, cfg: RunConfig
) -> None:
    s = spec()
    trials = plan(s, ["a"])
    go(s, trials, tmp_path, cfg, FakeRunner(status="context_overflow", fail_keys=[trials[1].key]))
    again = FakeRunner()
    _, state = go(s, trials, tmp_path, cfg, again)
    assert again.calls == [trials[1].key]  # crashed runner -> error -> retried
    assert state.results[trials[0].key].status == "context_overflow"  # kept, not rerun


def test_spend_counts_every_attempt(tmp_path: Path, cfg: RunConfig) -> None:
    state = SweepState(tmp_path / STATE_FILE)
    state.record(TrialResult("k", "error", 0.4, None))
    state.record(TrialResult("k", "completed", 0.3, "d"))
    assert SweepState(tmp_path / STATE_FILE).spent() == pytest.approx(0.7)


def test_parallel_launches_count_in_flight_cost(tmp_path: Path, cfg: RunConfig) -> None:
    s = spec(parallel=2, budget_usd=0.35, est_cost_per_trial_usd=0.1, arms=["full"])
    trials = plan(s, ["a", "b", "c", "d", "e"])
    runner = FakeRunner()
    stop, state = go(s, trials, tmp_path, cfg, runner)
    assert stop == "sweep_budget"
    assert state.spent() <= 0.35 + 1e-9
    assert len(runner.calls) == 3


def test_global_cap_stops_before_launching(tmp_path: Path) -> None:
    cfg = RunConfig(ledger_path=tmp_path / "ledger.jsonl", budget_total_usd=1.0)
    cfg.ledger_path.write_text(json.dumps({"run_id": "old", "cost_usd": 1.2}) + "\n")
    runner = FakeRunner()
    stop, _ = go(spec(), plan(spec(), ["a"]), tmp_path, cfg, runner)
    assert stop == "global_cap"
    assert runner.calls == []


def test_projection_uses_measured_cost_once_available(tmp_path: Path, cfg: RunConfig) -> None:
    s = spec(est_cost_per_trial_usd=0.25, budget_usd=1.0)
    trials = plan(s, ["a", "b"])
    state = SweepState(tmp_path / STATE_FILE)
    p = project(s, trials, state, cfg)
    assert (p.remaining, p.projected_usd, p.fits) == (4, 1.0, True)
    for t in trials[:3]:
        state.record(TrialResult(t.key, "completed", 0.5, "d"))
    p = project(s, trials, state, cfg)
    assert (p.done, p.per_trial_usd, p.projected_usd) == (3, 0.5, 0.5)
    assert not p.fits  # 1.5 spent + 0.5 projected > 1.0


def test_read_trial_parses_the_run_record(tmp_path: Path) -> None:
    assert read_trial(tmp_path, "k").status == "no_result"
    agent = tmp_path / "2026-10-15__12-00-00" / "toy__abc" / "agent"
    agent.mkdir(parents=True)
    run = {"status": "completed", "usage": {"cost_usd": 0.12}}
    (agent / "pfm_run.json").write_text(json.dumps(run))
    r = read_trial(tmp_path, "k")
    assert (r.status, r.cost_usd, r.trial_dir) == ("completed", 0.12, str(agent.parent))


def docker_available() -> bool:
    import subprocess

    if shutil.which("docker") is None:
        return False
    return subprocess.run(["docker", "info"], capture_output=True).returncode == 0


@pytest.mark.docker
@pytest.mark.skipif(not docker_available(), reason="Docker daemon not running")
def test_sweep_end_to_end_resumes_without_rerunning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from minisweagent.models.test_models import make_toolcall_output
    from typer.testing import CliRunner

    from pfm.cli import app

    monkeypatch.chdir(tmp_path)  # sweep state, build, jobs and ledger land here
    submit = "echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT"
    outputs = []
    for i in range(6):
        args = json.dumps({"command": submit})
        call = {"id": f"c{i}", "type": "function", "function": {"name": "bash", "arguments": args}}
        action = {"command": submit, "tool_call_id": f"c{i}"}
        outputs.append(make_toolcall_output(None, [call], [action]))
    fake = tmp_path / "fake.json"
    fake.write_text(json.dumps({"outputs": outputs, "summaries": ["S-MID", "S-POST"]}))
    validation = tmp_path / "validation"
    (validation / "toy_textkit").mkdir(parents=True)
    core = {"pad": ["tests/test_textkit.py::test_pad_width"]}
    (validation / "toy_textkit" / "core.json").write_text(json.dumps(core))
    (tmp_path / "pilot.yaml").write_text(
        f"name: e2e\ntasks: [toy_textkit]\narms: [full, summary]\nbudget_usd: 1.0\n"
        f"fake_model_script: {fake}\n"
    )
    args = ["sweep", "pilot.yaml", "--tasks-dir", str(FIXTURES / "tasks")]
    args += ["--upstream", str(FIXTURES / "upstream"), "--validation", str(validation)]

    dry = CliRunner().invoke(app, [*args, "--dry-run"])
    assert dry.exit_code == 0, dry.output
    assert "trials: 2 total, 0 done, 2 to run" in dry.output

    first = CliRunner().invoke(app, args)
    assert first.exit_code == 0, first.output
    state = [
        json.loads(x) for x in (tmp_path / "runs/sweeps/e2e/state.jsonl").read_text().splitlines()
    ]
    assert sorted((r["key"], r["status"]) for r in state) == [
        ("toy_textkit__full__main__s0", "completed"),
        ("toy_textkit__summary__main__s0", "completed"),
    ]
    events = (tmp_path / "runs/sweeps/e2e/events.csv").read_text().splitlines()
    assert len(events) == 1 + 2 * 3  # header + 3 requirements x 2 trials

    again = CliRunner().invoke(app, args)
    assert again.exit_code == 0, again.output
    assert "start " not in again.output  # nothing ran twice
    assert len((tmp_path / "runs/sweeps/e2e/state.jsonl").read_text().splitlines()) == 2


def test_run_config_reaches_every_trial(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import pfm.sweep as sweep_mod

    seen: list[list[str]] = []
    monkeypatch.setattr(sweep_mod.subprocess, "run", lambda cmd, **_kw: seen.append(cmd))
    config = tmp_path / "run_config.yaml"
    s = spec(run_config={"budget_per_run_usd": 3.0})
    run = sweep_mod.harbor_runner(s, {("a", "main"): tmp_path / "a"}, tmp_path, None, config)
    run(Trial("a", "full", 0), tmp_path / "jobs")
    args = [seen[0][i + 1] for i, a in enumerate(seen[0]) if a == "--ak"]
    assert f"config={config.resolve()}" in args


def test_launch_deadline_stops_new_trials_but_records_in_flight(
    tmp_path: Path, cfg: RunConfig
) -> None:
    s = spec(parallel=2, arms=["full"])
    trials = plan(s, ["a", "b", "c", "d"])
    runner = FakeRunner()
    start = dt.datetime(2026, 10, 19, 23, 0, tzinfo=dt.UTC)
    clock = iter([start, start, start + dt.timedelta(hours=1)])
    state = SweepState(tmp_path / "sweep" / STATE_FILE)
    stop = run_sweep(
        s,
        trials,
        state,
        cfg,
        runner,
        tmp_path / "sweep",
        lambda _m: None,
        launch_until=start + dt.timedelta(minutes=30),
        now=lambda: next(clock),
    )
    assert stop == "window"
    assert len(runner.calls) == 2  # launched before the deadline, then nothing new
    assert len(state.results) == 2  # both in-flight trials still recorded


def test_next_utc_rolls_over_midnight() -> None:
    evening = dt.datetime(2026, 10, 19, 16, 30, tzinfo=dt.UTC)
    assert next_utc("23:30", evening) == dt.datetime(2026, 10, 19, 23, 30, tzinfo=dt.UTC)
    assert next_utc("00:00", evening) == dt.datetime(2026, 10, 20, 0, 0, tzinfo=dt.UTC)
    assert next_utc("16:30", evening) == dt.datetime(2026, 10, 20, 16, 30, tzinfo=dt.UTC)


def test_consecutive_errors_stop_new_launches(tmp_path: Path, cfg: RunConfig) -> None:
    s = spec(parallel=2, arms=["full", "summary"], seeds=3)
    trials = plan(s, ["a", "b"])  # 12 trials
    runner = FakeRunner(status="error", cost=0.0)
    stop, state = go(s, trials, tmp_path, cfg, runner)
    assert stop == "errors"
    assert len(runner.calls) <= MAX_CONSECUTIVE_ERRORS + s.parallel - 1
    assert all(r.status == "error" for r in state.results.values())


def test_a_success_resets_the_error_streak(tmp_path: Path, cfg: RunConfig) -> None:
    s = spec(parallel=1, arms=["full"], seeds=6)
    trials = plan(s, ["a"])
    ok_every_other = {t.key for i, t in enumerate(trials) if i % 2 == 1}

    def runner(trial: Trial, jobs: Path) -> TrialResult:
        status = "completed" if trial.key in ok_every_other else "error"
        return TrialResult(trial.key, status, 0.1, str(jobs))

    stop, _ = go(s, trials, tmp_path, cfg, runner)
    assert stop == "done"
