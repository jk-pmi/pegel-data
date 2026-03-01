---
phase: 04-fingerprinting-and-observability
plan: 01
subsystem: database
tags: [duckdb, fingerprinting, drift-detection, pydantic, observability]

requires: []
provides:
  - "fingerprint.py: DDL, compute, save, load, check_drift API"
  - "ColumnContract.fingerprint field (strict/warn/off, default warn)"
  - "TargetSpec.database field for MotherDuck / custom DuckDB paths"
  - "resolve_db_path helper returning connection string from contract config"
affects:
  - "04-02: wires fingerprint engine into pipeline execution"

tech-stack:
  added: []
  patterns:
    - "TDD RED-GREEN: failing tests committed before implementation"
    - "DDL constants + ensure_*_table pattern (from loader.py)"
    - "UPSERT via INSERT ... ON CONFLICT DO UPDATE for baseline storage"
    - "Threshold constants at module level (DEFAULT_NULL_RATE_THRESHOLD_PP, DEFAULT_CARDINALITY_RATIO_THRESHOLD)"

key-files:
  created:
    - src/pegel/pipeline/fingerprint.py
    - tests/unit/test_fingerprint.py
  modified:
    - src/pegel/contracts/models.py
    - src/pegel/config.py
    - tests/unit/test_contracts.py
    - tests/unit/test_config.py

key-decisions:
  - "ColumnContract.fingerprint added in Task 1 (not Task 2) as Rule 3 fix: check_drift needed col.fingerprint to function"
  - "load_fingerprint_baseline returns empty dict on any exception (including missing table) — avoids try/except DDL check overhead"
  - "resolve_db_path uses inline import of Contract to avoid circular import (config.py must not import models at module level)"
  - "Fingerprint computed from _pegel_staging (post-transform), not raw CSV — format detection reflects actual loaded data"

patterns-established:
  - "Fingerprint mode check: getattr(col, 'fingerprint', 'warn') — defensive access for backward compat"
  - "UPSERT pattern: INSERT ... ON CONFLICT (contract_name, column_name) DO UPDATE SET ..."
  - "Drift warning format: 'Drift: column \"name\" metric old → new (delta)'"

requirements-completed: [VALD-04, VALD-05, VALD-06, LOAD-02]

duration: 6min
completed: 2026-03-01
---

# Phase 04 Plan 01: Fingerprint Engine Core Summary

**DuckDB fingerprint engine with per-column null_rate/cardinality/format drift detection, strict/warn/off enforcement, and contract model extensions for MotherDuck targets**

## Performance

- **Duration:** ~6 min
- **Started:** 2026-03-01T11:29:11Z
- **Completed:** 2026-03-01T11:35:00Z
- **Tasks:** 2 (both TDD)
- **Files modified:** 6

## Accomplishments

- Fingerprint engine (`fingerprint.py`) with complete DDL/compute/compare/store API tested in isolation
- `pegel_fingerprints` table with contract_name+column_name primary key and idempotent DDL
- Drift detection across three metrics: null_rate (10pp threshold), cardinality (50% ratio), detected_format (any change)
- Per-column mode enforcement: strict blocks pipeline, warn produces warnings only, off skips entirely
- `ColumnContract.fingerprint` field with Pydantic validator (strict/warn/off)
- `TargetSpec.database` field for MotherDuck (`md:...`) or custom DuckDB connection strings
- `resolve_db_path` helper in config.py handling default/MotherDuck/custom path cases
- 33 new tests; full suite: 279 passed, 1 skipped

## Task Commits

Each task was committed atomically using TDD:

1. **Task 1 RED: Fingerprint engine tests** - `114470d` (test)
2. **Task 1 GREEN: Fingerprint engine + ColumnContract.fingerprint** - `b58359b` (feat)
3. **Task 2 RED: Contract extensions + resolve_db_path tests** - `130a259` (test)
4. **Task 2 GREEN: TargetSpec.database + resolve_db_path** - `8954b05` (feat)

_Note: TDD tasks have multiple commits (test RED → feat GREEN)_

## Files Created/Modified

- `src/pegel/pipeline/fingerprint.py` - Fingerprint DDL, compute_staging_fingerprint, save/load baseline, check_drift with threshold constants
- `tests/unit/test_fingerprint.py` - 22 tests covering all fingerprint behaviors
- `src/pegel/contracts/models.py` - Added ColumnContract.fingerprint (strict/warn/off) and TargetSpec.database (Optional[str])
- `src/pegel/config.py` - Added resolve_db_path helper
- `tests/unit/test_contracts.py` - 8 new tests for fingerprint/database fields and backward compat
- `tests/unit/test_config.py` - 3 new tests for resolve_db_path

## Decisions Made

- `ColumnContract.fingerprint` was added during Task 1 (not Task 2) because `check_drift` could not read the mode without it — classified as Rule 3 blocking issue
- `load_fingerprint_baseline` catches all exceptions and returns `{}` rather than checking table existence with a separate DDL query — simpler and handles both "table missing" and "no rows" cases uniformly
- `resolve_db_path` imports `Contract` inline to prevent circular import (config.py loaded early in the dependency chain)
- Fingerprint format detection runs on post-transform staging data, reusing `_detect_format` from `stats.py` — consistent with how stats already works

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 3 - Blocking] Added ColumnContract.fingerprint during Task 1**
- **Found during:** Task 1 GREEN (fingerprint engine implementation)
- **Issue:** `check_drift` reads `col.fingerprint` to determine strict/warn/off mode. Without the field on `ColumnContract`, `getattr(col, 'fingerprint', 'warn')` always returned `"warn"` regardless of what the contract YAML specified, making `test_strict_mode_blocks` fail.
- **Fix:** Added `fingerprint: str = "warn"` field with `@field_validator` to `ColumnContract` in `models.py`
- **Files modified:** `src/pegel/contracts/models.py`
- **Verification:** `test_strict_mode_blocks` and all 22 fingerprint tests passed
- **Committed in:** `b58359b` (Task 1 GREEN commit)

---

**Total deviations:** 1 auto-fixed (1 blocking issue)
**Impact on plan:** Auto-fix was necessary for Task 1 correctness. Task 2 still added its own tests for the field (backward compat, invalid value rejection) — no scope creep.

## Issues Encountered

None beyond the Rule 3 deviation above.

## User Setup Required

None - no external service configuration required.

## Next Phase Readiness

- `fingerprint.py` API is complete and fully tested — ready for Plan 02 to wire it into the pipeline
- `ColumnContract.fingerprint` and `TargetSpec.database` fields available in contract YAML immediately
- `resolve_db_path` ready for use in the CLI/pipeline when opening DuckDB connections

---
*Phase: 04-fingerprinting-and-observability*
*Completed: 2026-03-01*

## Self-Check: PASSED

- src/pegel/pipeline/fingerprint.py: FOUND
- tests/unit/test_fingerprint.py: FOUND
- src/pegel/contracts/models.py: FOUND
- src/pegel/config.py: FOUND
- 04-01-SUMMARY.md: FOUND
- Commit 114470d: FOUND
- Commit b58359b: FOUND
- Commit 130a259: FOUND
- Commit 8954b05: FOUND
- Tests: 279 passed, 1 skipped
