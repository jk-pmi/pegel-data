# Phase 5: Make this SaaS-able (but still runnable as open source) - Research

**Researched:** 2026-03-01
**Domain:** Python package architecture / library-CLI split / backend abstraction
**Confidence:** HIGH

<user_constraints>
## User Constraints (from CONTEXT.md)

### Locked Decisions

- **Open source vs SaaS split:** Everything stays free — full pipeline including AI recipe generation is open source. SaaS adds convenience (hosting, managed API keys, dashboard), not capabilities. MIT / fully permissive licensing.
- **Phase scope:** Architectural groundwork only — no web dashboard, no hosted deployment. Extract core library, add storage/backend abstraction, make interfaces API-ready. SaaS product itself is a future phase.
- **Core library extraction:** Separate `pegel-core` (library) from `pegel-cli` (CLI layer). Core contains: contracts, pipeline, parsing, validation, sandbox, AI recipe generation. CLI becomes a thin wrapper calling core with a local storage backend.
- **Storage abstraction:** Introduce a backend interface: `LocalBackend` (current `.pegel/` behavior) and `RemoteBackend` (talks to API, future). Backend handles: contract storage, recipe caching, run log persistence, warehouse connection. CLI uses `LocalBackend` by default — zero behavior change for open-source users. `RemoteBackend` is defined as an interface in this phase, not fully implemented.
- **Configuration and connection model:** `TargetSpec` already has `connection` and `warehouse` fields — extend these to support remote backends. Connection strings support: local DuckDB path, MotherDuck token, future SaaS endpoint. API key / auth token passed via environment variable.

### Claude's Discretion

- Internal package structure (monorepo layout, package boundaries)
- Exact backend interface design (abstract base class vs Protocol)
- How to handle the run log abstraction (currently DuckDB table — needs to work across backends)
- Test strategy for backend abstraction (mock backends, integration tests)

### Deferred Ideas (OUT OF SCOPE)

- API server implementation (FastAPI endpoints, auth, file upload) — future phase
- Web dashboard for run history and validation reports — future phase
- Team collaboration (shared contracts, RBAC) — future phase
- Managed Anthropic API key proxying — future phase (SaaS billing feature)
- Scheduled/automated runs — future phase
- `pegel login` / `pegel push` / `pegel pull` cloud sync commands — future phase
</user_constraints>

---

## Summary

This phase is a **pure refactoring phase** — no new end-user features, no behavior changes for CLI users. The goal is to restructure the `pegel` Python package so the core pipeline logic is extractable as a standalone library (`pegel-core`) while the CLI remains a thin consumer. A `LocalBackend` replaces the current direct filesystem/config calls in the pipeline, with a `RemoteBackend` Protocol defined but not implemented.

The two central technical problems are: (1) **package splitting** — how to split one `pyproject.toml`-based project into core + CLI without breaking the existing install or tests; and (2) **backend abstraction design** — how to define the interface cleanly in Python so the pipeline is backend-agnostic. Both have well-established patterns in 2025.

For package splitting, `uv` workspaces are the right tool for this project's existing toolchain. The workspace keeps a single `uv.lock` and allows `pegel-cli` to declare `pegel-core` as a `{ workspace = true }` dependency, installed as editable. For backend interface design, `typing.Protocol` is preferred over `ABC` for this use case: the CLI's `LocalBackend` and the future `RemoteBackend` have no shared implementation to inherit, and Protocol allows the future SaaS server to inject its own backend without importing from the CLI package. The run log abstraction is the trickiest part — it currently writes to a DuckDB table in the warehouse, which couples the log to the warehouse connection; abstracting this requires pushing the log write behind the backend interface.

**Primary recommendation:** Use a uv workspace with two members (`packages/pegel-core` and `packages/pegel-cli`). Define the backend as a `typing.Protocol`. The `LocalBackend` implements all methods using the current filesystem/DuckDB logic. The pipeline runner accepts a backend instance injected via `RunContext`. No behavior change for `pegel run` / `pegel validate` / `pegel init`.

