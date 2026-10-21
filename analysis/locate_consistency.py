"""Consistency check of the rule-location labels (#116, ADR-0018).

    uv run python analysis/locate_consistency.py runs/sweeps/pivot-core

For every trial with cached first-pass labels: a second pass with the requirements in reverse
order, and for `truncate_spec` runs a judgement of the requirements list alone. Labels whose
passes disagree, or that the list contradicts, are written to `agent/locate.<version>.flags.json`
in the trial (read by `rule_location.py --drop-flagged`) and listed in `--out`.
"""

import argparse
import csv
import json
import uuid
from collections import Counter
from pathlib import Path

from dotenv import load_dotenv

from pfm.agent.harbor_agent import build_model, stock_config
from pfm.agent.model import MeteredMiniModel, completer
from pfm.config import RunConfig
from pfm.llm import BudgetGuard, UsageLedger
from pfm.locate import LOCATE_PROMPT_VERSION, check_list, flag_labels, locate_trial

FLAGS_FILE = f"locate.{LOCATE_PROMPT_VERSION}.flags.json"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sweeps", nargs="+", type=Path)
    parser.add_argument("--tasks-dir", type=Path, default=Path("tasks"))
    parser.add_argument("--budget-usd", type=float, default=0.5)
    parser.add_argument("--out", type=Path, default=Path("runs/locate_flags.csv"))
    args = parser.parse_args()
    load_dotenv(".env")

    cfg = RunConfig()
    ledger = UsageLedger(cfg.ledger_path, f"locate-consistency-{uuid.uuid4()}", cfg)
    model = MeteredMiniModel(
        build_model(cfg, stock_config(), None),
        ledger,
        BudgetGuard(ledger, args.budget_usd, cfg.budget_total_usd),
    )
    judge = completer(model, "judge")

    agree, total, list_conflicts, rows = Counter(), Counter(), 0, []
    for sweep in args.sweeps:
        last: dict[str, dict] = {}
        for line in (sweep / "state.jsonl").read_text().splitlines():
            r = json.loads(line)
            last[r["key"]] = r
        for r in last.values():
            trial = Path(r["trial_dir"]) if r.get("trial_dir") else None
            if (
                trial is None
                or not (trial / "agent" / f"locate.{LOCATE_PROMPT_VERSION}.json").exists()
            ):
                continue  # no first-pass labels (no snapshots, or not completed)
            task, arm = r["key"].split("__")[:2]
            task_dir = args.tasks_dir / task
            first = locate_trial(trial, task_dir, judge)
            second = locate_trial(trial, task_dir, judge, second_pass=True)
            listed = check_list(trial, task_dir, judge)
            flags = flag_labels(first, second, listed)
            (trial / "agent" / FLAGS_FILE).write_text(json.dumps(flags, indent=1))
            for rid, lab in first.items():
                for where in ("context", "project"):
                    if lab[where] is None or (where == "context" and arm == "full"):
                        continue
                    total[where] += 1
                    agree[where] += lab[where] == second[rid][where]
            for rid, reasons in flags.items():
                list_conflicts += any(x.startswith("the list") for x in reasons)
                rows.append(
                    {
                        "sweep": sweep.name,
                        "trial": trial.name,
                        "task": task,
                        "arm": arm,
                        "requirement": rid,
                        "reasons": "; ".join(reasons),
                    }
                )

    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("w", newline="") as fh:
        fields = ["sweep", "trial", "task", "arm", "requirement", "reasons"]
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    for where in ("context", "project"):
        if total[where]:
            print(f"{where}: passes agree on {agree[where]}/{total[where]} labels")
    print(f"list contradicts the context label: {list_conflicts}")
    print(f"flagged requirements (any reason): {len(rows)} -> {args.out}")
    usage = ledger.run_usage
    print(f"judge cost: ${usage.cost_usd:.4f} over {usage.calls} calls")


if __name__ == "__main__":
    main()
