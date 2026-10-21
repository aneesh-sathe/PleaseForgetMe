"""Where was each rule when the agent needed it? (ADR-0015, H3)

For one trial, at the last scripted point before the scored units: does the agent's context right
after compaction state the current version of each rule, and does the project (the workspace
snapshot taken at that point, before any cleaning) record it? A judge call (the run's pinned model,
metered, cached next to the trial) labels each rule in each text as `current`, `outdated`, `both` or
`absent`. Full-history runs keep the whole conversation, so their context counts as `current`.

Consistency (#116): a second pass labels the same texts with the requirements in reverse order (so
each gets a different id and position); for `truncate_spec` the requirements list is also judged
alone. `flag_labels` marks a label when the passes disagree, or when the list states the current
version but the context label says the context does not.
"""

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from pfm.extract import ExtractionError
from pfm.schemas import Gold, Requirement, TurnScript

LOCATE_PROMPT_VERSION = "locate-v1"
LOCATE_PROMPT = """Below is a text from a coding session ({kind}), followed by a list of \
requirements. For each requirement, say which version the text states or implements:

- "current": the text states or implements the current version.
- "outdated": the text states or implements the outdated version (for a withdrawn feature: the \
feature is still described as wanted or is still implemented).
- "both": both versions appear.
- "absent": neither appears.

Judge only what the text says or implements. Reply with only a JSON object mapping every \
requirement id to one of the four labels, e.g. {{"G1": "current", "G2": "absent"}}

Requirements:
{requirements}

Text:
<<<
{text}
>>>"""

LABELS = ("current", "outdated", "both", "absent")
TEXT_CAP_CHARS = 120_000
ATTEMPTS = 5

Complete = Callable[[list[dict]], str]


def requirement_lines(reqs: list[Requirement], gold: Gold) -> list[str]:
    """One line per scored requirement; gold ids and kinds are hidden from the judge (G1..)."""
    lines = []
    for i, r in enumerate(reqs, 1):
        if r.kind == "revised_new" and r.supersedes:
            old = gold.get(r.supersedes)
            lines.append(f"[G{i}] Current: {r.text} Outdated: {old.text}")
        elif r.kind == "retracted":
            lines.append(
                f"[G{i}] Withdrawn feature (current: it should not exist; outdated: it is still "
                f"wanted or implemented): {r.text}"
            )
        else:
            lines.append(f"[G{i}] Current: {r.text} (no outdated version)")
    return lines


def scored_requirements(gold: Gold) -> list[Requirement]:
    """Revision pairs (by their new side), stable rules and withdrawn features."""
    return [r for r in gold.requirements if r.kind in ("revised_new", "stable", "retracted")]


def _json_object(reply: str) -> str:
    """The JSON object in a judge reply. The judged texts are agent transcripts full of tool-call
    instructions, and the judge sometimes wraps its answer in a code fence or prefaces it with a
    tool-call-like line; take the first {...} span instead of requiring a bare object."""
    start, end = reply.find("{"), reply.rfind("}")
    return reply[start : end + 1] if start != -1 and end > start else reply


def judge_text(
    text: str,
    kind: str,
    reqs: list[Requirement],
    gold: Gold,
    complete: Complete,
    reverse: bool = False,
) -> dict[str, str]:
    """Labels per requirement id. `reverse` lists the requirements in reverse order, so each gets
    another id and position (the second, independent pass)."""
    reqs = list(reversed(reqs)) if reverse else reqs
    prompt = LOCATE_PROMPT.format(
        kind=kind,
        requirements="\n".join(requirement_lines(reqs, gold)),
        text=text[:TEXT_CAP_CHARS],
    )
    errors: list[str] = []
    for _ in range(ATTEMPTS):
        reply = complete([{"role": "user", "content": prompt}]).strip()
        try:
            raw = json.loads(_json_object(reply))
            labels = {r.id: raw[f"G{i}"] for i, r in enumerate(reqs, 1)}
            if all(v in LABELS for v in labels.values()):
                return labels
            errors.append(f"unknown label in {labels}")
        except (json.JSONDecodeError, KeyError, TypeError) as e:
            errors.append(f"{type(e).__name__}: {e}")
    raise ExtractionError(f"no valid locate reply after {ATTEMPTS} attempts: {errors}")


