"""pegel.parsing — Excel and CSV parsing with header detection.

Public API:
    ParseResult  — dataclass returned by all parsers
    parse_excel  — DuckDB primary + openpyxl fallback for .xlsx files
    parse_csv    — DuckDB auto_detect for .csv files
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class ParseResult:
    """Result of parsing a source file (Excel or CSV).

    Attributes:
        headers:      Column names as extracted from the file (in order).
        header_row:   0-indexed row number of the detected header row.
        row_count:    Number of data rows (excluding the header row).
        used_fallback: True when the openpyxl fallback parser was used instead
                       of DuckDB's native read_xlsx.
        warnings:     Human-readable warnings about assumptions made during
                      parsing (e.g. "Merged cells detected", "Header row assumed
                      to be row 4").
    """

    headers: list[str]
    header_row: int
    row_count: int
    used_fallback: bool
    warnings: list[str] = field(default_factory=list)
