"""Unit tests for the validation engine (validate.py).

Each test creates an in-memory DuckDB, creates a staging table with test data,
builds a Contract with specific constraint configurations, and calls validate().
"""

from __future__ import annotations

import duckdb
import pytest

from pegel.contracts.models import ColumnContract, ColumnType, Contract, TargetSpec
from pegel.pipeline.validate import ValidationReport, validate


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _target() -> TargetSpec:
    return TargetSpec(table="test.output", mode="append", connection="local", warehouse="duckdb")


def _contract(*columns: ColumnContract) -> Contract:
    return Contract(name="test_contract", version=1, target=_target(), columns=list(columns))


def _col(name: str, col_type: ColumnType = ColumnType.STRING, **kwargs) -> ColumnContract:
    data = {"name": name, "type": col_type, **kwargs}
    if col_type == ColumnType.ENUM and "enum" not in kwargs:
        data["enum"] = ["A", "B", "C"]
    return ColumnContract(**data)


def _setup_staging(db: duckdb.DuckDBPyConnection, ddl: str, rows: list[tuple]) -> None:
    """Create _pegel_staging with given DDL and insert rows."""
    db.execute(f"CREATE TABLE _pegel_staging ({ddl})")
    if rows:
        placeholders = ", ".join(["?" for _ in rows[0]])
        for row in rows:
            db.execute(f"INSERT INTO _pegel_staging VALUES ({placeholders})", row)


# ---------------------------------------------------------------------------
# Test 1: All-valid data — pass_rate 1.0, no violations
# ---------------------------------------------------------------------------

def test_all_valid_data(in_memory_db):
    """All rows pass all constraints -> pass_rate 1.0, empty violations."""
    _setup_staging(
        in_memory_db,
        "region VARCHAR, revenue_eur DOUBLE, report_date DATE",
        [
            ("North", 100.0, "2024-01-01"),
            ("South", 200.0, "2024-01-02"),
        ],
    )
    contract = _contract(
        _col("region", ColumnType.STRING, required=True),
        _col("revenue_eur", ColumnType.FLOAT, required=True, min=0.0, max=1000.0),
        _col("report_date", ColumnType.DATE, required=True),
    )
    report = validate(in_memory_db, "_pegel_staging", contract)

    assert report.total_rows == 2
    assert report.pass_count == 2
    assert report.fail_count == 0
    assert report.pass_rate == 1.0
    assert report.violations == []


# ---------------------------------------------------------------------------
# Test 2: Required NULL violation
# ---------------------------------------------------------------------------

def test_required_null_violation(in_memory_db):
    """A required column with NULL triggers 'required but NULL' violation."""
    _setup_staging(
        in_memory_db,
        "region VARCHAR",
        [("North",), (None,)],
    )
    contract = _contract(_col("region", ColumnType.STRING, required=True))
    report = validate(in_memory_db, "_pegel_staging", contract)

    assert report.total_rows == 2
    assert report.pass_count == 1
    assert report.fail_count == 1
    assert report.pass_rate == 0.5
    assert len(report.violations) == 1
    v = report.violations[0]
    assert v["row"] == 2  # 1-based
    assert v["column"] == "region"
    assert "required but NULL" in v["violation"]


# ---------------------------------------------------------------------------
# Test 3: Min violation — value below minimum
# ---------------------------------------------------------------------------

def test_min_violation(in_memory_db):
    """Value below min triggers 'below minimum' violation."""
    _setup_staging(
        in_memory_db,
        "score DOUBLE",
        [(5.0,), (50.0,)],
    )
    contract = _contract(_col("score", ColumnType.FLOAT, required=True, min=10.0))
    report = validate(in_memory_db, "_pegel_staging", contract)

    assert report.fail_count == 1
    assert len(report.violations) == 1
    v = report.violations[0]
    assert v["row"] == 1
    assert v["column"] == "score"
    assert "below minimum" in v["violation"]
    assert "10" in v["violation"]


# ---------------------------------------------------------------------------
# Test 4: Max violation — value above maximum
# ---------------------------------------------------------------------------

