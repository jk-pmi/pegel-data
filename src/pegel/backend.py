"""StorageBackend Protocol and LocalBackend implementation.

Defines the abstraction boundary between pipeline logic and storage I/O.
LocalBackend wraps the existing filesystem/DuckDB behavior, providing a
zero-behavior-change implementation for the CLI. A future SaaS backend
can implement StorageBackend without touching any pipeline code.

Public API
----------
RunLogEntry   — dataclass with all fields for a single pipeline run log entry
StorageBackend — typing.Protocol (@runtime_checkable) defining the I/O contract
LocalBackend  — Protocol implementation using .pegel/ filesystem layout
"""

from __future__ import annotations

import datetime
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any, Optional

import duckdb

if TYPE_CHECKING:
    pass


# ---------------------------------------------------------------------------
# RunLogEntry — data carrier for run log persistence
# ---------------------------------------------------------------------------


@dataclass
class RunLogEntry:
    """All fields for a single pipeline run log entry.

    This dataclass is passed to StorageBackend.write_run_log() so callers
    don't need to pass a dozen keyword arguments.

    Attributes:
        run_id: Unique run identifier (UUID hex string).
        run_at: UTC timestamp of when the run completed.
        source_path: Absolute path to the source file as a string.
        contract_name: Name of the contract (e.g. "sales_report").
        contract_version: Integer version from the contract YAML.
        recipe_source: One of "cached", "stub", "ai", or "ai-retry-N".
        mode: One of "run" or "validate".
        rows_in: Number of rows parsed from the source file.
        rows_out: Number of rows written to the warehouse table.
        pass_count: Number of rows that passed validation.
        fail_count: Number of rows that failed validation.
        pass_rate: Fraction of rows that passed (0.0–1.0).
        status: One of "success", "partial", or "failed".
    """

    run_id: str
    run_at: datetime.datetime
    source_path: str
    contract_name: str
    contract_version: int
    recipe_source: str
    mode: str
    rows_in: int
    rows_out: int
    pass_count: int
    fail_count: int
    pass_rate: float
    status: str


# ---------------------------------------------------------------------------
# StorageBackend Protocol
# ---------------------------------------------------------------------------


from typing import Protocol, runtime_checkable  # noqa: E402


@runtime_checkable
class StorageBackend(Protocol):
    """Protocol defining the I/O contract for pegel storage backends.

    All pipeline code that needs to persist or retrieve data should depend
    on this protocol rather than concrete implementations. This makes the
    architecture SaaS-ready: a cloud backend can implement these methods
    without touching any pipeline logic.

    Implementations must be context managers (__enter__/__exit__) for safe
    DuckDB connection lifecycle management.
    """

    def get_db_connection(self) -> duckdb.DuckDBPyConnection:
        """Return the active DuckDB connection (lazy, cached per instance)."""
        ...

    def get_contract_dir(self, contract_name: str) -> Path:
        """Return the directory for a named contract."""
        ...

    def get_contracts_dir(self) -> Path:
        """Return the root contracts directory."""
        ...

    def write_run_log(self, entry: RunLogEntry) -> None:
        """Persist a run log entry to storage."""
        ...

    def save_fingerprint(self, contract_name: str, contract: Any) -> None:
        """Compute and persist fingerprint baseline for the current staging table."""
        ...

    def load_fingerprint_baseline(self, contract_name: str) -> dict[str, dict]:
        """Load stored fingerprint baseline for a contract."""
        ...

    def save_recipe(self, contract_dir: Path, recipe_code: str, meta: dict) -> None:
        """Persist recipe code and metadata atomically."""
        ...

    def load_cached_recipe(
        self, contract_dir: Path, source_sig: str, contract_hash: str
    ) -> Any:
        """Return cached recipe module if cache keys match, else None."""
        ...

    def close(self) -> None:
        """Close any open connections and release resources."""
        ...


# ---------------------------------------------------------------------------
# LocalBackend — filesystem + DuckDB implementation
# ---------------------------------------------------------------------------


