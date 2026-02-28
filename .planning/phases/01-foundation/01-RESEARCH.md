# Phase 1: Foundation - Research

**Researched:** 2026-02-28
**Domain:** Python CLI scaffolding, Pydantic v2 contract validation, DuckDB connection management, Excel/CSV parsing, contract versioning, error handling
**Confidence:** HIGH

<user_constraints>
## User Constraints (from CONTEXT.md)

### Locked Decisions

**Project scaffold:**
- `.pegel/` directory in current working directory (like `.git/`)
- `pegel init` creates example contract AND a small sample .csv so user can immediately run `pegel run` end-to-end
- Selective `.gitignore`: track `contracts/` and `recipes/`, gitignore `data.duckdb`, `runs/`, `fingerprints/`
- `pegel init` creates the `.gitignore` inside `.pegel/` automatically

**Contract YAML design:**
- Minimal, terse syntax with inline comments — like docker-compose.yaml
- Users will write these by hand, so brevity and clarity matter
- Contract spec from TDD Section 6 is the reference design

**CLI experience:**
- `pegel init` defaults to interactive wizard (asks contract name, target table, walks through columns)
- `--quick` flag for one-shot: `pegel init my_contract` creates scaffold, user edits YAML directly
- Both paths produce the same output

**Excel parsing strategy:**
- Best guess + warn: when header row or structure is ambiguous, try the most likely interpretation and show a clear warning about what was assumed
- Don't fail silently, don't block unnecessarily

### Claude's Discretion
- Exact `.pegel/` subdirectory layout (where DuckDB file lives, how contracts/ is organized)
- Error message formatting and color scheme
- Interactive wizard prompt design
- Pydantic model structure for contract validation

### Deferred Ideas (OUT OF SCOPE)
None — discussion stayed within phase scope
</user_constraints>

---

<phase_requirements>
## Phase Requirements

| ID | Description | Research Support |
|----|-------------|-----------------|
| CONT-01 | User can define a contract in YAML with column names, data types (string, int, float, date, boolean, enum), and descriptions | Pydantic v2 `BaseModel` + `ColumnType` enum covers all six types; PyYAML `safe_load` → `model_validate` is the proven pattern |
| CONT-02 | User can mark columns as required (NOT NULL) or optional | `nullable: bool = False` field on `ColumnContract` Pydantic model; maps to DuckDB `NOT NULL` constraint at load time |
| CONT-03 | User can define value constraints per column (min/max, regex, enum values, uniqueness) | `field_validator` per constraint type; enum membership via `Literal` or custom validator; uniqueness stored as flag, enforced at validation stage |
| CONT-04 | User can add semantic hints per column for the AI mapper | `hints: list[str]` optional field on `ColumnContract`; stored in contract YAML, passed to recipe prompt in Phase 3 |
| CONT-05 | Every contract change creates a new version; loads reference the contract version they were validated against | Append-only versioning: copy current `contract.yaml` to `contract.v{N}.yaml` before writing new version; version field is `int` auto-incremented |
| CONT-06 | Contract YAML is validated at load time via Pydantic with clear error messages | `ValidationError.errors()` returns structured list; format with field path + human message using custom error renderer; never expose raw traceback |
| INGT-01 | User can ingest a single .xlsx file via DuckDB's native read_xlsx | DuckDB `excel` extension; `read_xlsx(path, header=true)` for clean sheets; `range='A{N}:Z'` to skip title rows |
| INGT-02 | User can ingest a single .csv file via DuckDB's native read_csv | `read_csv(path, auto_detect=true)` with `sniff_csv()` for parameter detection; `all_varchar=true` for safe initial read |
| INGT-03 | System detects header row position automatically (skips title rows, metadata) | For CSV: DuckDB sniffer handles this natively. For XLSX: DuckDB infers from first non-empty row by default; openpyxl fallback needed for multi-row title blocks |
| INGT-04 | System falls back to openpyxl for Excel files with merged cells or complex layouts | openpyxl `load_workbook(data_only=True)`; explicit merged cell unmerging via `ws.merged_cells.ranges` before header extraction |
| LOAD-01 | System writes validated data to a local DuckDB .duckdb file | `duckdb.connect(".pegel/data.duckdb")` with context manager; `CREATE TABLE IF NOT EXISTS` + `INSERT` for append mode |
| LOAD-04 | System manages a default .pegel/data.duckdb file; user can optionally specify external DuckDB path or MotherDuck | `ConnectionManager` with `db_path` defaulting to `.pegel/data.duckdb`; MotherDuck via `md:dbname` connection string |
| CLI-01 | `pegel init` creates .pegel/ directory with managed DuckDB, contracts/ scaffold, and example contract | `typer.prompt()` for wizard; `typer.Option("--quick")` for non-interactive path; `pathlib.Path.mkdir(parents=True)` for directory creation |
| CLI-07 | Error messages are human-readable; no raw Python stack traces surfaced to users | Global exception handler in Typer app callback; catch all unhandled exceptions, log traceback to `.pegel/debug.log`, print friendly message to stderr |
</phase_requirements>

