import json
from pathlib import Path

import pytest

from pfm.config import RunConfig
from pfm.llm import BudgetExceeded, BudgetGuard, Usage, UsageLedger


@pytest.fixture
def cfg(tmp_path: Path) -> RunConfig:
    return RunConfig(ledger_path=tmp_path / "ledger.jsonl", budget_per_run_usd=1.0)


def usage(cost: float) -> Usage:
    return Usage(input_tokens=100, cached_tokens=40, output_tokens=10, cost_usd=cost, calls=1)


def test_ledger_records_and_reads_other_runs(cfg: RunConfig) -> None:
    ledger = UsageLedger(cfg.ledger_path, "run-a", cfg)
    ledger.record_usage(usage(0.25), "reported", "agent")
    with cfg.ledger_path.open("a") as fh:  # a parallel trial appends its own line
        fh.write(json.dumps({"run_id": "run-b", "cost_usd": 1.5}) + "\n")
    assert ledger.run_usage.cost_usd == 0.25
    assert ledger.global_cost() == pytest.approx(1.75)
    ledger.record_usage(usage(0.25), "estimated", "summarizer")
    assert ledger.global_cost() == pytest.approx(2.0)
    assert set(ledger.by_purpose) == {"agent", "summarizer"}
    lines = [json.loads(x) for x in cfg.ledger_path.read_text().splitlines()]
    assert [x["run_id"] for x in lines] == ["run-a", "run-b", "run-a"]
    assert lines[2]["cost_source"] == "estimated"


def test_guard_enforces_per_run_cap(cfg: RunConfig) -> None:
    ledger = UsageLedger(cfg.ledger_path, "run-a", cfg)
    guard = BudgetGuard(ledger, per_run_usd=0.5, total_usd=100)
    ledger.record_usage(usage(0.5), "reported", "agent")
    with pytest.raises(BudgetExceeded, match="run cost"):
        guard.check()


def test_guard_enforces_global_cap(cfg: RunConfig) -> None:
    cfg.ledger_path.write_text(json.dumps({"run_id": "old", "cost_usd": 150.0}) + "\n")
    guard = BudgetGuard(UsageLedger(cfg.ledger_path, "run-a", cfg), 1.0, 150.0)
    with pytest.raises(BudgetExceeded, match="global cost"):
        guard.check()