def test_max_violation(in_memory_db):
    """Value above max triggers 'above maximum' violation."""
    _setup_staging(
        in_memory_db,
        "score DOUBLE",
        [(150.0,), (50.0,)],
    )
    contract = _contract(_col("score", ColumnType.FLOAT, required=True, max=100.0))
    report = validate(in_memory_db, "_pegel_staging", contract)

    assert report.fail_count == 1
    assert len(report.violations) == 1
    v = report.violations[0]
    assert v["row"] == 1
    assert v["column"] == "score"
    assert "above maximum" in v["violation"]
    assert "100" in v["violation"]


# ---------------------------------------------------------------------------
# Test 5: Regex violation — value not matching pattern
# ---------------------------------------------------------------------------

def test_regex_violation(in_memory_db):
    """Value not matching regex triggers 'does not match pattern' violation."""
    _setup_staging(
        in_memory_db,
        "code VARCHAR",
        [("AB",), ("abc",)],
    )
    contract = _contract(_col("code", ColumnType.STRING, required=True, regex="^[A-Z]{2}$"))
    report = validate(in_memory_db, "_pegel_staging", contract)

    assert report.fail_count == 1
    assert len(report.violations) == 1
    v = report.violations[0]
    assert v["row"] == 2
    assert v["column"] == "code"
    assert "does not match pattern" in v["violation"]
    assert "[A-Z]{2}" in v["violation"]


# ---------------------------------------------------------------------------
# Test 6: Enum violation — value not in allowed list
# ---------------------------------------------------------------------------

def test_enum_violation(in_memory_db):
    """Value not in enum list triggers 'not in allowed values' violation."""
    _setup_staging(
        in_memory_db,
        "status VARCHAR",
        [("A",), ("X",)],
    )
    contract = _contract(
        ColumnContract(name="status", type=ColumnType.ENUM, required=True, enum=["A", "B", "C"])
    )
    report = validate(in_memory_db, "_pegel_staging", contract)

    assert report.fail_count == 1
    assert len(report.violations) == 1
    v = report.violations[0]
    assert v["row"] == 2
    assert v["column"] == "status"
    assert "not in allowed values" in v["violation"]
    assert "X" in v["violation"]


# ---------------------------------------------------------------------------
# Test 7: Uniqueness violation — duplicate values in unique column
# ---------------------------------------------------------------------------

def test_unique_violation(in_memory_db):
    """Duplicate values in a unique column triggers 'duplicate value' violation."""
    _setup_staging(
        in_memory_db,
        "code VARCHAR",
        [("ABC",), ("DEF",), ("ABC",)],
    )
    contract = _contract(_col("code", ColumnType.STRING, required=True, unique=True))
    report = validate(in_memory_db, "_pegel_staging", contract)

    assert report.fail_count == 2  # Both rows with "ABC" are violations
    violation_cols = [v["column"] for v in report.violations]
    assert all(c == "code" for c in violation_cols)
    violation_texts = [v["violation"] for v in report.violations]
    assert all("duplicate value" in t for t in violation_texts)
    assert all("ABC" in t for t in violation_texts)


# ---------------------------------------------------------------------------
# Test 8: Multiple violations on same row
# ---------------------------------------------------------------------------

def test_multiple_violations_same_row(in_memory_db):
    """Multiple constraint failures on one row are all captured."""
    _setup_staging(
        in_memory_db,
        "code VARCHAR, score DOUBLE",
        [
            ("AB", 50.0),   # valid
            ("abc", 150.0), # regex + max violation
        ],
    )
    contract = _contract(
        _col("code", ColumnType.STRING, required=True, regex="^[A-Z]{2}$"),
        _col("score", ColumnType.FLOAT, required=True, max=100.0),
    )
    report = validate(in_memory_db, "_pegel_staging", contract)

    assert report.fail_count == 1
    assert report.total_rows == 2
    # The failing row should have 2 violation entries (one per failing column)
    row2_violations = [v for v in report.violations if v["row"] == 2]
    assert len(row2_violations) == 2
    violation_cols = {v["column"] for v in row2_violations}
    assert "code" in violation_cols
    assert "score" in violation_cols


