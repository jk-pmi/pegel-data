"""Tests for German locale coercion SQL expression builder."""

import duckdb
import pytest


# ── Unit tests: SQL string output ────────────────────────────────────────────

def test_float_expression_sql():
    from pegel.pipeline.coerce import coerce_expression
    expr = coerce_expression("revenue", "float")
    assert 'regexp_replace' in expr
    assert 'DOUBLE' in expr
    assert '"revenue"' in expr


def test_int_expression_sql():
    from pegel.pipeline.coerce import coerce_expression
    expr = coerce_expression("amount", "int")
    assert 'BIGINT' in expr
    assert '"amount"' in expr


def test_date_expression_sql():
    from pegel.pipeline.coerce import coerce_expression
    expr = coerce_expression("report_date", "date")
    assert 'try_strptime' in expr
    assert '%d.%m.%Y' in expr
    assert '"report_date"' in expr
    assert '::DATE' in expr


def test_boolean_expression_sql():
    from pegel.pipeline.coerce import coerce_expression
    expr = coerce_expression("active", "boolean")
    assert 'CASE' in expr
    assert 'LOWER' in expr
    assert "'ja'" in expr.lower() or "WHEN 'ja'" in expr
    assert "'nein'" in expr.lower() or "WHEN 'nein'" in expr


def test_string_passthrough():
    from pegel.pipeline.coerce import coerce_expression
    expr = coerce_expression("name", "string")
    assert expr == '"name"'


def test_enum_passthrough():
    from pegel.pipeline.coerce import coerce_expression
    expr = coerce_expression("status", "enum")
    assert expr == '"status"'


def test_column_name_double_quoted():
    """Column name must be wrapped in double quotes in output."""
    from pegel.pipeline.coerce import coerce_expression
    expr = coerce_expression("my_col", "float")
    assert '"my_col"' in expr


def test_column_name_escaped():
    """Column name with embedded double-quote is escaped as \"\"."""
    from pegel.pipeline.coerce import coerce_expression
    expr = coerce_expression('col"name', "string")
    # double-quote in name becomes two double-quotes
    assert '"col""name"' in expr


# ── DuckDB integration tests ──────────────────────────────────────────────────

def test_german_float_coercion(in_memory_db):
    """German '1.000,50' -> 1000.5 (float)."""
    from pegel.pipeline.coerce import coerce_expression
    in_memory_db.execute(
        "CREATE TABLE t AS SELECT '1.000,50' AS revenue"
    )
    expr = coerce_expression("revenue", "float")
    row = in_memory_db.execute(f"SELECT {expr} FROM t").fetchone()
    assert row[0] == pytest.approx(1000.5)


def test_german_float_plain(in_memory_db):
    """German '3,14' -> 3.14."""
    from pegel.pipeline.coerce import coerce_expression
    in_memory_db.execute("CREATE TABLE t AS SELECT '3,14' AS val")
    expr = coerce_expression("val", "float")
    row = in_memory_db.execute(f"SELECT {expr} FROM t").fetchone()
    assert row[0] == pytest.approx(3.14)


def test_german_int_coercion(in_memory_db):
    """German '1.000' (thousand separator) -> 1000 (int)."""
    from pegel.pipeline.coerce import coerce_expression
    in_memory_db.execute("CREATE TABLE t AS SELECT '1.000' AS amount")
    expr = coerce_expression("amount", "int")
    row = in_memory_db.execute(f"SELECT {expr} FROM t").fetchone()
    assert row[0] == 1000


def test_german_date_coercion(in_memory_db):
    """German '15.03.2024' -> date(2024, 3, 15)."""
    from datetime import date
    from pegel.pipeline.coerce import coerce_expression
    in_memory_db.execute("CREATE TABLE t AS SELECT '15.03.2024' AS report_date")
    expr = coerce_expression("report_date", "date")
    row = in_memory_db.execute(f"SELECT {expr} FROM t").fetchone()
    assert row[0] == date(2024, 3, 15)


