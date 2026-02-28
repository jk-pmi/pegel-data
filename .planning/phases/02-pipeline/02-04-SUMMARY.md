---
phase: 02-pipeline
plan: "04"
subsystem: pipeline/orchestrator
tags: [integration, pipeline, cli, tdd, runner, duckdb, german-locale]
dependency_graph:
  requires: [02-01-coercion-recipe, 02-02-validation, 02-03-loader]
  provides: [run_pipeline, validate_pipeline, pegel-run-cmd, pegel-validate-cmd]
  affects: [phase-03-ai-recipe, phase-04-drift-detection]
tech_stack:
  added: []
  patterns: [try-finally-cleanup, lazy-cli-imports, tdd-green, rich-table-output]
key_files:
  created:
    - src/pegel/pipeline/runner.py
    - src/pegel/cli/cmd_run.py
    - src/pegel/cli/cmd_validate.py
    - tests/unit/test_pipeline.py
  modified:
    - src/pegel/cli/app.py
decisions:
  - "run_pipeline uses try/finally to guarantee staging table cleanup and run log write even on partial failures"
  - "validate_pipeline prints Rich Table to stdout; errors go to stderr via typer.echo"
  - "CLI commands use lazy imports inside _impl functions to avoid circular imports (same pattern as cmd_init)"
  - "Test CSVs use German locale format (semicolons, dd.mm.yyyy, comma decimal) matching what stub recipe expects"
metrics:
  duration: "~4 min"
  completed_date: "2026-02-28"
  tasks_completed: 3
  files_created: 4
  files_modified: 1
---

# Phase 02 Plan 04: Pipeline Orchestrator and CLI Commands Summary

Full pipeline orchestrator wiring parse -> signature -> recipe -> extract -> validate -> load -> log, with `pegel run` and `pegel validate` CLI commands and 12 end-to-end integration tests.

## What Was Built

### runner.py — Pipeline Orchestrator

**run_pipeline(ctx, contract, source_path) -> int:**

Coordinates all Phase 2 stages in sequence:
1. `_parse_source` dispatches to `parse_csv` or `parse_excel` by extension
2. `_get_or_create_recipe` — computes source signature + contract hash, loads cached recipe or generates stub and saves it
3. `recipe_mod.preflight(source_path, db)` — validates headers; ValueError triggers immediate run log write + re-raise
4. `recipe_mod.extract(source_path, db, contract)` — creates `_pegel_staging`
5. `validate(db, staging_table, contract)` — returns `ValidationReport`
6. `load_to_warehouse` called only if `report.pass_count > 0`
7. Status: "success" if fail_count==0, "partial" if both pass and fail, "failed" if pass_count==0
8. `write_run_log` written in `finally` block — survives any partial failure
9. `DROP TABLE IF EXISTS _pegel_staging` in `finally` block — always cleaned up
10. Returns 0 if no failures, 1 if any validation failures

**validate_pipeline(ctx, contract, source_path) -> int:**

Same flow as `run_pipeline` but skips step 6 (no load). Prints a Rich table to stdout showing per-row PASS/FAIL status (first 50 rows), plus summary line. Writes run log with `mode="validate"` and `rows_out=0`.

### CLI Commands

**cmd_run.py — `pegel run <contract> <file>`:**
Thin wrapper: resolves `pegel_dir`, loads contract YAML, opens `ConnectionManager`, builds `RunContext`, calls `run_pipeline()`. Prints success/warning message. Exits with pipeline exit code.

**cmd_validate.py — `pegel validate <contract> <file>`:**
Same structure, calls `validate_pipeline()`. Validation report printed by runner.

**app.py update:**
Registered `run` and `validate` commands after `init` using same lazy-import pattern.

## Test Coverage (12 tests)

- **TestRunPipelineSuccess**: exit 0, run log "success", staging cleaned up
- **TestRunPipelinePartial**: one invalid row -> exit 1, run log "partial", pass_count > 0 and fail_count > 0
- **TestRunPipelineAllInvalid**: all rows fail -> exit 1, run log "failed", rows_out=0
- **TestValidatePipeline**: exit 0, no warehouse rows, run log mode="validate" rows_out=0, staging cleaned up
- **TestCacheHit**: second run with same CSV uses recipe_source="cached"
- **TestStagingTableCleanup**: staging absent after all-rows-fail run

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Wrong CSV parser module name**
- **Found during:** Task 3 GREEN phase (first test run — ModuleNotFoundError)
- **Issue:** `runner.py` imported `pegel.parsing.csv_parser` but the actual module is `pegel.parsing.csv`
- **Fix:** Changed import to `from pegel.parsing.csv import parse_csv`
- **Files modified:** `src/pegel/pipeline/runner.py`
- **Commit:** 5adf141

**2. [Rule 1 - Bug] Test CSV used ISO date/standard decimal format incompatible with stub recipe coercion**
- **Found during:** Task 3 GREEN phase (test_returns_zero_on_success asserted 0 but got 1)
- **Issue:** Test CSV used `1234.50` and `2024-03-15` (ISO). Stub recipe expects German locale: comma-decimal for float, `dd.mm.yyyy` for date. `1234.50` coerced as `123450.0` (period removed as thousand-sep); `2024-03-15` coerced as NULL by `try_strptime('%d.%m.%Y')`.
- **Fix:** Changed all test CSVs to German locale format: `1.234,50` and `15.03.2024`
- **Files modified:** `tests/unit/test_pipeline.py`
- **Commit:** 5adf141

## Self-Check: PASSED

- FOUND: `src/pegel/pipeline/runner.py`
- FOUND: `src/pegel/cli/cmd_run.py`
- FOUND: `src/pegel/cli/cmd_validate.py`
- FOUND: `tests/unit/test_pipeline.py`
- FOUND commit: b45b5cf (runner)
- FOUND commit: 916027d (CLI commands)
- FOUND commit: 5adf141 (integration tests)
- Full test suite: 174 passed, 0 failed
- `pegel --help` shows init, run, validate commands
