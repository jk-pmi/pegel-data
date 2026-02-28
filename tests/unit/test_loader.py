"""Unit tests for pipeline/loader.py — atomic DuckDB loader and run log writer."""

from __future__ import annotations

import uuid
from unittest.mock import patch, MagicMock

import duckdb
import pytest

from pegel.pipeline.loader import load_to_warehouse, write_run_log, ensure_run_log_table
from pegel.contracts.models import Contract


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def make_contract(table: str, mode: str = "append") -> Contract:
    return Contract.model_validate({
        "name": "test_contract",
        "version": 1,
        "target": {"table": table, "mode": mode},
        "columns": [
            {"name": "id", "type": "int"},
            {"name": "val", "type": "string"},
        ],
    })


def setup_staging(db: duckdb.DuckDBPyConnection, rows: list[tuple]) -> None:
    """Create _pegel_staging with test data."""
    db.execute("CREATE OR REPLACE TABLE _pegel_staging (id BIGINT, val VARCHAR)")
    for row in rows:
        db.execute("INSERT INTO _pegel_staging VALUES (?, ?)", row)


# ===========================================================================
# load_to_warehouse tests
# ===========================================================================

class TestLoadToWarehouseAppend:
    def test_append_to_empty_table_creates_table(self, in_memory_db):
        """Append to non-existent table: table created with staging rows."""
        setup_staging(in_memory_db, [(1, "a"), (2, "b"), (3, "c")])
        contract = make_contract("my_table", mode="append")
        result = load_to_warehouse(in_memory_db, "_pegel_staging", contract)
        assert result == 3
        count = in_memory_db.execute("SELECT COUNT(*) FROM my_table").fetchone()[0]
        assert count == 3

    def test_append_adds_to_existing_rows(self, in_memory_db):
        """Append to existing table: existing + new rows both present."""
        in_memory_db.execute("CREATE TABLE my_table (id BIGINT, val VARCHAR)")
        in_memory_db.execute("INSERT INTO my_table VALUES (10, 'x'), (20, 'y')")
        setup_staging(in_memory_db, [(1, "a"), (2, "b"), (3, "c")])
        contract = make_contract("my_table", mode="append")
        result = load_to_warehouse(in_memory_db, "_pegel_staging", contract)
        assert result == 5

    def test_append_returns_total_row_count(self, in_memory_db):
        """load_to_warehouse returns row count in warehouse table after load."""
        setup_staging(in_memory_db, [(1, "a")])
        contract = make_contract("my_table", mode="append")
        result = load_to_warehouse(in_memory_db, "_pegel_staging", contract)
        assert result == 1


class TestLoadToWarehouseReplace:
    def test_replace_existing_rows(self, in_memory_db):
        """Replace mode: warehouse replaced entirely by staging rows."""
        in_memory_db.execute("CREATE TABLE my_table (id BIGINT, val VARCHAR)")
        in_memory_db.execute("INSERT INTO my_table VALUES (10, 'x'), (20, 'y')")
        setup_staging(in_memory_db, [(1, "a"), (2, "b"), (3, "c")])
        contract = make_contract("my_table", mode="replace")
        result = load_to_warehouse(in_memory_db, "_pegel_staging", contract)
        assert result == 3
        ids = in_memory_db.execute("SELECT id FROM my_table ORDER BY id").fetchall()
        assert ids == [(1,), (2,), (3,)]

    def test_replace_on_nonexistent_table(self, in_memory_db):
        """Replace on non-existent table: table created with staging rows."""
        setup_staging(in_memory_db, [(1, "a"), (2, "b")])
        contract = make_contract("new_table", mode="replace")
        result = load_to_warehouse(in_memory_db, "_pegel_staging", contract)
        assert result == 2

    def test_replace_returns_correct_count(self, in_memory_db):
        """Replace mode returns number of rows in new warehouse table."""
        setup_staging(in_memory_db, [(1, "a"), (2, "b"), (3, "c")])
        contract = make_contract("my_table", mode="replace")
        result = load_to_warehouse(in_memory_db, "_pegel_staging", contract)
        assert result == 3


