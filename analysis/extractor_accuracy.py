"""Extractor accuracy against gold active state, per task and compaction point (#20, ADR-0014).

Reads the extraction cache that runs fill (`runs/extract_cache/`), judges each extraction once
(cached next to it), and writes a per-point table plus totals. `--extract` fills missing
extractions first. Every model call goes through the run model's BudgetGuard and the ledger.

    uv run python analysis/extractor_accuracy.py deepswe_tomlkit-toml-table-converters ...
    uv run python analysis/extractor_accuracy.py --all --extract \\
        --model dots-studio/dots-3-note-preview:free --provider AtlasCloud   # $0 flow check
"""

import argparse
import csv
import uuid
from dataclasses import asdict
from pathlib import Path

from dotenv import load_dotenv

from pfm.accuracy import PointAccuracy, cached_judge, score_point, stated_requirements
from pfm.agent.harbor_agent import build_model, stock_config
from pfm.agent.model import MeteredMiniModel, completer
from pfm.config import RunConfig
from pfm.extract import CacheKey, ExtractionCache
from pfm.llm import BudgetGuard, UsageLedger
from pfm.schemas import Gold, TurnScript

METRICS = ("recall", "stale_leak", "precision", "link_accuracy")


def fmt(x: float | None) -> str:
    return "-" if x is None else f"{x:.2f}"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tasks", nargs="*")
    parser.add_argument("--all", action="store_true", help="every task under --tasks-dir")
    parser.add_argument("--tasks-dir", type=Path, default=Path("tasks"))
    parser.add_argument("--model", default=RunConfig().model)
    parser.add_argument("--provider", default=None, help="Comma-separated OpenRouter providers")
    parser.add_argument("--seed", type=int, default=0)
    parser.add_argument("--extract", action="store_true", help="extract when not cached")
    parser.add_argument("--cache-dir", type=Path, default=None, help="extraction cache root")
    parser.add_argument("--budget-usd", type=float, default=1.0, help="cap for this report")
    parser.add_argument("--out", type=Path, default=Path("runs/extractor_accuracy.csv"))
    args = parser.parse_args()
    load_dotenv()

    overrides: dict = {"model": args.model, "seed": args.seed}
    if args.cache_dir:
        overrides["extract_cache_dir"] = args.cache_dir
    if args.provider:
        overrides["provider_order"] = [p.strip() for p in args.provider.split(",")]
    cfg = RunConfig.model_validate(overrides)
    ledger = UsageLedger(cfg.ledger_path, f"extractor-report-{uuid.uuid4()}", cfg)
    guard = BudgetGuard(ledger, args.budget_usd, cfg.budget_total_usd)
    model = MeteredMiniModel(build_model(cfg, stock_config(), None), ledger, guard)
    cache = ExtractionCache(cfg.extract_cache_dir)

    tasks = sorted(p.name for p in args.tasks_dir.iterdir()) if args.all else args.tasks
    rows: list[PointAccuracy] = []
    for task in tasks:
        script = TurnScript.load(args.tasks_dir / task / "script.yaml")
        gold = Gold.load(args.tasks_dir / task / "gold.yaml")
        for point in script.compaction_points:
            key = CacheKey(task, point.name, cfg.seed, cfg.model)
            state = cache.get(key)
            if state is None and args.extract:
                turns = script.user_turns[: point.n_before]
                state = cache.get_or_extract(key, turns, completer(model, "extractor"))
            if state is None:
                print(f"{task} {point.name}: no cached extraction (use --extract)")
                continue
            reference = stated_requirements(script, gold, point.after_turn)
            judge = completer(model, "judge")
            mapping = cached_judge(cache.path(key), reference, state, judge)
            rows.append(score_point(script, gold, point, state, mapping))

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", newline="") as fh:
        fields = [*asdict(rows[0]).keys(), *METRICS] if rows else []
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        for r in rows:
            writer.writerow({**asdict(r), **{m: getattr(r, m) for m in METRICS}})

    print(f"| task | point | {' | '.join(METRICS)} |")
    print("|---|---|" + "---|" * len(METRICS))
    for r in rows:
        print(f"| {r.task_id} | {r.point} | {' | '.join(fmt(getattr(r, m)) for m in METRICS)} |")
    if rows:
        total = PointAccuracy(
            "all",
            "all",
            *(sum(getattr(r, f) for r in rows) for f in list(asdict(rows[0]))[2:]),
        )
        print(f"| **all** | | {' | '.join(fmt(getattr(total, m)) for m in METRICS)} |")
    print(
        f"cost: ${ledger.run_usage.cost_usd:.4f} over {ledger.run_usage.calls} calls -> {args.out}"
    )


if __name__ == "__main__":
    main()