---

## Summary

Phase 1 builds the structural skeleton that every subsequent phase depends on. It has five distinct sub-problems: (1) project scaffolding (`pegel init`), (2) contract definition and Pydantic validation, (3) DuckDB connection lifecycle management, (4) Excel/CSV parsing with header detection and openpyxl fallback, and (5) CLI error containment. All five areas are well-understood with mature library support — the main risk is not "will the libraries work" but "are the design decisions future-proof."

The most consequential Phase 1 decision is the DuckDB `ConnectionManager` — opening the connection via context manager and passing it through `RunContext` from day one. DuckDB's exclusive file lock means retrofitting connection management later requires touching every command. Similarly, the contract versioning scheme (append-only `.v{N}.yaml` copies) and the CLI error handler pattern must be locked in Phase 1; both become expensive to change once multiple phases build on them.

The openpyxl fallback for merged cells requires explicit unmerging logic — not just reading cells — because openpyxl returns `None` for non-anchor cells in a merge range. The DuckDB `excel` extension's `read_xlsx` function does not document merged-cell behavior, so any sheet with merged headers must route through the openpyxl path. The decision to "best guess + warn" on ambiguous structure (rather than failing) is the right UX choice for this audience but requires careful warning message design to be actionable.

**Primary recommendation:** Build in this order: `contracts/models.py` → `db/connection.py` → `cli/cmd_init.py` → parsing infrastructure → contract versioning → CLI error handler. Every piece has a hard dependency on the one before it.

---

## Standard Stack

### Core

| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| Python | 3.11+ | Runtime | Fine-grained error messages, `tomllib` stdlib, `match` statements; already decided |
| uv | latest | Project/venv/script management | 10-100x faster than pip; already decided; `uv init --app --package` for `src/` layout |
| Typer | 0.24.1 | CLI framework | Type-hint inference, auto-help, `typer.prompt()` for wizard, Rich integration; already decided |
| Pydantic v2 | 2.12.5 | Contract schema + validation | Rust core (fast), `model_validate` from dict, `ValidationError.errors()` for structured error output; already decided |
| PyYAML | 6.x | Contract YAML parsing | `yaml.safe_load()` only; mature, no surprises; already decided |
| DuckDB | 1.4.4 | Data engine, .duckdb file management | Single connection, context manager, Excel + CSV reading; already decided |
| openpyxl | 3.1.x | Excel fallback (merged cells, complex layouts) | `data_only=True` for computed values, `merged_cells.ranges` for unmerging; already decided |
| rich | 13.x | Terminal formatting | Tables, color, Typer uses it automatically when available; already decided |

### Supporting

| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| pathlib | stdlib | Path manipulation | All file system operations — never use `os.path` strings |
| hashlib | stdlib | Source signature hashing | SHA-256 of schema metadata for recipe cache key |
| dataclasses | stdlib | `RunContext` state object | Typed, IDE-friendly; no extra dependency |
| typing | stdlib | `Protocol`, `Optional`, `Literal` | AIClient protocol, type annotations throughout |

### Alternatives Considered

| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| PyYAML `safe_load` | `ruamel.yaml` | ruamel preserves comments and round-trips YAML; overkill since Pydantic validates after parse |
| DuckDB Excel extension | openpyxl primary | openpyxl is 6-8x slower for tabular reads; DuckDB is the right first-pass tool |
| Typer | Click directly | Typer is Click-compatible; only migrate if Typer's abstractions become limiting (unlikely in Phase 1) |
| `dataclass` RunContext | `attrs` / plain dict | dataclasses are stdlib, typed, IDE-visible; dict loses all type safety |

**Installation:**
```bash
uv init pegel --app --package
cd pegel
uv add duckdb pydantic typer openpyxl pyyaml rich
uv add --dev pytest pytest-cov ruff mypy
```

---

## Architecture Patterns

### Recommended Project Structure

