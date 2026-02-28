---
status: complete
phase: 01-foundation
source: [01-01-SUMMARY.md, 01-02-SUMMARY.md, 01-03-SUMMARY.md]
started: 2026-02-28T15:30:00Z
updated: 2026-02-28T15:45:00Z
---

## Current Test

[testing complete]

## Tests

### 1. pegel --help
expected: Running `uv run pegel --help` shows CLI help with at least the `init` subcommand listed, plus --version flag.
result: pass

### 2. pegel --version
expected: Running `uv run pegel --version` prints a version string (e.g. "0.1.0").
result: pass

### 3. pegel init --quick scaffold
expected: Running `uv run pegel init test_contract --quick` in a temp directory creates a `.pegel/` directory containing `contracts/test_contract/contract.yaml`, `contracts/test_contract/sample.csv`, and `.pegel/.gitignore`. The contract.yaml has valid YAML with a `name:` and `version:` field.
result: pass

### 4. Contract YAML validation errors
expected: Edit the contract.yaml from test 3 to have an invalid column (e.g. add a column with `type: banana`). Then run `uv run python -c "from pegel.contracts.loader import load_contract; load_contract('.pegel/contracts/test_contract')"`. The error message should be human-readable (e.g. "Column 1 > type: ...") — no raw Pydantic ValidationError tracebacks.
result: pass

### 5. pegel init interactive wizard
expected: Running `uv run pegel init wizard_test` (without --quick) starts an interactive wizard that asks for contract details (target table name, column definitions). You can answer the prompts or Ctrl-C to abort.
result: pass

### 6. Excel parsing with clean file
expected: Create a simple .xlsx file (or use openpyxl in Python), then run `uv run python -c "from pegel.parsing.excel import parse_excel; from pegel.db.connection import ConnectionManager; cm=ConnectionManager(':memory:'); cm.connect(); r=parse_excel('yourfile.xlsx', cm.connection); print(r.headers, r.row_count)"`. It prints the detected column headers and row count.
result: pass

### 7. CSV parsing
expected: Using the sample.csv created by `pegel init --quick`, run `uv run python -c "from pegel.parsing.csv import parse_csv; from pegel.db.connection import ConnectionManager; cm=ConnectionManager(':memory:'); cm.connect(); r=parse_csv('.pegel/contracts/test_contract/sample.csv', cm.connection); print(r.headers, r.row_count)"`. It prints headers and row count from the sample file.
result: pass

### 8. Error handling — no tracebacks
expected: Running `uv run pegel init test_contract --quick` again in the same directory (where .pegel/ already exists) shows a human-readable error message about the project already existing or contract already existing — not a Python traceback.
result: pass

## Summary

total: 8
passed: 8
issues: 0
pending: 0
skipped: 0

## Gaps

[none]
