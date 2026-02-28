# Feature Research

**Domain:** Contract-first Excel/CSV-to-warehouse data ingestion CLI tool
**Researched:** 2026-02-28
**Confidence:** MEDIUM (ecosystem research via WebSearch; no directly comparable open-source product exists — pegel occupies a novel niche)

---

## Feature Landscape

### Table Stakes (Users Expect These)

Features any data ingestion CLI must have. Missing these = users abandon the tool before the second run.

| Feature | Why Expected | Complexity | Notes |
|---------|--------------|------------|-------|
| YAML contract definition (columns, types, nullability, constraints) | dlt, datacontract-cli, and every schema-registry tool use declarative YAML contracts as the primary interface. Users expect to define schema once and enforce it everywhere. | MEDIUM | Pydantic parses and validates the YAML contract internally; YAML is the user-facing surface. |
| Single-command run (`pegel run`) | CLI tools must be operable in one command. Sling, dlt CLI, and datacontract-cli all reduce the main action to a single verb. Multi-step required workflows are a dealbreaker for solo engineers. | LOW | Command must accept file path + contract path (or derive from project config). |
| Automatic header detection and column mapping | DuckDB's `read_csv` and `read_xlsx` auto-detect headers. Users have come to expect this as baseline — not something they should configure manually. | LOW | DuckDB handles most of this natively; the recipe must augment for ambiguous cases. |
| Type coercion (string → int/float/date) | Every ingest tool from Sling to dlt does automatic type coercion. Without it, every column lands as VARCHAR. | MEDIUM | German locale formats (1.000,50) are a hard requirement for this project and most tools fail here. |
| Row-level validation with pass/fail report | Great Expectations and datacontract-cli both produce per-row or per-expectation validation reports. Users need to know which rows failed and why before they trust the output. | MEDIUM | Report must show row index, column, expected vs actual, constraint violated. |
| DuckDB output (table write) | Zero-config local warehouse is the baseline expectation for embedded analytics tools in 2025/2026. | LOW | DuckDB managed `.duckdb` file in `.pegel/` is the right default. |
| Idempotent re-runs | ETL best practice: running the same ingestion twice must not duplicate rows. Every professional tool implements this. | MEDIUM | Overwrite-by-default on the target table is the simplest implementation for v0.1. |
| Run logging (timestamp, source, contract version, rows in/out) | Industry consensus: structured logs with row counts, source identifiers, and timestamps are non-negotiable for any production-adjacent tool. Users need audit trails. | LOW | A `runs` table in the DuckDB file is the natural home for this. |
| Contract version tracking (append-only history) | Data contracts change. datacontract-cli flags breaking changes; dlt tracks schema evolution. Users need to know which version of the contract was used for each run. | LOW | Simple `version` field in YAML + hash in the run log is sufficient for v0.1. |
| Meaningful error messages (not stack traces) | CLI tools are used by data analysts, not just engineers. Raw Python exceptions are a failure mode. Sling and Typer both invest heavily in human-readable errors. | LOW | Typer + custom exception hierarchy; never expose raw tracebacks to the user by default. |
| Data preview before load (first N rows with validation status) | Standard in Flatfile, OneSchema, and professional ETL tools. Users must be able to inspect what will be loaded before committing. Blind loading causes trust issues. | LOW | `--dry-run` or `pegel validate` showing first 10 rows with validation markers is sufficient. |

---

### Differentiators (Competitive Advantage)

Features that set pegel apart from dlt, sling, datacontract-cli, and Great Expectations. These are the product's raison d'être.

