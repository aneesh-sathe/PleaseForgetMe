"""Power simulation for paired arm comparisons of an event rate (SPEC §8.3).

Events (e.g. stale-adherence opportunities) are clustered by task with a task-level random effect
shared by both arms. Significance = task-level cluster bootstrap 95% CI of the paired difference
excludes 0. Re-run with pilot base rates at the week-2 gate:

    uv run python analysis/power_sim.py --base-rate 0.2
"""

import argparse

import numpy as np


def logit(p: float) -> float:
    return float(np.log(p / (1 - p)))


def power(
    n_tasks: int,
    events_per_task: int,
    p_a: float,
    p_b: float,
    rng: np.random.Generator,
    task_sd: float = 0.8,
    n_rep: int = 400,
    n_boot: int = 1000,
) -> float:
    hits = 0
    for _ in range(n_rep):
        u = rng.normal(0, task_sd, n_tasks)[:, None]
        pa = 1 / (1 + np.exp(-(logit(p_a) + u)))
        pb = 1 / (1 + np.exp(-(logit(p_b) + u)))
        ya = rng.random((n_tasks, events_per_task)) < pa
        yb = rng.random((n_tasks, events_per_task)) < pb
        diff = ya.mean(1) - yb.mean(1)
        boot = diff[rng.integers(0, n_tasks, (n_boot, n_tasks))].mean(1)
        lo, hi = np.percentile(boot, [2.5, 97.5])
        hits += bool(lo > 0 or hi < 0)
    return hits / n_rep


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-rate", type=float, default=0.20)
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()
    rng = np.random.default_rng(args.seed)
    deltas = (0.10, 0.15, 0.20, 0.30)
    for n_tasks, events in [(24, 3), (24, 4), (16, 3)]:
        row = [power(n_tasks, events, args.base_rate + d, args.base_rate, rng) for d in deltas]
        cells = " ".join(f"+{d:.2f}:{p:.2f}" for d, p in zip(deltas, row, strict=True))
        print(f"tasks={n_tasks} events/task={events} power {cells}")


if __name__ == "__main__":
    main()
