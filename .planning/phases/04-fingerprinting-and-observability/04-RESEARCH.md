# Phase 4: Fingerprinting & Observability - Research

**Researched:** 2026-03-01
**Domain:** Data fingerprinting, CLI observability, MotherDuck cloud DuckDB
**Confidence:** HIGH

<user_constraints>
## User Constraints (from CONTEXT.md)

### Locked Decisions

**Drift response behavior:**
- Default mode is **warn**: print drift warnings but continue loading
- Per-column mode configurable: `strict` (block entire run), `warn` (flag but load), `off` (skip)
- If any `strict` column drifts beyond threshold, the **entire run fails** (no partial load — consistent with atomic loading philosophy)
- Drift warnings displayed as **inline summary lines** after the run completes, e.g. `Drift: column "revenue" null_rate 2% → 15% (Δ+13pp)`
- Three metrics tracked: **null rate**, **cardinality**, **format patterns** (no value distribution — too noisy)

**Fingerprint lifecycle:**
- Baseline **auto-created on first successful load** — no separate command needed
- Baseline is **fixed until explicitly reset** — no rolling averages
- Reset via a `pegel fingerprint reset <contract>` command (or similar)
- Fingerprints stored in a **DuckDB table** (`pegel_fingerprints`) alongside the run log — consistent with `pegel_runs` pattern
- Per-column fingerprint mode configured **in contract YAML** via optional `fingerprint` field per column (default: `warn` if omitted)

**CLI output design:**
- `pegel recipe inspect <contract>`: Rich panel with metadata (generated date, model, source signature, recipe source) + first ~50 lines of recipe code. `--full` flag for complete code dump
- `pegel status <contract>`: Dashboard showing contract version, recipe state (cached/stale/missing), fingerprint baseline age, last 5 runs as compact table (date, status, rows in/out, pass rate)
- `pegel status` (no contract): Project-wide overview listing all contracts with their status
- Both commands support `--json` flag for machine-readable output (CI/pipeline use)

**MotherDuck connection:**
- New optional `target.database` field in contract YAML: `md:my_database` for MotherDuck, `./custom.duckdb` for custom local, omit for default `.pegel/data.duckdb`
- One target per contract — either local DuckDB or MotherDuck, not dual-write
- Authentication via **MOTHERDUCK_TOKEN** environment variable (standard MotherDuck pattern, picked up by DuckDB extension automatically)
- No pegel-specific auth logic needed

### Claude's Discretion

- Drift threshold defaults (percentage points for null rate, cardinality change ratios)
- Fingerprint table schema design
- `fingerprint reset` command naming and flags
- Rich formatting details for inspect and status output
- How to handle fingerprinting when target is MotherDuck (same table, just remote)

### Deferred Ideas (OUT OF SCOPE)

None — discussion stayed within phase scope
</user_constraints>

<phase_requirements>
## Phase Requirements

| ID | Description | Research Support |
|----|-------------|-----------------|
| VALD-04 | System maintains column fingerprints (value distributions, format patterns, cardinality, null rates) | stats.py already computes null_rate, unique_count, detected_format — fingerprint table (DDL pattern from pegel_runs) stores these per-column baselines |
| VALD-05 | System compares incoming data against stored fingerprints and flags deviations beyond configurable thresholds | compute_column_stats() output compared against pegel_fingerprints rows; threshold logic is pure Python arithmetic; drift check runs post-validation pre-load in runner.py |
| VALD-06 | User can configure fingerprint mode per column: strict (block), warn (flag but load), off (skip) | ColumnContract already has optional `validation: ConstraintSpec` with `fingerprint: str = "warn"` — just needs to be surfaced directly on ColumnContract or read from ConstraintSpec |
| LOAD-02 | System supports MotherDuck connection for cloud DuckDB | ConnectionManager takes str — pass `md:my_db` directly to duckdb.connect(); MOTHERDUCK_TOKEN env var picked up automatically; TargetSpec needs a `database` field |
| CLI-04 | `pegel recipe inspect <contract>` shows cached recipe code and metadata | recipe_meta.json already exists (source_sig, created_at, recipe_source, column_mapping); Rich Panel + Syntax for code display; typer subcommand in cmd_recipe.py |
| CLI-05 | `pegel status <contract>` shows contract info, recipe state, and recent run history | pegel_runs already has all required data; Rich Table for history; new cmd_status.py following existing cmd_*.py pattern |
</phase_requirements>

---

## Summary

Phase 4 closes the v0.1 feature set with three distinct workstreams: (1) column fingerprinting and drift detection, (2) two new read-only CLI inspection commands, and (3) MotherDuck cloud storage support. All three have strong foundations in the existing code — the only net-new infrastructure is the `pegel_fingerprints` DuckDB table and the drift comparison logic itself.

