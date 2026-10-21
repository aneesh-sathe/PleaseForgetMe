"""How many tasks do the pivot's claims need? (#15, ADR-0019)

The keep-first effect is not uniform across tasks: in the core experiment it was about 75 points on
tomlkit and sqlite-utils and zero on httpx. So instead of one effect size, simulate the scale-up's
new tasks as a mix of responders (keep-first raises stale adherence by `effect`, sd `effect_sd`)
and non-responders (no effect), with responder share `q`, and keep the 3 core tasks at their
observed counts. Each new task gets one run per condition with `events` scorable rule changes.
The claim is the task-cluster bootstrap 95% CI of keep-first minus summary (SPEC §8.3).

    uv run python analysis/sample_size.py
"""

import argparse

import numpy as np

# Core experiment (2026-10-21), rule changes: (outdated followed, scorable) per task.
CORE_KEEP_FIRST = [(15, 16), (0, 13), (11, 15)]  # tomlkit, httpx, sqlite-utils
CORE_SUMMARY = [(2, 11), (0, 13), (0, 17)]
CORE_FULL = [(2, 16), (0, 16), (0, 17)]


def bootstrap_ci(
    num_a: np.ndarray, den_a: np.ndarray, num_b: np.ndarray, den_b: np.ndarray, rng, n_boot: int
) -> tuple[float, float, float]:
    """Pooled rate difference a - b with tasks resampled together (as `pfm.metrics`)."""
    n = len(num_a)
    idx = rng.integers(0, n, (n_boot, n))
    diff = num_a[idx].sum(1) / den_a[idx].sum(1) - num_b[idx].sum(1) / den_b[idx].sum(1)
    est = num_a.sum() / den_a.sum() - num_b.sum() / den_b.sum()
    lo, hi = np.percentile(diff, [2.5, 97.5])
    return float(est), float(lo), float(hi)


def keep_first_vs_summary(
    n_new: int, q: float, effect: float, effect_sd: float, base: float, events: int, rng, n_rep: int
) -> tuple[float, float, float]:
    """P(CI excludes 0), P(CI excludes 0 and estimate >= 30 points), median CI width."""
    excl, big, widths = 0, 0, []
    core_a = np.array(CORE_KEEP_FIRST, dtype=float)
    core_b = np.array(CORE_SUMMARY, dtype=float)
    for _ in range(n_rep):
        responds = rng.random(n_new) < q
        eff = np.where(responds, np.clip(rng.normal(effect, effect_sd, n_new), 0, 1 - base), 0.0)
        a = rng.binomial(events, np.clip(base + eff, 0, 1))
        b = rng.binomial(events, base, n_new)
        num_a = np.concatenate([core_a[:, 0], a])
        den_a = np.concatenate([core_a[:, 1], np.full(n_new, events)])
        num_b = np.concatenate([core_b[:, 0], b])
        den_b = np.concatenate([core_b[:, 1], np.full(n_new, events)])
        est, lo, hi = bootstrap_ci(num_a, den_a, num_b, den_b, rng, 1000)
        excl += lo > 0
        big += est >= 0.30 and lo > 0
        widths.append(hi - lo)
    return excl / n_rep, big / n_rep, float(np.median(widths))


def summary_vs_full(n_new: int, base: float, task_sd: float, events: int, rng, n_rep: int):
    """Equivalence (H1): P(95% CI of summary - full lies within +-5 points), median CI width."""
    inside, widths = 0, []
    core_a = np.array(CORE_SUMMARY, dtype=float)
    core_b = np.array(CORE_FULL, dtype=float)
    for _ in range(n_rep):
        p = np.clip(rng.normal(base, task_sd, n_new), 0, 1)  # same per-task rate in both arms
        a, b = rng.binomial(events, p), rng.binomial(events, p)
        num_a = np.concatenate([core_a[:, 0], a])
        den_a = np.concatenate([core_a[:, 1], np.full(n_new, events)])
        num_b = np.concatenate([core_b[:, 0], b])
        den_b = np.concatenate([core_b[:, 1], np.full(n_new, events)])
        _, lo, hi = bootstrap_ci(num_a, den_a, num_b, den_b, rng, 1000)
        inside += lo > -0.05 and hi < 0.05
        widths.append(hi - lo)
    return inside / n_rep, float(np.median(widths))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--effect", type=float, default=0.75, help="responder effect (core: ~0.75)")
    parser.add_argument("--effect-sd", type=float, default=0.15)
    parser.add_argument("--base", type=float, default=0.05, help="summary stale rate (core: 5%%)")
    parser.add_argument("--events", type=int, default=7, help="scorable rule changes per run")
    parser.add_argument("--reps", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()
    rng = np.random.default_rng(args.seed)

    print("## H2: keep-first minus summary (3 core tasks as observed + new tasks, 1 run each)\n")
    print("P1 = 95% CI excludes 0; P2 = also estimate >= 30 points; W = median CI width\n")
    print("| new tasks (total) | share of tasks with the effect | P1 | P2 | W |")
    print("|---|---|---|---|---|")
    for n_new in (9, 15, 21):
        for q in (0.33, 0.5, 0.67, 0.9):
            p1, p2, w = keep_first_vs_summary(
                n_new, q, args.effect, args.effect_sd, args.base, args.events, rng, args.reps
            )
            print(f"| {n_new} ({n_new + 3}) | {q:.0%} | {p1:.2f} | {p2:.2f} | {100 * w:.0f} pts |")

    print("\n## H1: summary minus full within +-5 points (equivalence), true difference 0\n")
    print("| new tasks (total) | P(CI within +-5) | median CI width |\n|---|---|---|")
    for n_new in (9, 15, 21):
        p, w = summary_vs_full(n_new, args.base, 0.05, args.events, rng, args.reps)
        print(f"| {n_new} ({n_new + 3}) | {p:.2f} | {100 * w:.0f} pts |")


if __name__ == "__main__":
    main()
