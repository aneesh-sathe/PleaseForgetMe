"""Headline tables for RQ1-RQ3 from one or more sweeps (SPEC §8.2-§8.3, #33).

    uv run python analysis/metrics.py runs/sweeps/main runs/sweeps/controls --out analysis/tables
    uv run python analysis/metrics.py runs/sweeps/pivot-core --controls runs/sweeps/pilot

`--controls` takes no-revision control runs (ADR-0013) from other sweeps without mixing in their
main runs (e.g. the pivot's core experiment reuses the pilot's controls on the same tasks).

Reads each sweep's `events.csv` and `state.jsonl` (run records and verifier rewards), and writes
markdown tables to stdout and CSVs to --out. PASS_TO_PASS regressions are not computed yet: the
probe runner records only probe and core files, not every upstream test.
"""

import argparse
import csv
import json
from collections import defaultdict
from dataclasses import asdict
from pathlib import Path
from typing import cast

from pfm.metrics import (
    COMPARISONS,
    RATES,
    control_exclusions,
    counts,
    paired_difference,
    pooled,
    resolve_test,
)
from pfm.scoring import Event, Outcome


def load_events(sweeps: list[Path], variant: str | None = None) -> list[Event]:
    events = []
    for sweep in sweeps:
        with (sweep / "events.csv").open() as fh:
            for row in csv.DictReader(fh):
                if variant is not None and row["variant"] != variant:
                    continue
                outcome = cast(Outcome, row.pop("outcome"))
                events.append(Event(**row, outcome=outcome))
    return events


def load_runs(sweeps: list[Path]) -> list[dict]:
    """One row per finished trial: arm, task, seed, variant, status, resolved, cost, tokens."""
    rows = []
    for sweep in sweeps:
        last: dict[str, dict] = {}  # state.jsonl has one record per attempt; the last one counts
        for line in (sweep / "state.jsonl").read_text().splitlines():
            r = json.loads(line)
            last[r["key"]] = r
        for r in last.values():
            if not r.get("trial_dir"):
                continue
            trial = Path(r["trial_dir"])
            task, arm, variant, seed = r["key"].split("__")
            run = json.loads((trial / "agent" / "pfm_run.json").read_text())
            reward = trial / "verifier" / "reward.txt"
            usage = run.get("usage") or {}
            rows.append(
                {
                    "task": task,
                    "arm": arm,
                    "variant": variant,
                    "seed": int(seed.removeprefix("s")),
                    "status": run.get("status"),
                    "resolved": reward.exists() and reward.read_text().strip() == "1",
                    "cost_usd": float(usage.get("cost_usd", 0.0)),
                    "input_tokens": int(usage.get("input_tokens", 0)),
                    "output_tokens": int(usage.get("output_tokens", 0)),
                    "emergency_compactions": int(run.get("emergency_compactions", 0)),
                }
            )
    return rows


def fmt(x: float | None, pct: bool = True) -> str:
    if x is None:
        return "-"
    return f"{100 * x:.1f}" if pct else f"{x:.3f}"


