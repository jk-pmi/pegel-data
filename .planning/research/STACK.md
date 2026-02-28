# Stack Research

**Domain:** Python CLI tool — contract-first Excel/CSV-to-DuckDB data ingestion with AI recipe generation
**Researched:** 2026-02-28
**Confidence:** HIGH (all major library versions verified against PyPI/official docs; Claude model IDs verified against official Anthropic docs)

## Recommended Stack

### Core Technologies

| Technology | Version | Purpose | Why Recommended |
|------------|---------|---------|-----------------|
| Python | 3.11+ | Runtime | 3.11 introduced fine-grained error messages, faster CPython, `tomllib` in stdlib. Match target user environments; 3.12 fine too. |
| DuckDB | 1.4.4 | Primary data engine — CSV/Excel reading, transformation, output sink | Embeddable OLAP, zero-dependency server, native CSV reader, Excel extension (xlsx), MotherDuck hybrid cloud. The single fastest path from file to queryable table. |
| Typer | 0.24.1 | CLI framework | Built on Click, adds type-hint inference for args/options, auto-generates help text, rich integration for pretty output. `typer-cli` is deprecated — use `typer` directly. |
| Pydantic v2 | 2.12.5 | Contract schema definition, validation | v2 (Rust core) is 5-50x faster than v1. `BaseModel` + `field_validator` + `model_validator` covers contract definition cleanly. Also used by Typer internally. |
| anthropic | 0.84.0 | Claude API client | Official SDK. Typed. Supports streaming, structured outputs via `client.messages.parse()`. No reason to use raw HTTP. |
| openpyxl | 3.1.x | Complex Excel fallback parser | Required for: merged cells, formula detection (`data_only=True`), multi-sheet inspection. DuckDB Excel extension cannot handle these cases. |
| PyYAML | 6.x | Contract YAML parsing | Mature, no surprises. Use `yaml.safe_load()` exclusively. |
| uv | latest | Project/dependency management | Replaces pip + virtualenv + pip-tools. 10-100x faster than pip. Standard pyproject.toml. `uv run` for development. |

### Supporting Libraries

| Library | Version | Purpose | When to Use |
|---------|---------|---------|-------------|
| fastexcel | 0.19.0 | Fast xlsx reading via Rust/calamine | When DuckDB Excel extension hits limits (type inference issues, large files needing preview). 6-8x faster than openpyxl for tabular data. Not for merged cells. |
| python-calamine | 0.6.2 | Alternative Rust-backed Excel reader | Use via pandas `engine="calamine"` if fastexcel integration friction is high. Pandas 2.2+ has built-in support. |
| rich | 13.x | Terminal output formatting | Tables, progress bars, colored output. Typer uses it automatically when available. |
| pytest | 8.x | Test runner | Standard. Use `pytest-cov` for coverage. |
| ruff | 0.x | Linting + formatting | Replaces flake8 + black + isort. Extremely fast. |

### Development Tools

| Tool | Purpose | Notes |
|------|---------|-------|
| uv | Dependency management, venv, script runner | `uv init`, `uv add`, `uv run pegel` during development |
| ruff | Linting and formatting | `ruff check . --fix` and `ruff format .` replaces black + flake8 |
| pytest | Test runner | `uv run pytest` — no separate pytest install needed |
| mypy | Type checking | Optional but recommended. Pydantic v2 generates type stubs. |

## Installation

```bash
# Initialize project with uv
uv init pegel --package
cd pegel

# Core dependencies
uv add duckdb anthropic pydantic typer openpyxl pyyaml rich

# Optional faster Excel reading
uv add fastexcel

# Dev dependencies
uv add --dev pytest pytest-cov ruff mypy

# pyproject.toml entry point
# [project.scripts]
# pegel = "pegel.cli:app"
```

### pyproject.toml structure

```toml
[project]
name = "pegel"
version = "0.1.0"
description = "Contract-first Excel/CSV to DuckDB ingestion with AI recipe generation"
requires-python = ">=3.11"
dependencies = [
    "duckdb>=1.4.0",
    "anthropic>=0.84.0",
    "pydantic>=2.12.0",
    "typer>=0.24.0",
    "openpyxl>=3.1.0",
    "pyyaml>=6.0",
    "rich>=13.0",
]

[project.scripts]
pegel = "pegel.cli:app"

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.uv]
dev-dependencies = [
    "pytest>=8.0",
    "pytest-cov>=5.0",
    "ruff>=0.8.0",
    "mypy>=1.0",
]
```

## Alternatives Considered

