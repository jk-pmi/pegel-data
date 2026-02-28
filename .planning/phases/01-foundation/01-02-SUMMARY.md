---
phase: 01-foundation
plan: 02
subsystem: database
tags: [duckdb, typer, python, connection-manager, context-manager, cli, dataclass]

# Dependency graph
requires: []
provides:
  - "ConnectionManager context manager for DuckDB file lifecycle (open/close/lock safety)"
  - "find_pegel_dir() walk-up discovery from CWD (git-style .pegel/ location)"
  - "PegelNotFoundError exception for missing project directories"
  - "get_db_path() and get_contracts_dir() layout helpers"
  - "RunContext dataclass: typed pipeline state carrier (pegel_dir, db_connection, warnings)"
  - "Root Typer CLI app with --help, --version, and global error handler"
  - "run_with_error_handling() mapping exception types to explicit exit codes"
  - "EXIT_SUCCESS=0, EXIT_VALIDATION=1, EXIT_CONFIG=2, EXIT_INTERNAL=3 constants"
affects: [01-03, 01-04, 02-ingestion, 03-ai, 04-drift]

# Tech tracking
tech-stack:
  added: [duckdb>=1.4.4, typer>=0.24.1, pydantic>=2.12.5, openpyxl>=3.1, pyyaml>=6.0.3, rich>=14.3.3]
  patterns:
    - "ConnectionManager context manager pattern — singleton DuckDB connection per CLI invocation"
    - "TDD Red-Green: tests written first, implementations written to pass"
    - "Explicit exit code constants — never bare typer.Exit()"
    - "typer.echo(msg, err=True) for errors — never print() or rich for stderr"

key-files:
  created:
    - src/pegel/db/connection.py
    - src/pegel/config.py
    - src/pegel/pipeline/context.py
    - src/pegel/cli/app.py
    - src/pegel/db/__init__.py
    - src/pegel/cli/__init__.py
    - src/pegel/pipeline/__init__.py
    - src/pegel/parsing/__init__.py
    - tests/unit/test_connection.py
    - tests/unit/test_config.py
  modified: []

key-decisions:
  - "ConnectionManager stores connection as Optional[DuckDBPyConnection]; connect() is lazy singleton, close() is idempotent — matches RESEARCH.md Pattern 1 exactly"
  - "find_pegel_dir walks [cwd] + list(cwd.parents) using is_dir() check — file named .pegel is correctly rejected"
  - "run_with_error_handling is a standalone function (not a decorator) so it can be called from any command with full argument passthrough"
  - "_write_debug_log returns None silently on failure — debug logging must never cause additional errors when .pegel/ doesn't exist yet"

patterns-established:
  - "Pattern: ConnectionManager — always open with `with ConnectionManager(path) as conn:`, never hold open during user input"
  - "Pattern: Error hierarchy — PegelNotFoundError -> EXIT_CONFIG=2, ValueError -> EXIT_CONFIG=2, Exception -> EXIT_INTERNAL=3"
  - "Pattern: find_pegel_dir(start=...) — use start= in tests for isolation; default CWD for CLI commands"

requirements-completed: [LOAD-01, LOAD-04, CLI-07]

# Metrics
duration: 25min
completed: 2026-02-28
---

# Phase 1 Plan 02: Infrastructure Layer Summary

**DuckDB ConnectionManager with exclusive-lock lifecycle, git-style .pegel/ discovery, Typer CLI skeleton with structured exit codes, and RunContext dataclass for pipeline state**

## Performance

- **Duration:** 25 min
- **Started:** 2026-02-28T14:30:00Z
- **Completed:** 2026-02-28T14:55:00Z
- **Tasks:** 2
- **Files modified:** 10 created, 0 modified

## Accomplishments

- ConnectionManager context manager handles DuckDB exclusive file lock safely — __exit__ always calls close(), even on exceptions
- find_pegel_dir() walks up from CWD like git finds .git/, with proper is_dir() check rejecting files named .pegel
- Root Typer app with --version, --help, and run_with_error_handling() mapping all exception types to explicit exit codes (1/2/3)
- RunContext dataclass typed carrier for pipeline state (pegel_dir, db_connection, contract_name, source_path, warnings)
- 26 unit tests written TDD-style (RED then GREEN), all passing alongside prior 35 tests

## Task Commits

Each task was committed atomically:

1. **Task 1: ConnectionManager, find_pegel_dir, RunContext (TDD)** - `5320493` (feat)
2. **Task 2: CLI skeleton with global error handler** - `e7d6802` (feat)

**Plan metadata:** (docs commit to follow)

_Note: Task 1 used TDD (RED tests written first, then implementation to GREEN)_

## Files Created/Modified

- `src/pegel/db/connection.py` — ConnectionManager: lazy connect, idempotent close, context manager
- `src/pegel/config.py` — PegelNotFoundError, find_pegel_dir(), get_db_path(), get_contracts_dir()
- `src/pegel/pipeline/context.py` — RunContext dataclass with pegel_dir, db_connection, warnings
- `src/pegel/cli/app.py` — Root Typer app, _write_debug_log(), run_with_error_handling(), exit constants
- `src/pegel/db/__init__.py` — Package init (empty)
- `src/pegel/cli/__init__.py` — Package init (empty)
- `src/pegel/pipeline/__init__.py` — Package init (empty)
- `src/pegel/parsing/__init__.py` — Package init (empty)
- `tests/unit/test_connection.py` — 12 tests for ConnectionManager lifecycle
- `tests/unit/test_config.py` — 14 tests for find_pegel_dir and helpers

## Decisions Made

- ConnectionManager uses `Optional[DuckDBPyConnection]` with None-as-closed semantics — both connect() and close() are safe to call in any order (idempotent)
- find_pegel_dir uses `is_dir()` not `exists()` — a file named `.pegel` is correctly rejected with PegelNotFoundError
- run_with_error_handling is a standalone callable wrapper (not a decorator) — simpler to call in command bodies with args and kwargs passthrough
- _write_debug_log returns None on failure (silently) — writing debug logs must never cause additional errors when .pegel/ doesn't exist yet (e.g. before pegel init)

## Deviations from Plan

None — plan executed exactly as written. All behaviors in `<behavior>` blocks implemented and tested. TDD flow followed: RED (ImportError) → GREEN (26 passing).

## Issues Encountered

The project root (`/Users/jk/projects/priv/pegel/`) already had the correct `src/` layout from plan 01-01. Initial confusion arose because a `pegel/` subdirectory also existed (scaffolding artifact from plan 01). Resolved by identifying the correct root and working there. No code impact.

## User Setup Required

None — no external service configuration required.

## Next Phase Readiness

- ConnectionManager, find_pegel_dir, and RunContext are ready for use in `pegel init` (Plan 03)
- CLI skeleton registered as `pegel` entry point — sub-commands attach via `app.add_typer()`
- All 61 unit tests passing; adding pegel init will extend without conflicts
- No blockers for Plan 03

## Self-Check: PASSED

All created files verified present. Both task commits (5320493, e7d6802) confirmed in git log.

---
*Phase: 01-foundation*
*Completed: 2026-02-28*
