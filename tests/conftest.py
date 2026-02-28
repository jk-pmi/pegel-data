"""Shared test fixtures for pegel test suite."""

import pytest


@pytest.fixture
def sample_contract_dict() -> dict:
    """Return a valid minimal contract dict."""
    return {
        "name": "monthly_sales_report",
        "version": 1,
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
                "description": "Sales region code",
            },
            {
                "name": "revenue_eur",
                "type": "float",
                "required": True,
                "min": 0,
                "hints": ["sometimes labeled Umsatz"],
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


@pytest.fixture
def sample_contract_yaml() -> str:
    """Return a valid minimal contract as a YAML string."""
    return """\
name: monthly_sales_report
version: 1
description: Sales data from regional offices

target:
  table: sales.monthly_report
  mode: append
  connection: local
  warehouse: duckdb

columns:
  - name: region
    type: string
    required: true
    description: Sales region code

  - name: revenue_eur
    type: float
    required: true
    min: 0
    hints:
      - sometimes labeled Umsatz

  - name: report_date
    type: date
    required: true

  - name: sales_rep
    type: string
    required: false
"""