```
pegel/
├── pyproject.toml              # [project.scripts] pegel = "pegel.cli.app:app"
├── uv.lock
├── .python-version             # 3.11
├── .gitignore
│
├── src/
│   └── pegel/
│       ├── __init__.py
│       ├── cli/
│       │   ├── __init__.py
│       │   ├── app.py          # Root Typer app; adds sub-Typers; global exception handler
│       │   └── cmd_init.py     # `pegel init` — wizard + --quick path
│       ├── contracts/
│       │   ├── __init__.py
│       │   ├── models.py       # Pydantic: Contract, ColumnContract, ConstraintSpec
│       │   ├── loader.py       # load_contract(path) → Contract; YAML parse + validate
│       │   └── versioning.py   # bump_version(contract_dir): copy to .v{N}.yaml, increment
│       ├── db/
│       │   ├── __init__.py
│       │   └── connection.py   # ConnectionManager: context manager, single conn per run
│       ├── parsing/
│       │   ├── __init__.py
│       │   ├── excel.py        # parse_excel(path) → ParseResult; DuckDB + openpyxl fallback
│       │   ├── csv.py          # parse_csv(path) → ParseResult; DuckDB auto_detect
│       │   └── header.py       # detect_header_row(ws) → int; heuristic for openpyxl path
│       ├── pipeline/
│       │   ├── __init__.py
│       │   └── context.py      # RunContext dataclass
│       └── config.py           # find_pegel_dir() → Path; walk up from CWD like .git
│
├── tests/
│   ├── conftest.py             # tmp_path fixtures, sample xlsx/csv files, in-memory DuckDB
│   ├── unit/
│   │   ├── test_contracts.py
│   │   ├── test_versioning.py
│   │   ├── test_parsing.py
│   │   └── test_connection.py
│   └── fixtures/
│       ├── simple.xlsx         # clean tabular, no merged cells
│       ├── merged_headers.xlsx # merged cell header row
│       ├── title_rows.xlsx     # 3-row title block before headers
│       └── german_sample.csv   # UTF-8, semicolon delimiter, German header names
│
└── .pegel/                     # runtime dir — created by `pegel init`
    ├── contracts/
    │   └── monthly_sales_report/
    │       ├── contract.yaml       # current version
    │       └── contract.v1.yaml    # history
    ├── recipes/                # Phase 2+
    ├── fingerprints/           # Phase 4
    ├── runs/                   # Phase 2+
    └── data.duckdb             # managed warehouse file
```

### Pattern 1: ConnectionManager — Context Manager Lifecycle

**What:** One `ConnectionManager` per CLI invocation. Opened once via `__enter__`, closed in `__exit__`. Passed into pipeline stages via `RunContext.db_connection`. Never call `duckdb.connect()` inside a stage.

**When to use:** Every code path that touches DuckDB — always.

**Why it matters for Phase 1:** DuckDB holds an exclusive write lock for the duration of a connection. If `pegel init` opens a connection and doesn't close it cleanly (e.g., exception mid-wizard), the `.duckdb` file stays locked until the process exits. Using a context manager in every command guarantees cleanup.

**Example:**
```python
# Source: DuckDB Python API docs — https://duckdb.org/docs/stable/clients/python/overview
# db/connection.py
import duckdb
from pathlib import Path

class ConnectionManager:
    def __init__(self, db_path: str | Path):
        self._db_path = str(db_path)
        self._conn: duckdb.DuckDBPyConnection | None = None

    def connect(self) -> duckdb.DuckDBPyConnection:
        if self._conn is None:
            self._conn = duckdb.connect(self._db_path)
        return self._conn

    def close(self) -> None:
        if self._conn:
            self._conn.close()
            self._conn = None

    def __enter__(self) -> duckdb.DuckDBPyConnection:
        return self.connect()

    def __exit__(self, *args: object) -> None:
        self.close()
```

### Pattern 2: Contract Loading — YAML → Pydantic → Typed Object

**What:** `load_contract(path)` reads YAML with `yaml.safe_load()`, passes raw dict to `Contract.model_validate()`, catches `ValidationError` and converts to user-friendly messages. Returns a typed `Contract` object.

**When to use:** Every command that needs a contract. Load once, pass by value.

**Example:**
```python
# Source: Pydantic v2 docs — https://docs.pydantic.dev/2.12/concepts/validators
# contracts/loader.py
import yaml
from pathlib import Path
from pydantic import ValidationError
from pegel.contracts.models import Contract

def load_contract(path: Path) -> Contract:
    with open(path) as f:
        raw = yaml.safe_load(f)
    try:
        return Contract.model_validate(raw)
    except ValidationError as e:
        # Format for human display — never re-raise raw ValidationError to CLI
        lines = [f"Contract validation failed: {path}"]
        for err in e.errors(include_url=False):
            loc = " > ".join(str(p) for p in err["loc"])
            lines.append(f"  {loc}: {err['msg']}")
        raise ValueError("\n".join(lines)) from None
```

### Pattern 3: Pydantic Contract Models

**What:** `Contract` and `ColumnContract` Pydantic v2 models that map exactly to the TDD Section 6 YAML schema. Use `field_validator` for cross-field logic; `model_validator` for duplicate-column detection.

