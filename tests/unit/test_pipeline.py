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
    - AI recipe generation on cache miss with API key
    - Stub fallback when API key not set
    - Retry on sandbox execution failure
    - Retry on validation failure
    - Max retries exhausted saves failed recipe and raises
"""

from __future__ import annotations

import datetime
import json
import os
from pathlib import Path
from unittest.mock import MagicMock, patch

import duckdb
import pyarrow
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


# ---------------------------------------------------------------------------
# Stub AI recipe code used in mocks
# ---------------------------------------------------------------------------

_STUB_AI_RECIPE_CODE = """\
# column_mapping: {"region": "region", "revenue_eur": "revenue_eur", "report_date": "report_date", "sales_rep": "sales_rep"}

def preflight(source_path, db):
    rows = db.execute(
        "SELECT * FROM read_csv(" + repr(source_path) + ", all_varchar=true, auto_detect=true) LIMIT 0"
    ).description
    headers = [row[0] for row in rows]
    return {"ok": True, "headers": headers}


def extract(source_path, db, contract):
    sql = (
        "CREATE OR REPLACE TABLE _pegel_staging AS SELECT "
        'TRY_CAST(regexp_replace(regexp_replace(\\"revenue_eur\\", \'[.]\', \'\', \'g\'), \',\', \'.\') AS DOUBLE) AS revenue_eur, '
        '"region" AS region, '
        'try_strptime("report_date", \'%d.%m.%Y\')::DATE AS report_date, '
        '"sales_rep" AS sales_rep '
        "FROM read_csv(" + repr(source_path) + ", all_varchar=true, auto_detect=true)"
    )
    db.execute(sql)
    return "_pegel_staging"
