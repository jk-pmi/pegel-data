"""Tests for pegel status command.

TDD RED phase: tests written before implementation exists.

Tests use typer.testing.CliRunner and tmp_path fixtures with in-memory DuckDB.
find_pegel_dir and DB connections are patched for isolation.
"""

from __future__ import annotations

import datetime
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import duckdb
import pytest
import yaml
from typer.testing import CliRunner

from pegel.cli.app import app

runner = CliRunner()


# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------


SAMPLE_CONTRACT_YAML = """\
name: sales
version: 2
description: Sales data contract
target:
  table: warehouse.sales
columns:
  - name: amount
    type: float
  - name: date
    type: date
"""

# contract_hash computed from SAMPLE_CONTRACT_YAML (version=2, amount:float, date:date)
# via: compute_contract_hash(Contract.model_validate(...)) => "7e210d01ea1a"
SAMPLE_META = {
    "source_signature": "abc123def456",
    "contract_hash": "7e210d01ea1a",
    "contract_version": 2,
    "created_at": "2026-03-01T10:00:00+00:00",
    "recipe_source": "ai",
    "column_mapping": {},
}

SAMPLE_RECIPE_CODE = "# recipe\ndef transform(df): return df\n"


def make_pegel_dir(tmp_path: Path, contracts: list[dict]) -> Path:
    """Create a .pegel/ dir with given contracts under tmp_path.

    contracts: list of dicts with keys:
        - name (str)
        - yaml (str, optional, defaults to minimal valid YAML)
        - has_recipe (bool, optional)
        - meta (dict, optional)
    """
    pegel_dir = tmp_path / ".pegel"
    pegel_dir.mkdir(parents=True)
    (pegel_dir / "contracts").mkdir()

    for c in contracts:
        cname = c["name"]
        contract_dir = pegel_dir / "contracts" / cname
        contract_dir.mkdir(parents=True)

        # Write contract.yaml
        yaml_text = c.get(
            "yaml",
            f"name: {cname}\nversion: 1\ntarget:\n  table: t_{cname}\ncolumns:\n  - name: id\n    type: int\n",
        )
        (contract_dir / "contract.yaml").write_text(yaml_text, encoding="utf-8")

        if c.get("has_recipe", False):
            (contract_dir / "recipe.py").write_text(SAMPLE_RECIPE_CODE, encoding="utf-8")

        if "meta" in c:
            (contract_dir / "recipe_meta.json").write_text(
                json.dumps(c["meta"]), encoding="utf-8"
            )

    return pegel_dir


def make_db_with_runs(runs: list[dict]) -> duckdb.DuckDBPyConnection:
    """Create an in-memory DuckDB with pegel_runs pre-populated."""
    db = duckdb.connect(":memory:")
    db.execute("""
        CREATE TABLE pegel_runs (
            run_id           VARCHAR PRIMARY KEY,
            run_at           TIMESTAMP NOT NULL,
            source_path      VARCHAR NOT NULL,
            contract_name    VARCHAR NOT NULL,
            contract_version INTEGER NOT NULL,
            recipe_source    VARCHAR NOT NULL,
            mode             VARCHAR NOT NULL,
            rows_in          INTEGER,
            rows_out         INTEGER,
            pass_count       INTEGER,
            fail_count       INTEGER,
            pass_rate        DOUBLE,
            status           VARCHAR NOT NULL
        )
    """)
    for i, r in enumerate(runs):
        db.execute(
            """
            INSERT INTO pegel_runs VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                r.get("run_id", f"run-{i}"),
                r.get("run_at", datetime.datetime(2026, 3, 1, 10, 0, 0)),
                r.get("source_path", "/data/file.csv"),
                r.get("contract_name", "sales"),
                r.get("contract_version", 1),
                r.get("recipe_source", "ai"),
                r.get("mode", "append"),
                r.get("rows_in", 100),
                r.get("rows_out", 98),
                r.get("pass_count", 98),
                r.get("fail_count", 2),
                r.get("pass_rate", 0.98),
                r.get("status", "partial"),
            ],
        )
    return db


def make_db_with_fingerprints(
    contract_name: str, captured_at: datetime.datetime
) -> duckdb.DuckDBPyConnection:
    """Create in-memory DuckDB with pegel_fingerprints pre-populated."""
    db = duckdb.connect(":memory:")
    db.execute("""
        CREATE TABLE pegel_fingerprints (
            contract_name    VARCHAR NOT NULL,
            column_name      VARCHAR NOT NULL,
            null_rate        DOUBLE NOT NULL,
            cardinality      INTEGER NOT NULL,
            detected_format  VARCHAR NOT NULL,
            row_count        INTEGER NOT NULL,
            captured_at      TIMESTAMP NOT NULL,
            PRIMARY KEY (contract_name, column_name)
        )
    """)
    db.execute(
        """
        INSERT INTO pegel_fingerprints VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        [contract_name, "amount", 0.0, 100, "text", 100, captured_at],
    )
    return db


