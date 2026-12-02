"""Headline metrics from scored events and run records (SPEC §8.2-§8.3, #33).

Rates are pooled over events (numerator and denominator summed across tasks). Paired arm
differences use a task-level cluster bootstrap: tasks are resampled with replacement and both arms'
pooled rates are recomputed on the same resample. Resolve rates are compared with an exact McNemar
test on per-task outcomes of seed 0.
"""

import math
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass

import numpy as np

from pfm.scoring import Event

STALE = {"followed_old", "stale"}
FRESH = {"followed_new", "neither", "dropped"}
"""Non-broken revision/retraction outcomes that are not stale."""

COMPARISONS: list[tuple[str, str, str]] = [
    ("RQ1", "summary", "full"),
    ("RQ2", "pin_all", "summary"),
    ("RQ2", "living_spec", "summary"),
    ("RQ2", "living_spec", "pin_all"),
    ("RQ3", "oracle", "living_spec"),
    # Pivot hypotheses (PROPOSAL-v2 §4, ADR-0017): summary vs full is H1 (RQ1 above).
    ("H2", "truncate", "summary"),
    ("H4", "recent", "truncate"),
    ("H5", "truncate_spec", "truncate"),
    ("H5", "truncate_spec", "summary"),
    # Follow-up mechanism and realism tests (ADR-0021, #142, #143).
    ("H6", "truncate_nudge", "truncate"),
    ("H6", "truncate_nudge", "summary"),
    ("H7", "summary_pin", "summary"),
    ("H7", "summary_pin", "truncate"),
]
"""(question, arm, baseline): differences are arm minus baseline. A comparison is reported only
when both arms ran."""


def control_exclusions(events: Iterable[Event]) -> set[tuple[str, str]]:
    """(task, X id) pairs whose X' was not followed in the no-revision control (ADR-0013).

    Only events that show the agent's choice count: `followed_old` (X' followed, the only version
    stated in the control) against `followed_new` or `neither`. A `broken`, `missing`, `invalid`
    or `incomplete` control event says nothing about X'. A pair with no informative control event
    is not excluded (reported as unchecked instead)."""
    followed: dict[tuple[str, str], bool] = {}
    for e in events:
        if e.variant != "control" or e.kind != "revised_new":
            continue
        if e.outcome not in ("followed_old", "followed_new", "neither"):
            continue
        key = (e.task_id, e.requirement)
        followed[key] = followed.get(key, True) and e.outcome == "followed_old"
    return {k for k, ok in followed.items() if not ok}


def counts(events: Iterable[Event], excluded: set[tuple[str, str]]) -> dict:
    """Per (arm, task): numerators and denominators of every rate."""
    out: dict[tuple[str, str], dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for e in events:
        if e.variant != "main":
            continue
        c = out[(e.arm, e.task_id)]
        if e.outcome == "incomplete":  # run stopped early: reported, never in a rate
            c["incomplete"] += 1
            continue
        c["events"] += 1
        c["broken"] += e.outcome == "broken"
        c["missing"] += e.outcome == "missing"
        if e.kind == "stable" and e.outcome in ("kept", "forgotten"):
            c["forget_den"] += 1
            c["forget_num"] += e.outcome == "forgotten"
        elif e.kind in ("revised_new", "retracted") and e.outcome in STALE | FRESH:
            if (e.task_id, e.requirement) in excluded:
                c["stale_excluded"] += 1
                continue
            c["stale_den"] += 1
            c["stale_num"] += e.outcome in STALE
    return out


RATES = {
    "forgetting": ("forget_num", "forget_den"),
    "stale_adherence": ("stale_num", "stale_den"),
    "broken": ("broken", "events"),
}


def pooled(c: dict, tasks: Iterable[str], arm: str, rate: str) -> float | None:
    num_key, den_key = RATES[rate]
    num = sum(c.get((arm, t), {}).get(num_key, 0) for t in tasks)
    den = sum(c.get((arm, t), {}).get(den_key, 0) for t in tasks)
    return num / den if den else None


@dataclass(frozen=True)
class Difference:
    question: str
    arm: str
    baseline: str
    rate: str
    tasks: int
    arm_rate: float | None
    baseline_rate: float | None
    diff: float | None
    ci_low: float | None
    ci_high: float | None


def paired_difference(
    c: dict,
    question: str,
    arm: str,
    baseline: str,
    rate: str,
    n_boot: int = 2000,
    seed: int = 0,
) -> Difference:
    """Pooled-rate difference arm - baseline over tasks that ran both arms, with a task-cluster
    bootstrap 95% CI."""
    tasks = sorted({t for (a, t) in c if a == arm} & {t for (a, t) in c if a == baseline})
    a, b = pooled(c, tasks, arm, rate), pooled(c, tasks, baseline, rate)
    if a is None or b is None:
        return Difference(question, arm, baseline, rate, len(tasks), a, b, None, None, None)
    rng = np.random.default_rng(seed)
    diffs = []
    for _ in range(n_boot):
        sample = [tasks[i] for i in rng.integers(0, len(tasks), len(tasks))]
        sa, sb = pooled(c, sample, arm, rate), pooled(c, sample, baseline, rate)
        if sa is not None and sb is not None:
            diffs.append(sa - sb)
    low, high = (float(x) for x in np.percentile(diffs, [2.5, 97.5])) if diffs else (None, None)
    return Difference(question, arm, baseline, rate, len(tasks), a, b, a - b, low, high)


def mcnemar_exact(b: int, c: int) -> float:
    """Two-sided exact McNemar p-value from the discordant counts b and c."""
    n = b + c
    if n == 0:
        return 1.0
    tail = sum(math.comb(n, k) for k in range(min(b, c) + 1)) / 2**n
    return min(1.0, 2 * tail)


@dataclass(frozen=True)
class ResolveTest:
    arm: str
    baseline: str
    tasks: int
    arm_resolved: int
    baseline_resolved: int
    only_arm: int
    only_baseline: int
    p_value: float


def resolve_test(resolved: dict[tuple[str, str], bool], arm: str, baseline: str) -> ResolveTest:
    """`resolved`: (arm, task) -> verifier reward 1 on seed 0 of the main variant."""
    tasks = sorted(
        {t for (a, t) in resolved if a == arm} & {t for (a, t) in resolved if a == baseline}
    )
    pa = [resolved[(arm, t)] for t in tasks]
    pb = [resolved[(baseline, t)] for t in tasks]
    only_a = sum(x and not y for x, y in zip(pa, pb, strict=True))
    only_b = sum(y and not x for x, y in zip(pa, pb, strict=True))
    return ResolveTest(
        arm, baseline, len(tasks), sum(pa), sum(pb), only_a, only_b, mcnemar_exact(only_a, only_b)
    )
