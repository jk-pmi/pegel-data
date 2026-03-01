"""Unit tests for the fingerprint engine.

TDD RED phase: all tests written before implementation exists.

Tests use in-memory DuckDB connections to isolate from filesystem state.
"""

from __future__ import annotations

import duckdb
import pytest

from pegel.contracts.models import ColumnContract, ColumnType, Contract, TargetSpec


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def make_db() -> duckdb.DuckDBPyConnection:
    """Return a fresh in-memory DuckDB connection."""
    return duckdb.connect(":memory:")


def make_contract(
    name: str = "test_contract",
    columns: list[dict] | None = None,
) -> Contract:
    """Build a minimal Contract for fingerprint tests."""
    if columns is None:
        columns = [{"name": "revenue", "type": "float"}]
    return Contract.model_validate(
        {
            "name": name,
            "target": {"table": "sales.report"},
            "columns": columns,
        }
    )


def create_staging_table(db: duckdb.DuckDBPyConnection, rows: list[dict], table: str = "_pegel_staging") -> None:
    """Create a staging table in db with the given rows (list of dicts)."""
    if not rows:
        db.execute(f"CREATE TABLE {table} (dummy VARCHAR)")
        return
    keys = list(rows[0].keys())
    col_defs = ", ".join(f'"{k}" VARCHAR' for k in keys)
    db.execute(f"CREATE TABLE {table} ({col_defs})")
    for row in rows:
        placeholders = ", ".join(["?"] * len(keys))
        values = [str(row[k]) if row[k] is not None else None for k in keys]
        db.execute(f"INSERT INTO {table} VALUES ({placeholders})", values)


# ---------------------------------------------------------------------------
# DDL / ensure_fingerprint_table
# ---------------------------------------------------------------------------


def test_ensure_fingerprint_table_creates_table():
    """ensure_fingerprint_table creates pegel_fingerprints in DuckDB."""
    from pegel.pipeline.fingerprint import ensure_fingerprint_table

    db = make_db()
    ensure_fingerprint_table(db)

    tables = db.execute(
        "SELECT table_name FROM information_schema.tables WHERE table_name = 'pegel_fingerprints'"
    ).fetchall()
    assert len(tables) == 1


def test_ensure_fingerprint_table_is_idempotent():
    """Calling ensure_fingerprint_table twice does not raise."""
    from pegel.pipeline.fingerprint import ensure_fingerprint_table

    db = make_db()
    ensure_fingerprint_table(db)
    ensure_fingerprint_table(db)  # must not raise

    tables = db.execute(
        "SELECT table_name FROM information_schema.tables WHERE table_name = 'pegel_fingerprints'"
    ).fetchall()
    assert len(tables) == 1


# ---------------------------------------------------------------------------
# compute_staging_fingerprint
# ---------------------------------------------------------------------------


def test_compute_staging_fingerprint_null_rate():
    """compute_staging_fingerprint returns correct null_rate."""
    from pegel.pipeline.fingerprint import compute_staging_fingerprint

    db = make_db()
    # 4 rows: 3 non-null, 1 null → null_rate = 0.25
    create_staging_table(db, [
        {"revenue": "100.0"},
        {"revenue": "200.0"},
        {"revenue": "300.0"},
        {"revenue": None},
    ])

    result = compute_staging_fingerprint(db, "_pegel_staging", "revenue")
    assert result["null_rate"] == pytest.approx(0.25, abs=0.01)


def test_compute_staging_fingerprint_cardinality():
    """compute_staging_fingerprint returns correct cardinality (distinct non-null values)."""
    from pegel.pipeline.fingerprint import compute_staging_fingerprint

    db = make_db()
    # 5 rows: 3 distinct non-null values + 1 null
    create_staging_table(db, [
        {"region": "DACH"},
        {"region": "UK"},
        {"region": "US"},
        {"region": "DACH"},  # repeat
        {"region": None},
    ])

    result = compute_staging_fingerprint(db, "_pegel_staging", "region")
    assert result["cardinality"] == 3


