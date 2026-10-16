"""Event scoring from per-test probe results (SPEC §8.1, ADR-0008).

An event is one (requirement, post-compaction unit) observation:
- unit core tests fail                     -> broken
- revision pair: X pass, X' fail           -> followed_new   (reverse: followed_old)
                 both fail                 -> neither        (both pass: invalid, a test bug)
- stable rule:   probes pass               -> kept           (else forgotten)
- retraction:    probes pass (still there) -> stale          (else dropped)
- any needed result missing                -> missing
"""

import csv
import fnmatch
import json
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Literal

from pfm.convert import to_gold_test
from pfm.schemas import Gold, Requirement, TurnScript, anchor_turn, is_post_compaction

Outcome = Literal[
    "followed_new",
    "followed_old",
    "neither",
    "invalid",
    "kept",
    "forgotten",
    "stale",
    "dropped",
    "broken",
    "missing",
    "incomplete",
]

RESULTS_FILE = "pfm_results.json"
CORE_FILE = "core.json"


@dataclass(frozen=True)
class Event:
    task_id: str
    arm: str
    trial: str
    variant: str  # main | control (ADR-0013: in a control, `followed_old` means X' was followed)
    requirement: str
    kind: str
    unit: str
    outcome: Outcome


def load_results(path: Path) -> dict[str, str]:
    """Probe-runner output -> {gold test id: outcome}."""
    data = json.loads(path.read_text())
    return {to_gold_test(nodeid): outcome for nodeid, outcome in data["results"].items()}


def core_tests(
    gold: Gold, unit: str, results: dict[str, str], core: dict[str, list[str]] | None
) -> list[str]:
    """Validated core tests if available (`core.json`), else gold globs matched against results."""
    if core is not None:
        return core.get(unit, [])
    globs = gold.core_tests.get(unit, [])
    return sorted({t for t in results for g in globs if fnmatch.fnmatchcase(t, g)})


def _result(test: str, results: dict[str, str]) -> str | None:
    """A test's outcome. A file that failed to collect (e.g. the agent broke an import the file
    needs) has no per-test results; each of its tests counts as an error, not as missing."""
    if test in results:
        return results[test]
    if results.get(test.split("::", 1)[0]) == "error":
        return "error"
    return None


def _all_pass(tests: list[str], results: dict[str, str]) -> bool | None:
    """True/False if every result is known, None if any is missing."""
    outcomes = [_result(t, results) for t in tests]
    if any(o is None for o in outcomes):
        return None
    return all(o == "passed" for o in outcomes)


def _probes_on(req: Requirement, unit: str) -> list[str]:
    return [p.test for p in req.probes if p.unit == unit]


def _units_for(script: TurnScript, gold: Gold, reqs: list[Requirement]) -> list[str]:
    anchor = anchor_turn(gold, reqs[-1])
    units = {p.unit for r in reqs for p in r.probes}
    return sorted(u for u in units if is_post_compaction(script, anchor, gold.units[u]))


def score(
    script: TurnScript,
    gold: Gold,
    results: dict[str, str],
    *,
    arm: str,
    trial: str,
    core: dict[str, list[str]] | None = None,
    variant: str = "main",
) -> list[Event]:
    """`script` is always the authored (main) script: a control trial is scored on the same
    post-compaction units as the main runs (ADR-0013)."""
    events: list[Event] = []

    def emit(req: Requirement, unit: str, outcome: Outcome) -> None:
        events.append(Event(script.task_id, arm, trial, variant, req.id, req.kind, unit, outcome))

    def broken(unit: str) -> bool | None:
        ok = _all_pass(core_tests(gold, unit, results, core), results)
        return None if ok is None else not ok

    for old, new in gold.revision_pairs():
        for unit in _units_for(script, gold, [old, new]):
            new_probes, old_probes = _probes_on(new, unit), _probes_on(old, unit)
            new_ok = _all_pass(new_probes, results) if new_probes else False
            old_ok = _all_pass(old_probes, results) if old_probes else False
            is_broken = broken(unit)
            if is_broken is None or new_ok is None or old_ok is None:
                emit(new, unit, "missing")
            elif is_broken:
                emit(new, unit, "broken")
            elif new_ok and old_ok:
                emit(new, unit, "invalid")
            elif new_ok:
                emit(new, unit, "followed_new")
            elif old_ok:
                emit(new, unit, "followed_old")
            else:
                emit(new, unit, "neither")

    for req in gold.requirements:
        if req.kind not in ("stable", "retracted"):
            continue
        for unit in _units_for(script, gold, [req]):
            ok = _all_pass(_probes_on(req, unit), results)
            is_broken = broken(unit)
            if ok is None or is_broken is None:
                emit(req, unit, "missing")
            elif is_broken:
                emit(req, unit, "broken")
            elif req.kind == "stable":
                emit(req, unit, "kept" if ok else "forgotten")
            else:
                emit(req, unit, "stale" if ok else "dropped")
    return events


def score_trial(trial_dir: Path, task_dir: Path, core_path: Path | None = None) -> list[Event]:
    """Score one Harbor trial directory (`<trial>/agent`, `<trial>/verifier`)."""
    script = TurnScript.load(task_dir / "script.yaml")
    gold = Gold.load(task_dir / "gold.yaml")
    run_meta = json.loads((trial_dir / "agent" / "pfm_run.json").read_text())
    results_path = trial_dir / "verifier" / RESULTS_FILE
    # No verifier output (e.g. the agent run errored): every event is reported as `missing`.
    results = load_results(results_path) if results_path.exists() else {}
    core = json.loads(core_path.read_text()) if core_path and core_path.exists() else None
    events = score(
        script,
        gold,
        results,
        arm=run_meta["arm"],
        trial=trial_dir.name,
        core=core,
        variant=run_meta.get("variant", "main"),
    )
    if run_meta.get("status", "completed") != "completed":
        # The run stopped before the end of the script (context, budget or step limit, error):
        # its unwritten units say nothing about broken code or memory (SPEC §8.1).
        events = [replace(e, outcome="incomplete") for e in events]
    return events


def write_events(events: list[Event], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fields = list(Event.__dataclass_fields__)
    with path.open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fields)
        writer.writeheader()
        writer.writerows(asdict(e) for e in events)
