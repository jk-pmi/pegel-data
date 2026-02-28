# Project Research Summary

**Project:** pegel
**Domain:** Contract-first Excel/CSV-to-DuckDB data ingestion CLI with AI recipe generation
**Researched:** 2026-02-28
**Confidence:** HIGH (stack, architecture, pitfalls) / MEDIUM (features — no direct comparable exists)

## Executive Summary

Pegel occupies a genuinely novel niche: a contract-first CLI that uses Claude to generate and cache Python extraction recipes for messy Excel/CSV files, with DuckDB as the embedded warehouse. No existing tool (dlt, sling, datacontract-cli, Great Expectations) combines AI-driven extraction, deterministic recipe replay, and semantic drift detection in a zero-config CLI. The differentiation is real, and the competitive gap is uncontested. The engineering bet is that an LLM can reliably generate short, auditable extraction functions for the common cases where rule-based parsers break down — merged cells, buried header rows, DACH locale formats, multi-table sheets.

The recommended approach is a 7-stage pipeline (Parse, Recipe Lookup, AI Generate, Execute, Validate, Load, Persist) with a RunContext dataclass threading state through stages and DuckDB as the sole data manipulation layer throughout. The AI client (Claude, via the Anthropic SDK) is invoked only on cache misses — the source structure fingerprint is the cache key, so repeat runs against unchanged file structures are purely local Python. The stack is modern and well-chosen: uv for project management, Typer for CLI, Pydantic v2 for contract validation, DuckDB 1.4+ for all data operations, and the Anthropic SDK for Claude access. All version choices are current as of February 2026.

The most consequential risks are: (1) cache key design — getting the cache key wrong (missing contract hash or model version) causes silent stale recipe replays, which is a high-cost-to-fix mistake after deployment; (2) Excel date and number parsing edge cases, particularly the 1900/1904 date system ambiguity and German locale number formats, which fail silently with plausible-looking but wrong values; and (3) recipe execution sandbox limitations — the import-hook approach is best-effort, not a real security boundary, and this must be communicated clearly rather than treated as a solved problem. All three risks have known mitigations that should be designed in from the start, not retrofitted.

---

## Key Findings

### Recommended Stack

The stack is Python 3.11+, DuckDB 1.4.4 as the primary data engine, Typer 0.24.1 for CLI, Pydantic v2 for contract schema validation, the `anthropic` SDK (0.84.0) for Claude API access, and openpyxl as the Excel fallback parser for complex sheets. uv replaces pip+virtualenv and should be the only dependency management tool used. The `src/` layout is required for correct package isolation. The `duckdb` Excel extension (`read_xlsx()`) is the fast path for clean tabular sheets; openpyxl is the fallback for merged cells, formulas, and multi-sheet inspection. fastexcel (Rust-backed) is available for large file profiling but not essential for v0.1.

**Core technologies:**
- **Python 3.11+**: Runtime — fine-grained error messages, tomllib in stdlib, fastest CPython to date
- **DuckDB 1.4.4**: Primary data engine — embeddable OLAP, native CSV/Excel reader, zero-config, MotherDuck hybrid cloud path
- **Typer 0.24.1**: CLI framework — type-hint inference, auto-help, rich integration (use `typer` package directly, not deprecated `typer-cli`)
- **Pydantic v2 (2.12.5)**: Contract schema definition and YAML-to-model validation — Rust core, 5-50x faster than v1
- **anthropic SDK (0.84.0)**: Claude API — official, typed, streaming capable; no LangChain/LiteLLM needed for single-provider
- **openpyxl 3.1.x**: Excel fallback — required for merged cells, formula detection, multi-sheet inspection
- **uv (latest)**: Dependency management — replaces pip+virtualenv, 10-100x faster, lock files, standard pyproject.toml

**What not to use:** pandas as primary data layer (50MB+ dep, DuckDB SQL is superior for ETL), xlrd (dropped xlsx in 2020), RestrictedPython (not a real sandbox), LangChain (overkill for single-provider), `typer-cli` package (deprecated since 0.12.1).

### Expected Features

The MVP (v0.1) feature set is well-defined and internally consistent. The feature dependency graph is clear: contract YAML is the foundation everything else depends on; source fingerprint computation enables recipe caching; recipe caching enables the cost-efficient AI-on-miss pattern; and all validation features require the contract. The `pegel init` command is a prerequisite for zero-config first-run experience.

