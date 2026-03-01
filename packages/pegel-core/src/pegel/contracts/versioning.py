"""Contract versioning — append-only history.

bump_version(contract_dir, contract) -> Contract
  - Archives current contract.yaml to contract.v{N}.yaml
  - Writes new contract.yaml with version+1
  - Atomic write: write to .tmp, then rename

save_contract(contract_dir, contract) -> None
  - Writes contract to contract.yaml atomically (initial creation, no archival)
"""

from __future__ import annotations

import shutil
from pathlib import Path

import yaml

from pegel.contracts.models import Contract


def _dump_contract(contract: Contract) -> str:
    """Serialize contract to YAML string."""
    data = contract.model_dump(exclude_none=True)
    # Represent ColumnType enums as plain strings
    _stringify_enums(data)
    return yaml.dump(data, default_flow_style=False, allow_unicode=True, sort_keys=False)


def _stringify_enums(obj: object) -> None:
    """Recursively convert enum values to their .value string in-place."""
    if isinstance(obj, dict):
        for key, val in obj.items():
            if hasattr(val, "value"):
                obj[key] = val.value
            else:
                _stringify_enums(val)
    elif isinstance(obj, list):
        for i, item in enumerate(obj):
            if hasattr(item, "value"):
                obj[i] = item.value
            else:
                _stringify_enums(item)


def save_contract(contract_dir: Path, contract: Contract) -> None:
    """Write contract to contract.yaml atomically (no archival).

    Args:
        contract_dir: Directory where contract.yaml will be written.
        contract: Validated Contract object to persist.
    """
    contract_dir = Path(contract_dir)
    contract_dir.mkdir(parents=True, exist_ok=True)

    target = contract_dir / "contract.yaml"
    tmp = contract_dir / "contract.yaml.tmp"

    tmp.write_text(_dump_contract(contract), encoding="utf-8")
    tmp.rename(target)


def bump_version(contract_dir: Path, contract: Contract) -> Contract:
    """Archive current contract.yaml and write new version with incremented version.

    If contract.yaml does not exist, skips archival and writes the new version.

    Args:
        contract_dir: Directory containing (or that will contain) contract.yaml.
        contract: The already-validated Contract object. version field is the
            current version number that will be archived.

    Returns:
        A new Contract object with version incremented by 1.
    """
    contract_dir = Path(contract_dir)
    contract_dir.mkdir(parents=True, exist_ok=True)

    current_path = contract_dir / "contract.yaml"

    # Archive existing file if present
    if current_path.exists():
        archive_path = contract_dir / f"contract.v{contract.version}.yaml"
        shutil.copy2(current_path, archive_path)

    # Create new contract with incremented version
    updated = contract.model_copy(update={"version": contract.version + 1})

    # Write atomically
    tmp_path = contract_dir / "contract.yaml.tmp"
    tmp_path.write_text(_dump_contract(updated), encoding="utf-8")
    tmp_path.rename(current_path)

    return updated
