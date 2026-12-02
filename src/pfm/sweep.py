"""Sweeps: tasks x arms x seeds (plus the no-revision control) on one laptop (SPEC §9, #30).

A sweep is a YAML spec. Each trial is one Harbor run (`pfm.cli.harbor_command`). Finished trials
are appended to `runs/sweeps/<name>/state.jsonl`; a re-run skips every trial with a terminal
record, so a completed (paid) trial never runs twice. Only infrastructure errors are retried.

Budget: before each launch the sweep checks its own recorded spend plus an estimate for trials in
flight against `budget_usd`, and stops launching when the global ledger reaches the global cap
(each run's BudgetGuard also enforces both caps on every call).

Errors: after `MAX_CONSECUTIVE_ERRORS` trials in a row end in `error` (e.g. the provider refuses
every call because a key limit was reached), no new trial starts; the next run retries them.

Time: `launch_until` (a UTC deadline) stops new launches so paid runs stay inside DeepSeek's
off-peak window; trials in flight finish, and the next run resumes the rest.
"""

import datetime as dt
import json
import subprocess
import threading
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

from pfm.config import RunConfig
from pfm.llm import UsageLedger
from pfm.schemas import TurnScript

SWEEPS_DIR = Path("runs/sweeps")
STATE_FILE = "state.jsonl"
RETRIED = {"error", "no_result"}
"""Trial outcomes that a resumed sweep runs again (infrastructure, not experimental, failures)."""


class SweepSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(pattern=r"^[A-Za-z0-9._-]+$")
    tasks: list[str] | Literal["reviewed"]
    arms: list[
        Literal[
            "full",
            "summary",
            "truncate",
            "recent",
            "truncate_spec",
            "truncate_nudge",
            "summary_pin",
            "pin_all",
            "living_spec",
            "oracle",
        ]
    ] = Field(min_length=1)
    seeds: int = Field(default=1, ge=1)
    control: bool = False
    """Also run the no-revision control (full arm, seed 0) per task (ADR-0013)."""
    distance: bool = False
    """Pressure test: run the main trials on the distance variant (`TurnScript.with_distance`)."""
    allow_unreviewed: bool = False
    """Pilots and dry runs only: the main sweep uses reviewed tasks (SPEC §7.3)."""
    model: str | None = None
    provider: str | None = None
    parallel: int = Field(default=2, ge=1, le=4)
    budget_usd: float = Field(gt=0)
    est_cost_per_trial_usd: float = Field(default=0.25, gt=0)
    """Projection until this sweep has its own measurements (SPEC §9: ~$51 for ~200 runs)."""
    fake_model_script: Path | None = None
    """$0 runs with the stock scripted model (tests and flow checks)."""
    run_config: dict = Field(default_factory=dict)
    """RunConfig overrides for every trial (e.g. budget_per_run_usd)."""

    @classmethod
    def load(cls, path: Path) -> "SweepSpec":
        return cls.model_validate(yaml.safe_load(path.read_text()))


@dataclass(frozen=True)
class Trial:
    task_id: str
    arm: str
    seed: int
    variant: Literal["main", "control", "distance"] = "main"

    @property
    def key(self) -> str:
        return f"{self.task_id}__{self.arm}__{self.variant}__s{self.seed}"


@dataclass
class TrialResult:
    key: str
    status: str
    """pfm run status (completed, context_overflow, budget_exceeded, ...), or no_result/error."""
    cost_usd: float
    trial_dir: str | None


RunTrial = Callable[[Trial, Path], TrialResult]
"""(trial, jobs dir for this trial) -> result. Injected so tests need no Harbor or model."""


def resolve_tasks(spec: SweepSpec, tasks_dir: Path) -> list[str]:
    names = sorted(p.name for p in tasks_dir.iterdir()) if spec.tasks == "reviewed" else spec.tasks
    out = []
    for name in names:
        reviewed = TurnScript.load(tasks_dir / name / "script.yaml").reviewed_by is not None
        if reviewed or (spec.tasks != "reviewed" and spec.allow_unreviewed):
            out.append(name)
        elif spec.tasks != "reviewed":
            raise ValueError(f"{name} is not reviewed (set allow_unreviewed for a pilot)")
    return out