class TestLoadToWarehouseInvalidMode:
    def test_invalid_mode_raises_value_error(self, in_memory_db):
        """Invalid mode raises ValueError with descriptive message."""
        setup_staging(in_memory_db, [(1, "a")])
        contract = make_contract("my_table", mode="bad")
        with pytest.raises(ValueError, match="Unknown load mode: 'bad'"):
            load_to_warehouse(in_memory_db, "_pegel_staging", contract)


class _FailingExecuteWrapper:
    """Wraps a DuckDB connection to raise on a specific SQL pattern."""

    def __init__(self, db, fail_on: str):
        self._db = db
        self._fail_on = fail_on

    def execute(self, sql, *args, **kwargs):
        if self._fail_on in sql:
            raise RuntimeError(f"Simulated failure on: {self._fail_on}")
        return self._db.execute(sql, *args, **kwargs)

    def __getattr__(self, name):
        return getattr(self._db, name)


class TestLoadToWarehouseAtomicRollback:
    def test_failed_insert_leaves_existing_data_unchanged(self, in_memory_db):
        """Atomic rollback: exception during load leaves original data intact."""
        # Pre-existing data
        in_memory_db.execute("CREATE TABLE my_table (id BIGINT, val VARCHAR)")
        in_memory_db.execute("INSERT INTO my_table VALUES (99, 'original')")
        setup_staging(in_memory_db, [(1, "a"), (2, "b")])
        contract = make_contract("my_table", mode="append")

        # Simulate failure: the wrapper raises when INSERT INTO my_table is called
        failing_db = _FailingExecuteWrapper(in_memory_db, fail_on="INSERT INTO my_table")

        with pytest.raises(RuntimeError, match="Simulated failure"):
            load_to_warehouse(failing_db, "_pegel_staging", contract)

        # Original data must be preserved (rollback worked)
        rows = in_memory_db.execute("SELECT * FROM my_table").fetchall()
        assert rows == [(99, "original")]


class TestLoadToWarehouseSchemaCreation:
    def test_dotted_table_name_creates_schema(self, in_memory_db):
        """Table name with dot (schema.table) creates schema automatically."""
        setup_staging(in_memory_db, [(1, "a"), (2, "b")])
        contract = make_contract("test_schema.test_table", mode="append")
        result = load_to_warehouse(in_memory_db, "_pegel_staging", contract)
        assert result == 2
        count = in_memory_db.execute(
            "SELECT COUNT(*) FROM test_schema.test_table"
        ).fetchone()[0]
        assert count == 2


# ===========================================================================
# ensure_run_log_table tests
# ===========================================================================

class TestEnsureRunLogTable:
    def test_creates_pegel_runs_table(self, in_memory_db):
        """ensure_run_log_table creates the pegel_runs table."""
        ensure_run_log_table(in_memory_db)
        count = in_memory_db.execute(
            "SELECT COUNT(*) FROM information_schema.tables WHERE table_name = 'pegel_runs'"
        ).fetchone()[0]
        assert count == 1

    def test_idempotent_second_call_is_noop(self, in_memory_db):
        """Calling ensure_run_log_table twice does not raise."""
        ensure_run_log_table(in_memory_db)
        ensure_run_log_table(in_memory_db)  # Should not raise
        count = in_memory_db.execute(
            "SELECT COUNT(*) FROM information_schema.tables WHERE table_name = 'pegel_runs'"
        ).fetchone()[0]
        assert count == 1


# ===========================================================================
# write_run_log tests
# ===========================================================================

def make_run_log_kwargs(**overrides):
    defaults = dict(
        run_id=uuid.uuid4().hex,
        source_path="/data/sales.csv",
        contract_name="monthly_sales",
        contract_version=1,
        recipe_source="cache",
        mode="append",
        rows_in=100,
        rows_out=98,
        pass_count=95,
        fail_count=5,
        pass_rate=0.95,
        status="partial",
    )
    defaults.update(overrides)
    return defaults


