"""Atomic DuckDB warehouse loader and run log writer.

Provides:
  - load_to_warehouse: Atomic append/replace load from staging to warehouse table.
  - ensure_run_log_table: Idempotent creation of the pegel_runs run log table.
  - write_run_log: Inserts a run log entry outside the load transaction scope.
"""

from __future__ import annotations

import datetime

import duckdb

from pegel.contracts.models import Contract

# ---------------------------------------------------------------------------
# Run log DDL
# ---------------------------------------------------------------------------

RUN_LOG_DDL = """
CREATE TABLE IF NOT EXISTS pegel_runs (
    run_id           VARCHAR PRIMARY KEY,
    run_at           TIMESTAMP NOT NULL,
    source_path      VARCHAR NOT NULL,
    contract_name    VARCHAR NOT NULL,
    contract_version INTEGER NOT NULL,
    recipe_source    VARCHAR NOT NULL,
    mode             VARCHAR NOT NULL,
    rows_in          INTEGER,
    rows_out         INTEGER,
    pass_count       INTEGER,
    fail_count       INTEGER,
    pass_rate        DOUBLE,
    status           VARCHAR NOT NULL
)
"""


# ---------------------------------------------------------------------------
# Loader
# ---------------------------------------------------------------------------


def load_to_warehouse(
    db: duckdb.DuckDBPyConnection,
    staging_table: str,
    contract: Contract,
) -> int:
    """Load data from a staging table into the warehouse table atomically.

    Supports two modes, read from ``contract.target.mode``:
      - ``append``: Existing rows preserved; staging rows added.
      - ``replace``: Warehouse table replaced entirely by staging rows.

    If the table name contains a dot (``schema.table``), the schema is created
    automatically before the table operation.

    Returns the total number of rows in the warehouse table after the load.

    Raises:
        ValueError: If ``contract.target.mode`` is not "append" or "replace".
        Exception: Re-raises any exception that occurs during the load after
            issuing a ROLLBACK (so existing data is left untouched).
    """
    mode = contract.target.mode
    table = contract.target.table

    if mode not in ("append", "replace"):
        raise ValueError(f"Unknown load mode: '{mode}'")

    # Create schema if table is schema-qualified (first dot only).
    if "." in table:
        schema = table.split(".", 1)[0]
        db.execute(f"CREATE SCHEMA IF NOT EXISTS {schema}")

    db.execute("BEGIN TRANSACTION")
    try:
        if mode == "replace":
            db.execute(
                f"CREATE OR REPLACE TABLE {table} AS SELECT * FROM {staging_table}"
            )
        else:  # append
            exists = db.execute(
                "SELECT COUNT(*) FROM information_schema.tables "
                f"WHERE table_name = '{table.split('.')[-1]}'"
            ).fetchone()[0]
            if not exists:
                db.execute(
                    f"CREATE TABLE {table} AS SELECT * FROM {staging_table}"
                )
            else:
                db.execute(f"INSERT INTO {table} SELECT * FROM {staging_table}")

        count = db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        db.execute("COMMIT")
        return count

    except Exception:
        db.execute("ROLLBACK")
        raise


# ---------------------------------------------------------------------------
# Run log
# ---------------------------------------------------------------------------


def ensure_run_log_table(db: duckdb.DuckDBPyConnection) -> None:
    """Create the pegel_runs table if it does not already exist (idempotent)."""
    db.execute(RUN_LOG_DDL)


def write_run_log(
    db: duckdb.DuckDBPyConnection,
    run_id: str,
    source_path: str,
    contract_name: str,
    contract_version: int,
    recipe_source: str,
    mode: str,
    rows_in: int,
    rows_out: int,
    pass_count: int,
    fail_count: int,
    pass_rate: float,
    status: str,
) -> None:
    """Insert one entry into the pegel_runs run log table.

    This function operates OUTSIDE any load transaction. The run log always
    survives, even if the preceding load was rolled back (RESEARCH.md Pitfall 6).

    Calls ``ensure_run_log_table`` first so the table is created on first access.
    """
    ensure_run_log_table(db)
    run_at = datetime.datetime.now(datetime.timezone.utc)
    db.execute(
        """
        INSERT INTO pegel_runs (
            run_id, run_at, source_path, contract_name, contract_version,
            recipe_source, mode, rows_in, rows_out, pass_count, fail_count,
            pass_rate, status
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            run_id, run_at, source_path, contract_name, contract_version,
            recipe_source, mode, rows_in, rows_out, pass_count, fail_count,
            pass_rate, status,
        ],
    )