| Feature | Value Proposition | Complexity | Notes |
|---------|-------------------|------------|-------|
| AI-generated extraction recipes (Claude) | No tool in the market uses an LLM to generate Python extraction logic from observing messy Excel structure. Sling uses schema detection; pegel uses AI reasoning. This handles ambiguous header rows, merged cells, multi-table sheets — cases that rule-based tools fail on. | HIGH | The prompt design and recipe architecture (preflight + extract functions) is the core technical bet. |
| Recipe caching and deterministic replay | The cost-avoidance angle: AI is called only when the source structure actually changes. Subsequent runs are pure Python with no API calls. This makes pegel trustworthy for daily automation — unlike raw LLM pipelines. No comparable tool offers this pattern. | HIGH | Source fingerprint → recipe hash lookup is the key mechanism. Must be robust to minor encoding/whitespace changes that don't represent structural change. |
| Column fingerprinting and drift detection | Statistical fingerprints (value distributions, null rates, cardinality, format patterns) detect when a column has semantically drifted even if the header name is unchanged. Great Expectations requires you to write expectations manually; dlt detects schema changes but not semantic drift. | HIGH | The differentiated value: "your sales column now contains negative values 30% of the time — was this intentional?" |
| German/DACH locale handling as first-class feature | Decimal commas, period-as-thousand-separator, German date formats (TT.MM.JJJJ), and German boolean strings (Ja/Nein) are systematically unsupported by English-first tools. This is a concrete, defensible niche. | MEDIUM | The recipe generator prompt must be locale-aware; coercion functions must handle the full DACH locale set. |
| Zero-config setup (`pegel init`) | One command initializes a project with a managed DuckDB instance and an example contract. No server, no cloud, no YAML sprawl. Contrast with Great Expectations (heavy setup) or dlt (Python-first, less CLI UX). | LOW | `pegel init` creates `.pegel/` directory, a managed `data.duckdb`, and a `contracts/` scaffold. |
| `pegel recipe inspect` — human-readable recipe audit | Users can read the generated Python to understand what the AI decided to do. No other tool exposes its extraction logic this way. This builds trust and enables manual correction. | LOW | Pretty-print the recipe file with inline comments explaining each transformation step (ideally generated by the AI as part of the recipe). |
| Contract-gated loading (load only if validation passes) | dlt's schema contracts can block loading on schema violations, but not on data-quality violations. pegel blocks the load entirely unless the validation pass-rate exceeds a configurable threshold. This prevents bad data from entering the warehouse silently. | MEDIUM | v0.1: configurable `min_pass_rate` in the contract YAML; default 1.0 (all rows must pass). |

---

### Anti-Features (Commonly Requested, Often Problematic)

Features that seem like natural additions but would harm the product at this stage.

| Feature | Why Requested | Why Problematic | Alternative |
|---------|---------------|-----------------|-------------|
| Web UI / dashboard | Users want to see run history and validation results visually. | Doubles the engineering surface for v0.1. CLI-first users (the target persona) don't need it. A UI is a different product. | Terminal output + DuckDB queryable run log is sufficient. Users can use any BI tool on the DuckDB file. |
| Multi-file / directory ingestion | "I have 50 files with the same format" is a real use case. | Complicates recipe matching, run logging, and error surfaces significantly. Hard to get right without a proper job model. | Defer to v0.2. For v0.1, users can script `pegel run` in a shell loop. |
| Auto-correction / data repair | OneSchema's AI proactively suggests fixes. Attractive for non-technical users. | Mutation of source data is dangerous for a data-quality-focused tool. Creates liability and unpredictable outputs. | Fail loudly, report clearly, let the human fix the source. |
| Scheduled / automatic runs | File watcher or cron integration is an obvious ask. | Scheduling is an orchestration problem, not an ingestion problem. Bolting it on creates scope creep and fragile infrastructure. | Users should integrate `pegel run` with their existing scheduler (cron, Airflow, Dagster). |
| Cross-file deduplication / joining | "Merge this month's file with last month's" is frequently requested. | This is a transformation concern, not an ingestion concern. Conflates pegel's role. | Users should handle this in DuckDB/dbt after ingestion. pegel loads clean tables; downstream tools compose them. |
| Ollama / local LLM support | "I don't want to pay for Claude API" is a legitimate concern. | Supporting multiple AI backends in v0.1 means testing two code paths, two prompt formats, two failure modes. Ship with Claude, abstract the layer cleanly, add Ollama in v0.2. | Design the `AIClient` interface as pluggable. Don't implement Ollama yet. |
| Interactive column mapping UI | "Let me drag and drop columns to map them." | Terminal-based interactive UIs (curses, Textual) are complex to build and maintain. Not the pegel model — the AI maps columns. | If the AI mapping is wrong, fix the contract or annotate the recipe. |
| Staged human review / approval flow | "Show me changes before they go into the DB." | Requires persistent state, async handoffs, and a UI concept. Justified at team scale, overengineered for solo use. | `pegel validate` (dry-run with report) serves the preview need. Load is the commit. |
| Snowflake / BigQuery connectors | Natural expansion once DuckDB is working. | Multiple connectors in v0.1 means the load path is untested at depth for each target. DuckDB is the right vertical slice. | Design the `Loader` interface abstractly. Add connectors in v0.2 once the core pipeline is proven. |

---

## Feature Dependencies

```
[YAML contract definition]
    └──required by──> [Row-level validation]
    └──required by──> [Column fingerprinting + drift detection]
    └──required by──> [Contract-gated loading]
    └──required by──> [Contract version tracking]

[AI-generated extraction recipe]
    └──required by──> [Recipe caching + deterministic replay]
    └──required by──> [pegel recipe inspect]
    └──depends on──>  [Source fingerprint computation]

[Source fingerprint computation]
    └──required by──> [Recipe caching + deterministic replay]
    └──required by──> [Column fingerprinting + drift detection]

[Single-command run (pegel run)]
    └──depends on──>  [YAML contract definition]
    └──depends on──>  [AI-generated extraction recipe] (first run)
    └──depends on──>  [Recipe caching] (subsequent runs)
    └──depends on──>  [Row-level validation]
    └──depends on──>  [DuckDB output]
    └──depends on──>  [Run logging]

[Data preview (pegel validate)]
    └──depends on──>  [YAML contract definition]
    └──depends on──>  [Row-level validation]
    └──enhances──>    [Contract-gated loading]

[pegel init]
    └──produces──>    [managed DuckDB]
    └──produces──>    [contracts/ scaffold]
    └──required by──> [Zero-config first run]

[Run logging]
    └──depends on──>  [managed DuckDB] (runs table lives there)
    └──depends on──>  [Contract version tracking]
```

