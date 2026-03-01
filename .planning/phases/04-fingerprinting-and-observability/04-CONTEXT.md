# Phase 4: Fingerprinting & Observability - Context

**Gathered:** 2026-03-01
**Status:** Ready for planning

<domain>
## Phase Boundary

Detect semantic drift in incoming data against historical baselines and inspect recipe/run state via dedicated CLI commands. Enable MotherDuck cloud storage as an alternative target. This phase completes the v0.1 feature set.

Requirements: VALD-04, VALD-05, VALD-06, LOAD-02, CLI-04, CLI-05

</domain>

<decisions>
## Implementation Decisions

### Drift response behavior
- Default mode is **warn**: print drift warnings but continue loading
- Per-column mode configurable: `strict` (block entire run), `warn` (flag but load), `off` (skip)
- If any `strict` column drifts beyond threshold, the **entire run fails** (no partial load — consistent with atomic loading philosophy)
- Drift warnings displayed as **inline summary lines** after the run completes, e.g. `Drift: column "revenue" null_rate 2% → 15% (Δ+13pp)`
- Three metrics tracked: **null rate**, **cardinality**, **format patterns** (no value distribution — too noisy)

### Fingerprint lifecycle
- Baseline **auto-created on first successful load** — no separate command needed
- Baseline is **fixed until explicitly reset** — no rolling averages
- Reset via a `pegel fingerprint reset <contract>` command (or similar)
- Fingerprints stored in a **DuckDB table** (`pegel_fingerprints`) alongside the run log — consistent with `pegel_runs` pattern
- Per-column fingerprint mode configured **in contract YAML** via optional `fingerprint` field per column (default: `warn` if omitted)

### CLI output design
- `pegel recipe inspect <contract>`: Rich panel with metadata (generated date, model, source signature, recipe source) + first ~50 lines of recipe code. `--full` flag for complete code dump
- `pegel status <contract>`: Dashboard showing contract version, recipe state (cached/stale/missing), fingerprint baseline age, last 5 runs as compact table (date, status, rows in/out, pass rate)
- `pegel status` (no contract): Project-wide overview listing all contracts with their status
- Both commands support `--json` flag for machine-readable output (CI/pipeline use)

### MotherDuck connection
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

</decisions>

<specifics>
## Specific Ideas

No specific requirements — open to standard approaches

</specifics>

<code_context>
## Existing Code Insights

### Reusable Assets
- `stats.py`: Already computes per-column stats (null_rate, unique_count, sample_values, detected_format) — fingerprinting builds directly on this
- `recipe.py` + `recipe_meta.json`: Recipe metadata already saved (source_sig, contract_hash, created_at, recipe_source, column_mapping) — `recipe inspect` reads these directly
- `loader.py` + `pegel_runs` table: Run log pattern (DDL + ensure + write) — fingerprint table follows same pattern
- `ConnectionManager`: Takes a db_path string — MotherDuck just needs `md:` prefix string passed through

### Established Patterns
- Typer CLI: Commands in separate `cmd_*.py` files, registered in `app.py` via `app.command()`
- Error handling: `run_with_error_handling()` wrapper with typed exit codes
- Rich output: Console tables for reports, Status spinners for long operations
- Atomic loads: Transaction-based load with rollback on failure
- Contract models: Pydantic-based, YAML-loaded — new `fingerprint` field per column fits naturally

### Integration Points
- Fingerprint computation hooks into `run_pipeline()` after successful load (step 8-9 in runner.py)
- Drift check runs before load, after validation (between validate and load_to_warehouse)
- New CLI commands registered in `app.py` following existing `cmd_init`, `cmd_run`, `cmd_validate` pattern
- MotherDuck: `config.get_db_path()` and `ConnectionManager.__init__()` need to handle `md:` strings
- Contract model needs optional `fingerprint` field on `Column` (or `ColumnDefinition`)

</code_context>

<deferred>
## Deferred Ideas

None — discussion stayed within phase scope

</deferred>

---

*Phase: 04-fingerprinting-and-observability*
*Context gathered: 2026-03-01*
