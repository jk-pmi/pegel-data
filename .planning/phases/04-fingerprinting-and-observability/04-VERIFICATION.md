---
phase: 04-fingerprinting-and-observability
verified: 2026-03-01T12:00:00Z
status: passed
score: 17/17 must-haves verified
re_verification: false
human_verification:
  - test: "Run `pegel fingerprint reset <contract>` on a project with an actual baseline"
    expected: "Prints reset confirmation; subsequent `pegel run` re-establishes baseline"
    why_human: "Requires a live .pegel project with data on disk — can't replicate with in-memory DuckDB alone"
  - test: "Run `pegel status <contract>` on a contract with target.database set to md:..."
    expected: "Status command should query MotherDuck — currently it always calls get_db_path (local path)"
    why_human: "cmd_status.py uses get_db_path, not resolve_db_path; no automated test covers MotherDuck status queries; behaviorally silent gap"
---

# Phase 04: Fingerprinting and Observability — Verification Report

**Phase Goal:** User can detect semantic drift in incoming data against historical baselines and inspect recipe and run state via dedicated CLI commands; MotherDuck cloud storage is available
**Verified:** 2026-03-01T12:00:00Z
**Status:** PASSED
**Re-verification:** No — initial verification

---

## Goal Achievement

### Observable Truths

| # | Truth | Status | Evidence |
|---|-------|--------|---------|
| 1 | Fingerprint table (pegel_fingerprints) is created idempotently in DuckDB on first use | VERIFIED | `fingerprint.py:51-53` — `ensure_fingerprint_table` executes `CREATE TABLE IF NOT EXISTS`; two idempotency tests pass |
| 2 | After a successful load, per-column fingerprints (null_rate, cardinality, detected_format, row_count) are stored | VERIFIED | `runner.py:427` — `save_fingerprint_baseline(db, contract.name, contract)` called at step 8.5; `TestFingerprintIntegration::test_run_pipeline_saves_fingerprint` passes |
| 3 | On subsequent runs, incoming staging data is compared against stored baseline and deviations beyond thresholds produce drift warnings | VERIFIED | `runner.py:412` — `check_drift` called at step 7.5; `test_drift_null_rate`, `test_drift_cardinality`, `test_drift_format` all pass |
| 4 | Columns with fingerprint=strict block the entire run when drift exceeds thresholds | VERIFIED | `runner.py:413-418` — raises `RuntimeError` when `drift_blocked=True`; `test_run_pipeline_drift_strict_blocks` and `test_strict_mode_blocks` pass |
| 5 | Columns with fingerprint=warn produce warnings but allow loading to continue | VERIFIED | `fingerprint.py:307-309` — warnings added but `blocked` remains False; `test_warn_mode_continues` and `test_run_pipeline_drift_warn_loads_and_warns` pass |
| 6 | Columns with fingerprint=off are skipped entirely | VERIFIED | `fingerprint.py:143` — `if fp_mode == "off": continue` in save; `fingerprint.py:255-256` — same skip in check_drift; `test_off_mode_skipped` passes |
| 7 | No baseline (first run) produces no drift warnings | VERIFIED | `fingerprint.py:247-248` — `if not baseline: return [], False`; `test_no_baseline_no_drift` and `test_run_pipeline_first_run_no_drift` pass |
| 8 | ColumnContract accepts optional fingerprint field (strict/warn/off, default warn) | VERIFIED | `models.py:52` — `fingerprint: str = "warn"` with `@field_validator` at line 54; all 4 contract fingerprint tests pass |
| 9 | TargetSpec accepts optional database field for MotherDuck (md:) or custom DuckDB paths | VERIFIED | `models.py:98` — `database: Optional[str] = None`; 3 TargetSpec database tests pass |
| 10 | resolve_db_path returns md: string when database is set, default local path otherwise | VERIFIED | `config.py:71-91` — full implementation; 3 resolve_db_path tests pass |
| 11 | After a successful run_pipeline, fingerprint baseline is saved/updated in pegel_fingerprints | VERIFIED | `runner.py:427` — step 8.5 placement before finally; confirmed upsert semantics work |
| 12 | On subsequent runs, drift check runs before load — warnings printed inline, strict violations block the load | VERIFIED | `runner.py:411-418` — step 7.5 before step 8 (load); warnings printed at line 459-460 post-run |
| 13 | Run pipeline uses resolve_db_path to connect to MotherDuck (md:) or custom DuckDB when contract specifies target.database | VERIFIED | `cmd_run.py:32` — `ConnectionManager(resolve_db_path(pegel_dir, contract))`; `cmd_validate.py:32` — same |
| 14 | pegel fingerprint reset <contract> deletes all baseline rows for that contract | VERIFIED | `cmd_fingerprint.py:33-35` — `DELETE FROM pegel_fingerprints WHERE contract_name = ?`; missing table handled gracefully |
| 15 | Drift warnings are printed as inline summary lines after the run completes | VERIFIED | `runner.py:458-460` — `for w in drift_warnings: typer.echo(w, err=True)` after the finally block |
| 16 | User runs pegel recipe inspect <contract> and sees recipe metadata plus code (default 50 lines, --full, --json) | VERIFIED | `cmd_recipe.py` full implementation; all 6 recipe inspect tests pass |
| 17 | User runs pegel status <contract> and sees contract version, recipe state, fingerprint baseline age, last 5 runs; pegel status (no contract) shows all-contracts overview; --json supported | VERIFIED | `cmd_status.py` full implementation; all 7 status tests pass |