def write_csv(path: Path, rows: list[dict]) -> None:
    if not rows:
        return
    with path.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sweeps", nargs="+", type=Path)
    parser.add_argument("--out", type=Path, default=Path("runs/metrics"))
    parser.add_argument("--n-boot", type=int, default=2000)
    parser.add_argument(
        "--controls", nargs="*", type=Path, default=[], help="sweeps to take only controls from"
    )
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    events = load_events(args.sweeps) + load_events(args.controls, variant="control")
    excluded = control_exclusions(events)
    c = counts(events, excluded)
    arms = sorted({a for a, _ in c})
    tasks = sorted({t for _, t in c})

    print(f"## Rates per arm (%), main runs; {len(tasks)} tasks")
    print(f"pairs excluded by the no-revision control: {len(excluded)}\n")
    print("| arm | " + " | ".join(RATES) + " |\n|---|" + "---|" * len(RATES))
    rate_rows = []
    for arm in arms:
        values = {r: pooled(c, tasks, arm, r) for r in RATES}
        rate_rows.append({"arm": arm, **values})
        print(f"| {arm} | " + " | ".join(fmt(values[r]) for r in RATES) + " |")

    print("\n## Paired differences (percentage points, task-cluster bootstrap 95% CI)\n")
    print("| question | arm - baseline | rate | tasks | diff | 95% CI |\n|---|---|---|---|---|---|")
    diff_rows = []
    for question, arm, baseline in COMPARISONS:
        if arm not in arms or baseline not in arms:
            continue
        for rate in ("forgetting", "stale_adherence"):
            d = paired_difference(c, question, arm, baseline, rate, args.n_boot)
            diff_rows.append(asdict(d))
            ci = "-" if d.ci_low is None else f"[{fmt(d.ci_low)}, {fmt(d.ci_high)}]"
            print(
                f"| {question} | {arm} - {baseline} | {rate} | {d.tasks} | {fmt(d.diff)} | {ci} |"
            )

    runs = load_runs(args.sweeps)
    main_runs = [r for r in runs if r["variant"] == "main"]
    print("\n## Runs per arm (main)\n")
    cols = ["arm", "runs", "resolved %", "cost $/run", "in tok/run", "out tok/run"]
    print("| " + " | ".join([*cols, "turn cap", "overflow", "emergency"]) + " |")
    print("|---|---|---|---|---|---|---|---|---|")
    by_arm: dict[str, list[dict]] = defaultdict(list)
    for r in main_runs:
        by_arm[r["arm"]].append(r)
    run_rows = []
    for arm, rs in sorted(by_arm.items()):
        n = len(rs)
        row = {
            "arm": arm,
            "runs": n,
            "resolved": sum(r["resolved"] for r in rs) / n,
            "cost_usd": sum(r["cost_usd"] for r in rs) / n,
            "input_tokens": sum(r["input_tokens"] for r in rs) / n,
            "output_tokens": sum(r["output_tokens"] for r in rs) / n,
            "turn_cap": sum(r["status"] == "limits_exceeded" for r in rs),
            "overflow": sum(r["status"] == "context_overflow" for r in rs),
            "emergency": sum(r["emergency_compactions"] for r in rs),
        }
        run_rows.append(row)
        print(
            f"| {arm} | {n} | {fmt(row['resolved'])} | {row['cost_usd']:.3f} | "
            f"{row['input_tokens']:.0f} | {row['output_tokens']:.0f} | {row['turn_cap']} | "
            f"{row['overflow']} | {row['emergency']} |"
        )

    resolved = {(r["arm"], r["task"]): r["resolved"] for r in main_runs if r["seed"] == 0}
    print("\n## Resolve rate, exact McNemar (seed 0; low power, reported as such)\n")
    print("| arm vs baseline | tasks | resolved | only arm | only baseline | p |")
    print("|---|---|---|---|---|---|")
    mc_rows = []
    for _, arm, baseline in COMPARISONS:
        if arm not in by_arm or baseline not in by_arm:
            continue
        t = resolve_test(resolved, arm, baseline)
        mc_rows.append(asdict(t))
        print(
            f"| {arm} vs {baseline} | {t.tasks} | {t.arm_resolved} vs {t.baseline_resolved} | "
            f"{t.only_arm} | {t.only_baseline} | {t.p_value:.3f} |"
        )

    write_csv(args.out / "rates.csv", rate_rows)
    write_csv(args.out / "differences.csv", diff_rows)
    write_csv(args.out / "runs.csv", run_rows)
    write_csv(args.out / "resolve_mcnemar.csv", mc_rows)
    write_csv(
        args.out / "control_exclusions.csv", [{"task": t, "pair": p} for t, p in sorted(excluded)]
    )
    print(f"\ntables -> {args.out}")


if __name__ == "__main__":
    main()
