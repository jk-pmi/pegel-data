# Phase 1: Foundation - Context

**Gathered:** 2026-02-28
**Status:** Ready for planning

<domain>
## Phase Boundary

Initialize a pegel project and define validated contracts; parse Excel/CSV source files into DuckDB. Covers: `pegel init`, YAML contract engine with Pydantic validation, DuckDB connection management, Excel/CSV reading with header detection and openpyxl fallback, contract versioning, error messaging.

</domain>

<decisions>
## Implementation Decisions

### Project scaffold
- `.pegel/` directory in current working directory (like `.git/`)
- `pegel init` creates example contract AND a small sample .csv so user can immediately run `pegel run` end-to-end
- Selective `.gitignore`: track `contracts/` and `recipes/`, gitignore `data.duckdb`, `runs/`, `fingerprints/`
- `pegel init` creates the `.gitignore` inside `.pegel/` automatically

### Contract YAML design
- Minimal, terse syntax with inline comments — like docker-compose.yaml
- Users will write these by hand, so brevity and clarity matter
- Contract spec from TDD Section 6 is the reference design

### CLI experience
- `pegel init` defaults to interactive wizard (asks contract name, target table, walks through columns)
- `--quick` flag for one-shot: `pegel init my_contract` creates scaffold, user edits YAML directly
- Both paths produce the same output

### Excel parsing strategy
- Best guess + warn: when header row or structure is ambiguous, try the most likely interpretation and show a clear warning about what was assumed
- Don't fail silently, don't block unnecessarily

### Claude's Discretion
- Exact `.pegel/` subdirectory layout (where DuckDB file lives, how contracts/ is organized)
- Error message formatting and color scheme
- Interactive wizard prompt design
- Pydantic model structure for contract validation

</decisions>

<specifics>
## Specific Ideas

- PRD and TDD in repo root are the authoritative reference for contract spec, recipe structure, and pipeline stages
- The example contract should feel realistic — not a toy. Something like the "monthly_sales_report" from the TDD with German locale data
- Dog-fooding ready means the author will actually use this for daily data work

</specifics>

<code_context>
## Existing Code Insights

### Reusable Assets
- None — greenfield project

### Established Patterns
- uv project management (decided during project init)
- Typer for CLI framework
- Pydantic v2 for contract validation
- DuckDB 1.4.4 with Excel extension for .xlsx reading

### Integration Points
- PRD.md and TDD.md in repo root contain detailed contract YAML spec, recipe structure, and pipeline stage definitions
- Research in `.planning/research/STACK.md` has verified library versions and patterns

</code_context>

<deferred>
## Deferred Ideas

None — discussion stayed within phase scope

</deferred>

---

*Phase: 01-foundation*
*Context gathered: 2026-02-28*