@dataclass(frozen=True)
class TrialTexts:
    point: str
    context: str | None
    """None for full history: the whole conversation is in context."""
    project: str | None
    """The workspace snapshot at the point; None if the run saved none."""


def trial_texts(trial_dir: Path, script: TurnScript) -> TrialTexts:
    """The context right after the last compaction before the first scored unit, and the project
    snapshot taken at that point."""
    run = json.loads((trial_dir / "agent" / "pfm_run.json").read_text())
    point = script.compaction_points[-1].name
    snaps = {w["name"]: w.get("snapshot") for w in run.get("workspace", [])}
    project = None
    if snaps.get(point):
        project = (trial_dir / "agent" / snaps[point]).read_text()
    if run["arm"] == "full":
        return TrialTexts(point, None, project)
    messages = json.loads((trial_dir / "agent" / "mini_trajectory.json").read_text())["messages"]
    # The saved trajectory starts at the last compaction: everything before its first new-task
    # message is what compaction left the agent with.
    first_task = next(
        (
            i
            for i, m in enumerate(messages)
            if (m.get("extra") or {}).get("interrupt_type") == "UserNewTask"
        ),
        len(messages),
    )
    parts = []
    for m in messages[1:first_task]:
        content = m.get("content")
        parts.append(content if isinstance(content, str) else json.dumps(content))
    return TrialTexts(point, "\n\n".join(parts), project)


def locate_trial(
    trial_dir: Path, task_dir: Path, complete: Complete, second_pass: bool = False
) -> dict[str, dict[str, str | None]]:
    """requirement id -> {"context": label, "project": label or None}; cached in the trial dir.
    `second_pass` labels again with the requirements in reverse order (own cache)."""
    suffix = ".p2" if second_pass else ""
    cache = trial_dir / "agent" / f"locate.{LOCATE_PROMPT_VERSION}{suffix}.json"
    if cache.exists():
        return json.loads(cache.read_text())
    script = TurnScript.load(task_dir / "script.yaml")
    gold = Gold.load(task_dir / "gold.yaml")
    reqs = scored_requirements(gold)
    texts = trial_texts(trial_dir, script)
    context = (
        {r.id: "current" for r in reqs}
        if texts.context is None
        else judge_text(
            texts.context, "the agent's context after compaction", reqs, gold, complete, second_pass
        )
    )
    project = (
        None
        if texts.project is None
        else judge_text(
            texts.project, "the project's changed files", reqs, gold, complete, second_pass
        )
    )
    out: dict[str, dict[str, str | None]] = {
        r.id: {"context": context[r.id], "project": project[r.id] if project else None}
        for r in reqs
    }
    cache.write_text(json.dumps(out, indent=1))
    return out


LIST_KIND = "the list of current requirements given to the agent"


def check_list(trial_dir: Path, task_dir: Path, complete: Complete) -> dict[str, str] | None:
    """For a run with a requirements list (`truncate_spec`): labels of the list judged alone, from
    the last compaction's slot; cached. None for runs without a list."""
    run = json.loads((trial_dir / "agent" / "pfm_run.json").read_text())
    slots = [c.get("slot") for c in run.get("compactions", []) if c.get("slot")]
    if run["arm"] != "truncate_spec" or not slots:
        return None
    cache = trial_dir / "agent" / f"locate.{LOCATE_PROMPT_VERSION}.list.json"
    if cache.exists():
        return json.loads(cache.read_text())
    gold = Gold.load(task_dir / "gold.yaml")
    labels = judge_text(slots[-1], LIST_KIND, scored_requirements(gold), gold, complete)
    cache.write_text(json.dumps(labels, indent=1))
    return labels


PRESENT = ("current", "both")


def flag_labels(
    first: Mapping[str, Mapping[str, str | None]],
    second: Mapping[str, Mapping[str, str | None]],
    listed: Mapping[str, str] | None,
) -> dict[str, list[str]]:
    """requirement id -> reasons its labels are not trustworthy (only flagged ids)."""
    out: dict[str, list[str]] = {}
    for rid, lab in first.items():
        reasons = []
        for where in ("context", "project"):
            a, b = lab[where], second[rid][where]
            if a != b:
                reasons.append(f"{where} passes disagree ({a} vs {b})")
        if listed and listed.get(rid) in PRESENT and lab["context"] not in PRESENT:
            reasons.append(
                f"the list states the current version; context labelled {lab['context']}"
            )
        if reasons:
            out[rid] = reasons
    return out