The fingerprinting workstream is the most complex. `stats.py` already computes the three required metrics (null_rate, unique_count as cardinality proxy, detected_format) for the AI recipe context, so the fingerprint system reuses these computations rather than building separate infrastructure. The drift check hooks into `runner.py` between the validate and load steps. Per-column mode (`strict`/`warn`/`off`) is already stubbed in `ConstraintSpec.fingerprint` — it just needs to be wired up and respected at runtime.

MotherDuck support is the simplest workstream. `ConnectionManager` already accepts any string and passes it to `duckdb.connect()`. Passing `md:my_database` works without code changes to the connection layer — only `config.py`'s `get_db_path()` and the `TargetSpec` model need to be updated to support a `database` field that overrides the default local path. Authentication is handled entirely by the DuckDB extension via `MOTHERDUCK_TOKEN` env var.

The CLI commands are mechanical: `pegel recipe inspect` reads `recipe.py` + `recipe_meta.json` from the contract directory (already written by `recipe.py`), and `pegel status` queries `pegel_runs` (already populated). Both follow the established `cmd_*.py` pattern registered in `app.py`.

**Primary recommendation:** Implement in this order — (1) fingerprint table DDL + fingerprint computation hook, (2) drift comparison + mode enforcement, (3) fingerprint reset command, (4) MotherDuck TargetSpec, (5) CLI inspect command, (6) CLI status command. Each is independently testable.

---

## Standard Stack

### Core

| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| duckdb | 1.4.4 (installed) | Fingerprint table storage + MotherDuck connection | Already the warehouse backend; `md:` prefix supported natively |
| rich | 14.3.3 (installed) | Panel, Syntax, Table output for inspect/status | Already used for spinner and validation table output |
| typer | 0.24.1 (installed) | New CLI subcommands | Already the CLI framework |
| pydantic | 2.12.5 (installed) | Contract model extension (database field on TargetSpec) | Already validates contract YAML |

### Supporting

| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| json (stdlib) | — | Read recipe_meta.json | Already used in recipe.py |
| datetime (stdlib) | — | Age computation for fingerprint baseline | Fingerprint baseline age display in status |

### Alternatives Considered

| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| DuckDB table for fingerprints | JSON file on disk | DuckDB table is consistent with pegel_runs pattern; JSON file would be simpler but diverges from established storage convention |
| Rich Panel + Syntax for inspect | Plain typer.echo | Rich gives syntax highlighting and structured metadata display; plain echo is simpler but harder to read |

**Installation:** No new dependencies. All required libraries are already in `pyproject.toml`.

---

## Architecture Patterns

### Recommended Project Structure

New files for this phase:

```
src/pegel/
├── pipeline/
│   └── fingerprint.py       # New: DDL, compute, compare, store fingerprints
├── cli/
│   ├── cmd_recipe.py        # New: `pegel recipe inspect`
│   ├── cmd_status.py        # New: `pegel status`
│   └── cmd_fingerprint.py   # New: `pegel fingerprint reset`
```

Modified files:

```
src/pegel/
├── contracts/
│   └── models.py            # Add fingerprint field directly to ColumnContract
├── config.py                # get_db_path() → get_db_connection_string() to support md:
├── pipeline/
│   └── runner.py            # Hook fingerprint check + update into run_pipeline()
├── cli/
│   └── app.py               # Register three new subcommands
```

### Pattern 1: Fingerprint Table (mirrors pegel_runs)

**What:** A `pegel_fingerprints` table in the warehouse DuckDB (or MotherDuck) stores per-column baseline snapshots. One row per (contract_name, column_name) — overwritten on reset.

**When to use:** Created idempotently on first run, populated after first successful load, read on every subsequent run before load.

**Schema recommendation:**

```python
# Source: derived from pegel_runs DDL pattern in loader.py
FINGERPRINT_DDL = """
CREATE TABLE IF NOT EXISTS pegel_fingerprints (
    contract_name    VARCHAR NOT NULL,
    column_name      VARCHAR NOT NULL,
    null_rate        DOUBLE NOT NULL,
    cardinality      INTEGER NOT NULL,
    detected_format  VARCHAR NOT NULL,
    row_count        INTEGER NOT NULL,
    captured_at      TIMESTAMP NOT NULL,
    PRIMARY KEY (contract_name, column_name)
)
"""
```

Note: DuckDB supports `PRIMARY KEY` on `CREATE TABLE IF NOT EXISTS`. Using `INSERT OR REPLACE` (DuckDB: `INSERT INTO ... ON CONFLICT DO UPDATE`) for upsert on reset.

### Pattern 2: Drift Check Hook in runner.py

**What:** After `_execute_with_retry()` succeeds and before `load_to_warehouse()`, call a drift check function. Returns a list of drift warnings. On `strict` violation, raise an exception to trigger the existing ROLLBACK path.

**When to use:** Every `run_pipeline()` call after the first (when a baseline exists).

