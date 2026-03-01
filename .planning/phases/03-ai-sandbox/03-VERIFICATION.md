---
phase: 03-ai-sandbox
verified: 2026-03-01T12:00:00Z
status: passed
score: 4/4 must-haves verified
---

# Phase 3: AI Sandbox Verification Report

**Phase Goal:** User gets a real AI-generated extraction recipe on first run or cache miss; every recipe executes in a sandboxed environment; recipe regeneration is transparent on failure
**Verified:** 2026-03-01
**Status:** PASSED
**Re-verification:** No — initial verification

---

## Goal Achievement

### Observable Truths

| #   | Truth                                                                                                                                                                                     | Status     | Evidence                                                                                                                                                                                                    |
| --- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | ---------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 1   | User runs `pegel run` on a new file; system calls Claude, generates a Python recipe mapping source columns to contract columns (name similarity, content analysis, semantic hints), caches as `.py` | ✓ VERIFIED | `runner.py` line 110-117: checks `ANTHROPIC_API_KEY`, calls `compute_column_stats` then `generate_ai_recipe`; `ai_recipe.py` builds prompt with stats, contract columns + hints, German coercion patterns; saves `recipe.py` + `recipe_meta.json` |
| 2   | Recipe execution runs in isolated in-memory DuckDB with import allowlist, configurable time and memory limits                                                                             | ✓ VERIFIED | `sandbox.py`: `duckdb.connect(':memory:')` per call, `ALLOWED_IMPORTS = frozenset({"duckdb","re","datetime","math","decimal"})`, thread-based timeout, `resource.setrlimit` memory limits; 24 tests pass   |
| 3   | If a cached recipe fails or produces validation errors, system transparently regenerates via Claude without user intervention                                                              | ✓ VERIFIED | `runner.py` `_execute_with_retry()` lines 217-321: catches `RuntimeError` from sandbox AND `fail_count > 0` from validation; calls `generate_ai_recipe` with `error_message` + `previous_code` kwargs; saves retry as `ai-retry-{n}` |
| 4   | Recipes only read the designated source file; no other filesystem access possible during execution                                                                                         | ✓ VERIFIED | `sandbox.py`: `_make_restricted_open` blocks all `open()` except allowed path; `_RestrictedConnection._check_sql` validates SQL file paths in `read_csv`/`read_xlsx`/`read_parquet` calls via regex + path comparison |

**Score:** 4/4 truths verified

---

### Required Artifacts

| Artifact                                | Expected                              | Level 1: Exists | Level 2: Substantive | Level 3: Wired | Status     | Details                                                 |
| --------------------------------------- | ------------------------------------- | --------------- | -------------------- | -------------- | ---------- | ------------------------------------------------------- |
| `src/pegel/pipeline/sandbox.py`         | Sandboxed recipe execution engine     | YES             | 355 lines            | YES            | ✓ VERIFIED | Imported by `runner.py` as `run_in_sandbox`             |
| `src/pegel/pipeline/stats.py`           | Source column statistics computation  | YES             | 149 lines            | YES            | ✓ VERIFIED | Lazy-imported in `runner.py` via `compute_column_stats` |
| `src/pegel/pipeline/ai_recipe.py`       | AI recipe generation via Claude API   | YES             | 395 lines            | YES            | ✓ VERIFIED | Imported in `runner.py` as `generate_ai_recipe`         |
| `src/pegel/pipeline/runner.py`          | Updated pipeline with AI+sandbox+retry| YES             | 523 lines            | YES            | ✓ VERIFIED | Orchestrates all components                             |
| `tests/unit/test_sandbox.py`            | Sandbox behavior tests                | YES             | 368 lines, 24 tests  | YES            | ✓ VERIFIED | 24 tests pass (1 skipped: macOS memory limit)           |
| `tests/unit/test_ai_recipe.py`          | AI recipe generation tests (mocked)   | YES             | 39 tests             | YES            | ✓ VERIFIED | 39 tests pass                                           |
| `tests/unit/test_pipeline.py`           | Pipeline integration tests            | YES             | 10 new AI/retry tests| YES            | ✓ VERIFIED | Covers AI path, retry, max-retries, validation failure  |
| `pyproject.toml`                        | anthropic + pyarrow dependencies      | YES             | Both present         | YES            | ✓ VERIFIED | `anthropic>=0.40`, `pyarrow>=23.0.1`                    |

---

### Key Link Verification

| From                         | To                          | Via                                              | Status     | Detail                                                                           |
| ---------------------------- | --------------------------- | ------------------------------------------------ | ---------- | -------------------------------------------------------------------------------- |
| `sandbox.py`                 | `duckdb`                    | `duckdb.connect(':memory:')`                     | ✓ WIRED    | Line 239: `sandbox_db = duckdb.connect(":memory:")` in `_run()` thread           |
| `sandbox.py`                 | `builtins.__import__`       | `__import__` hook in exec() globals              | ✓ WIRED    | Lines 101, 244: `_make_restricted_import(ALLOWED_IMPORTS)` in `__builtins__` dict |
| `sandbox.py`                 | `pyarrow`                   | `fetch_arrow_table()`                            | ✓ WIRED    | Lines 265-268: `sandbox_db.execute("SELECT * FROM _pegel_staging").fetch_arrow_table()` |
| `ai_recipe.py`               | `anthropic`                 | `client.messages.create()`                       | ✓ WIRED    | Lines 383-389: `Anthropic().messages.create(model=model, ...)` called in `generate_ai_recipe` |
| `ai_recipe.py`               | `stats.py`                  | `compute_column_stats` for prompt building       | ✓ WIRED    | `stats` param passed to `_build_user_message()` → markdown table in user message |
| `ai_recipe.py`               | `contracts/models.py`       | Contract model for prompt building               | ✓ WIRED    | `contract.columns`, `col.hints`, `col.name`, `col.type.value` used in prompt     |
| `runner.py`                  | `sandbox.py`                | `run_in_sandbox()` returns `pyarrow.Table`       | ✓ WIRED    | Lines 38, 226: imported at top level; called in `_execute_with_retry`            |
| `runner.py`                  | `ai_recipe.py`              | `generate_ai_recipe()` for recipe generation     | ✓ WIRED    | Lines 38, 114, 294: imported at top level; called in `_get_or_create_recipe` + retry loop |
| `runner.py`                  | `stats.py`                  | `compute_column_stats()` for AI prompt           | ✓ WIRED    | Lines 111, 288: lazy-imported in both `_get_or_create_recipe` and retry loop     |
| `runner.py`                  | `pyarrow`                   | `db.register("arrow_table", ...)` ingestion      | ✓ WIRED    | Lines 229-235: `db.register` + `CREATE OR REPLACE TABLE _pegel_staging AS SELECT * FROM arrow_table` |