def test_compute_staging_fingerprint_row_count():
    """compute_staging_fingerprint returns total row count (including nulls)."""
    from pegel.pipeline.fingerprint import compute_staging_fingerprint

    db = make_db()
    create_staging_table(db, [
        {"val": "a"},
        {"val": "b"},
        {"val": None},
    ])

    result = compute_staging_fingerprint(db, "_pegel_staging", "val")
    assert result["row_count"] == 3


def test_compute_staging_fingerprint_detected_format_date():
    """compute_staging_fingerprint detects German date format."""
    from pegel.pipeline.fingerprint import compute_staging_fingerprint

    db = make_db()
    create_staging_table(db, [
        {"report_date": "15.03.2024"},
        {"report_date": "01.01.2023"},
        {"report_date": "31.12.2022"},
    ])

    result = compute_staging_fingerprint(db, "_pegel_staging", "report_date")
    assert result["detected_format"] == "date_dd.mm.yyyy"


def test_compute_staging_fingerprint_detected_format_text():
    """compute_staging_fingerprint returns 'text' for mixed/plain strings."""
    from pegel.pipeline.fingerprint import compute_staging_fingerprint

    db = make_db()
    create_staging_table(db, [
        {"region": "DACH"},
        {"region": "UK"},
        {"region": "US"},
    ])

    result = compute_staging_fingerprint(db, "_pegel_staging", "region")
    assert result["detected_format"] == "text"


# ---------------------------------------------------------------------------
# save_fingerprint_baseline / load_fingerprint_baseline
# ---------------------------------------------------------------------------


def test_save_and_load_baseline():
    """save_fingerprint_baseline stores; load_fingerprint_baseline retrieves by column name."""
    from pegel.pipeline.fingerprint import (
        ensure_fingerprint_table,
        save_fingerprint_baseline,
        load_fingerprint_baseline,
    )

    db = make_db()
    ensure_fingerprint_table(db)

    contract = make_contract(
        columns=[{"name": "revenue", "type": "float"}]
    )
    create_staging_table(db, [
        {"revenue": "100.0"},
        {"revenue": "200.0"},
        {"revenue": "300.0"},
    ])

    save_fingerprint_baseline(db, "test_contract", contract)
    baseline = load_fingerprint_baseline(db, "test_contract")

    assert "revenue" in baseline
    fp = baseline["revenue"]
    assert "null_rate" in fp
    assert "cardinality" in fp
    assert "detected_format" in fp
    assert "row_count" in fp
    assert fp["row_count"] == 3
    assert fp["null_rate"] == pytest.approx(0.0)
    assert fp["cardinality"] == 3


def test_save_baseline_upsert():
    """Saving a baseline for the same contract+column overwrites previous values."""
    from pegel.pipeline.fingerprint import (
        ensure_fingerprint_table,
        save_fingerprint_baseline,
        load_fingerprint_baseline,
    )

    db = make_db()
    ensure_fingerprint_table(db)

    contract = make_contract(columns=[{"name": "revenue", "type": "float"}])

    # First save: 3 rows
    create_staging_table(db, [
        {"revenue": "100.0"},
        {"revenue": "200.0"},
        {"revenue": "300.0"},
    ])
    save_fingerprint_baseline(db, "test_contract", contract)

    # Drop and recreate staging with different data
    db.execute("DROP TABLE _pegel_staging")
    create_staging_table(db, [
        {"revenue": "10.0"},
        {"revenue": "20.0"},
    ])
    save_fingerprint_baseline(db, "test_contract", contract)

    baseline = load_fingerprint_baseline(db, "test_contract")
    # Should reflect the second save (2 rows), not the first (3 rows)
    assert baseline["revenue"]["row_count"] == 2


def test_load_fingerprint_baseline_empty_when_no_baseline():
    """load_fingerprint_baseline returns empty dict when no rows exist."""
    from pegel.pipeline.fingerprint import (
        ensure_fingerprint_table,
        load_fingerprint_baseline,
    )

    db = make_db()
    ensure_fingerprint_table(db)

    result = load_fingerprint_baseline(db, "nonexistent_contract")
    assert result == {}


