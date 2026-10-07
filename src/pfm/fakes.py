"""Deterministic stand-ins for paid components, used by tests and the $0 end-to-end run."""

import json
import uuid
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from pydantic import Field

from pfm.config import approx_tokens


class ScriptedChatModel(BaseChatModel):
    """Returns pre-written AI messages in order and records every prompt it receives.

    Usage metadata is synthesized (approximate tokens, zero cost) when a response lacks it,
    so metering and the context ceiling behave as with a real model.
    """

    responses: list[AIMessage]
    prompts: list[list[BaseMessage]] = Field(default_factory=list)
    cursor: int = 0

    @property
    def _llm_type(self) -> str:
        return "pfm-scripted"

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> "ScriptedChatModel":  # type: ignore[override]
        return self

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        if self.cursor >= len(self.responses):
            raise RuntimeError(f"ScriptedChatModel exhausted after {self.cursor} responses")
        self.prompts.append(list(messages))
        msg = self.responses[self.cursor].model_copy(deep=True)
        self.cursor += 1
        if msg.usage_metadata is None:
            prompt_tokens = sum(approx_tokens(str(m.content)) for m in messages)
            out_tokens = approx_tokens(str(msg.content)) + 10 * len(msg.tool_calls)
            msg.usage_metadata = {
                "input_tokens": prompt_tokens,
                "output_tokens": out_tokens,
                "total_tokens": prompt_tokens + out_tokens,
            }
        msg.response_metadata = {**msg.response_metadata, "cost": 0.0}
        return ChatResult(generations=[ChatGeneration(message=msg)])

    @classmethod
    def from_specs(cls, specs: Sequence[dict[str, Any]]) -> "ScriptedChatModel":
        """Build from `[{"content": str, "tool_calls": [{"name": str, "args": {...}}]}]`."""
        responses = [
            AIMessage(
                content=spec.get("content", ""),
                tool_calls=[
                    {"name": c["name"], "args": c["args"], "id": f"call_{uuid.uuid4().hex[:8]}"}
                    for c in spec.get("tool_calls", [])
                ],
            )
            for spec in specs
        ]
        return cls(responses=responses)

    @classmethod
    def from_file(cls, path: Path) -> "ScriptedChatModel":
        return cls.from_specs(json.loads(path.read_text()))