class LocalBackend:
    """StorageBackend implementation using the .pegel/ filesystem layout.

    Wraps the existing ConnectionManager, config helpers, and pipeline
    functions. This is a drop-in for LocalBackend — CLI users see zero
    behavioral change.

    All delegation imports are inline (inside methods) to avoid circular imports.

    Usage as context manager (recommended):

        with LocalBackend(pegel_dir) as backend:
            conn = backend.get_db_connection()
            ...

    Or manually:

        backend = LocalBackend(pegel_dir)
        conn = backend.get_db_connection()
        # ... do work ...
        backend.close()
    """

    def __init__(self, pegel_dir: Path, db_path: "str | Path | None" = None) -> None:
        """Initialize with a pegel directory and optional DB path override.

        Args:
            pegel_dir: The .pegel/ project directory path.
            db_path: Optional DuckDB connection string or path. When None,
                     uses get_db_path(pegel_dir) (the default local DuckDB file).
                     Pass ":memory:" for in-memory (useful for tests).
                     Pass a MotherDuck "md:..." string for cloud storage.
        """
        self._pegel_dir = Path(pegel_dir)
        self._db_path_override: "str | Path | None" = db_path
        self._cm = None  # ConnectionManager, created lazily
        self._conn: Optional[duckdb.DuckDBPyConnection] = None

    # -- Context manager support -----------------------------------------------

    def __enter__(self) -> "LocalBackend":
        """Enter context — returns self for use in with-block."""
        return self

    def __exit__(self, *args: object) -> None:
        """Exit context — close connection unconditionally."""
        self.close()

    # -- Connection management -------------------------------------------------

    def get_db_connection(self) -> duckdb.DuckDBPyConnection:
        """Return the active DuckDB connection, opening it lazily on first call.

        Subsequent calls return the same connection (singleton per backend instance).
        """
        if self._conn is None:
            from pegel.config import get_db_path
            from pegel.db.connection import ConnectionManager

            if self._db_path_override is not None:
                db_path = self._db_path_override
            else:
                db_path = get_db_path(self._pegel_dir)

            self._cm = ConnectionManager(db_path)
            self._conn = self._cm.connect()
        return self._conn

    def close(self) -> None:
        """Close the DuckDB connection if open. Safe to call multiple times."""
        if self._cm is not None:
            self._cm.close()
            self._cm = None
        self._conn = None

    # -- Directory helpers -----------------------------------------------------

    def get_contract_dir(self, contract_name: str) -> Path:
        """Return the directory for a named contract inside .pegel/contracts/."""
        return self.get_contracts_dir() / contract_name

    def get_contracts_dir(self) -> Path:
        """Return the root contracts/ directory inside .pegel/."""
        from pegel.config import get_contracts_dir

        return get_contracts_dir(self._pegel_dir)

    # -- Run log ---------------------------------------------------------------

    def write_run_log(self, entry: RunLogEntry) -> None:
        """Persist a run log entry to the pegel_runs table in DuckDB.

        Delegates to pegel.pipeline.loader.write_run_log, unpacking all
        RunLogEntry fields into keyword arguments.
        """
        from pegel.pipeline.loader import write_run_log

        db = self.get_db_connection()
        write_run_log(
            db,
            run_id=entry.run_id,
            source_path=entry.source_path,
            contract_name=entry.contract_name,
            contract_version=entry.contract_version,
            recipe_source=entry.recipe_source,
            mode=entry.mode,
            rows_in=entry.rows_in,
            rows_out=entry.rows_out,
            pass_count=entry.pass_count,
            fail_count=entry.fail_count,
            pass_rate=entry.pass_rate,
            status=entry.status,
        )

    # -- Fingerprint -----------------------------------------------------------

    def save_fingerprint(self, contract_name: str, contract: Any) -> None:
        """Compute and persist fingerprint baseline for the current staging table.

        Delegates to pegel.pipeline.fingerprint.save_fingerprint_baseline.
        The staging table (_pegel_staging) must exist in the DuckDB connection.
        """
        from pegel.pipeline.fingerprint import save_fingerprint_baseline

        db = self.get_db_connection()
        save_fingerprint_baseline(db, contract_name, contract)

    def load_fingerprint_baseline(self, contract_name: str) -> dict[str, dict]:
        """Load stored fingerprint baseline for a contract from DuckDB.

        Returns an empty dict when no baseline exists.
        """
        from pegel.pipeline.fingerprint import load_fingerprint_baseline

        db = self.get_db_connection()
        return load_fingerprint_baseline(db, contract_name)

    # -- Recipe cache ----------------------------------------------------------

    def save_recipe(self, contract_dir: Path, recipe_code: str, meta: dict) -> None:
        """Persist recipe code and metadata to contract_dir atomically.

        Delegates to pegel.pipeline.recipe.save_recipe.
        """
        from pegel.pipeline.recipe import save_recipe

        save_recipe(contract_dir, recipe_code, meta)

    def load_cached_recipe(
        self, contract_dir: Path, source_sig: str, contract_hash: str
    ) -> Any:
        """Return cached recipe module if cache keys match, else None.

        Delegates to pegel.pipeline.recipe.load_cached_recipe.
        """
        from pegel.pipeline.recipe import load_cached_recipe

        return load_cached_recipe(contract_dir, source_sig, contract_hash)
