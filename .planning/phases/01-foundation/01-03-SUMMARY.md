---
phase: 01-foundation
plan: "03"
subsystem: parsing+cli
tags: [duckdb, openpyxl, parsing, excel, csv, typer, pegel-init, tdd]

# Dependency graph
requires:
  - "01-01: Contract models (Contract, ColumnContract, TargetSpec, save_contract)"
  - "01-02: CLI app skeleton (app, run_with_error_handling, exit constants)"
provides:
  - "ParseResult dataclass: headers, header_row, row_count, used_fallback, warnings"
  - "parse_excel(path, db) -> ParseResult with DuckDB primary + openpyxl fallback"
  - "parse_csv(path, db) -> ParseResult via DuckDB auto_detect"
  - "detect_header_row(ws, warnings) -> int heuristic for openpyxl path"
  - "pegel init command: wizard + --quick scaffold mode"
affects:
  - "02-ingestion: parse_excel and parse_csv are the pipeline entry points"
  - "02-recipe: RunContext will carry ParseResult for recipe generation"

# Tech tracking
tech-stack:
  added: []
  patterns:
    - "ZIP/XML pre-scan for merged cells (zipfile.ZipFile + '<mergeCell' check) — avoids ReadOnlyWorksheet limitation"
    - "TDD Red-Green: 25 parsing tests written RED, then implementation to GREEN"
    - "Lazy import of run_with_error_handling inside command function to break circular import"
    - "DuckDB single-column heuristic: if read_xlsx returns 1 column with spaces, likely a title row — trigger fallback"

key-files:
  created:
    - src/pegel/parsing/__init__.py
    - src/pegel/parsing/excel.py
    - src/pegel/parsing/csv.py
    - src/pegel/parsing/header.py
    - src/pegel/cli/cmd_init.py
    - tests/unit/test_parsing.py
  modified:
    - src/pegel/cli/app.py

key-decisions:
  - "Merged-cell detection via ZIP/XML scan instead of openpyxl read_only (ReadOnlyWorksheet lacks merged_cells attribute)"
  - "DuckDB single-column heuristic: treat 1-column result with spaces as title-row misread, route to openpyxl fallback"
  - "Lazy import of run_with_error_handling in cmd_init.init() to avoid circular import (app imports cmd_init imports app)"
  - "pegel init does NOT open DuckDB connection — data.duckdb created lazily on first pegel run (avoids file-lock pitfall)"
  - "Test fixtures generated dynamically in test functions (no binary xlsx committed to repository)"
  - "monkeypatch used for DuckDB failure test (file that openpyxl can read but DuckDB is patched to fail)"

patterns-established:
  - "Pattern: parse_excel — merged-cell ZIP/XML pre-scan → DuckDB (fast) → openpyxl fallback (robust)"
  - "Pattern: detect_header_row — scan first 20 rows for all-string rows with >= 2 values"
  - "Pattern: pegel init — run_with_error_handling wraps all logic; no DuckDB in init path"

requirements-completed: [INGT-01, INGT-02, INGT-03, INGT-04, CLI-01]

# Metrics
duration: 5min
completed: 2026-02-28
---

# Phase 1 Plan 03: Parsing Infrastructure and pegel init Summary

**Excel/CSV parsing with DuckDB-primary + openpyxl-fallback, ZIP/XML merged-cell detection, header row heuristic, and `pegel init` wizard with --quick scaffold — 86 tests passing**

## Performance

- **Duration:** ~5 min
- **Started:** 2026-02-28T14:39:12Z
- **Completed:** 2026-02-28T14:44:06Z
- **Tasks:** 2/2
- **Files modified:** 7 (6 created, 1 modified)

## Accomplishments

- ParseResult dataclass with headers, header_row (0-indexed), row_count, used_fallback, warnings
- parse_excel: ZIP/XML pre-scan detects merged cells (lightweight) → routes to DuckDB (fast clean files) or openpyxl (merged cells, corrupt files). Single-column DuckDB heuristic catches title-row misreads
- parse_csv: DuckDB auto_detect handles semicolon-delimited German UTF-8 and standard comma-delimited files
- detect_header_row: scans first 20 rows for all-string rows with >= 2 values; emits actionable warning when header is not row 0
- pegel init: --quick flag for one-shot scaffold, interactive wizard for full column definition. Both modes produce identical .pegel/ structure with contract.yaml, sample.csv, and .gitignore. No DuckDB connection opened during init
- 25 new parsing tests (TDD RED→GREEN), 86 total passing

## Task Commits

1. **Task 1: Excel/CSV parsing with header detection** - `06b8ff0` (feat)
2. **Task 2: pegel init command** - `2d774b8` (feat)

