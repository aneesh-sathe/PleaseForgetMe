"""Where was each rule when the agent needed it, and did the agent follow it? (ADR-0015, H3)

For every trial with workspace snapshots in the given sweeps, label each scored rule as present
(current version) or not in the compressed context and in the project (`pfm.locate`), join with the
scored events, and tabulate errors by context x project.

    uv run python analysis/rule_location.py runs/sweeps/pivot-cleaned-slice \\
        runs/sweeps/pivot-intact-cutoff
"""

import argparse
import csv
import json
import uuid
from collections import Counter, defaultdict
from pathlib import Path

from dotenv import load_dotenv

from pfm.agent.harbor_agent import build_model, stock_config
from pfm.agent.model import MeteredMiniModel, completer
from pfm.config import RunConfig
from pfm.llm import BudgetGuard, UsageLedger
from pfm.locate import locate_trial

RULE_OK = {"followed_new", "kept", "dropped"}
RULE_ERR = {"followed_old", "neither", "stale", "forgotten"}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sweeps", nargs="+", type=Path)
    parser.add_argument("--tasks-dir", type=Path, default=Path("tasks"))
    parser.add_argument("--budget-usd", type=float, default=0.5)
    parser.add_argument("--out", type=Path, default=Path("runs/rule_location.csv"))
    args = parser.parse_args()
    load_dotenv(".env")

    cfg = RunConfig()
    ledger = UsageLedger(cfg.ledger_path, f"rule-location-{uuid.uuid4()}", cfg)
    model = MeteredMiniModel(
        build_model(cfg, stock_config(), None),
        ledger,
        BudgetGuard(ledger, args.budget_usd, cfg.budget_total_usd),
    )
    judge = completer(model, "judge")

    rows = []
    for sweep in args.sweeps:
        events = list(csv.DictReader((sweep / "events.csv").open()))
        for line in (sweep / "state.jsonl").read_text().splitlines():
            r = json.loads(line)
            if not r.get("trial_dir"):
                continue
            trial = Path(r["trial_dir"])
            run = json.loads((trial / "agent" / "pfm_run.json").read_text())
            if not any(w.get("snapshot") for w in run.get("workspace", [])):
                continue  # runs from before snapshots existed
            task = r["key"].split("__")[0]
            where = locate_trial(trial, args.tasks_dir / task, judge)
            scrub = bool(run.get("config", {}).get("scrub_workspace"))
            for e in events:
                if e["trial"] != trial.name or e["outcome"] not in RULE_OK | RULE_ERR:
                    continue
                loc = where.get(e["requirement"], {})
                rows.append(
                    {
                        "task": task,
                        "arm": e["arm"],
                        "project": "cleaned" if scrub else "intact",
                        "requirement": e["requirement"],
                        "kind": e["kind"],
                        "unit": e["unit"],
                        "outcome": e["outcome"],
                        "error": e["outcome"] in RULE_ERR,
                        "in_context": loc.get("context") in ("current", "both"),
                        "in_project": loc.get("project") in ("current", "both"),
                        "context_label": loc.get("context"),
                        "project_label": loc.get("project"),
                    }
                )

    args.out.parent.mkdir(parents=True, exist_ok=True)
    if rows:
        with args.out.open("w", newline="") as fh:
            writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)

    table: dict[tuple[bool, bool], Counter] = defaultdict(Counter)
    for row in rows:
        table[(row["in_context"], row["in_project"])]["error" if row["error"] else "ok"] += 1
    print("Rule events by where the current rule was (errors / events):\n")
    print("| current rule in context | current rule in project | errors | events | error rate |")
    print("|---|---|---|---|---|")
    for ctx in (True, False):
        for proj in (True, False):
            c = table[(ctx, proj)]
            n = c["ok"] + c["error"]
            rate = f"{c['error'] / n:.0%}" if n else "-"
            yes_ctx, yes_proj = ("yes" if ctx else "no"), ("yes" if proj else "no")
            print(f"| {yes_ctx} | {yes_proj} | {c['error']} | {n} | {rate} |")
    usage = ledger.run_usage
    print(f"\njudge cost: ${usage.cost_usd:.4f} over {usage.calls} calls -> {args.out}")


if __name__ == "__main__":
    main()
