# PEGEL — Technical Design Document

**Version 0.2 · February 2026 · DRAFT**

Companion document: *pegel Product Requirements Document (PRD)*

---

| Field | Value |
|---|---|
| Product Name | pegel |
| Document Type | Technical Design Document (TDD) |
| Status | Draft / Ideation |
| Author | Jonah |
| Last Updated | February 28, 2026 |
| Related Documents | pegel Product Requirements Document (PRD) |

---

## 1. System Architecture

### 1.1 Pipeline Stages

pegel processes data through seven sequential stages. The critical insight is that Stage 3 (AI generation) is skipped entirely when a cached recipe exists and produces valid output.

| Stage | Responsibility | Technology | AI Involved? |
|---|---|---|---|
| 1. Parse | Read Excel/CSV, detect headers, sheets, encoding. Compute source signature | openpyxl, polars, DuckDB read_xlsx/read_csv | No |
| 2. Recipe Lookup | Check if cached recipe exists for this contract + source signature. If yes, skip to Stage 4 | Local recipe store (.py + metadata YAML) | No |
| 3. AI Generate | Analyze source structure + contract, generate extraction recipe as Python + DuckDB SQL | LLM (Claude API or Ollama) | Yes — only stage |
| 4. Execute | Run recipe in sandboxed DuckDB. Produce transformed table | In-memory DuckDB with resource limits | No |
| 5. Validate | Check output against contract (structural) AND existing data fingerprint (semantic) | Custom validator + fingerprint store | No |
| 6. Stage / Load | If review enabled: staging table + notify. If not: write to final table | DuckDB, SQLAlchemy, warehouse connectors | No |
| 7. Persist | Save successful recipe. Update fingerprints. Write run log | Local file store, structured logging | No |

**AI boundary:** AI is confined to Stage 3. All other stages are fully deterministic. In steady state (cached recipe, stable input), Stage 3 is skipped entirely — the pipeline runs zero AI.

### 1.2 Data Flow Diagram

The flow branches at Stage 2 based on recipe cache state:

```
[Source File]
     |
     v
[1. Parse] --> source signature
     |
     v
[2. Recipe Lookup] -- cache hit --> [4. Execute (sandbox)]
     |                                      |
     | cache miss                           |
     v                                      v
[3. AI Generate] -----> [4. Execute] --> [5. Validate]
                                             |
                              +--------------+---------------+
                              |                              |
                       review enabled               review disabled
                              |                              |
                              v                              v
                     [6a. Stage + Notify]          [6b. Load Final]
                              |                              |
                       [human review]                        |
                         /        \                          |
                    approve      reject                      |
                      |            |                         |
                      v            v                         |
                [Load Final]  [Discard]                      |
                      |                                      |
                      +------------------+-------------------+
                                         |
                                         v
                                   [7. Persist]
                              (save recipe, update
                               fingerprints, log run)
```

### 1.3 Technology Stack

| Component | Technology | Rationale |
|---|---|---|
| Core language | Python 3.11+ | Ecosystem fit (data tooling), AI SDK availability, target user familiarity |
| Data processing | DuckDB (via duckdb-python) | Fast columnar processing, native Excel/CSV reading, SQL-based transforms, embeddable, zero-dependency |
| Excel parsing | openpyxl (fallback), DuckDB read_xlsx (primary) | DuckDB handles most cases; openpyxl for edge cases (merged cells, complex layouts) |
| AI layer | Claude API (primary), Ollama (local fallback) | Claude for quality; Ollama for air-gapped / cost-sensitive deployments |
| Contract parsing | PyYAML + Pydantic | YAML for human authoring, Pydantic for runtime validation of contract structure |
| CLI | Click or Typer | Standard Python CLI frameworks |
| Warehouse connectors | DuckDB (native), SQLAlchemy (Postgres, Snowflake, BigQuery) | DuckDB built-in; SQLAlchemy for extensibility |
| Orchestration SDK | dagster (optional dependency) | Dagster's asset model maps cleanly to contracts |
| Packaging | pip / uv | Standard Python distribution. Optional single-binary via PyInstaller |

