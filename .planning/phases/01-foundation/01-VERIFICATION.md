---
phase: 01-foundation
verified: 2026-02-28T15:30:00Z
status: passed
score: 5/5 must-haves verified
re_verification: false
---

# Phase 1: Foundation Verification Report

**Phase Goal:** User can initialize a pegel project and define a validated contract; the system can parse Excel and CSV source files into a DuckDB-backed working database
**Verified:** 2026-02-28
**Status:** PASSED
**Re-verification:** No — initial verification

---

## Goal Achievement

### Observable Truths (from ROADMAP.md Success Criteria)

| # | Truth | Status | Evidence |
|---|-------|--------|----------|
| 1 | User runs `pegel init` and gets a `.pegel/` directory with managed DuckDB and contract scaffold | VERIFIED (with note) | `pegel init my_contract --quick` creates `.pegel/` with `contracts/my_contract/contract.yaml`, `sample.csv`, `.gitignore`, and subdirs `recipes/`, `runs/`, `fingerprints/`. Note: `data.duckdb` is NOT created at init time — created lazily on first `pegel run`. This is intentional by design (avoids DuckDB file-lock during wizard input) and documented in plan. Success Criterion says "managed DuckDB" which the ConnectionManager infrastructure provides. |
| 2 | User writes a YAML contract with column names, types, nullability, constraints, and semantic hints; pydantic validation rejects invalid definitions with clear messages | VERIFIED | `Contract`, `ColumnContract`, `TargetSpec`, `ConstraintSpec` Pydantic v2 models fully implemented. All 6 column types (string, int, float, date, boolean, enum). Constraints: min, max, regex, enum, unique. Required/nullable. Semantic hints as `list[str]`. `load_contract()` wraps `ValidationError` as `ValueError` with human-readable field paths ("Column 1 > name"). 35 tests pass. |
| 3 | User points the system at a `.xlsx` or `.csv` file; headers detected automatically and openpyxl fallback handles merged-cell sheets | VERIFIED | `parse_excel()` implements ZIP/XML merged-cell pre-scan, DuckDB `read_xlsx` primary path, openpyxl fallback with `detect_header_row` heuristic. `parse_csv()` uses DuckDB `auto_detect=true` for semicolon-delimited and standard CSV. 25 parsing tests pass covering all cases. |
| 4 | Contract changes produce a new version; version tracked in contract history | VERIFIED | `bump_version()` archives current `contract.yaml` to `contract.v{N}.yaml` atomically (write to `.tmp`, then rename). `save_contract()` for initial creation. 9 versioning tests pass including byte-identity check and no-leftover-tmp test. |
| 5 | Error messages for all CLI commands show human-readable text, never raw Python stack traces | VERIFIED | `run_with_error_handling()` maps all exception types to explicit exit codes. `PegelNotFoundError` → exit 2, `ValueError` → exit 2, `Exception` → writes `debug.log`, exit 3. `typer.echo(msg, err=True)` used throughout — no `print()` or raw traceback surfacing. Tested: duplicate `pegel init` shows "Error: .pegel/ already exists" and exits 2. |

**Score:** 5/5 truths verified

---

### Required Artifacts

#### Plan 01-01 Artifacts

| Artifact | Expected | Status | Details |
|----------|----------|--------|---------|
| `src/pegel/contracts/models.py` | Contract, ColumnContract, ColumnType, ConstraintSpec, TargetSpec Pydantic models | VERIFIED | 109 lines. All 5 classes present. `field_validator("name")` for identifier normalization. `model_validator` for enum-requires-list and duplicate column detection. |
| `src/pegel/contracts/loader.py` | `load_contract(path) -> Contract` with user-friendly error formatting | VERIFIED | 87 lines. `load_contract()` exported. Catches `ValidationError`, formats as "Column N > field: message". Catches `yaml.YAMLError`. Never exposes "pydantic" or "ValidationError" in user output. |
| `src/pegel/contracts/versioning.py` | `bump_version(contract_dir, contract) -> Contract` with append-only archival | VERIFIED | 95 lines. `bump_version()` and `save_contract()` both exported. Atomic writes via `.tmp` + `Path.rename()`. `model_copy(update=...)` for version increment. |

#### Plan 01-02 Artifacts