class TestWriteRunLog:
    def test_inserts_one_row(self, in_memory_db):
        """write_run_log inserts exactly one row into pegel_runs."""
        ensure_run_log_table(in_memory_db)
        write_run_log(in_memory_db, **make_run_log_kwargs())
        count = in_memory_db.execute("SELECT COUNT(*) FROM pegel_runs").fetchone()[0]
        assert count == 1

    def test_row_contains_correct_fields(self, in_memory_db):
        """write_run_log writes all fields correctly."""
        run_id = uuid.uuid4().hex
        write_run_log(
            in_memory_db,
            run_id=run_id,
            source_path="/data/sales.csv",
            contract_name="monthly_sales",
            contract_version=2,
            recipe_source="ai",
            mode="replace",
            rows_in=50,
            rows_out=48,
            pass_count=48,
            fail_count=2,
            pass_rate=0.96,
            status="partial",
        )
        row = in_memory_db.execute(
            "SELECT run_id, source_path, contract_name, contract_version, "
            "recipe_source, mode, rows_in, rows_out, pass_count, fail_count, "
            "pass_rate, status FROM pegel_runs"
        ).fetchone()
        assert row[0] == run_id
        assert row[1] == "/data/sales.csv"
        assert row[2] == "monthly_sales"
        assert row[3] == 2
        assert row[4] == "ai"
        assert row[5] == "replace"
        assert row[6] == 50
        assert row[7] == 48
        assert row[8] == 48
        assert row[9] == 2
        assert abs(row[10] - 0.96) < 0.0001
        assert row[11] == "partial"

    def test_two_calls_produce_two_rows_with_different_run_ids(self, in_memory_db):
        """Multiple write_run_log calls produce multiple rows with unique run_ids."""
        ensure_run_log_table(in_memory_db)
        id1 = uuid.uuid4().hex
        id2 = uuid.uuid4().hex
        write_run_log(in_memory_db, **make_run_log_kwargs(run_id=id1))
        write_run_log(in_memory_db, **make_run_log_kwargs(run_id=id2))
        rows = in_memory_db.execute("SELECT run_id FROM pegel_runs").fetchall()
        assert len(rows) == 2
        run_ids = {r[0] for r in rows}
        assert id1 in run_ids
        assert id2 in run_ids

    def test_status_success_when_all_pass(self, in_memory_db):
        """Status 'success' when all rows pass (pass_count == rows_in)."""
        ensure_run_log_table(in_memory_db)
        write_run_log(in_memory_db, **make_run_log_kwargs(
            pass_count=100, fail_count=0, pass_rate=1.0, status="success"
        ))
        status = in_memory_db.execute("SELECT status FROM pegel_runs").fetchone()[0]
        assert status == "success"

    def test_status_partial_when_some_pass(self, in_memory_db):
        """Status 'partial' when some rows pass and some fail."""
        ensure_run_log_table(in_memory_db)
        write_run_log(in_memory_db, **make_run_log_kwargs(
            pass_count=50, fail_count=50, pass_rate=0.5, status="partial"
        ))
        status = in_memory_db.execute("SELECT status FROM pegel_runs").fetchone()[0]
        assert status == "partial"

    def test_status_failed_when_none_pass(self, in_memory_db):
        """Status 'failed' when no rows pass."""
        ensure_run_log_table(in_memory_db)
        write_run_log(in_memory_db, **make_run_log_kwargs(
            pass_count=0, fail_count=100, pass_rate=0.0, status="failed"
        ))
        status = in_memory_db.execute("SELECT status FROM pegel_runs").fetchone()[0]
        assert status == "failed"

    def test_run_log_persists_after_load_rollback(self, in_memory_db):
        """Run log survives even when the load transaction is rolled back."""
        ensure_run_log_table(in_memory_db)
        # Simulate a failed load (ROLLBACK issued)
        in_memory_db.execute("BEGIN TRANSACTION")
        in_memory_db.execute("CREATE OR REPLACE TABLE rollback_test (id BIGINT, val VARCHAR)")
        in_memory_db.execute("ROLLBACK")
        # Now write the run log OUTSIDE that transaction
        write_run_log(in_memory_db, **make_run_log_kwargs(status="failed"))
        count = in_memory_db.execute("SELECT COUNT(*) FROM pegel_runs").fetchone()[0]
        assert count == 1

    def test_write_run_log_creates_table_if_missing(self, in_memory_db):
        """write_run_log auto-creates pegel_runs table if not already present."""
        # Don't call ensure_run_log_table first
        write_run_log(in_memory_db, **make_run_log_kwargs())
        count = in_memory_db.execute("SELECT COUNT(*) FROM pegel_runs").fetchone()[0]
        assert count == 1
