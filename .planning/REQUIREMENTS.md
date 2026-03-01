# Requirements: pegel

**Defined:** 2026-02-28
**Core Value:** Messy Excel files become queryable warehouse tables through a contract — first run uses AI, every subsequent run replays cached logic instantly.

## v1 Requirements

### Contract Engine

- [x] **CONT-01**: User can define a contract in YAML with column names, data types (string, int, float, date, boolean, enum), and descriptions
- [x] **CONT-02**: User can mark columns as required (NOT NULL) or optional in the contract
- [x] **CONT-03**: User can define value constraints per column (min/max ranges, regex patterns, enum values, uniqueness)
- [x] **CONT-04**: User can add semantic hints per column for the AI mapper (e.g., "sometimes labeled Umsatz")
- [x] **CONT-05**: Every contract change creates a new version; loads reference the contract version they were validated against
- [x] **CONT-06**: Contract YAML is validated at load time via Pydantic with clear error messages for invalid definitions

### Ingestion & Parsing

- [x] **INGT-01**: User can ingest a single .xlsx file via DuckDB's native read_xlsx
- [x] **INGT-02**: User can ingest a single .csv file via DuckDB's native read_csv
- [x] **INGT-03**: System detects header row position automatically (skips title rows, metadata)
- [x] **INGT-04**: System falls back to openpyxl for Excel files with merged cells or complex layouts
- [x] **INGT-05**: System coerces German locale number formats (1.000,50) to float
- [x] **INGT-06**: System coerces German locale date formats (TT.MM.JJJJ) to date
- [x] **INGT-07**: System coerces common boolean representations (Ja/Nein, yes/no, true/false, 1/0) to boolean
- [x] **INGT-08**: System computes a source signature (structural fingerprint) for recipe cache matching

### AI Recipe Generation

- [x] **RCPE-01**: On first run or cache miss, system sends source metadata + contract to Claude API and generates a Python extraction recipe
- [x] **RCPE-02**: Generated recipe follows standard interface: preflight() for structural check, extract() for transformation
- [x] **RCPE-03**: All data operations in recipes use DuckDB SQL (no pandas, no external libraries)
- [x] **RCPE-04**: System caches successful recipes as .py files alongside contract
- [x] **RCPE-05**: On subsequent runs with matching source signature, system executes cached recipe without AI call
- [x] **RCPE-06**: If cached recipe fails (error or validation failure), system falls back to AI regeneration transparently
- [x] **RCPE-07**: AI maps source columns to contract columns by name similarity, content analysis, and semantic hints

### Sandbox Execution

- [x] **SBOX-01**: Recipes execute in an isolated in-memory DuckDB instance destroyed after each run
- [x] **SBOX-02**: Recipe execution is limited to allowlisted Python imports (duckdb, re, datetime, math, decimal)
- [x] **SBOX-03**: Recipe execution has configurable time limit (default 60s) and memory limit (default 2GB)
- [x] **SBOX-04**: Recipe can only read the source file (read-only); no other filesystem access

### Validation

- [x] **VALD-01**: System validates output against contract: column presence, type match, nullability, value constraints
- [x] **VALD-02**: Validation produces row-level pass/fail report with specific failure reasons per cell
- [x] **VALD-03**: User can preview first N rows with validation status before loading (via pegel validate)
- [x] **VALD-04**: System maintains column fingerprints (value distributions, format patterns, cardinality, null rates)
- [x] **VALD-05**: System compares incoming data against stored fingerprints and flags deviations beyond configurable thresholds
- [x] **VALD-06**: User can configure fingerprint mode per column: strict (block), warn (flag but load), off (skip)

### Warehouse & Loading

- [x] **LOAD-01**: System writes validated data to a local DuckDB .duckdb file
- [x] **LOAD-02**: System supports MotherDuck connection for cloud DuckDB
- [x] **LOAD-03**: User can choose append or replace mode per contract
- [x] **LOAD-04**: System manages a default .pegel/data.duckdb file; user can optionally specify an external DuckDB path or MotherDuck connection
- [x] **LOAD-05**: Loading is atomic — failed loads never corrupt existing warehouse data

### CLI & Observability

- [x] **CLI-01**: `pegel init` creates .pegel/ directory with managed DuckDB, contracts/ scaffold, and example contract
- [x] **CLI-02**: `pegel run <contract> <file>` executes full pipeline: parse → recipe → execute → validate → load
- [x] **CLI-03**: `pegel validate <contract> <file>` performs dry run: parse → recipe → execute → validate → report (no load)
- [x] **CLI-04**: `pegel recipe inspect <contract>` shows cached recipe code and metadata
- [x] **CLI-05**: `pegel status <contract>` shows contract info, recipe state, and recent run history
- [x] **CLI-06**: Every run is logged: timestamp, source file, contract version, recipe used (cached/new), rows in/out, pass/fail rate, drift scores
- [x] **CLI-07**: Error messages are human-readable; no raw Python stack traces surfaced to users