---

## 2. Extraction Recipes

The extraction recipe is pegel's core innovation: AI-generated transformation logic that is cached as executable, inspectable Python code.

### 2.1 Recipe Lifecycle

1. **First run (cache miss).** No recipe exists for this contract + source signature. AI analyzes the source file, generates a recipe, executes it in the sandbox, validates the output. If validation passes, the recipe is saved.
2. **Subsequent runs (cache hit).** pegel loads the cached recipe and executes it directly. No LLM call. If output passes validation, the run is complete.
3. **Cache invalidation (recipe failure).** The cached recipe throws an error, times out, or its output fails validation. pegel falls back to AI, generates a new recipe, and replaces the old one.
4. **Manual override (pinned recipe).** User pins a recipe. It will never be auto-replaced. Failures on pinned recipes trigger alerts instead of regeneration.

### 2.2 Recipe Structure

Each recipe is a Python file with a standard interface. All data processing happens via DuckDB SQL inside the script.

```python
# Recipe: monthly_sales_report
# Source signature: sha256:a3f8b2...
# Generated: 2026-02-28T14:30:00Z
# Contract version: 3
# AI model: claude-sonnet-4-5-20250514
# Confidence: 0.94

import duckdb
from typing import Optional

EXPECTED_COLUMNS = ['Region', 'Umsatz', 'Datum', 'Vertrieb']
EXPECTED_SHEET = 'Sheet1'
HEADER_ROW = 3  # data starts at row 3

def preflight(source_path: str) -> bool:
    """Quick structural check before full execution.
    Returns True if this recipe is likely compatible.
    """
    db = duckdb.connect()
    try:
        cols = db.execute(f"""
            SELECT column_name FROM (
                SELECT * FROM read_xlsx('{source_path}',
                    sheet_name='{EXPECTED_SHEET}',
                    header=true, range='A{HEADER_ROW}')
                LIMIT 0
            )
        """).fetchall()
        found = {c[0] for c in cols}
        return set(EXPECTED_COLUMNS).issubset(found)
    except:
        return False
    finally:
        db.close()

def extract(source_path: str,
            db: duckdb.DuckDBPyConnection) -> str:
    """Transform source to contract-compatible table.
    Returns name of the output table in db.
    """
    # Load raw data from Excel
    db.execute(f"""
        CREATE TABLE raw AS
        SELECT * FROM read_xlsx('{source_path}',
            sheet_name='Sheet1',
            header=true,
            range='A3:G50000')
    """)

    # Transform: rename columns, cast types, clean
    db.execute("""
        CREATE TABLE transformed AS
        SELECT
            TRIM("Region") AS region,
            CAST(
                REPLACE(REPLACE("Umsatz",'.',''
                ), ',', '.')
            AS DOUBLE) AS revenue_eur,
            STRPTIME("Datum", '%d.%m.%Y')
                ::DATE AS report_date,
            NULLIF(TRIM("Vertrieb"), '')
                AS sales_rep
        FROM raw
        WHERE "Region" IS NOT NULL
    """)

    return 'transformed'
```

### 2.3 Source Signatures

A source signature is a structural fingerprint of the input file used to match it against cached recipes. It captures shape, not content.

| Signal | What It Captures | Example |
|---|---|---|
| Sheet names | List of sheet names in the workbook | ['Sheet1', 'Metadata', 'Pivot'] |
| Column names | Header names per sheet (after header detection) | ['Region', 'Umsatz', 'Datum', 'Vertrieb'] |
| Column count | Number of columns | 4 |
| Header row position | Where the header row was detected | Row 3 |
| Sample types | Inferred types from first N data rows | [str, str, str, str] |
| File extension | xlsx, xls, csv, tsv | xlsx |

The signature is hashed to produce a lookup key. Two files with the same structure (same columns, same layout) produce the same signature, even if they have different data. This means a recipe built for *January's sales report* automatically applies to *February's sales report* if the structure hasn't changed.

