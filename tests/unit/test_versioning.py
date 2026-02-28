"""Tests for pegel.contracts.loader and pegel.contracts.versioning.

TDD RED phase: write all failing tests first.
"""

from pathlib import Path

import pytest
import yaml

from pegel.contracts.loader import load_contract
from pegel.contracts.models import Contract
from pegel.contracts.versioning import bump_version, save_contract


# ---------------------------------------------------------------------------
# Loader tests
# ---------------------------------------------------------------------------


def test_load_valid_yaml_returns_contract(tmp_path, sample_contract_yaml):
    """load_contract on a valid YAML file returns a Contract object."""
    contract_file = tmp_path / "contract.yaml"
    contract_file.write_text(sample_contract_yaml)

    contract = load_contract(contract_file)

    assert isinstance(contract, Contract)
    assert contract.name == "monthly_sales_report"
    assert len(contract.columns) == 4


def test_load_contract_column_names_normalized(tmp_path, sample_contract_yaml):
    """Column names are normalized to lowercase after loading."""
    contract_file = tmp_path / "contract.yaml"
    contract_file.write_text(sample_contract_yaml)

    contract = load_contract(contract_file)

    assert contract.columns[0].name == "region"


def test_load_invalid_yaml_raises_value_error(tmp_path):
    """load_contract on invalid contract YAML raises ValueError with human-readable message."""
    bad_yaml = """\
name: bad_contract
target:
  table: test
columns:
  - name: 123invalid
    type: string
"""
    contract_file = tmp_path / "contract.yaml"
    contract_file.write_text(bad_yaml)

    with pytest.raises(ValueError) as exc_info:
        load_contract(contract_file)

    error_msg = str(exc_info.value)
    # Must be human-readable, not raw pydantic internals
    assert "pydantic" not in error_msg.lower()
    assert "validationerror" not in error_msg.lower()
    # Should contain field path info
    assert "contract.yaml" in error_msg or "Column" in error_msg or "123invalid" in error_msg


def test_load_invalid_yaml_has_field_path(tmp_path):
    """Error message contains a human-readable field path."""
    bad_yaml = """\
name: bad_contract
target:
  table: test
columns:
  - name: 123invalid
    type: string
"""
    contract_file = tmp_path / "contract.yaml"
    contract_file.write_text(bad_yaml)

    with pytest.raises(ValueError) as exc_info:
        load_contract(contract_file)

    # Should contain column context
    msg = str(exc_info.value)
    assert "123invalid" in msg or "must start with a letter" in msg or "Column" in msg


def test_load_nonexistent_file_raises(tmp_path):
    """load_contract on a non-existent file raises FileNotFoundError or ValueError."""
    with pytest.raises((FileNotFoundError, ValueError)):
        load_contract(tmp_path / "does_not_exist.yaml")


def test_load_malformed_yaml_raises_value_error(tmp_path):
    """load_contract on malformed YAML raises ValueError with 'invalid YAML' message."""
    malformed = "name: [\nbroken yaml: {{\n"
    contract_file = tmp_path / "contract.yaml"
    contract_file.write_text(malformed)

    with pytest.raises(ValueError) as exc_info:
        load_contract(contract_file)

    assert "yaml" in str(exc_info.value).lower()


def test_load_multiple_errors_reported(tmp_path):
    """All validation errors are reported, not just the first one."""
    bad_yaml = """\
name: bad_contract
target:
  table: test
columns:
  - name: 123bad
    type: string
  - name: 456worse
    type: string
"""
    contract_file = tmp_path / "contract.yaml"
    contract_file.write_text(bad_yaml)

    with pytest.raises(ValueError) as exc_info:
        load_contract(contract_file)

    msg = str(exc_info.value)
    # At least two errors reported
    assert msg.count("must start with a letter") >= 2 or msg.count("Column") >= 2 or "123bad" in msg


# ---------------------------------------------------------------------------
# Versioning tests
# ---------------------------------------------------------------------------


