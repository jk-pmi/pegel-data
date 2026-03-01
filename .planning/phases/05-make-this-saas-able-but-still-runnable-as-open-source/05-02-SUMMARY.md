---
phase: 05-make-this-saas-able-but-still-runnable-as-open-source
plan: 02
subsystem: pipeline, cli
tags: [duckdb, localbackend, storagebackend, backend-abstraction, pipeline-runner, typer]

# Dependency graph
requires:
  - phase: 05-make-this-saas-able-but-still-runnable-as-open-source
    plan: 01
    provides: StorageBackend Protocol, LocalBackend implementation, RunContext.backend field

provides:
  - "Pipeline runner (runner.py) is now fully I/O-agnostic: all storage calls go through ctx.backend when set"
  - "All CLI commands construct LocalBackend and inject via RunContext.backend"
  - "Zero ConnectionManager imports remain in CLI layer — fully abstracted behind LocalBackend"
  - "runner.py has zero typer/rich imports — presentation entirely in CLI layer"

affects:
  - 05-make-this-saas-able-but-still-runnable-as-open-source

# Tech tracking
tech-stack:
  added: []
  patterns:
    - "Backend injection: CLI constructs LocalBackend, passes to RunContext.backend, runner delegates all I/O through it"
    - "Backward compatibility: runner falls back to direct imports when ctx.backend is None (legacy path kept for tests)"
    - "Lazy import of LocalBackend inside CLI _impl functions to avoid circular import"

key-files:
  created: []
  modified:
    - packages/pegel-core/src/pegel/pipeline/runner.py
    - packages/pegel-cli/src/pegel/cli/cmd_run.py
    - packages/pegel-cli/src/pegel/cli/cmd_validate.py
    - packages/pegel-cli/src/pegel/cli/cmd_fingerprint.py
    - packages/pegel-cli/src/pegel/cli/cmd_status.py
    - tests/unit/test_cmd_status.py

key-decisions:
  - "ctx.backend=None backward compatibility: all backend-path code paths preserved alongside direct-import fallbacks so existing tests need no modification"
  - "backend param added to _get_or_create_recipe and _execute_with_retry as optional kwarg; callers pass ctx.backend, preserving full function signatures"
  - "cmd_status.py: duckdb import removed entirely; type annotations for helper functions changed from duckdb.DuckDBPyConnection to untyped (plain Any equivalent) to remove the dependency"
  - "test_cmd_status.py: patch target updated from pegel.cli.cmd_status.duckdb.connect to pegel.backend.LocalBackend (mock context manager injecting pre-built db)"

patterns-established:
  - "CLI pattern: with LocalBackend(pegel_dir, db_path) as backend: ctx = RunContext(..., backend=backend)"
  - "Runner pattern: if backend is not None: backend.method() else: direct_function()"

requirements-completed: []

# Metrics
duration: 5min
completed: 2026-03-01
---

# Phase 05 Plan 02: Backend Wiring Summary

**Pipeline runner and all CLI commands wired to LocalBackend — runner.py is fully I/O-agnostic with ctx.backend delegation for contract dirs, run logs, fingerprints, and recipe cache**

## Performance

- **Duration:** 5 min
- **Started:** 2026-03-01T20:23:27Z
- **Completed:** 2026-03-01T20:28:37Z
- **Tasks:** 2
- **Files modified:** 6

## Accomplishments

- runner.py delegates all I/O to `ctx.backend` when set: `_get_contract_dir`, `write_run_log`, `save_fingerprint`, `load_cached_recipe`, `save_recipe` — all routed through backend methods
- All CLI commands (run, validate, fingerprint reset, status) now construct `LocalBackend` and inject it into `RunContext.backend`, eliminating all direct `ConnectionManager` imports from the CLI layer
- Backward compatibility maintained: runner falls back to direct imports when `ctx.backend is None`, so all 26 existing pipeline tests pass without modification
- runner.py has zero typer/rich imports — presentation fully separated in CLI layer

