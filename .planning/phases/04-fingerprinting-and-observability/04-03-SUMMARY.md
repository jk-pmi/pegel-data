---
phase: 04-fingerprinting-and-observability
plan: 03
subsystem: cli
tags: [typer, rich, duckdb, recipe, status, observability]

requires:
  - phase: 04-01
    provides: fingerprint engine, pegel_fingerprints table schema, ensure_fingerprint_table

provides:
  - pegel recipe inspect command (Rich formatted metadata panel + syntax-highlighted code, --full, --json)
  - pegel status command (single contract detail view + all-contracts overview, --json)
  - recipe_state detection (cached / stale / missing) using compute_contract_hash comparison
  - fingerprint baseline age display from pegel_fingerprints.captured_at
  - last 5 runs display from pegel_runs table

affects: [05-saas, cli-integration-tests, pipeline-observability]

tech-stack:
  added: []
  patterns:
    - "CLI command impl pattern: top-level fn delegates to _impl via run_with_error_handling"
    - "find_pegel_dir patched via unittest.mock.patch in CLI tests for filesystem isolation"
    - "duckdb.connect patched in status tests to inject pre-populated in-memory DB"
    - "Recipe state detection: compare compute_contract_hash(contract) vs meta contract_hash"

key-files:
  created:
    - src/pegel/cli/cmd_recipe.py
    - src/pegel/cli/cmd_status.py
    - tests/unit/test_cmd_recipe.py
    - tests/unit/test_cmd_status.py
  modified:
    - src/pegel/cli/app.py

key-decisions:
  - "recipe_app registered via app.add_typer(); status registered via app.command()(_status_fn)"
  - "Stale detection compares compute_contract_hash(loaded_contract) vs recipe_meta.json contract_hash"
  - "Tests patch pegel.cli.cmd_recipe.find_pegel_dir and pegel.cli.cmd_status.duckdb.connect for isolation"
  - "SAMPLE_META contract_hash hardcoded as actual computed hash (7e210d01ea1a) for accurate stale test"

patterns-established:
  - "CLI test pattern: patch find_pegel_dir + duckdb.connect, use CliRunner with invoke_* helper"
  - "Rich panel + Table.grid() for metadata display in CLI output"
  - "Syntax highlighting for Python code via rich.syntax.Syntax with monokai theme"

requirements-completed: [CLI-04, CLI-05]

duration: 5min
completed: 2026-03-01
---

# Phase 4 Plan 3: pegel recipe inspect + pegel status Summary

**Rich-formatted CLI observability commands: `pegel recipe inspect` for recipe metadata/code display and `pegel status` for contract health dashboards, both with `--json` output for CI integration**

## Performance

- **Duration:** 5 min
- **Started:** 2026-03-01T11:37:40Z
- **Completed:** 2026-03-01T11:43:00Z
- **Tasks:** 2
- **Files modified:** 5

## Accomplishments

- `pegel recipe inspect <contract>` shows Rich panel with metadata (date, source, signature, hash, version) plus syntax-highlighted Python code, truncated to 50 lines by default
- `pegel recipe inspect <contract> --full` shows complete code; `--json` outputs `{metadata, code}` JSON
- `pegel status <contract>` shows contract version, recipe state (cached/stale/missing), fingerprint baseline age, and last 5 runs table
- `pegel status` (no arg) shows all-contracts overview table
- Both commands support `--json` for CI/pipeline integration
- 13 new tests pass (6 recipe + 7 status); full suite 296 passed

## Task Commits

Each task was committed atomically:

1. **Task 1 RED: recipe inspect tests** - `87bb0e8` (test)
2. **Task 1 GREEN: pegel recipe inspect** - `0549b12` (feat)
3. **Task 2 RED: status tests** - `e03735e` (test)
4. **Task 2 GREEN: pegel status** - `ee7d4a3` (feat)

_Note: TDD tasks have separate RED (test) and GREEN (impl) commits_

## Files Created/Modified

- `src/pegel/cli/cmd_recipe.py` — recipe_app Typer group with inspect subcommand; Rich metadata panel + Syntax code display
- `src/pegel/cli/cmd_status.py` — status command; single contract detail + all-contracts overview; recipe state detection
- `src/pegel/cli/app.py` — registered recipe_app (add_typer) and status (command)
- `tests/unit/test_cmd_recipe.py` — 6 tests: metadata display, truncation, --full, --json, no recipe, no meta
- `tests/unit/test_cmd_status.py` — 7 tests: single contract, recipe states, baseline age, no runs, all contracts, --json, missing contract

## Decisions Made

- `recipe_app` registered via `app.add_typer()`; `status` registered via `app.command()(_status_fn)` — status is a top-level command not a subgroup
- Stale detection loads contract YAML and calls `compute_contract_hash`, comparing to `recipe_meta.json` stored hash; if meta is missing, state is "cached" (benefit of the doubt)
- Tests patch `pegel.cli.cmd_recipe.find_pegel_dir` and `pegel.cli.cmd_status.duckdb.connect` so tests run isolated from real filesystem and DB
- `SAMPLE_META["contract_hash"]` in status tests uses the actual computed hash (`7e210d01ea1a`) for the "cached" state to work correctly

## Deviations from Plan

None — plan executed exactly as written. The only minor adjustment was fixing the test helper `make_pegel_dir` to use `parents=True` for nested tmp_path directories (test infrastructure fix, not a plan deviation).

## Issues Encountered

- `CliRunner(mix_stderr=False)` — Typer's CliRunner doesn't support `mix_stderr` kwarg (only Click's does); removed the kwarg
- `test_status_recipe_states` initially showed "stale" for the "cached" case because `SAMPLE_META` had a fake hash; fixed by computing the real hash with `compute_contract_hash`

## Next Phase Readiness

- Full CLI surface area for v0.1 complete: init, run, validate, recipe inspect, status, fingerprint (from Plan 02)
- All commands support `--json` for CI/pipeline integration
- Phase 5 (SaaS-able) can build on top of complete v0.1 CLI foundation

---
*Phase: 04-fingerprinting-and-observability*
*Completed: 2026-03-01*
