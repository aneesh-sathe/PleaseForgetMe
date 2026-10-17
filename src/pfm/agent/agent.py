"""Stock mini-swe-agent InteractiveAgent with the human replaced by a turn script (SPEC §5).

Stock interactive mode: when the agent submits, the human may type a new task, which stock code
injects as `The user added a new task: <text>`. We change exactly two things:

1. `_prompt_and_handle_slash_commands` (the only place stock code reads human input) returns the
   next scripted turn instead of reading the terminal, or "" when the script is done (stock then
   ends the run).
2. `add_messages` applies the arm's compaction immediately before that new-task message is added.
   This is the experimental manipulation. It runs at that point, not in (1), because stock code
   appends the submit call's tool result after (1) returns, which would otherwise leave a tool
   result without its call in the compacted history.

Safety net (ADR-0009): `query`, stock's documented hook point, compacts a compacting arm once more
when the prompt would cross the context ceiling mid-turn (an emergency compaction, logged). The
full arm has no compactor; its model call stops the run as `context_overflow` instead.

Run with stock `mini.yaml` in `yolo` mode (no confirmations) and stock `confirm_exit: true`.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from jinja2 import StrictUndefined, Template
from minisweagent.agents.interactive import InteractiveAgent

from pfm.agent.model import estimate_prompt_tokens
from pfm.schemas import Compaction, CompactionPoint, TurnScript, UserTurn

NEW_TASK_TYPE = "UserNewTask"


@dataclass
class TurnLog:
    turn_id: str
    start_call: int
    end_call: int | None = None


@dataclass
class ScriptState:
    """Turns and compaction points still to come, plus what happened so far."""

    pending: list[UserTurn | Compaction]
    points: list[CompactionPoint]
    workspace: list[dict[str, Any]] = field(default_factory=list)
    """What `point_hook` did at each scripted point (snapshots, cleaning)."""
    turns: list[TurnLog] = field(default_factory=list)
    compactions: list[dict[str, Any]] = field(default_factory=list)
    pending_point: CompactionPoint | None = None


Compactor = Callable[[list[dict], CompactionPoint], tuple[list[dict], dict[str, Any]]]
"""(messages, point) -> (compacted messages, what the policy rendered, saved with the record)."""


class ScriptedUserAgent(InteractiveAgent):
    def __init__(
        self,
        *args: Any,
        compactor: Compactor | None = None,
        context_ceiling: int | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(*args, **kwargs)
        self.compactor = compactor
        self.context_ceiling = context_ceiling
        self.point_hook: Callable[[CompactionPoint], dict[str, Any]] | None = None
        self.script_state: ScriptState | None = None

    def render_instance(self, task: str) -> dict:
        """The stock instance message (stock instructions) with `task` as its {{task}}."""
        template = Template(self.config.instance_template, undefined=StrictUndefined)
        return self.model.format_message(
            role="user", content=template.render(**self.get_template_vars(task=task))
        )

    def run_script(self, script: TurnScript) -> dict:
        first, *rest = script.turns
        assert isinstance(first, UserTurn)
        self.script_state = ScriptState(pending=list(rest), points=list(script.compaction_points))
        self.script_state.turns.append(TurnLog(first.id, start_call=0))
        return self.run(task=first.user)

    # -- stock human-input hook: answer with the next scripted turn ---------------------------
    def _prompt_and_handle_slash_commands(self, prompt: str, *, _multiline: bool = False) -> str:
        state = self.script_state
        assert state is not None, "use run_script()"
        state.turns[-1].end_call = self.n_calls
        while state.pending and isinstance(state.pending[0], Compaction):
            state.pending.pop(0)
            state.pending_point = state.points.pop(0)
        if not state.pending:
            return ""  # stock: empty input -> the agent finishes
        turn = state.pending.pop(0)
        assert isinstance(turn, UserTurn)
        state.turns.append(TurnLog(turn.id, start_call=self.n_calls))
        return turn.user

    # -- compaction right before the stock new-task message ------------------------------------
    def add_messages(self, *messages: dict) -> list[dict]:
        state = self.script_state
        is_new_task = any(
            m.get("extra", {}).get("interrupt_type") == NEW_TASK_TYPE for m in messages
        )
        if is_new_task and state is not None and state.pending_point is not None:
            point, state.pending_point = state.pending_point, None
            if self.point_hook is not None:  # runs in every arm, before any compaction
                state.workspace.append({"name": point.name, **self.point_hook(point)})
            if self.compactor is not None:
                self._compact(point, emergency=False)
        return super().add_messages(*messages)

    # -- emergency compaction at the context ceiling (ADR-0009) --------------------------------
    def query(self) -> dict:
        state = self.script_state
        if (
            self.compactor is not None
            and self.context_ceiling is not None
            and state is not None
            and estimate_prompt_tokens(self.messages) > self.context_ceiling
        ):
            # The extraction for this point covers the user turns so far, current one included.
            turn = state.turns[-1].turn_id
            self._compact(CompactionPoint(f"emergency@{turn}", len(state.turns), turn), True)
        return super().query()

    def _compact(self, point: CompactionPoint, emergency: bool) -> None:
        state = self.script_state
        assert self.compactor is not None
        assert state is not None
        before = len(self.messages)
        self.messages, log = self.compactor(self.messages, point)
        state.compactions.append(
            {
                "name": point.name,
                "after_turn": point.after_turn,
                "emergency": emergency,
                "at_call": self.n_calls,
                "messages_before": before,
                "messages_after": len(self.messages),
                **log,
            }
        )