**Example:**

```python
# In runner.py run_pipeline(), after _execute_with_retry, before load_to_warehouse

from pegel.pipeline.fingerprint import check_drift, update_fingerprint_baseline

drift_warnings, drift_blocked = check_drift(db, "_pegel_staging", contract)
if drift_blocked:
    # Mirrors failed load behavior — status_str = "failed", no load
    raise RuntimeError("Drift detected in strict columns — load blocked")

# ... load_to_warehouse() ...

# After successful load, update fingerprint baseline
update_fingerprint_baseline(db, "_pegel_staging", contract)
```

### Pattern 3: MotherDuck Connection String Passthrough

**What:** `ConnectionManager` already calls `duckdb.connect(self._db_path)`. Passing `md:my_database` as the path string connects to MotherDuck automatically. The DuckDB MotherDuck extension loads transparently when `md:` prefix is detected.

**When to use:** When `contract.target.database` starts with `md:`.

**Authentication:** `MOTHERDUCK_TOKEN` env var is read automatically by the DuckDB extension — no pegel code needed. (Verified: MotherDuck docs state "if an environment variable named `motherduck_token` is set, it will be used automatically.")

**Connection string options (HIGH confidence, verified from MotherDuck official docs):**

```python
# Method 1: env var only (recommended — no credentials in code)
# Set MOTHERDUCK_TOKEN=<token> in environment
conn = duckdb.connect("md:my_database")

# Method 2: token in config dict (programmatic use)
conn = duckdb.connect("md:my_database", config={"motherduck_token": "<token>"})

# Method 3: token in connection string (less preferred)
conn = duckdb.connect("md:my_database?motherduck_token=<token>")
```

Note: The env var name is `motherduck_token` (lowercase) per MotherDuck docs, not `MOTHERDUCK_TOKEN`. The CONTEXT.md uses the uppercased form which is a common convention, but DuckDB reads the lowercase form. Python `os.environ` lookups are case-sensitive on Linux/macOS — this may need verification. The safe approach is to document that both forms work depending on how DuckDB loads extensions, or to read `MOTHERDUCK_TOKEN` and pass it via `config=` dict.

### Pattern 4: TargetSpec database Field

**What:** Extend `TargetSpec` with an optional `database` field. When present, use it as the DuckDB connection string (overrides the default `.pegel/data.duckdb`). When absent, use default local path.

**Example:**

```python
# In models.py
class TargetSpec(BaseModel):
    table: str
    mode: str = "append"
    connection: str = "local"
    warehouse: str = "duckdb"
    database: Optional[str] = None  # New: "md:my_db" or "./custom.duckdb"
```

```python
# In cmd_run.py _run_impl(), replace:
#   ConnectionManager(get_db_path(pegel_dir))
# with:
#   ConnectionManager(resolve_db_path(pegel_dir, contract))
#
# New helper in config.py:
def resolve_db_path(pegel_dir: Path, contract: Contract) -> str | Path:
    if contract.target.database:
        return contract.target.database  # md:... or ./custom.duckdb
    return get_db_path(pegel_dir)       # default .pegel/data.duckdb
```

### Pattern 5: CLI Commands (following established cmd_*.py pattern)

**What:** New Typer command functions in separate `cmd_*.py` files, registered in `app.py` via `app.command()`. For `recipe inspect`, use a Typer group (`recipe_app = typer.Typer()`).

**Example — recipe inspect command structure:**

```python
# src/pegel/cli/cmd_recipe.py
import typer
recipe_app = typer.Typer(name="recipe", help="Recipe management commands.")

@recipe_app.command("inspect")
def inspect(
    contract: str = typer.Argument(..., help="Contract name"),
    full: bool = typer.Option(False, "--full", help="Show complete recipe code"),
    json_output: bool = typer.Option(False, "--json", help="Machine-readable JSON output"),
) -> None:
    ...

# In app.py:
app.add_typer(recipe_app)
```

**For status command:**

```python
# src/pegel/cli/cmd_status.py
@app.command()
def status(
    contract: Optional[str] = typer.Argument(None, help="Contract name (omit for all)"),
    json_output: bool = typer.Option(False, "--json", help="Machine-readable JSON output"),
) -> None:
    ...
```

**Rich Panel + Syntax for inspect output:**

```python
# Source: rich readthedocs (verified)
from rich.console import Console
from rich.panel import Panel
from rich.syntax import Syntax
from rich.table import Table

console = Console()

# Metadata panel
meta_table = Table.grid(padding=(0, 2))
meta_table.add_column(style="bold")
meta_table.add_column()
meta_table.add_row("Generated:", meta["created_at"])
meta_table.add_row("Source:", meta["recipe_source"])
meta_table.add_row("Source sig:", meta["source_signature"])
console.print(Panel(meta_table, title="Recipe Metadata"))

# Code panel (first 50 lines or full)
lines = code.splitlines()
snippet = "\n".join(lines[:50]) if not full else code
syntax = Syntax(snippet, "python", line_numbers=True, theme="monokai")
console.print(Panel(syntax, title="recipe.py"))
```