**Score:** 17/17 truths verified

---

### Required Artifacts

| Artifact | Expected | Status | Details |
|----------|----------|--------|---------|
| `src/pegel/pipeline/fingerprint.py` | DDL, ensure_fingerprint_table, compute_staging_fingerprint, check_drift, save_fingerprint_baseline, load_fingerprint_baseline | VERIFIED | 312 lines; all 6 public functions present and substantive |
| `tests/unit/test_fingerprint.py` | Unit tests for all fingerprint behaviors | VERIFIED | 22+ tests covering DDL, compute, save/load, drift, strict/warn/off modes |
| `src/pegel/contracts/models.py` | ColumnContract.fingerprint field, TargetSpec.database field | VERIFIED | `fingerprint: str = "warn"` at line 52; `database: Optional[str] = None` at line 98 |
| `src/pegel/config.py` | resolve_db_path helper function | VERIFIED | Lines 71-91; handles None, md: prefix, and custom path cases |
| `src/pegel/pipeline/runner.py` | Drift check hook between validate and load, fingerprint save after load | VERIFIED | Step 7.5 at line 412, step 8.5 at line 427; both integrated correctly |
| `src/pegel/cli/cmd_run.py` | Uses resolve_db_path for database connection | VERIFIED | Line 22 imports resolve_db_path; line 32 uses it in ConnectionManager |
| `src/pegel/cli/cmd_fingerprint.py` | pegel fingerprint reset <contract> command | VERIFIED | fingerprint_app with reset command; DELETE FROM pegel_fingerprints implemented |
| `src/pegel/cli/app.py` | fingerprint_app, recipe_app, status registered as subcommand groups | VERIFIED | Lines 50-62; all three registered via add_typer or command |
| `src/pegel/cli/cmd_recipe.py` | recipe_app Typer group with inspect subcommand | VERIFIED | 130 lines; full Rich panel + Syntax + JSON output; all 6 tests pass |
| `src/pegel/cli/cmd_status.py` | status command with optional contract argument | VERIFIED | 363 lines; single + all-contracts views; fingerprint baseline age; --json; all 7 tests pass |
| `tests/unit/test_cmd_recipe.py` | Tests for recipe inspect | VERIFIED | 6 tests: metadata display, truncation, --full, --json, no recipe, no meta |
| `tests/unit/test_cmd_status.py` | Tests for status command | VERIFIED | 7 tests: single contract, recipe states, baseline age, no runs, all contracts, --json, missing contract |

