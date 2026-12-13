"""Where was each rule when the agent needed it, and did the agent follow it? (ADR-0015, H3)

For every trial with workspace snapshots in the given sweeps, label each scored rule as present
(current version) or not in the compressed context and in the project (`pfm.locate`), join with the
scored events, and tabulate errors by context x project.

    uv run python analysis/rule_location.py runs/sweeps/pivot-cleaned-slice \\
        runs/sweeps/pivot-intact-cutoff

`--drop-flagged` leaves out labels that `locate_consistency.py` flagged (passes disagree, or the
requirements list contradicts the context label); report both views.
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
from pfm.locate import LOCATE_PROMPT_VERSION, locate_trial

# H3 is about following the outdated version, so errors are counted per kind (SPEC §8.2):
# rule changes (revised pairs, withdrawals): outdated version followed, over every scorable event;
# stable rules: forgotten, over kept + forgotten.
STALE, FRESH = {"followed_old", "stale"}, {"followed_new", "dropped", "neither"}
FORGOT, KEPT = {"forgotten"}, {"kept"}
RULE_OK = FRESH | KEPT
RULE_ERR = STALE | FORGOT


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sweeps", nargs="+", type=Path)
    parser.add_argument("--tasks-dir", type=Path, default=Path("tasks"))
    parser.add_argument("--budget-usd", type=float, default=0.5)
    parser.add_argument("--out", type=Path, default=Path("runs/rule_location.csv"))
    parser.add_argument("--drop-flagged", action="store_true", help="skip flagged labels (#116)")
    parser.add_argument(
        "--offline",
        action="store_true",
        help="use cached judge labels only; fail if any uncached LLM call is needed ($0)",
    )
    args = parser.parse_args()
    load_dotenv(".env")

    ledger: UsageLedger | None = None
    if args.offline:

        def _offline_judge(_messages: list[dict]) -> str:
            raise SystemExit("offline mode: uncached judge call required (missing locate cache)")

        judge = _offline_judge
    else:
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
        last: dict[str, dict] = {}  # one record per attempt; the last one is the trial
        for line in (sweep / "state.jsonl").read_text().splitlines():
            r = json.loads(line)
            last[r["key"]] = r
        for r in last.values():
            if not r.get("trial_dir") or r.get("status") != "completed":
                continue
            trial = Path(r["trial_dir"])
            run = json.loads((trial / "agent" / "pfm_run.json").read_text())
            if not any(w.get("snapshot") for w in run.get("workspace", [])):
                continue  # runs from before snapshots existed
            task = r["key"].split("__")[0]
            where = locate_trial(trial, args.tasks_dir / task, judge)
            flags_file = trial / "agent" / f"locate.{LOCATE_PROMPT_VERSION}.flags.json"
            if args.drop_flagged and not flags_file.exists():
                raise SystemExit(f"run analysis/locate_consistency.py first ({trial})")
            flagged = json.loads(flags_file.read_text()) if args.drop_flagged else {}
            scrub = bool(run.get("config", {}).get("scrub_workspace"))
            for e in events:
                if e["trial"] != trial.name or e["outcome"] not in RULE_OK | RULE_ERR:
                    continue
                if e["requirement"] in flagged:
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

    changes = [r for r in rows if r["kind"] in ("revised_new", "retracted")]
    print("Rule changes, outdated version followed / events, by the context's label:\n")
    print("| context holds | events | outdated followed | rate |\n|---|---|---|---|")
    by_label: dict[str, Counter] = defaultdict(Counter)
    for row in changes:
        if row["arm"] != "full":  # full history keeps everything: no context label to test
            by_label[row["context_label"]]["error" if row["error"] else "ok"] += 1
    for label in ("current", "both", "outdated", "absent"):
        c = by_label[label]
        n = c["ok"] + c["error"]
        print(
            f"| {label} | {n} | {c['error']} | {c['error'] / n:.0%} |"
            if n
            else f"| {label} | 0 | - | - |"
        )
    h3 = [
        r
        for r in changes
        if r["arm"] != "full" and r["context_label"] == "outdated" and r["in_project"]
    ]
    n3 = len(h3)
    e3 = sum(r["error"] for r in h3)
    print(f"\nH3 (context outdated, project current): {e3}/{n3} followed the context")
    stable = [r for r in rows if r["kind"] == "stable" and r["arm"] != "full"]
    for ctx in (True, False):
        s = [r for r in stable if r["in_context"] == ctx]
        print(f"stable rules, in context={ctx}: {sum(r['error'] for r in s)}/{len(s)} forgotten")
    if ledger is not None:
        usage = ledger.run_usage
        print(f"\njudge cost: ${usage.cost_usd:.4f} over {usage.calls} calls -> {args.out}")
    else:
        print(f"\njudge cost: $0.0000 (offline cache) -> {args.out}")


if __name__ == "__main__":
    main()
