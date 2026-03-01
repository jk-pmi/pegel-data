---
phase: 04-fingerprinting-and-observability
plan: 02
subsystem: pipeline
tags: [duckdb, fingerprint, drift-detection, motherduck, typer, cli]

requires:
  - phase: 04-01
    provides: "check_drift, save_fingerprint_baseline, load_fingerprint_baseline, resolve_db_path, ColumnContract.fingerprint"

provides:
  - "run_pipeline wired with drift check (7.5) and fingerprint save (8.5) hooks"
  - "validate_pipeline with informational-only drift check"
  - "pegel fingerprint reset <contract> CLI command"
  - "cmd_run.py and cmd_validate.py using resolve_db_path for MotherDuck support"
  - "4 fingerprint integration tests covering first-run, baseline-save, warn, strict-block scenarios"

affects:
  - 05-make-this-saas-able-but-still-runnable-as-open-source

tech-stack:
  added: []
  patterns:
    - "Declare mutable lists before try blocks for post-finally access (drift_warnings = [])"
    - "Fingerprint save placed before finally cleanup — staging table must be alive"
    - "Informational-only mode in validate: run check_drift but ignore blocked flag"
    - "CLI subcommand group pattern: fingerprint_app = typer.Typer(name='fingerprint')"

key-files:
  created:
    - src/pegel/cli/cmd_fingerprint.py
  modified:
    - src/pegel/pipeline/runner.py
    - src/pegel/cli/cmd_run.py
    - src/pegel/cli/cmd_validate.py
    - src/pegel/cli/app.py
    - tests/unit/test_pipeline.py

key-decisions:
  - "drift_warnings initialized before try block so warnings print even when exceptions occur in finally"
  - "save_fingerprint_baseline placed between load_to_warehouse and finally block — staging table still alive at that point"
  - "validate_pipeline: drift check is informational only — blocked flag ignored, warnings still printed"
  - "CatalogException string match ('does not exist') used to detect missing pegel_fingerprints table in reset command"

patterns-established:
  - "Fingerprint hooks follow step-numbering comments (7.5, 8.5) in run_pipeline for clarity"
  - "resolve_db_path replaces get_db_path in all CLI commands that open a ConnectionManager"

requirements-completed: [VALD-04, VALD-05, VALD-06, LOAD-02]

duration: 3min
completed: 2026-03-01
---

# Phase 04 Plan 02: Fingerprint Pipeline Integration Summary

**Drift detection wired into run_pipeline (strict blocks load, warn prints inline) with pegel fingerprint reset CLI and MotherDuck-aware resolve_db_path in all commands**

## Performance

- **Duration:** ~3 min
- **Started:** 2026-03-01T11:37:38Z
- **Completed:** 2026-03-01T11:40:58Z
- **Tasks:** 2
- **Files modified:** 5 (+ 1 created)

## Accomplishments

- `run_pipeline` now runs `check_drift` between validate and load; strict drift raises RuntimeError and sets status="failed"
- `save_fingerprint_baseline` called after successful load (before finally cleanup), establishing/updating the baseline per run
- Drift warnings printed as inline stderr lines after run completes (accessible because `drift_warnings=[]` declared before try)
- `validate_pipeline` runs informational drift check — warnings only, never blocked
- `pegel fingerprint reset <contract>` deletes all pegel_fingerprints rows for a contract; handles missing table gracefully
- `cmd_run.py` and `cmd_validate.py` now use `resolve_db_path` for MotherDuck (`md:`) and custom DuckDB support
- `fingerprint_app` registered as subcommand group in `app.py` via `add_typer`
- 4 integration tests pass: first-run (no drift), saves baseline, warn (loads + warns), strict block (raises + status failed)

## Task Commits

1. **Task 1: Wire fingerprint into runner.py + MotherDuck in cmd_run.py** - `2b9a4b6` (feat)
2. **Task 2: Add pegel fingerprint reset CLI command** - `151ef47` (feat)

## Files Created/Modified

- `src/pegel/pipeline/runner.py` - Added drift check (7.5), fingerprint save (8.5), warning print; updated validate_pipeline
- `src/pegel/cli/cmd_run.py` - Replaced get_db_path with resolve_db_path
- `src/pegel/cli/cmd_validate.py` - Replaced get_db_path with resolve_db_path
- `src/pegel/cli/cmd_fingerprint.py` - New: fingerprint_app Typer group + reset command
- `src/pegel/cli/app.py` - Added fingerprint_app import and app.add_typer(fingerprint_app)
- `tests/unit/test_pipeline.py` - Added TestFingerprintIntegration class with 4 tests

## Decisions Made

- `drift_warnings` initialized before try block (not inside) so the post-finally print loop always has a defined list even if an exception short-circuits the try
- `save_fingerprint_baseline` placed at step 8.5 (after load, before finally) because it reads `_pegel_staging` which is dropped in the finally block
- `validate_pipeline` ignores the `blocked` flag from `check_drift` — validate is informational by design
- `pegel fingerprint reset` catches `CatalogException` via `"does not exist"` string match — avoids importing DuckDB exception types and handles missing table gracefully as a no-op with user message

## Deviations from Plan

None — plan executed exactly as written.

## Issues Encountered

None. All 289 tests pass on first run after implementation.

## User Setup Required

None — no external service configuration required.

## Next Phase Readiness

- Fingerprint engine fully integrated: baseline established on every successful run, drift checked on subsequent runs
- MotherDuck support enabled in all CLI commands via resolve_db_path
- Phase 5 (SaaS-able) can now build on the complete observability foundation

## Self-Check: PASSED

- cmd_fingerprint.py: FOUND
- runner.py: FOUND
- 04-02-SUMMARY.md: FOUND
- commit 2b9a4b6: FOUND
- commit 151ef47: FOUND

---
*Phase: 04-fingerprinting-and-observability*
*Completed: 2026-03-01*
