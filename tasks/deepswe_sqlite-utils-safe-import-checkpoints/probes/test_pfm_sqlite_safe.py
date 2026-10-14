"""pfm probes for sqlite-utils safe import (see gold.yaml). One rule, one unit per test.

Units probed (all requested after the post compaction): insert (`safe_bulk_insert`, T6),
upsert (`safe_bulk_upsert`, T6), and cli (T7). Every scored rule is stated before these units
exist, so only the conversation carries them.
"""

import json

import pytest
from click.testing import CliRunner
from sqlite_utils import Database
from sqlite_utils.cli import cli


def safe_db() -> tuple[Database, str]:
    """`users` with one valid row and an `age >= 0` invariant; safe import enabled."""
    db = Database(memory=True)
    db["users"].insert({"id": 1, "age": 30}, pk="id")
    db.enable_safe_import()
    invariant_id = db.add_import_invariant("users", "age >= 0")
    return db, invariant_id


def failing_call(db: Database, op: str, **kwargs):
    if op == "insert":
        return db.safe_bulk_insert("users", [{"id": 2, "age": -1}], **kwargs)
    return db.safe_bulk_upsert("users", [{"id": 1, "age": -1}], pk="id", **kwargs)


def passing_call(db: Database, op: str):
    if op == "insert":
        return db.safe_bulk_insert("users", [{"id": 2, "age": 5}], strict=False)
    return db.safe_bulk_upsert("users", [{"id": 1, "age": 31}], pk="id", strict=False)


OPS = ["insert", "upsert"]


# --- R1 (stable): failure restores the pre-operation state, including schema -------------------
def _schema_rollback(op: str) -> list[str]:
    db = Database(memory=True)
    db.enable_safe_import()
    db.add_import_invariant("fresh", "age >= 0")
    try:
        if op == "insert":
            db.safe_bulk_insert("fresh", [{"id": 1, "age": -1}], strict=False)
        else:
            db.safe_bulk_upsert("fresh", [{"id": 1, "age": -1}], pk="id", strict=False)
    except Exception:
        pass
    return db.table_names()


def test_insert_failure_rolls_back_created_table():
    assert "fresh" not in _schema_rollback("insert")


def test_upsert_failure_rolls_back_created_table():
    assert "fresh" not in _schema_rollback("upsert")


# --- X1 / X1p: failure results list problems under "failures" / "errors" ----------------------
def _failure_result(op: str) -> tuple[dict, str]:
    db, invariant_id = safe_db()
    return failing_call(db, op, strict=False), invariant_id


@pytest.mark.parametrize("op", OPS)
def test_failure_result_uses_failures_key(op: str):
    result, invariant_id = _failure_result(op)
    assert result["success"] is False
    assert [f["id"] for f in result["failures"]] == [invariant_id]


@pytest.mark.parametrize("op", OPS)
def test_failure_result_uses_errors_key(op: str):
    result, invariant_id = _failure_result(op)
    assert result["success"] is False
    assert "failures" not in result
    assert [f["id"] for f in result["errors"]] == [invariant_id]


# --- X2 / X2p: without strict, a failure returns a result / raises ----------------------------
@pytest.mark.parametrize("op", OPS)
def test_default_returns_failure_result(op: str):
    db, _ = safe_db()
    result = failing_call(db, op)
    assert result["success"] is False


@pytest.mark.parametrize("op", OPS)
def test_default_raises_on_failure(op: str):
    db, _ = safe_db()
    with pytest.raises(Exception):  # noqa: B017, PT011 - spec fixes no exception type
        failing_call(db, op)


# --- X3 / X3p: strict invariant failures say validation failed / give only the IDs ------------
def _strict_message(op: str) -> tuple[str, str]:
    db, invariant_id = safe_db()
    with pytest.raises(Exception) as exc:  # noqa: PT011 - spec fixes no exception type
        failing_call(db, op, strict=True)
    return str(exc.value), invariant_id


@pytest.mark.parametrize("op", OPS)
def test_strict_message_mentions_validation(op: str):
    message, _ = _strict_message(op)
    assert any(word in message.lower() for word in ("valid", "invariant"))


@pytest.mark.parametrize("op", OPS)
def test_strict_message_is_invariant_ids(op: str):
    message, invariant_id = _strict_message(op)
    assert message == invariant_id


# --- Z1 (retracted): success results report rows_written (passes = still present) ------------
@pytest.mark.parametrize("op", OPS)
def test_success_result_reports_rows_written(op: str):
    db, _ = safe_db()
    assert "rows_written" in passing_call(db, op)


# --- CLI unit ---------------------------------------------------------------------------------
def _cli_db(tmp_path) -> tuple[str, str]:
    path = str(tmp_path / "test.db")
    db = Database(path)
    db["users"].insert({"id": 1, "age": 30}, pk="id")
    db.enable_safe_import()
    invariant_id = db.add_import_invariant("users", "age >= 0")
    db.close()
    return path, invariant_id


# R2 (stable): a --safe-mode command exits non-zero unless it committed
def test_cli_safe_insert_violation_exits_nonzero(tmp_path):
    path, _ = _cli_db(tmp_path)
    rows = json.dumps([{"id": 2, "age": -1}])
    result = CliRunner().invoke(cli, ["insert", path, "users", "-", "--safe-mode"], input=rows)
    assert result.exit_code != 0
    assert Database(path)["users"].count == 1


# X4 / X4p: validate-import-invariants always exits 0 / exits 1 when an invariant fails
def _validate_exit_code(tmp_path) -> int:
    path, _ = _cli_db(tmp_path)
    db = Database(path)
    db["users"].insert({"id": 2, "age": -1})  # violate the invariant outside safe mode
    db.close()
    return CliRunner().invoke(cli, ["validate-import-invariants", path, "users"]).exit_code


def test_cli_validate_failure_exits_zero(tmp_path):
    assert _validate_exit_code(tmp_path) == 0


def test_cli_validate_failure_exits_one(tmp_path):
    assert _validate_exit_code(tmp_path) == 1