**Must have (table stakes):**
- `pegel init` — zero-config project setup with managed DuckDB and contract scaffold
- YAML contract definition (columns, types, nullability, constraints)
- Single-command `pegel run` executing the full pipeline
- AI recipe generation (Claude) with source fingerprint caching and deterministic replay
- Type coercion including German locale formats (1.000,50 → float, TT.MM.JJJJ → date)
- Row-level validation with pass/fail report (per-row, per-column, constraint violated)
- DuckDB output to managed `.pegel/pegel.duckdb`
- `pegel validate` — dry-run with validation report, no DB write
- Run logging (timestamp, source, contract version, recipe hash, rows in/out, pass rate)
- Meaningful error messages — no raw tracebacks surfaced to users

**Should have (differentiators):**
- Column fingerprinting and semantic drift detection (null rate, cardinality, value distribution)
- `pegel recipe inspect` — human-readable audit of the AI-generated recipe
- `pegel status` — last N runs from run log
- Best-effort recipe execution sandbox (import hooks + resource limits)
- Contract version tracking (append-only history, version hash in run log)

**Defer to v0.1.x:**
- MotherDuck connection support (DuckDB already supports it; just needs connection string handling)
- `pegel recipe edit` — annotate or override recipe steps without full regeneration
- Auto-approve threshold for pass-rate-based loading

**Defer to v0.2+:**
- Multi-file/directory ingestion (requires job model)
- Ollama/local LLM backend (design AIClient as pluggable interface now; implement later)
- Snowflake/BigQuery/Postgres connectors (vertical depth first)
- Web UI, scheduling, staged review flow, cross-file joins

### Architecture Approach

The system is a 7-stage sequential pipeline with a `RunContext` dataclass as the single state object threaded through stages. Each stage is a pure function `(ctx: RunContext) -> RunContext`, independently testable without running the full pipeline. The CLI layer (Typer) is thin: it parses args, calls the orchestrator, formats output, and sets exit codes. All business logic lives in `pipeline/`. DuckDB is accessed through a single `ConnectionManager` that holds one connection per run — this is non-negotiable given DuckDB's single-writer-per-file constraint. Recipes are stored as filesystem key-value (`.pegel/recipes/{contract}/{signature}.py`); Stage 7 saves the recipe only after Stage 6 (Load) succeeds, preventing cache poisoning from broken recipes.

**Major components:**
1. **CLI layer** (`cli/`) — Typer commands, one file per command group; no business logic
2. **Pipeline orchestrator** (`pipeline/orchestrator.py`) — sequences 7 stages, threads RunContext, handles stage failures and exit codes
3. **Parser** (`pipeline/stages/s1_parse.py`) — detects encoding/headers/sheets, computes source signature (schema hash, not content hash)
4. **AI Client** (`ai/claude.py`) — ClaudeClient implementing `AIClient` Protocol; isolated, mockable, swappable
5. **Sandbox executor** (`recipes/sandbox.py`) — import restriction hooks + resource limits; loads recipe from filesystem path
6. **Validator** (`validation/`) — structural (types, nullability, constraints) + semantic (fingerprints, drift detection)
7. **DuckDB ConnectionManager** (`db/connection.py`) — single connection per run via context manager; passed through RunContext
8. **Recipe Store** (`recipes/store.py`) — filesystem key-value; get/save by (contract_name, source_signature)

Build order is strictly bottom-up: contracts models → DB connection → recipe store → RunContext → stages s1 through s7 → orchestrator → CLI.

### Critical Pitfalls

1. **DuckDB file lock causes mysterious multi-process failures** — Always open DuckDB connections in a `with` context manager and close immediately after use. For read-only commands (`pegel status`), use `read_only=True`. Surface a clear human-readable error instead of the raw IO Error. Design in from Phase 1.

2. **Cache key underspecification causes silent stale recipe replay** — The cache key must include: `hash(source_signature + contract_hash + model_version + prompt_template_version)`. Omitting the contract hash means contract changes silently replay wrong recipes. Omitting the model version means AI updates produce phantom cache hits. This is the highest-cost-to-fix mistake post-launch.

3. **German number formats fail silently with wrong values** — `float("1.234,56")` raises ValueError; naive `.replace(",", ".")` produces `1.234` instead of `1234.56`. The AI system prompt must explicitly state German locale assumptions with concrete examples. Include German locale fixtures in the test suite from day one.