### Dependency Notes

- **Recipe caching requires source fingerprint computation:** The fingerprint is the cache key. Without a reliable fingerprint, caching either over-invalidates (too many AI calls) or under-invalidates (wrong recipe replayed on changed data). This is the hardest part of the system to get right.
- **Row-level validation requires contract definition:** Validation rules live in the contract YAML. No contract = no validation beyond type coercion.
- **Column fingerprinting enhances drift detection:** Fingerprints are computed at extract time; drift is detected by comparing current fingerprint to the stored fingerprint from the last successful run. This means the run log must store fingerprint snapshots.
- **pegel init is a prerequisite for zero-config UX:** Without `pegel init` setting up the managed DB and directory structure, every other command requires explicit path flags. Init makes defaults work.

---

## MVP Definition

### Launch With (v0.1)

The minimum that validates the core concept — AI-generated, cached, contract-validated ingestion.

- [x] `pegel init` — zero-config project setup with managed DuckDB and contract scaffold
- [x] YAML contract definition: columns, types, nullability, basic constraints (not-null, min, max, enum)
- [x] Single Excel/CSV ingestion with header detection (DuckDB native + openpyxl fallback)
- [x] AI recipe generation via Claude API (preflight + extract function pattern)
- [x] Source fingerprint computation and recipe caching (deterministic replay on cache hit)
- [x] Best-effort sandbox for recipe execution (import hooks + resource limits)
- [x] Type coercion including German locale formats (1.000,50 → float, TT.MM.JJJJ → date)
- [x] Row-level validation with pass/fail report (per-row, per-column, constraint violated)
- [x] Column fingerprinting and basic drift detection (null rate, cardinality, format pattern)
- [x] `pegel run` — full pipeline in one command
- [x] `pegel validate` — dry-run with validation report, no DB write
- [x] `pegel recipe inspect` — show cached recipe for a source file
- [x] `pegel status` — show last N runs with pass rates from run log
- [x] DuckDB output: managed `.pegel/data.duckdb` (default) or connect-to-existing
- [x] Run logging: timestamp, source file, contract version, recipe hash, rows in/out, pass rate
- [x] Contract version tracking: append-only history in YAML, version hash in run log
- [x] Meaningful error messages — no raw stack traces surfaced to users

### Add After Validation (v0.1.x)

Features to add once the core pipeline is proven reliable for the primary persona.

- [ ] `pegel recipe edit` — annotate or override specific recipe steps without full regeneration
- [ ] Auto-approve threshold in contract YAML — automatically load if pass-rate exceeds X%
- [ ] Staged review flow — show changes, require `--confirm` before loading
- [ ] MotherDuck connection support (already in DuckDB; just needs connection string handling)

### Future Consideration (v0.2+)

Defer until product-market fit is established with the solo data engineer persona.

- [ ] Multi-file / directory ingestion with job model — why: requires proper job state management
- [ ] Ollama / local LLM backend — why: abstract the AI layer cleanly first, then add backends
- [ ] Snowflake / BigQuery / Postgres connectors — why: vertical depth over horizontal breadth for v0.1
- [ ] Dagster / Airflow integration — why: pegel as a task, not an orchestrator
- [ ] Cross-column validation rules (derived columns, inter-column constraints) — why: complex validation DSL
- [ ] Learning from corrections — why: requires feedback loop infrastructure
- [ ] Extraction pinning (pin a recipe to a specific AI model version) — why: useful for reproducibility audits, not urgent for solo use

---

## Feature Prioritization Matrix

