# PEGEL — Product Requirements Document

**Version 0.2 · February 2026 · DRAFT**

Companion document: *pegel Technical Design Document (TDD)*

---

| Field | Value |
|---|---|
| Product Name | pegel |
| Document Type | Product Requirements Document (PRD) |
| Status | Draft / Ideation |
| Author | Jonah |
| Last Updated | February 28, 2026 |
| Target Release | TBD — MVP scoping phase |
| Related Documents | pegel Technical Design Document (TDD) |

---

## 1. Problem Statement

### 1.1 The Core Pain

20% of data pipelines cause 80% of maintenance time. The root cause is almost always the same: **unconstrained input.** Somebody sends an Excel. The columns shift. A type changes. A required field goes missing. The pipeline breaks at 2 AM. A data engineer spends the morning debugging.

In an ideal world, every data source would expose a clean API with a stable schema. In the real world — especially in fast-moving, resource-constrained environments — the input is Excel files dropped into shared folders, emailed around, or uploaded ad-hoc. This will never change.

Worse: even when AI-powered tools help fix the transformation, they **run from scratch every time,** burning tokens, adding latency, and introducing non-determinism. If last month's file loaded fine, why can't the system just try the same approach again?

### 1.2 Who Feels This Pain

- **Solo / small data teams** who own the full pipeline from ingestion to warehouse and spend disproportionate time on input wrangling rather than analysis or modeling.
- **Data-curious teams without pipeline expertise** who want a warehouse but don't want to build and maintain ETL. They know what the data should look like, but not how to get it there.
- **CDOs and data platform owners** running stable production pipelines who need a safe, isolated way to onboard messy, volatile data sources without risking their core infrastructure.

### 1.3 Current Alternatives and Why They Fall Short

| Alternative | Limitation |
|---|---|
| Manual scripting (Python/pandas) | Brittle, no contract enforcement, no evolution tracking, high maintenance per source |
| Traditional ETL tools (Fivetran, Airbyte) | Designed for API sources, not ad-hoc Excel. Overkill for "micro" pipelines |
| dbt + staging models | Assumes data is already loaded. Doesn't solve the ingestion problem |
| Low-code platforms (Parabola, etc.) | No contract concept. No AI-assisted transformation. Limited warehouse integration |
| LLM wrappers / AI agents | Generic. No persistent contracts, no cached logic, no schema evolution, no warehouse-native output |

### 1.4 Competitive Landscape

No existing tool combines contract-first ingestion, AI extraction caching, and data-aware validation in a single CLI for messy Excel-to-warehouse pipelines. However, several tools overlap with individual parts of pegel's value proposition.

**File-to-warehouse CLI tools (Sling, dlt)**

Sling is an open-source CLI for data movement that auto-detects schemas, handles type conversions, and supports DuckDB, Snowflake, Postgres, and more — with native Dagster integration. dlt (data load tool) is a Python library for loading messy data into well-structured datasets, with schema inference, evolution, and basic data contracts. Both are excellent for structurally predictable inputs. Neither handles genuinely messy Excel layouts, AI-assisted column mapping, cached extraction logic, or semantic drift detection against existing warehouse data.

**Data onboarding platforms (Flatfile, OneSchema, Osmos)**

These platforms solve a related but fundamentally different problem: getting *customer* data into *your SaaS product*. They provide embeddable import UIs with column mapping, validation, and cleanup — sometimes AI-assisted. Osmos in particular caches previous cleanup logic for repeat imports, which is conceptually similar to pegel's recipe caching.

The philosophical difference is directional. These tools are **app-inbound**: the goal is conforming external data to an application's schema. pegel is **warehouse-first**: the database is the destination and the single source of truth. What happens downstream — feeding SaaS tools, powering dashboards, reverse ETL — is explicitly out of scope. pegel's user is the data person who *receives* the Excels and needs them queryable, not the product team building an import flow for customers.

**Data contract & validation tools (Great Expectations, Soda, Monte Carlo, dbt tests)**

These tools handle schema enforcement, data quality monitoring, and anomaly detection — but assume data is already loaded. They solve the "is this data correct?" problem, not the "how do I get this messy Excel into the warehouse?" problem. pegel's fingerprinting and drift detection overlap with this layer, but bundled with ingestion rather than as a standalone post-load check.

