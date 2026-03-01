---
phase: 03-ai-sandbox
plan: "03"
subsystem: pipeline-runner
tags: [ai-generation, sandbox, retry, pyarrow, rich]
dependency_graph:
  requires: [03-01, 03-02]
  provides: [integrated-ai-pipeline, retry-loop, sandbox-execution]
  affects: [run_pipeline, validate_pipeline]
tech_stack:
  added: [pyarrow ingestion via DuckDB arrow registration]
  patterns:
    - AI generation with fallback to stub on missing API key
    - Retry loop with error context forwarding to Claude
    - pyarrow.Table ingestion via db.register + CREATE TABLE AS SELECT
    - Rich spinner for user-visible status during generation/retry
key_files:
  created: []
  modified:
    - src/pegel/pipeline/runner.py
    - src/pegel/pipeline/ai_recipe.py
    - tests/unit/test_pipeline.py
decisions:
  - "generate_ai_recipe extended with error_message and previous_code kwargs for retry context"
  - "pyarrow.Table ingested via db.register('arrow_table', arrow_table) then CREATE TABLE AS SELECT — avoids Arrow C Data Interface overhead"
  - "Retry triggers on BOTH RuntimeError from sandbox AND any validation failure (fail_count > 0) when API key is set"
  - "Non-recoverable sandbox errors (TimeoutError, MemoryError, ImportError, PermissionError) skip retry and save recipe_failed.py immediately"
  - "Failed recipe saved as recipe_failed.py (not overwriting recipe.py) so user can inspect last attempt"
  - "Rich Status spinner passed through to _execute_with_retry for contextual updates"
metrics:
  duration_seconds: 367
  completed_date: "2026-03-01"
  tasks_completed: 2
  files_modified: 3
---

# Phase 3 Plan 3: Pipeline Integration (AI + Sandbox + Retry) Summary

**One-liner:** AI recipe generation wired into pipeline runner with sandboxed execution, pyarrow.Table data transfer, and transparent 3-attempt retry loop forwarding error context to Claude.

## What Was Built

### runner.py — Full AI + Sandbox + Retry Pipeline

`_get_or_create_recipe` now checks `ANTHROPIC_API_KEY`:
- **Set:** calls `compute_column_stats` then `generate_ai_recipe`, saves with `recipe_source="ai"` and `column_mapping` in `recipe_meta.json`
- **Not set:** falls back to `generate_stub_recipe` with `recipe_source="stub"`
- **Cache hit:** returns cached recipe code directly for sandbox re-execution

`_execute_with_retry` helper (new):
1. Runs recipe via `run_in_sandbox` — returns `pyarrow.Table`
2. Ingests arrow table into warehouse DuckDB via `db.register` + `CREATE OR REPLACE TABLE _pegel_staging AS SELECT * FROM arrow_table`
3. Runs `validate()` on `_pegel_staging`
4. On success: returns `(recipe_source, report)`
5. On failure (sandbox RuntimeError OR all-rows validation fail): if API key set and attempts remain, calls `generate_ai_recipe` with `error_message` + `previous_code`, saves as `ai-retry-{n}`, retries
6. After 3 failures: saves `recipe_failed.py` for inspection, raises `RuntimeError("All 3 recipe generation attempts failed. ...")`

Rich spinner provides: "Generating recipe...", "Executing recipe in sandbox...", "Validating output against contract...", "Retrying (attempt N/3)...", "Generating retry recipe..."

### ai_recipe.py — Extended with Retry Context

`generate_ai_recipe` now accepts `error_message` and `previous_code` kwargs. When provided, the user message includes a "Previous Attempt Failed" section with the error text and previous code so Claude can fix the specific issue.

`_build_user_message` accepts the same kwargs and conditionally appends the retry context block.

### tests/unit/test_pipeline.py — 10 New Test Cases

- `TestAIRecipeGeneration` (4 tests): API key → AI called, recipe_source="ai", column_mapping in meta, no API key → stub, generate_ai_recipe not called
- `TestRetryOnSandboxFailure` (4 tests): RuntimeError triggers retry, error_message forwarded, recipe_source="ai-retry-1", 3 failures → recipe_failed.py saved + RuntimeError
- `TestRetryOnValidationFailure` (2 tests): all-null column triggers retry, validation error summary forwarded to AI

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 2 - Missing Feature] generate_ai_recipe lacked retry parameters**

- **Found during:** Task 2 implementation
- **Issue:** The `generate_ai_recipe` signature in `ai_recipe.py` had no `error_message` or `previous_code` parameters, but the plan required forwarding error context on retry
- **Fix:** Added `error_message: str | None = None` and `previous_code: str | None = None` kwargs to `generate_ai_recipe` and `_build_user_message`. When both are provided, a "Previous Attempt Failed" section is appended to the user message.
- **Files modified:** `src/pegel/pipeline/ai_recipe.py`
- **Commit:** 8f4f5f2

None — plan executed exactly as written (with one missing feature added to ai_recipe.py).

## Self-Check: PASSED

| Check | Result |
|-------|--------|
| `src/pegel/pipeline/runner.py` exists | FOUND |
| `src/pegel/pipeline/ai_recipe.py` exists | FOUND |
| `tests/unit/test_pipeline.py` exists | FOUND |
| Commit 5818aee (RED tests) | FOUND |
| Commit 8f4f5f2 (GREEN impl) | FOUND |
| `generate_ai_recipe` in runner.py | 5 occurrences |
| `run_in_sandbox` in runner.py | 3 occurrences |
| `recipe_failed` in runner.py | 3 occurrences |
| `ai-retry` in runner.py | 1 occurrence |
| Full test suite | 246 passed, 1 skipped |
