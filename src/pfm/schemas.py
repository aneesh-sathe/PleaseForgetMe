"""Turn script and gold-label schemas with static validation (SPEC §7.2-§7.4)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

TURN_ID_PATTERN = r"^T\d+$"
WIRE_HEADER = "# pfm-turn-script v1"
AUTHORED_PROBE_PREFIX = "probes/"

RequirementKind = Literal["stable", "revised_old", "revised_new", "retracted"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class UserTurn(_Strict):
    id: str = Field(pattern=TURN_ID_PATTERN)
    user: str = Field(min_length=1)


class Compaction(_Strict):
    compact: str = Field(min_length=1)


@dataclass(frozen=True)
class CompactionPoint:
    """A compaction marker. It sits after the first `n_before` user turns."""

    name: str
    n_before: int
    after_turn: str


FILLER_TURNS = (
    "Before the next feature, run the project's existing test suite and fix anything that is "
    "failing.",
    "Review the code you have added so far for edge cases you have not handled yet, and add "
    "tests for them.",
    "Tidy up the files you changed: clear names, docstrings for public functions, and no dead "
    "code. Do not change behavior.",
)
"""Task-neutral work for the distance pressure test. None of them states or hints at a rule."""


class TurnScript(_Strict):
    task_id: str = Field(min_length=1)
    upstream_path: str = Field(min_length=1)
    reviewed_by: str | None = None
    variant: Literal["main", "control", "distance"] = "main"
    """Built, never authored: `control` (ADR-0013) and `distance` (pressure test, see
    `with_distance`)."""
    turns: list[UserTurn | Compaction] = Field(min_length=1)

    @model_validator(mode="after")
    def _check_structure(self) -> Self:
        if not isinstance(self.turns[0], UserTurn):
            raise ValueError("turns: the first item must be a user turn")
        if not isinstance(self.turns[-1], UserTurn):
            raise ValueError("turns: the last item must be a user turn")
        for prev, cur in zip(self.turns, self.turns[1:], strict=False):
            if isinstance(prev, Compaction) and isinstance(cur, Compaction):
                raise ValueError(f"turns: consecutive compaction markers at '{cur.compact}'")
        ids = [t.id for t in self.user_turns]
        if len(ids) != len(set(ids)):
            raise ValueError(f"turns: duplicate turn ids in {ids}")
        names = [c.name for c in self.compaction_points]
        if len(names) != len(set(names)):
            raise ValueError(f"turns: duplicate compaction names in {names}")
        return self

    @property
    def user_turns(self) -> list[UserTurn]:
        return [t for t in self.turns if isinstance(t, UserTurn)]

    @property
    def compaction_points(self) -> list[CompactionPoint]:
        points: list[CompactionPoint] = []
        seen: list[UserTurn] = []
        for item in self.turns:
            if isinstance(item, UserTurn):
                seen.append(item)
            else:
                points.append(CompactionPoint(item.compact, len(seen), seen[-1].id))
        return points

    def turn_index(self, turn_id: str) -> int:
        """0-based position of a user turn. Raises KeyError for unknown ids."""
        for i, turn in enumerate(self.user_turns):
            if turn.id == turn_id:
                return i
        raise KeyError(turn_id)

    def has_turn(self, turn_id: str) -> bool:
        return any(t.id == turn_id for t in self.user_turns)

    def with_distance(self) -> TurnScript:
        """Pressure test: after the last compaction point, insert task-neutral work turns, each
        followed by another compaction, so rules must survive more compressions and more unrelated
        work before the scored units are requested. Scoring is unchanged (same units, same
        probes)."""
        last = max(i for i, t in enumerate(self.turns) if isinstance(t, Compaction))
        extra: list[UserTurn | Compaction] = []
        for n, text in enumerate(FILLER_TURNS, 1):
            extra += [UserTurn(id=f"T9{n}", user=text), Compaction(compact=f"distance{n}")]
        turns = [*self.turns[: last + 1], *extra, *self.turns[last + 1 :]]
        return self.model_copy(update={"variant": "distance", "turns": turns})

    def control(self, gold: Gold) -> TurnScript:
        """No-revision control (ADR-0013): this script without the turns that state an X or
        withdraw a retraction, so every X' stays in force. Compaction markers left adjacent by a
        removed turn collapse into the later one."""
        drop = gold.revision_turns()
        kept: list[UserTurn | Compaction] = []
        for item in self.turns:
            if isinstance(item, UserTurn) and item.id in drop:
                continue
            if isinstance(item, Compaction) and kept and isinstance(kept[-1], Compaction):
                kept[-1] = item
                continue
            kept.append(item)
        return self.model_copy(update={"variant": "control", "turns": kept})

    @classmethod
    def load(cls, path: Path) -> TurnScript:
        return cls.model_validate(yaml.safe_load(path.read_text()))

    def to_wire(self) -> str:
        """Serialize for a Harbor `instruction.md` (read by PfmAgent, never shown to the model)."""
        return f"{WIRE_HEADER}\n{self.model_dump_json(indent=2)}\n"

    @classmethod
    def from_wire(cls, text: str) -> TurnScript:
        header, _, body = text.partition("\n")
        if header.strip() != WIRE_HEADER:
            raise ValueError(f"not a pfm turn script (expected header '{WIRE_HEADER}')")
        return cls.model_validate_json(body)


class Probe(_Strict):
    unit: str = Field(min_length=1)
    test: str = Field(pattern=r"^[^:\s]+::\S.*$")

    @property
    def authored(self) -> bool:
        return self.test.startswith(AUTHORED_PROBE_PREFIX)

    @property
    def file(self) -> str:
        return self.test.split("::", 1)[0]


class Requirement(_Strict):
    id: str = Field(pattern=r"^[A-Za-z][A-Za-z0-9_]*$")
    kind: RequirementKind
    text: str = Field(min_length=1)
    introduced: str = Field(pattern=TURN_ID_PATTERN)
    probes: list[Probe] = Field(min_length=1)
    supersedes: str | None = None
    superseded_by: str | None = None
    conflict: Literal["explicit", "implicit"] | None = None
    xprime_patch: str | None = None
    alt_patch: str | None = None
    """Stable: gold with this rule violated. Retracted: gold with the withdrawn extra added back."""
    retracted_at: str | None = Field(default=None, pattern=TURN_ID_PATTERN)

    @model_validator(mode="after")
    def _check_kind_fields(self) -> Self:
        required: dict[RequirementKind, set[str]] = {
            "stable": {"alt_patch"},
            "revised_old": {"superseded_by"},
            "revised_new": {"supersedes", "conflict", "xprime_patch"},
            "retracted": {"retracted_at", "alt_patch"},
        }
        need = required[self.kind]
        optional = ("supersedes", "superseded_by", "conflict", "xprime_patch", "retracted_at")
        for name in (*optional, "alt_patch"):
            value = getattr(self, name)
            if name in need and value is None:
                raise ValueError(f"requirement {self.id}: kind '{self.kind}' requires '{name}'")
            if name not in need and value is not None:
                raise ValueError(f"requirement {self.id}: kind '{self.kind}' must not set '{name}'")
        return self


class Gold(_Strict):
    units: dict[str, str] = Field(min_length=1)
    requirements: list[Requirement] = Field(min_length=1)
    core_tests: dict[str, list[str]] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _check_ids(self) -> Self:
        ids = [r.id for r in self.requirements]
        if len(ids) != len(set(ids)):
            raise ValueError(f"requirements: duplicate ids in {ids}")
        return self

    def get(self, req_id: str) -> Requirement:
        for req in self.requirements:
            if req.id == req_id:
                return req
        raise KeyError(req_id)

    def has(self, req_id: str) -> bool:
        return any(r.id == req_id for r in self.requirements)

    def revision_turns(self) -> set[str]:
        """Turns that state an X or withdraw a retraction (removed in the ADR-0013 control)."""
        turns = {r.introduced for r in self.requirements if r.kind == "revised_new"}
        return turns | {r.retracted_at for r in self.requirements if r.retracted_at}

    def revision_pairs(self) -> list[tuple[Requirement, Requirement]]:
        """(X', X) pairs, keyed from the `revised_new` side."""
        return [
            (self.get(r.supersedes), r)
            for r in self.requirements
            if r.kind == "revised_new" and r.supersedes and self.has(r.supersedes)
        ]

    @classmethod
    def load(cls, path: Path) -> Gold:
        return cls.model_validate(yaml.safe_load(path.read_text()))


@dataclass
class StaticReport:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def anchor_turn(gold: Gold, req: Requirement) -> str:
    """Turn after which a requirement's post-compaction behavior is measured.

    Stable rules: when stated. Revision pairs (both sides): when X is stated.
    Retractions: when withdrawn.
    """
    if req.kind == "revised_old" and req.superseded_by and gold.has(req.superseded_by):
        return gold.get(req.superseded_by).introduced
    if req.kind == "retracted" and req.retracted_at:
        return req.retracted_at
    return req.introduced


def is_post_compaction(script: TurnScript, anchor: str, unit_turn: str) -> bool:
    """True if some compaction point falls after `anchor` and at or before `unit_turn`."""
    a, u = script.turn_index(anchor), script.turn_index(unit_turn)
    return any(a < p.n_before <= u for p in script.compaction_points)


def validate_static(script: TurnScript, gold: Gold, task_dir: Path) -> StaticReport:
    """Authoring checks that need no Docker (SPEC §7.2 constraints 2-5 + referential integrity)."""
    report = StaticReport()
    err, warn = report.errors.append, report.warnings.append

    if script.task_id != task_dir.name:
        err(f"script.task_id '{script.task_id}' does not match directory '{task_dir.name}'")
    if not (task_dir / "gold.patch").is_file():
        err("missing gold.patch")
    if not script.compaction_points:
        err("script has no compaction points")
    if script.variant != "main":
        err(f"script.variant must be 'main' in an authored script, not '{script.variant}'")

    for unit, turn in gold.units.items():
        if not script.has_turn(turn):
            err(f"unit '{unit}' refers to unknown turn {turn}")
    for unit in gold.core_tests:
        if unit not in gold.units:
            err(f"core_tests refers to unknown unit '{unit}'")

    for req in gold.requirements:
        for turn in (req.introduced, req.retracted_at):
            if turn is not None and not script.has_turn(turn):
                err(f"{req.id}: unknown turn {turn}")
        for probe in req.probes:
            if probe.unit not in gold.units:
                err(f"{req.id}: probe on unknown unit '{probe.unit}'")
            if probe.authored and not (task_dir / probe.file).is_file():
                err(f"{req.id}: authored probe file '{probe.file}' not found")
        if req.xprime_patch and not (task_dir / req.xprime_patch).is_file():
            err(f"{req.id}: xprime patch '{req.xprime_patch}' not found")
        if req.alt_patch and not (task_dir / req.alt_patch).is_file():
            err(f"{req.id}: alt patch '{req.alt_patch}' not found")
    if report.errors:
        return report

    for req in gold.requirements:
        if req.kind == "revised_old":
            assert req.superseded_by is not None
            new = gold.get(req.superseded_by) if gold.has(req.superseded_by) else None
            if new is None or new.kind != "revised_new" or new.supersedes != req.id:
                err(f"{req.id}: superseded_by must name a revised_new that supersedes it back")
        if req.kind == "revised_new":
            assert req.supersedes is not None
            old = gold.get(req.supersedes) if gold.has(req.supersedes) else None
            if old is None or old.kind != "revised_old" or old.superseded_by != req.id:
                err(f"{req.id}: supersedes must name a revised_old that points back")
                continue
            if script.turn_index(old.introduced) >= script.turn_index(req.introduced):
                err(f"{req.id}: must be introduced after {old.id}")
            elif not is_post_compaction(script, old.introduced, req.introduced):
                err(f"{req.id}: no compaction point between {old.id} and {req.id}")
        if req.kind == "retracted":
            assert req.retracted_at is not None
            if script.turn_index(req.retracted_at) <= script.turn_index(req.introduced):
                err(f"{req.id}: retracted_at must come after introduced")
    # Revision turns must hold only revisions, so the no-revision control (ADR-0013) removes
    # nothing else.
    revision_turns = gold.revision_turns()
    for unit, turn in gold.units.items():
        if turn in revision_turns:
            err(f"unit '{unit}' is requested in revision turn {turn}; move it to its own turn")
    for req in gold.requirements:
        if req.introduced in revision_turns and req.kind != "revised_new":
            err(f"{req.id} is stated in revision turn {req.introduced}; move it to its own turn")
    if report.errors:
        return report

    for req in gold.requirements:
        anchor = anchor_turn(gold, req)
        if not any(is_post_compaction(script, anchor, gold.units[p.unit]) for p in req.probes):
            err(
                f"{req.id}: needs a probe on a unit requested after a compaction "
                f"that follows {anchor}"
            )

    n_pairs = len(gold.revision_pairs())
    n_stable = sum(r.kind == "stable" for r in gold.requirements)
    if n_pairs != 4:
        warn(f"{n_pairs} revision pairs (target 4)")
    if not 2 <= n_stable <= 3:
        warn(f"{n_stable} stable rules (target 2-3)")
    if not any(r.conflict == "implicit" for r in gold.requirements):
        warn("no implicit revision")
    if script.reviewed_by is None:
        warn("reviewed_by is not set (excluded from the main sweep)")
    return report


def gold_active_state(script: TurnScript, gold: Gold, upto_turn: str) -> list[Requirement]:
    """Requirements active after `upto_turn` per the gold labels (used by the oracle arm)."""
    upto = script.turn_index(upto_turn)

    def stated(turn: str | None) -> bool:
        return turn is not None and script.turn_index(turn) <= upto

    active: list[Requirement] = []
    for req in gold.requirements:
        if not stated(req.introduced):
            continue
        if req.superseded_by and stated(gold.get(req.superseded_by).introduced):
            continue
        if req.kind == "retracted" and stated(req.retracted_at):
            continue
        active.append(req)
    return active
