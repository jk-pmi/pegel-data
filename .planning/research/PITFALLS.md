# Pitfalls Research

**Domain:** Contract-first Excel/CSV-to-warehouse data ingestion CLI (AI-generated extraction recipes, DuckDB, fingerprinting)
**Researched:** 2026-02-28
**Confidence:** HIGH (DuckDB concurrency, Excel date parsing, sandbox security) / MEDIUM (LLM code generation reliability, drift detection thresholds)

---

## Critical Pitfalls

### Pitfall 1: DuckDB File Lock Kills Multi-Process and Re-entry Scenarios

**What goes wrong:**
DuckDB acquires an exclusive write lock on the `.duckdb` file. The moment the CLI opens a connection in read-write mode, any other process (or even the same process if it forgot to close the previous connection) attempting to open the same file will fail with `IO Error: Could not set lock on file`. This is not a bug — it is intentional ACID behavior. But for a CLI tool running in scripts, notebooks, or parallel cron jobs, it surfaces as mysterious, hard-to-debug failures.

**Why it happens:**
DuckDB's concurrency model is single-writer-per-file. Multiple read-only connections to the same file are allowed, but the moment one connection holds a write lock, even read-only connections in other processes are blocked in some versions. The lock is held for the entire duration of the connection, not just during a write transaction.

**How to avoid:**
- Always open DuckDB connections in a context manager (`with duckdb.connect(...) as con:`) and close immediately after use. Never hold connections open across long operations.
- In the CLI, open the connection, run the operation, and close before returning control to the user.
- For `pegel status` and read-only commands, open with `read_only=True` — but document that running `pegel status` while `pegel run` is in progress will fail.
- Expose a clear error message: "Database is locked by another pegel process. Wait for it to finish." instead of the raw DuckDB IO error.

**Warning signs:**
- Tests pass individually but fail when run in parallel.
- "Could not set lock on file" errors in CI/CD where multiple jobs share a workspace.
- Users report that running `pegel status` during a long `pegel run` hangs or errors.

**Phase to address:** Phase 1 (DuckDB connection infrastructure). Lock management must be designed in from day one — retrofitting it later requires touching every command.

---

### Pitfall 2: Best-Effort Python Sandbox Is Not a Security Boundary — It Is a Speed Bump

**What goes wrong:**
Import restrictions via import hooks and `exec()` give false confidence. Python's introspection model means there are dozens of known escape paths: `().__class__.__bases__[0].__subclasses__()` walks the class hierarchy to reach `os.system`; `__import__('importlib').import_module('os')` bypasses naive import blocklists; `numpy.ma.core.inspect` exposes `sys.modules` (CVE-2025-22153 in RestrictedPython); and `try/except*` syntax (Python 3.11 ExceptionGroups) enables type confusion escapes. Any allowlisted library can become a vector.

**Why it happens:**
Developers assume "block `import os`" prevents filesystem access. They don't account for indirect imports through allowed libraries (openpyxl, pandas, numpy all import `os` internally), object introspection chains, or C-extension bypasses that have no Python-level intercept point.

**How to avoid:**
The project has already correctly scoped this as "best-effort." The key is communicating clearly what "best-effort" means and what it does not protect against:
- Target threat: Accidental infinite loops, accidental `open()` calls, accidental network requests.
- Not the target threat: A motivated attacker crafting a malicious Excel file to exploit the LLM prompt and get RCE.
- For the actual security boundary, rely on the contract structure itself: the LLM is prompted to generate DuckDB SQL via the `extract()` function, not arbitrary file I/O. Keep this architectural constraint explicit in prompts.
- Apply `resource.setrlimit` for CPU and memory limits (Unix only — document Windows gap).
- Block network access: most important single control. Prevents data exfiltration from a bad recipe.

**Warning signs:**
- Recipe code that calls any function not in an explicit allowlist (DuckDB SQL execution only).
- Generated code that imports anything beyond what `preflight()` and `extract()` need.
- Recipe execution that takes longer than a configurable timeout (loop or sleep injection).

**Phase to address:** Phase 1 (recipe execution engine). The sandbox design must match the actual threat model — attempting to make it "truly secure" will consume enormous engineering time for MVP features that don't matter yet.

---

### Pitfall 3: LLM-Generated Recipes Are Non-Deterministic Even at temperature=0