def _make_contract(name: str = "test_contract", version: int = 1) -> Contract:
    """Return a minimal valid Contract object."""
    return Contract.model_validate(
        {
            "name": name,
            "version": version,
            "target": {"table": "test.table", "mode": "append", "connection": "local"},
            "columns": [{"name": "col_a", "type": "string"}],
        }
    )


def test_bump_version_creates_archive(tmp_path):
    """bump_version copies contract.yaml to contract.v{N}.yaml."""
    contract_dir = tmp_path / "my_contract"
    contract_dir.mkdir()

    # Write initial contract.yaml at version 1
    contract = _make_contract(version=1)
    save_contract(contract_dir, contract)

    # Now bump
    new_contract = bump_version(contract_dir, contract)

    assert (contract_dir / "contract.v1.yaml").exists(), "archive not created"
    assert (contract_dir / "contract.yaml").exists(), "new contract.yaml missing"
    assert new_contract.version == 2


def test_bump_version_increments_version(tmp_path):
    """bump_version returns a Contract with version incremented by 1."""
    contract_dir = tmp_path / "my_contract"
    contract_dir.mkdir()

    contract = _make_contract(version=3)
    save_contract(contract_dir, contract)

    new_contract = bump_version(contract_dir, contract)

    assert new_contract.version == 4
    assert (contract_dir / "contract.v3.yaml").exists()


def test_bump_version_archive_is_byte_identical(tmp_path):
    """The archived file is byte-identical to the original contract.yaml."""
    contract_dir = tmp_path / "my_contract"
    contract_dir.mkdir()

    contract = _make_contract(version=1)
    save_contract(contract_dir, contract)

    original_bytes = (contract_dir / "contract.yaml").read_bytes()

    bump_version(contract_dir, contract)

    archived_bytes = (contract_dir / "contract.v1.yaml").read_bytes()
    assert original_bytes == archived_bytes, "archived file differs from original"


def test_bump_version_writes_atomically(tmp_path):
    """bump_version does not leave .tmp files behind."""
    contract_dir = tmp_path / "my_contract"
    contract_dir.mkdir()

    contract = _make_contract(version=1)
    save_contract(contract_dir, contract)
    bump_version(contract_dir, contract)

    tmp_files = list(contract_dir.glob("*.tmp"))
    assert tmp_files == [], f"leftover .tmp files: {tmp_files}"


def test_bump_version_no_existing_file(tmp_path):
    """bump_version on a dir with no contract.yaml creates one at version+1."""
    contract_dir = tmp_path / "new_contract"
    contract_dir.mkdir()

    contract = _make_contract(version=1)
    # No save_contract call — no contract.yaml exists yet
    new_contract = bump_version(contract_dir, contract)

    assert (contract_dir / "contract.yaml").exists()
    assert new_contract.version == 2
    assert not (contract_dir / "contract.v1.yaml").exists()


def test_save_contract_creates_contract_yaml(tmp_path):
    """save_contract writes contract.yaml atomically without archiving."""
    contract_dir = tmp_path / "my_contract"
    contract_dir.mkdir()

    contract = _make_contract(version=1)
    save_contract(contract_dir, contract)

    assert (contract_dir / "contract.yaml").exists()

    loaded = load_contract(contract_dir / "contract.yaml")
    assert loaded.name == contract.name
    assert loaded.version == 1


def test_save_contract_no_tmp_leftover(tmp_path):
    """save_contract does not leave .tmp files behind."""
    contract_dir = tmp_path / "my_contract"
    contract_dir.mkdir()

    contract = _make_contract()
    save_contract(contract_dir, contract)

    tmp_files = list(contract_dir.glob("*.tmp"))
    assert tmp_files == [], f"leftover .tmp files: {tmp_files}"


# ---------------------------------------------------------------------------
# contracts __init__.py exports
# ---------------------------------------------------------------------------


def test_public_api_exports():
    """All public symbols are importable from pegel.contracts."""
    from pegel.contracts import (  # noqa: F401
        Contract,
        ColumnContract,
        ColumnType,
        bump_version,
        load_contract,
        save_contract,
    )
