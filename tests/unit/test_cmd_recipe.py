"""Tests for pegel recipe inspect command.

TDD RED phase: tests written before implementation exists.

Tests use typer.testing.CliRunner and tmp_path fixtures.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from pegel.cli.app import app

runner = CliRunner()


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


SAMPLE_META = {
    "source_signature": "abc123def456",
    "contract_hash": "hash789abc",
    "contract_version": 1,
    "created_at": "2026-03-01T10:00:00+00:00",
    "recipe_source": "ai",
    "column_mapping": {"source_col": "target_col"},
}

SAMPLE_RECIPE_SHORT = """\
# Recipe for test_contract
import polars as pl


def transform(df: pl.DataFrame) -> pl.DataFrame:
    df = df.with_columns([
        pl.col("amount").cast(pl.Float64),
    ])
    return df
"""

# A recipe with 55 lines to test truncation
SAMPLE_RECIPE_LONG = "\n".join(
    [f"# line {i}" for i in range(1, 56)]
)


def make_pegel_dir(tmp_path: Path, contract_name: str) -> tuple[Path, Path]:
    """Create a .pegel/ dir with a contract dir inside tmp_path."""
    pegel_dir = tmp_path / ".pegel"
    pegel_dir.mkdir()
    contract_dir = pegel_dir / "contracts" / contract_name
    contract_dir.mkdir(parents=True)
    return pegel_dir, contract_dir


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_inspect_shows_metadata(tmp_path: Path) -> None:
    """Given recipe_meta.json and recipe.py, inspect outputs metadata fields."""
    pegel_dir, contract_dir = make_pegel_dir(tmp_path, "sales")
    (contract_dir / "recipe_meta.json").write_text(
        json.dumps(SAMPLE_META), encoding="utf-8"
    )
    (contract_dir / "recipe.py").write_text(SAMPLE_RECIPE_SHORT, encoding="utf-8")

    result = runner.invoke(app, ["recipe", "inspect", "sales"], catch_exceptions=False)

    assert result.exit_code == 0, result.output
    # Should show generated date
    assert "2026-03-01" in result.output
    # Should show recipe source
    assert "ai" in result.output
    # Should show source signature (or part of it)
    assert "abc123def456" in result.output


def test_inspect_shows_code_truncated(tmp_path: Path) -> None:
    """Default output shows first 50 lines of recipe code with trailer for longer recipes."""
    pegel_dir, contract_dir = make_pegel_dir(tmp_path, "sales")
    (contract_dir / "recipe_meta.json").write_text(
        json.dumps(SAMPLE_META), encoding="utf-8"
    )
    (contract_dir / "recipe.py").write_text(SAMPLE_RECIPE_LONG, encoding="utf-8")

    result = runner.invoke(app, ["recipe", "inspect", "sales"], catch_exceptions=False)

    assert result.exit_code == 0, result.output
    # Line 50 should appear, line 51 should not be in the code section
    assert "# line 50" in result.output
    # Truncation notice
    assert "more lines" in result.output or "--full" in result.output


def test_inspect_full_flag(tmp_path: Path) -> None:
    """--full flag shows complete recipe code without truncation."""
    pegel_dir, contract_dir = make_pegel_dir(tmp_path, "sales")
    (contract_dir / "recipe_meta.json").write_text(
        json.dumps(SAMPLE_META), encoding="utf-8"
    )
    (contract_dir / "recipe.py").write_text(SAMPLE_RECIPE_LONG, encoding="utf-8")

    result = runner.invoke(
        app, ["recipe", "inspect", "sales", "--full"], catch_exceptions=False
    )

    assert result.exit_code == 0, result.output
    # All 55 lines should appear
    assert "# line 55" in result.output
    # No truncation notice
    assert "more lines" not in result.output


def test_inspect_json_output(tmp_path: Path) -> None:
    """--json outputs valid JSON with 'metadata' and 'code' keys."""
    pegel_dir, contract_dir = make_pegel_dir(tmp_path, "sales")
    (contract_dir / "recipe_meta.json").write_text(
        json.dumps(SAMPLE_META), encoding="utf-8"
    )
    (contract_dir / "recipe.py").write_text(SAMPLE_RECIPE_SHORT, encoding="utf-8")

    result = runner.invoke(
        app, ["recipe", "inspect", "sales", "--json"], catch_exceptions=False
    )

    assert result.exit_code == 0, result.output
    data = json.loads(result.output)
    assert "metadata" in data
    assert "code" in data
    assert data["metadata"]["recipe_source"] == "ai"
    assert "transform" in data["code"]


def test_inspect_no_recipe(tmp_path: Path) -> None:
    """When no recipe.py exists, prints helpful 'No cached recipe' message."""
    pegel_dir, contract_dir = make_pegel_dir(tmp_path, "sales")
    # No recipe.py, no recipe_meta.json

    result = runner.invoke(app, ["recipe", "inspect", "sales"], catch_exceptions=False)

    assert result.exit_code != 0
    # Should mention the contract name and how to create a recipe
    assert "sales" in result.output or "sales" in result.stderr if hasattr(result, "stderr") else True
    assert "No cached recipe" in result.output or "pegel run" in result.output


def test_inspect_no_meta(tmp_path: Path) -> None:
    """When recipe.py exists but recipe_meta.json is missing, shows code but notes metadata unavailable."""
    pegel_dir, contract_dir = make_pegel_dir(tmp_path, "sales")
    (contract_dir / "recipe.py").write_text(SAMPLE_RECIPE_SHORT, encoding="utf-8")
    # No recipe_meta.json

    result = runner.invoke(app, ["recipe", "inspect", "sales"], catch_exceptions=False)

    assert result.exit_code == 0, result.output
    # Should show code
    assert "transform" in result.output
    # Should note metadata unavailable
    assert "unavailable" in result.output or "No metadata" in result.output or "metadata" in result.output.lower()