def test_boolean_ja_nein(in_memory_db):
    """'Ja' -> True, 'Nein' -> False."""
    from pegel.pipeline.coerce import coerce_expression
    in_memory_db.execute(
        "CREATE TABLE t AS SELECT 'Ja' AS a, 'Nein' AS b"
    )
    expr_a = coerce_expression("a", "boolean")
    expr_b = coerce_expression("b", "boolean")
    row = in_memory_db.execute(f"SELECT {expr_a}, {expr_b} FROM t").fetchone()
    assert row[0] is True
    assert row[1] is False


def test_boolean_yes_no(in_memory_db):
    """'yes' -> True, 'no' -> False."""
    from pegel.pipeline.coerce import coerce_expression
    in_memory_db.execute(
        "CREATE TABLE t AS SELECT 'yes' AS a, 'no' AS b"
    )
    expr_a = coerce_expression("a", "boolean")
    expr_b = coerce_expression("b", "boolean")
    row = in_memory_db.execute(f"SELECT {expr_a}, {expr_b} FROM t").fetchone()
    assert row[0] is True
    assert row[1] is False


def test_boolean_true_false_strings(in_memory_db):
    """'true' -> True, 'false' -> False."""
    from pegel.pipeline.coerce import coerce_expression
    in_memory_db.execute(
        "CREATE TABLE t AS SELECT 'true' AS a, 'false' AS b"
    )
    expr_a = coerce_expression("a", "boolean")
    expr_b = coerce_expression("b", "boolean")
    row = in_memory_db.execute(f"SELECT {expr_a}, {expr_b} FROM t").fetchone()
    assert row[0] is True
    assert row[1] is False


def test_boolean_1_0(in_memory_db):
    """'1' -> True, '0' -> False."""
    from pegel.pipeline.coerce import coerce_expression
    in_memory_db.execute(
        "CREATE TABLE t AS SELECT '1' AS a, '0' AS b"
    )
    expr_a = coerce_expression("a", "boolean")
    expr_b = coerce_expression("b", "boolean")
    row = in_memory_db.execute(f"SELECT {expr_a}, {expr_b} FROM t").fetchone()
    assert row[0] is True
    assert row[1] is False


def test_null_float(in_memory_db):
    """NULL passes through as NULL for float."""
    from pegel.pipeline.coerce import coerce_expression
    in_memory_db.execute("CREATE TABLE t AS SELECT NULL::VARCHAR AS val")
    expr = coerce_expression("val", "float")
    row = in_memory_db.execute(f"SELECT {expr} FROM t").fetchone()
    assert row[0] is None


def test_null_date(in_memory_db):
    """NULL passes through as NULL for date."""
    from pegel.pipeline.coerce import coerce_expression
    in_memory_db.execute("CREATE TABLE t AS SELECT NULL::VARCHAR AS val")
    expr = coerce_expression("val", "date")
    row = in_memory_db.execute(f"SELECT {expr} FROM t").fetchone()
    assert row[0] is None


def test_null_boolean(in_memory_db):
    """NULL passes through as NULL for boolean (unknown value -> NULL)."""
    from pegel.pipeline.coerce import coerce_expression
    in_memory_db.execute("CREATE TABLE t AS SELECT NULL::VARCHAR AS val")
    expr = coerce_expression("val", "boolean")
    row = in_memory_db.execute(f"SELECT {expr} FROM t").fetchone()
    assert row[0] is None


def test_null_string(in_memory_db):
    """NULL passes through for string passthrough."""
    from pegel.pipeline.coerce import coerce_expression
    in_memory_db.execute("CREATE TABLE t AS SELECT NULL::VARCHAR AS val")
    expr = coerce_expression("val", "string")
    row = in_memory_db.execute(f"SELECT {expr} FROM t").fetchone()
    assert row[0] is None
