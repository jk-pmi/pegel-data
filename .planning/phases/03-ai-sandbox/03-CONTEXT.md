# Phase 3: AI & Sandbox - Context

**Gathered:** 2026-03-01
**Status:** Ready for planning

<domain>
## Phase Boundary

Replace the stub recipe generator with real Claude-powered recipe generation that maps source columns to contract columns using name similarity, content analysis, and semantic hints. Execute all recipes in a sandboxed environment with import allowlist, time/memory limits, and filesystem isolation. Transparent regeneration on failure. Requirements: RCPE-01, RCPE-06, RCPE-07, SBOX-01, SBOX-02, SBOX-03, SBOX-04.

</domain>

<decisions>
## Implementation Decisions

### Prompt & context design
- Send Claude a **headers + stats summary** per source column: null rate, unique count, sample values, detected format patterns — not raw sample rows
- Build a **structured summary** of the contract (column name, type, required flag, semantic hints, constraints) — not raw YAML
- **Include existing coercion examples** in the system prompt: German locale number/date SQL patterns from `coerce.py` for deterministic output
- Claude model is **configurable** via `.pegel/config.yaml`, **default Sonnet**
- `anthropic` SDK added as dependency

### Sandbox strategy
- **In-process with restricted builtins**: override `__builtins__` and `__import__` in `exec()` globals — extends the existing importlib loading naturally
- Recipe runs on a **fresh in-memory DuckDB connection** (`duckdb.connect(':memory:')`) — zero access to warehouse data
- **Strict import allowlist**: `duckdb`, `re`, `datetime`, `math`, `decimal` only (matches SBOX-02)
- Time limit: **configurable, default 60 seconds** (via `.pegel/config.yaml`)
- Memory limit: **configurable, default 2GB** (via `.pegel/config.yaml`)
- Recipe can only read the designated source file — no other filesystem access

### Failure & regeneration
- **2 retries** (3 total attempts) before giving up
- On retry, send Claude the **error message + previous recipe code** so it can see what went wrong
- User sees **spinner with status updates**: "Generating recipe..." -> "Validating recipe..." -> "Retrying (attempt 2/3)..." (Rich spinner)
- After all retries fail: **save the failed recipe** for manual inspection alongside error details, exit non-zero
- Run log records each attempt (recipe_source: "ai", "ai-retry-1", "ai-retry-2")

### Column mapping intelligence
- Mapping uses **name similarity + semantic hints + content sampling** (values, formats, distributions sent in stats summary)
- **Best-guess mapping** even for low confidence — let validation catch bad mappings rather than blocking
- Extra source columns (not in contract) are **dropped with info log**: "Ignoring source columns: X, Y, Z"
- **Column mapping recorded in `recipe_meta.json`**: `{contract_col: source_col}` for debugging and Phase 4 recipe inspect

### Claude's Discretion
- Exact system prompt wording and structure
- Stats computation implementation details
- Memory limit enforcement mechanism (signal-based, thread-based, etc.)
- Spinner style and exact status messages
- How to handle time limit (threading.Timer, signal.alarm, etc.)

</decisions>

<specifics>
## Specific Ideas

No specific requirements — open to standard approaches for the Anthropic SDK integration and sandbox implementation.

</specifics>

<code_context>
## Existing Code Insights

### Reusable Assets
- `pipeline/recipe.py`: `generate_stub_recipe()` — template for what AI-generated recipes should look like (preflight + extract interface)
- `pipeline/recipe.py`: `save_recipe()` / `load_cached_recipe()` — cache persistence already works, just need to swap stub generation for AI generation
- `pipeline/recipe.py`: `compute_source_signature()` / `compute_contract_hash()` — cache key computation already implemented
- `pipeline/coerce.py`: German locale coercion SQL patterns — feed these to Claude as examples in the prompt
- `contracts/models.py`: Contract Pydantic models with semantic hints (`CONT-04`) — structured data ready for prompt building

### Established Patterns
- Recipe interface: `preflight(source_path, db) -> dict`, `extract(source_path, db, contract) -> str` — AI-generated recipes must follow this
- Recipe caching: source signature + contract hash matching via `recipe_meta.json`
- Pipeline runner: `_get_or_create_recipe()` in `runner.py` is the integration point — swap stub generation for AI generation
- Atomic file writes: `save_recipe()` uses tmp-then-rename pattern
- Rich console output: validation reports use Rich tables, extend with Rich spinners for generation status

### Integration Points
- `runner.py:_get_or_create_recipe()` — replace `generate_stub_recipe()` call with AI generation
- `runner.py:run_pipeline()` — add retry loop around recipe execution + validation
- `pyproject.toml` — add `anthropic` dependency
- `.pegel/config.yaml` — new config keys: `ai.model`, `sandbox.time_limit`, `sandbox.memory_limit`
- `recipe_meta.json` — extend with `column_mapping` field and `recipe_source: "ai"` value

</code_context>

<deferred>
## Deferred Ideas

None — discussion stayed within phase scope

</deferred>

---

*Phase: 03-ai-sandbox*
*Context gathered: 2026-03-01*