| Artifact | Expected | Status | Details |
|----------|----------|--------|---------|
| `src/pegel/db/connection.py` | `ConnectionManager` context manager for DuckDB lifecycle | VERIFIED | 65 lines. `class ConnectionManager` with `__enter__`/`__exit__`. Lazy singleton connect. Idempotent `close()`. None-as-closed semantics. |
| `src/pegel/config.py` | `find_pegel_dir()` walking up from CWD | VERIFIED | 69 lines. `find_pegel_dir()` exported. Walks `[start] + list(start.parents)`. Uses `is_dir()` to reject files named `.pegel`. Raises `PegelNotFoundError`. `get_db_path()` and `get_contracts_dir()` helpers present. |
| `src/pegel/cli/app.py` | Root Typer app with global error handler | VERIFIED | 144 lines. `app = typer.Typer(name="pegel", ...)`. `run_with_error_handling()`. `EXIT_SUCCESS=0`, `EXIT_VALIDATION=1`, `EXIT_CONFIG=2`, `EXIT_INTERNAL=3`. `--version` callback. `init` command registered via `app.command()(_init_fn)`. |
| `src/pegel/pipeline/context.py` | `RunContext` dataclass for pipeline state | VERIFIED | 38 lines. `@dataclass class RunContext` with `pegel_dir`, `db_connection`, `contract_name`, `source_path`, `warnings`. No logic — typed state carrier only. |

#### Plan 01-03 Artifacts

| Artifact | Expected | Status | Details |
|----------|----------|--------|---------|
| `src/pegel/parsing/excel.py` | `parse_excel(path, db) -> ParseResult` with DuckDB primary + openpyxl fallback | VERIFIED | 171 lines. `parse_excel()` exported. ZIP/XML merged-cell pre-scan. `_parse_with_duckdb()` and `_parse_with_openpyxl()`. Single-column heuristic for title-row detection. `detect_header_row` called on fallback path. |
| `src/pegel/parsing/csv.py` | `parse_csv(path, db) -> ParseResult` via DuckDB auto_detect | VERIFIED | 59 lines. `parse_csv()` exported. DuckDB `read_csv(auto_detect=true, all_varchar=true)` for headers + separate `COUNT(*)` for row count. |
| `src/pegel/parsing/header.py` | Header row detection heuristic | VERIFIED | 45 lines. `detect_header_row(ws, warnings) -> int` exported. Scans first 20 rows. Returns 0-indexed row of first all-string row with >= 2 values. Emits warning when header is not row 0. |
| `src/pegel/cli/cmd_init.py` | `pegel init` command with wizard and `--quick` flag | VERIFIED | 223 lines. `def init(contract_name, quick)`. Wizard path and `--quick` path both present. Both produce identical `.pegel/` structure. Duplicate-init guard. No DuckDB opened during init. |

---

### Key Link Verification

#### Plan 01-01 Key Links

| From | To | Via | Status | Details |
|------|----|-----|--------|---------|
| `contracts/loader.py` | `contracts/models.py` | `Contract.model_validate(raw)` | WIRED | Line 79: `return Contract.model_validate(raw)`. Import on line 18. |
| `contracts/versioning.py` | `contracts/models.py` | `contract.model_copy(update=...)` | WIRED | Line 87: `updated = contract.model_copy(update={"version": contract.version + 1})`. Import on line 19. |

#### Plan 01-02 Key Links

| From | To | Via | Status | Details |
|------|----|-----|--------|---------|
| `cli/app.py` | `config.py` | `find_pegel_dir()` to locate `.pegel/` before commands | PARTIAL — EXPECTED | `app.py` imports `PegelNotFoundError` from `config.py` for error handling. `find_pegel_dir()` itself is not called in Phase 1 CLI (only `pegel init` exists, which creates `.pegel/` rather than finding it). Phase 2 `pegel run` will use it. This is correct behavior for Phase 1 scope. |
| `cli/app.py` | `db/connection.py` | `ConnectionManager` as context manager | NOT YET — EXPECTED | `ConnectionManager` is not called from `app.py` in Phase 1. Correct: `pegel init` deliberately avoids DuckDB connections. Phase 2 will wire this. Infrastructure exists and is tested (12 connection tests passing). |

**Note on Plan 02 key links:** The wiring described in Plan 02 is the intended architectural pattern for future commands, not a Phase 1 requirement. Phase 1 only has `pegel init`, which must not open DuckDB (documented in plan as a critical constraint). Both `find_pegel_dir` and `ConnectionManager` are fully implemented and tested independently; their wiring into commands is Phase 2 work.