### Pattern 6: Fingerprint Mode on ColumnContract

**What:** Add `fingerprint` field directly to `ColumnContract` (not buried in `ConstraintSpec`) for ergonomic YAML authoring.

**Example contract YAML:**

```yaml
columns:
  - name: revenue_eur
    type: float
    fingerprint: strict   # block entire run if drift exceeds threshold
  - name: region
    type: string
    fingerprint: warn     # default — warn but load
  - name: notes
    type: string
    fingerprint: off      # skip fingerprinting for this column
```

**Model change:**

```python
# In models.py, on ColumnContract:
fingerprint: str = "warn"  # strict | warn | off

@field_validator("fingerprint")
@classmethod
def fingerprint_mode_valid(cls, v: str) -> str:
    if v not in ("strict", "warn", "off"):
        raise ValueError(f"fingerprint must be 'strict', 'warn', or 'off', got '{v}'")
    return v
```

Note: `ConstraintSpec` already has `fingerprint: str = "warn"`. Adding it directly to `ColumnContract` is cleaner for YAML authoring. The `ConstraintSpec.fingerprint` field can be deprecated or removed — it was a Phase 4+ stub.

### Anti-Patterns to Avoid

- **Storing fingerprints in a JSON file alongside contract:** Diverges from the `pegel_runs` storage convention. Loses the ability to query fingerprint history with SQL. The DuckDB table approach is consistent and enables future analytics.
- **Rolling average baselines:** User explicitly rejected this. Baseline is fixed until explicitly reset via `pegel fingerprint reset`.
- **Partial load on strict drift:** When a `strict` column drifts, the entire run must fail (no rows loaded). This matches the atomic load philosophy. Don't load partial results.
- **Checking drift before validation:** Drift check runs on the extracted/validated staging data (after the sandbox), not on raw source data. This ensures we compare apples-to-apples against the contract-typed output.
- **Fingerprinting the raw source stats directly from stats.py:** `stats.py` operates on raw source (all_varchar=True). Fingerprinting should operate on the post-transform staging table to capture what was actually loaded, not the raw input format.

---

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| MotherDuck auth | Custom token injection logic | `MOTHERDUCK_TOKEN` env var + duckdb.connect(`md:`) | DuckDB extension handles auth automatically; pegel needs zero auth code |
| Fingerprint persistence | File-based JSON storage | DuckDB `pegel_fingerprints` table | Consistent with `pegel_runs` pattern; queryable; transactional |
| Rich terminal formatting | Custom ANSI escape sequences | `rich.Panel`, `rich.Syntax`, `rich.Table` | Already in dependencies; handles terminal width, color depth, Windows |
| Typer subcommand groups | Custom argument parsing | `typer.Typer()` + `app.add_typer()` | Standard Typer pattern; handles help text, completion |

**Key insight:** The `md:` prefix in a duckdb.connect() call is the entire MotherDuck integration. No SDK, no client library, no auth wrapper. Pass the string through `ConnectionManager` unchanged.

---

## Common Pitfalls

### Pitfall 1: env var name case sensitivity (MOTHERDUCK_TOKEN vs motherduck_token)

**What goes wrong:** MotherDuck docs refer to `motherduck_token` (lowercase) as the env var the DuckDB extension reads. The CONTEXT.md uses `MOTHERDUCK_TOKEN` (uppercase, conventional shell style). On case-sensitive filesystems, `os.environ.get("motherduck_token")` and `os.environ.get("MOTHERDUCK_TOKEN")` return different results.

**Why it happens:** DuckDB's internal extension reads its own env var — it may check only the exact case it was built with.

**How to avoid:** In pegel CLI error messages and docs, document `MOTHERDUCK_TOKEN` (uppercase) as the expected env var name. When passing token via `config={"motherduck_token": token}` programmatically, read from `os.environ.get("MOTHERDUCK_TOKEN") or os.environ.get("motherduck_token")` to cover both. The integration test for MotherDuck must be skipped unless the token is set (same pattern as the existing AI recipe test skip).

**Warning signs:** Connection raises `duckdb.duckdb.IOException` or extension load error when token is set but in wrong case.

### Pitfall 2: Fingerprinting on the right table

**What goes wrong:** Computing fingerprints from `stats.py` (which reads raw source via `read_csv(all_varchar=True)`) gives null rates and cardinality of the *raw string* values, not the post-transform typed values in `_pegel_staging`. A column with `type: float` would show 0% null rate from the raw source (all values present as strings) but 20% null rate from staging (coercion failures become NULLs).

**Why it happens:** `stats.py` was built for AI recipe context (pre-transform). Fingerprinting is a post-transform concern.

