---
status: complete
phase: 04-fingerprinting-and-observability
source: [04-01-SUMMARY.md, 04-02-SUMMARY.md, 04-03-SUMMARY.md]
started: 2026-03-01T12:00:00Z
updated: 2026-03-01T12:15:00Z
---

## Current Test

[testing complete]

## Tests

### 1. First Run Creates Fingerprint Baseline
expected: Run `pegel run <contract>` on a contract. Run succeeds. No drift warnings appear (first run establishes baseline silently).
result: pass

### 2. Second Run Shows No Drift (Same Data)
expected: Run `pegel run <contract>` again with the same source data. Run succeeds. No drift warnings (data matches baseline).
result: pass

### 3. Recipe Inspect Shows Metadata and Code
expected: Run `pegel recipe inspect <contract>`. Rich panel shows metadata (generated date, source signature, hash). Below, syntax-highlighted Python code (first 50 lines). Clear, readable formatting.
result: skipped
reason: No test data available

### 4. Recipe Inspect --json Outputs Valid JSON
expected: Run `pegel recipe inspect <contract> --json`. Output is valid JSON with `metadata` and `code` fields.
result: pass

### 5. Status Single Contract Dashboard
expected: Run `pegel status <contract>`. Shows contract version, recipe state (cached/stale/missing), fingerprint baseline age (or "No baseline"), and last runs table (up to 5 entries).
result: pass

### 6. Status All Contracts Overview
expected: Run `pegel status` (no argument). Shows table listing all contracts with their status info.
result: pass

### 7. Status --json Outputs Valid JSON
expected: Run `pegel status <contract> --json`. Output is valid JSON with contract info, recipe state, and run history.
result: pass

### 8. Fingerprint Reset Clears Baseline
expected: Run `pegel fingerprint reset <contract>`. Success message confirms baseline cleared. Next `pegel run` will create a fresh baseline (no drift comparison).
result: pass

### 9. Contract YAML Accepts Fingerprint Field
expected: Add `fingerprint: strict` to a column in the contract YAML. Running `pegel validate <contract>` succeeds without schema errors. Invalid values like `fingerprint: invalid` are rejected.
result: pass

## Summary

total: 9
passed: 8
issues: 0
pending: 0
skipped: 1

## Gaps

[none yet]