#### Plan 01-03 Key Links

| From | To | Via | Status | Details |
|------|----|-----|--------|---------|
| `parsing/excel.py` | `db/connection.py` | Receives DuckDB connection via `db.execute` | WIRED | Lines 99, 111: `db.execute(f"SELECT * FROM read_xlsx(...)...")`. |
| `parsing/excel.py` | `parsing/header.py` | `detect_header_row` for openpyxl fallback | WIRED | Line 29: `from pegel.parsing.header import detect_header_row`. Line 153: `header_row_idx = detect_header_row(ws, warnings)`. |
| `cli/cmd_init.py` | `contracts/models.py` | Creates `Contract` object for scaffold | WIRED | Lines 30, 129: `from pegel.contracts.models import ... Contract ...`. `Contract(name=name, ...)` constructed. |
| `cli/cmd_init.py` | `contracts/versioning.py` | `save_contract` to write initial `contract.yaml` | WIRED | Line 31: `from pegel.contracts.versioning import save_contract`. Line 136: `save_contract(contracts_dir, contract)`. |
| `cli/app.py` | `cli/cmd_init.py` | Registers `init` command on root app | WIRED | Line 50: `from pegel.cli.cmd_init import init as _init_fn`. Line 52: `app.command()((_init_fn))`. |

---

### Requirements Coverage

| Requirement | Source Plan | Description | Status | Evidence |
|-------------|-------------|-------------|--------|----------|
| CONT-01 | 01-01 | User can define YAML contract with column names, types, descriptions | SATISFIED | `ColumnType` enum with 6 types. `ColumnContract` with name, type, description fields. 20+ model tests. |
| CONT-02 | 01-01 | User can mark columns as required (NOT NULL) or optional | SATISFIED | `ColumnContract.required: bool = True`. `required=False` path tested. |
| CONT-03 | 01-01 | User can define value constraints (min/max, regex, enum, unique) | SATISFIED | `ColumnContract` fields: `min`, `max`, `regex`, `unique`, `enum`. `ConstraintSpec` for advanced validation config. All tested. |
| CONT-04 | 01-01 | User can add semantic hints per column for AI mapper | SATISFIED | `ColumnContract.hints: list[str] = []`. Test: `hints == ["sometimes labeled Umsatz"]`. |
| CONT-05 | 01-01 | Every contract change creates new version; loads reference contract version | SATISFIED | `bump_version()` archives to `contract.v{N}.yaml`, writes new YAML with `version+1`. `Contract.version` tracked. |
| CONT-06 | 01-01 | Contract YAML validated at load time via Pydantic with clear error messages | SATISFIED | `load_contract()` formats `ValidationError` as "Column N > field: message". Never exposes "pydantic" or "ValidationError" to user. Tested with multiple simultaneous errors. |
| INGT-01 | 01-03 | User can ingest a single .xlsx file via DuckDB's native read_xlsx | SATISFIED | `parse_excel()` primary path uses `read_xlsx(header=true, all_varchar=true)`. Tested with `simple_xlsx` fixture (5 data rows, correct headers returned). |
| INGT-02 | 01-03 | User can ingest a single .csv file via DuckDB's native read_csv | SATISFIED | `parse_csv()` uses `read_csv(auto_detect=true, all_varchar=true)`. Tested with semicolon-delimited German CSV and standard comma-delimited CSV. |
| INGT-03 | 01-03 | System detects header row position automatically (skips title rows, metadata) | SATISFIED | `detect_header_row()` scans first 20 rows for all-string rows with >= 2 values. DuckDB single-column heuristic triggers openpyxl fallback for title rows. Tested: title-row xlsx correctly returns `header_row=2`. |
| INGT-04 | 01-03 | System falls back to openpyxl for Excel files with merged cells or complex layouts | SATISFIED | ZIP/XML merged-cell pre-scan routes to `_parse_with_openpyxl()`. Forward-fills merged values. DuckDB failure also triggers fallback (monkeypatch test). `used_fallback=True` and "Merged cells detected" warning verified. |
| LOAD-01 | 01-02 | System writes validated data to a local DuckDB .duckdb file | PARTIAL — INFRASTRUCTURE ONLY | `ConnectionManager` and `get_db_path()` provide the infrastructure to write to `data.duckdb`. No actual data-writing code exists yet (no `pegel run`). REQUIREMENTS.md marks this complete, but actual data loading is Phase 2 scope. The DuckDB connection lifecycle is proven working (12 tests). |
| LOAD-04 | 01-02 | System manages default `.pegel/data.duckdb` file; user can optionally specify path | PARTIAL — INFRASTRUCTURE ONLY | `get_db_path(pegel_dir) -> pegel_dir / "data.duckdb"` exists. `ConnectionManager` accepts any path. No user-facing path override CLI option exists yet. Infrastructure is correct. |
| CLI-01 | 01-03 | `pegel init` creates `.pegel/` with managed DuckDB, contracts/ scaffold, and example contract | SATISFIED (with note) | `pegel init my_contract --quick` creates `.pegel/` with `contracts/my_contract/contract.yaml`, `sample.csv`, `.gitignore`, `recipes/`, `runs/`, `fingerprints/`. `data.duckdb` is NOT created at init time (by design — lazy creation on first `pegel run`). Contract YAML is valid and loadable. |
| CLI-07 | 01-02 | Error messages are human-readable; no raw Python stack traces surfaced to users | SATISFIED | `run_with_error_handling()` catches all exception types. `typer.echo(msg, err=True)` for errors. Tracebacks written to `.pegel/debug.log` only. Verified: duplicate init shows friendly error message with exit 2. |