**How to avoid:** In `fingerprint.py`, compute stats directly against `_pegel_staging` using DuckDB queries (same aggregate SQL pattern as `stats.py` but against the staging table). Do not call `compute_column_stats()` for fingerprinting — write new functions that query the staging table.

**Warning signs:** Null rate in fingerprint baseline is always 0 for numeric columns, or doesn't reflect coercion failures.

### Pitfall 3: Fingerprint table in MotherDuck vs local

**What goes wrong:** If the contract uses `md:my_database` as target, `pegel_fingerprints` needs to exist in MotherDuck, not in the local `.pegel/data.duckdb`. The `ConnectionManager` used in `run_pipeline()` is the warehouse connection — if that's MotherDuck, the fingerprint DDL runs against MotherDuck. This is correct behavior, but tests must not accidentally connect to MotherDuck.

**Why it happens:** `pegel_fingerprints` (like `pegel_runs`) lives in the same DuckDB connection that's the warehouse. When warehouse is MotherDuck, both tables live remotely.

**How to avoid:** Tests use in-memory DuckDB (no `md:` prefix). MotherDuck integration test is guarded by `pytest.mark.skipif(not os.environ.get("MOTHERDUCK_TOKEN"), ...)`. In production, the behavior is correct by construction — fingerprints follow the warehouse.

### Pitfall 4: pegel_runs table missing for status command

**What goes wrong:** `pegel status <contract>` queries `pegel_runs` to show run history. If the user has never run the pipeline, the table doesn't exist, causing a DuckDB error on the SELECT.

**Why it happens:** `pegel_runs` is created lazily on first `write_run_log()` call. `pegel status` reads before any run has happened.

**How to avoid:** In `cmd_status.py`, call `ensure_run_log_table(db)` before querying, mirroring the existing pattern in `write_run_log()`. Then `SELECT ... FROM pegel_runs` returns 0 rows gracefully.

### Pitfall 5: Strict mode drift must block the entire run atomically

**What goes wrong:** If drift check raises after partial data has been written to the warehouse, data integrity is violated.

**Why it happens:** Drift check runs before `load_to_warehouse()` — before any write to the warehouse table. The staging table is in-memory and contains only the candidate data. If drift is detected in a `strict` column, the run fails before `BEGIN TRANSACTION` in `load_to_warehouse()`.

**How to avoid:** The architecture guarantees atomicity by design — drift check happens before any warehouse write. Ensure `status_str = "failed"` is set correctly in the `finally` block when drift raises, so the run log records the failure reason.

### Pitfall 6: Typer subcommand group for `recipe inspect`

**What goes wrong:** Registering `recipe inspect` as a flat `pegel recipe-inspect` command instead of a proper subcommand group (`pegel recipe inspect`).

**Why it happens:** Typer's `app.add_typer()` for subcommand groups requires a separate `Typer()` instance, not just `@app.command()`.

**How to avoid:**

```python
# In app.py:
from pegel.cli.cmd_recipe import recipe_app
app.add_typer(recipe_app)  # Enables: pegel recipe inspect <contract>
```

If a future `pegel recipe reset` is needed, it can be added to `recipe_app` without touching `app.py`.

---

## Code Examples

Verified patterns from official sources:

### Fingerprint DDL (pegel_runs pattern, adapted)

```python
# Source: derived from existing loader.py RUN_LOG_DDL pattern
FINGERPRINT_DDL = """
CREATE TABLE IF NOT EXISTS pegel_fingerprints (
    contract_name    VARCHAR NOT NULL,
    column_name      VARCHAR NOT NULL,
    null_rate        DOUBLE NOT NULL,
    cardinality      INTEGER NOT NULL,
    detected_format  VARCHAR NOT NULL,
    row_count        INTEGER NOT NULL,
    captured_at      TIMESTAMP NOT NULL,
    PRIMARY KEY (contract_name, column_name)
)
"""

def ensure_fingerprint_table(db: duckdb.DuckDBPyConnection) -> None:
    db.execute(FINGERPRINT_DDL)
```

### Fingerprint Computation from Staging Table

```python
# Source: adapted from stats.py compute_column_stats pattern
def compute_staging_fingerprint(
    db: duckdb.DuckDBPyConnection,
    staging_table: str,
    column_name: str,
) -> dict:
    """Compute null_rate, cardinality, detected_format from staging table."""
    safe = column_name.replace('"', '""')
    quoted = f'"{safe}"'

    agg = db.execute(
        f"SELECT "
        f"  COUNT(*) AS total, "
        f"  COUNT({quoted}) AS non_null, "
        f"  COUNT(DISTINCT {quoted}) AS cardinality "
        f"FROM {staging_table}"
    ).fetchone()

    total, non_null, cardinality = agg
    null_rate = (total - non_null) / total if total > 0 else 0.0

    # Sample values for format detection (reuse stats.py _detect_format)
    samples = db.execute(
        f"SELECT DISTINCT CAST({quoted} AS VARCHAR) "
        f"FROM {staging_table} WHERE {quoted} IS NOT NULL LIMIT 5"
    ).fetchall()
    sample_values = [r[0] for r in samples]
    detected_format = _detect_format(sample_values)  # import from stats.py

    return {
        "null_rate": null_rate,
        "cardinality": cardinality,
        "detected_format": detected_format,
        "row_count": total,
    }
```