def test_load_fingerprint_baseline_empty_when_table_missing():
    """load_fingerprint_baseline returns empty dict when table doesn't even exist."""
    from pegel.pipeline.fingerprint import load_fingerprint_baseline

    db = make_db()
    # Don't call ensure_fingerprint_table — table doesn't exist
    result = load_fingerprint_baseline(db, "any_contract")
    assert result == {}


# ---------------------------------------------------------------------------
# check_drift — no baseline (first run)
# ---------------------------------------------------------------------------


def test_no_baseline_no_drift():
    """check_drift returns ([], False) when no baseline exists (first run)."""
    from pegel.pipeline.fingerprint import check_drift

    db = make_db()
    contract = make_contract(columns=[{"name": "revenue", "type": "float"}])
    create_staging_table(db, [{"revenue": "100.0"}])

    warnings, blocked = check_drift(db, "_pegel_staging", contract)
    assert warnings == []
    assert blocked is False


# ---------------------------------------------------------------------------
# check_drift — null_rate drift
# ---------------------------------------------------------------------------


def test_drift_null_rate():
    """Null rate change > 10pp produces a warning containing 'null_rate'."""
    from pegel.pipeline.fingerprint import (
        DEFAULT_NULL_RATE_THRESHOLD_PP,
        ensure_fingerprint_table,
        save_fingerprint_baseline,
        check_drift,
    )

    db = make_db()
    ensure_fingerprint_table(db)
    contract = make_contract(columns=[{"name": "revenue", "type": "float", "fingerprint": "warn"}])

    # Baseline: 0% null (10 non-null rows)
    create_staging_table(db, [{"revenue": str(i)} for i in range(10)])
    save_fingerprint_baseline(db, "test_contract", contract)

    # New staging: ~20% null (8 non-null + 2 null rows → well above 10pp threshold)
    db.execute("DROP TABLE _pegel_staging")
    rows = [{"revenue": str(i)} for i in range(8)] + [{"revenue": None}, {"revenue": None}]
    create_staging_table(db, rows)

    warnings, blocked = check_drift(db, "_pegel_staging", contract)
    assert len(warnings) >= 1
    assert any("null_rate" in w for w in warnings)
    # Should include the delta info
    assert any("pp" in w or "%" in w for w in warnings)


def test_no_drift_null_rate_within_threshold():
    """Small null_rate change within threshold produces no null_rate warning."""
    from pegel.pipeline.fingerprint import (
        ensure_fingerprint_table,
        save_fingerprint_baseline,
        check_drift,
    )

    db = make_db()
    ensure_fingerprint_table(db)
    contract = make_contract(columns=[{"name": "revenue", "type": "float", "fingerprint": "warn"}])

    # Baseline: 0% null
    create_staging_table(db, [{"revenue": str(i)} for i in range(100)])
    save_fingerprint_baseline(db, "test_contract", contract)

    # New staging: 5% null (5 nulls out of 100 rows → 5pp, below 10pp threshold)
    db.execute("DROP TABLE _pegel_staging")
    rows = [{"revenue": str(i)} for i in range(95)] + [{"revenue": None}] * 5
    create_staging_table(db, rows)

    warnings, blocked = check_drift(db, "_pegel_staging", contract)
    null_rate_warnings = [w for w in warnings if "null_rate" in w]
    assert null_rate_warnings == []


# ---------------------------------------------------------------------------
# check_drift — cardinality drift
# ---------------------------------------------------------------------------


def test_drift_cardinality():
    """Cardinality change > 50% ratio produces a warning containing 'cardinality'."""
    from pegel.pipeline.fingerprint import (
        ensure_fingerprint_table,
        save_fingerprint_baseline,
        check_drift,
    )

    db = make_db()
    ensure_fingerprint_table(db)
    contract = make_contract(columns=[{"name": "region", "type": "string", "fingerprint": "warn"}])

    # Baseline: 3 distinct values
    create_staging_table(db, [
        {"region": "DACH"},
        {"region": "UK"},
        {"region": "US"},
    ])
    save_fingerprint_baseline(db, "test_contract", contract)

    # New staging: 10 distinct values (>50% change from 3)
    db.execute("DROP TABLE _pegel_staging")
    create_staging_table(db, [{"region": f"R{i}"} for i in range(10)])

    warnings, blocked = check_drift(db, "_pegel_staging", contract)
    assert any("cardinality" in w for w in warnings)