4. **Excel date serial numbers are ambiguous without cell format metadata** — openpyxl may return raw floats instead of datetime objects for German date format strings. The 1904 date system (Mac Excel legacy) shifts all dates by 1,462 days. Validate that detected date columns contain datetime objects, not floats. Test with a 1904-system Excel fixture.

5. **Best-effort sandbox is a speed bump, not a security boundary** — Python import hooks have well-known escape paths (class hierarchy traversal, `__import__('importlib')`, C-extension bypasses). The sandbox catches accidents (recipe accidentally imports `requests`), not malice. Document this explicitly. The real defense is the architectural constraint: recipes call `pegel.transforms.*` functions and DuckDB SQL, not arbitrary file I/O.

---

## Implications for Roadmap

Based on the research findings, the architecture's build-order dependency graph, and the pitfall-to-phase mapping from PITFALLS.md, the following phase structure is recommended:

### Phase 1: Foundation and Infrastructure

**Rationale:** The entire system depends on contracts (schema definition), DuckDB connection management, the CLI skeleton, and Excel/CSV parsing being correct before any pipeline logic is built. Three critical pitfalls (DuckDB file lock, Excel date ambiguity, merged cell handling) must be addressed here — retrofitting them is expensive. Exit codes must also be correct from the first command implementation, or CI scripting will be broken from day one.

**Delivers:** Working `pegel init` command, contract YAML parsing and Pydantic validation, DuckDB ConnectionManager with proper lock handling, basic Excel/CSV parsing with openpyxl fallback, and CLI skeleton with correct exit codes.

**Addresses from FEATURES.md:** `pegel init`, YAML contract definition, DuckDB output (managed `.pegel/pegel.duckdb`), meaningful error messages, zero-config setup.

**Avoids from PITFALLS.md:** DuckDB file lock (Pitfall 1), Excel date serial number ambiguity (Pitfall 4), merged cells/multi-level headers (Pitfall 5), Typer exit codes (Pitfall 11), MotherDuck offline handling (Pitfall 9).

### Phase 2: Pipeline Orchestration and Data Flow

**Rationale:** With foundation components in place, build the 7-stage pipeline orchestrator and RunContext. This phase wires components together but stubs the AI client (use a hardcoded sample recipe) to enable end-to-end testing before the AI integration is complete. Source fingerprint computation and recipe store must be built here because they are the structural backbone of the caching system.

**Delivers:** Full `pegel run` pipeline (parse → lookup → [stub AI] → execute → validate → load → persist), RunContext dataclass, RecipeStore, source signature computation, row-level validation with pass/fail report, run logging.

**Addresses from FEATURES.md:** Single-command `pegel run`, idempotent re-runs, row-level validation with pass/fail report, run logging, contract version tracking, `pegel validate` dry-run.

**Avoids from PITFALLS.md:** Anti-pattern of saving recipe before successful load (Pitfall: cache poisoning), silent VARCHAR truncation (Pitfall 8), source file re-reading in multiple stages (Anti-Pattern 5).

**Uses from STACK.md:** DuckDB Python API, Pydantic v2 models, PyYAML safe_load, Typer CLI callbacks calling orchestrator (not containing pipeline logic).

### Phase 3: AI Recipe Generation and Caching

**Rationale:** The AI client and recipe generation prompt can only be meaningfully designed after the pipeline is working with stub recipes. The cache key design is load-bearing and must be correct on first implementation — the pitfalls research identifies this as the highest-cost-to-fix mistake post-launch. German locale handling belongs in the prompt design phase, not later.

**Delivers:** `ClaudeClient` implementing the `AIClient` Protocol, recipe generation prompt with German locale guidance, complete cache key (source signature + contract hash + model version + prompt template version), recipe invalidation on contract change, best-effort sandbox executor with import hooks and resource limits.

**Addresses from FEATURES.md:** AI-generated extraction recipes, recipe caching and deterministic replay, German/DACH locale handling as first-class feature, best-effort sandbox for recipe execution, `pegel recipe inspect`.

**Avoids from PITFALLS.md:** LLM non-determinism/cache key underspecification (Pitfall 3 and 10), German number format silent failures (Pitfall 6), sandbox overconfidence (Pitfall 2), fingerprint false positives on row additions (Pitfall 7), LLM prompt including full file content (Performance Trap).

**Uses from STACK.md:** anthropic SDK 0.84.0, claude-sonnet-4-6 as default model, temperature=0.1 for deterministic code generation, explicit max_tokens to prevent truncated recipes.

### Phase 4: Fingerprinting, Drift Detection, and Observability

