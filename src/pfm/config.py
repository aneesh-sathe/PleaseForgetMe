"""Run configuration shared by every arm (SPEC §5). Defaults are the pilot values from the ADRs."""

from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

CHARS_PER_TOKEN = 4
"""Approximate tokenizer used for caps (ADR-0005). Applied identically in every arm."""


def approx_tokens(text: str) -> int:
    return -(-len(text) // CHARS_PER_TOKEN)


def truncate_to_tokens(text: str, max_tokens: int, marker: str = "") -> str:
    """Cut `text` to about `max_tokens`, appending `marker` (formatted with `{omitted}`) if cut."""
    limit = max_tokens * CHARS_PER_TOKEN
    if len(text) <= limit:
        return text
    return text[:limit] + marker.format(omitted=len(text) - limit)


class RunConfig(BaseModel):
    """Knobs that must be identical across arms within one experiment."""

    model_config = ConfigDict(extra="forbid")

    # Model (ADR-0004)
    # Dated snapshot: the plain id was routed to it from 2026-10-17 on (ADR-0020).
    model: str = "deepseek/deepseek-v4.1-flash-1017"
    provider_order: list[str] = Field(default_factory=lambda: ["DeepSeek"])
    reasoning_effort: Literal["xhigh", "high", "medium", "low", "minimal", "none"] = "medium"
    temperature: float | None = None
    request_timeout_sec: int = 600
    # Transient-error retries are stock mini-swe-agent's (10 attempts, exponential 4-60s).
    # Fallback prices (USD per 1M tokens) when OpenRouter does not report cost: the DeepSeek
    # provider's list prices for deepseek-v4.1-flash (OpenRouter /api/v1/models, 2026-10-15).
    price_input_per_m: float = 0.30
    price_cached_per_m: float = 0.006
    price_output_per_m: float = 1.20

    # Turn protocol (SPEC §5.1, ADR-0001, ADR-0011). Tool-output truncation is stock (10K chars).
    max_model_calls_per_turn: int = 60
    """Sets the stock step_limit to this times the number of user turns."""
    exec_timeout_sec: int | None = None
    """Per-command timeout; None keeps the stock default (30s)."""

    # Compaction caps (ADR-0005) and context ceiling (ADR-0009)
    b_sum: int = 2_000
    b_slot: int = 1_500
    max_context_tokens: int = 1_000_000
    """Safety ceiling (ADR-0009): the DeepSeek provider's 1,048,576-token window, minus room for the
    reply. The pilot's full-history runs reached 368K tokens."""

    # Budget (SPEC §5.3)
    budget_per_run_usd: float = 2.0
    budget_total_usd: float = 150.0
    ledger_path: Path = Path("runs/ledger.jsonl")

    # The project as a second memory (pivot experiment, pfm.agent.workspace)
    snapshot_workspace: bool = True
    """Save the agent's changes to the project at every scripted point."""
    scrub_workspace: bool = False
    """At every scripted point, remove the agent's own tests, notes and scratch files."""

    # Requirement extraction cache, shared by every arm of a seed (SPEC §6, ADR-0006)
    seed: int = 0
    """Noise-seed index. Arms of one seed share an extraction; another seed re-extracts."""
    extract_cache_dir: Path = Path("runs/extract_cache")