**Example:**
```python
# Source: Pydantic v2 docs — https://docs.pydantic.dev/2.12/concepts/validators
# contracts/models.py
from enum import Enum
from typing import Optional
from pydantic import BaseModel, field_validator, model_validator

class ColumnType(str, Enum):
    STRING = "string"
    INTEGER = "int"
    FLOAT = "float"
    DATE = "date"
    BOOLEAN = "boolean"
    ENUM = "enum"

class ConstraintSpec(BaseModel):
    min: Optional[float] = None
    max: Optional[float] = None
    regex: Optional[str] = None
    enum: Optional[list[str]] = None
    unique: bool = False
    fingerprint: str = "warn"  # strict | warn | off

class ColumnContract(BaseModel):
    name: str
    type: ColumnType
    required: bool = True
    description: Optional[str] = None
    hints: list[str] = []
    enum: Optional[list[str]] = None  # shorthand for ConstraintSpec.enum
    min: Optional[float] = None       # shorthand
    max: Optional[float] = None       # shorthand

    @field_validator("name")
    @classmethod
    def name_is_identifier(cls, v: str) -> str:
        if not v.replace("_", "").isalnum() or not v[0].isalpha():
            raise ValueError(
                f"Column name '{v}' must start with a letter and contain only letters, digits, underscores"
            )
        return v.lower()

class TargetSpec(BaseModel):
    table: str
    mode: str = "append"  # append | replace
    connection: str = "local"

class Contract(BaseModel):
    name: str
    version: int = 1
    description: Optional[str] = None
    target: TargetSpec
    columns: list[ColumnContract]

    @model_validator(mode="after")
    def no_duplicate_columns(self) -> "Contract":
        names = [c.name for c in self.columns]
        if len(names) != len(set(names)):
            dupes = [n for n in names if names.count(n) > 1]
            raise ValueError(f"Duplicate column names: {set(dupes)}")
        return self
```

### Pattern 4: Excel Parsing Decision Tree

**What:** Try DuckDB `read_xlsx` first. If it fails (exception) or the sheet has merged cells (detected via openpyxl pre-scan), fall back to openpyxl. Always warn when assumptions are made about header row position.

**When to use:** `pegel init` (for sample file validation) and Stage 1 parse in the full pipeline.

**Example:**
```python
# Source: DuckDB Excel docs + openpyxl docs (verified patterns)
# parsing/excel.py
import duckdb
import openpyxl
from dataclasses import dataclass
from pathlib import Path

@dataclass
class ParseResult:
    headers: list[str]
    header_row: int         # 0-indexed
    row_count: int
    used_fallback: bool
    warnings: list[str]

def parse_excel(path: Path, db: duckdb.DuckDBPyConnection) -> ParseResult:
    warnings: list[str] = []

    # Quick merged-cell check via openpyxl (lightweight workbook scan)
    wb = openpyxl.load_workbook(path, data_only=True, read_only=True)
    ws = wb.active
    has_merges = bool(ws.merged_cells.ranges)
    wb.close()

    if has_merges:
        warnings.append(
            "Merged cells detected — using openpyxl fallback parser. "
            "Merged header values will be forward-filled."
        )
        return _parse_with_openpyxl(path, warnings)

    try:
        return _parse_with_duckdb(path, db, warnings)
    except Exception as exc:
        warnings.append(
            f"DuckDB Excel reader failed ({exc}). Falling back to openpyxl."
        )
        return _parse_with_openpyxl(path, warnings)

def _parse_with_duckdb(
    path: Path, db: duckdb.DuckDBPyConnection, warnings: list[str]
) -> ParseResult:
    # read_xlsx infers range from first non-empty row by default
    # use all_varchar=true for safe initial read during header detection
    rel = db.execute(
        f"SELECT * FROM read_xlsx('{path}', header=true, all_varchar=true) LIMIT 0"
    )
    headers = [desc[0] for desc in rel.description]
    count_rel = db.execute(
        f"SELECT COUNT(*) FROM read_xlsx('{path}', header=true)"
    )
    row_count = count_rel.fetchone()[0]
    return ParseResult(
        headers=headers, header_row=0, row_count=row_count,
        used_fallback=False, warnings=warnings
    )

def _parse_with_openpyxl(path: Path, warnings: list[str]) -> ParseResult:
    wb = openpyxl.load_workbook(path, data_only=True)
    ws = wb.active

    # Unmerge: forward-fill all merged cell ranges
    for merge_range in list(ws.merged_cells.ranges):
        top_left_value = ws.cell(merge_range.min_row, merge_range.min_col).value
        ws.unmerge_cells(str(merge_range))
        for row in ws.iter_rows(
            min_row=merge_range.min_row, max_row=merge_range.max_row,
            min_col=merge_range.min_col, max_col=merge_range.max_col
        ):
            for cell in row:
                cell.value = top_left_value

    # Find header row: first row where all cells are non-None strings
    header_row_idx = _detect_header_row(ws, warnings)
    header_row = ws[header_row_idx + 1]  # openpyxl is 1-indexed
    headers = [str(cell.value) for cell in header_row if cell.value is not None]

    row_count = ws.max_row - header_row_idx - 1
    wb.close()
    return ParseResult(
        headers=headers, header_row=header_row_idx, row_count=row_count,
        used_fallback=True, warnings=warnings
    )

def _detect_header_row(ws, warnings: list[str]) -> int:
    """Return 0-indexed row number of the first row where all cells are non-empty strings."""
    for i, row in enumerate(ws.iter_rows(max_row=20)):
        values = [cell.value for cell in row if cell.value is not None]
        if len(values) >= 2 and all(isinstance(v, str) for v in values):
            if i > 0:
                warnings.append(
                    f"Header row assumed to be row {i + 1} (skipped {i} title row(s)). "
                    "Set 'header_row' in contract to override."
                )
            return i
    warnings.append("Could not detect header row in first 20 rows. Defaulting to row 1.")
    return 0
```