| Recommended | Alternative | When to Use Alternative |
|-------------|-------------|-------------------------|
| DuckDB Excel extension (xlsx) | openpyxl alone | Never for primary read path — openpyxl is 6-8x slower and DuckDB extension handles clean tabular sheets natively |
| openpyxl (fallback) | xlrd | Never — xlrd dropped xlsx support in 2020, xls-only now. Dead end. |
| fastexcel (preview/profiling) | pandas + openpyxl | If you need DataFrame operations beyond what DuckDB SQL provides (unlikely for this project) |
| Typer | Click | If you outgrow Typer's abstractions — Typer is Click-compatible, migration is low-risk |
| Typer | argparse | Never — argparse has no auto-help, no type inference, 3x more boilerplate |
| anthropic SDK | LangChain/LiteLLM | If adding multi-provider support (v0.2+) — LiteLLM is the right abstraction layer then |
| Pydantic v2 | attrs, dataclasses | Never for this domain — Pydantic gives YAML-to-model deserialization, validators, and JSON schema generation for free |
| uv | poetry, pip-tools | Never for new projects in 2026 — uv is strictly faster and simpler with equivalent lock file guarantees |
| PyYAML | strictyaml, ruamel.yaml | strictyaml if you want schema-validated YAML parsing (adds complexity, not needed since Pydantic validates after parse) |

## What NOT to Use

| Avoid | Why | Use Instead |
|-------|-----|-------------|
| xlrd | Dropped xlsx support in 2020. xls format only. Many projects broke when this happened. | openpyxl for complex Excel, DuckDB extension for clean tabular xlsx |
| xlwt / xlwings | xlwt is xls-only and unmaintained. xlwings requires Excel installed (COM). | Not needed — pegel writes to DuckDB, not Excel |
| pandas as primary data layer | Adds 50MB+ dependency, memory-doubles every transformation, and DuckDB SQL is more expressive for ETL. Use DuckDB SQL directly. | DuckDB Python API (`duckdb.sql()`, `duckdb.execute()`) |
| RestrictedPython | Not a true sandbox — documentation explicitly warns it "is not a sandbox system." Escape vectors exist (try/except* was a bypass). For best-effort MVP sandbox, it adds complexity without real security. | `sys.meta_path` import hooks + `resource.setrlimit` (RLIMIT_CPU, RLIMIT_AS) + subprocess isolation |
| LangChain for Claude API | LangChain abstraction layer adds hundreds of transitive deps, frequent breaking changes, and hides anthropic SDK features. Overkill for single-provider use. | `anthropic` SDK directly |
| typer-cli package | Officially deprecated — all functionality merged into `typer` package since 0.12.1. | `typer` package directly |
| poetry | Slower than uv, legacy lock format. uv is the clear successor in 2026 ecosystem. | `uv` |
| pipenv | Effectively abandoned. Slow. | `uv` |

## Stack Patterns by Variant

**For recipe sandbox execution (best-effort, MVP scope):**
- Use subprocess isolation: run recipe in a child process
- Set `resource.setrlimit(resource.RLIMIT_CPU, (30, 60))` and `resource.setrlimit(resource.RLIMIT_AS, (512*1024*1024, 512*1024*1024))` in the child process preexec
- Use `sys.meta_path` import hook to block network/os imports at the Python level
- Linux-only: `resource` module is POSIX-only. macOS has partial support (RLIMIT_AS not enforced on macOS). Flag this in docs.
- Do NOT use RestrictedPython — it adds complexity without real security for this use case

**For Excel file reading (decision tree):**
- Clean tabular xlsx (no merged cells, no formulas, first row = headers): DuckDB `read_xlsx()` via Excel extension
- Complex xlsx (merged cells, formula values, multi-sheet inspection needed): openpyxl with `data_only=True`
- Large xlsx where you need fast profiling/fingerprinting: fastexcel for initial scan, then DuckDB for SQL operations
- xls files (legacy): NOT SUPPORTED in v0.1. Document as known limitation.

**For AI recipe generation (Claude model choice):**
- Use `claude-sonnet-4-6` (model ID: `claude-sonnet-4-6`) as default — best speed/intelligence ratio at $3/MTok input, $15/MTok output, 200K context
- Use `claude-opus-4-6` for complex/ambiguous Excel structures only — 5x more expensive, overkill for most recipes
- Use `claude-haiku-4-5` for validation/fingerprint comparison tasks where low cost matters

**For MotherDuck connection:**
- Local: `duckdb.connect(".pegel/local.duckdb")`
- MotherDuck: `duckdb.connect("md:<database>?motherduck_token=<token>")` or via `MOTHERDUCK_TOKEN` env var
- Token from env is preferred: `duckdb.connect("md:<database>")` when `motherduck_token` env var is set

## Version Compatibility

| Package | Compatible With | Notes |
|---------|-----------------|-------|
| duckdb>=1.4.0 | Python 3.9–3.13 | Python package split to own repo (duckdb/duckdb-python) at 1.4.0. Install from PyPI as usual. |
| pydantic>=2.12.0 | Python 3.8–3.13 (3.14 experimental) | v1 compat shim exists but do NOT use it — write clean v2 code |
| typer>=0.24.0 | Python 3.10+ | 0.24.0 dropped Python 3.9 support. Use 0.23.x if you need 3.9, but project requires 3.11+ anyway. |
| anthropic>=0.84.0 | Python 3.9–3.14 | Active weekly releases — pin to `>=0.84.0` not exact version to stay current |
| openpyxl>=3.1.0 | Python 3.8+ | Stable. No known breaking changes expected. |
| fastexcel>=0.19.0 | Python 3.9+ | Requires Rust toolchain to build from source if no wheel — PyPI wheels available for common platforms |

