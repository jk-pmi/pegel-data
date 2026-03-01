"""AI recipe generation via Claude API.

Sends source file metadata and contract definitions to Claude and receives
a valid Python extraction recipe that maps source columns to contract columns.

Public API
----------
generate_ai_recipe(source_path, contract, headers, stats, *, model) -> tuple[str, dict]

Internal helpers (exported for testability)
-------------------------------------------
_build_system_prompt() -> str
_build_user_message(source_path, contract, headers, stats) -> str
_parse_response(response_text) -> tuple[str, dict]
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import TYPE_CHECKING

from anthropic import Anthropic

if TYPE_CHECKING:
    from pegel.contracts.models import Contract

logger = logging.getLogger(__name__)

_DEFAULT_MODEL = "claude-sonnet-4-5-20250929"

# Regex to extract the first ```python ... ``` block from Claude's response
_CODE_BLOCK_RE = re.compile(r"```python\s*\n(.*?)```", re.DOTALL)

# Regex to extract column_mapping JSON comment from recipe code
_MAPPING_RE = re.compile(r"#\s*column_mapping:\s*(\{[^}]+\})", re.DOTALL)


# ── Prompt builders ───────────────────────────────────────────────────────────


def _build_system_prompt() -> str:
    """Build the static system prompt for Claude.

    Instructs Claude to act as a data engineer generating DuckDB-based
    extraction recipes with German locale awareness.

    Returns
    -------
    str
        System prompt text.
    """
    return """\
You are a senior data engineer generating Python extraction recipes for the pegel \
data ingestion system. Your task is to analyze source column statistics and a contract \
definition, then generate a Python module that correctly maps and coerces source data \
into the contract schema using DuckDB SQL.

## Recipe Interface

The generated Python module MUST define exactly these two functions:

```python
def preflight(source_path: str, db) -> dict:
    \"\"\"Read headers from source file and validate required columns are present.
    Returns {"ok": True, "headers": [...]} on success,
    {"ok": False, "headers": [...], "missing": [...]} on failure.
    \"\"\"

def extract(source_path: str, db, contract) -> str:
    \"\"\"Create _pegel_staging table from source data with coerced types.
    Returns the string "_pegel_staging".
    \"\"\"
```

## DuckDB SQL Patterns

Use DuckDB for all data operations. NEVER use pandas or other data libraries.

Read source files with: `read_csv(source_path, all_varchar=true, auto_detect=true)`
Output table: `CREATE OR REPLACE TABLE _pegel_staging AS SELECT ...`

## German Locale Coercion SQL Examples

Apply these SQL patterns for German locale data:

```sql
-- float: Remove thousands dot, replace comma decimal, cast to DOUBLE
TRY_CAST(regexp_replace(regexp_replace("col", '[.]', '', 'g'), ',', '.') AS DOUBLE)

-- int: Remove thousands dot, cast to BIGINT
TRY_CAST(regexp_replace("col", '[.]', '', 'g') AS BIGINT)

-- date: Parse German date format dd.mm.yyyy
try_strptime("col", '%d.%m.%Y')::DATE

-- boolean: Case-insensitive German/English boolean mapping
CASE LOWER("col")
  WHEN 'ja' THEN TRUE WHEN 'nein' THEN FALSE
  WHEN 'yes' THEN TRUE WHEN 'no' THEN FALSE
  WHEN 'true' THEN TRUE WHEN 'false' THEN FALSE
  WHEN '1' THEN TRUE WHEN '0' THEN FALSE
  ELSE NULL END
```

## Column Mapping Strategy

Map source columns to contract columns using this priority order:
1. Exact name match (case-sensitive)
2. Case-insensitive name match
3. Semantic hint match (contract columns include hints)
4. Content-based guess (use sample values and detected format)
5. Best-guess — prefer mapping over leaving unmapped

Columns in the source that don't map to any contract column should be dropped.

## Output Format

1. Start the code with a JSON comment block recording the column mapping:
   `# column_mapping: {"contract_col": "source_col", ...}`

