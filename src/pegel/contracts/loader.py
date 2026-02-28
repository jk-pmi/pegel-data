"""Contract YAML loader with user-friendly error formatting.

load_contract(path) -> Contract
  - Reads YAML with yaml.safe_load()
  - Validates via Contract.model_validate()
  - On ValidationError: raises ValueError with human-readable multi-line message
  - On YAMLError: raises ValueError with 'invalid YAML' message
  - On FileNotFoundError: re-raises as-is
"""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import ValidationError

from pegel.contracts.models import Contract


def _format_loc(loc: tuple) -> str:
    """Convert a Pydantic error location tuple to a human-readable path.

    Examples:
        ("columns", 0, "name") -> "Column 1 > name"
        ("target", "table")    -> "target > table"
        ("name",)              -> "name"
    """
    parts: list[str] = []
    i = 0
    while i < len(loc):
        segment = loc[i]
        if segment == "columns" and i + 1 < len(loc) and isinstance(loc[i + 1], int):
            # Merge "columns" + index into "Column N" (1-based for user display)
            col_idx = loc[i + 1]
            parts.append(f"Column {col_idx + 1}")
            i += 2
        else:
            parts.append(str(segment))
            i += 1
    return " > ".join(parts) if parts else "(root)"


def load_contract(path: Path) -> Contract:
    """Load and validate a contract from a YAML file.

    Args:
        path: Path to the contract YAML file.

    Returns:
        A validated Contract object.

    Raises:
        FileNotFoundError: If the file does not exist.
        ValueError: If the YAML is malformed or the contract is invalid.
            The error message is human-readable, never a raw pydantic traceback.
    """
    path = Path(path)

    # Read file — let FileNotFoundError propagate naturally
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise FileNotFoundError(f"Contract file not found: {path}") from None

    # Parse YAML
    try:
        raw = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ValueError(f"Invalid YAML in contract file '{path}': {exc}") from None

    if not isinstance(raw, dict):
        raise ValueError(
            f"Contract file '{path}' must be a YAML mapping (dict), got {type(raw).__name__}"
        )

    # Validate against Pydantic model
    try:
        return Contract.model_validate(raw)
    except ValidationError as exc:
        lines = [f"Contract validation failed: {path}"]
        for error in exc.errors(include_url=False):
            loc = _format_loc(error["loc"])
            msg = error["msg"]
            lines.append(f"  {loc}: {msg}")
        raise ValueError("\n".join(lines)) from None