**Positioning summary**

| Dimension | Sling | dlt | Flatfile / Osmos | GX / Soda | pegel |
|---|---|---|---|---|---|
| Messy Excel handling | Basic | Basic | Good (UI-based) | No | Core focus |
| AI-assisted mapping | No | No | Some (Osmos) | No | Yes + cached |
| Data contracts | No | Yes | Schema-level | Yes | Yes |
| Semantic drift detection | No | No | No | Partial | Yes (fingerprints) |
| Warehouse-first | Yes | Yes | No (app-inbound) | Post-load | Yes |
| CLI-first | Yes | Yes | No (embeddable UI) | CLI + Python | Yes |
| Dagster integration | Yes | Yes | No | Via plugins | Planned |

pegel's gap: a tool purpose-built for the data person who regularly receives messy, volatile Excel/CSV files and needs them in a warehouse — governed by contracts, transformed by AI only when necessary, and validated against what's already there.

---

## 2. Solution Overview

### 2.1 One-Liner

**pegel** lets you define a **data contract** (required columns, types, constraints) and then uses AI to automatically load, transform, and validate messy input files against that contract — delivering clean, warehouse-ready tables. The AI-generated extraction logic is **memorized as executable code,** so repeat loads run deterministically without LLM calls unless the input changes shape.

### 2.2 User Experience Flow

From the user's perspective, pegel works in five steps:

1. **Define what clean looks like.** Describe your target schema as a contract: column names, types, constraints, and optional hints about the messy source.
2. **Drop a file.** Upload an Excel or CSV. pegel figures out how to get from the messy input to your contract.
3. **Review what it found.** See a preview: what mapped, what transformed, what failed validation, and whether the data looks consistent with what's already in the warehouse.
4. **Approve and load.** If you've enabled staged review, approve the data before it hits the final table. Otherwise, it loads automatically.
5. **Forget about it.** Next time the same type of file arrives, pegel remembers how to process it. You only hear about it if something changes.

### 2.3 Key Product Principles

| Principle | What It Means for Users |
|---|---|
| Contract-first | You declare what the data should look like. pegel handles getting it there. The contract is the single source of truth. |
| AI as fallback, not default | The first run uses AI. Every subsequent run replays the same logic instantly. You only pay (in time, cost, and non-determinism) when something actually changes. |
| Data-aware, not just schema-aware | Validation doesn't just check types and nulls — it compares incoming data against what's already in the warehouse. If country codes suddenly become country names, you'll know. |
| Human-in-the-loop by choice | Staging + review is opt-in per contract. Fully automated for trusted sources, gated for volatile ones. |
| Micro by design | Each pipeline is small, self-contained, and disposable. Spin one up in minutes, throw it away when the source dries up. Not a platform — a tool. |
| Transparent, not magical | Every transformation is inspectable code. Every validation has a reason. No black boxes. |
| Composable | Works standalone. Also plugs into Dagster, Airflow, or whatever you already run. |

---

## 3. User Personas

### 3.1 Alex — The One-Person Data Team

*"I get five different Excel formats from five departments. I spend Monday mornings fixing what broke over the weekend."*

- Works at a mid-size company (50–500 employees) as the sole data person
- Comfortable with SQL, basic Python. Doesn't want to maintain complex ETL
- **Job to be done:** Turn messy input into warehouse tables without babysitting every load
- **How pegel helps:** After the first AI-powered run, cached logic handles repeat loads silently. Alex only gets pulled in when data-aware validation flags real drift — not false alarms.
- **Success metric:** Monday morning is free for analysis, not firefighting

### 3.2 Sam — The Warehouse Aspirant

*"I know we need a data warehouse, but I don't know how to build pipelines. I just know what the data should look like."*

- Product manager, ops lead, or analyst who understands the business data
- Can describe a schema in plain language but can't write ETL code
- **Job to be done:** Go from "I have Excels" to "I have a queryable warehouse" without learning pipeline engineering
- **How pegel helps:** Defines the contract (what columns, what types), drops files, reviews staged data before it hits the warehouse. Never touches code.
- **Success metric:** First query in a warehouse within an hour of setup

