"""Usage accounting and budget enforcement (SPEC §5.3).

Every paid call (agent steps and summaries) is checked against the `BudgetGuard` first and recorded
in the append-only ledger afterwards. See `pfm.agent.model.MeteredMiniModel`.
"""

import json
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from pfm.config import RunConfig


class BudgetExceeded(RuntimeError):
    """Raised before a call that would run past the per-run or global budget."""


@dataclass
class Usage:
    input_tokens: int = 0
    cached_tokens: int = 0
    output_tokens: int = 0
    reasoning_tokens: int = 0
    cost_usd: float = 0.0
    calls: int = 0

    def add(self, other: "Usage") -> None:
        self.input_tokens += other.input_tokens
        self.cached_tokens += other.cached_tokens
        self.output_tokens += other.output_tokens
        self.reasoning_tokens += other.reasoning_tokens
        self.cost_usd += other.cost_usd
        self.calls += other.calls


class UsageLedger:
    """Append-only JSONL ledger shared by all runs (parallel trials append to the same file)."""

    def __init__(self, path: Path, run_id: str, cfg: RunConfig) -> None:
        self.path = path
        self.run_id = run_id
        self.cfg = cfg
        self.run_usage = Usage()
        self.by_purpose: dict[str, Usage] = {}
        self._global_cost = 0.0
        self._offset = 0
        path.parent.mkdir(parents=True, exist_ok=True)

    def record_usage(
        self,
        usage: Usage,
        source: str,
        purpose: str,
        served_model: str | None = None,
        provider: str | None = None,
    ) -> Usage:
        self.run_usage.add(usage)
        self.by_purpose.setdefault(purpose, Usage()).add(usage)
        line = {
            "ts": time.time(),
            "run_id": self.run_id,
            "purpose": purpose,
            "model": self.cfg.model,
            "served_model": served_model,
            "provider": provider,
            "cost_source": source,
            **asdict(usage),
        }
        with self.path.open("a") as fh:
            fh.write(json.dumps(line) + "\n")
        return usage

    def global_cost(self) -> float:
        """Total cost of every run in the ledger, read incrementally."""
        if not self.path.exists():
            return 0.0
        with self.path.open() as fh:
            fh.seek(self._offset)
            for line in fh:
                if line.endswith("\n"):
                    self._global_cost += float(json.loads(line).get("cost_usd", 0.0))
                    self._offset += len(line.encode())
        return self._global_cost


class BudgetGuard:
    def __init__(self, ledger: UsageLedger, per_run_usd: float, total_usd: float) -> None:
        self.ledger = ledger
        self.per_run_usd = per_run_usd
        self.total_usd = total_usd

    def check(self) -> None:
        run_cost = self.ledger.run_usage.cost_usd
        if run_cost >= self.per_run_usd:
            raise BudgetExceeded(f"run cost ${run_cost:.4f} reached cap ${self.per_run_usd}")
        total = self.ledger.global_cost()
        if total >= self.total_usd:
            raise BudgetExceeded(f"global cost ${total:.4f} reached cap ${self.total_usd}")
