# Roadmap: pegel

## Overview

pegel is built bottom-up: the contract engine and project foundation come first because every other component depends on them. A complete pipeline (with stubbed AI) comes second, enabling end-to-end testing. Real AI recipe generation and sandboxed execution replace the stub in phase three. Column fingerprinting and observability commands complete the v0.1 feature set in phase four. Phase five delivers MotherDuck support plus a hardening pass to make the tool dog-fooding-ready.

## Phases

**Phase Numbering:**
- Integer phases (1, 2, 3): Planned milestone work
- Decimal phases (2.1, 2.2): Urgent insertions (marked with INSERTED)

Decimal phases appear between their surrounding integers in numeric order.

- [x] **Phase 1: Foundation** - Contract engine, DuckDB connection, Excel/CSV parsing, `pegel init`, project scaffold (completed 2026-02-28)
- [x] **Phase 2: Pipeline** - Full `pegel run` pipeline with stub AI, type coercion, validation, run logging (completed 2026-02-28)
- [x] **Phase 3: AI & Sandbox** - Real Claude recipe generation, recipe caching, sandboxed execution (completed 2026-03-01)
- [x] **Phase 4: Fingerprinting & Observability** - Drift detection, `pegel recipe inspect`, `pegel status`, MotherDuck (completed 2026-03-01)

## Phase Details

### Phase 1: Foundation
**Goal**: User can initialize a pegel project and define a validated contract; the system can parse Excel and CSV source files into a DuckDB-backed working database
**Depends on**: Nothing (first phase)
**Requirements**: CONT-01, CONT-02, CONT-03, CONT-04, CONT-05, CONT-06, INGT-01, INGT-02, INGT-03, INGT-04, LOAD-01, LOAD-04, CLI-01, CLI-07
**Success Criteria** (what must be TRUE):
  1. User runs `pegel init` and gets a `.pegel/` directory with a managed DuckDB file and a contract scaffold
  2. User writes a YAML contract with column names, types, nullability, constraints, and semantic hints; pydantic validation rejects invalid definitions with clear messages
  3. User points the system at a `.xlsx` or `.csv` file; headers are detected automatically and openpyxl fallback handles merged-cell sheets
  4. Contract changes produce a new version; the version is tracked in the contract history
  5. Error messages for all CLI commands show human-readable text, never raw Python stack traces
**Plans**: 3 plans
  - [x] 01-01-PLAN.md — Contract engine: Pydantic models, YAML loader, versioning (TDD) — DONE 2026-02-28
  - [x] 01-02-PLAN.md — Infrastructure: DuckDB ConnectionManager, config discovery, CLI skeleton, error handler (TDD) — DONE 2026-02-28
  - [x] 01-03-PLAN.md — Parsing & Init: Excel/CSV parsing with header detection, `pegel init` command — DONE 2026-02-28

### Phase 2: Pipeline
**Goal**: User can run `pegel run` and `pegel validate` end-to-end: source file parsed, recipe executed (stub), output validated against contract, valid rows loaded to DuckDB, every run logged
**Depends on**: Phase 1
**Requirements**: INGT-05, INGT-06, INGT-07, INGT-08, RCPE-02, RCPE-03, RCPE-04, RCPE-05, VALD-01, VALD-02, VALD-03, LOAD-03, LOAD-05, CLI-02, CLI-03, CLI-06
**Success Criteria** (what must be TRUE):
  1. User runs `pegel run <contract> <file>` and rows are loaded into DuckDB; German locale numbers (1.000,50) and dates (TT.MM.JJJJ) are coerced correctly
  2. User runs `pegel validate <contract> <file>` and gets a row-level pass/fail report with the specific constraint violated per cell, but no data is written to the warehouse
  3. On a second run with the same source file, the cached recipe executes without any AI call
  4. Every run writes a log entry: timestamp, source file, contract version, recipe used (cached/stub), rows in/out, pass/fail rate
  5. A failed load never corrupts existing warehouse data (atomic writes)
**Plans**: 4 plans
  - [x] 02-01-PLAN.md — Coercion + Recipe Engine: German locale SQL coercion, source signature, stub recipe with cache (TDD) — DONE 2026-02-28
  - [x] 02-02-PLAN.md — Validation Engine: contract-driven row-level validation with per-cell failure reporting (TDD) — DONE 2026-02-28
  - [x] 02-03-PLAN.md — Loader + Run Log: atomic DuckDB append/replace loading, run log table (TDD) — DONE 2026-02-28
  - [x] 02-04-PLAN.md — Pipeline + CLI: run_pipeline/validate_pipeline orchestrators, `pegel run` and `pegel validate` commands, integration tests — DONE 2026-02-28