def plan(spec: SweepSpec, tasks: list[str]) -> list[Trial]:
    variant: Literal["main", "distance"] = "distance" if spec.distance else "main"
    trials = [
        Trial(task, arm, seed, variant)
        for task in tasks
        for seed in range(spec.seeds)
        for arm in spec.arms
    ]
    if spec.control:
        trials += [Trial(task, "full", 0, "control") for task in tasks]
    return trials


class SweepState:
    """Append-only record of finished trials; the last record for a key wins."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.Lock()
        self.results: dict[str, TrialResult] = {}
        self._spent = 0.0  # every attempt, including failed ones that were retried
        if path.exists():
            for line in path.read_text().splitlines():
                if line.strip():
                    r = TrialResult(**json.loads(line))
                    self.results[r.key] = r
                    self._spent += r.cost_usd

    def done(self, trial: Trial) -> bool:
        r = self.results.get(trial.key)
        return r is not None and r.status not in RETRIED

    def spent(self) -> float:
        return self._spent

    def mean_cost(self) -> float | None:
        costs = [r.cost_usd for r in self.results.values() if r.status not in RETRIED]
        return sum(costs) / len(costs) if len(costs) >= 3 else None

    def record(self, result: TrialResult) -> None:
        with self._lock:
            self.results[result.key] = result
            self._spent += result.cost_usd
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a") as fh:
                fh.write(json.dumps(asdict(result)) + "\n")


@dataclass
class Projection:
    total: int
    done: int
    remaining: int
    per_trial_usd: float
    projected_usd: float
    sweep_spent_usd: float
    sweep_budget_usd: float
    global_spent_usd: float
    global_cap_usd: float

    def lines(self) -> list[str]:
        return [
            f"trials: {self.total} total, {self.done} done, {self.remaining} to run",
            f"projected: ${self.projected_usd:.2f} (${self.per_trial_usd:.3f}/trial)",
            f"sweep: ${self.sweep_spent_usd:.2f} spent of ${self.sweep_budget_usd:.2f}",
            f"global: ${self.global_spent_usd:.2f} spent of ${self.global_cap_usd:.2f}",
        ]

    @property
    def fits(self) -> bool:
        return (
            self.sweep_spent_usd + self.projected_usd <= self.sweep_budget_usd
            and self.global_spent_usd + self.projected_usd <= self.global_cap_usd
        )


def global_spent(cfg: RunConfig) -> float:
    return UsageLedger(cfg.ledger_path, "sweep", cfg).global_cost()


def project(spec: SweepSpec, trials: list[Trial], state: SweepState, cfg: RunConfig) -> Projection:
    remaining = [t for t in trials if not state.done(t)]
    per_trial = state.mean_cost() or spec.est_cost_per_trial_usd
    return Projection(
        total=len(trials),
        done=len(trials) - len(remaining),
        remaining=len(remaining),
        per_trial_usd=per_trial,
        projected_usd=per_trial * len(remaining),
        sweep_spent_usd=state.spent(),
        sweep_budget_usd=spec.budget_usd,
        global_spent_usd=global_spent(cfg),
        global_cap_usd=cfg.budget_total_usd,
    )


MAX_CONSECUTIVE_ERRORS = 3


def run_sweep(
    spec: SweepSpec,
    trials: list[Trial],
    state: SweepState,
    cfg: RunConfig,
    run_trial: RunTrial,
    sweep_dir: Path,
    log: Callable[[str], None] = print,
    launch_until: dt.datetime | None = None,
    now: Callable[[], dt.datetime] = lambda: dt.datetime.now(dt.UTC),
) -> str:
    """Run every trial not yet done, `spec.parallel` at a time. Returns why it stopped:
    `done`, `sweep_budget`, `global_cap`, `window` (`launch_until` passed), or `errors`
    (`MAX_CONSECUTIVE_ERRORS` trials in a row ended in `error`)."""
    queue = [t for t in trials if not state.done(t)]
    in_flight: dict[Future[TrialResult], Trial] = {}
    stop = "done"
    error_streak = 0
    with ThreadPoolExecutor(max_workers=spec.parallel) as pool:
        while queue or in_flight:
            while queue and len(in_flight) < spec.parallel and stop == "done":
                per_trial = state.mean_cost() or spec.est_cost_per_trial_usd
                committed = state.spent() + per_trial * (len(in_flight) + 1)
                if error_streak >= MAX_CONSECUTIVE_ERRORS:
                    stop = "errors"
                elif launch_until is not None and now() >= launch_until:
                    stop = "window"
                elif committed > spec.budget_usd:
                    stop = "sweep_budget"
                elif global_spent(cfg) >= cfg.budget_total_usd:
                    stop = "global_cap"
                else:
                    trial = queue.pop(0)
                    log(f"start {trial.key}")
                    jobs = sweep_dir / "jobs" / trial.key
                    in_flight[pool.submit(run_trial, trial, jobs)] = trial
            if not in_flight:
                break
            finished, _ = wait(in_flight, return_when=FIRST_COMPLETED)
            for future in finished:
                trial = in_flight.pop(future)
                try:
                    result = future.result()
                except Exception as e:  # a crashed runner is an infrastructure error
                    result = TrialResult(trial.key, "error", 0.0, None)
                    log(f"{trial.key}: runner failed: {e}")
                state.record(result)
                error_streak = error_streak + 1 if result.status == "error" else 0
                log(f"done  {trial.key}: {result.status} ${result.cost_usd:.4f}")
    return stop


def next_utc(hhmm: str, now: dt.datetime) -> dt.datetime:
    """The next time the UTC clock reads `hhmm` ("HH:MM") after `now`."""
    hour, minute = (int(x) for x in hhmm.split(":"))
    at = now.astimezone(dt.UTC).replace(hour=hour, minute=minute, second=0, microsecond=0)
    return at if at > now else at + dt.timedelta(days=1)


def read_trial(jobs: Path, key: str) -> TrialResult:
    """The result of the newest Harbor trial under `jobs` (one trial per job)."""
    records = sorted(jobs.glob("*/*/agent/pfm_run.json"), key=lambda p: p.stat().st_mtime)
    if not records:
        return TrialResult(key, "no_result", 0.0, None)
    record = json.loads(records[-1].read_text())
    cost = float((record.get("usage") or {}).get("cost_usd", 0.0))
    return TrialResult(key, record.get("status", "error"), cost, str(records[-1].parents[1]))


def harbor_runner(
    spec: SweepSpec,
    task_paths: dict[tuple[str, str], Path],
    tasks_dir: Path,
    env_file: Path | None,
    config_path: Path | None = None,
) -> RunTrial:
    """Runs one trial as `harbor run` (the same command as `pfm run`), logging to the job dir."""
    from pfm.cli import harbor_command

    def run(trial: Trial, jobs: Path) -> TrialResult:
        jobs.mkdir(parents=True, exist_ok=True)
        gold = tasks_dir / trial.task_id / "gold.yaml" if trial.arm == "oracle" else None
        cmd = harbor_command(
            task_paths[(trial.task_id, trial.variant)],
            arm=trial.arm,
            jobs_dir=jobs,
            model=spec.model,
            provider=spec.provider,
            fake_model_script=spec.fake_model_script,
            env_file=env_file,
            seed=trial.seed,
            gold_path=gold,
            config_path=config_path,
        )
        with (jobs / "harbor.log").open("w") as fh:
            subprocess.run(cmd, stdout=fh, stderr=subprocess.STDOUT, check=False)
        return read_trial(jobs, trial.key)

    return run