---

### Key Link Verification

| From | To | Via | Status | Details |
|------|----|-----|--------|---------|
| `fingerprint.py` | `pegel_fingerprints` DuckDB table | `ensure_fingerprint_table` DDL execution | WIRED | `CREATE TABLE IF NOT EXISTS pegel_fingerprints` at line 38 |
| `fingerprint.py` | `_pegel_staging` table | `compute_staging_fingerprint` SQL queries | WIRED | `FROM {staging_table}` at lines 93-107; `_pegel_staging` passed explicitly |
| `models.py` | contract YAML fingerprint field | `ColumnContract.fingerprint` | WIRED | `fingerprint: str = "warn"` with validator at lines 54-62 |
| `runner.py` | `fingerprint.py` | `check_drift` and `save_fingerprint_baseline` calls | WIRED | `from pegel.pipeline.fingerprint import check_drift, save_fingerprint_baseline` at line 40 |
| `cmd_run.py` | `config.py` | `resolve_db_path` replaces `get_db_path` | WIRED | `from pegel.config import find_pegel_dir, get_contracts_dir, resolve_db_path` at line 22; used at line 32 |
| `cmd_validate.py` | `config.py` | `resolve_db_path` replaces `get_db_path` | WIRED | Line 22 imports resolve_db_path; used at line 32 |
| `app.py` | `cmd_fingerprint.py`, `cmd_recipe.py`, `cmd_status.py` | `app.add_typer` and `app.command` registration | WIRED | Lines 50-62: all three imported and registered |
| `cmd_recipe.py` | `recipe_meta.json` + `recipe.py` | reads from contract directory | WIRED | `meta_path = contract_dir / "recipe_meta.json"` at line 64; `recipe_path = contract_dir / "recipe.py"` at line 71 |
| `cmd_status.py` | `pegel_runs` table | SQL query for last 5 runs | WIRED | `SELECT run_at, mode, status ... FROM pegel_runs WHERE contract_name = ? ... LIMIT 5` at lines 300-308 |
| `cmd_status.py` | `pegel_fingerprints` table | SQL query for baseline age | WIRED | `SELECT MIN(captured_at) FROM pegel_fingerprints WHERE contract_name = ?` at line 334 |

---

### Requirements Coverage

| Requirement | Source Plan | Description | Status | Evidence |
|-------------|------------|-------------|--------|---------|
| VALD-04 | 04-01, 04-02 | System maintains column fingerprints (value distributions, format patterns, cardinality, null rates) | SATISFIED | `fingerprint.py` implements complete DDL + compute + save/load; `pegel_fingerprints` table stores null_rate, cardinality, detected_format, row_count per column per contract |
| VALD-05 | 04-01, 04-02 | System compares incoming data against stored fingerprints and flags deviations beyond configurable thresholds | SATISFIED | `check_drift` in `fingerprint.py` compares staging data against baseline using `DEFAULT_NULL_RATE_THRESHOLD_PP=10` and `DEFAULT_CARDINALITY_RATIO_THRESHOLD=0.5`; wired into `runner.py` at step 7.5 |
| VALD-06 | 04-01, 04-02 | User can configure fingerprint mode per column: strict (block), warn (flag but load), off (skip) | SATISFIED | `ColumnContract.fingerprint` field with Pydantic validator enforces strict/warn/off; all three modes verified in unit and integration tests |
| LOAD-02 | 04-01, 04-02 | System supports MotherDuck connection for cloud DuckDB | SATISFIED | `TargetSpec.database` field accepts `md:...` strings; `resolve_db_path` returns the database string as-is; `cmd_run.py` and `cmd_validate.py` use `resolve_db_path` in ConnectionManager |
| CLI-04 | 04-03 | `pegel recipe inspect <contract>` shows cached recipe code and metadata | SATISFIED | `cmd_recipe.py` with Rich metadata panel, syntax-highlighted code, truncation at 50 lines, --full flag, --json output; registered in `app.py` |
| CLI-05 | 04-03 | `pegel status <contract>` shows contract info, recipe state, and recent run history | SATISFIED | `cmd_status.py` with single-contract detail (version, recipe state cached/stale/missing, fingerprint baseline age, last 5 runs) and all-contracts overview; --json; registered in `app.py` |