## Files Created/Modified

- `src/pegel/parsing/__init__.py` — ParseResult dataclass with defaults
- `src/pegel/parsing/excel.py` — parse_excel(), _parse_with_duckdb(), _parse_with_openpyxl() + ZIP/XML merged-cell detection
- `src/pegel/parsing/csv.py` — parse_csv() via DuckDB auto_detect
- `src/pegel/parsing/header.py` — detect_header_row() heuristic
- `src/pegel/cli/cmd_init.py` — init(), _init_impl(), _run_column_wizard(), _write_sample_csv()
- `src/pegel/cli/app.py` — app.command()(init) registration
- `tests/unit/test_parsing.py` — 25 tests (ParseResult, detect_header_row, parse_excel, parse_csv)

## Decisions Made

- ZIP/XML pre-scan for merged cells replaces openpyxl read_only scan — ReadOnlyWorksheet lacks `merged_cells` attribute (openpyxl API limitation)
- DuckDB single-column heuristic: if read_xlsx returns a single column whose name contains spaces, it likely ingested a title row as the header — raise ValueError to trigger openpyxl fallback
- Lazy import of `run_with_error_handling` inside `init()` function body breaks the circular import: `app.py` imports `cmd_init`, `cmd_init` imports `app`
- `pegel init` never opens DuckDB — `data.duckdb` created lazily on first `pegel run` (avoids RESEARCH.md Pitfall 1: DuckDB file lock during wizard input)
- Test fixtures generated dynamically with openpyxl/csv in test functions (no binary xlsx committed)
- `monkeypatch` for DuckDB failure simulation (patch `_parse_with_duckdb` to raise, verify fallback triggered)

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] ReadOnlyWorksheet lacks merged_cells attribute**
- **Found during:** Task 1 (RED→GREEN iteration)
- **Issue:** Plan specified `openpyxl.load_workbook(read_only=True)` for merged-cell pre-scan, but `ReadOnlyWorksheet` has no `merged_cells` attribute — `AttributeError` at runtime
- **Fix:** Replaced read_only scan with ZIP/XML inspection — open xlsx as ZipFile, scan `xl/worksheets/sheet*.xml` for `<mergeCell` substring. Fast (bytes only, no XML parsing), reliable, no openpyxl dependency
- **Files modified:** `src/pegel/parsing/excel.py`
- **Commit:** `06b8ff0`

**2. [Rule 3 - Blocking] Circular import: app imports cmd_init, cmd_init imports app**
- **Found during:** Task 2 (first `uv run pegel init --help`)
- **Issue:** `app.py` imports `cmd_init` at module level, `cmd_init` imports `EXIT_CONFIG` and `run_with_error_handling` from `app` at module level — circular import causes `ImportError`
- **Fix:** Move `run_with_error_handling` import inside `init()` function body (lazy import). Replaced `EXIT_CONFIG` reference with local constant `_EXIT_CONFIG = 2` in cmd_init
- **Files modified:** `src/pegel/cli/cmd_init.py`
- **Commit:** `2d774b8`

**3. [Rule 2 - Auto-add] Adjusted DuckDB failure test to use monkeypatch**
- **Found during:** Task 1 (test design)
- **Issue:** Original test design used a text file disguised as xlsx — DuckDB AND openpyxl both fail, so no ParseResult is returned
- **Fix:** Use `monkeypatch.setattr(excel_mod, "_parse_with_duckdb", fail_duckdb)` to simulate DuckDB failure while keeping file readable by openpyxl fallback. More accurate test of the actual fallback path
- **Files modified:** `tests/unit/test_parsing.py`
- **Commit:** `06b8ff0`

## Issues Encountered

None beyond the auto-fixed deviations above.

## User Setup Required

None — no external service configuration required.

## Next Phase Readiness

- Phase 1 is complete: contract engine + infrastructure + parsing + pegel init all working
- 86 unit tests passing; no outstanding failures
- parse_excel and parse_csv are ready for Phase 2 pipeline integration (RunContext will carry ParseResult)
- pegel init creates valid .pegel/ structure for `pegel run` (Phase 2 entry point)
- No blockers for Phase 2

## Self-Check: PASSED

- All 7 key files exist on disk
- Commits 06b8ff0 (Task 1) and 2d774b8 (Task 2) confirmed in git history
- 86 tests pass via `uv run pytest tests/ -x -q`
- `uv run pegel init --help` shows --quick flag and wizard description
- `pegel init my_contract --quick` creates correct .pegel/ structure

---
*Phase: 01-foundation*
*Completed: 2026-02-28*
