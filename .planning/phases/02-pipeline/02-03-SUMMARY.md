---
phase: 02-pipeline
plan: "03"
subsystem: pipeline/loader
tags: [tdd, duckdb, atomic-load, run-log, append, replace, rollback, observability]
dependency_graph:
  requires: [02-01-coercion-recipe, 01-02-db-connection]
  provides: [load_to_warehouse, ensure_run_log_table, write_run_log, pegel_runs-table]
  affects: [02-04-pegel-run-cmd, phase-03-ai-recipe]
tech_stack:
  added: []
  patterns: [tdd-red-green, begin-commit-rollback, create-table-if-not-exists, schema-auto-create]
key_files:
  created:
    - src/pegel/pipeline/loader.py
    - tests/unit/test_loader.py
  modified: []
decisions:
  - "Invalid mode check happens before BEGIN TRANSACTION — no ROLLBACK needed before transaction starts"
  - "DuckDB connection.execute is read-only (C extension); wrapper class used for rollback test instead of patch.object"
  - "Schema creation (CREATE SCHEMA IF NOT EXISTS) precedes table creation for dotted table names"
  - "Run log written outside load transaction scope — survives ROLLBACK as required"
  - "ensure_run_log_table called from write_run_log for auto-creation on first access"
metrics:
  duration: "~8 min"
  completed_date: "2026-02-28"
  tasks_completed: 2
  files_created: 2
  files_modified: 0
---

# Phase 02 Plan 03: Atomic Loader and Run Log Summary

Atomic DuckDB append/replace loader with BEGIN/COMMIT/ROLLBACK guarantees and a 13-column pegel_runs run log written outside the load transaction scope.

## What Was Built

### loader.py — Atomic Warehouse Loader

**load_to_warehouse(db, staging_table, contract) -> int:**

- Reads `contract.target.mode` ("append" | "replace") and `contract.target.table`
- For schema-qualified table names (e.g. `sales.monthly_report`): creates schema via `CREATE SCHEMA IF NOT EXISTS` before table operations
- `mode="replace"`: `CREATE OR REPLACE TABLE {table} AS SELECT * FROM {staging_table}`
- `mode="append"`:
  - Checks `information_schema.tables` for table existence
  - If not exists: `CREATE TABLE ... AS SELECT * FROM {staging_table}`
  - If exists: `INSERT INTO {table} SELECT * FROM {staging_table}`
- Invalid mode: raises `ValueError("Unknown load mode: '{mode}'")`
- Transaction boundary: `BEGIN TRANSACTION` → `COMMIT` on success, `ROLLBACK` on any exception (re-raised)
- Returns total row count in warehouse table after load

**ensure_run_log_table(db) -> None:**
Idempotent `CREATE TABLE IF NOT EXISTS pegel_runs` with 13-column schema: run_id, run_at, source_path, contract_name, contract_version, recipe_source, mode, rows_in, rows_out, pass_count, fail_count, pass_rate, status.

**write_run_log(db, run_id, source_path, ...) -> None:**
- Calls `ensure_run_log_table` (auto-creates table on first access)
- Inserts one row with `run_at = datetime.now(UTC)`
- Operates outside any load transaction — survives ROLLBACK

### RUN_LOG_DDL constant
Complete DDL for `pegel_runs` table, usable for schema documentation or migrations.

## Test Coverage (19 tests)

**Append mode:**
- Append to non-existent table creates it with staging rows
- Append to existing table adds rows (existing + new = total)
- Returns correct total row count

**Replace mode:**
- Replace existing rows: warehouse contains only staging rows
- Replace on non-existent table: creates with staging rows
- Returns correct row count

**Invalid mode:**
- Raises `ValueError("Unknown load mode: 'bad'")`

**Atomic rollback:**
- Simulated INSERT failure via wrapper class: existing data preserved after ROLLBACK

**Schema creation:**
- Dotted table name auto-creates schema; data queryable via qualified name

**Run log:**
- `ensure_run_log_table` creates table; second call is no-op
- `write_run_log` inserts one row with all 13 fields correctly
- Two calls produce two rows with different run_ids
- Status values accepted: "success", "partial", "failed"
- Run log persists after a load ROLLBACK (separate transaction scope)
- `write_run_log` auto-creates pegel_runs if not yet created

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] ROLLBACK before BEGIN TRANSACTION caused TransactionException**
- **Found during:** Task 1 GREEN phase (test_invalid_mode_raises_value_error failed)
- **Issue:** Invalid mode check called `db.execute("ROLLBACK")` before `BEGIN TRANSACTION` was issued. DuckDB raises `TransactionContext Error: cannot rollback — no transaction is active`
- **Fix:** Removed the premature ROLLBACK. Invalid mode is validated and ValueError raised before BEGIN TRANSACTION — no active transaction to rollback.
- **Files modified:** `src/pegel/pipeline/loader.py`
- **Commit:** afcfe95

**2. [Rule 1 - Bug] DuckDB `execute` is a read-only C extension attribute — `patch.object` fails**
- **Found during:** Task 1 GREEN phase (test_failed_insert_leaves_existing_data_unchanged failed with AttributeError)
- **Issue:** `unittest.mock.patch.object(in_memory_db, "execute", ...)` raises `AttributeError: '_duckdb.DuckDBPyConnection' object attribute 'execute' is read-only` because DuckDB connections are C extension objects
- **Fix:** Replaced `patch.object` with a `_FailingExecuteWrapper` class that wraps the real connection and raises `RuntimeError` when a specific SQL pattern is detected, delegating all other calls to the real connection
- **Files modified:** `tests/unit/test_loader.py`
- **Commit:** afcfe95

## Self-Check: PASSED

- FOUND: `src/pegel/pipeline/loader.py`
- FOUND: `tests/unit/test_loader.py`
- Commit 860bac0 (failing tests): verified in git log
- Commit afcfe95 (implementation): verified in git log
- All 19 loader tests pass
- Full test suite: 162 passed, 0 failed (up from 129)