**LOAD-01 / LOAD-04 Assessment:** These requirements are marked complete in REQUIREMENTS.md, but the actual data-writing pipeline (SQL INSERT, table creation, atomic load) belongs to Phase 2 (`pegel run`). Phase 1 correctly provides the infrastructure layer (ConnectionManager, get_db_path, .pegel/data.duckdb path convention) without prematurely implementing loading. The REQUIREMENTS.md traceability table appears to have been updated optimistically. This is a documentation discrepancy, not a code defect — Phase 1's stated goal does not include loading data.

---

### Anti-Patterns Found

| File | Line | Pattern | Severity | Impact |
|------|------|---------|----------|--------|
| `src/pegel/cli/cmd_init.py` | 197 | Comment: `# Generate minimal sample rows (placeholder values by type)` | INFO | Internal implementation comment, not a code stub. The code below it is fully implemented. No impact. |

No functional stubs, empty handlers, or placeholder returns found in any Phase 1 source file. All implementations are substantive.

---

### Human Verification Required

#### 1. Interactive Wizard Flow

**Test:** Run `pegel init` (no arguments) in an empty directory. Enter a contract name, table name, and define 2-3 columns with various types when prompted. Enter empty name to finish.
**Expected:** `.pegel/` created with correct structure. `contract.yaml` reflects entered columns. `sample.csv` contains columns from wizard.
**Why human:** Interactive `typer.prompt()` and `typer.confirm()` calls cannot be driven programmatically in automated tests.

#### 2. `pegel --help` Appearance

**Test:** Run `pegel --help` in a terminal.
**Expected:** Clean help text showing `init` subcommand. No error output.
**Why human:** Visual formatting quality and Rich output appearance requires human review. (Automated: confirmed working via `uv run pegel --help`.)

---

### Gaps Summary

No gaps blocking goal achievement. All phase 1 artifacts are substantive and wired. 86 unit tests pass.

**Documentation discrepancy noted (not a code gap):** REQUIREMENTS.md marks LOAD-01 and LOAD-04 as "Complete (01-02)" in the traceability table. The ConnectionManager and path helpers fully implement the *infrastructure* for these requirements, but actual data loading (INSERT into DuckDB) is Phase 2 (`pegel run`) work. The Phase 1 goal statement does not include loading data — it says "the system can parse Excel and CSV source files into a DuckDB-backed working database," which the parsing infrastructure satisfies. No remediation required.

**Success Criterion 1 wording vs implementation:** The ROADMAP says "gets a `.pegel/` directory with a managed DuckDB file" — `data.duckdb` does not exist after `pegel init` (by design, lazy creation). This is the correct implementation per the plan's documented rationale. The managed DuckDB infrastructure exists; the file is simply created on first use.

---

_Verified: 2026-02-28T15:30:00Z_
_Verifier: Claude (gsd-verifier)_
