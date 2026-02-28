# Phase 2: Pipeline - Research

**Researched:** 2026-02-28
**Domain:** ETL pipeline orchestration, German locale type coercion, contract-driven validation, DuckDB atomic loading, recipe caching, run logging
**Confidence:** HIGH

---

<phase_requirements>
## Phase Requirements

| ID | Description | Research Support |
|----|-------------|-----------------|
| INGT-05 | System coerces German locale number formats (1.000,50) to float | `regexp_replace(regexp_replace(val, '[.]', '', 'g'), ',', '.')::DOUBLE` works in DuckDB SQL; verified experimentally. For CSV: `decimal_separator=','` + `thousands='.'` parameters in `read_csv` handle this natively. |
| INGT-06 | System coerces German locale date formats (TT.MM.JJJJ) to date | `strptime(val, '%d.%m.%Y')::DATE` in DuckDB SQL. `try_strptime` returns NULL on parse failure instead of throwing. Verified experimentally. |
| INGT-07 | System coerces common boolean representations (Ja/Nein, yes/no, true/false, 1/0) to boolean | DuckDB's `TRY_CAST(val AS BOOLEAN)` does NOT handle Ja/Nein. Must use a `CASE LOWER(val) WHEN 'ja' THEN TRUE ... END` expression. Verified experimentally — `TRY_CAST('Ja' AS BOOLEAN)` returns NULL. |
| INGT-08 | System computes a source signature (structural fingerprint) for recipe cache matching | SHA-256 of sorted headers + row_count_bucket (// 100) encoded as JSON. Verified: same schema same bucket → same sig; different columns → different sig. |
| RCPE-02 | Generated recipe follows standard interface: `preflight()` for structural check, `extract()` for transformation | Two-function interface defined. `preflight(source_path, db) -> dict` checks structural fit. `extract(source_path, db, contract) -> str` returns staging table name. |
| RCPE-03 | All data operations in recipes use DuckDB SQL (no pandas, no external libraries) | Pure DuckDB SQL in all recipe bodies. Staging table created with `CREATE TABLE _pegel_staging AS SELECT ...`. |
| RCPE-04 | System caches successful recipes as .py files alongside contract | Recipe stored at `.pegel/contracts/<name>/recipe.py`. Metadata sidecar at `.pegel/contracts/<name>/recipe_meta.json` with source_sig, contract_hash, contract_version, created_at, recipe_source. |
| RCPE-05 | On subsequent runs with matching source signature, system executes cached recipe without AI call | Cache hit: compare computed source_sig + contract_hash against `recipe_meta.json`. On match, `importlib` loads `recipe.py` and calls `preflight()` + `extract()`. |
| VALD-01 | System validates output against contract: column presence, type match, nullability, value constraints | DuckDB SQL per-column expressions: `col IS NULL` for required columns, `TRY_CAST(col AS TYPE)` for type match, `col < min` / `col > max` for range constraints, `regexp_matches(col, pattern)` for regex. |
| VALD-02 | Validation produces row-level pass/fail report with specific failure reasons per cell | SQL `CASE` expression per column builds violation string. One `SELECT` query returns row_num + per-column pass/fail + concatenated violations string. |
| VALD-03 | User can preview first N rows with validation status before loading (via pegel validate) | `pegel validate` runs full pipeline up to validation; skips the load step; prints validation table to stdout via Rich. |
| LOAD-03 | User can choose append or replace mode per contract | `target.mode` in contract YAML. Append: `BEGIN TRANSACTION; INSERT INTO table SELECT * FROM _pegel_staging WHERE _valid; COMMIT`. Replace: `BEGIN TRANSACTION; CREATE OR REPLACE TABLE ... AS SELECT ...; COMMIT`. Both verified atomically. |
| LOAD-05 | Loading is atomic — failed loads never corrupt existing warehouse data | DuckDB `BEGIN TRANSACTION` / `COMMIT` / `ROLLBACK`. Verified: rows inserted in a transaction, then ROLLBACK → original data untouched. |
| CLI-02 | `pegel run <contract> <file>` executes full pipeline: parse → recipe → execute → validate → load | New Typer command. Uses `ConnectionManager` + `RunContext`. Wraps in `run_with_error_handling`. Returns exit code 1 on validation failure, 0 on success. |
| CLI-03 | `pegel validate <contract> <file>` performs dry run: parse → recipe → execute → validate → report (no load) | Same pipeline as `pegel run` but skips the load stage. Reports pass/fail table via Rich to stdout. |
| CLI-06 | Every run is logged: timestamp, source file, contract version, recipe used, rows in/out, pass/fail rate | DuckDB table `pegel_runs` in `data.duckdb`. Written at end of every run (success and failure). Schema defined in research. |
</phase_requirements>

---

## Summary

Phase 2 builds the full end-to-end pipeline on top of Phase 1's parsing and contract foundation. The five sub-problems are: (1) German locale type coercion in the recipe transformation layer, (2) a stub recipe engine with standard preflight/extract interface and file-based caching, (3) contract-driven row-level validation with per-cell failure reasons, (4) atomic DuckDB loading in append and replace modes, and (5) run logging and the `pegel run` / `pegel validate` CLI commands.

The most consequential decision for Phase 2 is the recipe interface design (RCPE-02). It must be usable by the stub now AND by the real AI-generated recipes in Phase 3 without changes. The two-function interface (`preflight` + `extract`) cleanly separates structural checking from transformation — this boundary must be locked in Phase 2. The recipe cache key design (INGT-08) is equally consequential: it must include source signature + contract hash to avoid false cache hits when contracts change.

German locale coercion (INGT-05/06/07) is handled entirely in DuckDB SQL within the stub recipe — no Python-level string manipulation needed. The only wrinkle is boolean coercion: DuckDB's `TRY_CAST(val AS BOOLEAN)` does not recognize Ja/Nein, requiring an explicit `CASE` expression. This is verified experimentally.

**Primary recommendation:** Build in this order: (1) type coercion layer (DuckDB SQL functions for German locale), (2) stub recipe with preflight/extract interface + caching, (3) validation engine with row-level reporting, (4) atomic loader with append/replace, (5) run log table, (6) `pegel run` and `pegel validate` CLI commands. Each step has a hard dependency on the previous.

---

## Standard Stack

### Core (all already in pyproject.toml)

| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| duckdb | 1.4.4 | Transformation SQL, atomic load, run log storage | `BEGIN TRANSACTION`/`COMMIT`/`ROLLBACK` verified; `strptime`, `try_strptime`, `regexp_replace`, `TRY_CAST` all verified in DuckDB SQL |
| pydantic v2 | 2.12.5 | Contract model — source of validation rules | Already built Phase 1; `ColumnContract` provides all constraint fields |
| rich | 14.3.3 | Validation report table output | `rich.table.Table` for row-level pass/fail display |
| typer | 0.24.1 | `pegel run` and `pegel validate` commands | Already integrated in Phase 1 CLI skeleton |
| hashlib | stdlib | Source signature SHA-256 | `hashlib.sha256` for cache key |
| importlib | stdlib | Dynamic recipe loading | `importlib.util.spec_from_file_location` + `module_from_spec` for loading cached `recipe.py` |
| json | stdlib | Recipe metadata sidecar (recipe_meta.json) | Serialize cache key components |
| uuid | stdlib | Run ID generation | `uuid.uuid4()` for unique run IDs in run log |

### No New Dependencies Required

Phase 2 uses only what Phase 1 already declared. No `uv add` needed.

### Alternatives Considered

| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| DuckDB SQL coercion in recipe | Python string manipulation | Python is slower, adds per-row Python overhead; DuckDB SQL vectorized over all rows at once |
| `importlib.util` for recipe loading | `exec()` / `compile()` | `importlib` provides a proper module namespace with full Python semantics; `exec()` has scoping surprises with `def` statements |
| DuckDB `BEGIN/COMMIT` for atomicity | temp table + rename | DuckDB transactions are simpler and verified correct; temp+rename pattern more complex for in-file tables |
| Rich Table for validation output | `typer.echo` formatted strings | Rich Table aligns columns, supports color per-cell (red for fail, green for pass), much more readable |

---

## Architecture Patterns

### Recommended New Module Layout

```
src/pegel/
├── pipeline/
│   ├── context.py        # RunContext (Phase 1, complete)
│   ├── coerce.py         # German locale coercion SQL functions (NEW)
│   ├── recipe.py         # RecipeEngine: load/cache/execute interface (NEW)
│   ├── validate.py       # Validator: row-level validation, ValidationReport (NEW)
│   ├── loader.py         # Loader: atomic append/replace, run log write (NEW)
│   └── runner.py         # run_pipeline() + validate_pipeline() orchestrators (NEW)
├── cli/
│   ├── cmd_run.py        # `pegel run` command (NEW)
│   └── cmd_validate.py   # `pegel validate` command (NEW)

tests/unit/
├── test_coerce.py        # German locale coercion SQL expressions
├── test_recipe.py        # RecipeEngine: stub load, cache hit/miss, preflight/extract
├── test_validate.py      # Validator: row-level pass/fail, constraint checking
├── test_loader.py        # Loader: append, replace, atomic rollback, run log
└── test_pipeline.py      # Integration: full run_pipeline() and validate_pipeline() flows
```

### Pattern 1: Source Signature (INGT-08)

**What:** A structural fingerprint of the source file used as a recipe cache key component. Composed of sorted headers + row count bucketed to 100s (so minor row count changes do not bust the cache).

**When to use:** Before every recipe execution. Compare against `recipe_meta.json`.

```python
# pipeline/recipe.py
import hashlib, json

def compute_source_signature(headers: list[str], row_count: int) -> str:
    """Structural fingerprint for recipe cache matching.

    Bucketing row_count to 100s prevents cache misses from minor file variations.
    Sorting headers means column reordering does not bust the cache.
    """
    payload = {
        "headers": sorted(headers),
        "row_count_bucket": (row_count // 100) * 100,
    }
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True).encode()
    ).hexdigest()[:16]

def compute_contract_hash(contract: "Contract") -> str:
    """Hash contract definition for cache key (version + column structure)."""
    payload = {
        "version": contract.version,
        "columns": [
            {"name": c.name, "type": c.type.value, "required": c.required}
            for c in contract.columns
        ],
    }
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True).encode()
    ).hexdigest()[:12]
```

### Pattern 2: Recipe Interface (RCPE-02, RCPE-03)

**What:** Every recipe (stub in Phase 2, AI-generated in Phase 3) must implement exactly two functions: `preflight()` for structural checking and `extract()` for transformation. `extract()` creates a staging table and returns its name. The staging table is the input to the validation engine.

**Why this boundary:** Separates "does the source have the right shape?" from "how do we transform it?" — Phase 3 AI generation only needs to implement `extract()` for most cases.

```python
# The stub recipe interface — ALL recipes must follow this signature
def preflight(source_path: str, db: object) -> dict:
    """Structural check: verify expected source columns are present.

    Args:
        source_path: Absolute path to the source file.
        db: DuckDB connection (in-memory or project connection).

    Returns:
        dict with at least {'ok': bool, 'headers': list[str]}.
        Raise ValueError if source is structurally incompatible.
    """
    ...

def extract(source_path: str, db: object, contract: object) -> str:
    """Transform source data to contract column shape.

    All SQL operations must use the provided DuckDB connection (db).
    No pandas. No external imports beyond duckdb, re, datetime, math, decimal.

    Returns:
        Name of the staging table created in db (e.g. '_pegel_staging').
        The table must have exactly the columns defined in contract.columns.
    """
    ...
```

**Stub recipe** for Phase 2 (no AI, identity transform with coercion):

```python
# .pegel/contracts/<name>/recipe.py  (stub — Phase 2)
# This is the stub recipe created when no cached recipe exists.
# Phase 3 will replace this with an AI-generated version.

def preflight(source_path: str, db) -> dict:
    path_esc = source_path.replace("'", "''")
    rel = db.execute(
        f"SELECT * FROM read_csv('{path_esc}', all_varchar=true) LIMIT 0"
    )
    headers = [d[0] for d in rel.description]
    return {"ok": True, "headers": headers}

def extract(source_path: str, db, contract) -> str:
    path_esc = source_path.replace("'", "''")
    # Build column list with coercions (German locale aware)
    col_exprs = []
    for col in contract.columns:
        expr = _coerce_column(col.name, col.type.value)
        col_exprs.append(f"{expr} AS {col.name}")

    db.execute("DROP TABLE IF EXISTS _pegel_staging")
    db.execute(f"""
        CREATE TABLE _pegel_staging AS
        SELECT {', '.join(col_exprs)}
        FROM read_csv('{path_esc}', all_varchar=true)
    """)
    return "_pegel_staging"

def _coerce_column(name: str, col_type: str) -> str:
    """Return DuckDB SQL expression for German-locale coercion."""
    n = name.replace('"', '""')
    if col_type == "float":
        # German: 1.000,50 -> 1000.50
        return f"TRY_CAST(regexp_replace(regexp_replace(\"{n}\", '[.]', '', 'g'), ',', '.') AS DOUBLE)"
    elif col_type == "int":
        return f"TRY_CAST(regexp_replace(\"{n}\", '[.]', '', 'g') AS BIGINT)"
    elif col_type == "date":
        # German: TT.MM.JJJJ
        return f"try_strptime(\"{n}\", '%d.%m.%Y')::DATE"
    elif col_type == "boolean":
        # Ja/Nein, yes/no, true/false, 1/0
        return f"CASE LOWER(\"{n}\") WHEN 'ja' THEN TRUE WHEN 'nein' THEN FALSE WHEN 'yes' THEN TRUE WHEN 'no' THEN FALSE WHEN 'true' THEN TRUE WHEN 'false' THEN FALSE WHEN '1' THEN TRUE WHEN '0' THEN FALSE ELSE NULL END"
    else:  # string, enum
        return f"\"{n}\""
```

### Pattern 3: Recipe Cache Load/Store (RCPE-04, RCPE-05)

**What:** Recipe stored as `recipe.py` in the contract directory. Metadata sidecar `recipe_meta.json` holds the cache key. On run, load metadata, compare keys, execute if hit.

```python
# pipeline/recipe.py
import importlib.util, json
from pathlib import Path

RECIPE_FILENAME = "recipe.py"
META_FILENAME = "recipe_meta.json"

def load_cached_recipe(contract_dir: Path, source_sig: str, contract_hash: str):
    """Load and return the cached recipe module if cache hit, else None."""
    meta_path = contract_dir / META_FILENAME
    recipe_path = contract_dir / RECIPE_FILENAME

    if not meta_path.exists() or not recipe_path.exists():
        return None

    meta = json.loads(meta_path.read_text(encoding="utf-8"))
    if meta.get("source_signature") != source_sig or meta.get("contract_hash") != contract_hash:
        return None  # Cache miss: structure changed

    return _load_module(recipe_path)

def save_recipe(contract_dir: Path, recipe_code: str, meta: dict) -> None:
    """Save recipe.py and recipe_meta.json atomically."""
    recipe_path = contract_dir / RECIPE_FILENAME
    meta_path = contract_dir / META_FILENAME

    # Atomic write: .tmp + rename
    tmp = recipe_path.with_suffix(".py.tmp")
    tmp.write_text(recipe_code, encoding="utf-8")
    tmp.rename(recipe_path)

    tmp2 = meta_path.with_suffix(".json.tmp")
    tmp2.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    tmp2.rename(meta_path)

def _load_module(path: Path):
    """Load a Python module from a file path using importlib."""
    spec = importlib.util.spec_from_file_location("pegel_recipe", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod
```

### Pattern 4: Validation Engine (VALD-01, VALD-02)

**What:** For each contract column, generate a SQL boolean expression that is TRUE when the constraint is violated. Combine into a single SELECT query that returns row_num, per-column fail flags, and a violations string. Works on the staging table created by `extract()`.

```python
# pipeline/validate.py
from dataclasses import dataclass, field

@dataclass
class ValidationReport:
    total_rows: int
    pass_count: int
    fail_count: int
    violations: list[dict]  # [{"row": int, "violations": str}, ...]

    @property
    def pass_rate(self) -> float:
        return self.pass_count / self.total_rows if self.total_rows else 1.0

def validate(db, staging_table: str, contract) -> ValidationReport:
    """Run row-level validation against contract constraints.

    Generates a single SQL SELECT that checks all constraints per row.
    Returns a ValidationReport with per-row failure details.
    """
    col_checks = []
    violation_cases = []

    for col in contract.columns:
        n = col.name.replace('"', '""')
        checks = _build_column_checks(n, col)
        col_checks.extend(checks)
        violation_cases.append(_build_violation_case(n, col))

    # One query: all constraint checks + violations string
    sql = f"""
    SELECT
        rowid AS row_num,
        {', '.join(col_checks) if col_checks else 'NULL AS _no_checks'},
        list_aggregate(list_filter([{', '.join(violation_cases)}], x -> x IS NOT NULL), 'string_agg', '; ') AS violations
    FROM {staging_table}
    """
    rows = db.execute(sql).fetchall()
    # ... parse into ValidationReport
```

**Per-column SQL checks:**

```python
def _build_column_checks(col_name: str, col: "ColumnContract") -> list[str]:
    checks = []
    n = col_name
    if col.required:
        checks.append(f'"{n}" IS NULL AS {n}_null_fail')
    if col.min is not None:
        checks.append(f'("{n}" < {col.min}) AS {n}_min_fail')
    if col.max is not None:
        checks.append(f'("{n}" > {col.max}) AS {n}_max_fail')
    if col.regex:
        escaped = col.regex.replace("'", "''")
        checks.append(f"NOT regexp_matches(\"{n}\", '{escaped}') AS {n}_regex_fail")
    if col.enum:
        enum_list = ", ".join(f"'{v}'" for v in col.enum)
        checks.append(f'"{n}" NOT IN ({enum_list}) AS {n}_enum_fail')
    return checks
```

**NOTE on DuckDB rowid:** DuckDB's `rowid` pseudo-column is available on base tables and materialized views but NOT on CTEs or arbitrary subqueries. The staging table is a real `CREATE TABLE` so `rowid` works correctly.

### Pattern 5: Atomic Loader (LOAD-03, LOAD-05)

**What:** All writes to the warehouse DuckDB are wrapped in `BEGIN TRANSACTION` / `COMMIT`. On any exception (including validation failure), `ROLLBACK` is called. Both append and replace modes use transactions.

```python
# pipeline/loader.py

def load(db, staging_table: str, contract, mode: str) -> int:
    """Atomically load valid rows from staging into warehouse table.

    Args:
        db: Open DuckDB connection to the warehouse.
        staging_table: Name of the staging table with validated data.
        contract: Contract defining target table and column schema.
        mode: 'append' or 'replace'.

    Returns:
        Number of rows loaded.

    Raises:
        ValueError: If mode is invalid.
        Exception: On DuckDB error — ROLLBACK has already been called.
    """
    table = contract.target.table

    db.execute("BEGIN TRANSACTION")
    try:
        if mode == "replace":
            db.execute(f"""
                CREATE OR REPLACE TABLE {_quote_table(table)} AS
                SELECT * FROM {staging_table}
            """)
        elif mode == "append":
            # CREATE TABLE IF NOT EXISTS first (idempotent schema creation)
            _ensure_table_exists(db, table, contract)
            db.execute(f"""
                INSERT INTO {_quote_table(table)}
                SELECT * FROM {staging_table}
            """)
        else:
            raise ValueError(f"Unknown load mode: {mode!r}")

        count = db.execute(
            f"SELECT COUNT(*) FROM {_quote_table(table)}"
        ).fetchone()[0]
        db.execute("COMMIT")
        return count
    except Exception:
        db.execute("ROLLBACK")
        raise
```

### Pattern 6: Run Log (CLI-06)

**What:** `pegel_runs` table in `data.duckdb`. Created with `CREATE TABLE IF NOT EXISTS` on first access. One row per run (both `pegel run` and `pegel validate`). Written after load completes (or after validation if dry-run).

```python
# Schema for run log
RUN_LOG_DDL = """
CREATE TABLE IF NOT EXISTS pegel_runs (
    run_id      VARCHAR PRIMARY KEY,
    run_at      TIMESTAMP NOT NULL,
    source_path VARCHAR NOT NULL,
    contract_name    VARCHAR NOT NULL,
    contract_version INTEGER NOT NULL,
    recipe_source    VARCHAR NOT NULL,  -- 'stub' | 'cached' | 'generated'
    mode             VARCHAR NOT NULL,  -- 'run' | 'validate'
    rows_in     INTEGER,
    rows_out    INTEGER,
    pass_count  INTEGER,
    fail_count  INTEGER,
    pass_rate   DOUBLE,
    status      VARCHAR NOT NULL        -- 'success' | 'partial' | 'failed'
)
"""

# Write run log entry
WRITE_RUN_SQL = """
INSERT INTO pegel_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""
```

### Pattern 7: Pipeline Orchestrator (CLI-02, CLI-03)

**What:** `run_pipeline()` and `validate_pipeline()` in `pipeline/runner.py` coordinate the stages. The CLI commands in `cmd_run.py` and `cmd_validate.py` are thin wrappers that call these orchestrators via `run_with_error_handling`.

```python
# pipeline/runner.py

def run_pipeline(ctx: RunContext, contract, source_path: Path) -> int:
    """Full pipeline: parse -> recipe -> validate -> load -> log.

    Returns: 0 on success, 1 if validation failures blocked the load.
    """
    # Stage 1: Parse
    parse_result = _parse_source(source_path, ctx.db_connection)

    # Stage 2: Source signature + recipe cache check
    source_sig = compute_source_signature(parse_result.headers, parse_result.row_count)
    contract_hash = compute_contract_hash(contract)
    contract_dir = get_contracts_dir(ctx.pegel_dir) / contract.name

    recipe_mod = load_cached_recipe(contract_dir, source_sig, contract_hash)
    recipe_source = "cached"
    if recipe_mod is None:
        recipe_mod = _create_stub_recipe(contract_dir, source_sig, contract_hash, contract)
        recipe_source = "stub"

    # Stage 3: Preflight + Extract (staging table)
    preflight_result = recipe_mod.preflight(str(source_path), ctx.db_connection)
    staging_table = recipe_mod.extract(str(source_path), ctx.db_connection, contract)

    # Stage 4: Validate
    report = validate(ctx.db_connection, staging_table, contract)

    # Stage 5: Load (only valid rows)
    rows_loaded = 0
    if report.pass_count > 0:
        rows_loaded = load(ctx.db_connection, staging_table, contract, contract.target.mode)

    # Stage 6: Log
    _write_run_log(ctx.db_connection, contract, source_path, recipe_source,
                   "run", parse_result.row_count, rows_loaded, report)

    return 0 if report.fail_count == 0 else 1
```

### Pattern 8: CLI Commands

```python
# cli/cmd_run.py
import typer
from pathlib import Path

def run(
    contract: str = typer.Argument(..., help="Contract name"),
    file: Path = typer.Argument(..., help="Source file path (.xlsx or .csv)"),
) -> None:
    """Run full pipeline: parse → recipe → validate → load."""
    from pegel.cli.app import run_with_error_handling
    run_with_error_handling(_run_impl, contract, file)

def _run_impl(contract_name: str, source_path: Path) -> None:
    from pegel.config import find_pegel_dir, get_db_path, get_contracts_dir
    from pegel.db.connection import ConnectionManager
    from pegel.contracts.loader import load_contract
    from pegel.pipeline.context import RunContext
    from pegel.pipeline.runner import run_pipeline

    pegel_dir = find_pegel_dir()
    contract_dir = get_contracts_dir(pegel_dir) / contract_name
    contract = load_contract(contract_dir / "contract.yaml")

    with ConnectionManager(get_db_path(pegel_dir)) as conn:
        ctx = RunContext(pegel_dir=pegel_dir, db_connection=conn,
                         contract_name=contract_name, source_path=source_path)
        exit_code = run_pipeline(ctx, contract, source_path)

    raise typer.Exit(code=exit_code)
```

### Anti-Patterns to Avoid

- **Loading rows before validation completes:** Validate ALL rows first, then load only passing rows in a single transaction. Never stream rows one-by-one with per-row commits — this loses atomicity.
- **Using `exec()` for recipe loading:** `exec()` in a dict namespace has surprising scoping for nested `def` statements. Use `importlib.util.spec_from_file_location` for proper module semantics.
- **Holding staging table across multiple DuckDB connections:** The staging table (`_pegel_staging`) lives in the current connection's session. If you close and reopen the connection between extract and validate, the table is gone. Keep one `ConnectionManager` open for the entire pipeline run.
- **Using Python string manipulation for German locale coercion:** Do it in DuckDB SQL so the vectorized engine processes all rows at once. Python row-by-row is 10-100x slower.
- **Writing run log before COMMIT:** Log the run AFTER the load transaction commits. If you log before commit and then ROLLBACK, the log shows a successful load that didn't happen.
- **Validating uniqueness in SQL for large tables:** `SELECT col, COUNT(*) ... GROUP BY col HAVING COUNT(*) > 1` on the staging table is correct but O(n log n). For Phase 2 this is fine; flag it as a known scaling concern.

---

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| German decimal/thousands coercion | Python string split/replace loop | DuckDB `regexp_replace` SQL | Vectorized over all rows; no Python per-row overhead |
| German date parsing | Python `datetime.strptime` row-by-row | DuckDB `try_strptime(val, '%d.%m.%Y')::DATE` | Handles NULLs, vectorized, consistent with rest of SQL pipeline |
| Boolean coercion from Ja/Nein | Custom Python mapping function | DuckDB `CASE LOWER(val) WHEN 'ja' THEN TRUE ...` | In-SQL, NULL-safe, consistent |
| Atomic writes | Write directly to warehouse table | DuckDB `BEGIN TRANSACTION` / `COMMIT` / `ROLLBACK` | Verified correct; prevents partial writes on exception |
| Recipe module loading | `exec()` in a dict | `importlib.util.spec_from_file_location` | Proper module namespace, correct `def` scoping |
| Row-level validation report | Multiple passes over data | Single SQL SELECT with per-column CASE expressions | One scan of staging table; result is a structured table |
| Run log storage | Separate SQLite or JSON file | DuckDB table in existing `data.duckdb` | No extra dependency; queryable with same DuckDB connection |

**Key insight:** The staging table pattern (recipe creates `_pegel_staging`, validator reads it, loader inserts from it) is the correct ETL isolation boundary. Never pass data between stages as Python lists — always via DuckDB tables.

---

## Common Pitfalls

### Pitfall 1: DuckDB `rowid` on CTEs vs Base Tables

**What goes wrong:** The validation query uses `rowid` to number rows. If you write the staging table as a CTE (`WITH staging AS (SELECT ...)`) instead of a real `CREATE TABLE`, `rowid` is unavailable and raises `Binder Error`.

**Why it happens:** DuckDB `rowid` is only available on base tables — tables created with `CREATE TABLE`. CTEs and views do not have rowids.

**How to avoid:** Always create a real staging table: `CREATE TABLE _pegel_staging AS SELECT ...`. Clean it up after the run with `DROP TABLE IF EXISTS _pegel_staging`.

**Warning signs:** `Binder Error: rowid is not available for this type of scan`.

### Pitfall 2: TRY_CAST Does Not Handle Ja/Nein

**What goes wrong:** Using `TRY_CAST(col AS BOOLEAN)` for German boolean data — it returns NULL for 'Ja', 'Nein', 'ja', 'nein'. Verified experimentally: `TRY_CAST('Ja' AS BOOLEAN)` → NULL.

**Why it happens:** DuckDB's boolean cast only recognizes 'true'/'false'/'t'/'f'/'yes'/'no'/'1'/'0' in English lowercase forms. German variants are not in DuckDB's cast list.

**How to avoid:** Use explicit `CASE LOWER(col) WHEN 'ja' THEN TRUE WHEN 'nein' THEN FALSE ...` for all boolean columns. Include both German and English forms.

**Warning signs:** Boolean columns all return NULL after coercion despite having 'Ja'/'Nein' data.

### Pitfall 3: Recipe Cache Miss on Contract Version Bump

**What goes wrong:** User edits a contract (adds a column) which bumps the version. The recipe_meta.json has the old contract_hash. The cache lookup misses. On every subsequent run, a new stub recipe is generated and cached — but the old recipe.py remains from the previous version, potentially mapping wrong columns.

**Why it happens:** If `save_recipe()` overwrites the old recipe.py without archiving it, the recipe history is lost. Worse, if the hash comparison only checks source_sig but not contract_hash, the old recipe silently runs against a new contract.

**How to avoid:** The cache key MUST include both `source_signature` AND `contract_hash`. When saving a new recipe (after cache miss), overwrite recipe.py and recipe_meta.json atomically. Consider archiving old recipe as `recipe.v{N}.py` (parallel to contract versioning).

**Warning signs:** Running `pegel run` after adding a contract column produces rows with the old column set; new column is missing or NULL.

### Pitfall 4: Staging Table Left Behind on Exception

**What goes wrong:** `extract()` creates `_pegel_staging` in the DuckDB session. If an exception occurs in the validation or load stage, `_pegel_staging` is never dropped. On the next run, `CREATE TABLE _pegel_staging AS ...` fails with "Table already exists".

**Why it happens:** DuckDB in-session tables persist for the lifetime of the connection, even across failed transactions.

**How to avoid:** Always use `CREATE OR REPLACE TABLE _pegel_staging AS ...` in the stub recipe. OR: the pipeline runner does `DROP TABLE IF EXISTS _pegel_staging` before calling `extract()` as a cleanup step.

**Warning signs:** Second `pegel run` fails with `Catalog Error: Table '_pegel_staging' already exists!`.

### Pitfall 5: Source Signature Over-specificity

**What goes wrong:** If the source signature includes file mtime, file path, or exact row_count (not bucketed), every trivially-different run of the same contract on the same source schema busts the recipe cache and forces regeneration (or stub re-creation).

**Why it happens:** The signature is designed to detect structural changes (column names, number of columns) not content changes. If content-sensitive metadata is included, the cache is useless for repeated runs of the same source format.

**How to avoid:** Source signature = SHA-256 of `sorted(headers)` + `row_count // 100 * 100`. Do NOT include: file path, mtime, exact row count, file size.

**Warning signs:** Recipe "stub" is written on every single run even for the same source file.

### Pitfall 6: run log written inside transaction scope

**What goes wrong:** If `_write_run_log()` is called inside the `BEGIN TRANSACTION` / `COMMIT` block for the data load, a ROLLBACK will also undo the log entry. The failed run has no record.

**Why it happens:** Transactional scope covers everything between BEGIN and ROLLBACK.

**How to avoid:** Write run log OUTSIDE and AFTER the load transaction — in its own short transaction or as an autocommit operation. This way, even failed runs are logged.

---

## Code Examples

Verified patterns (experimentally confirmed 2026-02-28 on DuckDB 1.4.4):

### German Locale Number Coercion

```python
# Verified: DuckDB 1.4.4
# Source: experimental verification + DuckDB docs (regexp_replace, TRY_CAST)

# In SQL (within DuckDB):
# '1.000,50' -> 1000.5
# Step 1: remove thousand separators (dots)
# Step 2: replace decimal comma with dot
# Step 3: cast to DOUBLE

sql = """
SELECT TRY_CAST(
    regexp_replace(
        regexp_replace("col", '[.]', '', 'g'),  -- remove thousand dots
        ',', '.'                                 -- replace decimal comma
    ) AS DOUBLE
) AS col
FROM staging
"""
# Result: 1.000,50 -> 1000.5 ✓
```

### German Date Coercion

```python
# Verified: DuckDB 1.4.4
# Source: DuckDB docs (strptime, dateformat)

# '15.03.2024' -> date 2024-03-15
sql = "SELECT try_strptime('15.03.2024', '%d.%m.%Y')::DATE"
# Result: datetime.date(2024, 3, 15) ✓

# try_strptime returns NULL on failure (safe for bad data):
sql = "SELECT try_strptime('not-a-date', '%d.%m.%Y')::DATE"
# Result: None (NULL) ✓
```

### Boolean Coercion (German + English)

```python
# Verified: DuckDB 1.4.4
# TRY_CAST('Ja' AS BOOLEAN) -> NULL (does NOT work)
# CASE expression required:

sql = """
CASE LOWER("col")
  WHEN 'ja' THEN TRUE WHEN 'nein' THEN FALSE
  WHEN 'yes' THEN TRUE WHEN 'no' THEN FALSE
  WHEN 'true' THEN TRUE WHEN 'false' THEN FALSE
  WHEN '1' THEN TRUE WHEN '0' THEN FALSE
  ELSE NULL
END
"""
# Results: Ja->True, Nein->False, yes->True, 1->True ✓
```

### DuckDB Transaction — Atomic Load (Verified)

```python
# Verified: DuckDB 1.4.4 — transaction ROLLBACK preserves original data
db.execute("BEGIN TRANSACTION")
try:
    db.execute(f"INSERT INTO {table} SELECT * FROM _pegel_staging")
    db.execute("COMMIT")
except Exception:
    db.execute("ROLLBACK")
    raise
# After ROLLBACK: original table data is unchanged ✓
```

### importlib Recipe Loading

```python
# Source: Python stdlib importlib docs
import importlib.util
from pathlib import Path

def _load_recipe_module(recipe_path: Path):
    spec = importlib.util.spec_from_file_location("pegel_recipe", recipe_path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

# Usage:
recipe_mod = _load_recipe_module(Path(".pegel/contracts/sales/recipe.py"))
result = recipe_mod.preflight(str(source_path), db)
staging_table = recipe_mod.extract(str(source_path), db, contract)
```

### read_csv with German locale (alternative for CSV sources)

```python
# Source: DuckDB docs — decimal_separator + thousands options
# For CSV files where DuckDB reads directly (not via recipe SQL):
sql = f"""
SELECT * FROM read_csv('{path}',
    decimal_separator=',',
    thousands='.',
    dateformat='%d.%m.%Y'
)
"""
# NOTE: This only applies when using read_csv as the source.
# In the recipe pattern, we use all_varchar=true + manual coercion SQL
# for maximum control and consistency.
```

---

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| pandas DataFrame pipeline | Pure DuckDB SQL staging tables | DuckDB 0.8+ (2023) | No 50MB+ pandas dependency; vectorized SQL is faster |
| Per-row Python coercion loop | DuckDB SQL `regexp_replace` + `try_strptime` | DuckDB 1.x | One SQL pass over all rows vs N Python calls |
| `exec(code, namespace)` for dynamic code | `importlib.util.spec_from_file_location` | Python 3.4+ (importlib standard) | Proper module semantics, correct `def` scoping |
| File-based WAL for atomicity | DuckDB native transactions | DuckDB always had transactions | Simpler; no custom WAL logic needed |

**Deprecated/outdated:**
- `pandas` as ETL layer: adds 50MB+ dependency and memory overhead; DuckDB SQL is strictly better for this use case.
- `exec(code, {})` for recipe loading: namespace dict does not properly scope function closures defined inside `def`; use `importlib` instead.

---

## Open Questions

1. **Should `pegel validate` write to the run log?**
   - What we know: CLI-06 says "every run is logged". A validate run is still a run (parse + recipe + validate).
   - What's unclear: The log schema has a `mode` column for 'run' vs 'validate'. Requirement text says "rows in/out" — for validate, `rows_out = 0` since nothing loads.
   - Recommendation: YES, log validate runs. Use `mode='validate'`, `rows_out=0`, `status='success'` if all pass, `status='partial'` if some fail. This provides a useful audit trail.

2. **Stub recipe: match source columns to contract columns by name or by position?**
   - What we know: The stub recipe is an identity transform with coercion. Phase 3 (AI) handles column name mapping. For Phase 2, the stub must work for the happy path where source column names already match the contract.
   - What's unclear: What should the stub do when a contract column name is NOT present in the source? Raise in `preflight()` or silently emit NULL?
   - Recommendation: `preflight()` checks that all required contract column names exist in source headers. If any required column is missing, raise `ValueError` with a clear message. Optional columns not found in source → emit NULL. This makes the stub fail fast and clearly for mismatched schemas.

3. **Recipe source designation for Phase 2 "stub" recipe**
   - What we know: `recipe_meta.json` has `recipe_source: "stub"`. Phase 3 will write `recipe_source: "generated"`. Cached runs (Phase 2 cache hit) use `recipe_source: "cached"`.
   - What's unclear: Is "cached" a separate value or derived from `recipe_source` being "stub" (cached stub) vs "generated" (cached generated)?
   - Recommendation: Use three distinct values: `"stub"` (first run, stub created), `"cached_stub"` (cache hit on stub), `"cached_generated"` (cache hit on AI recipe), `"generated"` (Phase 3 AI call made). This gives precise observability in the run log.

---

## Validation Architecture

### Test Framework

| Property | Value |
|----------|-------|
| Framework | pytest 9.0.2 |
| Config file | `pyproject.toml` → `[tool.pytest.ini_options]` `testpaths = ["tests"]` |
| Quick run command | `uv run pytest tests/unit/test_<module>.py -x -q` |
| Full suite command | `uv run pytest tests/ -x -q` |
| Current baseline | 86 tests passing |

### Phase Requirements → Test Map

| Req ID | Behavior | Test Type | Automated Command | File Exists? |
|--------|----------|-----------|-------------------|-------------|
| INGT-05 | `1.000,50` coerced to float 1000.5 | unit | `uv run pytest tests/unit/test_coerce.py -x -q` | Wave 0 |
| INGT-06 | `15.03.2024` coerced to DATE 2024-03-15 | unit | `uv run pytest tests/unit/test_coerce.py -x -q` | Wave 0 |
| INGT-07 | `Ja`/`Nein` coerced to True/False | unit | `uv run pytest tests/unit/test_coerce.py -x -q` | Wave 0 |
| INGT-08 | Source signature: same headers+bucket → same sig | unit | `uv run pytest tests/unit/test_recipe.py -x -q` | Wave 0 |
| RCPE-02 | Stub recipe has `preflight()` and `extract()` functions | unit | `uv run pytest tests/unit/test_recipe.py -x -q` | Wave 0 |
| RCPE-03 | `extract()` creates DuckDB table, no pandas | unit | `uv run pytest tests/unit/test_recipe.py -x -q` | Wave 0 |
| RCPE-04 | `save_recipe()` writes recipe.py + recipe_meta.json atomically | unit | `uv run pytest tests/unit/test_recipe.py -x -q` | Wave 0 |
| RCPE-05 | Second run hits cache, `load_cached_recipe()` returns module | unit | `uv run pytest tests/unit/test_recipe.py -x -q` | Wave 0 |
| VALD-01 | Required NULL, type, min/max, regex, enum constraints checked | unit | `uv run pytest tests/unit/test_validate.py -x -q` | Wave 0 |
| VALD-02 | ValidationReport has per-row violation strings | unit | `uv run pytest tests/unit/test_validate.py -x -q` | Wave 0 |
| VALD-03 | `pegel validate` prints report, no rows loaded | integration | `uv run pytest tests/unit/test_pipeline.py -x -q` | Wave 0 |
| LOAD-03 | Append mode: existing rows preserved + new rows added | unit | `uv run pytest tests/unit/test_loader.py -x -q` | Wave 0 |
| LOAD-03 | Replace mode: existing rows replaced by new rows | unit | `uv run pytest tests/unit/test_loader.py -x -q` | Wave 0 |
| LOAD-05 | Failed load does not corrupt existing data (ROLLBACK) | unit | `uv run pytest tests/unit/test_loader.py -x -q` | Wave 0 |
| CLI-02 | `pegel run` exits 0 on success, 1 on validation failure | integration | `uv run pytest tests/unit/test_pipeline.py -x -q` | Wave 0 |
| CLI-03 | `pegel validate` exits 0, no rows in warehouse after | integration | `uv run pytest tests/unit/test_pipeline.py -x -q` | Wave 0 |
| CLI-06 | Run log row written with correct fields after each run | unit | `uv run pytest tests/unit/test_loader.py -x -q` | Wave 0 |

### Sampling Rate

- **Per task commit:** `uv run pytest tests/unit/test_<new_module>.py -x -q`
- **Per wave merge:** `uv run pytest tests/ -x -q`
- **Phase gate:** Full suite green (86+ tests) before `/gsd:verify-work`

### Wave 0 Gaps

All listed test files are new — none exist yet. Required before implementation begins:

- [ ] `tests/unit/test_coerce.py` — covers INGT-05, INGT-06, INGT-07 (coercion SQL expressions)
- [ ] `tests/unit/test_recipe.py` — covers INGT-08, RCPE-02, RCPE-03, RCPE-04, RCPE-05
- [ ] `tests/unit/test_validate.py` — covers VALD-01, VALD-02
- [ ] `tests/unit/test_loader.py` — covers LOAD-03, LOAD-05, CLI-06
- [ ] `tests/unit/test_pipeline.py` — covers VALD-03, CLI-02, CLI-03 (integration)

Existing `tests/conftest.py` already has `sample_contract_dict` and `sample_contract_yaml` fixtures. Extend it with:
- `in_memory_db` fixture → `duckdb.connect(':memory:')`
- `sample_contract` fixture → `Contract.model_validate(sample_contract_dict)`
- `tmp_pegel_dir` fixture → temporary `.pegel/` directory with contracts/ layout

---

## Sources

### Primary (HIGH confidence)

- `/websites/duckdb_stable` (Context7) — `strptime`, `try_strptime`, `regexp_replace`, `TRY_CAST`, `BEGIN TRANSACTION/COMMIT/ROLLBACK`, `CREATE OR REPLACE TABLE`, `decimal_separator` + `thousands` CSV options
- DuckDB 1.4.4 experimental verification — German locale coercion, boolean coercion, transaction atomicity, `rowid` on staging tables — all tested in-process 2026-02-28
- Python stdlib docs — `importlib.util.spec_from_file_location`, `hashlib.sha256`
- Phase 1 codebase — `RunContext`, `ConnectionManager`, `Contract` models, `load_contract`, `parse_excel`/`parse_csv`, `ParseResult`, `run_with_error_handling`, `EXIT_*` constants, project layout

### Secondary (MEDIUM confidence)

- DuckDB docs: https://duckdb.org/docs/stable/sql/functions/dateformat — `strptime`/`try_strptime` format strings
- DuckDB docs: https://duckdb.org/docs/stable/data/csv/overview — `decimal_separator`, `thousands` CSV options
- DuckDB docs: https://duckdb.org/docs/stable/sql/statements/transactions — `BEGIN TRANSACTION`, `COMMIT`, `ROLLBACK`

### Tertiary (LOW confidence)

- None — all key claims experimentally verified or sourced from official docs.

---

## Metadata

**Confidence breakdown:**
- German locale coercion (INGT-05/06/07): HIGH — experimentally verified in DuckDB 1.4.4 with actual SQL execution
- Recipe interface design (RCPE-02/03): HIGH — pattern is straightforward Python module loading; `importlib` stdlib
- Recipe caching (RCPE-04/05): HIGH — file-based `.py` + `.json` sidecar is simple and well-understood
- Atomic loading (LOAD-05): HIGH — DuckDB `BEGIN/ROLLBACK` experimentally verified to preserve original data
- Validation engine (VALD-01/02): HIGH — DuckDB SQL `CASE` and boolean expressions are standard SQL
- Run log (CLI-06): HIGH — DuckDB table with `uuid4` primary key, standard SQL INSERT
- Architecture: HIGH — follows Phase 1 patterns (RunContext, ConnectionManager, run_with_error_handling)

**Research date:** 2026-02-28
**Valid until:** 2026-03-30 (DuckDB 1.4.4 APIs are stable; re-verify if DuckDB version bumps above 1.4.x)