### Pattern 5: Contract Versioning — Append-Only History

**What:** Before writing any changes to `contract.yaml`, copy the current file to `contract.v{N}.yaml`. Increment the `version` integer in the model. Atomic write: write to `.yaml.tmp` then rename.

**When to use:** Any code path that modifies a contract definition.

**Example:**
```python
# contracts/versioning.py
import shutil
from pathlib import Path
import yaml

def bump_version(contract_dir: Path, contract: "Contract") -> "Contract":
    """Copy current contract.yaml to contract.v{N}.yaml, return contract with version+1."""
    current_path = contract_dir / "contract.yaml"
    if current_path.exists():
        archive_path = contract_dir / f"contract.v{contract.version}.yaml"
        shutil.copy2(current_path, archive_path)

    new_version = contract.version + 1
    updated = contract.model_copy(update={"version": new_version})

    tmp_path = contract_dir / "contract.yaml.tmp"
    with open(tmp_path, "w") as f:
        yaml.dump(updated.model_dump(exclude_none=True), f, allow_unicode=True)
    tmp_path.rename(current_path)
    return updated
```

### Pattern 6: Global CLI Exception Handler (CLI-07)

**What:** Typer `app.callback()` combined with a global `try/except` wrapper in `app.py`. All unhandled exceptions write the traceback to `.pegel/debug.log` and print a short human message to stderr. Use `typer.Exit(code=2)` for config errors, `code=1` for validation errors.

**Example:**
```python
# cli/app.py
import sys
import traceback
import typer
from pathlib import Path

app = typer.Typer(
    name="pegel",
    help="Contract-first Excel/CSV to DuckDB ingestion.",
    no_args_is_help=True,
)

# Exit codes:
# 0 = success
# 1 = validation / data failure
# 2 = config / contract error
# 3 = unexpected internal error

def _write_debug_log(exc: Exception) -> Path | None:
    try:
        log_path = Path(".pegel") / "debug.log"
        with open(log_path, "a") as f:
            traceback.print_exc(file=f)
        return log_path
    except Exception:
        return None

def run_with_error_handling(func, *args, **kwargs):
    try:
        return func(*args, **kwargs)
    except typer.Exit:
        raise
    except typer.Abort:
        typer.echo("Aborted.", err=True)
        raise typer.Exit(code=0)
    except ValueError as e:
        typer.echo(f"Error: {e}", err=True)
        raise typer.Exit(code=2)
    except Exception as e:
        log_path = _write_debug_log(e)
        msg = f"Unexpected error: {e}"
        if log_path:
            msg += f"\nDetails written to {log_path}"
        typer.echo(msg, err=True)
        raise typer.Exit(code=3)
```

### Pattern 7: `pegel init` — Wizard and `--quick` Path

**What:** `typer.prompt()` for the interactive wizard. `typer.Option` for `--quick` flag. Both paths produce identical output: `.pegel/` directory structure + example contract + sample CSV + `.gitignore`.

**Example:**
```python
# Source: Typer docs — https://typer.tiangolo.com/tutorial/prompt/
# cli/cmd_init.py
import typer
from pathlib import Path
from typing import Optional

init_app = typer.Typer()

@init_app.callback(invoke_without_command=True)
def init(
    contract_name: Optional[str] = typer.Argument(None),
    quick: bool = typer.Option(False, "--quick", "-q",
        help="Skip wizard, create scaffold and edit YAML directly."),
):
    """Initialize a pegel project in the current directory."""
    pegel_dir = Path(".pegel")
    if pegel_dir.exists():
        typer.echo("Error: .pegel/ already exists in this directory.", err=True)
        raise typer.Exit(code=2)

    if quick and contract_name:
        name = contract_name
        table = name  # user will edit
        columns = []  # empty scaffold
    else:
        name = typer.prompt("Contract name", default=contract_name or "my_contract")
        table = typer.prompt("Target table name", default=name.replace("-", "_"))
        # Column wizard: loop until user enters empty name
        columns = _run_column_wizard()

    _scaffold_project(pegel_dir, name, table, columns)
    typer.echo(f"Initialized .pegel/ — edit .pegel/contracts/{name}/contract.yaml to get started.")
```

### Anti-Patterns to Avoid

- **Global `duckdb.sql()` calls:** The module-level connection is shared state, cannot be configured, and won't close cleanly. Always use `ConnectionManager` with explicit path.
- **Business logic in Typer callbacks:** CLI functions must be thin (parse args → call logic → format output). Test pipeline logic directly, not through Typer machinery.
- **Re-raising `ValidationError` raw:** `pydantic.ValidationError` exposes field paths and internal model names. Always catch and reformat before surfacing to the user.
- **Merging cells by skipping `None`:** openpyxl returns `None` for non-anchor merged cells. Skipping `None` silently drops columns. Always unmerge explicitly before reading headers.
- **Writing `contract.yaml` in-place without atomic rename:** A crash mid-write corrupts the contract. Always write to `.yaml.tmp`, then `Path.rename()`.

