"""DuckDB connection lifecycle management via context manager."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

import duckdb


class ConnectionManager:
    """Manages a single DuckDB connection per CLI invocation.

    Opens the connection lazily via connect() or __enter__, and closes it
    cleanly in close() / __exit__. Always use as a context manager:

        with ConnectionManager(db_path) as conn:
            conn.execute(...)

    CRITICAL (per RESEARCH.md Pitfall 1): Never hold a connection open during
    interactive input. Open ConnectionManager AFTER all user input is gathered.
    DuckDB holds an exclusive write lock for the full connection lifetime.
    """

    def __init__(self, db_path: str | Path | None) -> None:
        """Initialize the manager with a database path.

        Args:
            db_path: Path to the DuckDB file, ":memory:" for in-memory, or
                     None for an anonymous in-memory database.
        """
        if db_path is None:
            self._db_path: str = ":memory:"
        else:
            self._db_path = str(db_path)
        self._conn: Optional[duckdb.DuckDBPyConnection] = None

    def connect(self) -> duckdb.DuckDBPyConnection:
        """Return the managed connection, creating it if not yet open.

        Returns:
            The DuckDB connection (singleton per manager instance).

        Raises:
            Exception: If the database file cannot be opened (e.g., parent
                directory does not exist, or file is locked by another process).
        """
        if self._conn is None:
            self._conn = duckdb.connect(self._db_path)
        return self._conn

    def close(self) -> None:
        """Close the connection if it is open. Safe to call multiple times."""
        if self._conn is not None:
            self._conn.close()
            self._conn = None

    def __enter__(self) -> duckdb.DuckDBPyConnection:
        """Open connection and return it for use in a with-block."""
        return self.connect()

    def __exit__(self, *args: object) -> None:
        """Close connection unconditionally on block exit (even on exceptions)."""
        self.close()
