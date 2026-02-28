# Architecture Research

**Domain:** Contract-first Excel/CSV-to-warehouse data ingestion CLI tool
**Researched:** 2026-02-28
**Confidence:** HIGH

## Standard Architecture

### System Overview

```
┌─────────────────────────────────────────────────────────────────────┐
│                          CLI Layer (Typer)                           │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌────────┐  ┌────────┐  │
│  │pegel init│  │pegel run │  │pegel     │  │pegel   │  │pegel   │  │
│  │          │  │          │  │validate  │  │recipe  │  │status  │  │
│  └────┬─────┘  └────┬─────┘  └────┬─────┘  │inspect │  └───┬────┘  │
│       │             │             │        └───┬────┘      │       │
└───────┼─────────────┼─────────────┼────────────┼───────────┼───────┘
        │             │             │            │           │
┌───────┼─────────────┼─────────────┼────────────┼───────────┼───────┐
│       │         Pipeline Orchestrator (run.py)  │           │       │
│       │   ┌─────────▼──────────────────────┐   │           │       │
│       │   │  Stage 1: Parse                │   │           │       │
│       │   │  Stage 2: Recipe Lookup        │   │           │       │
│       │   │  Stage 3: AI Generate (if miss)│   │           │       │
│       │   │  Stage 4: Execute (sandboxed)  │   │           │       │
│       │   │  Stage 5: Validate             │   │           │       │
│       │   │  Stage 6: Load                 │   │           │       │
│       │   │  Stage 7: Persist              │   │           │       │
│       │   └────────────────────────────────┘   │           │       │
│                        Core Services                                │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐            │
│  │  Parser  │  │AI Client │  │ Sandbox  │  │Validator │            │
│  │(parse.py)│  │(ai.py)   │  │(sandbox) │  │(validate)│            │
│  └──────────┘  └──────────┘  └──────────┘  └──────────┘            │
└───────────────────────────────────────────────────────────────────-─┘
        │                                               │
┌───────┼───────────────────────────────────────────────┼───────────┐
│                        Storage Layer                               │
│  ┌────┴──────────┐  ┌────────────────┐  ┌────────────┴──────────┐  │
│  │ Contract Store│  │  Recipe Store  │  │   DuckDB Engine        │  │
│  │  (.pegel/     │  │  (.pegel/      │  │  (local .duckdb file   │  │
│  │   contracts/) │  │   recipes/)    │  │   or md: MotherDuck)   │  │
│  └───────────────┘  └────────────────┘  └───────────────────────┘  │
└───────────────────────────────────────────────────────────────────-─┘
```

### Component Responsibilities