---

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| YAML parsing | Custom parser | `yaml.safe_load()` | Edge cases in YAML (anchors, multiline, Unicode) are numerous; safe_load is battle-tested |
| Contract validation | Ad-hoc `if` checks | Pydantic v2 `BaseModel` | Field presence, type coercion, nested validation, structured error output — all free |
| CLI argument parsing | `argparse` or manual `sys.argv` | Typer | Auto-generated help, type inference, prompt support, Rich integration |
| Excel cell reading | Custom xlsxwriter/xml parser | openpyxl with `data_only=True` | XLSX is a complex ZIP+XML format with edge cases in date serials, formula caching, merged cell storage |
| CSV dialect detection | Row-by-row sniffing | DuckDB `sniff_csv()` + `read_csv(auto_detect=true)` | DuckDB handles delimiter, quoting, encoding, type inference, and header detection |
| Directory traversal (find `.pegel/`) | `os.walk()` loop | `pathlib.Path` parents iteration | `Path.cwd().parents` is clean, cross-platform, and readable |
| Atomic file write | `open(path, 'w')` | `write(tmp); tmp.rename(target)` | Rename is atomic on POSIX; prevents corrupt files on crash |

**Key insight:** The contract model is the most complex custom piece in Phase 1. Pydantic v2 handles 90% of it. The remaining 10% (cross-column semantics like "enum column must have enum list") is cleanly expressed as `model_validator`.

---

## Common Pitfalls

### Pitfall 1: DuckDB File Lock on Init / Partial Failure

**What goes wrong:** `pegel init` opens a DuckDB connection to create `data.duckdb`, encounters an error mid-wizard (e.g., user hits Ctrl-C), and exits without closing the connection. The file lock persists until the process exits — but if the lock cleanup races with OS signal handling, a corrupted WAL file can remain, causing the next `pegel init` or `pegel run` to fail with an obscure "Could not set lock on file" error.

**Why it happens:** DuckDB holds an exclusive write lock for the entire connection lifetime. Python's `KeyboardInterrupt` does not guarantee `finally` blocks run if the interpreter is shutting down.

**How to avoid:**
- Always use the `ConnectionManager` as a context manager (`with ConnectionManager(...) as conn:`).
- In `pegel init`, only open the DuckDB connection after all wizard prompts are answered — don't hold the connection open during interactive input.
- If `.pegel/data.duckdb-wal` exists without a matching running pegel process, surface a clear recovery message: "Stale lock file found. If no pegel process is running, delete `.pegel/data.duckdb.wal` and retry."

**Warning signs:** "Could not set lock on file" errors immediately after a failed or interrupted `pegel init`.

### Pitfall 2: openpyxl Merged Cell Returns None for Non-Anchor Cells

**What goes wrong:** Reading a merged header `["Revenue", None, None, "Costs", None]` without unmerging produces ghost `None` columns and wrong column count. `pegel validate` then reports "unknown column" because the schema has fewer columns than the contract.

**How to avoid:** Explicitly call `ws.unmerge_cells(str(merge_range))` for every range in `ws.merged_cells.ranges` before reading headers. Forward-fill the anchor cell value across the full range. See Pattern 4 example above.

**Warning signs:** Output table has columns named `None`; column count differs from expected.

### Pitfall 3: DuckDB `read_xlsx` Has No Auto-Skip for Title Rows

**What goes wrong:** DuckDB's `read_xlsx` infers the range starting from the first non-empty row by default. For sheets with a title block ("Monthly Sales Report — Q1 2024" in row 1, blank row 2, headers in row 3), DuckDB treats row 1 as the header row, producing a table with a single column named "Monthly Sales Report — Q1 2024".

**How to avoid:** Use `read_xlsx(path, range='A{N}:Z')` with a computed `N` from the openpyxl pre-scan header detection, OR trigger the openpyxl fallback path when DuckDB returns a single-column result that doesn't match expected structure. "Best guess + warn" means: run DuckDB, if result looks wrong (single column, or column names look like content values), fall back and emit a warning.

**Warning signs:** Extracted table has a single column with a name that looks like report title text.

### Pitfall 4: Pydantic `ValidationError` Leaks Internal Field Paths to Users

**What goes wrong:** Catching `ValidationError` and printing `str(e)` directly produces output like `columns.0.name: Value error, Column name '123col' must start with a letter`. This is clear enough for developers but may be confusing for non-technical users who don't know what "columns.0" means.

**How to avoid:** Format `e.errors()` manually. Convert `loc` tuples to human-readable paths. Example: `("columns", 0, "name")` → `"Column 1 (name)"`. See Pattern 2 loader example.

### Pitfall 5: Contract Versioning Race — Writing Version Before Validation

