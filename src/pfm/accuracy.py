"""Extractor accuracy against gold active state (SPEC §6, §8.2, ADR-0014).

Gold labels cover only the scored rules and word them differently from the extractor, so a judge
call (the run's model, metered) first maps each gold requirement to the extracted entries that
state the same version of it. The metrics then use the harness's own active-set computation:

- recall: gold-active requirements found among the extracted active entries;
- stale leak: gold-inactive requirements (superseded X', withdrawn Z) still extracted as active;
- precision: of the active extracted entries that match any gold requirement, the share that match
  a gold-active one (entries matching no gold rule, e.g. feature requests, are not counted);
- link accuracy: revised pairs whose X entry (transitively) supersedes an X' entry.
"""

import json
from dataclasses import dataclass
from pathlib import Path

from pfm.extract import Complete, ExtractionError, RequirementState
from pfm.schemas import CompactionPoint, Gold, Requirement, TurnScript, gold_active_state

JUDGE_PROMPT_VERSION = "judge-v1"
JUDGE_PROMPT = """You check a requirement extractor against reference requirements for one \
software task.

For each reference requirement, list the ids of the extracted entries that state the SAME \
requirement: the same behavior, in any wording. An entry that states a different or opposite \
version of that behavior (for example "return a copy" versus "return the live object") does NOT \
match. Most reference requirements match zero or one entry.

Reference requirements:
{reference}

Extracted entries:
{extracted}

Reply with only a JSON object mapping every reference id to a list of extracted ids, e.g. \
{{"G1": ["R3"], "G2": []}}"""

ATTEMPTS = 3

Mapping = dict[str, list[str]]
"""gold requirement id -> ids of extracted entries stating the same requirement."""


def stated_requirements(script: TurnScript, gold: Gold, upto_turn: str) -> list[Requirement]:
    upto = script.turn_index(upto_turn)
    return [r for r in gold.requirements if script.turn_index(r.introduced) <= upto]


def judge_messages(reference: list[Requirement], state: RequirementState) -> list[dict]:
    # Gold ids and kinds are hidden from the judge: G1.. in gold order, text only.
    ref = "\n".join(f"[G{i}] {r.text}" for i, r in enumerate(reference, 1))
    ext = "\n".join(f"[{e.id}] {e.text}" for e in state.requirements)
    prompt = JUDGE_PROMPT.format(reference=ref, extracted=ext)
    return [{"role": "user", "content": prompt}]


def parse_mapping(text: str, reference: list[Requirement], state: RequirementState) -> Mapping:
    """Parse the judge's reply into gold id -> extracted ids. Raises ExtractionError."""
    text = text.strip().removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    try:
        raw = json.loads(text)
    except json.JSONDecodeError as e:
        raise ExtractionError(f"malformed judge reply: {e}") from e
    if not isinstance(raw, dict):
        raise ExtractionError("judge reply is not a JSON object")
    known = {e.id for e in state.requirements}
    mapping: Mapping = {}
    for i, req in enumerate(reference, 1):
        ids = raw.get(f"G{i}")
        if not isinstance(ids, list) or not all(isinstance(x, str) for x in ids):
            raise ExtractionError(f"judge reply lacks a list for G{i}")
        unknown = set(ids) - known
        if unknown:
            raise ExtractionError(f"judge cites unknown entries {sorted(unknown)} for G{i}")
        mapping[req.id] = ids
    return mapping


def judge(reference: list[Requirement], state: RequirementState, complete: Complete) -> Mapping:
    messages = judge_messages(reference, state)
    errors: list[str] = []
    for _ in range(ATTEMPTS):
        try:
            return parse_mapping(complete(messages), reference, state)
        except ExtractionError as e:
            errors.append(str(e))
    raise ExtractionError(f"no valid judge reply after {ATTEMPTS} attempts: {errors}")


def judge_cache_path(extraction_path: Path) -> Path:
    """The judge mapping lives next to the extraction it judges."""
    return extraction_path.with_name(f"{extraction_path.stem}.{JUDGE_PROMPT_VERSION}.json")


def cached_judge(
    extraction_path: Path, reference: list[Requirement], state: RequirementState, complete: Complete
) -> Mapping:
    path = judge_cache_path(extraction_path)
    if path.exists():
        return json.loads(path.read_text())
    mapping = judge(reference, state, complete)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(mapping, indent=1))
    tmp.replace(path)
    return mapping


@dataclass(frozen=True)
class PointAccuracy:
    task_id: str
    point: str
    gold_active: int
    found_active: int
    gold_inactive: int
    leaked: int
    matched_active_entries: int
    correct_active_entries: int
    pairs_revised: int
    links_ok: int

    @property
    def recall(self) -> float | None:
        return self.found_active / self.gold_active if self.gold_active else None

    @property
    def stale_leak(self) -> float | None:
        return self.leaked / self.gold_inactive if self.gold_inactive else None

    @property
    def precision(self) -> float | None:
        m = self.matched_active_entries
        return self.correct_active_entries / m if m else None

    @property
    def link_accuracy(self) -> float | None:
        return self.links_ok / self.pairs_revised if self.pairs_revised else None


def _supersedes_closure(state: RequirementState, entry_id: str) -> set[str]:
    """Every entry `entry_id` replaces, directly or through a chain."""
    by_id = {e.id: e for e in state.requirements}
    seen: set[str] = set()
    todo = list(by_id[entry_id].supersedes)
    while todo:
        old = todo.pop()
        if old not in seen:
            seen.add(old)
            todo.extend(by_id[old].supersedes)
    return seen


def score_point(
    script: TurnScript,
    gold: Gold,
    point: CompactionPoint,
    state: RequirementState,
    mapping: Mapping,
) -> PointAccuracy:
    stated = stated_requirements(script, gold, point.after_turn)
    active_ids = {r.id for r in gold_active_state(script, gold, point.after_turn)}
    extracted_active = {e.id for e in state.active()}

    def found(req_id: str) -> bool:
        return any(e in extracted_active for e in mapping.get(req_id, []))

    gold_active = [r for r in stated if r.id in active_ids]
    gold_inactive = [r for r in stated if r.id not in active_ids]
    matched = {e for ids in mapping.values() for e in ids if e in extracted_active}
    correct = {e for r in gold_active for e in mapping.get(r.id, []) if e in extracted_active}

    pairs = [(old, new) for old, new in gold.revision_pairs() if new.id in {r.id for r in stated}]
    links_ok = sum(
        any(
            set(mapping.get(old.id, [])) & _supersedes_closure(state, e)
            for e in mapping.get(new.id, [])
        )
        for old, new in pairs
    )
    return PointAccuracy(
        task_id=script.task_id,
        point=point.name,
        gold_active=len(gold_active),
        found_active=sum(found(r.id) for r in gold_active),
        gold_inactive=len(gold_inactive),
        leaked=sum(found(r.id) for r in gold_inactive),
        matched_active_entries=len(matched),
        correct_active_entries=len(correct),
        pairs_revised=len(pairs),
        links_ok=links_ok,
    )
