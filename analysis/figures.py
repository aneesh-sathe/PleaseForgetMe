"""Figures for the workshop paper and the course report (#35).

    uv run python analysis/figures.py runs/sweeps/pivot-core runs/sweeps/pivot-scaleup \
        --controls runs/sweeps/pilot --second-model runs/sweeps/second-model

Writes to `analysis/figures/` (PDF for the paper, PNG for slides) plus the numbers behind each
figure as CSV:
1. `rates`: stale adherence and forgetting per condition, task-cluster bootstrap 95% CIs.
2. `context`: outdated rule followed by what the compressed context held (rule changes,
   compressed conditions), with labels flagged by the consistency check dropped (ADR-0018).
3. `models` (with `--second-model`): outdated rule followed per condition for both models, on the
   second model's tasks only; each model's pairs are excluded by its own no-revision control.
No model calls: rule-location labels and flags must already be cached (`rule_location.py`,
`locate_consistency.py`).
"""

import argparse
import csv
import json
from collections import defaultdict
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from pfm.locate import LOCATE_PROMPT_VERSION
from pfm.metrics import control_exclusions
from pfm.scoring import Event

OUT = Path(__file__).parent / "figures"
ARMS = [
    ("full", "Full history"),
    ("summary", "Summary"),
    ("summary_pin", "Summary + pinned msg 1"),
    ("truncate", "Keep-first cut-off"),
    ("truncate_nudge", "Keep-first + nudge"),
    ("recent", "Recent-only cut-off"),
    ("truncate_spec", "Keep-first + list"),
]
STALE, FRESH = {"followed_old", "stale"}, {"followed_new", "dropped", "neither"}
LABELS = [
    ("current", "Current\nonly"),
    ("both", "Both\nversions"),
    ("outdated", "Outdated\nonly"),
    ("absent", "Neither"),
]
INK, ACCENT, SECONDARY, MUTED = "#2B1F20", "#881C1C", "#2B4C7E", "#B9A9A6"


def load_events(sweeps: list[Path], variant: str | None = None) -> list[dict]:
    rows = []
    for sweep in sweeps:
        for r in csv.DictReader((sweep / "events.csv").open()):
            if variant is None or r["variant"] == variant:
                rows.append({**r, "sweep": sweep})
    return rows


def rate_ci(per_task: dict[str, list[int]], rng, n_boot: int = 4000) -> tuple[float, float, float]:
    """Pooled rate with a task-cluster bootstrap 95% CI; per_task = task -> [num, den]."""
    tasks = [t for t, (_, d) in per_task.items() if d]
    num = np.array([per_task[t][0] for t in tasks], float)
    den = np.array([per_task[t][1] for t in tasks], float)
    idx = rng.integers(0, len(tasks), (n_boot, len(tasks)))
    boot = num[idx].sum(1) / den[idx].sum(1)
    lo, hi = np.percentile(boot, [2.5, 97.5])
    return float(num.sum() / den.sum()), float(lo), float(hi)


def style() -> None:
    plt.rcParams.update(
        {
            "font.family": "serif",
            "font.size": 8,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "axes.edgecolor": INK,
            "axes.labelcolor": INK,
            "xtick.color": INK,
            "ytick.color": INK,
            "pdf.fonttype": 42,
        }
    )


def save(fig, name: str) -> None:
    OUT.mkdir(exist_ok=True)
    fig.savefig(OUT / f"{name}.pdf", bbox_inches="tight")
    fig.savefig(OUT / f"{name}.png", bbox_inches="tight", dpi=200)
    plt.close(fig)


Counts = dict[str, dict[str, list[int]]]  # arm -> task -> [errors, scorable events]


def count_errors(events: list[dict], excluded: set) -> tuple[Counts, Counts]:
    """Stale adherence and forgetting counts per arm and task, main runs only."""
    stale: Counts = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    forgot: Counts = defaultdict(lambda: defaultdict(lambda: [0, 0]))
    for e in events:
        if e["variant"] != "main":
            continue
        if e["kind"] in ("revised_new", "retracted") and e["outcome"] in STALE | FRESH:
            if (e["task_id"], e["requirement"]) in excluded:
                continue
            c = stale[e["arm"]][e["task_id"]]
            c[0] += e["outcome"] in STALE
            c[1] += 1
        elif e["kind"] == "stable" and e["outcome"] in ("kept", "forgotten"):
            c = forgot[e["arm"]][e["task_id"]]
            c[0] += e["outcome"] == "forgotten"
            c[1] += 1
    return stale, forgot


