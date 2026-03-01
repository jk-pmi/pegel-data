---
phase: 05-make-this-saas-able-but-still-runnable-as-open-source
plan: "03"
subsystem: testing
tags: [duckdb, protocol, backend-abstraction, pytest-parametrize, namespace-packages, tdd]

requires:
  - phase: 05-01
    provides: StorageBackend Protocol + LocalBackend implementation
  - phase: 05-02
    provides: LocalBackend wired into runner.py + all CLI commands

provides:
  - "MockBackend: in-memory DuckDB + dict-backed StorageBackend implementation for tests"
  - "Parameterized dual-backend tests proving backend-agnostic pipeline behavior"
  - "Namespace package smoke test confirming pegel.pipeline and pegel.cli coexist"
  - "Reverse-dependency guard (AST scan): pegel-core imports zero pegel.cli symbols"
  - "Full test suite green: 320 passed, 1 skipped"

affects:
  - future SaaS backend implementations (MockBackend is the reference test double)
  - any plan adding pipeline stages (dual-backend fixture catches abstraction leaks)

tech-stack:
  added: []
  patterns:
    - "MockBackend delegates fingerprint/recipe I/O to the same pegel.pipeline.* functions as LocalBackend — only DuckDB connection is in-memory"
    - "Parameterized pytest fixture (@pytest.fixture(params=[local, mock])) for backend-agnostic test coverage"
    - "AST-scan test for reverse dependency guard — no mocking needed, pure static analysis"

key-files:
  created: []
  modified:
    - tests/unit/test_backend.py

key-decisions:
  - "MockBackend delegates save_fingerprint/load_fingerprint_baseline to real pegel.pipeline.fingerprint functions (same in-memory DuckDB conn) — avoids duplicating fingerprint logic"
  - "MockBackend.write_run_log persists to DuckDB AND self.run_logs list — allows assertions via both ctx.db_connection and backend.run_logs"
  - "Dual-backend fixture uses tmp_path_factory (not tmp_path) to avoid scope conflicts between parameterized runs"

patterns-established:
  - "Backend-agnostic test pattern: dual_backend_ctx fixture yields (ctx, contract, csv_path) for both LocalBackend and MockBackend; same test body runs for both"
  - "AST reverse-dependency guard: test_core_no_cli_import scans packages/pegel-core/src/ for pegel.cli imports — catches circular dependency regressions"

requirements-completed: []

duration: 4min
completed: "2026-03-01"
---

# Phase 05 Plan 03: MockBackend + Dual-Backend Tests Summary

**MockBackend (in-memory DuckDB, dict-backed) satisfies StorageBackend Protocol and passes parameterized run_pipeline + validate_pipeline tests alongside LocalBackend, proving pipeline is fully backend-agnostic**

## Performance

- **Duration:** 4 min
- **Started:** 2026-03-01T20:32:31Z
- **Completed:** 2026-03-01T20:36:28Z
- **Tasks:** 2
- **Files modified:** 1

## Accomplishments

- MockBackend implements all 9 StorageBackend Protocol methods using in-memory DuckDB and filesystem (tmp_path) for recipe caching
- Parameterized `dual_backend_ctx` fixture runs `test_pipeline_dual_backend` and `test_validate_pipeline_dual_backend` against both LocalBackend and MockBackend — 4 test cases total
- Namespace package smoke test confirms both `pegel.pipeline.runner` and `pegel.cli.app` are importable in the same interpreter
- AST-based reverse dependency guard (`test_core_no_cli_import`) scans all `.py` files under `packages/pegel-core/src/pegel/` for `pegel.cli` imports — currently zero violations
- Full suite: 320 passed, 1 skipped (up from 308 before this plan)

## Task Commits

Each task was committed atomically:

1. **Task 1: MockBackend + parameterized dual-backend tests (TDD)** - `907b57d` (feat)
2. **Task 2: Final hardening — full suite green + lint fixes** - `a01b56a` (fix)

**Plan metadata:** (docs commit follows)

_Note: Task 1 used TDD — tests were written first (all 12 new tests passed GREEN immediately since MockBackend delegates to existing infrastructure)_

## Files Created/Modified

- `tests/unit/test_backend.py` - Added MockBackend class (412 lines) + 12 new tests: Protocol conformance, smoke test, reverse-dep guard, and parameterized dual-backend pipeline tests

## Decisions Made

- MockBackend delegates fingerprint/recipe I/O to the same `pegel.pipeline.*` functions as LocalBackend (only DuckDB connection differs: in-memory vs file-backed). This avoids duplicating any logic and ensures identical behavior.
- MockBackend.write_run_log writes to both the in-memory DuckDB connection AND `self.run_logs` list, enabling assertions via both `ctx.db_connection` SQL queries and `backend.run_logs` direct access.
- `dual_backend_ctx` fixture uses `tmp_path_factory` (session-scoped factory) instead of `tmp_path` (function-scoped) to avoid path conflicts across parameterized invocations.

## Deviations from Plan

None - plan executed exactly as written. All new tests passed GREEN immediately without needing implementation changes (MockBackend delegates correctly to existing infrastructure).

## Issues Encountered

None.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- Phase 05 is now complete: monorepo restructuring, StorageBackend Protocol, LocalBackend wired into all I/O, and dual-backend test coverage all in place
- The MockBackend serves as the canonical test double for any future SaaS backend implementation
- The `test_core_no_cli_import` guard will catch any future accidental reverse dependencies at CI time

## Self-Check: PASSED

- `tests/unit/test_backend.py` exists
- `.planning/phases/05-make-this-saas-able-but-still-runnable-as-open-source/05-03-SUMMARY.md` exists
- Commits 907b57d and a01b56a found in git log

---
*Phase: 05-make-this-saas-able-but-still-runnable-as-open-source*
*Completed: 2026-03-01*