def test_no_drift_cardinality_within_threshold():
    """Cardinality change within 50% ratio produces no cardinality warning."""
    from pegel.pipeline.fingerprint import (
        ensure_fingerprint_table,
        save_fingerprint_baseline,
        check_drift,
    )

    db = make_db()
    ensure_fingerprint_table(db)
    contract = make_contract(columns=[{"name": "region", "type": "string", "fingerprint": "warn"}])

    # Baseline: 10 distinct values
    create_staging_table(db, [{"region": f"R{i}"} for i in range(10)])
    save_fingerprint_baseline(db, "test_contract", contract)

    # New staging: 12 distinct values (20% change, within 50% threshold)
    db.execute("DROP TABLE _pegel_staging")
    create_staging_table(db, [{"region": f"R{i}"} for i in range(12)])

    warnings, blocked = check_drift(db, "_pegel_staging", contract)
    cardinality_warnings = [w for w in warnings if "cardinality" in w]
    assert cardinality_warnings == []


# ---------------------------------------------------------------------------
# check_drift — format drift
# ---------------------------------------------------------------------------


def test_drift_format():
    """Format change (e.g., text -> german_number) produces a warning containing 'format'."""
    from pegel.pipeline.fingerprint import (
        ensure_fingerprint_table,
        save_fingerprint_baseline,
        check_drift,
    )

    db = make_db()
    ensure_fingerprint_table(db)
    contract = make_contract(columns=[{"name": "amount", "type": "string", "fingerprint": "warn"}])

    # Baseline: plain text format
    create_staging_table(db, [
        {"amount": "DACH"},
        {"amount": "UK"},
        {"amount": "US"},
    ])
    save_fingerprint_baseline(db, "test_contract", contract)

    # New staging: German number format
    db.execute("DROP TABLE _pegel_staging")
    create_staging_table(db, [
        {"amount": "1.234,56"},
        {"amount": "789,00"},
        {"amount": "0,99"},
    ])

    warnings, blocked = check_drift(db, "_pegel_staging", contract)
    assert any("format" in w for w in warnings)


# ---------------------------------------------------------------------------
# check_drift — no drift within all thresholds
# ---------------------------------------------------------------------------


def test_no_drift_within_thresholds():
    """Small changes within all thresholds produce no warnings."""
    from pegel.pipeline.fingerprint import (
        ensure_fingerprint_table,
        save_fingerprint_baseline,
        check_drift,
    )

    db = make_db()
    ensure_fingerprint_table(db)
    contract = make_contract(columns=[{"name": "revenue", "type": "float", "fingerprint": "warn"}])

    # Baseline: 100 rows, all non-null
    create_staging_table(db, [{"revenue": str(i)} for i in range(100)])
    save_fingerprint_baseline(db, "test_contract", contract)

    # New staging: 100 rows, 3% null (below 10pp threshold), cardinality ~same
    db.execute("DROP TABLE _pegel_staging")
    rows = [{"revenue": str(i)} for i in range(97)] + [{"revenue": None}] * 3
    create_staging_table(db, rows)

    warnings, blocked = check_drift(db, "_pegel_staging", contract)
    assert warnings == []
    assert blocked is False


# ---------------------------------------------------------------------------
# check_drift — strict / warn / off modes
# ---------------------------------------------------------------------------


