"""Recompute report sensitivity analyses from archived sessions without model calls."""

import csv
import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean

from pfm.locate import LOCATE_PROMPT_VERSION
from pfm.metrics import FRESH, STALE
from pfm.robustness import Scores, matched, task_rates

STUDIES = {
    "final-all": ["pivot-core", "pivot-scaleup", "summary-pin", "truncate-nudge"],
    "third-model": ["third-model"],
    "second-model": ["second-model"],
}


def contrast(before: Scores, after: Scores) -> None:
    a, b = task_rates(before), task_rates(after)
    changes = [b[t] - a[t] for t in a.keys() & b.keys()]
    up = sum(x > 0 for x in changes)
    down = sum(x < 0 for x in changes)
    print(
        f"  tasks up/same/down {up}/{len(changes) - up - down}/{down}, "
        f"equal task change {float(mean(changes) * 100):+.1f} points"
    )
    n, x, y, total, upper = matched(before, after)
    print(
        f"  matched {n}, before {x}, after {y}, planned {total}, maximum change {upper:+.1f} points"
    )


def prompt(agent: Path) -> tuple[int, bool]:
    """Turns 6, 7 and 8 are the final three developer requests in completed sessions."""
    messages = json.loads((agent / "mini_trajectory.json").read_text())["messages"]
    turns = [
        i
        for i, m in enumerate(messages)
        if (m.get("extra") or {}).get("interrupt_type") == "UserNewTask"
    ]
    reply = next(m for m in messages[turns[-3] + 1 : turns[-2]] if m["role"] == "assistant")
    return reply["extra"]["response"]["usage"]["prompt_tokens"], len(turns) > 3


def read(path: Path) -> list[dict[str, str]]:
    with path.open() as f:
        return list(csv.DictReader(f))


def report(study: str, sweeps: list[str]) -> None:
    excluded = {
        (r["task"], r["pair"])
        for r in read(Path("analysis/tables") / study / "control_exclusions.csv")
    }
    stable: dict[str, Scores] = defaultdict(dict)
    changes: dict[str, Scores] = defaultdict(dict)
    outcomes: dict[str, Counter] = defaultdict(Counter)
    tokens: dict[str, list[int]] = defaultdict(list)
    labels: dict[str, Counter] = defaultdict(Counter)
    conflicts = []
    for name in sweeps:
        root = Path("runs/sweeps") / name
        attempts = map(json.loads, (root / "state.jsonl").read_text().splitlines())
        last = {r["key"]: r for r in attempts}
        events = defaultdict(list)
        for row in read(root / "events.csv"):
            events[row["trial"]].append(row)
        for trial, record in last.items():
            task, arm, variant, repeat = trial.split("__")
            if variant != "main":
                continue
            if record["status"] != "completed":
                raise ValueError(trial)
            agent = Path(record["trial_dir"]) / "agent"
            length, retained = prompt(agent)
            tokens[arm].append(length)
            path = agent / f"locate.{LOCATE_PROMPT_VERSION}"
            where = json.loads(Path(f"{path}.json").read_text())
            flags = json.loads(Path(f"{path}.flags.json").read_text())
            if not events[agent.parent.name]:
                raise ValueError(f"No checks for {trial}")
            for e in events[agent.parent.name]:
                rule, outcome = e["requirement"], e["outcome"]
                key = (task, repeat, rule, e["unit"])
                outcomes[arm][outcome] += 1
                skip = (task, rule) in excluded
                if arm != "full" and outcome in STALE | FRESH:
                    context = where[rule]["context"]
                    labels[arm][context] += 1
                    labels[arm]["earlier request"] += retained
                    if (
                        name not in {"truncate-nudge", "summary-pin"}
                        and context == "outdated"
                        and where[rule]["project"] in {"current", "both"}
                    ):
                        conflicts.append((outcome in STALE, rule in flags, skip, retained))
                if skip:
                    continue
                scores = stable[arm] if e["kind"] == "stable" else changes[arm]
                if key in scores:
                    raise ValueError((arm, key))
                if outcome in {"broken", "missing", "invalid"}:
                    scores[key] = None
                elif outcome in STALE | FRESH | {"kept", "forgotten"}:
                    scores[key] = int(outcome in STALE or outcome == "forgotten")
                else:
                    raise ValueError(outcome)

    print(study, sum(map(len, tokens.values())), "archived experimental runs")
    print(
        "arm: mean prompt tokens, broken/missing/invalid/total, "
        "context current/outdated/both/absent, checks with earlier request in history"
    )
    for arm, c in sorted(outcomes.items()):
        counts = "/".join(str(c[k]) for k in ("broken", "missing", "invalid"))
        loc = "/".join(str(labels[arm][k]) for k in ("current", "outdated", "both", "absent"))
        print(
            f"{arm}: {mean(tokens[arm]):.0f}, {counts}/{c.total()}, "
            f"{loc}, {labels[arm]['earlier request']}"
        )
    for view in ("all rules", "control exclusions", "no earlier request"):
        for filtered in (False, True):
            errors = [
                err
                for err, flag, skip, retained in conflicts
                if not (
                    (filtered and flag)
                    or (view == "control exclusions" and skip)
                    or (view == "no earlier request" and retained)
                )
            ]
            print(view, "filtered" if filtered else "all labels", f"{sum(errors)}/{len(errors)}")
    if study == "second-model":
        return  # Only four Qwen tasks have archived sessions.
    for a, b in [
        ("full", "summary"),
        ("summary", "summary_pin"),
        ("recent", "truncate"),
        ("summary", "truncate"),
        ("truncate", "truncate_nudge"),
        ("truncate", "truncate_spec"),
    ]:
        if a in changes and b in changes:
            print(a, "to", b, "outdated")
            contrast(changes[a], changes[b])
            if b in {"summary", "summary_pin"}:
                print(a, "to", b, "forgetting")
                contrast(stable[a], stable[b])


if __name__ == "__main__":
    for study, sweeps in STUDIES.items():
        report(study, sweeps)