**What goes wrong:**
The same Excel file + same contract + same Claude model version can produce structurally different recipes across runs if the model is updated, if the prompt changes, or if sampling is non-zero. Cached recipes become stale when the model improves. Worse: a recipe cached today runs perfectly, but after Claude is updated, newly generated recipes use different column reference patterns — and the fingerprinting logic doesn't detect this as "drift" because the source file hasn't changed.

**Why it happens:**
LLM output determinism depends on: temperature (0 helps but doesn't guarantee identical output across model versions), prompt stability (any change invalidates cache), and model versioning (Anthropic updates models without always bumping the model ID string). Empirical studies show that even `temperature=0` produces "highly unstable, non-deterministically different codes for the same prompt" across model releases.

**How to avoid:**
- Pin the Claude model version in the recipe cache key, not just in configuration. The cache key should include: `hash(source_signature + contract_version + model_version + prompt_template_version)`.
- Store the prompt template version as a constant in code (`RECIPE_PROMPT_VERSION = "v1.2"`). Bumping this invalidates all cached recipes and forces regeneration.
- On recipe regeneration (cache miss), run the new recipe against the same data and compare output row counts and column statistics — alert if outputs diverge significantly.
- Never silently replace a cached recipe. Log when a new recipe is generated and why (cache miss, fingerprint drift, manual invalidation).

**Warning signs:**
- Recipe works on initial run, fails after `pip install --upgrade pegel`.
- Two developers run `pegel run` on the same file and get different recipe files.
- Row counts in output differ between runs with identical inputs.

**Phase to address:** Phase 2 (recipe caching and fingerprinting). The cache key schema is load-bearing — a wrong decision here requires a full cache migration later.

---

### Pitfall 4: Excel Date Serial Numbers Are Ambiguous Without Cell Format Context

**What goes wrong:**
Excel stores dates as floating-point serial numbers (e.g., `44927` = 2023-01-01 in the 1900 date system). Without reading the cell's number format metadata, a value of `44927` looks identical to a plain integer. openpyxl may return a Python `datetime` object, a raw `float`, or `None` depending on whether the cell format was set to a date format. German Excel files often use `TT.MM.JJJJ` format strings that openpyxl may not recognize as a date format, returning the raw serial number instead of a datetime.

The 1904 date system (historically used on Mac Excel, sometimes still seen in older files) shifts all dates by 1,462 days. A file created on an older Mac will have systematically wrong dates if parsed assuming the 1900 system.

**Why it happens:**
The Excel specification allows any cell to hold any value with any format. openpyxl correctly parses format strings it knows, but non-standard locale-specific format strings (especially German variants like `TT.MM.JJJJ HH:MM`) may fall through to raw serial number.

**How to avoid:**
- When reading with openpyxl, always use `data_only=True` to get values, not formulas.
- Check `worksheet.sheet_format.defaultColWidth` and `workbook.epoch` to detect 1904 date system.
- After initial read, validate that detected date columns contain Python `datetime` objects — if they're raw floats, apply `datetime(1899, 12, 30) + timedelta(days=value)` (the 1900 system formula).
- In the contract, allow `type: date` with explicit `format` hints (e.g., `format: "%d.%m.%Y"`) for columns that are known to be date columns — the LLM uses this hint to generate more precise parsing code.
- Test with a fixture Excel file that uses 1904 date system and German date formats.

**Warning signs:**
- Date column contains values like `44927` instead of `2023-01-01` in DuckDB output.
- `pegel validate` shows type coercion errors on a column expected to be DATE.
- Two Excel files from different sources with "identical" date columns produce different Python types from openpyxl.

**Phase to address:** Phase 1 (Excel parsing infrastructure) and Phase 2 (recipe generation prompt — must include date format guidance).

---

### Pitfall 5: Merged Cells and Multi-Level Headers Break Simple Header Detection

**What goes wrong:**
openpyxl reads merged cells by returning the value only in the top-left cell of the merge range — all other cells in the range return `None`. A simple "read row 1 as headers" approach produces `["Revenue", None, None, "Costs", None]` for a merged header spanning three columns, rather than `["Revenue", "Revenue", "Revenue", "Costs", "Costs"]`. Multi-level headers (e.g., row 1 = department, row 2 = metric name) require logic to reconstruct the full hierarchical name.

German business Excel files are heavily formatted — multi-level headers with merged cells, summary rows interspersed with data rows, and header rows buried 5-10 rows below the top of the sheet (with title text, metadata rows, and blank rows above).

**Why it happens:**
The openpyxl merge model preserves the illusion of merging but stores data only in the anchor cell. Tools that don't explicitly handle `merged_cells.ranges` to unmerge and forward-fill will silently produce None columns.

**How to avoid:**
- In `preflight()`, implement explicit merged cell unmerging: iterate `ws.merged_cells.ranges`, get the top-left cell value, and fill all cells in the range with that value before reading headers.
- The LLM-generated `extract()` should receive this as a normalized view (post-unmerge), not raw openpyxl access.
- In the contract, support a `header_row` field (0-indexed) so users can specify exactly where the headers are. Default to a heuristic (first non-empty row), but allow override.
- Support `header_rows: [0, 1]` (multi-row headers) as a contract field, joined by underscore: `"Revenue_Q1"`.

**Warning signs:**
- Output table has columns named `None` or `Unnamed_0`.
- Column count in extracted data differs from expected.
- `pegel validate` reports "unknown column" for columns that exist in the schema.

**Phase to address:** Phase 1 (Excel parsing infrastructure). The `preflight()` function design must account for this — the LLM cannot fix it if raw data passed to it already has corrupted headers.

---

### Pitfall 6: German Number Format Parsing Fails Silently With Wrong Results

**What goes wrong:**
German locale uses `.` as thousands separator and `,` as decimal separator: `1.234.567,89`. Python's built-in `float()` treats `.` as decimal separator, so `float("1.234.567,89")` raises `ValueError`. If the recipe handles this with a naive `.replace(",", ".")`, it becomes `float("1.234.567.89")` — also wrong. Silent truncation is worse: if the LLM generates code that strips non-numeric characters first, `1.234.567,89` becomes `123456789` — off by 100x with no error.

German date formats `02.03.2024` (day.month.year) parse as `March 2, 2024` correctly only if `strptime` format is `%d.%m.%Y` — but if the LLM generates `%Y.%m.%d`, `02.03.2024` fails to parse entirely or becomes `0002-03-2024`.

**Why it happens:**
LLMs are predominantly trained on English-language code and data. When generating parsing code for German locale data, the LLM may default to English locale assumptions unless the prompt explicitly emphasizes the locale.

**How to avoid:**
- The system prompt for recipe generation must explicitly state: "This data uses German locale. Numbers use period as thousands separator and comma as decimal separator. Dates use DD.MM.YYYY format. All number parsing must handle `1.234,56` → `1234.56` via `value.replace('.', '').replace(',', '.')`."
- Provide concrete examples in the prompt: "The value `'1.234,56'` should parse to float `1234.56`."
- Add a post-extraction validation step that checks that parsed numeric columns have plausible value ranges — a salary column with values >100x the expected maximum suggests a parsing error.
- Include German locale test fixtures (CSV and Excel) in the test suite from day one.

**Warning signs:**
- Numeric columns in DuckDB output have values that are round multiples of 1000x expected values.
- `pegel validate` shows `NaN` or type errors for numeric columns.
- Values like `1.000` (one thousand) appear as `1.0` (one point zero) in output.

**Phase to address:** Phase 2 (recipe generation prompts). Must be addressed before any testing with real German data files.

---

## Moderate Pitfalls

### Pitfall 7: Source Signature Fingerprint False Positives on Innocuous Changes

**What goes wrong:**
A fingerprint based on column names, row count, and data hash will trigger recipe regeneration (and an AI API call) every time a row is added to the source file — even if the structure is identical. Users will see unnecessary API calls on every run for naturally growing files. Conversely, a fingerprint too coarse (just column names and count) will miss genuine structural drift: a column renamed from `Umsatz` to `Umsatz_EUR`, or a new column inserted.

**Why it happens:**
Fingerprint granularity is a tuning problem. Too sensitive = false positives (expensive LLM calls for unchanged structure). Too coarse = false negatives (structural changes not detected, stale recipe used, wrong data loaded silently).

**How to avoid:**
- Separate "structure fingerprint" (drives recipe cache invalidation) from "data fingerprint" (drives drift alerting):
  - Structure fingerprint: column names, column count, inferred types per column, null rates (as buckets: 0%, <5%, <50%, >50%), value format pattern (e.g., regex class of first 100 values per column). This is stable across row additions.
  - Data fingerprint: value distribution stats, cardinality, sample hashes. This is for drift alerts, not recipe cache invalidation.
- Document explicitly what changes trigger recipe regeneration (structure changes) vs. drift warnings (distribution changes).
- Allow `--force-regenerate` flag for manual override.

**Warning signs:**
- `pegel run` calls the AI API on every run even though the file structure hasn't changed.
- Users report "unexpected costs" from API usage.
- Drift alerts fire on routine daily data loads where only row count changes.

**Phase to address:** Phase 2 (fingerprinting design). Get the two-tier fingerprint model right before implementing — retrofitting it requires cache invalidation of all existing recipes.

---

### Pitfall 8: Silent Data Truncation From Type Coercion

**What goes wrong:**
A column of strings like `["Germany", "Austria", "Switzerland"]` coerced to a target type of `VARCHAR(50)` silently truncates any value over 50 characters. In DuckDB, `CAST('Germany (Federal Republic)' AS VARCHAR(50))` works fine, but `CAST('SomeVeryLongCompanyNameThatExceeds50Characters Ltd.' AS VARCHAR(50))` truncates without error. The load "succeeds" but data is corrupted.

**Why it happens:**
ETL tools and data engineers often set VARCHAR lengths based on expected values, not worst-case values. Source data from Excel often contains user-entered text with no length constraint.

**How to avoid:**
- In the data contract, default VARCHAR to `TEXT` (unlimited) unless the user explicitly specifies a length.
- During validation, flag any value that would be truncated — make truncation a validation failure, not a silent success.
- Report row-level validation results that distinguish type coercion failures from truncation.

**Warning signs:**
- Destination column values end at a consistent character count.
- Free-text columns in the source appear correct in Excel but truncated in DuckDB.

**Phase to address:** Phase 2 (validation and type coercion logic).

---

### Pitfall 9: MotherDuck Connection Authentication Breaks Offline Workflows

**What goes wrong:**
MotherDuck requires a valid authentication token and network connectivity. If a user runs `pegel run` in an environment without internet access (airplane, corporate network with egress restrictions, CI/CD without external access), the connection fails with an authentication error that looks like a configuration problem, not a connectivity problem.

**Why it happens:**
The DuckDB MotherDuck extension authenticates on connection open, not lazily. If the token is valid but the network is unavailable, the error message may be cryptic.

**How to avoid:**
- At startup, detect connection mode (local `.duckdb` vs. MotherDuck DSN) and validate connectivity separately before attempting database operations.
- For MotherDuck connections, provide a clear "Cannot reach MotherDuck — check network connectivity and MOTHERDUCK_TOKEN environment variable" message.
- Do not store MotherDuck tokens in recipe files or run logs — only in environment variables.
- The local `.duckdb` mode (default) must work with zero network access. MotherDuck is opt-in.

**Warning signs:**
- `pegel run` fails with an obscure SSL or connection error, not "invalid token."
- Users report that the tool works at the office but fails from home (different egress rules).

**Phase to address:** Phase 1 (DuckDB/MotherDuck connection layer).

---

### Pitfall 10: Contract Schema Evolution — Adding Required Fields Breaks Existing Recipes

**What goes wrong:**
A user adds a new required column to the contract YAML. The existing cached recipe was generated without knowledge of this column — it either ignores the column (producing NULL in DuckDB) or fails with "column not found." The recipe must be regenerated. But the system may not detect this: the source file's structure fingerprint hasn't changed, so the cache reports a hit and the old recipe runs against the new contract.

**Why it happens:**
The recipe cache key is based on the source file structure fingerprint, not on the contract version. Contract changes are orthogonal to source changes — both should invalidate the cache.

**How to avoid:**
- The cache key must include: `hash(source_signature + contract_hash + model_version + prompt_version)`.
- Contract hash should cover the full normalized YAML content — any field addition, removal, or type change invalidates the cache.
- On cache miss due to contract change (vs. source change), log the reason clearly: "Contract changed (field 'revenue_eur' added) — regenerating recipe."
- Store contract version in the run log so users can trace which contract version produced each loaded dataset.

**Warning signs:**
- New contract fields are NULL in the DuckDB output even though the source data contains the expected column.
- `pegel recipe inspect` shows a recipe that doesn't reference the newly added contract field.
- `pegel run` succeeds with "0 validation failures" but the new field is empty.

**Phase to address:** Phase 2 (cache key design) — must be part of the initial cache implementation.

---

### Pitfall 11: Typer Exit Codes and Error Messages Break Scripting

**What goes wrong:**
Typer raises `typer.Exit` with code 0 on validation failures if not explicitly set to a non-zero code. Scripts that call `pegel validate` and check `$?` will see success even when validation found errors. Similarly, exceptions that bubble up to Typer's default handler produce user-unfriendly tracebacks that expose internal paths and module names.

**Why it happens:**
Typer's default behavior is to exit 0 unless the developer explicitly calls `raise typer.Exit(code=1)`. Python tracebacks are the default error display mechanism.

**How to avoid:**
- Define explicit exit codes: 0 = success, 1 = validation failures, 2 = configuration/contract error, 3 = AI API error, 4 = DuckDB error. Document these.
- Every command must explicitly set exit codes. Test this in the test suite with `subprocess.run` and checking `returncode`.
- Add a global exception handler that catches unexpected errors, logs the traceback to a debug log file, and prints a human-readable error to stderr without the traceback.
- Never print tracebacks to stdout — this pollutes output when pegel is used in pipes.

**Warning signs:**
- `pegel validate && pegel run` proceeds even when validation fails.
- Shell scripts using `pegel` in CI have incorrect pass/fail status.
- Users file bugs with "it showed an error but then ran anyway."

**Phase to address:** Phase 1 (CLI skeleton) — exit codes must be correct from the first command implementation.

---

## Technical Debt Patterns

| Shortcut | Immediate Benefit | Long-term Cost | When Acceptable |
|----------|-------------------|----------------|-----------------|
| Global DuckDB connection object | Simpler code, fewer parameters | Breaks when multiple commands share state, makes testing hard, causes file lock issues | Never — use connection-per-operation with context manager |
| String-format prompts (f-strings) | Quick to write | Prompt changes invalidate caches silently, impossible to version | MVP only — extract to versioned template files before v0.2 |
| Flat recipe cache (just filename hash) | Trivial to implement | Cache hits for changed contracts, misses for renamed files | Never — include contract hash and model version in cache key |
| Catching all exceptions with bare `except:` | No crashes visible to user | Swallows errors silently, makes debugging impossible | Never |
| Hard-coding German locale in parsing logic | Works for immediate use case | Blocks multi-locale support, forces rewrite later | MVP only — wrap in a locale adapter from the start |
| No timeout on LLM API calls | Simpler code | User waits forever if API hangs; no recovery path | Never — always set explicit timeout |
| YAML contract with no schema validation | Faster to write contract parser | Contract errors appear at run time, not at `pegel init` | Never — validate contract on load with Pydantic |

---

## Integration Gotchas

| Integration | Common Mistake | Correct Approach |
|-------------|----------------|------------------|
| Claude API | Not pinning model version (`claude-3-5-sonnet-latest` changes behavior silently) | Pin exact model version in config; bump intentionally with a cache invalidation event |
| Claude API | Not setting `max_tokens` for code generation | Generated recipe may be truncated mid-function, producing syntax errors at runtime |
| Claude API | Using `temperature=1.0` for code generation | Higher temperature = more creative, less reliable code; use `temperature=0.1` or lower for deterministic extraction logic |
| DuckDB | Opening connection without `check_same_thread=False` in threaded contexts | Connection is not thread-safe by default; each thread needs its own connection |
| DuckDB | Using `duckdb.connect()` without a path (in-memory) then trying to persist | In-memory databases cannot be attached to file databases mid-session |
| openpyxl | `load_workbook(data_only=False)` (default) | Returns formula strings instead of computed values; always use `data_only=True` for reading |
| openpyxl | Reading merged cells without unmerging first | Returns `None` for non-anchor cells; produces ghost None columns |
| MotherDuck | Hardcoding token in code or `.env` committed to git | Token exposed in version history; use environment variable only |
| uv | `uv run pegel` in scripts without specifying Python version | Different environments may use different Python versions; pin in `pyproject.toml` |

---

## Performance Traps

| Trap | Symptoms | Prevention | When It Breaks |
|------|----------|------------|----------------|
| openpyxl reading large files row-by-row with `ws.rows` | Memory spike, slow read for files >50k rows | Use `read_only=True` streaming mode for large files; DuckDB's native Excel reader for very large files | ~50k rows on machines with <8GB RAM |
| Fingerprinting entire file content on every run | `pegel run` is slow even when nothing changed | Compute fingerprint on a sample (first+last 1000 rows + column stats) unless file is small | Any file >10MB with frequent runs |
| Storing full recipe output in run log | Log file grows unboundedly | Store only metadata in run log; recipe code lives in recipe cache directory | After ~1000 runs with verbose logging |
| Connecting to MotherDuck on every `pegel status` call | Status check is slow (network roundtrip) | Cache connection metadata locally; MotherDuck connection only for read/write operations | Every call with poor network |
| LLM prompt includes full Excel content as context | Large token bills, slow API response | Pass only header row + 5 representative rows + column statistics; not full data | Files with >20 columns or >100 row samples |

---

## Security Mistakes

| Mistake | Risk | Prevention |
|---------|------|------------|
| Allowing `import requests` or `import urllib` in recipe sandbox | Recipe exfiltrates data to external server | Explicit allowlist of importable modules: only DuckDB, standard type coercion, datetime. Block all network modules. |
| Executing recipe without timeout | Infinite loop hangs the CLI process; DoS on the user's machine | Set `signal.alarm(timeout_seconds)` (Unix) or `threading.Timer` kill (Windows) around recipe execution |
| Logging full extracted data rows in debug mode | Sensitive data (salaries, PII) lands in log files | Log row counts and column names only; never log cell values |
| Storing MotherDuck token in `.pegel/config.json` | Token readable by any process with file access | Accept token only via `MOTHERDUCK_TOKEN` environment variable; reject config-file tokens |
| Recipe code that writes files outside `.pegel/` | Accidental or malicious writes anywhere on filesystem | In `preflight()`, `chdir` to a temp directory and verify `cwd` after recipe execution |

---

## UX Pitfalls

| Pitfall | User Impact | Better Approach |
|---------|-------------|-----------------|
| Generic "Validation failed" message without row details | User doesn't know which rows failed or why; can't fix the source file | Show per-column failure counts and first 3 failing values with row numbers: "Column 'revenue': 12 type errors (e.g., row 45: 'N/A', row 67: '')" |
| `pegel run` silently succeeds when 100% of rows fail validation | User thinks data was loaded; warehouse has 0 rows | Make >X% row failures a hard error with explicit prompt to use `--allow-failures` flag |
| Recipe regeneration shows no progress indicator | LLM calls take 3-15 seconds; user thinks tool is frozen | Show a spinner with "Generating extraction recipe (this happens once per new file structure)..." |
| Data preview (`--preview`) shows raw DuckDB types | User sees `DOUBLE` instead of recognizable number | Format preview output using Python type names; apply locale-aware formatting to numbers |
| `pegel init` writes contract template with no comments | User doesn't know what each field does | Generated contract template must include inline comments explaining each required field |

---

## "Looks Done But Isn't" Checklist

- [ ] **Recipe caching:** Cache key includes contract hash AND model version AND prompt template version — not just source file hash
- [ ] **Exit codes:** All commands return non-zero on failure — tested with `subprocess.run` in integration tests, not just unit tests
- [ ] **DuckDB connection lifecycle:** Every connection opened is closed in a `finally` block — no open connections survive exceptions
- [ ] **Merged cell handling:** `preflight()` unmerges cells before passing data to extract — verified with a fixture that has merged headers
- [ ] **German dates:** Fixtures include `02.03.2024` (DD.MM.YYYY), `Feb. 2024`, and serial number dates — all parse correctly
- [ ] **German numbers:** Fixtures include `1.234.567,89` (1.2M in German format) — parses to float `1234567.89`, not `1.234`
- [ ] **LLM timeout:** API call has an explicit timeout; timeout error surfaces as recoverable error, not crash
- [ ] **Sandbox escape:** Recipe that attempts `import os` is blocked; recipe that attempts `__import__('os')` is also blocked
- [ ] **Validation report:** Row-level failures include row number and the actual failing value, not just counts
- [ ] **MotherDuck offline:** `pegel run` with local DuckDB works without network; MotherDuck failure produces actionable error message

---

## Recovery Strategies

| Pitfall | Recovery Cost | Recovery Steps |
|---------|---------------|----------------|
| DuckDB file locked by crashed process | LOW | Delete `.pegel/*.duckdb-wal` file if the originating process is confirmed dead; restart pegel |
| Stale recipe after contract change | LOW | `pegel recipe invalidate <contract>` or delete `.pegel/recipes/<fingerprint>.py`; re-run triggers regeneration |
| Wrong cache key design discovered post-MVP | HIGH | All existing recipes are invalid; requires migration script to recompute keys; user communication needed |
| Silent numeric parsing error (wrong locale) | HIGH | All loaded data for affected column must be reloaded; requires identifying all runs that used the broken recipe |
| MotherDuck token leaked in git history | HIGH | Rotate token immediately via MotherDuck dashboard; audit git history for other secrets; `git filter-branch` if necessary |
| Sandbox escape in production | HIGH | Treat as a security incident; audit recipe cache for suspicious code; add real container isolation before re-enabling |

---

## Pitfall-to-Phase Mapping

| Pitfall | Prevention Phase | Verification |
|---------|------------------|--------------|
| DuckDB file lock | Phase 1: Core infrastructure | Integration test: two concurrent pegel processes on same DB file produces clear error message |
| Best-effort sandbox design | Phase 1: Recipe execution engine | Unit test: recipe attempting `import os` is rejected; execution timeout fires |
| LLM non-determinism / cache key design | Phase 2: Recipe caching | Cache key includes model version + contract hash; verified by changing contract and confirming cache miss |
| Excel date ambiguity (1900/1904 systems) | Phase 1: Excel parsing | Test fixture with 1904-system Excel file parses dates correctly |
| Merged cells / multi-level headers | Phase 1: Excel parsing | Test fixture with merged header row produces correct column names |
| German number format failures | Phase 2: Recipe generation prompts | German locale fixture `1.234,56` → `1234.56` in DuckDB output |
| Fingerprint false positives | Phase 2: Fingerprinting | Adding a row to source file does NOT trigger recipe regeneration; renaming a column DOES |
| Silent VARCHAR truncation | Phase 2: Validation | Validation rejects (not silently truncates) values exceeding length constraint |
| MotherDuck offline | Phase 1: Connection layer | `pegel run` with local DuckDB completes with no network access |
| Contract schema evolution cache invalidation | Phase 2: Recipe caching | Adding a field to contract.yaml triggers recipe regeneration on next run |
| Typer exit codes | Phase 1: CLI skeleton | `pegel validate` returns exit code 1 when validation fails; verified in shell |

---

## Sources

- DuckDB Concurrency Docs: https://duckdb.org/docs/stable/connect/concurrency (HIGH confidence — official docs)
- DuckDB GitHub Discussion #13392 — Concurrency issues: https://github.com/duckdb/duckdb/discussions/13392 (HIGH confidence)
- DuckDB GitHub Issue #17158 — File lock with read_only: https://github.com/duckdb/duckdb/issues/17158 (HIGH confidence)
- CVE-2025-22153 — RestrictedPython sandbox escape via ExceptionGroups: https://www.sentinelone.com/vulnerability-database/cve-2025-22153/ (HIGH confidence — CVE database)
- NVIDIA Technical Blog — Code execution risks in agentic AI: https://developer.nvidia.com/blog/how-code-execution-drives-key-risks-in-agentic-ai-systems/ (MEDIUM confidence)
- openpyxl Date/Time Docs — 1900/1904 system, timezone limitations: https://openpyxl.readthedocs.io/en/stable/datetime.html (HIGH confidence — official docs)
- openpyxl Merged Cells Gist: https://gist.github.com/tchen/01d1d61a985190ff6b71fc14c45f95c9 (MEDIUM confidence)
- ACM — LLM Hallucinations in Practical Code Generation: https://dl.acm.org/doi/abs/10.1145/3728894 (HIGH confidence — peer-reviewed)
- Airbyte — ETL Pipeline Pitfalls: https://airbyte.com/data-engineering-resources/etl-pipeline-pitfalls-to-avoid (MEDIUM confidence)
- MotherDuck Connection Docs: https://motherduck.com/docs/key-tasks/authenticating-and-connecting-to-motherduck/connecting-to-motherduck/ (HIGH confidence — official docs)
- Reuven Lerner — "You're probably using uv wrong": https://lerner.co.il/2025/08/28/youre-probably-using-uv-wrong/ (MEDIUM confidence)
- Herrmann.tech — International data formats in Python: https://herrmann.tech/en/blog/2021/02/05/how-to-deal-with-international-data-formats-in-python.html (MEDIUM confidence)

---

*Pitfalls research for: pegel — contract-first Excel/CSV-to-warehouse data ingestion CLI*
*Researched: 2026-02-28*