def test_strict_mode_blocks():
    """A strict column that drifts returns blocked=True."""
    from pegel.pipeline.fingerprint import (
        ensure_fingerprint_table,
        save_fingerprint_baseline,
        check_drift,
    )

    db = make_db()
    ensure_fingerprint_table(db)
    contract = make_contract(
        columns=[{"name": "revenue", "type": "float", "fingerprint": "strict"}]
    )

    # Baseline: 0% null
    create_staging_table(db, [{"revenue": str(i)} for i in range(10)])
    save_fingerprint_baseline(db, "test_contract", contract)

    # New staging: 50% null — way above 10pp threshold
    db.execute("DROP TABLE _pegel_staging")
    rows = [{"revenue": str(i)} for i in range(5)] + [{"revenue": None}] * 5
    create_staging_table(db, rows)

    warnings, blocked = check_drift(db, "_pegel_staging", contract)
    assert blocked is True
    assert len(warnings) >= 1


def test_warn_mode_continues():
    """A warn column that drifts returns blocked=False."""
    from pegel.pipeline.fingerprint import (
        ensure_fingerprint_table,
        save_fingerprint_baseline,
        check_drift,
    )

    db = make_db()
    ensure_fingerprint_table(db)
    contract = make_contract(
        columns=[{"name": "revenue", "type": "float", "fingerprint": "warn"}]
    )

    # Baseline: 0% null
    create_staging_table(db, [{"revenue": str(i)} for i in range(10)])
    save_fingerprint_baseline(db, "test_contract", contract)

    # New staging: 50% null
    db.execute("DROP TABLE _pegel_staging")
    rows = [{"revenue": str(i)} for i in range(5)] + [{"revenue": None}] * 5
    create_staging_table(db, rows)

    warnings, blocked = check_drift(db, "_pegel_staging", contract)
    assert blocked is False
    assert len(warnings) >= 1


def test_off_mode_skipped():
    """A column with fingerprint='off' produces no warnings even with large drift."""
    from pegel.pipeline.fingerprint import (
        ensure_fingerprint_table,
        save_fingerprint_baseline,
        check_drift,
    )

    db = make_db()
    ensure_fingerprint_table(db)
    contract = make_contract(
        columns=[{"name": "revenue", "type": "float", "fingerprint": "off"}]
    )

    # Baseline: no fingerprints saved for 'off' columns
    create_staging_table(db, [{"revenue": str(i)} for i in range(10)])
    save_fingerprint_baseline(db, "test_contract", contract)

    # New staging: completely different data
    db.execute("DROP TABLE _pegel_staging")
    rows = [{"revenue": None}] * 10
    create_staging_table(db, rows)

    warnings, blocked = check_drift(db, "_pegel_staging", contract)
    assert warnings == []
    assert blocked is False


def test_multiple_columns_mixed_modes():
    """strict+warn+off: only strict drift blocks, warn produces warning, off skipped."""
    from pegel.pipeline.fingerprint import (
        ensure_fingerprint_table,
        save_fingerprint_baseline,
        check_drift,
    )

    db = make_db()
    ensure_fingerprint_table(db)
    contract = make_contract(
        columns=[
            {"name": "strict_col", "type": "float", "fingerprint": "strict"},
            {"name": "warn_col", "type": "string", "fingerprint": "warn"},
            {"name": "off_col", "type": "string", "fingerprint": "off"},
        ]
    )

    # Baseline: all non-null
    rows = [
        {"strict_col": str(i), "warn_col": "A", "off_col": "X"}
        for i in range(10)
    ]
    create_staging_table(db, rows)
    save_fingerprint_baseline(db, "test_contract", contract)

    # New staging: strict_col gets 50% null (above threshold),
    # warn_col: cardinality explodes from 1 to 10,
    # off_col: null becomes 100%
    db.execute("DROP TABLE _pegel_staging")
    new_rows = (
        [{"strict_col": str(i), "warn_col": f"V{i}", "off_col": None} for i in range(5)]
        + [{"strict_col": None, "warn_col": f"W{i}", "off_col": None} for i in range(5)]
    )
    create_staging_table(db, new_rows)

    warnings, blocked = check_drift(db, "_pegel_staging", contract)

    # strict_col drifted → blocked
    assert blocked is True
    # warn_col drifted → warning emitted
    assert len(warnings) >= 1
    # off_col → no warning about it
    off_warnings = [w for w in warnings if "off_col" in w]
    assert off_warnings == []