# ---------------------------------------------------------------------------
# Test 9: Optional column with NULL — no violation
# ---------------------------------------------------------------------------

def test_optional_null_no_violation(in_memory_db):
    """required=False column with NULL should NOT trigger violation."""
    _setup_staging(
        in_memory_db,
        "name VARCHAR, notes VARCHAR",
        [("Alice", None), ("Bob", "some note")],
    )
    contract = _contract(
        _col("name", ColumnType.STRING, required=True),
        _col("notes", ColumnType.STRING, required=False),
    )
    report = validate(in_memory_db, "_pegel_staging", contract)

    assert report.pass_rate == 1.0
    assert report.violations == []


# ---------------------------------------------------------------------------
# Test 10: Empty staging table — total_rows=0, pass_rate=1.0
# ---------------------------------------------------------------------------

def test_empty_table(in_memory_db):
    """Empty staging table -> total_rows=0, pass_rate=1.0."""
    _setup_staging(
        in_memory_db,
        "region VARCHAR",
        [],
    )
    contract = _contract(_col("region", ColumnType.STRING, required=True))
    report = validate(in_memory_db, "_pegel_staging", contract)

    assert report.total_rows == 0
    assert report.pass_count == 0
    assert report.fail_count == 0
    assert report.pass_rate == 1.0
    assert report.violations == []


# ---------------------------------------------------------------------------
# Test 11: ValidationReport type and attribute checks
# ---------------------------------------------------------------------------

def test_validation_report_attributes(in_memory_db):
    """ValidationReport dataclass has required attributes."""
    _setup_staging(in_memory_db, "col VARCHAR", [("value",)])
    contract = _contract(_col("col", ColumnType.STRING))
    report = validate(in_memory_db, "_pegel_staging", contract)

    assert isinstance(report, ValidationReport)
    assert hasattr(report, "total_rows")
    assert hasattr(report, "pass_count")
    assert hasattr(report, "fail_count")
    assert hasattr(report, "violations")
    assert hasattr(report, "pass_rate")


# ---------------------------------------------------------------------------
# Test 12: Optional column with NULL does NOT trigger min/max/regex/enum checks
# ---------------------------------------------------------------------------

def test_optional_null_skips_constraints(in_memory_db):
    """NULL in optional column should not trigger min/max/regex/enum violations."""
    _setup_staging(
        in_memory_db,
        "score DOUBLE, code VARCHAR",
        [(None, None)],
    )
    contract = _contract(
        _col("score", ColumnType.FLOAT, required=False, min=0.0, max=100.0),
        _col("code", ColumnType.STRING, required=False, regex="^[A-Z]+$"),
    )
    report = validate(in_memory_db, "_pegel_staging", contract)

    assert report.pass_rate == 1.0
    assert report.violations == []


# ---------------------------------------------------------------------------
# Test 13: Min violation message format
# ---------------------------------------------------------------------------

def test_min_violation_message_format(in_memory_db):
    """Min violation message includes value and minimum threshold."""
    _setup_staging(in_memory_db, "amount DOUBLE", [(3.0,)])
    contract = _contract(_col("amount", ColumnType.FLOAT, required=True, min=10.0))
    report = validate(in_memory_db, "_pegel_staging", contract)

    v = report.violations[0]
    # Message: "amount: value 3.0 below minimum 10.0"
    assert "3" in v["violation"]
    assert "10" in v["violation"]
    assert "below minimum" in v["violation"]


# ---------------------------------------------------------------------------
# Test 14: Max violation message format
# ---------------------------------------------------------------------------

def test_max_violation_message_format(in_memory_db):
    """Max violation message includes value and maximum threshold."""
    _setup_staging(in_memory_db, "amount DOUBLE", [(200.0,)])
    contract = _contract(_col("amount", ColumnType.FLOAT, required=True, max=100.0))
    report = validate(in_memory_db, "_pegel_staging", contract)

    v = report.violations[0]
    # Message: "amount: value 200.0 above maximum 100.0"
    assert "200" in v["violation"]
    assert "100" in v["violation"]
    assert "above maximum" in v["violation"]
