# Phase 5: Make this SaaS-able (but still runnable as open source) - Context

**Gathered:** 2026-03-01
**Updated:** 2026-03-01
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

### Package split strategy
- uv workspace monorepo: `packages/pegel-core` and `packages/pegel-cli` each with own `pyproject.toml`
- `pegel-cli` depends on `pegel-core`; uv workspace manages both
- Core library is independently installable (`pip install pegel-core`) for embedding in custom Python apps
- Future SaaS server lives in same repo as separate package (`packages/pegel-server`) when built
- Clean break on imports — no backward-compat re-exports. Pre-1.0 project with single user, clean is better than clever
- `pip install pegel` remains the main entry point (meta-package or alias for pegel-cli)

### Backend abstraction
- Full abstraction across all 6 identified touchpoints behind a Backend protocol:
  1. Project discovery (`find_pegel_dir` → `backend.get_project_root()`)
  2. Recipe cache I/O (`save_recipe`/`load_cached_recipe` → `backend.save_recipe()`/`backend.load_recipe()`)
  3. Run log persistence (`write_run_log` → `backend.write_run_log()`)
  4. Fingerprint storage (`save_fingerprint_baseline`/`check_drift` → `backend.save_fingerprint()`/`backend.check_drift()`)
  5. Connection lifecycle (`ConnectionManager` → `backend.get_connection()`)
  6. Contract storage (`get_contracts_dir` → `backend.load_contract()`/`backend.save_contract()`)
- Python Protocol (structural typing), not ABC — more Pythonic, easier to mock
- Backend lives on RunContext (`ctx.backend`) — pipeline stages call `ctx.backend.save_recipe()` etc.
- Source file parsing stays separate: SaaS server downloads/stages files locally before calling pipeline. Parser always works with local file paths.

### Migration path
- Zero migration needed for existing `.pegel/` projects — refactor is purely internal
- `.pegel/` directory structure, contract YAML format, recipe files, DuckDB schema all stay identical
- `LocalBackend` wraps the same file layout that exists today
- Backend type auto-detected from connection string: `md:...` → MotherDuck, local path → local, `https://...` → remote (future)
- No new config file (no `pegel.toml`) — contract YAML target section + env vars is enough
- Package name stays `pegel` for the CLI install

### RemoteBackend scope
- Mock-testable skeleton: in-memory dict-backed storage, no real API calls
- Key pipeline tests parameterized across both LocalBackend and mock RemoteBackend to catch abstraction leaks early
- MotherDuck stays as DuckDB connection variant within LocalBackend — it's just a connection string, not a different backend
- FastAPI route signatures sketched as types/interfaces to validate the backend abstraction covers all API flows

### Claude's Discretion
- Exact Protocol method signatures and return types
- Internal module layout within pegel-core (how to group pipeline, contracts, parsing)
- How to handle the run log abstraction (currently DuckDB table — needs to work across backends)
- Test fixture design for dual-backend parameterized tests
- Monorepo workspace configuration details (uv workspace TOML)

</decisions>

<specifics>
## Specific Ideas

- "SaaS-able" means the architecture supports it — not that we ship a SaaS product in this phase
- The refactor should be invisible to current CLI users: `pegel run/validate/init` works exactly the same
- TargetSpec's existing `connection: str = "local"` and `warehouse: str = "duckdb"` fields were designed for this extension
- Future SaaS UX should support: file upload via API, CLI push to cloud (`pegel run --remote`), managed Anthropic API keys
- Target SaaS users are data engineers/developers (not business analysts) — API-first, dashboard later
- FastAPI is the likely API framework for the future server (Python ecosystem, natural fit)
- The Protocol approach matches the project's style: Pydantic models for data, protocols for interfaces

</specifics>

<code_context>
## Existing Code Insights

### Reusable Assets
- `ConnectionManager` (`db/connection.py`): Accepts string paths, already handles `:memory:` and file paths — extend to backend.get_connection()
- `TargetSpec` (`contracts/models.py`): Has `connection`, `warehouse`, and `database` fields ready for backend detection
- `RunContext` (`pipeline/context.py`): Typed dataclass state carrier — add `backend` field here
- `run_pipeline` / `validate_pipeline` (`pipeline/runner.py`): Main orchestrators, ~200 lines each — refactor to call through backend
- `run_with_error_handling()` (`cli/app.py`): Error handling wrapper — pattern extends to API error responses

### Established Patterns
- Config discovery via `find_pegel_dir()` walks up directory tree — becomes `LocalBackend.get_project_root()`
- Recipe caching: `save_recipe()` writes .py + .json atomically with tmp-then-rename — same pattern behind backend
- Run logging: `write_run_log()` writes to DuckDB `pegel_runs` table — backend abstracts the destination
- Fingerprinting: `save_fingerprint_baseline()`/`check_drift()` use DuckDB tables — goes through backend
- Error handling: `run_with_error_handling()` catches and formats all exceptions — extend to API errors

### Integration Points (6 touchpoints to abstract)
1. `config.py`: `find_pegel_dir()`, `get_db_path()`, `get_contracts_dir()`, `resolve_db_path()` — become backend methods
2. `pipeline/recipe.py`: `load_cached_recipe()`, `save_recipe()` — file operations behind backend
3. `pipeline/loader.py`: `write_run_log()` — persistence behind backend
4. `pipeline/fingerprint.py`: `save_fingerprint_baseline()`, `check_drift()` — storage behind backend
5. `db/connection.py`: `ConnectionManager` — replaced by backend.get_connection()
6. `pipeline/runner.py`: `_get_contract_dir()`, `_parse_source()` dispatching — contract dir from backend, parsing stays direct

</code_context>

<deferred>
## Deferred Ideas

- API server implementation (FastAPI endpoints, auth, file upload) — future phase
- Web dashboard for run history and validation reports — future phase
- Team collaboration (shared contracts, RBAC) — future phase
- Managed Anthropic API key proxying — future phase (SaaS billing feature)
- Scheduled/automated runs — future phase
- `pegel login` / `pegel push` / `pegel pull` cloud sync commands — future phase
- Separate MotherDuckBackend — not needed, MotherDuck is just a DuckDB connection variant
- `pegel.toml` project config file — not needed yet, env vars + contract YAML is enough

</deferred>

---

*Phase: 05-make-this-saas-able-but-still-runnable-as-open-source*
*Context gathered: 2026-03-01*