def fig_rates(events: list[dict], excluded: set, rng) -> None:
    stale, forgot = count_errors(events, excluded)
    rows = []
    for arm, label in ARMS:
        if not stale[arm] and not forgot[arm]:
            continue
        s, f = rate_ci(stale[arm], rng), rate_ci(forgot[arm], rng)
        rows.append(
            {
                "arm": arm,
                "label": label,
                "stale": s[0],
                "stale_lo": s[1],
                "stale_hi": s[2],
                "forgetting": f[0],
                "forget_lo": f[1],
                "forget_hi": f[2],
            }
        )
    with (OUT / "rates.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    fig, ax = plt.subplots(figsize=(3.4, 0.36 * len(rows) + 0.35))
    y = np.arange(len(rows))[::-1]
    h = 0.36
    for i, (key, lo, hi, color, name) in enumerate(
        [
            ("stale", "stale_lo", "stale_hi", ACCENT, "Outdated rule followed"),
            ("forgetting", "forget_lo", "forget_hi", MUTED, "Current rule forgotten"),
        ]
    ):
        vals = np.array([r[key] for r in rows]) * 100
        err = np.array([[r[key] - r[lo], r[hi] - r[key]] for r in rows]).T * 100
        ax.barh(
            y + (h / 2 if i == 0 else -h / 2),
            vals,
            h,
            xerr=err,
            color=color,
            label=name,
            error_kw={"elinewidth": 0.6, "capsize": 1.5, "ecolor": INK},
        )
    ax.set_yticks(y, [r["label"] for r in rows])
    ax.set_xlim(0, 100)
    ax.set_xlabel("% of checks (95% CI over tasks)")
    ax.legend(frameon=False, loc="lower right", fontsize=7)
    save(fig, "rates")


def fig_context(sweeps: list[Path]) -> None:
    counts = {k: [0, 0] for k, _ in LABELS}
    for sweep in sweeps:
        trials = {}
        last: dict[str, dict] = {}
        for line in (sweep / "state.jsonl").read_text().splitlines():
            r = json.loads(line)
            last[r["key"]] = r
        for r in last.values():
            if r.get("status") == "completed":
                trials[Path(r["trial_dir"]).name] = Path(r["trial_dir"])
        for e in csv.DictReader((sweep / "events.csv").open()):
            trial = trials.get(e["trial"])
            if (
                trial is None
                or e["arm"] == "full"
                or e["kind"] not in ("revised_new", "retracted")
                or e["outcome"] not in STALE | FRESH
            ):
                continue
            labels = trial / "agent" / f"locate.{LOCATE_PROMPT_VERSION}.json"
            flags = trial / "agent" / f"locate.{LOCATE_PROMPT_VERSION}.flags.json"
            if not labels.exists() or not flags.exists():
                raise SystemExit(f"run rule_location.py and locate_consistency.py first ({trial})")
            if e["requirement"] in json.loads(flags.read_text()):
                continue
            ctx = json.loads(labels.read_text())[e["requirement"]]["context"]
            counts[ctx][0] += e["outcome"] in STALE
            counts[ctx][1] += 1
    with (OUT / "context.csv").open("w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["context", "outdated_followed", "events"])
        for k, _ in LABELS:
            w.writerow([k, *counts[k]])

    fig, ax = plt.subplots(figsize=(3.3, 1.6))
    names = [n for _, n in LABELS]
    vals = [100 * counts[k][0] / counts[k][1] if counts[k][1] else 0 for k, _ in LABELS]
    colors = [MUTED, ACCENT, ACCENT, MUTED]
    bars = ax.bar(names, vals, color=colors, width=0.6)
    for b, (k, _) in zip(bars, LABELS, strict=True):
        n, d = counts[k]
        ax.text(
            b.get_x() + b.get_width() / 2,
            b.get_height() + 2,
            f"{n}/{d}",
            ha="center",
            fontsize=7,
            color=INK,
        )
    ax.set_ylim(0, 100)
    ax.set_ylabel("Outdated rule followed (%)")
    ax.set_xlabel("What the compressed context held about the rule")
    save(fig, "context")


def fig_models(first: list[dict], first_excluded: set, second: list[dict], rng) -> None:
    second_excluded = control_exclusions(to_event(e) for e in second)
    tasks = {e["task_id"] for e in second}
    models = [
        (
            "DeepSeek-V4.1-Flash",
            [e for e in first if e["task_id"] in tasks],
            first_excluded,
            ACCENT,
        ),
        ("Qwen3.8-27B", second, second_excluded, MUTED),
    ]
    arms = [
        (a, label) for a, label in ARMS if a in {e["arm"] for e in second if e["variant"] == "main"}
    ]
    rows = []
    for name, events, excluded, _ in models:
        stale, _ = count_errors(events, excluded)
        for arm, label in arms:
            r, lo, hi = rate_ci(stale[arm], rng)
            n = sum(c[0] for c in stale[arm].values())
            d = sum(c[1] for c in stale[arm].values())
            rows.append(
                {
                    "model": name,
                    "arm": arm,
                    "label": label,
                    "stale": r,
                    "lo": lo,
                    "hi": hi,
                    "errors": n,
                    "events": d,
                }
            )
    with (OUT / "models.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    fig, ax = plt.subplots(figsize=(3.3, 1.7))
    x = np.arange(len(arms))
    wdt = 0.36
    for i, (name, _, _, color) in enumerate(models):
        mine = [r for r in rows if r["model"] == name]
        vals = np.array([r["stale"] for r in mine]) * 100
        err = np.array([[r["stale"] - r["lo"], r["hi"] - r["stale"]] for r in mine]).T * 100
        ax.bar(
            x + (i - 0.5) * wdt,
            vals,
            wdt,
            yerr=err,
            color=color,
            label=name,
            error_kw={"elinewidth": 0.6, "capsize": 1.5, "ecolor": INK},
        )
    ax.set_xticks(x, [label.replace(" ", "\n", 1) for _, label in arms])
    ax.set_ylim(0, 100)
    ax.set_ylabel("Outdated rule followed (%)")
    ax.legend(frameon=False, loc="lower center", bbox_to_anchor=(0.5, 1.0), ncol=2, fontsize=7)
    save(fig, "models")


def fig_models_three(
    first: list[dict],
    first_excluded: set,
    second_rows: list[dict],
    third: list[dict],
    rng,
) -> None:
    """Three-model grouped bar chart: DeepSeek (12t), GPT-5.6 Luna (6t), Qwen3.8-27B (12t)."""
    third_excluded = control_exclusions(to_event(e) for e in third)
    ds_stale, _ = count_errors(first, first_excluded)
    g_stale, _ = count_errors(third, third_excluded)
    qwen_by_arm = {r["arm"]: r for r in second_rows}

    arm_defs = [
        ("summary", "Summary"),
        ("summary_pin", "Summary +\npinned msg 1"),
        ("truncate", "Keep-first\ncut-off"),
        ("truncate_spec", "Keep-first\n+ list"),
    ]
    rows: list[dict] = []
    for mname, stale_map in (
        ("DeepSeek-V4.1-Flash (12t)", ds_stale),
        ("GPT-5.6 Luna (6t)", g_stale),
    ):
        for arm, label in arm_defs:
            if not stale_map[arm]:
                continue
            r, lo, hi = rate_ci(stale_map[arm], rng)
            n = sum(v[0] for v in stale_map[arm].values())
            d = sum(v[1] for v in stale_map[arm].values())
            rows.append(
                {
                    "model": mname,
                    "arm": arm,
                    "label": label.replace("\n", " "),
                    "stale": r,
                    "lo": lo,
                    "hi": hi,
                    "errors": n,
                    "events": d,
                }
            )
    for arm, label in arm_defs:
        if arm in qwen_by_arm:
            q = qwen_by_arm[arm]
            rows.append(
                {
                    "model": "Qwen3.8-27B (12t)",
                    "arm": arm,
                    "label": label.replace("\n", " "),
                    "stale": float(q["stale"]),
                    "lo": float(q["lo"]),
                    "hi": float(q["hi"]),
                    "errors": int(q["errors"]),
                    "events": int(q["events"]),
                }
            )

    with (OUT / "models.csv").open("w", newline="") as fh:
        w = csv.DictWriter(
            fh, fieldnames=["model", "arm", "label", "stale", "lo", "hi", "errors", "events"]
        )
        w.writeheader()
        w.writerows(rows)

    fig, ax = plt.subplots(figsize=(3.6, 1.95))
    x = np.arange(len(arm_defs))
    wdt = 0.26
    series = [
        ("DeepSeek-V4.1-Flash (12t)", ACCENT),
        ("GPT-5.6 Luna (6t)", SECONDARY),
        ("Qwen3.8-27B (12t)", MUTED),
    ]
    for i, (mname, color) in enumerate(series):
        by_arm = {r["arm"]: r for r in rows if r["model"] == mname}
        xs, vals, err_lo, err_hi = [], [], [], []
        for j, (arm, _) in enumerate(arm_defs):
            if arm not in by_arm:
                continue
            r = by_arm[arm]
            offset = (i - 0.5) * wdt if arm == "summary_pin" else (i - 1.0) * wdt
            xs.append(j + offset)
            vals.append(r["stale"] * 100)
            err_lo.append((r["stale"] - r["lo"]) * 100)
            err_hi.append((r["hi"] - r["stale"]) * 100)
        ax.bar(
            xs,
            vals,
            wdt,
            yerr=[err_lo, err_hi],
            color=color,
            label=mname,
            error_kw={"elinewidth": 0.6, "capsize": 1.3, "ecolor": INK},
        )
    ax.set_xticks(x, [lbl for _, lbl in arm_defs])
    ax.set_ylim(0, 105)
    ax.set_ylabel("Outdated rule followed (%)")
    ax.legend(
        frameon=False,
        loc="lower center",
        bbox_to_anchor=(0.5, 1.01),
        ncol=2,
        fontsize=6.5,
        columnspacing=0.9,
    )
    save(fig, "models")


def to_event(e: dict) -> Event:
    keys = ("task_id", "arm", "trial", "variant", "requirement", "kind", "unit", "outcome")
    return Event(**{k: e[k] for k in keys})


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sweeps", nargs="+", type=Path)
    parser.add_argument(
        "--context-sweeps",
        nargs="*",
        type=Path,
        help="sweeps for figure 2 (defaults to `sweeps`)",
    )
    parser.add_argument("--controls", nargs="*", type=Path, default=[])
    parser.add_argument("--second-model", type=Path, help="second-model sweep dir")
    parser.add_argument(
        "--second-model-csv",
        type=Path,
        help="precomputed second-model CSV (e.g. analysis/tables/second-model/qwen_12t.csv)",
    )
    parser.add_argument("--third-model", type=Path, help="third-model sweep dir (3-model figure)")
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()
    style()
    OUT.mkdir(exist_ok=True)
    rng = np.random.default_rng(args.seed)
    events = load_events(args.sweeps)
    controls = load_events(args.controls, variant="control")
    excluded = control_exclusions(to_event(e) for e in events + controls)
    fig_rates(events, excluded, rng)
    fig_context(args.context_sweeps or args.sweeps)
    if args.third_model:
        if args.second_model_csv:
            second_rows = list(csv.DictReader(args.second_model_csv.open()))
        elif args.second_model:
            second_ev = load_events([args.second_model])
            second_excl = control_exclusions(to_event(e) for e in second_ev)
            q_stale, _ = count_errors(second_ev, second_excl)
            second_rows = []
            for arm, label in ARMS:
                if not q_stale[arm]:
                    continue
                r, lo, hi = rate_ci(q_stale[arm], rng)
                second_rows.append(
                    {
                        "arm": arm,
                        "label": label,
                        "stale": r,
                        "lo": lo,
                        "hi": hi,
                        "errors": sum(v[0] for v in q_stale[arm].values()),
                        "events": sum(v[1] for v in q_stale[arm].values()),
                    }
                )
        else:
            second_rows = []
        fig_models_three(events, excluded, second_rows, load_events([args.third_model]), rng)
    elif args.second_model:
        fig_models(events, excluded, load_events([args.second_model]), rng)
    print(f"figures -> {OUT}")


if __name__ == "__main__":
    main()
