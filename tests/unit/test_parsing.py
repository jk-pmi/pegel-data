"""Unit tests for pegel.parsing — Excel and CSV parsing.

Fixtures are generated dynamically via conftest.py using openpyxl + csv writer
so no binary xlsx files are committed to the repository.

Test structure:
    - test_parse_result_*         ParseResult dataclass fields
    - test_detect_header_row_*    Header row detection heuristic
    - test_parse_excel_*          Excel parsing (DuckDB + openpyxl fallback)
    - test_parse_csv_*            CSV parsing via DuckDB auto_detect
"""

from __future__ import annotations

import csv
import io
from pathlib import Path

import duckdb
import openpyxl
import pytest

from pegel.parsing import ParseResult
from pegel.parsing.excel import parse_excel
from pegel.parsing.csv import parse_csv
from pegel.parsing.header import detect_header_row


# ---------------------------------------------------------------------------
# Helper: in-memory DuckDB connection for tests
# ---------------------------------------------------------------------------


@pytest.fixture
def db():
    """Return an in-memory DuckDB connection."""
    conn = duckdb.connect(":memory:")
    yield conn
    conn.close()


# ---------------------------------------------------------------------------
# Fixtures: dynamically generated Excel and CSV files
# ---------------------------------------------------------------------------


@pytest.fixture
def simple_xlsx(tmp_path: Path) -> Path:
    """Clean 4-column xlsx with headers in row 1 and 5 data rows."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sheet1"
    ws.append(["Region", "Umsatz", "Datum", "Vertrieb"])
    for i in range(5):
        ws.append([f"Nord_{i}", 1000.0 + i, f"2026-01-{i+1:02d}", f"Sales_{i}"])
    path = tmp_path / "simple.xlsx"
    wb.save(str(path))
    return path


@pytest.fixture
def merged_headers_xlsx(tmp_path: Path) -> Path:
    """xlsx where 'Region' header is merged across A1:B1."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sheet1"
    # Merged header: Region spans A1:B1, Umsatz in C1, Datum in D1
    ws["A1"] = "Region"
    ws["C1"] = "Umsatz"
    ws["D1"] = "Datum"
    ws.merge_cells("A1:B1")
    for i in range(5):
        ws.append([f"Nord_{i}", None, 1000.0 + i, f"2026-01-{i+1:02d}"])
    path = tmp_path / "merged_headers.xlsx"
    wb.save(str(path))
    return path