### Drift Comparison Logic

```python
# Threshold defaults (Claude's discretion — reasonable starting points)
DEFAULT_NULL_RATE_THRESHOLD_PP = 10    # 10 percentage points
DEFAULT_CARDINALITY_RATIO_THRESHOLD = 0.5  # 50% change ratio

def check_drift(
    db: duckdb.DuckDBPyConnection,
    staging_table: str,
    contract: Contract,
) -> tuple[list[str], bool]:
    """Compare staging data against stored fingerprint baseline.

    Returns (warnings, blocked) where blocked=True if any strict column drifted.
    """
    baselines = load_fingerprint_baseline(db, contract.name)
    if not baselines:
        return [], False  # No baseline yet — first run

    warnings = []
    blocked = False

    for col in contract.columns:
        mode = col.fingerprint  # "strict" | "warn" | "off"
        if mode == "off":
            continue
        baseline = baselines.get(col.name)
        if baseline is None:
            continue

        current = compute_staging_fingerprint(db, staging_table, col.name)

        # Check null_rate drift (in percentage points)
        null_delta_pp = abs(current["null_rate"] - baseline["null_rate"]) * 100
        if null_delta_pp > DEFAULT_NULL_RATE_THRESHOLD_PP:
            msg = (
                f'Drift: column "{col.name}" null_rate '
                f'{baseline["null_rate"]:.0%} → {current["null_rate"]:.0%} '
                f'(Δ+{null_delta_pp:.0f}pp)'
            )
            warnings.append(msg)
            if mode == "strict":
                blocked = True

        # Check cardinality drift (ratio)
        if baseline["cardinality"] > 0:
            card_ratio = abs(current["cardinality"] - baseline["cardinality"]) / baseline["cardinality"]
            if card_ratio > DEFAULT_CARDINALITY_RATIO_THRESHOLD:
                msg = (
                    f'Drift: column "{col.name}" cardinality '
                    f'{baseline["cardinality"]} → {current["cardinality"]} '
                    f'({card_ratio:.0%} change)'
                )
                warnings.append(msg)
                if mode == "strict":
                    blocked = True

        # Check format drift
        if current["detected_format"] != baseline["detected_format"]:
            msg = (
                f'Drift: column "{col.name}" format '
                f'"{baseline["detected_format"]}" → "{current["detected_format"]}"'
            )
            warnings.append(msg)
            if mode == "strict":
                blocked = True

    return warnings, blocked
```

### MotherDuck Connection (verified from official docs)

```python
# Source: motherduck.com/docs/key-tasks/authenticating-and-connecting-to-motherduck
import duckdb

# Simple: env var MOTHERDUCK_TOKEN is auto-read by DuckDB extension
conn = duckdb.connect("md:my_database")

# Explicit token (for testing or programmatic auth):
conn = duckdb.connect("md:my_database", config={"motherduck_token": token})
```

### Rich Panel for recipe inspect

```python
# Source: rich.readthedocs.io (verified)
from rich.console import Console
from rich.panel import Panel
from rich.syntax import Syntax
from rich.table import Table

console = Console()

# Metadata section
meta_grid = Table.grid(padding=(0, 2))
meta_grid.add_column(style="dim")
meta_grid.add_column()
meta_grid.add_row("Generated:", meta["created_at"])
meta_grid.add_row("Recipe source:", meta["recipe_source"])
meta_grid.add_row("Source signature:", meta["source_signature"])
meta_grid.add_row("Contract hash:", meta["contract_hash"])
console.print(Panel(meta_grid, title=f"[bold]Recipe: {contract_name}[/bold]", border_style="blue"))

# Code section
lines = code.splitlines()
displayed = code if full else "\n".join(lines[:50])
if not full and len(lines) > 50:
    displayed += f"\n\n... ({len(lines) - 50} more lines — use --full to show all)"
syntax = Syntax(displayed, "python", line_numbers=True, theme="monokai")
console.print(Panel(syntax, title="recipe.py", border_style="dim"))
```

### Upsert fingerprint baseline (DuckDB INSERT OR REPLACE)