**No orphaned requirements.** All 6 requirement IDs from plan frontmatter map to Phase 4 in REQUIREMENTS.md and are marked Complete.

---

### Anti-Patterns Found

No blockers or stubs detected.

| File | Line | Pattern | Severity | Notes |
|------|------|---------|----------|-------|
| `cmd_status.py` | 24, 51 | Uses `get_db_path` instead of `resolve_db_path` | Warning | `pegel status` queries the local DuckDB for run history and fingerprint baseline age. If a contract uses `target.database=md:...`, the status command will query the wrong (local) DB. cmd_run.py and cmd_validate.py correctly use resolve_db_path — this is the sole gap. Not a requirement violation per CLI-05 or LOAD-02 as written; no test covers this scenario. |

---

### Human Verification Required

#### 1. Fingerprint Reset on Live Project

**Test:** Create a real project, run `pegel run <contract> <file>` to establish a baseline, then run `pegel fingerprint reset <contract>`, then run again to confirm re-baselining.
**Expected:** Reset prints confirmation; second run produces no drift warnings (fresh baseline).
**Why human:** Requires a real `.pegel/` project with an actual DuckDB file on disk.

#### 2. MotherDuck Status Query Gap

**Test:** Create a contract with `target.database: md:my_db`. Run `pegel run` (which correctly connects to MotherDuck). Then run `pegel status <contract>`.
**Expected:** Ideally, status would query MotherDuck for run history and fingerprint baseline age. Currently `cmd_status.py` always calls `get_db_path(pegel_dir)` (local path), so it will show "No runs yet" even though runs exist in MotherDuck.
**Why human:** Needs an actual MotherDuck token and cloud database to test. The gap is a behavioral limitation (status doesn't follow the MotherDuck pointer) — not a crash, but misleading output for MotherDuck users.

---

### Gaps Summary

No blocking gaps found. The phase goal is achieved: drift detection is wired into the pipeline, per-column modes (strict/warn/off) are enforced, fingerprint baselines are saved/loaded from DuckDB, `pegel recipe inspect` and `pegel status` commands are fully implemented with Rich output and `--json` support, and MotherDuck support is available via `resolve_db_path` in the run/validate paths.

One non-blocking quality observation: `cmd_status.py` uses `get_db_path` (local path) rather than `resolve_db_path`, meaning status output for MotherDuck-configured contracts will be misleading. This was not required by the plan or any requirement ID and does not affect the phase goal, but would be worth addressing before shipping MotherDuck support to users.

---

### Test Suite Summary

- **296 passed, 1 skipped** (full suite)
- Phase 4 specific:
  - `test_fingerprint.py`: 22 tests — all pass (DDL, compute, save/load, drift thresholds, strict/warn/off modes)
  - `test_contracts.py` (phase 4 additions): 8 new tests — all pass
  - `test_config.py` (phase 4 additions): 3 new tests — all pass
  - `test_pipeline.py::TestFingerprintIntegration`: 4 integration tests — all pass
  - `test_cmd_recipe.py`: 6 tests — all pass
  - `test_cmd_status.py`: 7 tests — all pass
- **10 commits verified** in git history (114470d, b58359b, 130a259, 8954b05, 2b9a4b6, 151ef47, 87bb0e8, 0549b12, e03735e, ee7d4a3)

---

_Verified: 2026-03-01T12:00:00Z_
_Verifier: Claude (gsd-verifier)_
