"""Were the errors under keep-first + list caused by a wrong list or by an ignored one? (#20, RQ4)

For every `truncate_spec` trial with a judged list (`analysis/locate_consistency.py`), join each
rule-change event with what the list stated about that rule.

    uv run python analysis/list_errors.py runs/sweeps/pivot-core
"""

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

from pfm.locate import LOCATE_PROMPT_VERSION

STALE, FRESH = {"followed_old", "stale"}, {"followed_new", "dropped", "neither"}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sweeps", nargs="+", type=Path)
    args = parser.parse_args()
    table: Counter = Counter()
    for sweep in args.sweeps:
        trials = {}
        for line in (sweep / "state.jsonl").read_text().splitlines():
            r = json.loads(line)
            if r.get("status") == "completed" and "__truncate_spec__" in r["key"]:
                trials[Path(r["trial_dir"]).name] = (r["key"], Path(r["trial_dir"]))
        for e in csv.DictReader((sweep / "events.csv").open()):
            if e["trial"] not in trials or e["outcome"] not in STALE | FRESH:
                continue
            key, trial = trials[e["trial"]]
            path = trial / "agent" / f"locate.{LOCATE_PROMPT_VERSION}.list.json"
            listed = json.loads(path.read_text()).get(e["requirement"]) if path.exists() else None
            correct = listed in ("current", "both")
            error = e["outcome"] in STALE
            table[(correct, error)] += 1
            if error:
                print(f"{key} {e['requirement']} {e['unit']}: {e['outcome']}; list: {listed}")
    print("\n| list states the current rule | events | outdated followed |\n|---|---|---|")
    for correct in (True, False):
        n = table[(correct, True)] + table[(correct, False)]
        print(f"| {'yes' if correct else 'no'} | {n} | {table[(correct, True)]} |")


if __name__ == "__main__":
    main()
