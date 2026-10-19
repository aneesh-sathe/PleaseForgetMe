"""Second-rater check of the rule-location labels (ADR-0018, #100).

    uv run python analysis/locate_handcheck.py sample runs/sweeps/pivot-cleaned-slice ...
    uv run python analysis/locate_handcheck.py agree

`sample` draws a stratified sample of (rule, text) labels from trials that have cached labels and
writes it without the judge's labels (`sample.csv`) plus the judge's labels separately
(`judge.csv`), so the rater labels blind. The rater fills `rater.csv` (id, label, note) from the
context text (`pfm.locate.trial_texts`) and the workspace snapshot. `agree` reports agreement
overall, per judge label class, and on the analysis variable (current rule present or not).
"""

import argparse
import csv
import json
import random
from collections import Counter, defaultdict
from pathlib import Path

from pfm.locate import LOCATE_PROMPT_VERSION, scored_requirements, trial_texts
from pfm.schemas import Gold, TurnScript

OUT = Path(__file__).parent / "locate_handcheck"
PER_KIND = 15
SEED = 621


def sample(sweeps: list[Path], tasks_dir: Path) -> None:
    items = []
    for sweep in sweeps:
        for line in (sweep / "state.jsonl").read_text().splitlines():
            r = json.loads(line)
            trial = Path(r["trial_dir"])
            cache = trial / "agent" / f"locate.{LOCATE_PROMPT_VERSION}.json"
            if not cache.exists():
                continue
            labels = json.loads(cache.read_text())
            task, arm = r["key"].split("__")[:2]
            gold = Gold.load(tasks_dir / task / "gold.yaml")
            texts = trial_texts(trial, TurnScript.load(tasks_dir / task / "script.yaml"))
            for req in scored_requirements(gold):
                for kind in ("context", "project"):
                    if kind == "context" and texts.context is None:
                        continue
                    if labels[req.id][kind] is None:
                        continue
                    items.append(
                        {
                            "sweep": sweep.name,
                            "trial": trial.name,
                            "task": task,
                            "arm": arm,
                            "requirement": req.id,
                            "kind": kind,
                            "judge": labels[req.id][kind],
                        }
                    )
    by: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for it in items:
        by[(it["kind"], it["judge"])].append(it)
    rng = random.Random(SEED)
    picked = []
    for kind in ("context", "project"):
        classes = sorted((k for k in by if k[0] == kind), key=lambda k: len(by[k]))
        quota, left = PER_KIND, len(classes)
        for k in classes:  # rarer label classes first, at least 2 each where available
            n = min(len(by[k]), max(2, quota // left)) if left > 1 else min(len(by[k]), quota)
            picked += rng.sample(by[k], n)
            quota, left = quota - n, left - 1
    rng.shuffle(picked)
    OUT.mkdir(exist_ok=True)
    fields = ["id", "sweep", "trial", "task", "arm", "requirement", "kind"]
    with (OUT / "sample.csv").open("w", newline="") as f, (OUT / "judge.csv").open("w") as j:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        jw = csv.writer(j)
        jw.writerow(["id", "label"])
        for i, it in enumerate(picked, 1):
            it["id"] = f"H{i:02d}"
            w.writerow(it)
            jw.writerow([it["id"], it["judge"]])
    print(f"{len(picked)} of {len(items)} labels sampled -> {OUT}")


def agree() -> None:
    rows = {r["id"]: r for r in csv.DictReader((OUT / "sample.csv").open())}
    judge = {r["id"]: r["label"] for r in csv.DictReader((OUT / "judge.csv").open())}
    rater = {r["id"]: r for r in csv.DictReader((OUT / "rater.csv").open())}
    missing = set(judge) - set(rater)
    if missing:
        raise SystemExit(f"rater.csv lacks {sorted(missing)}")
    same = Counter()
    total = Counter()
    for i, lab in judge.items():
        k = (rows[i]["kind"], lab)
        total[k] += 1
        same[k] += rater[i]["label"] == lab
    n = len(judge)
    print(f"agreement: {sum(same.values())}/{n}")
    for k in sorted(total):
        flag = "  <- below 80%" if same[k] / total[k] < 0.8 and total[k] >= 3 else ""
        print(f"  judge {k[0]}/{k[1]}: {same[k]}/{total[k]}{flag}")
    present = ("current", "both")
    binary = sum((rater[i]["label"] in present) == (judge[i] in present) for i in judge)
    print(f"agreement on current-rule-present (current/both vs not): {binary}/{n}")
    for i in sorted(judge):
        if rater[i]["label"] != judge[i]:
            r = rows[i]
            print(
                f"disagree {i} {r['task']} {r['arm']} {r['kind']} {r['requirement']}: "
                f"judge={judge[i]} rater={rater[i]['label']} ({rater[i]['note']})"
            )


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sample")
    s.add_argument("sweeps", nargs="+", type=Path)
    s.add_argument("--tasks-dir", type=Path, default=Path("tasks"))
    sub.add_parser("agree")
    a = p.parse_args()
    sample(a.sweeps, a.tasks_dir) if a.cmd == "sample" else agree()


if __name__ == "__main__":
    main()
