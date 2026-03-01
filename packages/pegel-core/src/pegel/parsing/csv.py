"""CSV parsing via DuckDB auto_detect.

parse_csv(path, db) -> ParseResult
    DuckDB's built-in CSV sniffer automatically detects delimiter, quoting,
    encoding, header position, and data types. all_varchar=true is used for
    the initial header extraction so all values are returned as strings
    (type inference is deferred to contract validation / recipe stage).

    Row count is computed via a separate COUNT(*) query (more reliable than
    reading all rows and counting in Python).
"""

from __future__ import annotations

from pathlib import Path

import duckdb

from pegel.parsing import ParseResult


def parse_csv(path: Path, db: duckdb.DuckDBPyConnection) -> ParseResult:
    """Parse a CSV file and return a ParseResult.

    Uses DuckDB's auto_detect=true to handle delimiter, quoting, encoding,
    and header detection automatically. Supports semicolon-delimited files
    with German headers (UTF-8 encoding) as well as standard comma-delimited
    files.

    Args:
        path: Path to the CSV file.
        db:   Open DuckDB connection.

    Returns:
        ParseResult with headers, row_count=N, header_row=0, used_fallback=False.
    """
    path = Path(path)
    path_str = str(path).replace("'", "''")

    # Extract column names via LIMIT 0 (no data scan needed for headers)
    rel = db.execute(
        f"SELECT * FROM read_csv('{path_str}', auto_detect=true, all_varchar=true) LIMIT 0"
    )
    headers = [desc[0] for desc in rel.description]

    # Separate COUNT query for row count
    count_rel = db.execute(
        f"SELECT COUNT(*) FROM read_csv('{path_str}', auto_detect=true)"
    )
    row_count = count_rel.fetchone()[0]

    return ParseResult(
        headers=headers,
        header_row=0,
        row_count=row_count,
        used_fallback=False,
        warnings=[],
    )