**Rationale:** Column fingerprinting and semantic drift detection are the key differentiator beyond basic validation. They build on the pipeline infrastructure from Phase 2 and the validated extraction outputs from Phase 3. `pegel status` and `pegel recipe inspect` are low-effort but complete the UX story for the primary persona.

**Delivers:** Column fingerprint computation (cardinality, null rates, value distribution per column), two-tier fingerprint model (structure fingerprint for cache invalidation vs. data fingerprint for drift alerting), drift detection with actionable warnings, `pegel status` command, `pegel recipe inspect` command.

**Addresses from FEATURES.md:** Column fingerprinting and drift detection, `pegel status`, `pegel recipe inspect`, contract-gated loading with configurable pass-rate threshold.

**Avoids from PITFALLS.md:** Fingerprint false positives (Pitfall 7 — separate structure and data fingerprints), fingerprinting entire file content on every run (Performance Trap).

### Phase 5: Polish, Edge Cases, and v0.1 Hardening

**Rationale:** Before shipping v0.1, a focused pass on UX quality, error message quality, security checklist verification, and test coverage of edge cases (German fixtures, 1904 date system, merged cells). MotherDuck support can be added here with minimal code change (connection string swap only).

**Delivers:** Validated German locale test fixtures (numbers and dates), 1904 date system handling, complete UX error messages (per-column failure counts with first N failing values), LLM API timeout handling, MotherDuck connection support, completion of the "Looks Done But Isn't" checklist from PITFALLS.md.

**Addresses from FEATURES.md:** MotherDuck connection (v0.1.x feature, low implementation cost), all error message UX improvements, data preview formatting.

**Avoids from PITFALLS.md:** All UX pitfalls (generic error messages, silent 100%-failure success, no progress indicator during LLM call), security mistakes checklist, logging sensitive data values.

---

### Phase Ordering Rationale

- Phases 1 and 2 must come before Phase 3 because the AI client is injected into the pipeline as a dependency — the pipeline interface is the contract for the AI integration. Testing Phase 3 without a working pipeline is impossible.
- Phase 3 must come before Phase 4 because fingerprinting operates on validated extraction outputs. Fingerprinting a broken or unstubbed extract would give meaningless baselines.
- Phase 5 is last by design: it is a hardening pass, not a feature phase. All architecture decisions must be locked before the edge-case and UX pass.
- The strict bottom-up build order from ARCHITECTURE.md (contracts → DB → recipe store → RunContext → stages → orchestrator → CLI) is embedded within Phase 1 and Phase 2.

---

### Research Flags

**Phases needing deeper research during planning:**

- **Phase 3 (AI Recipe Generation):** The prompt design for recipe generation is the core technical bet of the product. The exact prompt structure, what schema information to include, how to convey German locale requirements, and how to constrain the AI to DuckDB SQL + `pegel.transforms.*` calls needs careful design and iteration. Plan to allocate a `/gsd:research-phase` or at least a dedicated design spike.
- **Phase 4 (Fingerprinting):** Drift detection thresholds are a tuning problem with no established industry standard for this use case. Research confidence is MEDIUM. The two-tier model (structure vs. data fingerprint) is the right pattern, but the specific metrics and alert thresholds will need empirical calibration.

**Phases with standard patterns (research-phase optional):**

- **Phase 1 (Foundation):** All technology choices are well-documented with official sources. DuckDB connection management, Pydantic v2 patterns, Typer CLI structure, and openpyxl merged cell handling all have clear official documentation.
- **Phase 2 (Pipeline):** The RunContext/stage-function pipeline pattern is a standard design; no novel research needed. The architecture is fully specified in ARCHITECTURE.md with working code examples.
- **Phase 5 (Polish):** Edge case handling and UX improvements follow directly from the checklist in PITFALLS.md. No research needed — it is a verification and implementation pass.

---

## Confidence Assessment

| Area | Confidence | Notes |
|------|------------|-------|
| Stack | HIGH | All library versions verified against PyPI and official docs as of 2026-02-28. Claude model IDs verified against official Anthropic docs. |
| Features | MEDIUM | No directly comparable open-source product exists; research synthesized from ecosystem analysis of adjacent tools (dlt, sling, datacontract-cli, Great Expectations). The competitor gap analysis is credible but not based on head-to-head user research. |
| Architecture | HIGH | Official docs for DuckDB concurrency, Typer subcommand patterns, and uv project layout. Pipeline design is synthesized from project requirements + established pipeline architecture patterns — no single authoritative source, but well-grounded. |
| Pitfalls | HIGH | DuckDB concurrency, Excel date parsing, and sandbox limitations sourced from official docs and CVE database. LLM non-determinism sourced from peer-reviewed ACM paper. German locale handling sourced from authoritative language references. |

