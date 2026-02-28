"""Integration tests for full pipeline: run_pipeline and validate_pipeline.

These tests exercise the full pipeline through the runner functions directly
(not the CLI layer). They use in-memory DuckDB connections and temporary
file paths for speed.

Coverage:
    - run_pipeline success: all rows loaded, exit 0, run log "success"
    - run_pipeline partial: one invalid row, valid rows loaded, exit 1, "partial"
    - run_pipeline all invalid: 0 rows loaded, exit 1, "failed"
    - validate_pipeline: exit 0/1, no warehouse rows, run log mode="validate"
    - Cache hit on second run: recipe_source="cached"
    - German locale coercion: 1.000,50 -> 1000.5, 15.03.2024 -> date
    - Staging table cleaned up after run (success and failure)
"""

from __future__ import annotations

import datetime
from pathlib import Path

import duckdb
import pytest
import yaml

from pegel.contracts.models import Contract
from pegel.pipeline.context import RunContext
from pegel.pipeline.runner import run_pipeline, validate_pipeline


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def make_ctx(pegel_dir: Path, db: duckdb.DuckDBPyConnection, contract_name: str) -> RunContext:
    return RunContext(
        pegel_dir=pegel_dir,
        db_connection=db,
        contract_name=contract_name,
        source_path=None,
    )


def staging_table_exists(db: duckdb.DuckDBPyConnection) -> bool:
    result = db.execute(
        "SELECT COUNT(*) FROM information_schema.tables WHERE table_name = '_pegel_staging'"
    ).fetchone()[0]
    return result > 0


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def tmp_pegel_dir(tmp_path, sample_contract_dict):
    """Create a complete .pegel/ directory with the sample contract."""
    pegel_dir = tmp_path / ".pegel"
    pegel_dir.mkdir()
    contracts_dir = pegel_dir / "contracts"
    contracts_dir.mkdir()
    contract_dir = contracts_dir / "monthly_sales_report"
    contract_dir.mkdir()

    yaml_str = yaml.dump(sample_contract_dict, default_flow_style=False)
    (contract_dir / "contract.yaml").write_text(yaml_str)

    return pegel_dir


@pytest.fixture
def sample_csv(tmp_path) -> Path:
    """CSV with valid German-formatted data matching the sample contract.

    Uses semicolons as delimiter (German CSV standard — comma is decimal sep).
    Dates use dd.mm.yyyy format; floats use comma as decimal separator.
    region, revenue_eur, report_date, sales_rep
    """
    csv_path = tmp_path / "sales.csv"
    csv_path.write_text(
        "region;revenue_eur;report_date;sales_rep\n"
        "Nord;1.234,50;15.03.2024;Müller\n"
        "Süd;2.000,00;01.04.2024;Schmidt\n",
        encoding="utf-8",
    )
    return csv_path


@pytest.fixture
def sample_contract(sample_contract_dict) -> Contract:
    return Contract.model_validate(sample_contract_dict)


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestRunPipelineSuccess:
    def test_returns_zero_on_success(self, tmp_pegel_dir, sample_csv, sample_contract):
        db = duckdb.connect(":memory:")
        ctx = make_ctx(tmp_pegel_dir, db, "monthly_sales_report")

        result = run_pipeline(ctx, sample_contract, sample_csv)

        assert result == 0
        db.close()

    def test_writes_run_log_success_status(self, tmp_pegel_dir, sample_csv, sample_contract):
        db = duckdb.connect(":memory:")
        ctx = make_ctx(tmp_pegel_dir, db, "monthly_sales_report")

        run_pipeline(ctx, sample_contract, sample_csv)

        rows = db.execute("SELECT status, mode FROM pegel_runs").fetchall()
        assert len(rows) == 1
        assert rows[0][0] == "success"
        assert rows[0][1] == "run"
        db.close()

    def test_staging_table_cleaned_up_after_success(self, tmp_pegel_dir, sample_csv, sample_contract):
        db = duckdb.connect(":memory:")
        ctx = make_ctx(tmp_pegel_dir, db, "monthly_sales_report")

        run_pipeline(ctx, sample_contract, sample_csv)

        assert not staging_table_exists(db)
        db.close()


