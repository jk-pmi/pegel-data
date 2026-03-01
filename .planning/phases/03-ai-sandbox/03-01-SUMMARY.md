---
phase: 03-ai-sandbox
plan: "01"
subsystem: pipeline
tags: [sandbox, duckdb, pyarrow, security, recipe, exec, threading, resource-limits]

# Dependency graph
requires:
  - phase: 02-pipeline
    provides: "Recipe interface (preflight/extract), generate_stub_recipe, RunContext, DuckDB patterns"
provides:
  - "run_in_sandbox() function executing recipe code in isolated in-memory DuckDB"
  - "pyarrow.Table return type for staging data (enables Arrow-native data transfer)"
  - "Import allowlist enforcement (duckdb, re, datetime, math, decimal)"
  - "Thread-based timeout enforcement (TimeoutError)"
  - "Filesystem isolation via restricted open() and DuckDB execute wrapper"
  - "Best-effort memory limit via resource.setrlimit"
affects: [03-02-ai-recipe, 03-03-runner-integration]

# Tech tracking
tech-stack:
  added: [pyarrow>=23.0.1]
  patterns:
    - "exec() with restricted __builtins__ dict for import allowlist enforcement"
    - "Thread-based timeout: daemon thread + thread.join(timeout) + thread.is_alive() check"
    - "_RestrictedConnection wrapper class for DuckDB to validate SQL file paths"
    - "Global state pattern for memory limit save/restore across threads"

key-files:
  created:
    - src/pegel/pipeline/sandbox.py
    - tests/unit/test_sandbox.py
  modified:
    - pyproject.toml (added pyarrow dependency)
    - uv.lock

key-decisions:
  - "run_in_sandbox returns pyarrow.Table (not string table name) — enables Arrow-native data transfer between sandbox and pipeline"
  - "SQL path checker requires path separator (/) to classify string as file path — prevents regex patterns like [.] from triggering false PermissionError"
  - "Memory limit applied inside sandbox thread, not main thread — ensures resource.setrlimit affects the correct thread context"
  - "ImportError, PermissionError, MemoryError propagate directly; all other recipe errors wrapped in RuntimeError"
  - "Best-effort sandbox documented explicitly: not container-level isolation"

patterns-established:
  - "Restricted exec() pattern: custom __builtins__ dict with __import__ hook and restricted open()"
  - "_RestrictedConnection: wrapper class approach for DuckDB execute validation (consistent with 02-03 rollback test pattern)"
  - "TDD: RED commit (test file) before GREEN commit (implementation)"

requirements-completed: [SBOX-01, SBOX-02, SBOX-03, SBOX-04]

# Metrics
duration: 4min
completed: 2026-03-01
---

# Phase 3 Plan 01: Sandboxed Recipe Execution Engine Summary

**In-process Python sandbox using exec() with restricted builtins, import allowlist, thread-based timeout, and DuckDB execute wrapper for filesystem isolation — returns pyarrow.Table**

## Performance

- **Duration:** 4 min
- **Started:** 2026-03-01T09:44:20Z
- **Completed:** 2026-03-01T09:49:09Z
- **Tasks:** 2 (TDD: RED + GREEN)
- **Files modified:** 4

## Accomplishments

- `run_in_sandbox()` executes recipe code in a fresh in-memory DuckDB connection, returning `pyarrow.Table`
- Import allowlist enforcement: duckdb, re, datetime, math, decimal allowed; os, subprocess, pathlib, shutil blocked
- Thread-based timeout: daemon thread + `join(timeout)` + `is_alive()` check raises TimeoutError on expiry
- Filesystem isolation: restricted `open()` in builtins + `_RestrictedConnection` wrapper validates SQL file paths
- Best-effort memory limit via `resource.setrlimit` (RLIMIT_AS on Linux, RLIMIT_RSS on macOS)
- 23 tests pass, 1 correctly skipped (macOS memory limit test)

## Task Commits

Each task was committed atomically:

1. **Task 1: Failing tests (RED)** - `d5883cf` (test)
2. **Task 2: Implementation (GREEN)** - `7c093ef` (feat)

_Note: TDD plan — two commits (test → implementation)_

## Files Created/Modified

- `src/pegel/pipeline/sandbox.py` — Sandboxed recipe execution engine (354 lines)
- `tests/unit/test_sandbox.py` — Comprehensive sandbox behavior tests (367 lines, 24 tests)
- `pyproject.toml` — Added pyarrow dependency
- `uv.lock` — Updated lockfile

## Decisions Made

- **pyarrow.Table return type:** run_in_sandbox returns the actual Arrow table data, not just the string table name. This enables the pipeline to use Arrow-native data transfer between the sandbox and the main process without re-querying.
- **SQL path validation logic:** The `_check_sql` method only treats strings containing path separators (`/` or `\`) as file paths, and skips strings with regex metacharacters (`[`, `]`, `^`, `$`, etc.). This prevents DuckDB SQL patterns like `regexp_replace(col, '[.]', '', 'g')` from triggering false PermissionError.
- **Memory limit in thread:** `resource.setrlimit` is applied inside the sandbox thread so it affects the correct OS thread context. Limits are restored in a `finally` block after execution.
- **Exception pass-through:** ImportError, PermissionError, and MemoryError propagate unchanged (they are intentional sandbox enforcement signals). All other errors are wrapped in RuntimeError with the original message.

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Added pyarrow as project dependency**
- **Found during:** Task 1 (RED — writing tests)
- **Issue:** `import pyarrow` in test file raised ModuleNotFoundError; pyarrow not in pyproject.toml
- **Fix:** Ran `uv add pyarrow` — added pyarrow>=23.0.1 to project dependencies
- **Files modified:** pyproject.toml, uv.lock
- **Verification:** Import succeeds; tests can collect
- **Committed in:** d5883cf (Task 1 — RED commit)

**2. [Rule 1 - Bug] Fixed SQL path checker treating regex patterns as file paths**
- **Found during:** Task 2 (GREEN — integration test failure)
- **Issue:** `_check_sql` matched strings like `[.]` (from DuckDB's `regexp_replace`) as file path candidates, causing false PermissionError when running `generate_stub_recipe` output
- **Fix:** Added two guards: (1) require path separator (`/` or `\`) to classify as file path, (2) skip strings containing regex metacharacters
- **Files modified:** src/pegel/pipeline/sandbox.py
- **Verification:** Integration test `test_stub_recipe_runs_in_sandbox` passes; filesystem isolation tests still block correctly
- **Committed in:** 7c093ef (Task 2 — GREEN commit)

---

**Total deviations:** 2 auto-fixed (1 blocking, 1 bug)
**Impact on plan:** Both auto-fixes necessary for correctness. No scope creep.

## Issues Encountered

- `test_ai_recipe.py` tests (from plan 03-02) were pre-existing failures before this plan started. Out of scope — not related to sandbox implementation.

## Next Phase Readiness

- `run_in_sandbox()` is ready for plan 03-02 (AI recipe generation) to use as the execution backend
- pyarrow is now available for Arrow-native data pipelines in subsequent plans
- `_RestrictedConnection` wrapper ready for extension if additional SQL checks needed

## Self-Check: PASSED

All created files and commits verified:
- `src/pegel/pipeline/sandbox.py` — FOUND
- `tests/unit/test_sandbox.py` — FOUND
- `.planning/phases/03-ai-sandbox/03-01-SUMMARY.md` — FOUND
- Commit `d5883cf` (test: RED) — FOUND
- Commit `7c093ef` (feat: GREEN) — FOUND

---
*Phase: 03-ai-sandbox*
*Completed: 2026-03-01*