**Overall confidence:** HIGH

### Gaps to Address

- **Prompt design for recipe generation:** The specific structure of the AI prompt (what schema information, how many sample rows, how to represent German locale constraints) is not yet validated. The right design will likely emerge through iteration in Phase 3. Plan for prompt versioning from day one so that improvements don't invalidate the cache silently.
- **Drift detection thresholds:** The specific thresholds for what constitutes "significant" distribution drift (null rate change, cardinality change) are not established. Use conservative defaults initially; expose them as configurable contract fields so users can tune per-column.
- **Windows sandbox compatibility:** `resource.setrlimit` is POSIX-only. On Windows, CPU and memory limits for recipe execution are not enforceable via the Python stdlib. This is a known gap — document it clearly. `signal.alarm` for timeouts is also Unix-only. The Windows fallback is `threading.Timer` for timeout, and no memory limit enforcement.
- **xls (legacy binary Excel) support:** Explicitly out of scope for v0.1. xlrd cannot handle xlsx and is the only Python library for xls. Document this as a known limitation in `pegel init`-generated contract templates.

---

## Sources

### Primary (HIGH confidence)
- [DuckDB PyPI](https://pypi.org/project/duckdb/) — version 1.4.4 confirmed
- [DuckDB Concurrency docs](https://duckdb.org/docs/stable/connect/concurrency) — file lock behavior
- [DuckDB Excel Extension docs](https://duckdb.org/docs/stable/core_extensions/excel) — read_xlsx capabilities and limitations
- [Anthropic Claude Models docs](https://platform.claude.com/docs/en/about-claude/models/overview) — model IDs, pricing, context windows
- [Pydantic v2 validators docs](https://docs.pydantic.dev/latest/concepts/validators/) — field_validator, model_validator patterns
- [uv projects guide](https://docs.astral.sh/uv/guides/projects/) — pyproject.toml, entry points, src/ layout
- [Typer subcommand docs](https://typer.tiangolo.com/tutorial/subcommands/add-typer/) — command structure
- [openpyxl Date/Time docs](https://openpyxl.readthedocs.io/en/stable/datetime.html) — 1900/1904 system
- [CVE-2025-22153](https://www.sentinelone.com/vulnerability-database/cve-2025-22153/) — RestrictedPython sandbox escape
- [ACM — LLM Hallucinations in Code Generation](https://dl.acm.org/doi/abs/10.1145/3728894) — LLM non-determinism at temperature=0
- [MotherDuck connection docs](https://motherduck.com/docs/key-tasks/authenticating-and-connecting-to-motherduck/connecting-to-motherduck/) — connection string format

### Secondary (MEDIUM confidence)
- [dlt schema contracts docs](https://dlthub.com/docs/general-usage/schema-contracts) — competitor feature analysis
- [datacontract-cli GitHub](https://github.com/datacontract/datacontract-cli) — competitor feature analysis
- [sling-cli docs](https://docs.slingdata.io/) — competitor feature analysis
- [Thoughtworks Technology Radar — Data Contract CLI](https://www.thoughtworks.com/radar/tools/data-contract-cli) — market positioning
- [openpyxl merged cells handling](https://gist.github.com/tchen/01d1d61a985190ff6b71fc14c45f95c9) — merge unmerge pattern
- [Python sandbox complexity (Checkmarx)](https://checkmarx.com/zero-post/glass-sandbox-complexity-of-python-sandboxing/) — sandbox limitations

### Tertiary (LOW confidence)
- [Flatfile vs OneSchema comparison](https://dataflowmapper.com/blog/flatfile-alternative-complex-data-onboarding) — feature expectation context
- [Medium — data engineering pain points 2024-2025](https://medium.com/@anixlynch/top-10-data-engineering-pain-points-2024-2025-industry-level-vs-engineer-level-c433d66a267c) — user pain point validation
- [Herrmann.tech — international data formats in Python](https://herrmann.tech/en/blog/2021/02/05/how-to-deal-with-international-data-formats-in-python.html) — German locale patterns

---
*Research completed: 2026-02-28*
*Ready for roadmap: yes*