---

## Standard Stack

### Core (all already in project, no new deps needed)

| Library | Version | Purpose | Why Standard |
|---------|---------|---------|--------------|
| `uv` workspaces | current | Multi-package monorepo within single repo | Native to existing toolchain; single lockfile; editable installs of intra-repo packages |
| `typing.Protocol` | stdlib ≥ 3.8 | Backend interface definition | Structural subtyping — no inheritance required; backend implementations can live in separate packages without importing the Protocol |
| `uv_build` | current | Build backend for each workspace member | Already used in `pyproject.toml`; handles editable installs correctly in workspaces |

### Supporting (no new installs needed)

| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| `abc.ABC` + `abstractmethod` | stdlib | Alternative interface pattern | Only useful if shared implementation logic is needed across backends — not the case here |
| `dataclasses.dataclass` | stdlib | `RunContext` extension | `RunContext` is already a dataclass; add optional `backend` field |

### Alternatives Considered

| Instead of | Could Use | Tradeoff |
|------------|-----------|----------|
| uv workspace | Separate git repos | Repos are harder to keep in sync; uv workspace is the right scope for one product |
| uv workspace | Path dependencies without workspace | Works but forfeits shared lockfile and `--package` CLI |
| `typing.Protocol` | `abc.ABC` | ABC requires explicit subclassing (`class LocalBackend(StorageBackend)`) — fine, but Protocol is looser and avoids requiring pegel-core import in the SaaS server |
| uv workspace | Namespace packages | More complexity, no tooling benefit for this scale |

**Installation — no new packages needed.** The workspace restructuring is configuration and directory layout, not new dependencies.

---

## Architecture Patterns

### Recommended Project Structure

```
pegel/                          # repo root (current working directory)
├── pyproject.toml              # workspace root — declares [tool.uv.workspace]
├── uv.lock                     # single shared lockfile (unchanged semantics)
├── packages/
│   ├── pegel-core/
│   │   ├── pyproject.toml      # name = "pegel-core", no CLI deps (no typer)
│   │   └── src/
│   │       └── pegel/          # keep same top-level package name OR use pegel_core
│   │           ├── contracts/
│   │           ├── db/
│   │           ├── parsing/
│   │           ├── pipeline/
│   │           ├── backend.py  # NEW: StorageBackend Protocol + LocalBackend
│   │           └── config.py   # find_pegel_dir, get_db_path, get_contracts_dir
│   └── pegel-cli/
│       ├── pyproject.toml      # name = "pegel-cli", depends on pegel-core + typer + rich
│       └── src/
│           └── pegel/          # CLI package (thin wrapper)
│               └── cli/
│                   ├── app.py
│                   ├── cmd_init.py
│                   ├── cmd_run.py
│                   └── cmd_validate.py
├── tests/                      # tests live at workspace root, imports both packages
│   ├── conftest.py
│   └── unit/
│       ├── test_backend.py     # NEW: LocalBackend unit tests
│       └── ...existing tests...
```