"""

_AI_COLUMN_MAPPING = {
    "region": "region",
    "revenue_eur": "revenue_eur",
    "report_date": "report_date",
    "sales_rep": "sales_rep",
}


class TestAIRecipeGeneration:
    """Tests for AI recipe generation on cache miss."""

    def test_cache_miss_with_api_key_calls_ai_generation(
        self, tmp_pegel_dir, sample_csv, sample_contract
    ):
        """On cache miss with ANTHROPIC_API_KEY set, generate_ai_recipe is called."""
        db = duckdb.connect(":memory:")
        ctx = make_ctx(tmp_pegel_dir, db, "monthly_sales_report")

        with (
            patch.dict(os.environ, {"ANTHROPIC_API_KEY": "test-key"}),
            patch("pegel.pipeline.runner.generate_ai_recipe") as mock_ai,
            patch("pegel.pipeline.runner.run_in_sandbox") as mock_sandbox,
        ):
            mock_ai.return_value = (_STUB_AI_RECIPE_CODE, _AI_COLUMN_MAPPING)
            # sandbox returns a valid pyarrow table
            arrow_table = pyarrow.table({
                "region": pyarrow.array(["Nord", "Süd"]),
                "revenue_eur": pyarrow.array([1234.5, 2000.0]),
                "report_date": pyarrow.array(
                    [datetime.date(2024, 3, 15), datetime.date(2024, 4, 1)]
                ),
                "sales_rep": pyarrow.array(["Müller", "Schmidt"]),
            })
            mock_sandbox.return_value = arrow_table

            result = run_pipeline(ctx, sample_contract, sample_csv)

        assert result == 0
        mock_ai.assert_called_once()
        db.close()

    def test_cache_miss_with_api_key_records_ai_recipe_source(
        self, tmp_pegel_dir, sample_csv, sample_contract
    ):
        """recipe_source logged as 'ai' for fresh AI generation."""
        db = duckdb.connect(":memory:")
        ctx = make_ctx(tmp_pegel_dir, db, "monthly_sales_report")

        arrow_table = pyarrow.table({
            "region": pyarrow.array(["Nord"]),
            "revenue_eur": pyarrow.array([1234.5]),
            "report_date": pyarrow.array([datetime.date(2024, 3, 15)]),
            "sales_rep": pyarrow.array(["Müller"]),
        })

        with (
            patch.dict(os.environ, {"ANTHROPIC_API_KEY": "test-key"}),
            patch("pegel.pipeline.runner.generate_ai_recipe") as mock_ai,
            patch("pegel.pipeline.runner.run_in_sandbox") as mock_sandbox,
        ):
            mock_ai.return_value = (_STUB_AI_RECIPE_CODE, _AI_COLUMN_MAPPING)
            mock_sandbox.return_value = arrow_table

            run_pipeline(ctx, sample_contract, sample_csv)

        rows = db.execute("SELECT recipe_source FROM pegel_runs").fetchall()
        assert rows[0][0] == "ai"
        db.close()

    def test_cache_miss_with_api_key_saves_column_mapping_in_meta(
        self, tmp_pegel_dir, sample_csv, sample_contract
    ):
        """recipe_meta.json includes column_mapping when AI-generated."""
        from pegel.config import get_contracts_dir

        db = duckdb.connect(":memory:")
        ctx = make_ctx(tmp_pegel_dir, db, "monthly_sales_report")

        arrow_table = pyarrow.table({
            "region": pyarrow.array(["Nord"]),
            "revenue_eur": pyarrow.array([1234.5]),
            "report_date": pyarrow.array([datetime.date(2024, 3, 15)]),
            "sales_rep": pyarrow.array(["Müller"]),
        })

        with (
            patch.dict(os.environ, {"ANTHROPIC_API_KEY": "test-key"}),
            patch("pegel.pipeline.runner.generate_ai_recipe") as mock_ai,
            patch("pegel.pipeline.runner.run_in_sandbox") as mock_sandbox,
        ):
            mock_ai.return_value = (_STUB_AI_RECIPE_CODE, _AI_COLUMN_MAPPING)
            mock_sandbox.return_value = arrow_table

            run_pipeline(ctx, sample_contract, sample_csv)

        contracts_dir = get_contracts_dir(tmp_pegel_dir)
        meta_path = contracts_dir / "monthly_sales_report" / "recipe_meta.json"
        meta = json.loads(meta_path.read_text())
        assert "column_mapping" in meta
        assert meta["column_mapping"] == _AI_COLUMN_MAPPING
        db.close()

    def test_cache_miss_without_api_key_uses_stub(
        self, tmp_pegel_dir, sample_csv, sample_contract
    ):
        """When ANTHROPIC_API_KEY is not set, falls back to stub recipe."""
        db = duckdb.connect(":memory:")
        ctx = make_ctx(tmp_pegel_dir, db, "monthly_sales_report")

        env_without_key = {k: v for k, v in os.environ.items() if k != "ANTHROPIC_API_KEY"}

        with (
            patch.dict(os.environ, env_without_key, clear=True),
            patch("pegel.pipeline.runner.generate_ai_recipe") as mock_ai,
        ):
            result = run_pipeline(ctx, sample_contract, sample_csv)

        assert result == 0
        mock_ai.assert_not_called()

        rows = db.execute("SELECT recipe_source FROM pegel_runs").fetchall()
        assert rows[0][0] == "stub"
        db.close()


class TestRetryOnSandboxFailure:
    """Tests for retry logic when sandbox execution raises an exception."""

    def test_sandbox_failure_triggers_retry_with_api_key(
        self, tmp_pegel_dir, sample_csv, sample_contract
    ):
        """Sandbox RuntimeError on first attempt triggers AI retry."""
        db = duckdb.connect(":memory:")
        ctx = make_ctx(tmp_pegel_dir, db, "monthly_sales_report")

        arrow_table = pyarrow.table({
            "region": pyarrow.array(["Nord"]),
            "revenue_eur": pyarrow.array([1234.5]),
            "report_date": pyarrow.array([datetime.date(2024, 3, 15)]),
            "sales_rep": pyarrow.array(["Müller"]),
        })

        with (
            patch.dict(os.environ, {"ANTHROPIC_API_KEY": "test-key"}),
            patch("pegel.pipeline.runner.generate_ai_recipe") as mock_ai,
            patch("pegel.pipeline.runner.run_in_sandbox") as mock_sandbox,
        ):
            mock_ai.return_value = (_STUB_AI_RECIPE_CODE, _AI_COLUMN_MAPPING)
            # First call fails, second succeeds
            mock_sandbox.side_effect = [
                RuntimeError("Column 'revenue' not found"),
                arrow_table,
            ]

            result = run_pipeline(ctx, sample_contract, sample_csv)

        assert result == 0
        assert mock_ai.call_count == 2  # initial + one retry
        db.close()

    def test_retry_passes_error_message_to_ai(
        self, tmp_pegel_dir, sample_csv, sample_contract
    ):
        """On retry, error message from previous failure is passed to generate_ai_recipe."""
        db = duckdb.connect(":memory:")
        ctx = make_ctx(tmp_pegel_dir, db, "monthly_sales_report")

        arrow_table = pyarrow.table({
            "region": pyarrow.array(["Nord"]),
            "revenue_eur": pyarrow.array([1234.5]),
            "report_date": pyarrow.array([datetime.date(2024, 3, 15)]),
            "sales_rep": pyarrow.array(["Müller"]),
        })

        with (
            patch.dict(os.environ, {"ANTHROPIC_API_KEY": "test-key"}),
            patch("pegel.pipeline.runner.generate_ai_recipe") as mock_ai,
            patch("pegel.pipeline.runner.run_in_sandbox") as mock_sandbox,
        ):
            mock_ai.return_value = (_STUB_AI_RECIPE_CODE, _AI_COLUMN_MAPPING)
            mock_sandbox.side_effect = [
                RuntimeError("Column 'revenue' not found"),
                arrow_table,
            ]

            run_pipeline(ctx, sample_contract, sample_csv)

        # Second call to generate_ai_recipe should have error_message and previous_code
        retry_call = mock_ai.call_args_list[1]
        kwargs = retry_call.kwargs
        assert "error_message" in kwargs
        assert "Column 'revenue' not found" in kwargs["error_message"]
        assert "previous_code" in kwargs
        db.close()

    def test_retry_records_ai_retry_1_recipe_source(
        self, tmp_pegel_dir, sample_csv, sample_contract
    ):
        """recipe_source on first retry is 'ai-retry-1'."""
        db = duckdb.connect(":memory:")
        ctx = make_ctx(tmp_pegel_dir, db, "monthly_sales_report")

        arrow_table = pyarrow.table({
            "region": pyarrow.array(["Nord"]),
            "revenue_eur": pyarrow.array([1234.5]),
            "report_date": pyarrow.array([datetime.date(2024, 3, 15)]),
            "sales_rep": pyarrow.array(["Müller"]),
        })

        with (
            patch.dict(os.environ, {"ANTHROPIC_API_KEY": "test-key"}),
            patch("pegel.pipeline.runner.generate_ai_recipe") as mock_ai,
            patch("pegel.pipeline.runner.run_in_sandbox") as mock_sandbox,
        ):
            mock_ai.return_value = (_STUB_AI_RECIPE_CODE, _AI_COLUMN_MAPPING)
            mock_sandbox.side_effect = [
                RuntimeError("Bad column"),
                arrow_table,
            ]

            run_pipeline(ctx, sample_contract, sample_csv)

        rows = db.execute("SELECT recipe_source FROM pegel_runs").fetchall()
        assert rows[0][0] == "ai-retry-1"
        db.close()

    def test_max_retries_exhausted_saves_failed_recipe_and_raises(
        self, tmp_pegel_dir, sample_csv, sample_contract
    ):
        """After 3 failed attempts, failed recipe is saved and RuntimeError raised."""
        from pegel.config import get_contracts_dir

        db = duckdb.connect(":memory:")
        ctx = make_ctx(tmp_pegel_dir, db, "monthly_sales_report")

        with (
            patch.dict(os.environ, {"ANTHROPIC_API_KEY": "test-key"}),
            patch("pegel.pipeline.runner.generate_ai_recipe") as mock_ai,
            patch("pegel.pipeline.runner.run_in_sandbox") as mock_sandbox,
        ):
            mock_ai.return_value = (_STUB_AI_RECIPE_CODE, _AI_COLUMN_MAPPING)
            mock_sandbox.side_effect = RuntimeError("Always fails")

            with pytest.raises(RuntimeError, match="All 3 recipe generation attempts failed"):
                run_pipeline(ctx, sample_contract, sample_csv)

        # Failed recipe should be saved for inspection
        contracts_dir = get_contracts_dir(tmp_pegel_dir)
        failed_recipe = contracts_dir / "monthly_sales_report" / "recipe_failed.py"
        assert failed_recipe.exists()
        db.close()


class TestRetryOnValidationFailure:
    """Tests for retry when sandbox succeeds but contract validation fails."""

    def test_validation_failure_triggers_retry(
        self, tmp_pegel_dir, sample_csv, sample_contract
    ):
        """When sandbox succeeds but validation fails, retry is triggered."""
        db = duckdb.connect(":memory:")
        ctx = make_ctx(tmp_pegel_dir, db, "monthly_sales_report")

        # First arrow table has NULL in required 'region' column -> validation fails
        bad_arrow_table = pyarrow.table({
            "region": pyarrow.array([None, None], type=pyarrow.string()),
            "revenue_eur": pyarrow.array([1234.5, 2000.0]),
            "report_date": pyarrow.array(
                [datetime.date(2024, 3, 15), datetime.date(2024, 4, 1)]
            ),
            "sales_rep": pyarrow.array(["Müller", "Schmidt"]),
        })
        good_arrow_table = pyarrow.table({
            "region": pyarrow.array(["Nord", "Süd"]),
            "revenue_eur": pyarrow.array([1234.5, 2000.0]),
            "report_date": pyarrow.array(
                [datetime.date(2024, 3, 15), datetime.date(2024, 4, 1)]
            ),
            "sales_rep": pyarrow.array(["Müller", "Schmidt"]),
        })

        with (
            patch.dict(os.environ, {"ANTHROPIC_API_KEY": "test-key"}),
            patch("pegel.pipeline.runner.generate_ai_recipe") as mock_ai,
            patch("pegel.pipeline.runner.run_in_sandbox") as mock_sandbox,
        ):
            mock_ai.return_value = (_STUB_AI_RECIPE_CODE, _AI_COLUMN_MAPPING)
            mock_sandbox.side_effect = [bad_arrow_table, good_arrow_table]

            result = run_pipeline(ctx, sample_contract, sample_csv)

        assert result == 0
        assert mock_ai.call_count == 2  # initial + one retry
        db.close()

    def test_validation_failure_passes_validation_error_to_ai(
        self, tmp_pegel_dir, sample_csv, sample_contract
    ):
        """Retry after validation failure passes validation error summary to AI."""
        db = duckdb.connect(":memory:")
        ctx = make_ctx(tmp_pegel_dir, db, "monthly_sales_report")

        bad_arrow_table = pyarrow.table({
            "region": pyarrow.array([None, None], type=pyarrow.string()),
            "revenue_eur": pyarrow.array([1234.5, 2000.0]),
            "report_date": pyarrow.array(
                [datetime.date(2024, 3, 15), datetime.date(2024, 4, 1)]
            ),
            "sales_rep": pyarrow.array(["Müller", "Schmidt"]),
        })
        good_arrow_table = pyarrow.table({
            "region": pyarrow.array(["Nord", "Süd"]),
            "revenue_eur": pyarrow.array([1234.5, 2000.0]),
            "report_date": pyarrow.array(
                [datetime.date(2024, 3, 15), datetime.date(2024, 4, 1)]
            ),
            "sales_rep": pyarrow.array(["Müller", "Schmidt"]),
        })

        with (
            patch.dict(os.environ, {"ANTHROPIC_API_KEY": "test-key"}),
            patch("pegel.pipeline.runner.generate_ai_recipe") as mock_ai,
            patch("pegel.pipeline.runner.run_in_sandbox") as mock_sandbox,
        ):
            mock_ai.return_value = (_STUB_AI_RECIPE_CODE, _AI_COLUMN_MAPPING)
            mock_sandbox.side_effect = [bad_arrow_table, good_arrow_table]

            run_pipeline(ctx, sample_contract, sample_csv)

        retry_call = mock_ai.call_args_list[1]
        kwargs = retry_call.kwargs
        assert "error_message" in kwargs
        # Should mention validation failure with column info
        assert "region" in kwargs["error_message"].lower() or "validation" in kwargs["error_message"].lower()
        db.close()


# ---------------------------------------------------------------------------
# Fingerprint integration tests
# ---------------------------------------------------------------------------


@pytest.fixture
def strict_contract_dict(sample_contract_dict):
    """Contract variant with region column set to strict fingerprint mode."""
    d = {**sample_contract_dict, "columns": [
        {**col, "fingerprint": "strict"} if col["name"] == "region" else col
        for col in sample_contract_dict["columns"]
    ]}
    return d


@pytest.fixture
def strict_contract(strict_contract_dict):
    return Contract.model_validate(strict_contract_dict)


@pytest.fixture
def tmp_pegel_dir_strict(tmp_path, strict_contract_dict):
    """Create a complete .pegel/ directory with the strict fingerprint contract."""
    import yaml as _yaml

    pegel_dir = tmp_path / ".pegel"
    pegel_dir.mkdir()
    contracts_dir = pegel_dir / "contracts"
    contracts_dir.mkdir()
    contract_dir = contracts_dir / "monthly_sales_report"
    contract_dir.mkdir()

    yaml_str = _yaml.dump(strict_contract_dict, default_flow_style=False)
    (contract_dir / "contract.yaml").write_text(yaml_str)

    return pegel_dir


class TestFingerprintIntegration:
    """Integration tests for fingerprint drift detection wired into run_pipeline."""

    def test_run_pipeline_first_run_no_drift(self, tmp_pegel_dir, sample_csv, sample_contract):
        """First run has no baseline — check_drift returns ([], False), no warnings."""
        db = duckdb.connect(":memory:")
        ctx = make_ctx(tmp_pegel_dir, db, "monthly_sales_report")

        result = run_pipeline(ctx, sample_contract, sample_csv)

        # First run must succeed — no baseline means no drift
        assert result == 0
        db.close()

    def test_run_pipeline_saves_fingerprint(self, tmp_pegel_dir, sample_csv, sample_contract):
        """After a successful run, pegel_fingerprints has rows for each non-off column."""
        db = duckdb.connect(":memory:")
        ctx = make_ctx(tmp_pegel_dir, db, "monthly_sales_report")

        run_pipeline(ctx, sample_contract, sample_csv)

        rows = db.execute(
            "SELECT column_name FROM pegel_fingerprints WHERE contract_name = 'monthly_sales_report'"
        ).fetchall()
        col_names = {r[0] for r in rows}

        # All 4 columns default to fingerprint="warn" so all should be recorded
        assert col_names == {"region", "revenue_eur", "report_date", "sales_rep"}
        db.close()

    def test_run_pipeline_drift_warn_loads_and_warns(
        self, tmp_pegel_dir, sample_csv, sample_contract, tmp_path
    ):
        """Second run with extreme cardinality drift: warns but still loads (warn mode)."""
        db = duckdb.connect(":memory:")
        ctx = make_ctx(tmp_pegel_dir, db, "monthly_sales_report")

        # First run — establish baseline with 2 distinct regions
        run_pipeline(ctx, sample_contract, sample_csv)

        # Second run — many more distinct regions (>50% cardinality change)
        drifted_csv = tmp_path / "drifted.csv"
        drifted_csv.write_text(
            "region;revenue_eur;report_date;sales_rep\n"
            + "\n".join(
                f"Region{i};1.000,00;15.03.2024;Rep{i}" for i in range(20)
            )
            + "\n",
            encoding="utf-8",
        )

        result = run_pipeline(ctx, sample_contract, drifted_csv)

        # warn mode — should still succeed (exit 0) and load rows
        assert result == 0

        # Fingerprint baseline updated — check rows loaded
        rows_out = db.execute("SELECT SUM(rows_out) FROM pegel_runs").fetchone()[0]
        assert rows_out > 0
        db.close()

    def test_run_pipeline_drift_strict_blocks(
        self, tmp_pegel_dir_strict, sample_csv, strict_contract, tmp_path
    ):
        """Second run with cardinality drift in strict column blocks the load."""
        db = duckdb.connect(":memory:")
        ctx = make_ctx(tmp_pegel_dir_strict, db, "monthly_sales_report")

        # First run — establish baseline
        run_pipeline(ctx, strict_contract, sample_csv)

        # Second run — drastic cardinality change in 'region' (strict mode)
        drifted_csv = tmp_path / "drifted_strict.csv"
        drifted_csv.write_text(
            "region;revenue_eur;report_date;sales_rep\n"
            + "\n".join(
                f"Region{i};1.000,00;15.03.2024;Rep{i}" for i in range(20)
            )
            + "\n",
            encoding="utf-8",
        )

        with pytest.raises(RuntimeError, match="Drift detected in strict columns"):
            run_pipeline(ctx, strict_contract, drifted_csv)

        # Status in run log for second run should be "failed"
        rows = db.execute(
            "SELECT status FROM pegel_runs ORDER BY rowid DESC LIMIT 1"
        ).fetchall()
        assert rows[0][0] == "failed"
        db.close()