## DuckDB Excel Extension — Critical Details

The `excel` extension is the correct extension for xlsx reading in DuckDB 1.4.x. The `spatial` extension previously handled Excel (incidentally via a dependency) but this is being removed — do not rely on spatial for Excel.

```sql
-- In DuckDB connection:
INSTALL excel;
LOAD excel;

-- Read xlsx:
SELECT * FROM read_xlsx('data.xlsx');

-- With sheet selection:
SELECT * FROM read_xlsx('data.xlsx', sheet='Sheet2');

-- With range:
SELECT * FROM read_xlsx('data.xlsx', range='A1:D100');
```

Limitations (verified):
- `.xls` (legacy binary format) is NOT supported — xlsx only
- Merged cells: behavior unspecified in docs — treat as a risk, validate in openpyxl fallback
- Formulas: values read as stored by Excel's last calculation — DuckDB does not evaluate formulas
- `.ods` (OpenDocument): NOT supported by the excel extension

## Pydantic v2 Patterns for Contract Definition

```python
from pydantic import BaseModel, field_validator, model_validator
from typing import Literal, Optional
from enum import Enum

class ColumnType(str, Enum):
    STRING = "string"
    INTEGER = "integer"
    FLOAT = "float"
    DATE = "date"
    BOOLEAN = "boolean"

class ColumnContract(BaseModel):
    name: str
    type: ColumnType
    nullable: bool = False
    description: Optional[str] = None

    @field_validator('name')
    @classmethod
    def name_must_be_identifier(cls, v: str) -> str:
        if not v.replace('_', '').isalnum():
            raise ValueError(f"Column name must be alphanumeric: {v}")
        return v.lower()

class Contract(BaseModel):
    version: str
    table: str
    columns: list[ColumnContract]

    @model_validator(mode='after')
    def check_no_duplicate_columns(self) -> 'Contract':
        names = [c.name for c in self.columns]
        if len(names) != len(set(names)):
            raise ValueError("Duplicate column names in contract")
        return self
```

Load from YAML:
```python
import yaml
from pydantic import ValidationError

with open("contract.yaml") as f:
    raw = yaml.safe_load(f)

try:
    contract = Contract.model_validate(raw)
except ValidationError as e:
    # e.errors() gives structured list — use for user-friendly CLI output
    raise
```

## Sources

- [duckdb · PyPI](https://pypi.org/project/duckdb/) — version 1.4.4 confirmed (January 26, 2026 release)
- [DuckDB Excel Extension docs](https://duckdb.org/docs/stable/core_extensions/excel) — xlsx capabilities and limitations
- [DuckDB Excel Import guide](https://duckdb.org/docs/stable/guides/file_formats/excel_import) — read_xlsx usage
- [typer · PyPI v0.16.1](https://pypi.org/project/typer/0.16.1/) and [Typer release notes](https://typer.tiangolo.com/release-notes/) — confirmed 0.24.1 latest
- [anthropic · PyPI](https://pypi.org/project/anthropic/) — confirmed 0.84.0 (February 25, 2026)
- [Claude Models Overview](https://platform.claude.com/docs/en/about-claude/models/overview) — model IDs, pricing, context windows (HIGH confidence — official Anthropic docs)
- [Pydantic releases](https://github.com/pydantic/pydantic/releases) — confirmed v2.12.5 stable
- [Pydantic validators docs](https://docs.pydantic.dev/latest/concepts/validators/) — field_validator, model_validator patterns
- [uv projects guide](https://docs.astral.sh/uv/guides/projects/) — pyproject.toml structure, entry points
- [fastexcel · PyPI](https://pypi.org/project/fastexcel/) — 0.19.0 (January 2026)
- [python-calamine · PyPI](https://pypi.org/project/python-calamine/) — 0.6.2 (February 2026)
- [Fastest Way to Read Excel in Python (Haki Benita)](https://hakibenita.com/fast-excel-python) — performance comparison, calamine vs openpyxl (MEDIUM confidence — benchmarks may vary)
- [MotherDuck Python connection docs](https://motherduck.com/docs/key-tasks/authenticating-and-connecting-to-motherduck/connecting-to-motherduck/) — connection string format
- [RestrictedPython · PyPI](https://pypi.org/project/RestrictedPython/) and [GitHub](https://github.com/zopefoundation/RestrictedPython) — "not a sandbox system" warning from official docs (HIGH confidence)
- [Python resource module](https://docs.python.org/3/library/resource.html) — RLIMIT_CPU, RLIMIT_AS (HIGH confidence — stdlib docs)
- [openpyxl merged cells handling](https://openpyxl.readthedocs.io/) — MergedCell value = None, data_only flag for formula values

---
*Stack research for: pegel — contract-first Excel/CSV to DuckDB ingestion CLI*
*Researched: 2026-02-28*
