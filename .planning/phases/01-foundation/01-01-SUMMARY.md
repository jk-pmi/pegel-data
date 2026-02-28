---
phase: 01-foundation
plan: "01"
subsystem: contracts
tags: [pydantic, pyyaml, contracts, validation, versioning, tdd]

# Dependency graph
requires: []
provides:
  - "Contract, ColumnContract, ColumnType, ConstraintSpec, TargetSpec Pydantic models"
  - "load_contract(path) -> Contract with user-friendly error formatting"
  - "bump_version(contract_dir, contract) -> Contract with append-only archival"
  - "save_contract(contract_dir, contract) for initial contract creation"
  - "pegel.contracts public API with all exports"
affects:
  - "01-02: DB connection (depends on pegel package structure)"
  - "01-03: CLI init (uses load_contract, save_contract, bump_version)"
  - "02-recipe: recipe engine uses Contract typed objects"
  - "03-ai: prompt generation uses Contract.columns with hints"

# Tech tracking
tech-stack:
  added:
    - "duckdb 1.4.4"
    - "pydantic 2.12.5"
    - "typer 0.24.1"
    - "openpyxl 3.1.5"
    - "pyyaml 6.0.3"
    - "rich 14.3.3"
    - "pytest 9.0.2 (dev)"
    - "pytest-cov 7.0.0 (dev)"
    - "ruff 0.15.4 (dev)"
    - "mypy 1.19.1 (dev)"
  patterns:
    - "Pydantic v2 field_validator for name normalization + validation"
    - "Pydantic v2 model_validator(mode=after) for cross-field logic"
    - "ValidationError -> ValueError wrapping: never leak pydantic internals to users"
    - "Atomic file writes: write to .tmp, then Path.rename()"
    - "Append-only versioning: archive to .v{N}.yaml before overwriting"

key-files:
  created:
    - "src/pegel/__init__.py"
    - "src/pegel/contracts/__init__.py"
    - "src/pegel/contracts/models.py"
    - "src/pegel/contracts/loader.py"
    - "src/pegel/contracts/versioning.py"
    - "tests/conftest.py"
    - "tests/unit/test_contracts.py"
    - "tests/unit/test_versioning.py"
    - "pyproject.toml"
    - "uv.lock"
  modified: []

key-decisions:
  - "Column name validation: must start with letter, alphanumeric + underscore only, normalized to lowercase"
  - "enum type requires non-empty enum list at model level (not schema level)"
  - "Error formatting: loc tuple (columns, 0, name) -> 'Column 1 > name' for user display"
  - "Atomic writes via .tmp + rename on all contract file operations"
  - "bump_version receives already-validated Contract (validate first, then archive - Pitfall 5)"
  - "Empty columns list is valid (for --quick scaffold)"

patterns-established:
  - "Pattern: load_contract always wraps ValidationError as ValueError with field-path formatted message"
  - "Pattern: bump_version takes a Contract object (not a path), guaranteeing pre-validation"
  - "Pattern: save_contract for initial creation, bump_version for updates with history"

requirements-completed: [CONT-01, CONT-02, CONT-03, CONT-04, CONT-05, CONT-06]

# Metrics
duration: 5min
completed: 2026-02-28
---

# Phase 1 Plan 01: Contract Engine Summary

**Pydantic v2 contract engine with YAML loading, user-friendly error formatting, and atomic append-only versioning — 35 tests passing**

## Performance

- **Duration:** ~5 min
- **Started:** 2026-02-28T14:29:40Z
- **Completed:** 2026-02-28T14:34:24Z
- **Tasks:** 2/2
- **Files modified:** 10

## Accomplishments

- Full Contract type system: ColumnType enum (6 types), ConstraintSpec, ColumnContract, TargetSpec, Contract Pydantic v2 models
- Column name validator: normalizes to lowercase, rejects names starting with digit or containing non-identifier characters
- Cross-field validators: enum type requires non-empty enum list; Contract rejects duplicate column names
- load_contract() reads YAML, validates via Pydantic, formats all errors as "Column N > field: message" — never leaks pydantic internals
- bump_version() archives current contract.yaml to contract.v{N}.yaml, writes new version atomically
- save_contract() for initial contract creation (atomic, no archival)
- Public API exported from pegel.contracts; all symbols importable

## Task Commits

1. **Task 1: Bootstrap project and implement Contract Pydantic models** - `cee23da` (feat)
2. **Task 2: Implement contract loader and versioning** - `c446566` (feat)

## Files Created/Modified

- `src/pegel/__init__.py` - Package version string
- `src/pegel/contracts/models.py` - ColumnType, ConstraintSpec, ColumnContract, TargetSpec, Contract Pydantic models
- `src/pegel/contracts/loader.py` - load_contract() with user-friendly error formatting
- `src/pegel/contracts/versioning.py` - bump_version() and save_contract() with atomic writes
- `src/pegel/contracts/__init__.py` - Public API exports
- `tests/conftest.py` - sample_contract_dict and sample_contract_yaml fixtures
- `tests/unit/test_contracts.py` - 20 model tests
- `tests/unit/test_versioning.py` - 15 loader + versioning tests
- `pyproject.toml` - Project config, Python 3.11+, all dependencies
- `uv.lock` - Locked dependency tree

## Decisions Made

- Column shorthand constraints (min, max, enum, unique, regex) are top-level on ColumnContract — not nested under a `validation` sub-object — for YAML terseness per TDD Section 6
- The `validation` sub-object (ConstraintSpec) is included as optional for Phase 4 fingerprinting config (fingerprint: strict|warn|off)
- Error location formatting: integer loc segments following "columns" are rendered as 1-based "Column N" for user display
- Empty columns list is valid (enables `--quick` scaffold flow in CLI)

## Deviations from Plan

None — plan executed exactly as written.

**Note:** Found untracked test files `tests/unit/test_config.py` and `tests/unit/test_connection.py` pre-written for future plans. These are out of scope for 01-01. Logged to `deferred-items.md`. They will be committed by Plans 01-02/01-03.

## Issues Encountered

- uv init created a nested `pegel/pegel/` directory (uv creates project in a new subdirectory when run inside an existing directory). Resolved by moving src/ to project root and removing the nested directory.

## User Setup Required

None — no external service configuration required.

## Next Phase Readiness

- Contract engine complete. Plans 01-02 (DuckDB connection) and 01-03 (CLI + pegel init) can depend on `pegel.contracts` imports
- `load_contract`, `bump_version`, `save_contract` are stable APIs for CLI integration
- Pre-written test files for Plans 01-02/01-03 are waiting in `tests/unit/` as untracked files

---
*Phase: 01-foundation*
*Completed: 2026-02-28*

## Self-Check: PASSED

- All 10 key files exist on disk
- Commits cee23da (Task 1) and c446566 (Task 2) exist in git history
- 35 tests pass via `uv run pytest tests/unit/test_contracts.py tests/unit/test_versioning.py`
- `from pegel.contracts import Contract, load_contract, bump_version` succeeds
