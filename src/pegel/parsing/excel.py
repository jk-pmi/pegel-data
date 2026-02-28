"""Excel parsing — DuckDB primary + openpyxl fallback.

parse_excel(path, db) -> ParseResult
    Primary path: DuckDB read_xlsx (6-8x faster for clean tabular sheets).
    Fallback path: openpyxl with explicit merged-cell unmerging + header
    row detection heuristic.

    Routing logic:
      1. Quick merged-cell pre-scan via openpyxl (read_only=True, lightweight).
      2. If merged cells found → openpyxl fallback (merged cells break DuckDB
         header extraction).
      3. If no merged cells → try DuckDB read_xlsx.
      4. If DuckDB fails for any reason → openpyxl fallback.

    Per RESEARCH.md anti-pattern: always unmerge cells explicitly before
    reading; never skip None cells (they represent merged cell continuations).
    Per CONTEXT.md "best guess + warn": always pick most likely header row
    and emit a clear, actionable warning.
"""

from __future__ import annotations

from pathlib import Path

import duckdb
import openpyxl

from pegel.parsing import ParseResult
from pegel.parsing.header import detect_header_row


def parse_excel(path: Path, db: duckdb.DuckDBPyConnection) -> ParseResult:
    """Parse an Excel (.xlsx) file and return a ParseResult.

    Args:
        path: Path to the .xlsx file.
        db:   Open DuckDB connection (used for the primary read_xlsx path).

    Returns:
        ParseResult with headers, row_count, header_row (0-indexed),
        used_fallback flag, and any warnings emitted during parsing.
    """
    path = Path(path)
    warnings: list[str] = []

    # --- Quick merged-cell pre-scan via ZIP/XML (lightweight, no cell data) -
    # ReadOnlyWorksheet doesn't expose merged_cells; checking the raw XML is
    # the fastest reliable method — just looks for '<mergeCell' in the XML.
    try:
        import zipfile
        with zipfile.ZipFile(str(path)) as zf:
            # Active sheet is typically sheet1.xml; check all sheet XMLs
            sheet_names = [n for n in zf.namelist() if n.startswith("xl/worksheets/sheet")]
            has_merges = False
            for sheet_name in sheet_names:
                sheet_xml = zf.read(sheet_name).decode("utf-8", errors="replace")
                if "<mergeCell" in sheet_xml:
                    has_merges = True
                    break
    except Exception:
        # Not a valid xlsx (zipfile), or can't read — skip to DuckDB/fallback
        has_merges = False

    if has_merges:
        warnings.append(
            "Merged cells detected — using openpyxl fallback parser. "
            "Merged header values will be forward-filled."
        )
        return _parse_with_openpyxl(path, warnings)

    # --- Try DuckDB primary path -------------------------------------------
    try:
        return _parse_with_duckdb(path, db, warnings)
    except Exception as exc:
        warnings.append(
            f"DuckDB Excel reader failed ({exc}). Falling back to openpyxl."
        )
        return _parse_with_openpyxl(path, warnings)


def _parse_with_duckdb(
    path: Path, db: duckdb.DuckDBPyConnection, warnings: list[str]
) -> ParseResult:
    """Parse xlsx via DuckDB read_xlsx (primary path).

    Uses all_varchar=true for safe initial header extraction, then a separate
    COUNT(*) query for row count.

    DuckDB's read_xlsx infers the sheet range starting from the first non-empty
    row. For sheets with title rows above the header (e.g. "Monthly Sales Report"
    in A1), read_xlsx returns a single column named after the title text.

    Detection: if read_xlsx returns a single-column result whose header looks
    like title text (contains spaces, not a typical identifier), trigger the
    openpyxl fallback to detect the true header row.
    """
    path_str = str(path).replace("'", "''")

    rel = db.execute(
        f"SELECT * FROM read_xlsx('{path_str}', header=true, all_varchar=true) LIMIT 0"
    )
    headers = [desc[0] for desc in rel.description]

    # Heuristic: single column with spaces → looks like a title row was picked up
    if len(headers) == 1 and " " in headers[0]:
        raise ValueError(
            f"DuckDB detected single column '{headers[0]}' — likely a title row. "
            "Routing to openpyxl for header detection."
        )

    count_rel = db.execute(
        f"SELECT COUNT(*) FROM read_xlsx('{path_str}', header=true)"
    )
    row_count = count_rel.fetchone()[0]

    return ParseResult(
        headers=headers,
        header_row=0,
        row_count=row_count,
        used_fallback=False,
        warnings=warnings,
    )


def _parse_with_openpyxl(path: Path, warnings: list[str]) -> ParseResult:
    """Parse xlsx via openpyxl (fallback path).

    Handles:
    - Merged cell unmerging (forward-fill anchor value across entire range)
    - Header row detection via detect_header_row heuristic
    - Row count computation (max_row - header_row - 1)

    Per anti-pattern warning: NEVER skip None cells after unmerging — always
    unmerge explicitly first to avoid ghost columns.
    """
    wb = openpyxl.load_workbook(str(path), data_only=True)
    ws = wb.active

    # Unmerge all merged cells, forward-filling the anchor value
    for merge_range in list(ws.merged_cells.ranges):
        top_left_value = ws.cell(merge_range.min_row, merge_range.min_col).value
        ws.unmerge_cells(str(merge_range))
        for row in ws.iter_rows(
            min_row=merge_range.min_row,
            max_row=merge_range.max_row,
            min_col=merge_range.min_col,
            max_col=merge_range.max_col,
        ):
            for cell in row:
                cell.value = top_left_value

    # Detect header row using heuristic
    header_row_idx = detect_header_row(ws, warnings)

    # Extract headers from detected row (openpyxl is 1-indexed)
    header_row = ws[header_row_idx + 1]
    headers = [str(cell.value) for cell in header_row if cell.value is not None]

    # Row count = total rows - header row - rows above header
    row_count = ws.max_row - header_row_idx - 1

    wb.close()

    return ParseResult(
        headers=headers,
        header_row=header_row_idx,
        row_count=row_count,
        used_fallback=True,
        warnings=warnings,
    )
