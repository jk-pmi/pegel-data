---
phase: 02-pipeline
plan: "02"
subsystem: pipeline/validation
tags: [tdd, duckdb, validation, constraints, sql-case-expressions]

requires:
  - phase: 02-01
    provides: "staging table (_pegel_staging) with coerced column values; ColumnContract model with required/min/max/regex/enum/unique fields"
  - phase: 01-01
    provides: "Contract and ColumnContract Pydantic models (models.py)"

provides:
  - "validate(db, staging_table, contract) -> ValidationReport"
  - "ValidationReport dataclass with total_rows, pass_count, fail_count, violations, pass_rate"
  - "Per-row violation dicts: {row: int, column: str, violation: str}"

affects: [02-03-loader-and-run-log, phase-04-drift-detection]

tech-stack:
  added: []
  patterns: [tdd-red-green, sql-case-expression-per-constraint, separate-group-by-for-uniqueness, optional-null-guard]

key-files:
  created:
    - src/pegel/pipeline/validate.py
    - tests/unit/test_validate.py
  modified: []

key-decisions:
  - "Uniqueness check uses a separate GROUP BY query (HAVING COUNT(*) > 1) rather than window functions in the main SELECT — cleaner to collect duplicate values first, then mark rows via IN clause"
  - "Each constraint check is a separate CASE expression column in one SELECT — avoids N queries per column, single pass over table"
  - "Optional column NULL guard: required=False prepends 'col IS NOT NULL AND' to all min/max/regex/enum checks — NULL is valid for optional columns"
  - "Violations list is flat (one dict per column per row) not per-row concatenated strings — gives callers structured data for filtering/reporting"
  - "1-based row numbers (rowid + 1) for user-facing violation display"

patterns-established:
  - "SQL CASE expression pattern: each constraint generates its own CASE WHEN ... THEN 'col: human-readable message' ELSE NULL END — NULL means pass"
  - "Optional NULL guard: prepend 'col IS NOT NULL AND' to constraint checks when required=False"
  - "Uniqueness: separate GROUP BY pre-query returns duplicate values as a set, main SELECT uses IN clause to identify violating rows"

requirements-completed: [VALD-01, VALD-02]

duration: ~2min
completed: 2026-02-28
---

# Phase 02 Plan 02: Validation Engine Summary

**Contract-driven DuckDB validation engine: single-pass SQL CASE expressions check required/min/max/regex/enum constraints; separate GROUP BY detects uniqueness violations; returns structured per-row ValidationReport.**

## Performance

- **Duration:** ~2 min
- **Started:** 2026-02-28T17:25:05Z
- **Completed:** 2026-02-28T17:27:00Z
- **Tasks:** 1 (TDD: RED + GREEN)
- **Files modified:** 2

## Accomplishments

- ValidationReport dataclass with total_rows, pass_count, fail_count, violations list, and pass_rate property
- validate() engine covering all 6 constraint types: required/NULL, min, max, regex, enum, unique
- Optional column NULL guard: required=False columns skip all constraint checks when NULL
- Single SELECT with per-constraint CASE expressions for one-pass row scanning
- Separate GROUP BY pre-query for uniqueness — finds duplicate values first, then marks rows via IN clause
- 14 tests covering all constraint types, edge cases (empty table, multiple violations per row, optional NULL)

## Task Commits

Each TDD phase committed atomically:

1. **RED: Failing tests** - `eb4689d` (test)
2. **GREEN: Implementation** - `60b7d6e` (feat)

## Files Created/Modified

- `src/pegel/pipeline/validate.py` - ValidationReport dataclass + validate() engine with SQL CASE expression constraint checking
- `tests/unit/test_validate.py` - 14 unit tests covering all constraint types and edge cases

## Decisions Made

- **Uniqueness via separate query:** `SELECT col, COUNT(*) GROUP BY col HAVING COUNT(*) > 1` pre-computes duplicate values; main SELECT uses `IN (values)` to mark rows. Avoids complex window functions in the constraint SELECT.
- **Flat violations list:** Each violation is `{row, column, violation}` rather than per-row concatenated strings. Gives callers structured data to filter by column or row.
- **Single main SELECT:** All constraint CASE expressions combined in one SELECT over the staging table — O(1) queries for non-unique constraints regardless of column count.
- **NULL guard for optional columns:** `required=False` prepends `"col" IS NOT NULL AND` to min/max/regex/enum CASE expressions — NULL is valid for optional columns and must not trigger those checks.

## Deviations from Plan

None — plan executed exactly as written.

## Issues Encountered

**Pre-existing test failure (out of scope):** `tests/unit/test_loader.py::TestLoadToWarehouseAtomicRollback::test_failed_insert_leaves_existing_data_unchanged` was already failing before this plan's work (confirmed via `git stash` check — fails on the previous commit). Deferred per deviation rules (out-of-scope pre-existing failure).

## Next Phase Readiness

- validate() is ready for integration into the pegel run pipeline (plan 02-03)
- ValidationReport.violations structure supports per-column filtering needed for drift detection (Phase 4)
- Pre-existing test_loader failure should be investigated in plan 02-03

---
*Phase: 02-pipeline*
*Completed: 2026-02-28*

## Self-Check: PASSED

- FOUND: `src/pegel/pipeline/validate.py`
- FOUND: `tests/unit/test_validate.py`
- FOUND: `02-02-SUMMARY.md`
- FOUND commit: eb4689d (RED: failing tests)
- FOUND commit: 60b7d6e (GREEN: implementation)
- Full test suite: 143 passed (excluding pre-existing test_loader failure), 0 new failures