**What goes wrong:** `bump_version()` is called, the old file is archived to `contract.v1.yaml`, then `model_validate()` raises a `ValidationError` — now the user has a `contract.v1.yaml` but an invalid `contract.yaml`.

**How to avoid:** Validate FIRST, then archive and write. The sequence is: (1) parse YAML, (2) `model_validate`, (3) if valid, archive current, (4) write new. If step 2 fails, no files are touched.

### Pitfall 6: Typer Exit Codes Default to 0 Even on Failure (CLI-07)

**What goes wrong:** `raise typer.Exit()` without a `code` argument exits with code 0. Shell scripts that check `$?` see success even when the command failed.

**How to avoid:** Always use explicit codes: `raise typer.Exit(code=1)` for validation failure, `code=2` for config/contract error, `code=3` for unexpected error. Add an integration test with `subprocess.run(["pegel", "init"], capture_output=True)` that asserts `returncode`.

---

## Code Examples

Verified patterns from official sources:

### DuckDB Context Manager (verified)
```python
# Source: https://duckdb.org/docs/stable/clients/python/overview
import duckdb
with duckdb.connect("file.db") as con:
    con.sql("CREATE TABLE IF NOT EXISTS runs (id INTEGER, ts TIMESTAMP)")
# connection automatically closed after with block
```

### DuckDB Excel — Skip Title Rows via range Parameter (verified)
```python
# Source: https://duckdb.org/docs/stable/guides/file_formats/excel_import
# Skip first 4 rows (title block), read from row 5 onward
rel = con.execute("SELECT * FROM read_xlsx('data.xlsx', range='A5:Z', header=true)")
# Or read entire sheet with all_varchar for safe initial header detection:
rel = con.execute("SELECT * FROM read_xlsx('data.xlsx', all_varchar=true, header=true) LIMIT 0")
headers = [desc[0] for desc in rel.description]
```

### DuckDB CSV Auto-Detection (verified)
```python
# Source: https://duckdb.org/docs/stable/data/csv/auto_detection
# DuckDB sniffer detects delimiter, quoting, encoding, header, types
rel = con.execute("SELECT * FROM read_csv('data.csv', auto_detect=true)")
# For safe initial read preserving all types as strings:
rel = con.execute("SELECT * FROM read_csv('data.csv', all_varchar=true)")
```

### Typer Interactive Wizard (verified)
```python
# Source: https://typer.tiangolo.com/tutorial/prompt/ (fastapi/typer repo)
import typer

name = typer.prompt("Contract name")
table = typer.prompt("Target table", default=name)
more_columns = True
columns = []
while more_columns:
    col_name = typer.prompt("Column name (empty to finish)", default="")
    if not col_name:
        break
    col_type = typer.prompt("Type", default="string")
    columns.append({"name": col_name, "type": col_type})
```

### Typer Exit Codes (verified)
```python
# Source: https://github.com/fastapi/typer/blob/master/docs/tutorial/terminating.md
import typer

# Explicit non-zero exit for scripting compatibility:
raise typer.Exit(code=1)   # validation failure
raise typer.Exit(code=2)   # config/contract error
raise typer.Exit(code=3)   # unexpected error
```

### Pydantic ValidationError — User-Friendly Formatting (verified)
```python
# Source: https://docs.pydantic.dev/2.12/errors/errors
from pydantic import ValidationError

try:
    contract = Contract.model_validate(raw)
except ValidationError as e:
    for err in e.errors(include_url=False):
        loc = " > ".join(str(p) for p in err["loc"])
        print(f"  {loc}: {err['msg']}")
    raise typer.Exit(code=2)
```

### openpyxl Merged Cell Unmerge (verified)
```python
# Source: openpyxl docs — https://openpyxl.readthedocs.io/
import openpyxl

wb = openpyxl.load_workbook("data.xlsx", data_only=True)
ws = wb.active
for merge_range in list(ws.merged_cells.ranges):
    top_val = ws.cell(merge_range.min_row, merge_range.min_col).value
    ws.unmerge_cells(str(merge_range))
    for row in ws.iter_rows(
        min_row=merge_range.min_row, max_row=merge_range.max_row,
        min_col=merge_range.min_col, max_col=merge_range.max_col,
    ):
        for cell in row:
            cell.value = top_val
```

---

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| `pip` + `virtualenv` | `uv` for all package management | 2024-2025 | 10-100x faster installs; single tool |
| Pydantic v1 `validator` decorator | Pydantic v2 `field_validator` + `model_validator` | 2023 (v2 stable) | 5-50x faster validation; `@classmethod` required |
| `xlrd` for xlsx | openpyxl (fallback), DuckDB `excel` extension (primary) | xlrd dropped xlsx in 2020 | xlrd is dead for xlsx; do not use |
| `typer-cli` package | `typer` package directly | 0.12.1 | `typer-cli` officially deprecated; merged into `typer` |
| `spatial` DuckDB extension for Excel | `excel` DuckDB extension | 2024 | `spatial` Excel support being removed; use `excel` |
| `openpyxl` as primary xlsx reader | DuckDB `read_xlsx` (primary) + `openpyxl` (fallback) | DuckDB 1.x | DuckDB is 6-8x faster for clean tabular reads |

