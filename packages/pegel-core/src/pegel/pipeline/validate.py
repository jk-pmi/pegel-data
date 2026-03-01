"""Validation engine for pegel pipeline.

Checks a DuckDB staging table against all contract constraints and produces
a row-level pass/fail report (ValidationReport).

Constraint types handled:
- required: NULL check for required columns
- min/max: numeric range checks
- regex: regexp_matches check
- enum: membership check
- unique: duplicate detection (separate GROUP BY query)

NULL handling: optional columns (required=False) skip min/max/regex/enum checks.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import duckdb

from pegel.contracts.models import ColumnContract, Contract


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------


@dataclass
class ValidationReport:
    """Result of validating a staging table against contract constraints."""

    total_rows: int
    pass_count: int
    fail_count: int
    violations: list[dict] = field(default_factory=list)
    # violations: [{"row": int, "column": str, "violation": str}, ...]

    @property
    def pass_rate(self) -> float:
        """Fraction of rows that passed all checks. 1.0 for empty tables."""
        return self.pass_count / self.total_rows if self.total_rows else 1.0


# ---------------------------------------------------------------------------
# Internal SQL helpers
# ---------------------------------------------------------------------------


def _quote(name: str) -> str:
    """Double-quote a column name, escaping embedded double-quotes."""
    return '"' + name.replace('"', '""') + '"'


def _build_check_cases(col: ColumnContract) -> list[tuple[str, str]]:
    """Return list of (alias, CASE expression) for each constraint on col.

    Each CASE expression returns a violation string on match, NULL otherwise.
    alias is used only for clarity in the generated SQL.
    """
    q = _quote(col.name)
    cases: list[tuple[str, str]] = []

    # Required / NULL check
    if col.required:
        alias = f"{col.name}__null"
        expr = (
            f"CASE WHEN {q} IS NULL "
            f"THEN {_str_lit(col.name + ': required but NULL')} "
            f"ELSE NULL END"
        )
        cases.append((alias, expr))

    # Guard for optional columns: skip numeric/pattern checks when NULL
    not_null_guard = f"{q} IS NOT NULL AND " if not col.required else ""

    # Min check
    if col.min is not None:
        alias = f"{col.name}__min"
        threshold = col.min
        expr = (
            f"CASE WHEN {not_null_guard}{q} < {threshold} "
            f"THEN {_col_name_prefix(col.name)} || CAST({q} AS VARCHAR) || "
            f"' below minimum {threshold}' "
            f"ELSE NULL END"
        )
        cases.append((alias, expr))

    # Max check
    if col.max is not None:
        alias = f"{col.name}__max"
        threshold = col.max
        expr = (
            f"CASE WHEN {not_null_guard}{q} > {threshold} "
            f"THEN {_col_name_prefix(col.name)} || CAST({q} AS VARCHAR) || "
            f"' above maximum {threshold}' "
            f"ELSE NULL END"
        )
        cases.append((alias, expr))

    # Regex check
    if col.regex is not None:
        alias = f"{col.name}__regex"
        escaped_pattern = col.regex.replace("'", "''")
        expr = (
            f"CASE WHEN {not_null_guard}NOT regexp_matches(CAST({q} AS VARCHAR), '{escaped_pattern}') "
            f"THEN {_str_lit(col.name + ': does not match pattern /' + col.regex + '/')} "
            f"ELSE NULL END"
        )
        cases.append((alias, expr))

    # Enum check
    if col.enum is not None:
        alias = f"{col.name}__enum"
        enum_lit = ", ".join(f"'{v.replace(chr(39), chr(39)+chr(39))}'" for v in col.enum)
        allowed_display = "[" + ", ".join(col.enum) + "]"
        expr = (
            f"CASE WHEN {not_null_guard}CAST({q} AS VARCHAR) NOT IN ({enum_lit}) "
            f"THEN {_str_lit(col.name + ': ')} || '''' || CAST({q} AS VARCHAR) || '''' || "
            f"' not in allowed values {allowed_display}' "
            f"ELSE NULL END"
        )
        cases.append((alias, expr))

    return cases


def _col_name_prefix(col_name: str) -> str:
    """Return SQL string literal for 'col_name: value '."""
    return _str_lit(col_name + ": value ")


def _str_lit(s: str) -> str:
    """Return SQL single-quoted string literal with escaped single quotes."""
    return "'" + s.replace("'", "''") + "'"


# ---------------------------------------------------------------------------
# Uniqueness check (separate query)
# ---------------------------------------------------------------------------


def _find_duplicates(
    db: duckdb.DuckDBPyConnection, staging_table: str, col: ColumnContract
) -> set[str]:
    """Return set of duplicate values for a unique column (as strings).

    Queries staging table with GROUP BY to find values appearing more than once.
    """
    q = _quote(col.name)
    sql = (
        f"SELECT CAST({q} AS VARCHAR) FROM {staging_table} "
        f"WHERE {q} IS NOT NULL "
        f"GROUP BY {q} HAVING COUNT(*) > 1"
    )
    rows = db.execute(sql).fetchall()
    return {row[0] for row in rows}


# ---------------------------------------------------------------------------
# Main validate function
# ---------------------------------------------------------------------------


def validate(
    db: duckdb.DuckDBPyConnection,
    staging_table: str,
    contract: Contract,
) -> ValidationReport:
    """Validate staging_table against all contract constraints.

    Args:
        db: Open DuckDB connection containing staging_table.
        staging_table: Name of the staging table (e.g. '_pegel_staging').
        contract: Contract whose columns define constraints.

    Returns:
        ValidationReport with per-row violations.
    """
    # ---- Count rows ---------------------------------------------------------
    total_rows: int = db.execute(f"SELECT COUNT(*) FROM {staging_table}").fetchone()[0]

    if total_rows == 0:
        return ValidationReport(
            total_rows=0,
            pass_count=0,
            fail_count=0,
            violations=[],
        )

    # ---- Pre-compute uniqueness duplicate sets -----------------------------
    duplicate_sets: dict[str, set[str]] = {}
    for col in contract.columns:
        if col.unique:
            duplicate_sets[col.name] = _find_duplicates(db, staging_table, col)

    # ---- Build per-column constraint CASE expressions ---------------------
    all_cases: list[tuple[str, str, str]] = []
    # (col_name, alias, case_expr) — col_name used for violation dicts
    for col in contract.columns:
        for alias, expr in _build_check_cases(col):
            all_cases.append((col.name, alias, expr))

    # ---- Build uniqueness CASE expressions ---------------------------------
    unique_cases: list[tuple[str, str, str]] = []  # (col_name, alias, case_expr)
    for col in contract.columns:
        if col.unique and duplicate_sets[col.name]:
            q = _quote(col.name)
            dup_values_sql = ", ".join(
                f"'{v.replace(chr(39), chr(39)+chr(39))}'" for v in duplicate_sets[col.name]
            )
            alias = f"{col.name}__unique"
            expr = (
                f"CASE WHEN {q} IS NOT NULL AND CAST({q} AS VARCHAR) IN ({dup_values_sql}) "
                f"THEN {_str_lit(col.name + ': duplicate value ')} || '''' || CAST({q} AS VARCHAR) || '''' "
                f"ELSE NULL END"
            )
            unique_cases.append((col.name, alias, expr))

    # ---- Combine all cases into single SELECT ------------------------------
    all_exprs = all_cases + unique_cases

    if not all_exprs:
        # No constraints to check — all rows pass
        return ValidationReport(
            total_rows=total_rows,
            pass_count=total_rows,
            fail_count=0,
            violations=[],
        )

    select_parts = ["rowid + 1 AS row_num"]
    for _, alias, expr in all_exprs:
        select_parts.append(f"{expr} AS {_quote(alias)}")

    sql = f"SELECT {', '.join(select_parts)} FROM {staging_table} ORDER BY rowid"
    rows = db.execute(sql).fetchall()

    # ---- Collect violations ------------------------------------------------
    violations: list[dict] = []
    fail_rows: set[int] = set()

    for row in rows:
        row_num = row[0]
        # Remaining columns correspond to each expression in all_exprs
        for idx, (col_name, _, _) in enumerate(all_exprs):
            cell = row[idx + 1]  # offset by row_num
            if cell is not None:
                violations.append(
                    {"row": row_num, "column": col_name, "violation": cell}
                )
                fail_rows.add(row_num)

    fail_count = len(fail_rows)
    pass_count = total_rows - fail_count

    return ValidationReport(
        total_rows=total_rows,
        pass_count=pass_count,
        fail_count=fail_count,
        violations=violations,
    )
