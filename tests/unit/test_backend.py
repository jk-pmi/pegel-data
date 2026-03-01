"""Tests for StorageBackend Protocol and LocalBackend implementation.

TDD test file written BEFORE implementation (RED phase).
"""

from __future__ import annotations

import typing
from pathlib import Path

import duckdb
import pytest


# ---------------------------------------------------------------------------
# Protocol existence and structure
# ---------------------------------------------------------------------------


def test_storage_backend_protocol_exists() -> None:
    """StorageBackend is importable from pegel.backend and is a typing.Protocol."""
    from pegel.backend import StorageBackend

    assert issubclass(StorageBackend, typing.Protocol)


def test_storage_backend_runtime_checkable() -> None:
    """StorageBackend is decorated with @runtime_checkable."""
    from pegel.backend import StorageBackend

    # @runtime_checkable adds __protocol_attrs__ and allows isinstance checks
    # A plain object with all required methods passes, else TypeError
    assert hasattr(StorageBackend, "__protocol_attrs__") or callable(
        getattr(StorageBackend, "_is_runtime_protocol", None)
    )
    # Also, try isinstance with a non-conforming object — should not raise TypeError
    # (TypeError means NOT runtime_checkable)
    try:
        result = isinstance(object(), StorageBackend)
        # Either True or False is fine — as long as it doesn't TypeError
        assert isinstance(result, bool)
    except TypeError:
        pytest.fail("StorageBackend is not @runtime_checkable")


# ---------------------------------------------------------------------------
# LocalBackend Protocol conformance
# ---------------------------------------------------------------------------


def test_local_backend_satisfies_protocol(tmp_path: Path) -> None:
    """isinstance(LocalBackend(pegel_dir), StorageBackend) returns True."""
    from pegel.backend import LocalBackend, StorageBackend

    pegel_dir = tmp_path / ".pegel"
    pegel_dir.mkdir()
    (pegel_dir / "contracts").mkdir()

    backend = LocalBackend(pegel_dir, db_path=":memory:")
    try:
        assert isinstance(backend, StorageBackend)
    finally:
        backend.close()


# ---------------------------------------------------------------------------
# LocalBackend.get_db_connection
# ---------------------------------------------------------------------------


def test_local_backend_get_db_connection(tmp_path: Path) -> None:
    """LocalBackend.get_db_connection() returns a live duckdb.DuckDBPyConnection.

    First call opens; subsequent calls return the same connection.
    """
    from pegel.backend import LocalBackend

    pegel_dir = tmp_path / ".pegel"
    pegel_dir.mkdir()
    (pegel_dir / "contracts").mkdir()

    backend = LocalBackend(pegel_dir, db_path=":memory:")
    try:
        conn1 = backend.get_db_connection()
        assert isinstance(conn1, duckdb.DuckDBPyConnection)

        # Second call returns same connection (lazy/cached)
        conn2 = backend.get_db_connection()
        assert conn1 is conn2
    finally:
        backend.close()


# ---------------------------------------------------------------------------
# LocalBackend directory helpers
# ---------------------------------------------------------------------------


def test_local_backend_get_contract_dir(tmp_path: Path) -> None:
    """LocalBackend.get_contract_dir('sales') returns pegel_dir/contracts/sales."""
    from pegel.backend import LocalBackend

    pegel_dir = tmp_path / ".pegel"
    pegel_dir.mkdir()
    (pegel_dir / "contracts").mkdir()

    backend = LocalBackend(pegel_dir, db_path=":memory:")
    try:
        result = backend.get_contract_dir("sales")
        assert result == pegel_dir / "contracts" / "sales"
    finally:
        backend.close()


def test_local_backend_get_contracts_dir(tmp_path: Path) -> None:
    """LocalBackend.get_contracts_dir() returns pegel_dir/contracts."""
    from pegel.backend import LocalBackend

    pegel_dir = tmp_path / ".pegel"
    pegel_dir.mkdir()
    (pegel_dir / "contracts").mkdir()

    backend = LocalBackend(pegel_dir, db_path=":memory:")
    try:
        result = backend.get_contracts_dir()
        assert result == pegel_dir / "contracts"
    finally:
        backend.close()


# ---------------------------------------------------------------------------
# LocalBackend context manager
# ---------------------------------------------------------------------------


def test_local_backend_context_manager(tmp_path: Path) -> None:
    """Using LocalBackend as context manager closes connection on exit."""
    from pegel.backend import LocalBackend

    pegel_dir = tmp_path / ".pegel"
    pegel_dir.mkdir()
    (pegel_dir / "contracts").mkdir()

    with LocalBackend(pegel_dir, db_path=":memory:") as backend:
        conn = backend.get_db_connection()
        assert isinstance(conn, duckdb.DuckDBPyConnection)
        # Connection is live inside context
        conn.execute("SELECT 1")

    # After context exit, connection should be closed (close() sets _conn to None)
    # Accessing _conn directly to verify cleanup
    assert backend._conn is None


def test_local_backend_close_idempotent(tmp_path: Path) -> None:
    """Calling close() twice does not raise."""
    from pegel.backend import LocalBackend

    pegel_dir = tmp_path / ".pegel"
    pegel_dir.mkdir()
    (pegel_dir / "contracts").mkdir()

    backend = LocalBackend(pegel_dir, db_path=":memory:")
    backend.get_db_connection()  # open connection
    backend.close()  # first close
    backend.close()  # second close — must not raise


