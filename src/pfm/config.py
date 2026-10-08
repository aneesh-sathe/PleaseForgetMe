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
    model: str = "deepseek/deepseek-v4.1-flash"
    provider_order: list[str] = Field(default_factory=lambda: ["DeepSeek"])
    reasoning_effort: Literal["xhigh", "high", "medium", "low", "minimal", "none"] = "medium"
    temperature: float | None = None
    request_timeout_sec: int = 600
    max_retries: int = 3
    # pfm-level retries for transient provider errors (on top of the SDK's own retries)
    transient_retry_attempts: int = 6
    transient_retry_base_delay_sec: float = 2.0
    transient_retry_max_delay_sec: float = 60.0
    # Fallback prices (USD per 1M tokens) when OpenRouter does not report cost.
    price_input_per_m: float = 0.15
    price_cached_per_m: float = 0.003
    price_output_per_m: float = 0.60

    # Turn protocol (SPEC §5.1, ADR-0001)
    max_model_calls_per_turn: int = 60
    tool_output_cap_tokens: int = 8_000
    exec_timeout_sec: int = 600

    # Compaction caps (ADR-0005) and context ceiling (ADR-0009)
    b_sum: int = 2_000
    b_slot: int = 1_500
    max_context_tokens: int = 250_000

    # Budget (SPEC §5.3)
    budget_per_run_usd: float = 2.0
    budget_total_usd: float = 150.0
    ledger_path: Path = Path("runs/ledger.jsonl")