2. Then provide the complete Python module with preflight and extract functions.

3. Only import from these allowed modules: duckdb, re, datetime, math, decimal
   (these are all available at recipe execution time)

4. Use `_pegel_staging` as the output table name.

5. The recipe must be completely self-contained — no imports from pegel internals.

Output only the ```python ... ``` code block, followed by a brief explanation.
"""


def _build_user_message(
    source_path: Path,
    contract: "Contract",
    headers: list[str],
    stats: list[dict],
    *,
    error_message: str | None = None,
    previous_code: str | None = None,
) -> str:
    """Build the user message with source stats and contract definitions.

    Parameters
    ----------
    source_path:
        Path to the source CSV file.
    contract:
        Validated Contract instance.
    headers:
        Column names as read from source file.
    stats:
        List of column stat dicts from compute_column_stats().
    error_message:
        Error from previous recipe attempt (for retry prompting).
    previous_code:
        Previous recipe code that failed (for retry prompting).

    Returns
    -------
    str
        Formatted user message for Claude.
    """
    lines: list[str] = []

    # Source file summary
    lines.append(f"## Source File: {source_path.name}")
    lines.append(f"- Full path: {source_path}")
    lines.append(f"- Format: CSV")
    total_rows = stats[0]["total_count"] if stats else "unknown"
    lines.append(f"- Approximate row count: {total_rows}")
    lines.append(f"- Detected columns ({len(headers)}): {', '.join(headers)}")
    lines.append("")

    # Per-column stats table
    lines.append("## Source Column Statistics")
    lines.append("")
    if stats:
        lines.append("| Column | Null Rate | Unique Count | Total Rows | Sample Values | Detected Format |")
        lines.append("|--------|-----------|--------------|------------|---------------|-----------------|")
        for s in stats:
            sample_str = ", ".join(repr(v) for v in s["sample_values"][:3])
            lines.append(
                f"| {s['name']} | {s['null_rate']:.1%} | {s['unique_count']} "
                f"| {s['total_count']} | {sample_str} | {s['detected_format']} |"
            )
    else:
        lines.append("(No statistics available — use headers for column names)")
    lines.append("")

    # Contract definition
    lines.append(f"## Contract: {contract.name} (v{contract.version})")
    if contract.description:
        lines.append(f"Description: {contract.description}")
    lines.append(f"Target table: {contract.target.table}")
    lines.append("")
    lines.append("### Contract Columns")
    lines.append("")

    for col in contract.columns:
        lines.append(f"**{col.name}** (`{col.type.value}`)")
        lines.append(f"  - Required: {col.required}")
        if col.description:
            lines.append(f"  - Description: {col.description}")
        if col.hints:
            lines.append(f"  - Semantic hints: {', '.join(col.hints)}")
        if col.enum:
            lines.append(f"  - Allowed values: {', '.join(col.enum)}")
        if col.min is not None:
            lines.append(f"  - Min: {col.min}")
        if col.max is not None:
            lines.append(f"  - Max: {col.max}")
        if col.regex:
            lines.append(f"  - Regex: {col.regex}")
        if col.unique:
            lines.append(f"  - Unique: true")
        lines.append("")

    # Retry context — include previous failure information if available
    if error_message and previous_code:
        lines.append("## Previous Attempt Failed")
        lines.append("")
        lines.append("The previous recipe failed with the following error:")
        lines.append("```")
        lines.append(error_message)
        lines.append("```")
        lines.append("")
        lines.append("Previous recipe code that failed:")
        lines.append("```python")
        lines.append(previous_code)
        lines.append("```")
        lines.append("")
        lines.append("Please fix the issues described above and generate a corrected recipe.")
        lines.append("")

    lines.append("## Task")
    lines.append(
        "Generate a complete Python recipe module that maps the source columns to the "
        "contract columns. Apply German locale coercion where appropriate based on the "
        "detected formats. Include the column_mapping comment at the top."
    )

    return "\n".join(lines)


def _parse_response(response_text: str) -> tuple[str, dict]:
    """Extract Python recipe code and column mapping from Claude's response.

    Parameters
    ----------
    response_text:
        Raw text response from Claude API.

    Returns
    -------
    tuple[str, dict]
        (recipe_code, column_mapping) where column_mapping is {contract_col: source_col}.

    Raises
    ------
    RuntimeError
        If the response contains no Python code block, the code does not
        define both preflight and extract functions, or the code has a syntax error.
    """
    # Extract Python code block
    match = _CODE_BLOCK_RE.search(response_text)
    if not match:
        raise RuntimeError(
            "Claude response did not contain a Python code block. "
            "Expected a ```python ... ``` block in the response."
        )

    code = match.group(1)

    # Validate Python syntax
    try:
        compile(code, "<ai_recipe>", "exec")
    except SyntaxError as exc:
        raise RuntimeError(
            f"Claude generated invalid Python code (syntax error): {exc}"
        ) from exc

    # Validate required functions are defined
    if "def preflight" not in code:
        raise RuntimeError(
            "Claude response is missing the required 'preflight' function. "
            "The recipe must define: def preflight(source_path, db) -> dict"
        )
    if "def extract" not in code:
        raise RuntimeError(
            "Claude response is missing the required 'extract' function. "
            "The recipe must define: def extract(source_path, db, contract) -> str"
        )

    # Extract column mapping from JSON comment (optional)
    mapping: dict = {}
    mapping_match = _MAPPING_RE.search(code)
    if mapping_match:
        try:
            mapping = json.loads(mapping_match.group(1))
        except json.JSONDecodeError:
            # Non-fatal: mapping is optional
            logger.warning("Could not parse column_mapping comment as JSON")

    return code, mapping


# ── Main public function ──────────────────────────────────────────────────────


def generate_ai_recipe(
    source_path: Path,
    contract: "Contract",
    headers: list[str],
    stats: list[dict],
    *,
    model: str = _DEFAULT_MODEL,
    error_message: str | None = None,
    previous_code: str | None = None,
) -> tuple[str, dict]:
    """Generate a Python extraction recipe using the Claude API.

    Sends source column statistics and contract definitions to Claude and
    receives a valid Python recipe module that maps and coerces source data
    into the contract schema.

    Parameters
    ----------
    source_path:
        Path to the source CSV file.
    contract:
        Validated Contract instance defining the target schema.
    headers:
        Column names as read from source file header row.
    stats:
        Per-column statistics from compute_column_stats().
    model:
        Claude model identifier. Default: claude-sonnet-4-5-20250929.
    error_message:
        Error from a previous recipe attempt. When provided along with
        *previous_code*, the prompt includes the failure context so Claude
        can fix the issue in the retry.
    previous_code:
        Source code of the previous recipe that failed. Included in the
        retry prompt together with *error_message*.

    Returns
    -------
    tuple[str, dict]
        (recipe_code, column_mapping) where:
        - recipe_code is valid Python source defining preflight and extract
        - column_mapping is {contract_column_name: source_column_name}

    Raises
    ------
    RuntimeError
        If Claude's response does not contain valid compilable Python code
        defining both preflight and extract functions.
    """
    # Log info about extra source columns not in contract
    contract_col_names = {col.name for col in contract.columns}
    extra_headers = [h for h in headers if h not in contract_col_names]
    if extra_headers:
        logger.info(
            "Ignoring source columns not in contract: %s",
            ", ".join(extra_headers),
        )

    system_prompt = _build_system_prompt()
    user_message = _build_user_message(
        source_path,
        contract,
        headers,
        stats,
        error_message=error_message,
        previous_code=previous_code,
    )

    client = Anthropic()
    response = client.messages.create(
        model=model,
        max_tokens=4096,
        system=system_prompt,
        messages=[{"role": "user", "content": user_message}],
    )

    response_text = response.content[0].text
    recipe_code, column_mapping = _parse_response(response_text)

    return recipe_code, column_mapping