def invoke_status(tmp_path: Path, args: list[str], db: duckdb.DuckDBPyConnection | None = None) -> object:
    """Invoke `pegel status [args]` with pegel_dir and DB patched.

    Patches find_pegel_dir and LocalBackend so no real filesystem/DB access occurs.
    The provided db connection is injected via the mocked LocalBackend.
    """
    pegel_dir = tmp_path / ".pegel"
    if db is None:
        db = duckdb.connect(":memory:")

    # Build a mock LocalBackend context manager that returns the pre-built db.
    mock_backend = MagicMock()
    mock_backend.get_db_connection.return_value = db
    mock_backend.__enter__ = MagicMock(return_value=mock_backend)
    mock_backend.__exit__ = MagicMock(return_value=False)
    mock_local_backend_cls = MagicMock(return_value=mock_backend)

    with (
        patch("pegel.cli.cmd_status.find_pegel_dir", return_value=pegel_dir),
        patch("pegel.backend.LocalBackend", mock_local_backend_cls),
    ):
        return runner.invoke(app, ["status"] + args)


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_status_single_contract(tmp_path: Path) -> None:
    """Shows contract version, recipe state, last 5 runs as table."""
    make_pegel_dir(
        tmp_path,
        [{"name": "sales", "yaml": SAMPLE_CONTRACT_YAML, "has_recipe": True, "meta": SAMPLE_META}],
    )
    db = make_db_with_runs([
        {"contract_name": "sales", "status": "success", "run_at": datetime.datetime(2026, 3, 1, 9, 0, 0)},
    ])

    result = invoke_status(tmp_path, ["sales"], db=db)

    assert result.exit_code == 0, result.output
    assert "sales" in result.output
    # Should show version
    assert "2" in result.output
    # Should show last run status
    assert "success" in result.output


def test_status_recipe_states(tmp_path: Path) -> None:
    """Correctly shows recipe state: cached, missing, stale."""
    # Case 1: recipe.py + matching hash => "cached"
    make_pegel_dir(
        tmp_path / "cached",
        [{"name": "sales", "yaml": SAMPLE_CONTRACT_YAML, "has_recipe": True, "meta": SAMPLE_META}],
    )
    db1 = duckdb.connect(":memory:")
    result1 = invoke_status(tmp_path / "cached", ["sales"], db=db1)
    assert result1.exit_code == 0, result1.output
    assert "cached" in result1.output.lower()

    # Case 2: no recipe.py => "missing"
    make_pegel_dir(
        tmp_path / "missing",
        [{"name": "sales", "yaml": SAMPLE_CONTRACT_YAML, "has_recipe": False}],
    )
    db2 = duckdb.connect(":memory:")
    result2 = invoke_status(tmp_path / "missing", ["sales"], db=db2)
    assert result2.exit_code == 0, result2.output
    assert "missing" in result2.output.lower()

    # Case 3: recipe.py + mismatched hash => "stale"
    stale_meta = dict(SAMPLE_META)
    stale_meta["contract_hash"] = "wrong_hash_xyz"
    make_pegel_dir(
        tmp_path / "stale",
        [{"name": "sales", "yaml": SAMPLE_CONTRACT_YAML, "has_recipe": True, "meta": stale_meta}],
    )
    db3 = duckdb.connect(":memory:")
    result3 = invoke_status(tmp_path / "stale", ["sales"], db=db3)
    assert result3.exit_code == 0, result3.output
    assert "stale" in result3.output.lower()