### 3.3 Dana — The CDO / Data Platform Owner

*"I can't let these messy sources into our production pipelines. But I also can't ignore them."*

- Runs a data platform team with stable, production-grade pipelines
- Needs to onboard volatile data sources without risking core infrastructure
- **Job to be done:** Sandbox messy pipelines alongside stable ones, with clear governance and integration points
- **How pegel helps:** Staged review ensures no unchecked data enters the warehouse. Data-aware validation catches semantic drift that structural checks miss. Dagster integration means pegel runs within existing orchestration.
- **Success metric:** Messy sources available in the warehouse without a single production incident

---

## 4. Functional Requirements

*For implementation details on each area, see the pegel Technical Design Document.*

### 4.1 Data Contracts

The contract is the central abstraction. It defines what clean data looks like and how to govern the pipeline.

| Requirement | P | Description |
|---|---|---|
| Schema definition | P0 | Define columns with name, data type (string, int, float, date, boolean, enum), and optional description or semantic hint |
| Nullability constraints | P0 | Mark columns as required (NOT NULL) or optional |
| Value constraints | P0 | Min/max ranges, regex patterns, allowed enum values, uniqueness |
| Contract versioning | P0 | Every change creates a new version. Loads reference the contract version they were validated against |
| Review gate config | P0 | Per-contract toggle for staged review, with auto-approve rules and reviewer assignment |
| Data-aware validation config | P0 | Per-column setting for fingerprint comparison mode (strict / warn / off) |
| Contract as code | P1 | Contracts defined in YAML/JSON, storable in version control |
| Cross-column rules | P1 | E.g., "if status = active, end_date must be null" |
| Explicit value expectations | P1 | E.g., "country values must be subset of existing distinct values" |
| Derived columns | P2 | Computed columns (e.g., full_name = first + last) |
| Contract templates | P2 | Pre-built contracts for common patterns (financial reports, CRM exports, HR data) |

### 4.2 Intelligent Ingestion

AI generates extraction logic on first run. That logic is cached and replayed on subsequent runs, with AI only re-invoked when the cache fails.

| Requirement | P | Description |
|---|---|---|
| AI-powered extraction | P0 | On first run or cache miss, AI analyzes source file and generates transformation logic to match the contract |
| Extraction caching | P0 | Successful extraction logic is saved. Subsequent runs execute it directly — no LLM call |
| Sandboxed execution | P0 | Cached logic runs in an isolated environment with no side effects |
| Automatic AI fallback | P0 | If cached logic fails (error or validation failure), fall back to AI regeneration transparently |
| Column mapping | P0 | Map source columns to contract columns by name similarity, content analysis, and position |
| Type coercion | P0 | Convert types: string dates to dates, comma numbers to floats, yes/no to boolean, locale-specific formats |
| Multi-sheet support | P0 | Handle Excel workbooks with multiple relevant sheets |
| Extraction inspection | P1 | Users can view and edit the generated extraction logic |
| Extraction pinning | P1 | Pin logic to prevent auto-replacement. Failures trigger alerts instead of regeneration |
| Confidence scoring | P1 | Confidence level per column mapping. Low confidence triggers human review |
| Header detection | P1 | Detect where data starts (skip title rows, merged cells, metadata) |
| Layout adaptation | P1 | Handle pivoted data, multi-level headers, merged cells |
| Learning from corrections | P2 | Corrections improve future AI generation for similar sources |
| Natural language hints | P2 | Hints like "revenue column sometimes labeled Umsatz" in the contract |

### 4.3 Data-Aware Validation

Validation compares incoming data against both the contract (structural) and existing warehouse data (semantic). This catches drift that type-checking alone misses — like a country column switching from ISO codes to German names.