| Component | Responsibility | Communicates With |
|-----------|---------------|-------------------|
| CLI (Typer apps) | Parses user intent, formats output, handles errors for display | Pipeline Orchestrator, Contract Store |
| Pipeline Orchestrator | Sequences the 7 stages, threads RunContext through, handles stage failures | All core services |
| Parser | Detects encoding, headers, sheets; computes source signature (hash) | DuckDB (via DuckDB's read_csv/read_excel), no other component |
| Contract Loader | Reads YAML, validates with Pydantic, returns typed Contract object | Contract Store (filesystem) |
| Recipe Lookup | Checks recipe cache by (contract_name, source_signature) key | Recipe Store (filesystem) |
| AI Client | Calls Claude API with source schema + contract; returns recipe Python source | Anthropic SDK only |
| Sandbox Executor | Loads recipe module, runs preflight() then extract(), applies import restrictions | Parser (for schema info), DuckDB connection |
| Validator | Structural checks (types, nullability, constraints) + fingerprint/drift detection | DuckDB (query result set) |
| Loader | Writes validated result set to target DuckDB table (create/append/replace) | DuckDB connection |
| Persist Layer | Saves recipe file, updates fingerprint store, appends run log entry | Recipe Store, DuckDB (run_log table) |
| DuckDB Connection Manager | Owns single connection lifecycle; exposes connection to pipeline stages | All stages that need DuckDB |

## Recommended Project Structure

```
pegel/
├── pyproject.toml              # uv project config, entry point: pegel = "pegel.cli:app"
├── uv.lock                     # committed lockfile
├── .python-version             # pinned Python version for uv
├── .gitignore
├── README.md
│
├── src/
│   └── pegel/
│       ├── __init__.py
│       │
│       ├── cli/                # CLI layer — Typer apps, one file per command group
│       │   ├── __init__.py
│       │   ├── app.py          # Root app: imports and adds sub-Typers, entry point
│       │   ├── cmd_init.py     # `pegel init` — scaffold .pegel/, create contract template
│       │   ├── cmd_run.py      # `pegel run` — invoke pipeline orchestrator
│       │   ├── cmd_validate.py # `pegel validate` — dry-run validation only
│       │   ├── cmd_recipe.py   # `pegel recipe inspect/list` — recipe introspection
│       │   └── cmd_status.py   # `pegel status` — show run history and drift
│       │
│       ├── pipeline/           # Orchestration: sequences stages, owns RunContext
│       │   ├── __init__.py
│       │   ├── orchestrator.py # run_pipeline(source, contract, options) → RunResult
│       │   ├── context.py      # RunContext dataclass: carries state through stages
│       │   └── stages/         # One module per pipeline stage
│       │       ├── __init__.py
│       │       ├── s1_parse.py     # Stage 1: Parse source file, compute signature
│       │       ├── s2_lookup.py    # Stage 2: Recipe cache lookup
│       │       ├── s3_generate.py  # Stage 3: AI recipe generation
│       │       ├── s4_execute.py   # Stage 4: Sandboxed recipe execution
│       │       ├── s5_validate.py  # Stage 5: Structural + semantic validation
│       │       ├── s6_load.py      # Stage 6: Write to DuckDB target
│       │       └── s7_persist.py   # Stage 7: Save recipe, fingerprints, run log
│       │
│       ├── contracts/          # Contract definition and validation
│       │   ├── __init__.py
│       │   ├── models.py       # Pydantic models: Contract, Column, Constraint
│       │   ├── loader.py       # load_contract(path) → Contract; YAML parse + validate
│       │   └── versioning.py   # Append-only contract history management
│       │
│       ├── recipes/            # Recipe interface, storage, sandbox
│       │   ├── __init__.py
│       │   ├── interface.py    # Protocol: def preflight(con) / def extract(con, source)
│       │   ├── store.py        # RecipeStore: get(key), save(key, source), list()
│       │   ├── sandbox.py      # Sandboxed loader: import restrictions + resource limits
│       │   └── signature.py    # Source signature computation (hash of schema+sample)
│       │
│       ├── ai/                 # AI client abstraction
│       │   ├── __init__.py
│       │   ├── client.py       # AIClient protocol / abstract base
│       │   ├── claude.py       # ClaudeClient implementation (Anthropic SDK)
│       │   └── prompts.py      # Prompt templates for recipe generation
│       │
│       ├── db/                 # DuckDB connection management
│       │   ├── __init__.py
│       │   ├── connection.py   # ConnectionManager: single connection, context manager
│       │   └── motherduck.py   # MotherDuck connection helper (md: URI builder)
│       │
│       ├── validation/         # Validation logic
│       │   ├── __init__.py
│       │   ├── structural.py   # Type checks, nullability, constraint validation
│       │   ├── fingerprint.py  # Column fingerprinting: distributions, cardinality, null rates
│       │   └── report.py       # ValidationReport: row-level pass/fail, summary stats
│       │
│       └── config.py           # AppConfig: .pegel/ dir discovery, DB path, env vars
│
├── tests/
│   ├── conftest.py             # Fixtures: tmp .pegel dir, in-memory DuckDB, sample files
│   ├── unit/
│   │   ├── test_signature.py
│   │   ├── test_contracts.py
│   │   ├── test_validation.py
│   │   └── test_sandbox.py
│   ├── integration/
│   │   ├── test_pipeline.py    # Full pipeline end-to-end with test fixtures
│   │   └── test_recipe_cache.py
│   └── fixtures/
│       ├── sample.xlsx
│       ├── sample_german.csv   # German locale formats (1.000,50)
│       └── contracts/
│           └── example.yaml
│
└── .pegel/                     # Runtime directory (project-local, gitignored)
    ├── contracts/              # YAML contract files + version history
    ├── recipes/                # Cached recipe .py files (key = hash)
    ├── fingerprints/           # Fingerprint snapshots (JSON per column/contract)
    ├── runs/                   # Run log (append-only JSONL or DuckDB table)
    └── pegel.duckdb            # Managed DuckDB file (default mode)
```

### Structure Rationale

- **`src/` layout:** Prevents accidental imports from the project root during development. Standard for packages distributed via PyPI. Required when using `uv init --app --package`. (HIGH confidence — official uv docs)
- **`cli/` separated from `pipeline/`:** CLI layer handles I/O formatting and exit codes; pipeline is pure logic testable without a terminal. Prevents business logic leaking into argparse/Typer callbacks.
- **`pipeline/stages/` one-file-per-stage:** Each stage is independently testable. The orchestrator in `orchestrator.py` is a thin sequencer — it only chains stages and propagates `RunContext`, not logic.
- **`RunContext` dataclass:** The single state object threaded through all stages. Avoids global state. Makes testing trivial: construct a context, run a stage, assert on the output context.
- **`recipes/` owns sandbox:** Sandbox logic belongs next to the recipe interface, not in the pipeline. Makes the boundary explicit: the pipeline calls `sandbox.load_recipe(path)` and gets back a callable.
- **`db/connection.py` as singleton manager:** One connection per run. Passed into stages via `RunContext`. Avoids opening multiple connections to the same file (DuckDB allows only one writer per file).
- **`.pegel/` runtime directory:** Discoverable by walking up from CWD (like `.git`). Contains all mutable state. Gitignored by default except contracts (user may want to version those).

## Architectural Patterns

### Pattern 1: RunContext — Single State Object Through Pipeline

**What:** A dataclass (or simple class) that accumulates stage outputs as the pipeline progresses. Each stage receives the context, does its work, and returns an updated context (or mutates in place with typed attributes).

**When to use:** Any multi-stage pipeline where stages need outputs from prior stages. Avoids passing a growing list of positional arguments.

**Trade-offs:** Slightly harder to see what each stage actually needs at a glance. Mitigated by making required fields explicit in the stage function signature and using `@dataclass`.

**Example:**
```python
# pipeline/context.py
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
import duckdb

@dataclass
class RunContext:
    # Inputs
    source_path: Path
    contract_name: str

    # Set by Stage 1 (Parse)
    source_signature: Optional[str] = None
    detected_headers: Optional[list[str]] = None
    sheet_name: Optional[str] = None

    # Set by Stage 2 (Lookup)
    recipe_path: Optional[Path] = None
    cache_hit: bool = False

    # Set by Stage 3 (AI Generate) — only if cache miss
    generated_recipe_source: Optional[str] = None

    # Set by Stage 4 (Execute)
    extracted_relation: Optional[str] = None  # DuckDB view/table name

    # Set by Stage 5 (Validate)
    validation_report: Optional["ValidationReport"] = None

    # DuckDB connection — threaded through all DB stages
    db_connection: Optional[duckdb.DuckDBPyConnection] = None
```

### Pattern 2: Stage Function Contract

**What:** Every stage is a pure function (or method) with the signature `(ctx: RunContext) -> RunContext`. The orchestrator calls stages in sequence. Stages may raise typed exceptions (`StageError`, `ValidationError`) that the orchestrator catches and maps to exit codes.

**When to use:** Always. This makes stages independently testable without running the full pipeline.

**Trade-offs:** Requires defining the full `RunContext` shape upfront, which is a design forcing function (good). Later stages can be mocked by pre-populating context fields.

**Example:**
```python
# pipeline/stages/s2_lookup.py
from pegel.pipeline.context import RunContext
from pegel.recipes.store import RecipeStore

def run(ctx: RunContext, store: RecipeStore) -> RunContext:
    key = f"{ctx.contract_name}/{ctx.source_signature}"
    recipe_path = store.get(key)
    ctx.recipe_path = recipe_path
    ctx.cache_hit = recipe_path is not None
    return ctx

# pipeline/orchestrator.py
def run_pipeline(source: Path, contract_name: str, options: RunOptions) -> RunResult:
    ctx = RunContext(source_path=source, contract_name=contract_name)
    ctx.db_connection = connection_manager.connect(options.db_path)
    ctx = s1_parse.run(ctx)
    ctx = s2_lookup.run(ctx, store=recipe_store)
    if not ctx.cache_hit:
        ctx = s3_generate.run(ctx, ai_client=ai_client)
    ctx = s4_execute.run(ctx)
    ctx = s5_validate.run(ctx)
    ctx = s6_load.run(ctx)
    ctx = s7_persist.run(ctx)
    return RunResult.from_context(ctx)
```

### Pattern 3: AI Client as Protocol (Abstract Interface)

**What:** Define an `AIClient` protocol (structural typing via `typing.Protocol`) with a single method: `generate_recipe(schema: SourceSchema, contract: Contract) -> str`. `ClaudeClient` implements this protocol.

**When to use:** Required by PROJECT.md decision to defer multi-model support. Implementing a protocol now costs nothing and makes the eventual switch trivial.

**Trade-offs:** Adds one indirection layer. Worth it — the alternative is `import anthropic` scattered through pipeline logic.

**Example:**
```python
# ai/client.py
from typing import Protocol
from pegel.contracts.models import Contract

class AIClient(Protocol):
    def generate_recipe(self, schema: dict, contract: Contract) -> str: ...

# ai/claude.py
import anthropic

class ClaudeClient:
    def __init__(self, api_key: str, model: str = "claude-opus-4-6"):
        self._client = anthropic.Anthropic(api_key=api_key)
        self._model = model

    def generate_recipe(self, schema: dict, contract: Contract) -> str:
        prompt = build_prompt(schema, contract)
        message = self._client.messages.create(
            model=self._model,
            max_tokens=4096,
            messages=[{"role": "user", "content": prompt}]
        )
        return extract_code_block(message.content[0].text)
```

### Pattern 4: DuckDB Single-Connection Manager

**What:** One `ConnectionManager` instance per run, opened once, passed via `RunContext`. Uses context manager protocol for guaranteed cleanup.

**When to use:** Always — DuckDB allows only one read-write connection to a file. Opening a second connection from a different process requires read-only mode.

**Trade-offs:** Serializes all DB operations (not a concern for a CLI tool — no concurrency).

**Example:**
```python
# db/connection.py
import duckdb
from pathlib import Path
from contextlib import contextmanager

class ConnectionManager:
    def __init__(self, db_path: str):
        # db_path: file path for local, "md:dbname" for MotherDuck
        self._db_path = db_path
        self._conn: duckdb.DuckDBPyConnection | None = None

    def connect(self) -> duckdb.DuckDBPyConnection:
        if self._conn is None:
            self._conn = duckdb.connect(self._db_path)
        return self._conn

    def close(self):
        if self._conn:
            self._conn.close()
            self._conn = None

    def __enter__(self):
        return self.connect()

    def __exit__(self, *args):
        self.close()
```

### Pattern 5: Recipe Store — Filesystem Key-Value with Hash Key

**What:** Recipes are stored as `.py` files under `.pegel/recipes/{contract_name}/{source_signature}.py`. The key is `(contract_name, source_signature)`. The source signature is a hash of the file's detected schema (column names + dtypes + first-N-rows sample), not the file content hash (content hash changes for irrelevant formatting changes; schema hash is stable).

**When to use:** Always. This is the core "cache" behavior of pegel.

**Trade-offs:** Schema-hash approach may miss cases where schema stays same but data distribution shifts dramatically. That is intentional — semantic drift is caught by fingerprinting (Stage 5), not recipe cache invalidation.

**Example:**
```python
# recipes/store.py
from pathlib import Path

class RecipeStore:
    def __init__(self, base_dir: Path):
        self._base = base_dir  # .pegel/recipes/

    def get(self, contract_name: str, signature: str) -> Path | None:
        path = self._base / contract_name / f"{signature}.py"
        return path if path.exists() else None

    def save(self, contract_name: str, signature: str, source: str) -> Path:
        dir_ = self._base / contract_name
        dir_.mkdir(parents=True, exist_ok=True)
        path = dir_ / f"{signature}.py"
        path.write_text(source)
        return path
```

### Pattern 6: Best-Effort Sandbox via Import Hooks

**What:** Recipe code is loaded with restricted builtins. Blocked: `os`, `subprocess`, `socket`, `sys`, `__import__` for network/filesystem ops. Allowed: `duckdb` (needed), `re`, `datetime`, standard data libs. Resource limits applied via `resource` module (Unix) — cap memory and CPU time.

**When to use:** MVP only. The sandbox is "best-effort": a sophisticated attacker can bypass Python-level import restrictions. Acceptable for a single-user CLI tool running AI-generated code on trusted inputs.

**Trade-offs:** Not a real security boundary. Catches accidents (recipe accidentally imports `requests`), not malice. Document this explicitly. Full container isolation deferred to v0.2+.

**Example:**
```python
# recipes/sandbox.py
import importlib.util
import sys
from pathlib import Path

BLOCKED_MODULES = frozenset({
    "os", "subprocess", "socket", "sys", "shutil",
    "pathlib", "requests", "httpx", "urllib"
})

class RestrictedImporter:
    def find_module(self, name, path=None):
        if name.split(".")[0] in BLOCKED_MODULES:
            return self
        return None

    def load_module(self, name):
        raise ImportError(f"Module '{name}' is blocked in recipe sandbox")

def load_recipe(path: Path):
    sys.meta_path.insert(0, RestrictedImporter())
    try:
        spec = importlib.util.spec_from_file_location("recipe", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        sys.meta_path.pop(0)
```

## Data Flow

### Primary Flow: `pegel run` (cache miss — first-time file)

```
User: pegel run sales.xlsx --contract sales_monthly
         │
         ▼
CLI (cmd_run.py)
  - Validates args, resolves paths
  - Creates RunOptions, calls orchestrator
         │
         ▼
Orchestrator (orchestrator.py)
  - Opens DB connection via ConnectionManager
         │
         ▼
Stage 1: Parse (s1_parse.py)
  - DuckDB reads Excel via read_xlsx() or openpyxl fallback
  - Detects headers, sheet, encoding, row count
  - Computes source_signature = sha256(col_names + dtypes + sample_rows)
  - ctx.source_signature = "a3f9..."
  - ctx.detected_headers = ["Datum", "Betrag", "Kunde"]
         │
         ▼
Stage 2: Recipe Lookup (s2_lookup.py)
  - RecipeStore.get("sales_monthly", "a3f9...") → None
  - ctx.cache_hit = False
         │
         ▼
Stage 3: AI Generate (s3_generate.py)
  - Loads Contract from .pegel/contracts/sales_monthly.yaml
  - Sends schema + contract to ClaudeClient.generate_recipe()
  - Parses code block from response
  - ctx.generated_recipe_source = "def preflight(con): ..."
         │
         ▼
Stage 4: Execute (s4_execute.py)
  - sandbox.load_recipe(path) → module
  - module.preflight(con): validates source is readable
  - module.extract(con, source_path): returns DuckDB relation name
  - ctx.extracted_relation = "pegel_extract_tmp"
         │
         ▼
Stage 5: Validate (s5_validate.py)
  - Structural: check types, nullability, constraint rules against Contract
  - Semantic: compute fingerprints (cardinality, null rate, value distribution)
  - Compare vs. stored fingerprints if they exist (first run: no prior = pass)
  - ctx.validation_report = ValidationReport(passed=950, failed=12, ...)
         │
         ▼
Stage 6: Load (s6_load.py)
  - Writes pegel_extract_tmp → target table in DuckDB
  - CREATE TABLE IF NOT EXISTS / INSERT / REPLACE logic per contract options
         │
         ▼
Stage 7: Persist (s7_persist.py)
  - RecipeStore.save("sales_monthly", "a3f9...", source) → saves .py file
  - FingerprintStore.save("sales_monthly", fingerprints) → JSON snapshot
  - RunLog.append(timestamp, source, contract, recipe_key, rows_in/out, pass/fail)
         │
         ▼
CLI: renders RunResult to terminal (rows loaded, validation summary, recipe saved)
```

### Secondary Flow: `pegel run` (cache hit — repeat load)

```
Stage 1: Parse → source_signature = "a3f9..." (same file structure)
Stage 2: Lookup → recipe_path = .pegel/recipes/sales_monthly/a3f9....py
Stage 3: SKIPPED (cache hit)
Stage 4: Execute → load from recipe_path, run extract()
Stage 5-7: same as above
```

No AI call. Deterministic replay.

### Key Data Flows Summary

1. **Source signature flows from Stage 1 to Stage 2 and Stage 7.** It is the join key between the cache and the recipe file.
2. **DuckDB connection flows from ConnectionManager through Stages 4, 5, 6** — all actual data manipulation happens in DuckDB, including temp table management.
3. **Contract flows from Stage 3 (prompt context) to Stage 5 (validation rules).** Contract is read-only once loaded.
4. **Validation report flows from Stage 5 to Stage 7** for run log persistence and to CLI for display.
5. **Recipes flow in two directions:** from Stage 3 → filesystem (save), from filesystem → Stage 4 (load). Stage 7 triggers the save after load succeeds.

## Build Order (Phase Dependencies)

The system has hard dependencies between layers. Build in this order:

```
1. contracts/models.py + contracts/loader.py
   (Foundation: everything else depends on knowing what a Contract is)
        ↓
2. db/connection.py
   (Required by all DuckDB-touching stages)
        ↓
3. recipes/signature.py + recipes/store.py
   (Recipe key/value system; needed before any stage that checks cache)
        ↓
4. pipeline/context.py
   (RunContext must be defined before any stage module)
        ↓
5. pipeline/stages/s1_parse.py
   (First stage; no upstream stage dependencies)
        ↓
6. pipeline/stages/s2_lookup.py
   (Needs signature from s1, RecipeStore)
        ↓
7. ai/client.py + ai/claude.py + ai/prompts.py
   (Needed only for s3; can stub for testing s2 → s4 shortcut)
        ↓
8. pipeline/stages/s3_generate.py
   (Needs AIClient, Contract, source schema from s1)
        ↓
9. recipes/sandbox.py + pipeline/stages/s4_execute.py
   (Needs recipe file path from s2 or s3, DuckDB connection)
        ↓
10. validation/ + pipeline/stages/s5_validate.py
    (Needs DuckDB relation from s4, Contract rules)
        ↓
11. pipeline/stages/s6_load.py
    (Needs validated relation from s5)
        ↓
12. pipeline/stages/s7_persist.py
    (Needs recipe source from s3, fingerprints from s5, run stats)
        ↓
13. pipeline/orchestrator.py
    (Composes all stages)
        ↓
14. cli/ — all command modules
    (Depend on orchestrator + config)
```

## Anti-Patterns

### Anti-Pattern 1: Global DuckDB Connection via `duckdb.sql()`

**What people do:** Use the module-level `duckdb.sql()` function anywhere in the codebase for convenience.

**Why it's wrong:** The global connection is shared state. Not thread-safe. Cannot be easily configured (DB path, MotherDuck token). Cannot be closed cleanly. Makes testing require monkeypatching module state.

**Do this instead:** Always create an explicit `duckdb.connect(path)` in `ConnectionManager`, pass the connection object into stages via `RunContext`. Test with `:memory:` connections.

### Anti-Pattern 2: Business Logic in CLI Callbacks

**What people do:** Put pipeline logic directly inside `@app.command()` decorated functions.

**Why it's wrong:** CLI functions cannot be tested without invoking Typer's argument parsing machinery. Makes the core logic untestable in isolation. Typer callbacks should be thin: parse args → call orchestrator → format result → exit.

**Do this instead:** CLI callbacks call `run_pipeline(source, contract_name, options)` from `orchestrator.py`. All pipeline logic lives in `pipeline/`. Test the pipeline directly without going through the CLI.

### Anti-Pattern 3: Recipe Files Containing Business Logic

**What people do:** Generate recipes that hardcode domain logic (e.g., German-to-float conversion functions written by hand inside the recipe).

**Why it's wrong:** Recipes become unreviewable blobs. When bugs are found, it is unclear whether the problem is in the recipe or the framework. Recipes should be thin: they express *where* data is and *what column mapping to apply*, not *how* to do type coercion.

**Do this instead:** Core transformations (locale-aware number parsing, date normalization) live in `pegel.transforms` as tested utility functions. Recipes call `pegel.transforms.parse_decimal_de(col)` rather than reimplementing the logic. Recipes stay short and auditable.

### Anti-Pattern 4: Saving Recipe Before Successful Load

**What people do:** Persist the AI-generated recipe immediately after generation (Stage 3), before running it.

**Why it's wrong:** If the recipe fails at execution or produces invalid output, it gets cached and will replay the broken recipe on future runs. Cache poisoning.

**Do this instead:** Save the recipe in Stage 7 only after Stage 6 (Load) succeeds. Stage 7 is the commit point — the recipe is proven to work before it is cached.

### Anti-Pattern 5: Re-Reading Source File in Multiple Stages

**What people do:** Each stage that needs source data re-opens the Excel/CSV file independently.

**Why it's wrong:** Redundant I/O. Inconsistency if file changes between reads. Large files are slow.

**Do this instead:** Stage 1 loads the file once into a DuckDB temp table or view (`CREATE TEMP VIEW raw_source AS SELECT * FROM read_xlsx(...)`) and stores the view name in `RunContext`. All downstream stages query the DuckDB view, not the original file.

## Integration Points

### External Services

| Service | Integration Pattern | Notes |
|---------|---------------------|-------|
| Anthropic Claude API | `ClaudeClient` wraps `anthropic.Anthropic` SDK; called only in Stage 3 | API key from env var `ANTHROPIC_API_KEY`. Rate limit: single call per cache miss. Retry with exponential backoff for transient errors. |
| MotherDuck | Connection string `md:dbname` instead of file path; same DuckDB Python API | Token from env var `MOTHERDUCK_TOKEN`. No code change in stages — swap happens in `ConnectionManager`. |

### Internal Boundaries

| Boundary | Communication | Notes |
|----------|---------------|-------|
| CLI → Pipeline | Direct function call: `run_pipeline(source, contract_name, options)` | CLI never imports stage modules directly. Only orchestrator public API. |
| Pipeline stages → DuckDB | Via `ctx.db_connection` (passed in RunContext) | Stages never call `duckdb.connect()` themselves. |
| Stage 3 → AI Client | Via injected `AIClient` instance (constructor injection in orchestrator) | Enables swapping `ClaudeClient` for a mock in tests. |
| Stage 4 → Recipe file | Via filesystem path from `RecipeStore.get()` | Sandbox loads the `.py` file by path. Recipe never imported as a module at the package level. |
| Stages → Contract | Via `Contract` Pydantic object loaded once in orchestrator, passed in `RunContext` | Contract is read-only after load. |
| Stage 7 → Recipe Store | Write: `RecipeStore.save(contract, signature, source)` | Atomic write — write to `.py.tmp`, then rename. Prevents corrupt cache on interrupted run. |

## Scaling Considerations

This is a single-user CLI tool. Scaling concerns are about file size and recipe complexity, not user concurrency.

| Scale | Architecture Adjustments |
|-------|--------------------------|
| Files < 100MB | Default: DuckDB reads directly, in-memory processing. No changes needed. |
| Files 100MB-1GB | DuckDB handles this natively with streaming. Ensure temp view approach (Anti-Pattern 5) is used. No architecture change. |
| Files > 1GB | DuckDB still handles via streaming, but run preview with `--limit` before full load. Consider chunked signature computation for very wide files. |
| Many contracts (50+) | Recipe store remains filesystem key-value. No architecture change until > 10K recipes (unlikely for MVP). |
| MotherDuck | Connection string swap only. No pipeline changes. |

## Sources

- uv project layout — official docs: https://docs.astral.sh/uv/concepts/projects/layout/ (HIGH confidence)
- Typer subcommand pattern — official docs: https://typer.tiangolo.com/tutorial/subcommands/add-typer/ (HIGH confidence)
- DuckDB Python API + connection management — official docs: https://duckdb.org/docs/stable/clients/python/overview + https://duckdb.org/docs/stable/connect/concurrency (HIGH confidence)
- DuckDB MotherDuck connection string — official docs: https://motherduck.com/docs/key-tasks/authenticating-and-connecting-to-motherduck/connecting-to-motherduck/ (HIGH confidence)
- Python sandbox limitations — https://checkmarx.com/zero-post/glass-sandbox-complexity-of-python-sandboxing/ + https://pypi.org/project/RestrictedPython/ (MEDIUM confidence — design decision to go best-effort is correct given findings)
- Pipeline stage pattern — synthesis from project requirements + DuckDB patterns (MEDIUM confidence — no single authoritative source; standard pipeline architecture applied to this domain)

---
*Architecture research for: pegel — contract-first Excel/CSV-to-warehouse ingestion CLI*
*Researched: 2026-02-28*
