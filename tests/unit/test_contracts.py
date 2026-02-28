"""Tests for pegel.contracts.models.

RED phase: write all tests first, then make them GREEN.
"""

import pytest
from pydantic import ValidationError

from pegel.contracts.models import (
    ColumnContract,
    ColumnType,
    ConstraintSpec,
    Contract,
    TargetSpec,
)


# ---------------------------------------------------------------------------
# Helpers / fixtures
# ---------------------------------------------------------------------------


def make_target(**kwargs) -> dict:
    base = {"table": "sales.monthly_report", "mode": "append", "connection": "local"}
    base.update(kwargs)
    return base


def make_column(name: str = "region", col_type: str = "string", **kwargs) -> dict:
    col = {"name": name, "type": col_type}
    col.update(kwargs)
    return col


def make_contract(**kwargs) -> dict:
    base = {
        "name": "test_contract",
        "target": make_target(),
        "columns": [make_column()],
    }
    base.update(kwargs)
    return base


# ---------------------------------------------------------------------------
# ColumnType enum
# ---------------------------------------------------------------------------


def test_all_six_column_types_load():
    """All six column types are accepted."""
    types = ["string", "int", "float", "date", "boolean", "enum"]
    for t in types:
        # enum requires an enum list
        extra = {"enum": ["A", "B"]} if t == "enum" else {}
        col = ColumnContract.model_validate({"name": "col_a", "type": t, **extra})
        assert col.type == ColumnType(t)


# ---------------------------------------------------------------------------
# required field
# ---------------------------------------------------------------------------


def test_required_defaults_to_true():
    col = ColumnContract.model_validate({"name": "col_a", "type": "string"})
    assert col.required is True


def test_required_false():
    col = ColumnContract.model_validate(
        {"name": "col_a", "type": "string", "required": False}
    )
    assert col.required is False


# ---------------------------------------------------------------------------
# Constraints
# ---------------------------------------------------------------------------


def test_min_max_loads():
    col = ColumnContract.model_validate(
        {"name": "revenue_eur", "type": "float", "min": 0.0, "max": 1_000_000.0}
    )
    assert col.min == 0.0
    assert col.max == 1_000_000.0


def test_regex_loads():
    col = ColumnContract.model_validate(
        {"name": "postal_code", "type": "string", "regex": r"^\d{5}$"}
    )
    assert col.regex == r"^\d{5}$"


def test_enum_values_load():
    col = ColumnContract.model_validate(
        {"name": "region", "type": "enum", "enum": ["DACH", "UK", "US"]}
    )
    assert col.enum == ["DACH", "UK", "US"]


def test_enum_type_without_list_raises():
    with pytest.raises(ValidationError) as exc_info:
        ColumnContract.model_validate({"name": "region", "type": "enum"})
    assert "enum" in str(exc_info.value).lower()


def test_unique_flag_loads():
    col = ColumnContract.model_validate(
        {"name": "order_id", "type": "string", "unique": True}
    )
    assert col.unique is True


# ---------------------------------------------------------------------------
# Hints and description
# ---------------------------------------------------------------------------


def test_hints_loads():
    col = ColumnContract.model_validate(
        {
            "name": "revenue_eur",
            "type": "float",
            "hints": ["sometimes labeled Umsatz"],
        }
    )
    assert col.hints == ["sometimes labeled Umsatz"]


def test_description_loads():
    col = ColumnContract.model_validate(
        {
            "name": "region",
            "type": "string",
            "description": "Sales region code",
        }
    )
    assert col.description == "Sales region code"


# ---------------------------------------------------------------------------
# Column name validation
# ---------------------------------------------------------------------------


def test_name_starts_with_digit_raises():
    with pytest.raises(ValidationError) as exc_info:
        ColumnContract.model_validate({"name": "123col", "type": "string"})
    assert "must start with a letter" in str(exc_info.value)


def test_name_normalized_to_lowercase():
    col = ColumnContract.model_validate({"name": "REVENUE_EUR", "type": "float"})
    assert col.name == "revenue_eur"


def test_name_mixed_case_normalized():
    col = ColumnContract.model_validate({"name": "RegionCode", "type": "string"})
    assert col.name == "regioncode"


# ---------------------------------------------------------------------------
# Contract-level validation
# ---------------------------------------------------------------------------


def test_duplicate_column_names_raise():
    with pytest.raises(ValidationError) as exc_info:
        Contract.model_validate(
            {
                "name": "dup_test",
                "target": make_target(),
                "columns": [
                    make_column("revenue"),
                    make_column("revenue"),  # duplicate
                ],
            }
        )
    assert "Duplicate column names" in str(exc_info.value)


def test_target_loads_with_all_fields():
    t = TargetSpec.model_validate(
        {"table": "sales.report", "mode": "append", "connection": "local"}
    )
    assert t.table == "sales.report"
    assert t.mode == "append"
    assert t.connection == "local"


def test_target_mode_defaults_to_append():
    t = TargetSpec.model_validate({"table": "sales.report"})
    assert t.mode == "append"


def test_missing_name_raises():
    with pytest.raises(ValidationError):
        Contract.model_validate(
            {"target": make_target(), "columns": [make_column()]}
        )


def test_missing_columns_raises():
    with pytest.raises(ValidationError):
        Contract.model_validate({"name": "no_cols", "target": make_target()})


def test_empty_columns_list_is_valid():
    """Empty columns list is valid — for --quick scaffold."""
    c = Contract.model_validate(
        {"name": "scaffold", "target": make_target(), "columns": []}
    )
    assert c.columns == []


# ---------------------------------------------------------------------------
# Full valid contract round-trip
# ---------------------------------------------------------------------------


def test_full_valid_contract_loads():
    raw = {
        "name": "monthly_sales_report",
        "version": 3,
        "description": "Sales data from regional offices",
        "target": {
            "table": "sales.monthly_report",
            "mode": "append",
            "connection": "local",
            "warehouse": "duckdb",
        },
        "columns": [
            {
                "name": "region",
                "type": "string",
                "required": True,
                "enum": ["DACH", "Nordics", "UK", "US"],
                "description": "Sales region code",
            },
            {
                "name": "revenue_eur",
                "type": "float",
                "required": True,
                "min": 0,
                "hints": ["sometimes labeled Umsatz", "German number format: 1.000,50"],
            },
            {
                "name": "report_date",
                "type": "date",
                "required": True,
            },
            {
                "name": "sales_rep",
                "type": "string",
                "required": False,
            },
        ],
    }
    c = Contract.model_validate(raw)
    assert c.name == "monthly_sales_report"
    assert c.version == 3
    assert len(c.columns) == 4
    assert c.columns[0].name == "region"
    assert c.columns[1].name == "revenue_eur"
    assert c.columns[1].hints == [
        "sometimes labeled Umsatz",
        "German number format: 1.000,50",
    ]
    assert c.columns[3].required is False