```python
# DuckDB supports INSERT OR REPLACE INTO (SQLite-compatible syntax)
# Source: duckdb.org docs (verified — DuckDB supports this syntax)
def save_fingerprint_row(db, contract_name, col_name, stats):
    db.execute(
        """
        INSERT INTO pegel_fingerprints
            (contract_name, column_name, null_rate, cardinality, detected_format, row_count, captured_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT (contract_name, column_name) DO UPDATE SET
            null_rate       = excluded.null_rate,
            cardinality     = excluded.cardinality,
            detected_format = excluded.detected_format,
            row_count       = excluded.row_count,
            captured_at     = excluded.captured_at
        """,
        [contract_name, col_name, stats["null_rate"], stats["cardinality"],
         stats["detected_format"], stats["row_count"],
         datetime.datetime.now(datetime.timezone.utc)]
    )
```

---

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| Manual MotherDuck auth via SDK | `md:` prefix in `duckdb.connect()` + `motherduck_token` env var | DuckDB 0.8+ | Zero auth code in pegel; DuckDB extension handles everything |
| Fingerprinting as separate CLI step | Auto-fingerprint on every successful load | Design decision | No user burden; fingerprints are always fresh |

---

## Open Questions

1. **env var casing: `MOTHERDUCK_TOKEN` vs `motherduck_token`**
   - What we know: MotherDuck docs say `motherduck_token` (lowercase); CONTEXT.md says `MOTHERDUCK_TOKEN` (uppercase); duckdb.connect() `config=` dict key is `motherduck_token` (lowercase)
   - What's unclear: Whether the DuckDB extension's internal env var lookup is case-sensitive on macOS/Linux, and which exact casing it reads from the environment
   - Recommendation: Support both in error messages. When surfacing auth errors (e.g., "set MOTHERDUCK_TOKEN environment variable"), use uppercase for conventional shell display. When reading to pass via `config=`, use: `token = os.environ.get("MOTHERDUCK_TOKEN") or os.environ.get("motherduck_token")`. This covers all cases.

2. **Fingerprint threshold configurability**
   - What we know: CONTEXT.md leaves threshold defaults to Claude's discretion; per-column thresholds are NOT in scope for this phase
   - What's unclear: Should global defaults be configurable via a `.pegel/config.yaml` (not currently in the design) or hardcoded for v0.1?
   - Recommendation: Hardcode defaults (10pp for null_rate, 50% ratio for cardinality, any format change = drift) as module-level constants in `fingerprint.py` with clear comments. Per-column threshold configuration is a v0.2 feature.

3. **`fingerprint reset` command scope**
   - What we know: CONTEXT.md mentions `pegel fingerprint reset <contract>` but naming/flags are Claude's discretion
   - What's unclear: Should reset delete all columns or allow column-level reset?
   - Recommendation: Reset all columns for the contract in one command (deletes all rows for `contract_name` from `pegel_fingerprints`). Column-level reset adds complexity without clear use case for v0.1. Group as `pegel fingerprint reset <contract>` using a `fingerprint_app = typer.Typer()` subcommand group (parallel to `recipe_app`).

---

## Validation Architecture

### Test Framework

| Property | Value |
|----------|-------|
| Framework | pytest 9.0.2 |
| Config file | `pyproject.toml` → `[tool.pytest.ini_options]` |
| Quick run command | `uv run pytest tests/ -q` |
| Full suite command | `uv run pytest tests/ -q` |

**Baseline:** 246 passed, 1 skipped (confirmed 2026-03-01). Phase 4 must keep this green.

### Phase Requirements → Test Map

