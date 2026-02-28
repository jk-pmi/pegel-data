"""Tests for ConnectionManager — DuckDB lifecycle via context manager."""

from pathlib import Path

import duckdb
import pytest

from pegel.db.connection import ConnectionManager


class TestConnectionManagerContextManager:
    """ConnectionManager works as a context manager returning a DuckDB connection."""

    def test_enter_returns_duckdb_connection(self, tmp_path: Path) -> None:
        db_path = tmp_path / "test.duckdb"
        with ConnectionManager(db_path) as conn:
            assert isinstance(conn, duckdb.DuckDBPyConnection)

    def test_exit_closes_connection(self, tmp_path: Path) -> None:
        db_path = tmp_path / "test.duckdb"
        with ConnectionManager(db_path):
            pass  # connection opened and closed

        # After exit, a new connection can be opened (lock released)
        with ConnectionManager(db_path) as conn2:
            assert isinstance(conn2, duckdb.DuckDBPyConnection)

    def test_exit_releases_file_lock(self, tmp_path: Path) -> None:
        """After __exit__, the .duckdb file is not locked (can open new connection)."""
        db_path = tmp_path / "test.duckdb"
        with ConnectionManager(db_path):
            pass

        # If lock is released, this should not raise
        with ConnectionManager(db_path) as conn:
            result = conn.execute("SELECT 42").fetchone()
            assert result[0] == 42

    def test_exit_closes_on_exception(self, tmp_path: Path) -> None:
        """__exit__ closes connection even when an exception is raised inside the block."""
        db_path = tmp_path / "test.duckdb"
        with pytest.raises(ValueError):
            with ConnectionManager(db_path):
                raise ValueError("Simulated error")

        # Should be able to re-open after exception
        with ConnectionManager(db_path) as conn:
            assert conn is not None


class TestConnectionManagerInMemory:
    """ConnectionManager works with in-memory databases."""

    def test_in_memory_with_string(self) -> None:
        with ConnectionManager(":memory:") as conn:
            assert isinstance(conn, duckdb.DuckDBPyConnection)

    def test_in_memory_with_none(self) -> None:
        with ConnectionManager(None) as conn:
            assert isinstance(conn, duckdb.DuckDBPyConnection)

    def test_in_memory_sql_execution(self) -> None:
        with ConnectionManager(":memory:") as conn:
            conn.execute("CREATE TABLE t (x INTEGER)")
            conn.execute("INSERT INTO t VALUES (1)")
            result = conn.execute("SELECT x FROM t").fetchone()
            assert result[0] == 1


class TestConnectionManagerConnectMethod:
    """connect() behaves as a singleton per manager instance."""

    def test_connect_returns_connection(self) -> None:
        mgr = ConnectionManager(":memory:")
        try:
            conn = mgr.connect()
            assert isinstance(conn, duckdb.DuckDBPyConnection)
        finally:
            mgr.close()

    def test_connect_twice_returns_same_connection(self) -> None:
        mgr = ConnectionManager(":memory:")
        try:
            conn1 = mgr.connect()
            conn2 = mgr.connect()
            assert conn1 is conn2
        finally:
            mgr.close()

    def test_close_then_connect_creates_new_connection(self, tmp_path: Path) -> None:
        db_path = tmp_path / "test.duckdb"
        mgr = ConnectionManager(db_path)
        conn1 = mgr.connect()
        mgr.close()
        conn2 = mgr.connect()
        assert conn1 is not conn2
        mgr.close()

    def test_close_is_safe_when_not_connected(self) -> None:
        mgr = ConnectionManager(":memory:")
        # close() without prior connect() should not raise
        mgr.close()
        mgr.close()  # double close is also safe


class TestConnectionManagerErrors:
    """ConnectionManager raises clear errors when misconfigured."""

    def test_raises_when_parent_dir_doesnt_exist(self, tmp_path: Path) -> None:
        db_path = tmp_path / "nonexistent_dir" / "test.duckdb"
        with pytest.raises(Exception):
            with ConnectionManager(db_path):
                pass
