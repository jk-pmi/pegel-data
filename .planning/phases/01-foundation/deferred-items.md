# Deferred Items — Phase 01-foundation

## Out-of-scope discoveries (Plan 01-01 execution)

### Pre-written test files for future plans

**Files found:** `tests/unit/test_config.py`, `tests/unit/test_connection.py`

These test files were found untracked in the repository during 01-01 execution.
They test `pegel.config` (find_pegel_dir, get_db_path, get_contracts_dir, PegelNotFoundError)
and `pegel.db.connection` (ConnectionManager) — which are scoped to Plans 01-02 and 01-03.

**Status:** Left untracked. Will be committed by future plan execution.
**Action needed:** Plans 01-02/01-03 should implement the corresponding modules.