## Task Commits

1. **Task 1: Refactor runner.py to use ctx.backend for all I/O operations** - `b7d2d94` (feat)
2. **Task 2: Update CLI commands to construct and inject LocalBackend** - `6f6a0b4` (feat)

## Files Created/Modified

- `packages/pegel-core/src/pegel/pipeline/runner.py` - Added backend delegation to _get_contract_dir, _get_or_create_recipe, _execute_with_retry, run_pipeline, validate_pipeline
- `packages/pegel-cli/src/pegel/cli/cmd_run.py` - Replaced ConnectionManager with LocalBackend
- `packages/pegel-cli/src/pegel/cli/cmd_validate.py` - Replaced ConnectionManager with LocalBackend
- `packages/pegel-cli/src/pegel/cli/cmd_fingerprint.py` - Replaced ConnectionManager with LocalBackend
- `packages/pegel-cli/src/pegel/cli/cmd_status.py` - Replaced duckdb.connect with LocalBackend; removed duckdb import
- `tests/unit/test_cmd_status.py` - Updated invoke_status helper to patch LocalBackend instead of duckdb.connect

## Decisions Made

- Kept `ctx.backend=None` backward-compatible path in runner.py with dual if/else branches rather than asserting backend is always set — this allows the existing test suite to run without a real LocalBackend
- `_get_or_create_recipe` and `_execute_with_retry` receive `backend` as an explicit optional kwarg (not via `ctx`) since they don't take `ctx` as a parameter
- `cmd_status.py` dropped the `duckdb` top-level import entirely; helper function type annotations changed from `duckdb.DuckDBPyConnection` to untyped to keep the separation clean
- Test patch target changed: tests now patch `pegel.backend.LocalBackend` with a mock context manager returning the pre-built db, replacing the defunct `pegel.cli.cmd_status.duckdb.connect` patch

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Updated test_cmd_status.py patch target after removing duckdb import**
- **Found during:** Task 2 (cmd_status.py update)
- **Issue:** `invoke_status` was patching `pegel.cli.cmd_status.duckdb.connect` — after removing the `duckdb` import from cmd_status.py, this patch path raised `AttributeError: module 'pegel.cli.cmd_status' has no attribute 'duckdb'`
- **Fix:** Replaced `patch("pegel.cli.cmd_status.duckdb.connect", ...)` with a mock `LocalBackend` class that returns a mock context manager yielding the pre-built db; patch target is now `pegel.backend.LocalBackend`
- **Files modified:** `tests/unit/test_cmd_status.py`
- **Verification:** All 7 cmd_status tests pass; full suite 308 passed
- **Committed in:** `6f6a0b4` (Task 2 commit)

---

**Total deviations:** 1 auto-fixed (Rule 1 - bug from our own changes breaking test patch paths)
**Impact on plan:** Necessary fix — removing duckdb import from cmd_status.py invalidated the existing test mock strategy. New mock strategy is cleaner and tests the correct abstraction boundary.

## Issues Encountered

None — both tasks completed cleanly on first attempt.

## Next Phase Readiness

- Backend abstraction is complete: runner.py is fully I/O-agnostic
- LocalBackend is the sole gateway for all storage I/O in CLI commands
- A future SaaS backend can now implement `StorageBackend` and be injected into `RunContext.backend` without any changes to runner.py
- Phase 05-03 (or later phases) can wire MotherDuck or API backends as alternatives to LocalBackend

## Self-Check: PASSED

- runner.py: FOUND
- cmd_run.py: FOUND
- cmd_validate.py: FOUND
- cmd_fingerprint.py: FOUND
- cmd_status.py: FOUND
- 05-02-SUMMARY.md: FOUND
- Commit b7d2d94 (Task 1): FOUND
- Commit 6f6a0b4 (Task 2): FOUND

---
*Phase: 05-make-this-saas-able-but-still-runnable-as-open-source*
*Completed: 2026-03-01*