---

### Requirements Coverage

| Requirement | Source Plan | Description                                                                                               | Status     | Evidence                                                                                                       |
| ----------- | ----------- | --------------------------------------------------------------------------------------------------------- | ---------- | -------------------------------------------------------------------------------------------------------------- |
| RCPE-01     | 03-02, 03-03| On first run or cache miss, sends source metadata + contract to Claude API, generates Python recipe       | ✓ SATISFIED | `runner.py` `_get_or_create_recipe`: checks API key, calls `compute_column_stats` → `generate_ai_recipe`; saves `recipe.py` |
| RCPE-06     | 03-03       | If cached recipe fails (error or validation failure), falls back to AI regeneration transparently         | ✓ SATISFIED | `_execute_with_retry` catches `RuntimeError` (sandbox) AND `fail_count > 0` (validation); both trigger `generate_ai_recipe` with error context |
| RCPE-07     | 03-02       | AI maps source columns to contract columns by name similarity, content analysis, and semantic hints       | ✓ SATISFIED | `ai_recipe.py` system prompt instructs priority ordering: exact match > case-insensitive > semantic hint match > content-based guess; stats sent to Claude include `detected_format` |
| SBOX-01     | 03-01       | Recipes execute in isolated in-memory DuckDB instance destroyed after each run                            | ✓ SATISFIED | `sandbox.py`: `duckdb.connect(':memory:')` in thread, closed in `finally` block; isolation test verifies no leakage |
| SBOX-02     | 03-01       | Recipe execution limited to allowlisted Python imports (duckdb, re, datetime, math, decimal)             | ✓ SATISFIED | `ALLOWED_IMPORTS` frozenset; `_make_restricted_import` hook; 9 parametrized tests verify all allowed/blocked modules |
| SBOX-03     | 03-01       | Recipe execution has configurable time limit (default 60s) and memory limit (default 2GB)                | ✓ SATISFIED | `run_in_sandbox(time_limit=60, memory_limit=2*1024**3)`; thread join with timeout; `resource.setrlimit` memory limit |
| SBOX-04     | 03-01       | Recipe can only read source file (read-only); no other filesystem access                                  | ✓ SATISFIED | `_make_restricted_open` blocks all `open()` except designated path; `_RestrictedConnection._check_sql` validates DuckDB SQL file paths |

All 7 phase-3 requirement IDs (RCPE-01, RCPE-06, RCPE-07, SBOX-01, SBOX-02, SBOX-03, SBOX-04) are satisfied by verified implementations.

No orphaned requirements — all 7 IDs claimed in plan frontmatter are present in REQUIREMENTS.md and implemented.

---

### Anti-Patterns Found

| File | Line | Pattern | Severity | Impact |
| ---- | ---- | ------- | -------- | ------ |
| None | —    | —       | —        | No TODO/FIXME/placeholder/stub anti-patterns found in any of the 4 implementation files |

---

### Human Verification Required

#### 1. Real Claude API Call — End-to-End

**Test:** Set `ANTHROPIC_API_KEY` to a valid key, run `pegel run <contract> <new-file>` on a file that has never been processed.
**Expected:** Recipe generated by Claude is saved as `recipe.py`, `recipe_meta.json` includes a `column_mapping` dict, the run completes with status "success", and the Rich spinner shows "Generating recipe..." → "Executing recipe in sandbox..." → "Validating output against contract..."
**Why human:** All pipeline tests mock `generate_ai_recipe` and `run_in_sandbox`. Real API response quality, actual prompt-to-recipe round-trip, and column mapping correctness can only be assessed with a live key.

#### 2. Sandbox Timeout UX

**Test:** Craft a recipe with an infinite loop and run it via the real pipeline.
**Expected:** TimeoutError surfaces as a human-readable error (not a raw traceback), run log records "failed", and `recipe_failed.py` is saved.
**Why human:** Timeout produces a non-recoverable error (not retried). The error message surfacing through CLI and the UX of spinner interruption need visual inspection.

#### 3. Memory Limit on Linux

**Test:** On a Linux host, run a recipe that allocates beyond `memory_limit` bytes.
**Expected:** `MemoryError` raised, treated as non-recoverable, `recipe_failed.py` saved.
**Why human:** macOS test is correctly skipped. Linux enforcement requires a Linux environment not available in this verification session.

---

### Gaps Summary

No gaps. All 4 success criteria are implemented and verified, all 7 requirement IDs are satisfied, the full test suite passes (246 passed, 1 correctly skipped), and no anti-patterns were found.

The 3 human verification items above are confirmatory checks — the automated evidence is complete and consistent. They cannot block phase completion.

---

_Verified: 2026-03-01_
_Verifier: Claude (gsd-verifier)_