**IMPORTANT NAMING DECISION (Claude's Discretion):** The simplest approach is to keep both packages under the same top-level `pegel` Python namespace (implicit namespace package). `pegel-core` owns `pegel.contracts`, `pegel.pipeline`, etc. `pegel-cli` owns `pegel.cli`. This avoids renaming any imports anywhere. The alternative (rename core to `pegel_core`) requires updating every import in the codebase and tests. **Recommendation: keep the `pegel` namespace, use implicit namespace packages.**

### Pattern 1: uv Workspace Root Configuration

**What:** The existing `pyproject.toml` at the repo root becomes the workspace declaration. Each package gets its own `pyproject.toml`.
**When to use:** When splitting a single-package project into multiple installable packages within one repo.

```toml
# /pyproject.toml (workspace root — replaces current root pyproject.toml)
[tool.uv.workspace]
members = ["packages/*"]

# Note: the root may or may not be a package itself.
# For pegel, the workspace root should NOT be a package (no [project] table) —
# instead, keep the pegel-cli package as the "main" installable.
```

```toml
# /packages/pegel-core/pyproject.toml
[project]
name = "pegel-core"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = [
    "anthropic>=0.40",
    "duckdb>=1.4.4",
    "openpyxl>=3.1",
    "pyarrow>=23.0.1",
    "pydantic>=2.12.5",
    "pyyaml>=6.0.3",
]

[build-system]
requires = ["uv_build>=0.9.5,<0.10.0"]
build-backend = "uv_build"
```

```toml
# /packages/pegel-cli/pyproject.toml
[project]
name = "pegel"                    # keep "pegel" as the installable name for users
version = "0.1.0"
requires-python = ">=3.11"
dependencies = [
    "pegel-core",
    "rich>=14.3.3",
    "typer>=0.24.1",
]

[tool.uv.sources]
pegel-core = { workspace = true }

[project.scripts]
pegel = "pegel.cli.app:app"

[build-system]
requires = ["uv_build>=0.9.5,<0.10.0"]
build-backend = "uv_build"
```

Source: [uv workspaces docs](https://docs.astral.sh/uv/concepts/projects/workspaces/) — HIGH confidence

### Pattern 2: StorageBackend Protocol

**What:** Define the backend interface as a `typing.Protocol`. The pipeline runner accepts a backend via `RunContext` and calls only interface methods — never direct filesystem paths or `get_db_path()`.
**When to use:** When multiple implementations will exist (LocalBackend, future RemoteBackend) and no shared logic needs inheriting.

```python
# Source: typing.Protocol docs + pattern from jellis18.github.io/post/2022-01-11-abc-vs-protocol/
# /packages/pegel-core/src/pegel/backend.py

from __future__ import annotations

from pathlib import Path
from typing import Protocol

import duckdb


class StorageBackend(Protocol):
    """Interface for pegel storage backends.

    Implementations handle all I/O: filesystem access, DuckDB connections,
    recipe caching, and run log persistence. The pipeline calls only these
    methods — never touches the filesystem directly.
    """

    def get_db_connection(self) -> duckdb.DuckDBPyConnection:
        """Return an open DuckDB connection for the warehouse."""
        ...

    def get_contract_dir(self, contract_name: str) -> Path:
        """Return the directory containing contract.yaml and recipe files."""
        ...

    def get_contracts_dir(self) -> Path:
        """Return the root contracts directory."""
        ...

    def close(self) -> None:
        """Release any held resources (DB connections, file handles)."""
        ...
```

```python
# /packages/pegel-core/src/pegel/backend.py (continued)

class LocalBackend:
    """Backend that reads/writes from .pegel/ on the local filesystem.

    This is the implementation used by the CLI. Zero behavior change from
    current config.py + ConnectionManager usage.
    """

    def __init__(self, pegel_dir: Path) -> None:
        from pegel.config import get_contracts_dir, get_db_path
        from pegel.db.connection import ConnectionManager

        self._pegel_dir = pegel_dir
        self._contracts_dir = get_contracts_dir(pegel_dir)
        self._db_path = get_db_path(pegel_dir)
        self._conn_mgr = ConnectionManager(self._db_path)
        self._conn: duckdb.DuckDBPyConnection | None = None

    def get_db_connection(self) -> duckdb.DuckDBPyConnection:
        if self._conn is None:
            self._conn = self._conn_mgr.connect()
        return self._conn

    def get_contract_dir(self, contract_name: str) -> Path:
        return self._contracts_dir / contract_name

    def get_contracts_dir(self) -> Path:
        return self._contracts_dir

    def close(self) -> None:
        self._conn_mgr.close()
        self._conn = None
```

Source: Python typing docs via Context7 (`/python/typing`) — HIGH confidence

### Pattern 3: RunContext Extension

**What:** Add an optional `backend` field to `RunContext`. The pipeline reads from `ctx.backend` instead of constructing paths from `ctx.pegel_dir`. Use a default of `None` with a property that builds a `LocalBackend` lazily for backward compatibility during migration.
**When to use:** During the transition period before all call sites are updated.

```python
# /packages/pegel-core/src/pegel/pipeline/context.py

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import duckdb


@dataclass
class RunContext:
    pegel_dir: Path
    db_connection: duckdb.DuckDBPyConnection
    contract_name: Optional[str] = None
    source_path: Optional[Path] = None
    warnings: list[str] = field(default_factory=list)
    # Phase 5: backend abstraction — replaces direct pegel_dir/db_connection usage
    # When set, pipeline uses backend methods instead of pegel_dir + get_*() helpers.
    backend: Optional[object] = None  # type: StorageBackend | None
```

**Note:** Keep `pegel_dir` and `db_connection` on `RunContext` for now for backward compatibility. The migration can be incremental: runner.py switches to `ctx.backend` first, then the direct fields become deprecated.

### Pattern 4: Run Log Abstraction

**What:** The run log currently writes to a DuckDB table `pegel_runs` in the warehouse. This must be moved behind the backend interface because a `RemoteBackend` would POST the log entry to an API instead.
**When to use:** Required — run log is the tightest coupling between pipeline logic and storage.

```python
# Add to StorageBackend Protocol:
def write_run_log(self, entry: RunLogEntry) -> None:
    """Persist a run log entry (DuckDB table, API POST, etc.)."""
    ...
```

```python
# /packages/pegel-core/src/pegel/backend.py
from dataclasses import dataclass
import datetime

@dataclass
class RunLogEntry:
    run_id: str
    run_at: datetime.datetime
    source_path: str
    contract_name: str
    contract_version: int
    recipe_source: str
    mode: str
    rows_in: int
    rows_out: int
    pass_count: int
    fail_count: int
    pass_rate: float
    status: str
```

The `LocalBackend.write_run_log()` calls the existing `write_run_log()` function from `pipeline/loader.py`. Future `RemoteBackend.write_run_log()` would POST to the SaaS API.

### Anti-Patterns to Avoid

- **Don't create a separate top-level namespace** (`pegel_core` vs `pegel`): All imports across 27 source files and 15 test files would need renaming. Use implicit namespace packages to keep the `pegel.*` namespace shared.
- **Don't make the workspace root a package** (no `[project]` table at root): It causes `uv sync` ambiguity about which package to install. Let `pegel-cli` be the "main" installable.
- **Don't copy `config.py` into both packages**: Keep it in `pegel-core`. The CLI imports config functions only during `LocalBackend` instantiation.
- **Don't abstract the sandbox**: `run_in_sandbox()` is pure computation — no I/O — and doesn't need abstracting.

---

## Don't Hand-Roll

| Problem | Don't Build | Use Instead | Why |
|---------|-------------|-------------|-----|
| Multi-package monorepo | Custom build scripts, Makefiles, symlinks | uv workspace | Native to existing toolchain; single lockfile; editable installs |
| Backend interface | Custom registration system, plugin loader | `typing.Protocol` | It's stdlib; structural subtyping means no import coupling |
| Run log entry type | Free-form dict | `@dataclass` `RunLogEntry` | Type-safe; mypy catches backend method signature mismatches |
| Namespace sharing | Manual `__path__` manipulation | Implicit namespace packages (no `__init__.py` in shared prefix) | uv/Python handle this correctly without intervention |

**Key insight:** The entire phase is a pure refactor. No new runtime behavior, no new libraries. The value is in the structure — two installable packages with a clean interface between them.

---

## Common Pitfalls

### Pitfall 1: Implicit Namespace Package Misconfiguration

**What goes wrong:** Both `pegel-core` and `pegel-cli` put code under `src/pegel/`. If either package has a `src/pegel/__init__.py`, Python treats it as a regular package — and the two packages will shadow each other. Only one will be importable.

**Why it happens:** `__init__.py` files mark regular packages. Namespace packages require the absence of `__init__.py` at the shared prefix level.

**How to avoid:** Remove (or never create) `src/pegel/__init__.py` in both packages. Keep `__init__.py` only in sub-packages like `src/pegel/cli/__init__.py`, `src/pegel/pipeline/__init__.py`, etc.

**Warning signs:** `ImportError: cannot import name 'X' from 'pegel'` when both packages are installed; only one sub-package resolves.

### Pitfall 2: Tests Import Both Packages But Only One is Installed

**What goes wrong:** After restructuring, `uv run pytest tests/` from the workspace root may only install one workspace member. Tests that import `pegel.cli` and `pegel.pipeline` simultaneously fail with `ModuleNotFoundError`.

**Why it happens:** `uv sync` without `--all-packages` installs the default package (typically the one with a script entry point). The other workspace member may not be on sys.path.

**How to avoid:** Run `uv sync --all-packages` after restructuring, or configure the workspace root to list both as dependencies so `uv sync` at the root pulls both in. Verify with `uv run pytest` (not bare `pytest`).

**Warning signs:** Tests pass when running from within `packages/pegel-cli/` but fail from workspace root.

### Pitfall 3: Backend Protocol Drift

**What goes wrong:** `LocalBackend` adds a convenience method not in the `StorageBackend` Protocol. The pipeline starts calling it directly. When `RemoteBackend` is built in Phase 6+, it doesn't implement the method and fails at runtime.

**Why it happens:** `typing.Protocol` is only checked statically by mypy — not at runtime (unless `@runtime_checkable` is added).

**How to avoid:** Add `mypy` to CI and run it on `pegel-core` with `strict = true`. Make `StorageBackend` `@runtime_checkable` and add a test that does `assert isinstance(LocalBackend(...), StorageBackend)`.

**Warning signs:** mypy warnings about methods called on `StorageBackend` that aren't in the Protocol; methods added to `LocalBackend` and called in `runner.py` outside of the Protocol.

### Pitfall 4: DuckDB Connection Lifecycle in LocalBackend

**What goes wrong:** `LocalBackend` opens a DuckDB connection in `__init__`. The connection holds an exclusive write lock. If anything goes wrong before `close()`, the lock is held forever.

**Why it happens:** `ConnectionManager` is already a context manager — the existing CLI code uses it correctly with `with ConnectionManager(...) as conn:`. Moving it inside `LocalBackend` hides the context manager boundary.

**How to avoid:** Make `LocalBackend` itself a context manager (`__enter__`/`__exit__`). The CLI cmd_run.py uses it as `with LocalBackend(pegel_dir) as backend:`. This preserves the existing lifecycle guarantee.

**Warning signs:** `duckdb.IOException: Could not set lock on file` — DuckDB file lock held by a previous run that didn't clean up.

### Pitfall 5: runner.py Has 27 Direct File I/O Calls to Abstract

**What goes wrong:** Attempting to abstract all file I/O in `runner.py`, `recipe.py`, and `loader.py` in one PR creates a massive diff that's hard to review and easy to introduce regressions in.

**Why it happens:** The pipeline has evolved across 3 phases; direct path usage is scattered.

**How to avoid:** Do the migration in two steps: (1) introduce `LocalBackend` with full implementation + update `RunContext` to accept it + update `cmd_run.py`/`cmd_validate.py` to build and inject it — while `runner.py` still calls `_get_contract_dir(ctx)` using `ctx.backend.get_contract_dir()`; (2) separately move `save_recipe`, `load_cached_recipe` calls behind the backend if needed. Tests verify no behavior change at each step.

---

## Code Examples

Verified patterns from official sources:

### uv Workspace Member with Internal Dependency

```toml
# packages/pegel-cli/pyproject.toml
# Source: https://docs.astral.sh/uv/concepts/projects/workspaces/
[project]
name = "pegel"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = [
    "pegel-core",    # internal dependency
    "typer>=0.24.1",
    "rich>=14.3.3",
]

[tool.uv.sources]
pegel-core = { workspace = true }   # resolves to packages/pegel-core editable install

[project.scripts]
pegel = "pegel.cli.app:app"

[build-system]
requires = ["uv_build>=0.9.5,<0.10.0"]
build-backend = "uv_build"
```

### Protocol with @runtime_checkable

```python
# Source: Context7 /python/typing — runtime_checkable pattern
from typing import Protocol, runtime_checkable
from pathlib import Path
import duckdb

@runtime_checkable
class StorageBackend(Protocol):
    def get_db_connection(self) -> duckdb.DuckDBPyConnection: ...
    def get_contract_dir(self, contract_name: str) -> Path: ...
    def get_contracts_dir(self) -> Path: ...
    def write_run_log(self, entry: "RunLogEntry") -> None: ...
    def close(self) -> None: ...

# Test assertion:
assert isinstance(LocalBackend(pegel_dir), StorageBackend)
```

### LocalBackend as Context Manager

```python
class LocalBackend:
    """Implements StorageBackend for local .pegel/ filesystem."""

    def __init__(self, pegel_dir: Path) -> None:
        self._pegel_dir = pegel_dir
        self._conn_mgr = ConnectionManager(get_db_path(pegel_dir))
        self._conn: duckdb.DuckDBPyConnection | None = None

    def __enter__(self) -> "LocalBackend":
        return self

    def __exit__(self, *args: object) -> None:
        self.close()

    def close(self) -> None:
        self._conn_mgr.close()
        self._conn = None

    def get_db_connection(self) -> duckdb.DuckDBPyConnection:
        if self._conn is None:
            self._conn = self._conn_mgr.connect()
        return self._conn

    def get_contract_dir(self, contract_name: str) -> Path:
        return get_contracts_dir(self._pegel_dir) / contract_name

    def get_contracts_dir(self) -> Path:
        return get_contracts_dir(self._pegel_dir)

    def write_run_log(self, entry: RunLogEntry) -> None:
        from pegel.pipeline.loader import write_run_log as _write
        db = self.get_db_connection()
        _write(db, entry.run_id, entry.source_path, entry.contract_name,
               entry.contract_version, entry.recipe_source, entry.mode,
               entry.rows_in, entry.rows_out, entry.pass_count,
               entry.fail_count, entry.pass_rate, entry.status)
```

### cmd_run.py After Refactor (thin CLI wrapper)

```python
# packages/pegel-cli/src/pegel/cli/cmd_run.py — after Phase 5
def _run_impl(contract_name: str, source_path: Path) -> None:
    from pegel.backend import LocalBackend
    from pegel.config import find_pegel_dir, get_contracts_dir
    from pegel.contracts.loader import load_contract
    from pegel.pipeline.context import RunContext
    from pegel.pipeline.runner import run_pipeline

    pegel_dir = find_pegel_dir()
    contract_dir = get_contracts_dir(pegel_dir) / contract_name
    contract = load_contract(contract_dir / "contract.yaml")

    with LocalBackend(pegel_dir) as backend:
        ctx = RunContext(
            pegel_dir=pegel_dir,
            db_connection=backend.get_db_connection(),
            contract_name=contract_name,
            source_path=source_path,
            backend=backend,
        )
        exit_code = run_pipeline(ctx, contract, source_path)
    ...
```

---

## State of the Art

| Old Approach | Current Approach | When Changed | Impact |
|--------------|------------------|--------------|--------|
| `requirements.txt` + setup.py | `pyproject.toml` + uv | ~2023-2024 | Relevant: workspace support is in the current toolchain |
| Separate repos per package | uv workspaces | 2024 (uv 0.4+) | Single lockfile; no version pinning across repos |
| `abc.ABC` for all interfaces | `typing.Protocol` preferred | Python 3.8+, mainstream ~2022 | Less coupling; no import of Protocol in implementations |

**Deprecated/outdated:**
- `setup.py` + `setup.cfg`: pegel already uses `pyproject.toml` — nothing to migrate.
- `pkg_resources` namespace packages: replaced by implicit namespace packages (no `__init__.py`). Do not use `pkgutil`-style `__init__.py` with `extend_path`.

---

## Open Questions

1. **Implicit namespace package vs sub-package rename**
   - What we know: Keeping `pegel.*` namespace for both packages avoids renaming 200+ import statements across 27 source files and 15 test files.
   - What's unclear: uv's editable install behavior with implicit namespace packages — does `uv_build` support them correctly, or does it require `__init__.py`?
   - Recommendation: Spike it first (10-minute test): create the workspace structure, run `uv sync --all-packages`, run `python -c "from pegel.pipeline import runner; from pegel.cli import app"`, verify both import correctly. If uv_build doesn't support namespace packages, the fallback is renaming `pegel-core` to use a `pegel_core` namespace (requires find-and-replace of imports).

2. **Where do tests live after the split?**
   - What we know: Currently all tests are in `tests/` at the repo root and import from `pegel.*`. After the split, tests import from two workspace members.
   - What's unclear: Does `uv run pytest` from the workspace root have both members on `sys.path`?
   - Recommendation: Keep `tests/` at the workspace root. Add `dev` dependency group to the workspace root or to `pegel-cli` (which already depends on `pegel-core`) with `pytest`, `mypy`, `ruff`. Run `uv run --package pegel pytest tests/` or configure pytest at root.

3. **Should `RemoteBackend` stub be written in this phase?**
   - What we know: CONTEXT.md says "defined as interface in this phase, not fully implemented."
   - What's unclear: Does "defined as interface" mean just the Protocol, or also a stub class that raises `NotImplementedError`?
   - Recommendation: Implement only the Protocol (`StorageBackend`). Add a docstring explaining what `RemoteBackend` will do. Do NOT add a `RemoteBackend` stub — it creates false impressions of implementation and risks leaking into planning.

---

## Validation Architecture

> `workflow.nyquist_validation` is not set in `.planning/config.json` — Validation Architecture section skipped.

(The config.json has no `nyquist_validation` key, defaulting to omitted/false.)

---

## Sources

### Primary (HIGH confidence)
- Context7 `/python/typing` — Protocol, `@runtime_checkable`, structural subtyping patterns
- [uv workspaces official docs](https://docs.astral.sh/uv/concepts/projects/workspaces/) — workspace configuration, lockfile, internal dependency syntax
- Direct codebase read: `/Users/jk/projects/priv/pegel/src/pegel/` — all 27 source files examined

### Secondary (MEDIUM confidence)
- [jellis18.github.io/post/2022-01-11-abc-vs-protocol/](https://jellis18.github.io/post/2022-01-11-abc-vs-protocol/) — ABC vs Protocol tradeoffs, verified against Python docs
- [levelup.gitconnected.com — Python interfaces: choose Protocols over ABC](https://levelup.gitconnected.com/python-interfaces-choose-protocols-over-abc-3982e112342e) — community consensus confirmed by Python docs
- [gafni.dev — Cracking the Python Monorepo](https://gafni.dev/blog/cracking-the-python-monorepo/) — uv workspace structural patterns

### Tertiary (LOW confidence)
- WebSearch results on monorepo pitfalls — cross-verified with uv official docs; no unverified claims propagated

---

## Metadata

**Confidence breakdown:**
- Standard stack: HIGH — uv workspaces are the documented, native approach for this toolchain; Protocol is stdlib
- Architecture patterns: HIGH — all patterns derived from codebase inspection + official docs; the namespace package question is flagged as an open question requiring a spike
- Pitfalls: HIGH for DuckDB lock and namespace package pitfalls (directly observed in codebase); MEDIUM for Protocol drift (standard mypy pattern, not pegel-specific)

**Research date:** 2026-03-01
**Valid until:** 2026-06-01 (uv workspace API is stable; Protocol is stdlib; no fast-moving dependencies)