### 2.4 Recipe Storage

Recipes are stored in a local directory alongside the contract:

```
.pegel/
  contracts/
    monthly_sales_report/
      contract.yaml
      contract.v1.yaml
      contract.v2.yaml
      contract.v3.yaml  # current
      recipes/
        a3f8b2.py        # recipe for sig a3f8b2...
        a3f8b2.meta.yaml # metadata (generated, model, confidence)
        c7d1e9.py        # recipe for different source shape
        c7d1e9.meta.yaml
      fingerprints/
        region.json      # column fingerprint
        revenue_eur.json
        report_date.json
      runs/
        2026-02-28T14:30:00Z.json  # run log
```

This structure is **git-friendly** — contracts, recipes, and fingerprints can be version-controlled. The runs/ directory is typically gitignored.

---

## 3. Sandbox Environment

Recipes execute in a sandboxed environment that prevents side effects from AI-generated code.

### 3.1 Sandbox Specification

| Property | Detail | Rationale |
|---|---|---|
| Runtime | In-memory DuckDB instance, destroyed after run | No persistent state. Each run starts clean |
| Filesystem read | Source file only (read-only) | Recipe can read the input but nothing else |
| Filesystem write | None | No file creation, no temp files outside DuckDB memory |
| Network | None (blocked at process level) | No data exfiltration, no external calls |
| Time limit | Configurable, default 60s | Prevents infinite loops in AI-generated code |
| Memory limit | Configurable, default 2GB | Prevents memory bombs |
| Python imports | Allowlist: duckdb, re, datetime, math, decimal | Minimal surface area. No os, subprocess, socket, etc. |
| Output contract | Recipe must return a table name in the DuckDB instance | Standard interface for the validator stage |

### 3.2 Implementation Approach

The sandbox uses Python's subprocess module with restricted imports enforced by a custom import hook. The recipe runs in a child process with:

- **Resource limits** via Python's resource module (Unix) or job objects (Windows)
- **Import allowlisting** via a custom sys.meta_path hook that blocks disallowed modules
- **Filesystem isolation** via a temporary directory containing only a symlink to the source file
- **Network blocking** via seccomp (Linux), sandbox-exec (macOS), or firewall rules (Windows)

For MVP, the sandbox is **best-effort** — import restrictions and resource limits, but not a full container. A hardened sandbox (e.g., gVisor, Firecracker) is a v1.0 consideration for enterprise deployments.

### 3.3 Execution Flow

1. **Create sandbox.** Spin up in-memory DuckDB in a child process. Mount source file read-only.
2. **Run preflight.** Call `recipe.preflight(source_path)` to check structural compatibility. If it returns False, skip execution and trigger AI fallback.
3. **Run extract.** Call `recipe.extract(source_path, db)`. Recipe creates tables in DuckDB via SQL.
4. **Read output.** Parent process reads the returned table from the child's DuckDB (via Arrow IPC or parquet buffer).
5. **Destroy sandbox.** Kill child process. All in-memory DuckDB state is gone.

---

## 4. Data-Aware Validation Engine

Validation operates in two layers: structural (contract-driven) and semantic (fingerprint-driven).

### 4.1 Structural Validation

Deterministic checks derived directly from the contract definition.

| Check | Input | Failure Mode |
|---|---|---|
| Column presence | Contract column list vs. transformed output | Missing required column = hard fail |
| Type check | Contract type vs. actual column type | Type mismatch = hard fail |
| Nullability | Contract required flag vs. actual null count | Null in required column = row-level fail |
| Value range | Contract min/max vs. actual values | Out-of-range = row-level fail |
| Pattern match | Contract regex vs. actual values | Pattern mismatch = row-level fail |
| Enum membership | Contract enum list vs. actual values | Unknown value = row-level fail |
| Uniqueness | Contract unique flag vs. actual duplicates | Duplicate = row-level fail |

### 4.2 Semantic Validation (Fingerprinting)

Compares incoming data against the statistical fingerprint of existing warehouse data to detect semantic drift.

