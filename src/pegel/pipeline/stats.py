"""Source column statistics computation for AI recipe generation.

Reads a source CSV file using DuckDB and computes per-column statistics
that are used to build the context prompt for AI recipe generation.

Public API
----------
compute_column_stats(db, source_path) -> list[dict]
"""

from __future__ import annotations

import re
from pathlib import Path

import duckdb


# ── Format detection patterns ─────────────────────────────────────────────────

# German date: dd.mm.yyyy (e.g. 15.03.2024)
_DATE_PATTERN = re.compile(r"^\d{2}\.\d{2}\.\d{4}$")

# German number: optional thousands dot, comma decimal (e.g. 1.234,56 or 789,00 or 0,99)
_GERMAN_NUMBER_PATTERN = re.compile(r"^\d{1,3}(\.\d{3})*,\d+$")


def _detect_format(sample_values: list[str]) -> str:
    """Detect the predominant format of a column based on sample values.

    Checks for:
    - dd.mm.yyyy date format -> "date_dd.mm.yyyy"
    - German number format (1.234,56) -> "german_number"
    - Fallback -> "text"

    Parameters
    ----------
    sample_values:
        List of non-null distinct string values sampled from the column.

    Returns
    -------
    str
        A format label string.
    """
    if not sample_values:
        return "unknown"

    # Check date pattern: all samples match dd.mm.yyyy
    if all(_DATE_PATTERN.match(v) for v in sample_values):
        return "date_dd.mm.yyyy"

    # Check German number: majority match N.NNN,NN
    german_matches = sum(1 for v in sample_values if _GERMAN_NUMBER_PATTERN.match(v))
    if german_matches > 0 and german_matches >= len(sample_values) / 2:
        return "german_number"

    return "text"


def compute_column_stats(
    db: duckdb.DuckDBPyConnection,
    source_path: Path,
) -> list[dict]:
    """Compute per-column statistics for a source CSV file.

    Reads the source file using DuckDB's read_csv with all_varchar=true
    to avoid type-inference interference, then computes aggregate statistics
    for each column.

    Parameters
    ----------
    db:
        Open DuckDB connection (used for executing queries).
    source_path:
        Path to the source CSV file.

    Returns
    -------
    list[dict]
        One dict per column with keys:
        - name: column name as read from source
        - null_rate: fraction of rows where value is NULL or empty (0.0-1.0)
        - unique_count: number of distinct non-null values
        - total_count: total number of rows (excluding header)
        - sample_values: up to 5 distinct non-null values as strings
        - detected_format: "text", "date_dd.mm.yyyy", "german_number", or "unknown"
    """
    source_str = str(source_path)

    # Create a temp view so we can introspect column names
    temp_view = "_pegel_stats_source"
    db.execute(
        f"CREATE OR REPLACE VIEW {temp_view} AS "
        f"SELECT * FROM read_csv('{source_str}', all_varchar=true, auto_detect=true)"
    )

    # Get column names from the view
    col_info = db.execute(f"DESCRIBE {temp_view}").fetchall()
    column_names = [row[0] for row in col_info]

    stats: list[dict] = []

    for col_name in column_names:
        safe = col_name.replace('"', '""')
        quoted = f'"{safe}"'

        # Aggregate query: total rows, non-null count, distinct count
        # Treat empty strings as null for null_rate computation
        agg_row = db.execute(
            f"SELECT "
            f"  COUNT(*) AS total, "
            f"  COUNT(CASE WHEN {quoted} IS NOT NULL AND {quoted} != '' THEN 1 END) AS non_null_count, "
            f"  COUNT(DISTINCT CASE WHEN {quoted} IS NOT NULL AND {quoted} != '' THEN {quoted} END) AS unique_count "
            f"FROM {temp_view}"
        ).fetchone()

        total_count = agg_row[0]
        non_null_count = agg_row[1]
        unique_count = agg_row[2]
        null_count = total_count - non_null_count
        null_rate = null_count / total_count if total_count > 0 else 0.0

        # Sample up to 5 distinct non-null, non-empty values
        sample_rows = db.execute(
            f"SELECT DISTINCT {quoted} FROM {temp_view} "
            f"WHERE {quoted} IS NOT NULL AND {quoted} != '' "
            f"LIMIT 5"
        ).fetchall()
        sample_values = [row[0] for row in sample_rows]

        detected_format = _detect_format(sample_values)

        stats.append(
            {
                "name": col_name,
                "null_rate": null_rate,
                "unique_count": unique_count,
                "total_count": total_count,
                "sample_values": sample_values,
                "detected_format": detected_format,
            }
        )

    # Clean up temp view
    db.execute(f"DROP VIEW IF EXISTS {temp_view}")

    return stats