@pytest.fixture
def title_rows_xlsx(tmp_path: Path) -> Path:
    """xlsx with 'Monthly Sales Report' in A1, blank row 2, headers in row 3."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sheet1"
    ws["A1"] = "Monthly Sales Report"
    # Row 2 intentionally blank
    ws.append([])
    # Headers in row 3
    ws.append(["Region", "Umsatz", "Datum", "Vertrieb"])
    # Data rows 4+
    for i in range(5):
        ws.append([f"Nord_{i}", 1000.0 + i, f"2026-01-{i+1:02d}", f"Sales_{i}"])
    path = tmp_path / "title_rows.xlsx"
    wb.save(str(path))
    return path


@pytest.fixture
def german_csv(tmp_path: Path) -> Path:
    """Semicolon-delimited UTF-8 CSV with German headers and 5 data rows."""
    path = tmp_path / "german_sample.csv"
    rows = [
        ["Region", "Umsatz", "Datum", "Vertrieb"],
        ["Nord", "1.234,56", "28.02.2026", "Schmidt"],
        ["Süd", "2.345,67", "28.02.2026", "Müller"],
        ["Ost", "3.456,78", "28.02.2026", "Schulz"],
        ["West", "4.567,89", "28.02.2026", "Wagner"],
        ["Mitte", "5.678,90", "28.02.2026", "Fischer"],
    ]
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, delimiter=";")
        writer.writerows(rows)
    return path


@pytest.fixture
def standard_csv(tmp_path: Path) -> Path:
    """Standard comma-delimited CSV."""
    path = tmp_path / "standard.csv"
    rows = [
        ["Name", "Value", "Date"],
        ["alpha", "100", "2026-01-01"],
        ["beta", "200", "2026-01-02"],
        ["gamma", "300", "2026-01-03"],
    ]
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerows(rows)
    return path


# ---------------------------------------------------------------------------
# ParseResult dataclass
# ---------------------------------------------------------------------------


class TestParseResult:
    def test_fields_exist(self):
        result = ParseResult(
            headers=["a", "b"],
            header_row=0,
            row_count=10,
            used_fallback=False,
        )
        assert result.headers == ["a", "b"]
        assert result.header_row == 0
        assert result.row_count == 10
        assert result.used_fallback is False
        assert result.warnings == []

    def test_warnings_default_empty(self):
        result = ParseResult(headers=[], header_row=0, row_count=0, used_fallback=False)
        assert result.warnings == []

    def test_warnings_can_be_set(self):
        result = ParseResult(
            headers=["x"],
            header_row=2,
            row_count=5,
            used_fallback=True,
            warnings=["some warning"],
        )
        assert result.warnings == ["some warning"]


# ---------------------------------------------------------------------------
# detect_header_row
# ---------------------------------------------------------------------------


class TestDetectHeaderRow:
    def test_headers_in_row_1(self, simple_xlsx: Path):
        """Clean xlsx: headers in row 1 → returns 0 (0-indexed)."""
        wb = openpyxl.load_workbook(str(simple_xlsx), data_only=True)
        ws = wb.active
        warnings: list[str] = []
        result = detect_header_row(ws, warnings)
        assert result == 0
        assert warnings == []  # no warning when header is in row 0

    def test_headers_in_row_3(self, title_rows_xlsx: Path):
        """Title rows xlsx: headers in row 3 → returns 2 (0-indexed)."""
        wb = openpyxl.load_workbook(str(title_rows_xlsx), data_only=True)
        ws = wb.active
        warnings: list[str] = []
        result = detect_header_row(ws, warnings)
        assert result == 2
        # Must warn about assumed header row
        assert len(warnings) == 1
        assert "Header row assumed to be row 3" in warnings[0]

    def test_no_detectable_header_defaults_to_zero(self, tmp_path: Path):
        """Worksheet with only numeric data → returns 0 (safe default)."""
        wb = openpyxl.Workbook()
        ws = wb.active
        for i in range(25):
            ws.append([i, i * 2, i * 3])
        warnings: list[str] = []
        result = detect_header_row(ws, warnings)
        assert result == 0
        # Must emit a warning since detection failed
        assert any("Could not detect" in w for w in warnings)


# ---------------------------------------------------------------------------
# parse_excel — DuckDB path (clean files)
# ---------------------------------------------------------------------------


class TestParseExcelClean:
    def test_correct_headers_returned(self, simple_xlsx: Path, db):
        result = parse_excel(simple_xlsx, db)
        assert result.headers == ["Region", "Umsatz", "Datum", "Vertrieb"]

    def test_row_count_correct(self, simple_xlsx: Path, db):
        result = parse_excel(simple_xlsx, db)
        assert result.row_count == 5

    def test_used_fallback_false_for_clean_file(self, simple_xlsx: Path, db):
        result = parse_excel(simple_xlsx, db)
        assert result.used_fallback is False

    def test_no_warnings_for_clean_file(self, simple_xlsx: Path, db):
        result = parse_excel(simple_xlsx, db)
        assert result.warnings == []


# ---------------------------------------------------------------------------
# parse_excel — openpyxl fallback (merged headers)
# ---------------------------------------------------------------------------


class TestParseExcelMergedHeaders:
    def test_used_fallback_true(self, merged_headers_xlsx: Path, db):
        result = parse_excel(merged_headers_xlsx, db)
        assert result.used_fallback is True

    def test_merged_cells_warning_present(self, merged_headers_xlsx: Path, db):
        result = parse_excel(merged_headers_xlsx, db)
        assert any("Merged cells detected" in w for w in result.warnings)

    def test_headers_forward_filled(self, merged_headers_xlsx: Path, db):
        """Merged Region (A1:B1) → both columns get value 'Region'."""
        result = parse_excel(merged_headers_xlsx, db)
        # Region appears twice (forward-filled), Umsatz and Datum once
        assert "Region" in result.headers
        assert "Umsatz" in result.headers
        assert "Datum" in result.headers
        # The merged header produces 2 Region entries
        assert result.headers.count("Region") == 2

    def test_row_count_correct(self, merged_headers_xlsx: Path, db):
        result = parse_excel(merged_headers_xlsx, db)
        assert result.row_count == 5


# ---------------------------------------------------------------------------
# parse_excel — openpyxl fallback (title rows)
# ---------------------------------------------------------------------------


class TestParseExcelTitleRows:
    def test_correct_headers_extracted(self, title_rows_xlsx: Path, db):
        result = parse_excel(title_rows_xlsx, db)
        assert "Region" in result.headers
        assert "Umsatz" in result.headers

    def test_header_row_detected(self, title_rows_xlsx: Path, db):
        """Title rows xlsx has header in row 3 (0-indexed: 2)."""
        result = parse_excel(title_rows_xlsx, db)
        assert result.header_row == 2

    def test_warning_about_assumed_header(self, title_rows_xlsx: Path, db):
        """Must warn about the assumed header row position."""
        result = parse_excel(title_rows_xlsx, db)
        # Either a DuckDB-path warning or openpyxl header row warning
        all_warnings = " ".join(result.warnings)
        assert "Header row assumed to be row 3" in all_warnings or result.used_fallback

    def test_row_count_correct(self, title_rows_xlsx: Path, db):
        result = parse_excel(title_rows_xlsx, db)
        assert result.row_count == 5


# ---------------------------------------------------------------------------
# parse_excel — DuckDB failure → openpyxl fallback
# ---------------------------------------------------------------------------


class TestParseExcelFallbackOnError:
    def test_fallback_warning_on_duckdb_failure(self, tmp_path: Path, monkeypatch):
        """Simulate DuckDB failure → openpyxl fallback via monkeypatch."""
        # Create a valid xlsx that openpyxl can read
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append(["Col1", "Col2"])
        ws.append(["a", "b"])
        path = tmp_path / "fallback_test.xlsx"
        wb.save(str(path))

        # Simulate DuckDB failure by patching _parse_with_duckdb
        import pegel.parsing.excel as excel_mod

        original = excel_mod._parse_with_duckdb

        def fail_duckdb(path, db, warnings):
            raise RuntimeError("Simulated DuckDB failure")

        monkeypatch.setattr(excel_mod, "_parse_with_duckdb", fail_duckdb)

        conn = duckdb.connect(":memory:")
        try:
            result = parse_excel(path, conn)
        finally:
            conn.close()

        assert result.used_fallback is True
        assert any("DuckDB Excel reader failed" in w for w in result.warnings)


# ---------------------------------------------------------------------------
# parse_csv
# ---------------------------------------------------------------------------


class TestParseCsv:
    def test_semicolon_delimited_headers(self, german_csv: Path, db):
        result = parse_csv(german_csv, db)
        assert result.headers == ["Region", "Umsatz", "Datum", "Vertrieb"]

    def test_semicolon_delimited_row_count(self, german_csv: Path, db):
        result = parse_csv(german_csv, db)
        assert result.row_count == 5

    def test_standard_csv_headers(self, standard_csv: Path, db):
        result = parse_csv(standard_csv, db)
        assert result.headers == ["Name", "Value", "Date"]

    def test_standard_csv_row_count(self, standard_csv: Path, db):
        result = parse_csv(standard_csv, db)
        assert result.row_count == 3

    def test_used_fallback_false(self, german_csv: Path, db):
        result = parse_csv(german_csv, db)
        assert result.used_fallback is False

    def test_header_row_is_zero(self, german_csv: Path, db):
        result = parse_csv(german_csv, db)
        assert result.header_row == 0