## v2 Requirements

### Staged Review

- **RVEW-01**: User can stage validated data for review before loading
- **RVEW-02**: User can approve or reject staged data via CLI
- **RVEW-03**: Auto-approve rules based on pass rate, drift score, and recipe source

### Multi-Source

- **MULT-01**: User can ingest a directory of files with the same contract
- **MULT-02**: System tracks per-file run history within a batch

### Additional Connectors

- **CONN-01**: Postgres output support
- **CONN-02**: Snowflake output support

### AI Expansion

- **AI-01**: Ollama / local LLM support for air-gapped deployments
- **AI-02**: Confidence scoring per column mapping with human review for low confidence
- **AI-03**: Recipe pinning to prevent auto-replacement

### Orchestration

- **ORCH-01**: Dagster integration (contract as Dagster asset)
- **ORCH-02**: Python SDK for programmatic access

## Out of Scope

| Feature | Reason |
|---------|--------|
| Web UI / visual review interface | CLI-first validates core value before UI investment. Users can query DuckDB with any BI tool. |
| File watcher / auto-trigger | Scheduling is an orchestration problem. Users integrate with cron/Airflow/Dagster. |
| Cross-column validation rules | Complex validation DSL is premature for v0.1 |
| Derived/computed columns | Adds complexity to contract engine without validating core value |
| Learning from corrections | Requires feedback loop infrastructure not justified for v0.1 |
| Auto-correction / data repair | Mutation of source data is dangerous for a data-quality-focused tool |
| Interactive column mapping UI | The AI maps columns. Terminal UI (curses/Textual) is complex to maintain. |
| Multi-locale from start | German/DACH focus for v0.1. Multi-locale is straightforward to add later. |
| BigQuery connector | DuckDB vertical depth over horizontal breadth for v0.1 |
| Airflow operator | Defer orchestration integrations to v0.2+ |

## Traceability

| Requirement | Phase | Status |
|-------------|-------|--------|
| CONT-01 | Phase 1 | Complete (01-01) |
| CONT-02 | Phase 1 | Complete (01-01) |
| CONT-03 | Phase 1 | Complete (01-01) |
| CONT-04 | Phase 1 | Complete (01-01) |
| CONT-05 | Phase 1 | Complete (01-01) |
| CONT-06 | Phase 1 | Complete (01-01) |
| INGT-01 | Phase 1 | Complete |
| INGT-02 | Phase 1 | Complete |
| INGT-03 | Phase 1 | Complete |
| INGT-04 | Phase 1 | Complete |
| INGT-05 | Phase 2 | Complete |
| INGT-06 | Phase 2 | Complete |
| INGT-07 | Phase 2 | Complete |
| INGT-08 | Phase 2 | Complete |
| RCPE-01 | Phase 3 | Complete |
| RCPE-02 | Phase 2 | Complete |
| RCPE-03 | Phase 2 | Complete |
| RCPE-04 | Phase 2 | Complete |
| RCPE-05 | Phase 2 | Complete |
| RCPE-06 | Phase 3 | Complete |
| RCPE-07 | Phase 3 | Complete |
| SBOX-01 | Phase 3 | Complete |
| SBOX-02 | Phase 3 | Complete |
| SBOX-03 | Phase 3 | Complete |
| SBOX-04 | Phase 3 | Complete |
| VALD-01 | Phase 2 | Complete |
| VALD-02 | Phase 2 | Complete |
| VALD-03 | Phase 2 | Complete |
| VALD-04 | Phase 4 | Complete |
| VALD-05 | Phase 4 | Complete |
| VALD-06 | Phase 4 | Complete |
| LOAD-01 | Phase 1 | Complete (01-02) |
| LOAD-02 | Phase 4 | Complete |
| LOAD-03 | Phase 2 | Complete |
| LOAD-04 | Phase 1 | Complete (01-02) |
| LOAD-05 | Phase 2 | Complete |
| CLI-01 | Phase 1 | Complete |
| CLI-02 | Phase 2 | Complete |
| CLI-03 | Phase 2 | Complete |
| CLI-04 | Phase 4 | Complete |
| CLI-05 | Phase 4 | Complete |
| CLI-06 | Phase 2 | Complete |
| CLI-07 | Phase 1 | Complete (01-02) |

**Coverage:**
- v1 requirements: 43 total
- Mapped to phases: 43
- Unmapped: 0

---
*Requirements defined: 2026-02-28*
*Last updated: 2026-02-28 after 01-02 completion (LOAD-01, LOAD-04, CLI-07 complete)*
