# pegel

## What This Is

pegel is a CLI tool that lets data teams define a data contract (target schema with types, constraints, and validation rules) and then uses AI to automatically transform messy Excel/CSV files into clean, warehouse-ready tables. The AI-generated extraction logic is cached as executable Python code ("recipes"), so repeat loads run deterministically without LLM calls unless the input structure changes.

## Core Value

Messy Excel files become queryable warehouse tables through a contract — first run uses AI, every subsequent run replays cached logic instantly. You only pay for AI when something actually changes.

## Requirements

### Validated

(None yet — ship to validate)

### Active

- [ ] YAML-based contract definition (columns, types, nullability, basic constraints)
- [ ] Single Excel/CSV file ingestion with header detection
- [ ] AI-powered extraction recipe generation via Claude API
- [ ] Extraction recipe caching and deterministic replay
- [ ] Source signature computation for recipe matching
- [ ] Sandboxed recipe execution (best-effort: import restrictions + resource limits)
- [ ] Type coercion including German locale formats (1.000,50 → float)
- [ ] Structural validation with row-level pass/fail report
- [ ] Column fingerprinting and basic drift detection
- [ ] DuckDB output (local file or MotherDuck)
- [ ] Managed DuckDB by default, connect-to-existing optionally
- [ ] CLI: `pegel init`, `pegel run`, `pegel validate`, `pegel recipe inspect`, `pegel status`
- [ ] Contract versioning (append-only history)
- [ ] Data preview before loading (first N rows with validation status)
- [ ] Run logging (timestamp, source file, contract version, recipe used, rows in/out, pass/fail)

### Out of Scope

- Staged human review / approval flow — deferred to v0.2
- Auto-approve rules — deferred to v0.2
- Web UI — CLI-only for v0.1
- Dagster / Airflow integration — deferred to v0.2+
- Snowflake / BigQuery / Postgres connectors — DuckDB only for v0.1
- File watcher / auto-trigger — manual runs only
- Learning from corrections — deferred
- Cross-column rules and derived columns — deferred
- Extraction pinning — deferred to v0.2
- Multi-locale support — German/DACH focus for v0.1
- Ollama / local model support — Claude-only for v0.1, abstract AI layer later
- Recipe editing via CLI — deferred to v0.2

## Context

- Author has detailed PRD (v0.2) and TDD (v0.2) documents in the repo root
- The product targets a gap: no existing tool combines contract-first ingestion, AI extraction caching, and data-aware validation for messy Excel-to-warehouse pipelines
- Primary persona for MVP: "Alex" — solo data person getting 5 different Excel formats from 5 departments
- The tool name "pegel" is German for "level/gauge" — fitting for a data measurement/quality tool
- DuckDB chosen for embeddability, zero-dependency, fast columnar processing, and native Excel/CSV reading
- Recipe architecture: Python files with `preflight()` and `extract()` functions, all data ops via DuckDB SQL
- Fingerprinting uses value distributions, format patterns, cardinality, null rates to detect semantic drift

## Constraints

- **Tech stack**: Python 3.11+, DuckDB, Typer (CLI), Pydantic (contract validation), PyYAML, openpyxl (fallback Excel parsing)
- **AI layer**: Claude API only for v0.1 (pluggable abstraction later)
- **Packaging**: uv project
- **Sandbox**: Best-effort (import hooks + resource limits) — no containers for MVP
- **Locale**: German/DACH data formats as primary test ground
- **Quality bar**: Dog-fooding ready — must actually work reliably for day-to-day data work, not just demo

## Key Decisions

| Decision | Rationale | Outcome |
|----------|-----------|---------|
| Claude-only AI for v0.1 | Ship faster, abstract later. Avoids premature generalization | — Pending |
| Defer staged review to v0.2 | Simplifies MVP significantly. Auto-load with validation report is sufficient for solo use | — Pending |
| Best-effort sandbox | Full container isolation is overkill for MVP. Import hooks + resource limits catch the obvious cases | — Pending |
| DuckDB managed + connect-to-existing | Default creates .duckdb in .pegel/ for zero-config. Power users bring their own DB or MotherDuck | — Pending |
| Typer for CLI | Modern, less boilerplate than Click, built on Click so compatible | — Pending |
| uv for project management | Modern Python tooling, fast, reliable | — Pending |
| German/DACH locale focus | Author's primary use case. Multi-locale is straightforward to add later | — Pending |

---
*Last updated: 2026-02-28 after initialization*