| Req ID | Behavior | Test Type | Automated Command | File Exists? |
|--------|----------|-----------|-------------------|-------------|
| VALD-04 | pegel_fingerprints table created; baseline stored after first load | unit | `uv run pytest tests/unit/test_fingerprint.py -x` | ❌ Wave 0 |
| VALD-04 | Fingerprint schema: null_rate, cardinality, detected_format stored correctly | unit | `uv run pytest tests/unit/test_fingerprint.py::test_fingerprint_stored -x` | ❌ Wave 0 |
| VALD-05 | Drift detected when null_rate exceeds threshold | unit | `uv run pytest tests/unit/test_fingerprint.py::test_drift_null_rate -x` | ❌ Wave 0 |
| VALD-05 | Drift detected when cardinality changes beyond ratio threshold | unit | `uv run pytest tests/unit/test_fingerprint.py::test_drift_cardinality -x` | ❌ Wave 0 |
| VALD-05 | Drift detected on format change | unit | `uv run pytest tests/unit/test_fingerprint.py::test_drift_format -x` | ❌ Wave 0 |
| VALD-05 | No baseline → no drift (first run) | unit | `uv run pytest tests/unit/test_fingerprint.py::test_no_baseline_no_drift -x` | ❌ Wave 0 |
| VALD-06 | Strict mode blocks load; run status = failed | unit | `uv run pytest tests/unit/test_fingerprint.py::test_strict_mode_blocks -x` | ❌ Wave 0 |
| VALD-06 | Warn mode records drift warning but loads | unit | `uv run pytest tests/unit/test_fingerprint.py::test_warn_mode_continues -x` | ❌ Wave 0 |
| VALD-06 | Off mode skips column, no warnings | unit | `uv run pytest tests/unit/test_fingerprint.py::test_off_mode_skipped -x` | ❌ Wave 0 |
| LOAD-02 | ConnectionManager accepts md: string without modification | unit | `uv run pytest tests/unit/test_connection.py::test_md_prefix_string -x` | ❌ Wave 0 |
| LOAD-02 | TargetSpec.database field accepted in contract YAML | unit | `uv run pytest tests/unit/test_contracts.py::test_target_database_field -x` | ❌ Wave 0 |
| LOAD-02 | resolve_db_path returns md: string when database set | unit | `uv run pytest tests/unit/test_config.py::test_resolve_db_path_motherduck -x` | ❌ Wave 0 |
| LOAD-02 | resolve_db_path returns default path when database not set | unit | `uv run pytest tests/unit/test_config.py::test_resolve_db_path_default -x` | ❌ Wave 0 |
| CLI-04 | recipe inspect reads recipe_meta.json and recipe.py | unit | `uv run pytest tests/unit/test_cmd_recipe.py -x` | ❌ Wave 0 |
| CLI-04 | recipe inspect --full shows complete code | unit | `uv run pytest tests/unit/test_cmd_recipe.py::test_inspect_full_flag -x` | ❌ Wave 0 |
| CLI-04 | recipe inspect --json outputs valid JSON | unit | `uv run pytest tests/unit/test_cmd_recipe.py::test_inspect_json_output -x` | ❌ Wave 0 |
| CLI-05 | status shows last 5 runs from pegel_runs | unit | `uv run pytest tests/unit/test_cmd_status.py -x` | ❌ Wave 0 |
| CLI-05 | status with no contract shows all contracts | unit | `uv run pytest tests/unit/test_cmd_status.py::test_status_all_contracts -x` | ❌ Wave 0 |
| CLI-05 | status --json outputs valid JSON | unit | `uv run pytest tests/unit/test_cmd_status.py::test_status_json_output -x` | ❌ Wave 0 |
| CLI-05 | status handles missing pegel_runs table gracefully | unit | `uv run pytest tests/unit/test_cmd_status.py::test_status_no_runs -x` | ❌ Wave 0 |

### Sampling Rate

- **Per task commit:** `uv run pytest tests/ -q`
- **Per wave merge:** `uv run pytest tests/ -q`
- **Phase gate:** Full suite green before `/gsd:verify-work`

### Wave 0 Gaps

- [ ] `tests/unit/test_fingerprint.py` — covers VALD-04, VALD-05, VALD-06
- [ ] `tests/unit/test_cmd_recipe.py` — covers CLI-04
- [ ] `tests/unit/test_cmd_status.py` — covers CLI-05
- [ ] Additions to `tests/unit/test_connection.py` — covers LOAD-02 ConnectionManager passthrough
- [ ] Additions to `tests/unit/test_contracts.py` — covers LOAD-02 TargetSpec.database
- [ ] Additions to `tests/unit/test_config.py` — covers LOAD-02 resolve_db_path helper

*(No new framework install needed — pytest already configured and running)*

---

## Sources

### Primary (HIGH confidence)

- `/websites/rich_readthedocs_io_en_stable` (Context7) — Panel, Syntax, Table API verified
- `/websites/duckdb` (Context7) — duckdb.connect() API verified
- `motherduck.com/docs/key-tasks/authenticating-and-connecting-to-motherduck/connecting-to-motherduck/` (official) — md: prefix, MOTHERDUCK_TOKEN, config dict pattern verified
- Codebase direct inspection — `stats.py`, `loader.py`, `runner.py`, `connection.py`, `recipe.py`, `models.py`, `app.py`, `conftest.py` read directly

### Secondary (MEDIUM confidence)

- WebSearch "MotherDuck Python duckdb.connect md: MOTHERDUCK_TOKEN 2025" — confirmed by official docs fetch

### Tertiary (LOW confidence)

- Drift threshold defaults (10pp null_rate, 50% cardinality ratio) — no official standard for these values; based on general data quality engineering judgment. Should be validated against user's actual data characteristics.

---

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH — all libraries already installed and in use; no new dependencies
- Architecture: HIGH — all patterns verified against existing codebase and official docs
- MotherDuck integration: HIGH — verified against official MotherDuck docs
- Drift threshold defaults: LOW — values are reasonable engineering judgment, not verified against user data
- Pitfalls: HIGH for structural pitfalls (staging vs raw stats, env var casing); MEDIUM for operational pitfalls (MotherDuck integration testing)

**Research date:** 2026-03-01
**Valid until:** 2026-04-01 (stable libraries; MotherDuck API may update but md: prefix pattern is stable)
