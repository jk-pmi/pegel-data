"""Project configuration and directory discovery for pegel.

The .pegel/ directory is discovered by walking up from the current working
directory (or a specified start path), similar to how git finds .git/.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

PEGEL_DIR_NAME = ".pegel"


class PegelNotFoundError(Exception):
    """Raised when no .pegel/ project directory is found in the directory tree."""


def find_pegel_dir(start: Optional[Path] = None) -> Path:
    """Walk up from start (or CWD) to find the .pegel/ project directory.

    Args:
        start: Directory to start searching from. Defaults to Path.cwd().

    Returns:
        The .pegel/ Path (absolute) of the nearest ancestor containing it.

    Raises:
        PegelNotFoundError: When no .pegel/ directory is found up to the
            filesystem root.
    """
    search_root = (start or Path.cwd()).resolve()

    # Check the start directory itself, then each parent up to the root.
    candidates = [search_root] + list(search_root.parents)
    for directory in candidates:
        pegel_dir = directory / PEGEL_DIR_NAME
        if pegel_dir.is_dir():
            return pegel_dir

    raise PegelNotFoundError(
        f"Not a pegel project (no {PEGEL_DIR_NAME!r} directory found in {search_root} "
        "or any parent). Run `pegel init` to create one."
    )


def get_db_path(pegel_dir: Path) -> Path:
    """Return the path to the managed DuckDB file inside a .pegel/ directory.

    Args:
        pegel_dir: The .pegel/ directory Path.

    Returns:
        Path to data.duckdb inside pegel_dir.
    """
    return pegel_dir / "data.duckdb"


def get_contracts_dir(pegel_dir: Path) -> Path:
    """Return the path to the contracts/ directory inside a .pegel/ directory.

    Args:
        pegel_dir: The .pegel/ directory Path.

    Returns:
        Path to contracts/ inside pegel_dir.
    """
    return pegel_dir / "contracts"


def resolve_db_path(pegel_dir: Path, contract: "Contract") -> "str | Path":
    """Return the DuckDB connection string or path for the given contract.

    If contract.target.database is set, that value is returned as-is (supports
    MotherDuck `md:...` strings and arbitrary custom paths). Otherwise, the
    default local DuckDB file inside pegel_dir is returned.

    Args:
        pegel_dir: The .pegel/ directory Path.
        contract: The loaded Contract definition.

    Returns:
        A string (for MotherDuck / custom paths) or Path (for local DuckDB).
    """
    # Inline import to avoid circular imports (Contract imports from models,
    # which does not import from config).
    from pegel.contracts.models import Contract  # noqa: F401 — import for type reference

    if contract.target.database:
        return contract.target.database
    return get_db_path(pegel_dir)