| Feature | User Value | Implementation Cost | Priority |
|---------|------------|---------------------|----------|
| `pegel run` (full pipeline) | HIGH | HIGH | P1 — core value proposition |
| YAML contract definition | HIGH | MEDIUM | P1 — everything depends on this |
| AI recipe generation + caching | HIGH | HIGH | P1 — the differentiator |
| Row-level validation + report | HIGH | MEDIUM | P1 — trust enabler |
| DuckDB output | HIGH | LOW | P1 — the destination |
| `pegel init` (zero-config) | HIGH | LOW | P1 — first-run experience |
| Type coercion (German locale) | HIGH | MEDIUM | P1 — primary use case |
| `pegel validate` (dry-run) | HIGH | LOW | P1 — safety gate |
| Run logging | MEDIUM | LOW | P1 — audit trail |
| Source fingerprinting | HIGH | MEDIUM | P1 — enables caching |
| Column fingerprinting + drift | MEDIUM | HIGH | P1 — key differentiator |
| Contract version tracking | MEDIUM | LOW | P1 — correctness |
| `pegel recipe inspect` | MEDIUM | LOW | P2 — transparency feature |
| `pegel status` | MEDIUM | LOW | P2 — usability |
| Meaningful error messages | HIGH | MEDIUM | P1 — retention |
| Sandbox recipe execution | MEDIUM | MEDIUM | P1 — safety for v0.1 |
| MotherDuck support | LOW | LOW | P2 — power users |
| Multi-file ingestion | MEDIUM | HIGH | P3 — v0.2 |
| Staged review flow | MEDIUM | HIGH | P3 — v0.2 |
| Ollama / local LLM | MEDIUM | MEDIUM | P3 — v0.2 |

**Priority key:**
- P1: Must have for v0.1 launch
- P2: Should have — add in v0.1.x once core is stable
- P3: Nice to have — future consideration, v0.2+

---

## Competitor Feature Analysis

| Feature | dlt | sling-cli | datacontract-cli | Great Expectations | pegel |
|---------|-----|-----------|------------------|--------------------|-------|
| YAML contract | Partial (schema evolution, not declarative contract) | None | Yes (Open Data Contract Standard) | Yes (Expectations in Python/YAML) | Yes — YAML-first |
| AI-powered extraction | No | No | No | No | Yes — core differentiator |
| Recipe caching | No | No | No | No | Yes — unique |
| Excel/CSV handling | Via sources | Yes (basic) | Import only | Via backends | Yes — primary input |
| German locale handling | No | No | No | No | Yes — explicit focus |
| Drift detection | Schema-level only | No | Breaking change detection | Statistical (manual expectations) | Semantic + statistical |
| CLI UX | Library-first | Good CLI | Good CLI | Heavy setup | Typer CLI, minimal config |
| Embedded warehouse | DuckDB supported | DuckDB supported | DuckDB supported | No native storage | DuckDB managed default |
| Row-level validation report | Partial | No | Yes (quality tests) | Yes — primary feature | Yes |
| Zero-config start | No | Moderate | Moderate | Heavy | Yes (pegel init) |
| Run history | No native | No | Partial | Data Docs | Yes (in managed DuckDB) |

**Key insight:** No existing tool combines contract-first definition, AI extraction, recipe caching, and semantic drift detection. pegel's differentiation is real and the niche is uncontested. The risk is execution complexity, not market fit.

---

## Sources

- [dlt schema contracts documentation](https://dlthub.com/docs/general-usage/schema-contracts) — MEDIUM confidence (official docs)
- [dlt intro](https://dlthub.com/docs/intro) — MEDIUM confidence (official docs)
- [sling-cli documentation](https://docs.slingdata.io/) — MEDIUM confidence (official docs)
- [datacontract-cli GitHub](https://github.com/datacontract/datacontract-cli) — MEDIUM confidence (official repo)
- [Great Expectations](https://greatexpectations.io/) — MEDIUM confidence (official site)
- [OneSchema features](https://www.oneschema.co/) — LOW confidence (marketing site, verified via comparison articles)
- [Flatfile vs OneSchema comparison](https://dataflowmapper.com/blog/flatfile-alternative-complex-data-onboarding) — LOW confidence (third party)
- [DuckDB Excel import](https://duckdb.org/docs/stable/guides/file_formats/excel_import) — HIGH confidence (official docs)
- [DuckDB taming wild CSVs](https://motherduck.com/blog/taming-wild-csvs-with-duckdb-data-engineering/) — MEDIUM confidence (official MotherDuck blog)
- [Data engineering pain points 2024-2025](https://medium.com/@anixlynch/top-10-data-engineering-pain-points-2024-2025-industry-level-vs-engineer-level-c433d66a267c) — LOW confidence (Medium post)
- [ETL best practices 2026](https://oneuptime.com/blog/post/2026-02-13-etl-best-practices/view) — LOW confidence (blog)
- [DuckDB + dbt drift detection](https://medium.com/@npavfan2facts/7-duckdb-dbt-tests-that-catch-data-drift-08b20414c569) — LOW confidence (Medium post)
- [Thoughtworks Technology Radar — Data Contract CLI](https://www.thoughtworks.com/radar/tools/data-contract-cli) — MEDIUM confidence (curated radar)

---

*Feature research for: contract-first Excel/CSV-to-warehouse data ingestion CLI (pegel)*
*Researched: 2026-02-28*