# ---------------------------------------------------------------------------
# LocalBackend.write_run_log
# ---------------------------------------------------------------------------


def test_local_backend_write_run_log(tmp_path: Path) -> None:
    """LocalBackend.write_run_log(entry) persists to pegel_runs table in DuckDB."""
    import datetime

    from pegel.backend import LocalBackend, RunLogEntry

    pegel_dir = tmp_path / ".pegel"
    pegel_dir.mkdir()
    (pegel_dir / "contracts").mkdir()

    with LocalBackend(pegel_dir, db_path=":memory:") as backend:
        conn = backend.get_db_connection()

        entry = RunLogEntry(
            run_id="test-run-001",
            run_at=datetime.datetime.now(datetime.timezone.utc),
            source_path="/data/test.csv",
            contract_name="sales",
            contract_version=1,
            recipe_source="stub",
            mode="run",
            rows_in=100,
            rows_out=95,
            pass_count=95,
            fail_count=5,
            pass_rate=0.95,
            status="partial",
        )

        backend.write_run_log(entry)

        # Verify it was written
        rows = conn.execute(
            "SELECT run_id, contract_name, status FROM pegel_runs"
        ).fetchall()
        assert len(rows) == 1
        assert rows[0][0] == "test-run-001"
        assert rows[0][1] == "sales"
        assert rows[0][2] == "partial"


# ---------------------------------------------------------------------------
# LocalBackend.save_recipe / load_cached_recipe
# ---------------------------------------------------------------------------


def test_local_backend_save_and_load_recipe(tmp_path: Path) -> None:
    """LocalBackend.save_recipe() and load_cached_recipe() round-trip correctly."""
    from pegel.backend import LocalBackend

    pegel_dir = tmp_path / ".pegel"
    pegel_dir.mkdir()
    (pegel_dir / "contracts").mkdir()

    contract_dir = tmp_path / "contract_dir"
    contract_dir.mkdir()

    recipe_code = "def preflight(source_path, db): return {'ok': True, 'headers': []}\n"
    meta = {
        "source_signature": "abc123",
        "contract_hash": "def456",
        "contract_version": 1,
        "created_at": "2026-01-01T00:00:00Z",
        "recipe_source": "stub",
    }

    with LocalBackend(pegel_dir, db_path=":memory:") as backend:
        # Save recipe
        backend.save_recipe(contract_dir, recipe_code, meta)

        # Verify files were created
        assert (contract_dir / "recipe.py").exists()
        assert (contract_dir / "recipe_meta.json").exists()

        # Load cached recipe
        module = backend.load_cached_recipe(contract_dir, "abc123", "def456")
        assert module is not None
        assert hasattr(module, "preflight")

        # Wrong signature should miss cache
        miss = backend.load_cached_recipe(contract_dir, "wrong_sig", "def456")
        assert miss is None


# ---------------------------------------------------------------------------
# LocalBackend.save_fingerprint / load_fingerprint_baseline
# ---------------------------------------------------------------------------


def test_local_backend_save_and_load_fingerprint(tmp_path: Path) -> None:
    """LocalBackend.save_fingerprint() and load_fingerprint_baseline() round-trip correctly."""
    from unittest.mock import MagicMock

    from pegel.backend import LocalBackend

    pegel_dir = tmp_path / ".pegel"
    pegel_dir.mkdir()
    (pegel_dir / "contracts").mkdir()

    with LocalBackend(pegel_dir, db_path=":memory:") as backend:
        conn = backend.get_db_connection()

        # Create a mock contract for save_fingerprint_baseline
        mock_contract = MagicMock()
        mock_contract.name = "test_contract"
        mock_contract.columns = []  # No columns means save is a no-op (table still created)

        # Ensure fingerprint table exists before loading
        conn.execute("""
            CREATE TABLE IF NOT EXISTS pegel_fingerprints (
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

        # Insert a direct row for testing load
        import datetime
        conn.execute(
            """
            INSERT INTO pegel_fingerprints
            (contract_name, column_name, null_rate, cardinality, detected_format, row_count, captured_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            ["test_contract", "col_a", 0.0, 10, "text", 100,
             datetime.datetime.now(datetime.timezone.utc)],
        )

        # Load baseline via LocalBackend
        baseline = backend.load_fingerprint_baseline("test_contract")
        assert "col_a" in baseline
        assert baseline["col_a"]["null_rate"] == 0.0
        assert baseline["col_a"]["cardinality"] == 10
        assert baseline["col_a"]["detected_format"] == "text"
        assert baseline["col_a"]["row_count"] == 100

        # Empty contract — save does not crash
        backend.save_fingerprint("test_contract", mock_contract)


# ---------------------------------------------------------------------------
# RunContext backend field
# ---------------------------------------------------------------------------


def test_run_context_backend_field() -> None:
    """RunContext accepts optional backend kwarg; defaults to None."""
    from unittest.mock import MagicMock

    import duckdb

    from pegel.pipeline.context import RunContext

    conn = duckdb.connect(":memory:")
    try:
        # Without backend — defaults to None
        ctx_no_backend = RunContext(
            pegel_dir=Path("/tmp"),
            db_connection=conn,
        )
        assert ctx_no_backend.backend is None

        # With backend kwarg — stores it
        mock_backend = MagicMock()
        ctx_with_backend = RunContext(
            pegel_dir=Path("/tmp"),
            db_connection=conn,
            backend=mock_backend,
        )
        assert ctx_with_backend.backend is mock_backend
    finally:
        conn.close()