### Phase 3: AI & Sandbox
**Goal**: User gets a real AI-generated extraction recipe on first run or cache miss; every recipe executes in a sandboxed environment; recipe regeneration is transparent on failure
**Depends on**: Phase 2
**Requirements**: RCPE-01, RCPE-06, RCPE-07, SBOX-01, SBOX-02, SBOX-03, SBOX-04
**Success Criteria** (what must be TRUE):
  1. User runs `pegel run` on a new file; the system calls Claude, generates a Python recipe that maps source columns to contract columns (using name similarity, content analysis, and semantic hints), and caches it as a `.py` file
  2. Recipe execution runs in an isolated in-memory DuckDB instance with import allowlist enforced and configurable time and memory limits
  3. If a cached recipe fails or produces validation errors, the system transparently regenerates via Claude without user intervention
  4. Recipes only read the designated source file; no other filesystem access is possible during execution
**Plans**: 3 plans
  - [ ] 03-01-PLAN.md — Sandbox execution engine: in-memory DuckDB isolation, import allowlist, time limits, filesystem isolation (TDD)
  - [ ] 03-02-PLAN.md — AI recipe generation: Claude API integration, source stats, prompt design, column mapping (TDD)
  - [ ] 03-03-PLAN.md — Pipeline integration: wire AI + sandbox into runner, retry loop with error context, Rich spinner, metadata

### Phase 4: Fingerprinting & Observability
**Goal**: User can detect semantic drift in incoming data against historical baselines and inspect recipe and run state via dedicated CLI commands; MotherDuck cloud storage is available
**Depends on**: Phase 3
**Requirements**: VALD-04, VALD-05, VALD-06, LOAD-02, CLI-04, CLI-05
**Success Criteria** (what must be TRUE):
  1. After a successful load, column fingerprints (null rates, cardinality, value distributions, format patterns) are stored alongside the run log
  2. On the next run, incoming data is compared against stored fingerprints and deviations beyond configurable thresholds trigger actionable warnings or block the load, per column config (strict/warn/off)
  3. User runs `pegel recipe inspect <contract>` and sees the cached recipe code and its metadata (generated date, model, prompt version, source signature)
  4. User runs `pegel status <contract>` and sees contract version, recipe state, and the last N run history entries
  5. User can write validated data to MotherDuck by providing a MotherDuck connection string in place of a local DuckDB path
**Plans**: 3 plans
  - [ ] 04-01-PLAN.md — Fingerprint engine core: DDL, compute, compare, store + contract model extensions (TDD)
  - [ ] 04-02-PLAN.md — Pipeline integration: wire drift check into runner, MotherDuck in cmd_run, fingerprint reset CLI
  - [ ] 04-03-PLAN.md — CLI inspection commands: `pegel recipe inspect` + `pegel status`

## Progress

**Execution Order:**
Phases execute in numeric order: 1 -> 2 -> 3 -> 4 -> 5

| Phase | Plans Complete | Status | Completed |
|-------|----------------|--------|-----------|
| 1. Foundation | 3/3 | Complete    | 2026-02-28 |
| 2. Pipeline | 4/4 | Complete    | 2026-02-28 |
| 3. AI & Sandbox | 3/3 | Complete    | 2026-03-01 |
| 4. Fingerprinting & Observability | 3/3 | Complete   | 2026-03-01 |

### Phase 5: Make this SaaS-able (but still runnable as open source)

**Goal**: Restructure pegel into a uv workspace monorepo (pegel-core library + pegel-cli wrapper) with a StorageBackend Protocol abstraction so the core pipeline can run both as a local CLI tool and as a hosted service behind an API; zero behavior change for existing CLI users
**Requirements**: (architectural — no new v1 requirement IDs; enables future SaaS phases)
**Depends on:** Phase 4
**Success Criteria** (what must be TRUE):
  1. `pegel-core` is independently installable and importable; the pipeline runs without any CLI dependency
  2. `StorageBackend` Protocol defines the I/O boundary; `LocalBackend` implements it for the local filesystem
  3. `pegel-cli` is a thin wrapper that constructs `LocalBackend` and calls the core pipeline
  4. All existing tests pass with zero regression after the restructuring
  5. Parameterized tests prove pipeline behavior is identical across `LocalBackend` and `MockBackend`
  6. `pegel run`, `pegel validate`, `pegel status`, and all other CLI commands work exactly as before
**Plans**: 3 plans
  - [ ] 05-01-PLAN.md — StorageBackend Protocol + LocalBackend + uv workspace monorepo restructuring (TDD)
  - [ ] 05-02-PLAN.md — Wire backend into pipeline runner + update CLI commands to use LocalBackend
  - [ ] 05-03-PLAN.md — Parameterized dual-backend tests + hardening + full suite verification
  