| Requirement | P | Description |
|---|---|---|
| Structural validation | P0 | Check types, nullability, value constraints per contract. Row-level pass/fail with reasons |
| Column fingerprinting | P0 | Track value distributions, format patterns, cardinality, null rates, and statistical ranges per column |
| Drift detection | P0 | Compare incoming values against fingerprint. Flag deviations beyond configurable thresholds |
| Configurable modes | P0 | Per-column: strict (block on drift), warn (flag but load), off (skip fingerprint check) |
| Fingerprint evolution | P1 | Incrementally update fingerprint after each successful load. Support manual reset |
| Anomaly explanations | P1 | Human-readable drift explanations: "Expected ISO codes (DE, AT), got German names (Deutschland, Österreich)" |
| Historical comparison | P2 | Compare against multiple past loads to detect trends, not just current state |

### 4.4 Staged Human Review

Optional human review gate between validation and final loading. Data lands in a staging area where a reviewer can inspect, approve, or reject before promotion.

| Requirement | P | Description |
|---|---|---|
| Staging area | P0 | Write validated data to staging instead of final table when review is enabled |
| Review notification | P0 | Notify reviewers via configured channels (email, Slack, webhook) with run summary |
| Approve / reject | P0 | Approve promotes to final table. Reject discards staged data |
| Auto-approve rules | P1 | Conditional auto-promotion: e.g., 100% pass rate AND fingerprint deviation below threshold |
| Review interface | P1 | Diff-style view: staged vs. contract, staged vs. existing data, flagged anomalies, extraction logic used |
| Review timeout | P1 | Auto-reject after configurable timeout to prevent stale accumulation |
| Partial approval | P2 | Approve a subset of rows, reject others |
| Review audit log | P2 | Record who approved/rejected, when, and comments |

### 4.5 Warehouse Integration

| Requirement | P | Description |
|---|---|---|
| DuckDB output | P0 | Load into local or MotherDuck DuckDB database |
| Append / replace modes | P0 | Choose whether each load appends to or replaces the target table |
| Postgres output | P1 | Load into Postgres / Supabase |
| Snowflake output | P1 | Load into Snowflake |
| Incremental loads | P1 | Detect and load only new/changed rows based on a key column |
| BigQuery output | P2 | Load into BigQuery |

### 4.6 Observability & Audit

| Requirement | P | Description |
|---|---|---|
| Run log | P0 | Every load logged: timestamp, source file, contract version, extraction logic used (cached or new), rows in/out, pass/fail, fingerprint deviations, review status |
| Data preview | P0 | Preview transformed data before loading (first N rows with validation status) |
| Extraction audit trail | P0 | Track which extraction logic version was used for each load and which AI model generated it |
| Lineage tracking | P1 | For every row in the warehouse, trace back to source file, sheet, and row number |
| Alerting | P1 | Notify on: load failure, high rejection rate, AI regeneration triggered, review pending |
| Quality dashboard | P2 | Trending pass rates, common failures, extraction logic stability (AI calls vs. cache hits) |

### 4.7 Orchestration Integration

| Requirement | P | Description |
|---|---|---|
| CLI interface | P0 | pegel run, pegel validate, pegel review, pegel recipe inspect |
| Python SDK | P1 | Programmatic API for scripts and notebooks |
| Dagster integration | P1 | Each contract as a Dagster asset. Metadata (validation, review status) flows to Dagster UI |
| Airflow operator | P2 | Custom Airflow operator |
| File watcher | P2 | Monitor folder (local or S3/GCS) and auto-trigger on new files |

---

## 5. Non-Functional Requirements

| Category | Requirement |
|---|---|
| Performance | First run (with AI): < 30s for 100K rows. Cached runs: < 5s for same file size |
| Reliability | Failed loads never corrupt warehouse data. Atomic load-or-rollback. Staging isolated from final tables |
| Security | Data never leaves user infrastructure unless explicitly configured. Extraction logic is inspectable. LLM calls support local models. Sandboxed execution prevents side effects |
| Privacy | No telemetry by default. Opt-in only. Source data not sent to LLM — only schema metadata and configurable sample rows |
| Portability | macOS, Linux, Windows. pip install or single binary. No Docker required |
| Extensibility | Plugin architecture for custom validators, transformers, and warehouse connectors |

---

## 6. MVP Scope

The MVP targets Alex (one-person data team) and validates the core contract + cached extraction loop.

### 6.1 In Scope

