# Phase 5: Make this SaaS-able (but still runnable as open source) - Context

**Gathered:** 2026-03-01
**Status:** Ready for planning

<domain>
## Phase Boundary

Refactor pegel's internals so the core pipeline can run both as a local CLI tool (current behavior) and as a hosted service behind an API. This phase delivers the architectural groundwork — storage abstraction, core library extraction, API-ready interfaces — not a full SaaS product. The open-source CLI continues to work exactly as before.

</domain>

<decisions>
## Implementation Decisions

### Open source vs SaaS split
- Everything stays free: full pipeline including AI recipe generation remains open source
- SaaS adds convenience (hosting, managed API keys, dashboard) — not capabilities
- Licensing: MIT / fully permissive — compete on convenience, not restrictions

### Phase scope
- Architectural groundwork only — no web dashboard, no hosted deployment in this phase
- Extract core library from CLI, add storage/backend abstraction, make interfaces API-ready
- The SaaS product itself (API server, auth, deployment) is a future phase built on top

### Core library extraction
- Separate `pegel-core` (library) from `pegel-cli` (CLI layer)
- Core contains: contracts, pipeline, parsing, validation, sandbox, AI recipe generation
- CLI becomes a thin wrapper that calls core with a local storage backend
- Future SaaS server calls the same core with a remote storage backend

### Storage abstraction
- Introduce a backend interface: `LocalBackend` (current `.pegel/` behavior) and `RemoteBackend` (talks to API, future)
- Backend handles: contract storage, recipe caching, run log persistence, warehouse connection
- CLI uses `LocalBackend` by default — zero behavior change for open-source users
- `RemoteBackend` is the integration point for future SaaS — defined as interface in this phase, not fully implemented

### Configuration and connection model
- `TargetSpec` already has `connection` and `warehouse` fields — extend these to support remote backends
- Connection strings support: local DuckDB path, MotherDuck token, future SaaS endpoint
- API key / auth token passed via environment variable (like `ANTHROPIC_API_KEY` today)

### Claude's Discretion
- Internal package structure (monorepo layout, package boundaries)
- Exact backend interface design (abstract base class vs protocol)
- How to handle the run log abstraction (currently DuckDB table — needs to work across backends)
- Test strategy for backend abstraction (mock backends, integration tests)

</decisions>

<specifics>
## Specific Ideas

- "SaaS-able" means the architecture supports it — not that we ship a SaaS product in this phase
- The refactor should be invisible to current CLI users: `pegel run/validate/init` works exactly the same
- TargetSpec's existing `connection: str = "local"` and `warehouse: str = "duckdb"` fields were designed for this extension
- Future SaaS UX should support: file upload via API, CLI push to cloud (`pegel run --remote`), managed Anthropic API keys
- Target SaaS users are data engineers/developers (not business analysts) — API-first, dashboard later
- FastAPI is the likely API framework for the future server (Python ecosystem, natural fit)

</specifics>

<code_context>
## Existing Code Insights

### Reusable Assets
- `ConnectionManager` (`db/connection.py`): Already accepts string paths — extend to MotherDuck/remote
- `TargetSpec` (`contracts/models.py`): Has `connection` and `warehouse` fields ready for extension
- `RunContext` (`pipeline/context.py`): Typed state carrier — can be extended with backend reference
- `run_pipeline` / `validate_pipeline` (`pipeline/runner.py`): Main orchestrators to refactor around backend abstraction

### Established Patterns
- Config discovery via `find_pegel_dir()` walks up directory tree — needs backend-aware variant
- Recipe caching uses file system directly — needs abstraction
- Run logging writes to DuckDB table `pegel_runs` — needs to work through backend
- Error handling wraps all commands with `run_with_error_handling()` — pattern should extend to API errors

### Integration Points
- `config.py`: `find_pegel_dir()`, `get_db_path()`, `get_contracts_dir()` — these become backend methods
- `pipeline/runner.py`: `_get_contract_dir()`, recipe file I/O — abstract behind backend
- `pipeline/recipe.py`: `load_cached_recipe()`, `save_recipe()` — file operations to abstract
- `cli/app.py`: Command registration — future server registers same commands as API endpoints

</code_context>

<deferred>
## Deferred Ideas

- API server implementation (FastAPI endpoints, auth, file upload) — future phase
- Web dashboard for run history and validation reports — future phase
- Team collaboration (shared contracts, RBAC) — future phase
- Managed Anthropic API key proxying — future phase (SaaS billing feature)
- Scheduled/automated runs — future phase
- `pegel login` / `pegel push` / `pegel pull` cloud sync commands — future phase

</deferred>

---

*Phase: 05-make-this-saas-able-but-still-runnable-as-open-source*
*Context gathered: 2026-03-01*
