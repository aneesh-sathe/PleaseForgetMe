"""Requirement extraction from scripted user turns, cached and shared by arms (SPEC §6, ADR-0006).

The extractor reads only the user turns up to a compaction point (never agent output) and returns a
`RequirementState`. The harness, not the model, computes the active set from `supersedes` and
`retracted`. Results are cached by (task, compaction point, seed, prompt version, model), so every
arm of a seed renders the same extraction and a re-run makes no new calls.
"""

import fcntl
import json
import re
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from pfm.agent.policies import SlotEntry
from pfm.schemas import UserTurn

EXTRACTOR_PROMPT_VERSION = "extract-v1"
EXTRACTOR_PROMPT = """You maintain the requirement list for a software task. Below are the \
developer's messages to a coding assistant, in order, each tagged with its turn id.

List every requirement the developer has stated: features to build and rules the code must \
follow (behaviors, formats, error handling, names, conventions). One requirement per entry, \
written so it can be understood on its own, at most 40 words.

Track how requirements change over time:
- When a later message changes or contradicts an earlier requirement, explicitly or implicitly \
(for example a bug report asking for different behavior), add a NEW entry for the new version \
and list the old entry's id in its "supersedes". Keep the old entry unchanged.
- When a message withdraws a requirement without replacing it, keep the entry and set its \
"retracted" to true.
- "turn" is the turn id of the message where that version was stated.

Number ids R1, R2, ... in the order the requirements were first stated. Reply with only a JSON \
object, no other text:
{{"requirements": [{{"id": "R1", "text": "...", "turn": "T1", "supersedes": [], \
"retracted": false}}]}}

Developer messages:

{turns}"""

ATTEMPTS = 3
"""Extraction attempts before giving up on malformed output (each attempt is a metered call)."""

Complete = Callable[[list[dict]], str]
"""messages -> reply text, using the run's model (metered and budget-guarded by the caller)."""


class ExtractionError(RuntimeError):
    pass


class ExtractedRequirement(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    id: str = Field(pattern=r"^R[1-9][0-9]*$")
    text: str = Field(min_length=1)
    turn: str = Field(min_length=1)
    supersedes: tuple[str, ...] = ()
    retracted: bool = False


class RequirementState(BaseModel):
    """Extracted requirements at one compaction point, in the order they were first stated."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    requirements: tuple[ExtractedRequirement, ...]

    @model_validator(mode="after")
    def _check_links(self) -> Self:
        seen: set[str] = set()
        for req in self.requirements:
            if req.id in seen:
                raise ValueError(f"duplicate id {req.id}")
            for old in req.supersedes:
                if old not in seen:
                    raise ValueError(f"{req.id} supersedes {old}, which is not an earlier entry")
            seen.add(req.id)
        return self

    def superseded_by(self) -> dict[str, str]:
        """old id -> id of the (last) entry that replaces it."""
        return {old: req.id for req in self.requirements for old in req.supersedes}

    def active(self) -> list[ExtractedRequirement]:
        """Not superseded and not retracted. Computed by the harness, not the model (ADR-0006)."""
        replaced = self.superseded_by()
        return [r for r in self.requirements if r.id not in replaced and not r.retracted]

    def slot_entries(self, view: Literal["all", "active"]) -> list[SlotEntry]:
        """`all` for pin_all (every entry with its status), `active` for living_spec."""
        if view == "active":
            return [SlotEntry(r.id, r.text, r.turn, supersedes=r.supersedes) for r in self.active()]
        replaced = self.superseded_by()
        entries = []
        for r in self.requirements:
            status: Literal["active", "superseded", "retracted"] = "active"
            if r.id in replaced:
                status = "superseded"
            elif r.retracted:
                status = "retracted"
            entries.append(
                SlotEntry(r.id, r.text, r.turn, status, r.supersedes, replaced.get(r.id))
            )
        return entries


def extraction_messages(turns: list[UserTurn]) -> list[dict]:
    body = "\n\n".join(f"[{t.id}]\n{t.user.strip()}" for t in turns)
    return [{"role": "user", "content": EXTRACTOR_PROMPT.format(turns=body)}]


_FENCE = re.compile(r"^```(?:json)?\s*\n(.*)\n```\s*$", re.DOTALL)


def parse_state(text: str, turn_ids: list[str]) -> RequirementState:
    """Parse and check the extractor's reply. Raises ExtractionError on anything malformed."""
    text = text.strip()
    if match := _FENCE.match(text):
        text = match.group(1)
    try:
        state = RequirementState.model_validate(json.loads(text))
    except (json.JSONDecodeError, ValidationError) as e:
        raise ExtractionError(f"malformed extraction: {e}") from e
    for req in state.requirements:
        if req.turn not in turn_ids:
            raise ExtractionError(f"{req.id} cites turn {req.turn}, not one of {turn_ids}")
    return state


def extract(
    turns: list[UserTurn], complete: Complete, attempts: int = ATTEMPTS
) -> RequirementState:
    """Extract requirement state from `turns`, retrying malformed replies."""
    messages = extraction_messages(turns)
    turn_ids = [t.id for t in turns]
    errors: list[str] = []
    for _ in range(attempts):
        try:
            return parse_state(complete(messages), turn_ids)
        except ExtractionError as e:
            errors.append(str(e))
    raise ExtractionError(f"no valid extraction after {attempts} attempts: {errors}")


@dataclass(frozen=True)
class CacheKey:
    task_id: str
    point: str
    seed: int
    model: str
    prompt_version: str = EXTRACTOR_PROMPT_VERSION

    def relpath(self) -> Path:
        model = re.sub(r"[^A-Za-z0-9._-]+", "_", self.model)
        return Path(
            self.task_id, self.point, f"seed{self.seed}", self.prompt_version, model + ".json"
        )


class ExtractionCache:
    """One JSON file per key. A per-key file lock makes concurrent arms of a seed wait for the
    first extraction instead of making their own."""

    def __init__(self, root: Path) -> None:
        self.root = root

    def path(self, key: CacheKey) -> Path:
        return self.root / key.relpath()

    @contextmanager
    def _locked(self, key: CacheKey) -> Iterator[None]:
        path = self.path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.with_suffix(".lock").open("w") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(fh, fcntl.LOCK_UN)

    def get(self, key: CacheKey) -> RequirementState | None:
        path = self.path(key)
        if not path.exists():
            return None
        return RequirementState.model_validate(json.loads(path.read_text())["state"])

    def put(self, key: CacheKey, state: RequirementState) -> None:
        path = self.path(key)
        record = {"key": key.__dict__, "state": state.model_dump(mode="json")}
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(record, indent=1))
        tmp.replace(path)

    def get_or_extract(
        self, key: CacheKey, turns: list[UserTurn], complete: Complete
    ) -> RequirementState:
        with self._locked(key):
            cached = self.get(key)
            if cached is not None:
                return cached
            state = extract(turns, complete)
            self.put(key, state)
            return state