#### Fingerprint Schema (per column)

Each column's fingerprint is stored as a JSON document:

```json
{
  "column": "region",
  "updated_at": "2026-02-28T14:30:00Z",
  "total_rows": 12450,
  "null_rate": 0.0,
  "cardinality": 4,
  "top_values": {
    "DACH": 0.45, "UK": 0.25,
    "US": 0.20, "Nordics": 0.10
  },
  "format_patterns": {
    "[A-Z]{2,8}": 1.0
  },
  "string_length": {
    "min": 2, "max": 7, "mean": 3.8
  }
}
```

For numeric columns, the fingerprint additionally includes:

```json
"numeric_stats": {
  "min": 1200.50,
  "max": 985000.00,
  "mean": 47500.00,
  "stddev": 62000.00,
  "p25": 12000.00,
  "p50": 31000.00,
  "p75": 68000.00
}
```

#### Drift Detection Algorithm

For each column, the validator computes a drift score by comparing incoming data against the fingerprint:

| Dimension | Drift Metric | Default Threshold |
|---|---|---|
| New values | Percentage of incoming values not in top_values | Strict: > 10%. Warn: > 30% |
| Format shift | Percentage of values not matching any known format_patterns | Strict: > 5%. Warn: > 20% |
| Cardinality change | Ratio of incoming cardinality to historical cardinality | Strict: > 3x. Warn: > 5x |
| Null rate change | Absolute difference in null rate | Strict: > 0.1. Warn: > 0.3 |
| Range deviation | Incoming min/max outside historical range × tolerance factor | Strict: 1.5x. Warn: 3x |
| String length shift | Mean string length outside historical mean ± 2× stddev | Strict: 2σ. Warn: 3σ |

Thresholds are configurable per column in the contract via the `validation.fingerprint` section. The overall drift score for a load is the maximum column-level drift across all columns.

#### Fingerprint Maintenance

After each successful load (approved and written to final table), fingerprints are updated incrementally using exponential moving averages for numeric stats and a sliding window for value distributions. This means the fingerprint gradually adapts to legitimate drift while still catching sudden changes.

Users can **reset** a fingerprint (start fresh from current warehouse state) or **freeze** a fingerprint (stop updating, always compare against a fixed baseline).

---

## 5. Staged Review System

### 5.1 Staging Tables

When review is enabled, validated data is written to a staging table rather than the final table.

| Aspect | Detail |
|---|---|
| Naming | Final table name + `__staging` suffix (e.g., `sales.monthly_report__staging`) |
| Schema | Identical to final table + metadata columns: `__pegel_run_id`, `__pegel_staged_at`, `__pegel_validation_status` |
| Isolation | Staging tables live in the same warehouse but are not queryable by downstream models unless explicitly referenced |
| Lifecycle | Created on first staged load. Truncated after approve or reject. Dropped if review is disabled |
| Concurrent loads | Each run stages to the same table with a unique run_id. Approvals and rejections operate per run_id |

### 5.2 Auto-Approve Logic

Conditions are evaluated as a logical AND. All conditions must be met for auto-approval.

```yaml
auto_approve:
  when:
    # All of these must be true:
    validation_pass_rate: 1.0        # 100% rows pass structural validation
    max_fingerprint_deviation: 0.05  # max drift score < 5%
    recipe_source: cached            # only auto-approve cached recipes, not fresh AI
    min_rows: 10                     # don't auto-approve suspiciously small loads
    max_rows: 100000                 # don't auto-approve suspiciously large loads
```

If any condition fails, data remains staged for manual review. The run report indicates which conditions were not met.

### 5.3 Review CLI

MVP review is CLI-based:

```
# List pending reviews
$ pegel review list
CONTRACT                  STAGED_AT            ROWS   STATUS
monthly_sales_report      2026-02-28 14:30     1,247  pending
hr_headcount              2026-02-28 09:15       312  pending

# Inspect staged data
$ pegel review inspect monthly_sales_report
Run ID: run_a3f8b2
Recipe: cached (a3f8b2.py, generated 2026-01-15)
Rows: 1,247 total | 1,240 passed | 7 warnings
Drift: region (0.00) | revenue_eur (0.03) | report_date (0.00)

[Warnings]
  revenue_eur: 3 values exceed historical p99 (>850,000)
  rows 412, 891, 1033: revenue_eur = 1,200,000 / 950,000 / 1,100,000

# Approve
$ pegel review approve monthly_sales_report
Promoted 1,247 rows to sales.monthly_report. Staging cleared.

# Reject
$ pegel review reject monthly_sales_report --reason 'suspect revenue values'
Discarded 1,247 staged rows. Reason logged.
```

---

## 6. Contract Specification

Complete YAML schema for a pegel contract.

```yaml
# === METADATA ===
name: monthly_sales_report        # unique identifier
version: 3                         # auto-incremented on change
description: Sales data from regional offices

# === TARGET ===
target:
  warehouse: duckdb               # duckdb | postgres | snowflake | bigquery
  connection: local                # connection profile name or 'local'
  table: sales.monthly_report      # schema.table
  mode: append                     # append | replace

# === COLUMNS ===
columns:
  - name: region
    type: string                   # string|int|float|date|boolean|enum
    required: true
    enum: [DACH, Nordics, UK, US]
    description: Sales region code
    validation:
      fingerprint: strict          # strict|warn|off

  - name: revenue_eur
    type: float
    required: true
    min: 0
    hints:                         # semantic hints for AI mapper
      - "sometimes labeled Umsatz"
      - "German number format: 1.000,50"
    validation:
      fingerprint: warn
      range_tolerance: 2.0         # allow 2x historical range

  - name: report_date
    type: date
    required: true

  - name: sales_rep
    type: string
    required: false

# === REVIEW GATE ===
review:
  enabled: true
  auto_approve:
    when:
      validation_pass_rate: 1.0
      max_fingerprint_deviation: 0.05
      recipe_source: cached
  notify:
    - channel: slack
      webhook: ${SLACK_WEBHOOK}
    - channel: email
      to: data-team@company.com
  timeout: 72h
  reviewers: [jonah@company.com]

# === RECIPE CONFIG ===
recipe:
  sandbox:
    timeout: 60s
    memory_limit: 2GB
  ai:
    model: claude-sonnet-4-5-20250514
    send_sample_rows: 5
    fallback_model: ollama/llama3
  pin: false                       # if true, never auto-regenerate
```

---

## 7. AI Prompt Strategy

When the AI layer is invoked (Stage 3), it receives a structured prompt containing everything needed to generate an extraction recipe.

### 7.1 Prompt Inputs

| Input | Source | Purpose |
|---|---|---|
| Contract schema | contract.yaml columns section | Defines the target: what the output must look like |
| Source metadata | Stage 1 parse output: sheet names, column names, header row position, row count | Describes the input structure |
| Sample rows | First N rows of data (configurable, default 5) | Shows actual data patterns, formats, anomalies |
| Hints | Contract column hints | Human-supplied context about known source quirks |
| Existing fingerprints | Fingerprint store (if available) | Shows what historical data looks like for comparison |
| Previous recipe (if any) | Recipe store (failed recipe, if this is a fallback) | Shows what worked before, so AI can identify what changed |

### 7.2 Prompt Output Contract

The AI must return a Python script conforming to the recipe interface:

- **`preflight(source_path) -> bool`** — quick structural compatibility check
- **`extract(source_path, db) -> str`** — full transformation, returns output table name
- All data operations via DuckDB SQL (no pandas, no external libraries)
- Column names in output must exactly match contract column names
- Data types in output must be compatible with contract types

### 7.3 Privacy Controls

By default, pegel sends schema metadata and a configurable number of sample rows to the LLM. Users can restrict this:

```yaml
recipe:
  ai:
    send_sample_rows: 5    # default: send 5 sample rows
    send_sample_rows: 0    # paranoid: send only column names and types
    redact_columns:        # selectively redact sensitive columns
      - email
      - ssn
```

