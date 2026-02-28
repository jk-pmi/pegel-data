---
phase: 02-pipeline
plan: "01"
subsystem: pipeline/coercion
tags: [tdd, duckdb, coercion, recipe-engine, caching, german-locale]
dependency_graph:
  requires: [01-01-contract-engine]
  provides: [coerce-expression, source-signature, contract-hash, recipe-cache, stub-recipe]
  affects: [02-02-pegel-run, 02-03-validation, phase-03-ai-recipe]
tech_stack:
  added: []
  patterns: [tdd-red-green, atomic-write-tmp-rename, importlib-dynamic-load]
key_files:
  created:
    - src/pegel/pipeline/coerce.py
    - src/pegel/pipeline/recipe.py
    - tests/unit/test_coerce.py
    - tests/unit/test_recipe.py
  modified:
    - tests/conftest.py
decisions:
  - "German CSV files use semicolons as delimiter (comma is decimal separator) — auto_detect=true in read_csv handles this automatically"
  - "Generated stub recipe embeds coercion SQL as a Python string literal (_COL_EXPRS) rather than generating SQL fragments as Python expressions"
  - "Stub recipe is self-contained: inlines coercion logic from coerce.py, no pegel imports"
  - "Cache composite key = source_signature (16-char SHA-256 hex) + contract_hash (12-char SHA-256 hex)"
  - "Row count bucketed to 100s for signature stability across minor row fluctuations"
metrics:
  duration: "~4 min"
  completed_date: "2026-02-28"
  tasks_completed: 3
  files_created: 4
  files_modified: 1
---

# Phase 02 Plan 01: Coercion Layer and Recipe Engine Summary

German locale coercion SQL expression builders + deterministic source signatures + file-based recipe cache with atomic writes and importlib-loaded self-contained stub recipes.

## What Was Built

### coerce.py — German Locale Coercion
Single public function `coerce_expression(column_name, column_type) -> str` that returns DuckDB SQL expressions for coercing VARCHAR columns from German locale format:

- **float**: Removes period thousand separator, replaces comma decimal with dot, casts to DOUBLE via `TRY_CAST` + `regexp_replace`
- **int**: Removes period thousand separator, casts to BIGINT
- **date**: Parses `dd.mm.yyyy` via `try_strptime(..., '%d.%m.%Y')::DATE`
- **boolean**: `CASE LOWER()` with 8 variants: `ja/nein/yes/no/true/false/1/0`
- **string/enum**: Identity passthrough (double-quoted column name)

Column names are SQL-safe: embedded double-quotes escaped as `""`.

### recipe.py — Signature + Cache + Stub Engine

**Signature functions:**
- `compute_source_signature(headers, row_count) -> str`: 16-char SHA-256 hex, sorts headers (order-independent), buckets row count to 100s
- `compute_contract_hash(contract) -> str`: 12-char SHA-256 hex over version + column name/type/required structure

**Cache functions:**
- `save_recipe(contract_dir, recipe_code, meta)`: Atomic write via `.tmp` + `os.replace()` for both `recipe.py` and `recipe_meta.json`
- `load_cached_recipe(contract_dir, source_sig, contract_hash) -> module | None`: Validates composite key from JSON, loads module via `importlib.util.spec_from_file_location`

**Stub generation:**
- `generate_stub_recipe(contract) -> str`: Generates valid, self-contained Python with `preflight()` and `extract()` functions
- `preflight(source_path, db)`: Reads headers via `read_csv(..., auto_detect=true) LIMIT 0`, checks required columns, returns `{"ok": True, "headers": [...]}`
- `extract(source_path, db, contract)`: `CREATE OR REPLACE TABLE _pegel_staging AS SELECT {coerced_exprs} FROM read_csv(...)`
- Coercion SQL is embedded as a string literal (`_COL_EXPRS`) — no Python expression generation

## Test Coverage

- **test_coerce.py**: 20 tests — SQL string output for all 6 types, DuckDB integration tests (German `1.000,50` -> `1000.5`, `15.03.2024` -> `date(2024,3,15)`, `Ja` -> `True`), NULL passthrough for all types
- **test_recipe.py**: 23 tests — signature determinism/order-independence/bucket sensitivity, contract hash sensitivity, stub validity (compile, no pegel imports, column names present), save atomic write, load miss/hit, full round-trip integration test with coerced value verification

## Deviations from Plan

### Auto-fixed Issues

**1. [Rule 1 - Bug] Generated stub recipe produced invalid Python syntax**
- **Found during:** Task 3 GREEN phase (test_stub_recipe_is_valid_python failed with SyntaxError)
- **Issue:** Initial code generation embedded SQL expressions as multi-line Python tuple `col_exprs = (... expr AS col ...)` which is invalid Python (SQL fragments are not valid Python expressions)
- **Fix:** Changed to embed the full SQL column expression list as a Python string literal `_COL_EXPRS = repr(col_exprs_sql)` that gets concatenated into the SQL query at runtime
- **Files modified:** `src/pegel/pipeline/recipe.py`
- **Commit:** 6b66036

**2. [Rule 1 - Bug] Test CSV with German numbers was misdetected by DuckDB**
- **Found during:** Task 3 integration test (preflight returned `{"ok": False}` for correct headers)
- **Issue:** Test CSV used comma as both column delimiter and decimal separator (`Nord,1.000,50,...` gives 5 columns from a 4-column header)
- **Fix:** Changed test CSV to use semicolon delimiter (German CSV standard). Updated `read_csv` calls to use `auto_detect=true` so DuckDB auto-detects the semicolon delimiter
- **Files modified:** `tests/unit/test_recipe.py`, `src/pegel/pipeline/recipe.py`
- **Commit:** 6b66036

## Self-Check: PASSED

- FOUND: `src/pegel/pipeline/coerce.py`
- FOUND: `src/pegel/pipeline/recipe.py`
- FOUND: `tests/unit/test_coerce.py`
- FOUND: `tests/unit/test_recipe.py`
- All 5 task commits verified in git log
- Full test suite: 129 passed, 0 failed