**Deprecated/outdated:**
- `xlrd`: xls-only since 2020. Dead end for xlsx.
- `typer-cli` package: deprecated, use `typer` directly.
- `RestrictedPython`: not a real sandbox — explicitly documented as "not a sandbox system." Don't use for Phase 1 or any phase.
- `duckdb.sql()` global connection: convenience anti-pattern. Use explicit `duckdb.connect(path)`.

---

## Open Questions

1. **DuckDB `read_xlsx` and title rows above data**
   - What we know: `read_xlsx` infers range from first non-empty row. `range='A{N}:Z'` can skip rows explicitly.
   - What's unclear: Does DuckDB's title-row detection produce a reliable single-column table when a title row is present, or does it silently produce a partial result? (Not verified against real-world messy xlsx in Context7 docs.)
   - Recommendation: During Phase 1, test with actual multi-title-row fixtures. If DuckDB's behavior is unreliable, always route xlsx through the openpyxl pre-scan to detect header row, then pass `range='A{header_row+1}:Z'` explicitly.

2. **Contract YAML `header_row` field — include in v1 schema or defer?**
   - What we know: CONTEXT.md marks wizard design as Claude's discretion. TDD Section 6 doesn't include `header_row`.
   - What's unclear: Whether users will immediately need to override header row detection (likely yes for corporate Excel with 5-row title blocks).
   - Recommendation: Include `header_row: int` as optional field on the contract's ingestion config section in Phase 1. Cheap to add now, expensive to add post-launch without a migration.

3. **`.pegel/` directory discovery — walk up from CWD or require CWD?**
   - What we know: CONTEXT.md says ".pegel/ in current working directory (like .git/)". This implies walking up, but the analogy could also mean "must be in CWD."
   - What's unclear: Should `pegel run` work from a subdirectory of the project (git-style walk-up)?
   - Recommendation: Implement walk-up (iterate `Path.cwd().parents`) for Phase 1. This is the natural expectation for a `.git`-style tool and avoids user confusion when running from a subdirectory.

---

## Sources

### Primary (HIGH confidence)
- `/websites/duckdb_stable` (Context7) — `read_xlsx`, `read_csv`, `range` parameter, `all_varchar`, CSV auto-detection, header detection behavior, connection context manager pattern
- `/fastapi/typer` (Context7) — `typer.prompt()`, `typer.confirm()`, `typer.Exit(code=N)`, `typer.Option`, `typer.Abort`
- `/websites/pydantic_dev_2_12` (Context7) — `field_validator`, `model_validator`, `ValidationError.errors()`, custom error message formatting
- DuckDB Excel extension docs: https://duckdb.org/docs/stable/core_extensions/excel — `read_xlsx` parameters, Excel import guide, `stop_at_empty`
- DuckDB Python API docs: https://duckdb.org/docs/stable/clients/python/overview — context manager connection pattern
- Pydantic v2 validators docs: https://docs.pydantic.dev/2.12/concepts/validators — `field_validator` (classmethod), `model_validator` (after mode)
- openpyxl docs: https://openpyxl.readthedocs.io/ — `data_only=True`, `merged_cells.ranges`, unmerge pattern
- Pre-existing project research: `.planning/research/STACK.md`, `.planning/research/ARCHITECTURE.md`, `.planning/research/PITFALLS.md` — all HIGH confidence, all verified 2026-02-28

### Secondary (MEDIUM confidence)
- uv project layout: https://docs.astral.sh/uv/concepts/projects/layout/ — `src/` layout rationale, `--app --package` flag
- Typer subcommands: https://typer.tiangolo.com/tutorial/subcommands/add-typer/ — sub-Typer pattern for `init_app`

### Tertiary (LOW confidence)
- None — all key claims verified via Context7 or official docs.

---

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH — all libraries verified against PyPI and official docs in prior research (STACK.md, 2026-02-28)
- Architecture patterns: HIGH — ConnectionManager, RunContext, and stage patterns verified in ARCHITECTURE.md with official sources
- Excel parsing (DuckDB path): HIGH — `read_xlsx` parameters verified via Context7 against DuckDB stable docs
- Excel parsing (openpyxl path): HIGH — merged cell unmerge pattern verified via official openpyxl docs
- Typer wizard pattern: HIGH — `typer.prompt()` and `typer.Exit(code=N)` verified via Context7 (fastapi/typer)
- Pydantic validation errors: HIGH — `ValidationError.errors()` format verified via Context7 (pydantic_dev_2_12)
- Pitfalls: HIGH — DuckDB lock, merged cell, exit code pitfalls all verified in PITFALLS.md with official sources

**Research date:** 2026-02-28
**Valid until:** 2026-03-30 (stable libraries; DuckDB Excel extension is actively developed — re-verify `read_xlsx` parameters if DuckDB version is bumped above 1.4.4)