When `send_sample_rows: 0` is set, the AI receives only column names and inferred types. This reduces mapping quality but ensures no actual data reaches the LLM. For air-gapped deployments, use Ollama for fully local inference.

---

## 8. Dagster Integration Design

pegel's contract model maps naturally to Dagster's asset-based paradigm.

### 8.1 Mapping Model

| pegel Concept | Dagster Concept | Notes |
|---|---|---|
| Contract | Asset definition | One contract = one Dagster asset |
| Pipeline run | Materialization | Each load is an asset materialization |
| Validation report | Asset metadata | Pass rate, drift scores, recipe version attached as metadata |
| Staging table | Observable source asset | Staging exists as a Dagster asset that the final table asset depends on |
| Review approval | Manual materialization trigger | Approve in pegel triggers downstream Dagster materialization |
| Recipe cache status | Asset metadata | Cache hit/miss, recipe age, AI model used |

### 8.2 Usage Example

```python
from pegel.dagster import pegel_asset

# Each contract becomes a Dagster asset
monthly_sales = pegel_asset(
    contract="monthly_sales_report",
    source_path="/data/inbox/sales/*.xlsx",
)

# Compose with other Dagster assets
@asset(deps=[monthly_sales])
def sales_summary():
    return duckdb.sql("SELECT ... FROM sales.monthly_report")
```

---

## 9. CLI Reference (MVP)

| Command | Description | Example |
|---|---|---|
| `pegel init` | Initialize a new contract interactively or from template | `pegel init --template crm_export` |
| `pegel run <contract> <file>` | Run the full pipeline: recipe lookup → execute/generate → validate → stage/load | `pegel run monthly_sales ./jan.xlsx` |
| `pegel validate <contract> <file>` | Dry run: parse, map, validate, but don't load. Show what would happen | `pegel validate monthly_sales ./jan.xlsx` |
| `pegel recipe inspect <contract>` | Show cached recipe(s) for a contract: code, metadata, confidence | `pegel recipe inspect monthly_sales` |
| `pegel recipe edit <contract> <sig>` | Open recipe in $EDITOR for manual editing | `pegel recipe edit monthly_sales a3f8b2` |
| `pegel recipe pin <contract> <sig>` | Pin a recipe to prevent auto-replacement | `pegel recipe pin monthly_sales a3f8b2` |
| `pegel review list` | List all pending staged reviews | `pegel review list` |
| `pegel review inspect <contract>` | Show staged data summary, validation results, drift scores | `pegel review inspect monthly_sales` |
| `pegel review approve <contract>` | Promote staged data to final table | `pegel review approve monthly_sales` |
| `pegel review reject <contract>` | Discard staged data with optional reason | `pegel review reject monthly_sales --reason '...'` |
| `pegel status <contract>` | Show contract info: version, recipes, fingerprint state, recent runs | `pegel status monthly_sales` |

---

## 10. Open Technical Questions

1. Should the AI layer be pluggable (Claude, GPT, Ollama) from day one, or start Claude-only and abstract later?
2. How deep should the Dagster integration go — asset-level, op-level, or sensor-level?
3. Should pegel own the DuckDB instance (create/manage the .duckdb file) or connect to an existing one?
4. Recipe versioning: keep full history of all recipes per contract, or only latest + one previous?
5. How much source data should be sent to the LLM? Full schema + N sample rows? Metadata only? Configurable per contract?
6. Sandbox hardening: is best-effort (import hooks + resource limits) sufficient for MVP, or do we need containers?
7. Should fingerprint thresholds auto-calibrate based on historical variance, or always be manually set?
8. Recipe portability: should recipes be shareable across contracts that target the same source format?
9. Arrow IPC vs. Parquet buffer for transferring data between sandbox child process and parent — which is faster and simpler?
10. How to handle Excel files with multiple logical tables on a single sheet (e.g., summary block + detail block)?
11. Should the CLI support a `--watch` mode that continuously monitors a directory and auto-triggers runs?

---

*End of Document — pegel TDD v0.2*