- YAML-based contract definition (columns, types, nullability, basic constraints)
- Single Excel/CSV file ingestion
- AI-powered extraction with Claude API
- **Extraction caching and replay** — cached logic runs first, AI fallback on failure
- **Sandboxed execution** — isolated environment with time/memory limits
- Type coercion including German locale formats
- Structural validation with row-level pass/fail report
- **Basic data-aware validation** — value distribution and format pattern comparison
- DuckDB as target warehouse (local or MotherDuck)
- CLI: pegel run, pegel validate, pegel recipe inspect
- Contract versioning (append-only history)

### 6.2 Out of Scope

- Web UI / visual review interface (CLI-based review for v1)
- Auto-approve rules (all staging requires manual approval in MVP)
- Dagster / Airflow integration
- Snowflake / BigQuery / Postgres connectors
- File watcher / auto-trigger
- Learning from corrections
- Cross-column rules and derived columns
- Quality dashboard
- Extraction pinning

---

## 7. Success Metrics

| Metric | Target | How Measured |
|---|---|---|
| Time from Excel to warehouse | < 5 min for first load of a new source | Timed user test |
| Repeat load time (cached) | < 10 sec for cached extraction execution | Automated benchmark |
| AI call frequency | < 20% of total runs invoke AI | Run log analysis after 1 month |
| Mapping accuracy | > 90% correct column mappings without correction | Benchmark on diverse Excel samples |
| Drift detection rate | > 95% of semantic format changes caught | Synthetic drift test suite |
| Pipeline fix time reduction | 80% reduction vs. manual scripting | Before/after with pilot users |
| Contract evolution effort | < 2 min to update contract on format change | Timed user test |
| Adoption signal | 10 active users within 3 months | Opt-in telemetry |

---

## 8. Risks & Mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| AI-generated extraction has bugs | High | Sandboxed execution prevents side effects. Validation catches bad output. Logic is inspectable, not a black box |
| Cached extraction gets stale | Medium | Automatic AI fallback on validation failure. Source structure fingerprint detects changes before running stale logic |
| AI mapping unreliable on edge cases | High | Confidence scoring + human review for low confidence. Deterministic validation as safety net |
| Fingerprinting creates false positives | Medium | Configurable thresholds per column. Warn mode for new contracts. Easy to tune or disable |
| Scope creep toward full ETL platform | Medium | Strict "micro" positioning. One contract = one source. Orchestration via Dagster, not built-in |
| LLM cost too high | Medium | Caching means most runs are free. Local model support via Ollama. Amortized cost |
| Staged review becomes bottleneck | Medium | Auto-approve rules reduce burden. Timeout prevents stale data. Clear escalation |
| CLI-only limits adoption | Medium | Web UI in v2. CLI-first validates core value before UI investment |
| Contract concept too abstract for Sam | Medium | Contract wizard / NL builder in v2. Templates for common use cases |

---

## 9. Roadmap

| Phase | Timeline | Deliverables |
|---|---|---|
| v0.1 — Proof of concept | Month 1–2 | Contract engine, AI extraction (Claude), caching, sandboxed execution, basic fingerprinting, CLI, validation report |
| v0.2 — Battle-tested MVP | Month 3–4 | Staged review (CLI), auto-approve rules, confidence scoring, extraction inspection/editing, incremental loads, Postgres connector |
| v1.0 — Production-ready | Month 5–7 | Web UI with review interface, Dagster integration, Snowflake connector, contract templates, extraction pinning, learning from corrections |
| v1.x — Platform | Month 8+ | File watcher, quality dashboard, cross-column rules, BigQuery, Airflow operator, NL contract wizard, plugin architecture |

---

## 10. Open Questions

1. Should contracts support inheritance (base contract + source-specific overrides)?
2. How to handle multi-table contracts (one Excel with multiple logical tables)?
3. Pricing model: open-source core + hosted service? Pure OSS? Commercial license?
4. What's the right UX for contract evolution — migration scripts, auto-backfill, or manual?
5. Should fingerprint thresholds auto-calibrate based on historical variance, or always be manually set?
6. For staged review: should rejected data be archived for debugging, or fully discarded?
7. How should pegel present itself to Sam (non-technical user) in v1 when it's CLI-only?

---

*End of Document — pegel PRD v0.2*
