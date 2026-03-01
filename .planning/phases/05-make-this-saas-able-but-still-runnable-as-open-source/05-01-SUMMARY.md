---
phase: 05-make-this-saas-able-but-still-runnable-as-open-source
plan: "01"
subsystem: architecture
tags: [workspace, monorepo, protocol, backend-abstraction, saas-ready]
dependency-graph:
  requires: []
  provides:
    - StorageBackend Protocol (pegel.backend)
    - LocalBackend implementation (pegel.backend)
    - RunLogEntry dataclass (pegel.backend)
    - uv workspace with pegel-core + pegel-cli packages
    - Implicit namespace package structure
  affects:
    - packages/pegel-core/src/pegel/pipeline/runner.py
    - packages/pegel-cli/src/pegel/cli/cmd_validate.py
    - packages/pegel-cli/src/pegel/cli/cmd_run.py
    - packages/pegel-core/src/pegel/pipeline/context.py
tech-stack:
  added:
    - hatchling (build backend replacing uv_build for namespace package support)
  patterns:
    - typing.Protocol with @runtime_checkable for structural subtyping
    - Implicit Python namespace packages (no top-level pegel/__init__.py)
    - uv workspace with packages/* members
    - Inline imports in LocalBackend methods to avoid circular imports
    - Drift warnings via ctx.warnings (not typer.echo in core library)
key-files:
  created:
    - packages/pegel-core/src/pegel/backend.py
    - packages/pegel-core/src/pegel/pipeline/context.py (updated)
    - packages/pegel-core/pyproject.toml
    - packages/pegel-cli/pyproject.toml
    - packages/pegel-core/src/pegel/_version.py
    - pyproject.toml (rewritten as workspace root)
    - tests/unit/test_backend.py
  modified:
    - packages/pegel-cli/src/pegel/cli/app.py (version import)
    - packages/pegel-cli/src/pegel/cli/cmd_validate.py (_print_validation_report moved here)
    - packages/pegel-cli/src/pegel/cli/cmd_run.py (ctx.warnings display)
    - packages/pegel-core/src/pegel/pipeline/runner.py (removed typer/rich)
decisions:
  - "Used hatchling (not uv_build) as build backend: uv_build requires __init__.py at package root, incompatible with implicit namespace packages. hatchling's [tool.hatch.build.targets.wheel] packages config correctly handles the namespace case."
  - "runner.py presentation removal: drift warnings appended to ctx.warnings list; validate_pipeline stores report on ctx._validation_report for CLI layer to display. This keeps pegel-core presentation-free."
  - "Implicit namespace packages work with hatchling: packages/pegel-core/src/pegel/ and packages/pegel-cli/src/pegel/ share the pegel namespace without __init__.py at the top level."
metrics:
  duration_minutes: 45
  tasks_completed: 2
  tasks_total: 2
  files_created: 7
  files_modified: 4
  tests_added: 12
  tests_total: 308
  completed_date: "2026-03-01"
---

# Phase 05 Plan 01: uv Workspace Monorepo + StorageBackend Protocol Summary

uv workspace with pegel-core (library) and pegel-cli (CLI wrapper) using hatchling build backend for implicit namespace packages, plus StorageBackend Protocol with LocalBackend implementation wrapping all 6 existing I/O touchpoints.

## Tasks Completed

| # | Name | Commit | Key Files |
|---|------|--------|-----------|
| 1 | StorageBackend Protocol + LocalBackend + RunContext extension (TDD) | cf69ced | backend.py, context.py, test_backend.py |
| 2 | Restructure repository into uv workspace monorepo | 6ca48de | pyproject.toml, pegel-core/pyproject.toml, pegel-cli/pyproject.toml, runner.py |

## What Was Built

### StorageBackend Protocol (`packages/pegel-core/src/pegel/backend.py`)

A `typing.Protocol` decorated with `@runtime_checkable` that defines 9 I/O methods:

- `get_db_connection()` — returns active DuckDB connection (lazy, cached)
- `get_contract_dir(contract_name)` — returns contract directory path
- `get_contracts_dir()` — returns root contracts directory
- `write_run_log(entry: RunLogEntry)` — persists run log entry
- `save_fingerprint(contract_name, contract)` — persists fingerprint baseline
- `load_fingerprint_baseline(contract_name)` — loads stored fingerprints
- `save_recipe(contract_dir, recipe_code, meta)` — persists recipe atomically
- `load_cached_recipe(contract_dir, source_sig, contract_hash)` — loads cached recipe
- `close()` — closes connections and releases resources

`RunLogEntry` dataclass carries all 13 fields needed for a run log entry.

### LocalBackend (`packages/pegel-core/src/pegel/backend.py`)

Implements all `StorageBackend` methods by delegating to existing pipeline functions:
- Uses inline imports in each method to avoid circular imports
- Lazily creates a `ConnectionManager` on first `get_db_connection()` call
- Caches the single connection per instance (`_conn`)
- Context manager (`__enter__`/`__exit__`) closes connection on exit
- `close()` is idempotent (safe to call multiple times)
- `isinstance(LocalBackend(pegel_dir), StorageBackend)` returns `True` at runtime

### RunContext Extension (`packages/pegel-core/src/pegel/pipeline/context.py`)

Added `backend: Optional[object] = None` field. Typed as `object` (not `StorageBackend`) to prevent circular imports. Docstring notes the runtime type.

### uv Workspace Structure

```
packages/
  pegel-core/          # pegel-core package — library, no typer/rich
    pyproject.toml     # hatchling build backend, core deps only
    src/pegel/
      _version.py      # __version__ = "0.1.0"
      backend.py       # StorageBackend Protocol + LocalBackend
      config.py
      contracts/
      db/
      parsing/
      pipeline/
  pegel-cli/           # pegel package — CLI wrapper
    pyproject.toml     # depends on pegel-core + typer + rich
    src/pegel/
      cli/             # all CLI commands
pyproject.toml         # workspace root, no [project] table
```

### Presentation Layer Separation

`runner.py` no longer imports `typer` or `rich`:
- **Before**: `typer.echo(w, err=True)` for drift warnings inline in runner
- **After**: `ctx.warnings.extend(drift_warnings)` — CLI caller reads and displays
- `_print_validation_report` moved to `cmd_validate.py` (CLI layer)
- `validate_pipeline` stores report on `ctx._validation_report` for CLI to display

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] uv_build incompatible with implicit namespace packages**

- **Found during:** Task 2 — `uv sync --all-packages` failed with "Expected a Python module at: packages/pegel-cli/src/pegel/__init__.py"
- **Issue:** `uv_build` requires `__init__.py` at the package root level, making it incompatible with the implicit namespace package approach where both `pegel-core` and `pegel-cli` share the `pegel` namespace.
- **Fix:** Switched build backend from `uv_build` to `hatchling`. Configured via `[tool.hatch.build.targets.wheel] packages = ["src/pegel"]` in each package's pyproject.toml. Hatchling correctly builds namespace packages without requiring `__init__.py` at the top level.
- **Files modified:** `packages/pegel-core/pyproject.toml`, `packages/pegel-cli/pyproject.toml`
- **Commit:** 6ca48de

**Note:** The plan explicitly anticipated this as "Open Question 1 from RESEARCH.md" and directed using the fallback. The hatchling approach is cleaner than renaming `pegel-core`'s namespace to `pegel_core` (which would require changing all imports).

**2. [Rule 2 - Missing functionality] validate_pipeline report display**

- **Found during:** Task 2 — `_print_validation_report` removed from runner.py but `cmd_validate.py` still needed it
- **Issue:** The plan said to move `_print_validation_report` to `cmd_validate.py` but didn't specify how the report gets there. `validate_pipeline` needs to pass the report to the CLI.
- **Fix:** `validate_pipeline` stores the report on `ctx._validation_report` attribute before returning. `cmd_validate.py` reads it after the call to print the Rich table.
- **Files modified:** `packages/pegel-core/src/pegel/pipeline/runner.py`, `packages/pegel-cli/src/pegel/cli/cmd_validate.py`
- **Commit:** 6ca48de

## Success Criteria

- [x] Repository restructured into uv workspace with pegel-core (library) and pegel-cli (CLI wrapper)
- [x] StorageBackend Protocol defines complete I/O interface with @runtime_checkable
- [x] LocalBackend implements all Protocol methods, wrapping existing filesystem/DuckDB logic
- [x] LocalBackend is a context manager preserving DuckDB connection lifecycle
- [x] RunContext has optional backend field
- [x] pegel-core has zero dependency on typer or rich (presentation-free)
- [x] All existing tests pass with zero regression (308 passed, 1 skipped)
- [x] `pegel` CLI entry point works from pegel-cli package (`pegel --version` returns "pegel 0.1.0")

## Self-Check: PASSED

- [x] packages/pegel-core/src/pegel/backend.py exists
- [x] packages/pegel-core/pyproject.toml exists
- [x] packages/pegel-cli/pyproject.toml exists
- [x] pyproject.toml (workspace root) exists
- [x] tests/unit/test_backend.py exists
- [x] packages/pegel-core/src/pegel/_version.py exists
- [x] commit cf69ced exists (Task 1: StorageBackend Protocol + LocalBackend)
- [x] commit 6ca48de exists (Task 2: uv workspace restructure)
- [x] 308 tests passed, 1 skipped — zero regressions