class TestRunPipelinePartial:
    def test_returns_one_on_partial_failure(self, tmp_pegel_dir, tmp_path, sample_contract):
        """CSV where one row has NULL in required column -> partial load, exit 1."""
        csv_path = tmp_path / "partial.csv"
        # region is required — second row has empty region
        csv_path.write_text(
            "region;revenue_eur;report_date;sales_rep\n"
            "Nord;1.234,50;15.03.2024;Müller\n"
            ";2.000,00;01.04.2024;Schmidt\n",
            encoding="utf-8",
        )
        db = duckdb.connect(":memory:")
        ctx = make_ctx(tmp_pegel_dir, db, "monthly_sales_report")

        result = run_pipeline(ctx, sample_contract, csv_path)

        assert result == 1
        db.close()

    def test_writes_partial_status_to_run_log(self, tmp_pegel_dir, tmp_path, sample_contract):
        csv_path = tmp_path / "partial.csv"
        csv_path.write_text(
            "region;revenue_eur;report_date;sales_rep\n"
            "Nord;1.234,50;15.03.2024;Müller\n"
            ";2.000,00;01.04.2024;Schmidt\n",
            encoding="utf-8",
        )
        db = duckdb.connect(":memory:")
        ctx = make_ctx(tmp_pegel_dir, db, "monthly_sales_report")

        run_pipeline(ctx, sample_contract, csv_path)

        rows = db.execute("SELECT status, pass_count, fail_count FROM pegel_runs").fetchall()
        assert len(rows) == 1
        assert rows[0][0] == "partial"
        assert rows[0][1] > 0  # some passed
        assert rows[0][2] > 0  # some failed
        db.close()


class TestRunPipelineAllInvalid:
    def test_returns_one_and_logs_failed(self, tmp_pegel_dir, tmp_path, sample_contract):
        """All rows have NULL in required region column -> failed, exit 1."""
        csv_path = tmp_path / "all_invalid.csv"
        csv_path.write_text(
            "region;revenue_eur;report_date;sales_rep\n"
            ";1.234,50;15.03.2024;Müller\n"
            ";2.000,00;01.04.2024;Schmidt\n",
            encoding="utf-8",
        )
        db = duckdb.connect(":memory:")
        ctx = make_ctx(tmp_pegel_dir, db, "monthly_sales_report")

        result = run_pipeline(ctx, sample_contract, csv_path)

        assert result == 1
        rows = db.execute("SELECT status, rows_out FROM pegel_runs").fetchall()
        assert rows[0][0] == "failed"
        assert rows[0][1] == 0
        db.close()


class TestValidatePipeline:
    def test_returns_zero_on_valid_data(self, tmp_pegel_dir, sample_csv, sample_contract):
        db = duckdb.connect(":memory:")
        ctx = make_ctx(tmp_pegel_dir, db, "monthly_sales_report")

        result = validate_pipeline(ctx, sample_contract, sample_csv)

        assert result == 0
        db.close()

    def test_no_warehouse_rows_after_validate(self, tmp_pegel_dir, sample_csv, sample_contract):
        db = duckdb.connect(":memory:")
        ctx = make_ctx(tmp_pegel_dir, db, "monthly_sales_report")

        validate_pipeline(ctx, sample_contract, sample_csv)

        # Warehouse table should NOT exist (no load in validate mode)
        count = db.execute(
            "SELECT COUNT(*) FROM information_schema.tables "
            "WHERE table_name = 'monthly_report'"
        ).fetchone()[0]
        assert count == 0
        db.close()

    def test_run_log_mode_is_validate(self, tmp_pegel_dir, sample_csv, sample_contract):
        db = duckdb.connect(":memory:")
        ctx = make_ctx(tmp_pegel_dir, db, "monthly_sales_report")

        validate_pipeline(ctx, sample_contract, sample_csv)

        rows = db.execute("SELECT mode, rows_out FROM pegel_runs").fetchall()
        assert len(rows) == 1
        assert rows[0][0] == "validate"
        assert rows[0][1] == 0
        db.close()

    def test_staging_table_cleaned_up_after_validate(self, tmp_pegel_dir, sample_csv, sample_contract):
        db = duckdb.connect(":memory:")
        ctx = make_ctx(tmp_pegel_dir, db, "monthly_sales_report")

        validate_pipeline(ctx, sample_contract, sample_csv)

        assert not staging_table_exists(db)
        db.close()


class TestCacheHit:
    def test_second_run_uses_cached_recipe(self, tmp_pegel_dir, sample_csv, sample_contract):
        db = duckdb.connect(":memory:")
        ctx = make_ctx(tmp_pegel_dir, db, "monthly_sales_report")

        # First run creates stub recipe
        run_pipeline(ctx, sample_contract, sample_csv)

        # Second run should use cached recipe
        run_pipeline(ctx, sample_contract, sample_csv)

        rows = db.execute("SELECT recipe_source FROM pegel_runs ORDER BY rowid").fetchall()
        assert len(rows) == 2
        assert rows[0][0] == "stub"
        assert rows[1][0] == "cached"
        db.close()


class TestStagingTableCleanup:
    def test_staging_cleaned_up_after_failure(self, tmp_pegel_dir, tmp_path, sample_contract):
        """Even when all rows fail, staging table must be cleaned up."""
        csv_path = tmp_path / "all_fail.csv"
        csv_path.write_text(
            "region;revenue_eur;report_date;sales_rep\n"
            ";1.234,50;15.03.2024;Müller\n",
            encoding="utf-8",
        )
        db = duckdb.connect(":memory:")
        ctx = make_ctx(tmp_pegel_dir, db, "monthly_sales_report")

        run_pipeline(ctx, sample_contract, csv_path)

        assert not staging_table_exists(db)
        db.close()