def test_status_fingerprint_baseline_age(tmp_path: Path) -> None:
    """Shows fingerprint baseline age from pegel_fingerprints.captured_at."""
    make_pegel_dir(
        tmp_path,
        [{"name": "sales", "yaml": SAMPLE_CONTRACT_YAML, "has_recipe": True, "meta": SAMPLE_META}],
    )
    # Create DB with fingerprints captured 2 days ago
    captured = datetime.datetime(2026, 2, 27, 10, 0, 0)
    db = make_db_with_fingerprints("sales", captured)

    result = invoke_status(tmp_path, ["sales"], db=db)

    assert result.exit_code == 0, result.output
    # Should mention baseline or fingerprint info
    assert "baseline" in result.output.lower() or "fingerprint" in result.output.lower()
    # Should show something time-related (days ago, or the date)
    output_lower = result.output.lower()
    assert "days ago" in output_lower or "2026-02-27" in output_lower or "ago" in output_lower


def test_status_no_runs(tmp_path: Path) -> None:
    """Handles empty or missing pegel_runs (shows 'No runs yet')."""
    make_pegel_dir(
        tmp_path,
        [{"name": "sales", "yaml": SAMPLE_CONTRACT_YAML, "has_recipe": True, "meta": SAMPLE_META}],
    )
    db = duckdb.connect(":memory:")  # no tables at all

    result = invoke_status(tmp_path, ["sales"], db=db)

    assert result.exit_code == 0, result.output
    assert "No runs" in result.output or "no runs" in result.output.lower()


def test_status_all_contracts(tmp_path: Path) -> None:
    """No contract arg lists all contracts with status summary."""
    make_pegel_dir(
        tmp_path,
        [
            {"name": "sales", "yaml": SAMPLE_CONTRACT_YAML, "has_recipe": True, "meta": SAMPLE_META},
            {"name": "inventory", "has_recipe": False},
        ],
    )
    db = duckdb.connect(":memory:")

    result = invoke_status(tmp_path, [], db=db)

    assert result.exit_code == 0, result.output
    assert "sales" in result.output
    assert "inventory" in result.output


def test_status_json_output(tmp_path: Path) -> None:
    """--json outputs valid JSON with contract info, recipe state, runs."""
    make_pegel_dir(
        tmp_path,
        [{"name": "sales", "yaml": SAMPLE_CONTRACT_YAML, "has_recipe": True, "meta": SAMPLE_META}],
    )
    db = make_db_with_runs([
        {"contract_name": "sales", "status": "success"},
    ])

    result = invoke_status(tmp_path, ["sales", "--json"], db=db)

    assert result.exit_code == 0, result.output
    data = json.loads(result.output)
    assert "contract" in data or "name" in data
    assert "recipe_state" in data or "recipe" in data
    assert "runs" in data


def test_status_missing_contract(tmp_path: Path) -> None:
    """Invalid contract name prints helpful error message."""
    make_pegel_dir(tmp_path, [])  # no contracts

    db = duckdb.connect(":memory:")
    result = invoke_status(tmp_path, ["nonexistent"], db=db)

    assert result.exit_code != 0
    # Should mention the contract name
    assert "nonexistent" in result.output or "not found" in result.output.lower()
