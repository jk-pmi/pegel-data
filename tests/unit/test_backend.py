"""Tests for StorageBackend Protocol and LocalBackend implementation.

Also contains:
- MockBackend implementation (in-memory, dict-backed)
- Parameterized dual-backend pipeline tests
- Namespace package smoke test
- Reverse-dependency guard (no pegel.cli import from pegel-core)
"""

from __future__ import annotations

import ast
import pathlib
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


# ---------------------------------------------------------------------------
# MockBackend — in-memory, dict-backed StorageBackend for testing
# ---------------------------------------------------------------------------


class MockBackend:
    """In-memory backend for testing. Satisfies StorageBackend Protocol.

    Uses an in-memory DuckDB connection and dicts for recipe/fingerprint storage.
    Does NOT touch the real filesystem except for tmp_path-based contract dirs.
    """

    def __init__(self, tmp_path: Path) -> None:
        self._tmp_path = tmp_path
        self._contracts_dir = tmp_path / "contracts"
        self._contracts_dir.mkdir(parents=True, exist_ok=True)
        self._conn = duckdb.connect(":memory:")
        self.run_logs: list = []
        self._fingerprints: dict[str, dict[str, dict]] = {}
        self._recipes: dict[str, tuple[str, dict]] = {}

    def get_db_connection(self) -> duckdb.DuckDBPyConnection:
        return self._conn

    def get_contract_dir(self, contract_name: str) -> Path:
        d = self._contracts_dir / contract_name
        d.mkdir(parents=True, exist_ok=True)
        return d

    def get_contracts_dir(self) -> Path:
        return self._contracts_dir

    def write_run_log(self, entry) -> None:
        # Also persist to the DuckDB in-memory connection (for assertions via ctx.db_connection)
        from pegel.pipeline.loader import write_run_log
        write_run_log(
            self._conn,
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
        self.run_logs.append(entry)

    def save_fingerprint(self, contract_name: str, contract) -> None:
        from pegel.pipeline.fingerprint import save_fingerprint_baseline
        save_fingerprint_baseline(self._conn, contract_name, contract)

    def load_fingerprint_baseline(self, contract_name: str) -> dict:
        from pegel.pipeline.fingerprint import load_fingerprint_baseline
        return load_fingerprint_baseline(self._conn, contract_name)

    def save_recipe(self, contract_dir: Path, recipe_code: str, meta: dict) -> None:
        from pegel.pipeline.recipe import save_recipe
        save_recipe(contract_dir, recipe_code, meta)

    def load_cached_recipe(self, contract_dir: Path, source_sig: str, contract_hash: str):
        from pegel.pipeline.recipe import load_cached_recipe
        return load_cached_recipe(contract_dir, source_sig, contract_hash)

    def close(self) -> None:
        self._conn.close()

    def __enter__(self) -> "MockBackend":
        return self

    def __exit__(self, *args: object) -> None:
        self.close()


# ---------------------------------------------------------------------------
# MockBackend Protocol conformance tests
# ---------------------------------------------------------------------------


def test_mock_backend_satisfies_protocol(tmp_path: Path) -> None:
    """isinstance(MockBackend(tmp_path), StorageBackend) returns True."""
    from pegel.backend import StorageBackend

    backend = MockBackend(tmp_path)
    try:
        assert isinstance(backend, StorageBackend)
    finally:
        backend.close()


def test_mock_backend_get_db_connection(tmp_path: Path) -> None:
    """MockBackend returns an in-memory DuckDB connection."""
    backend = MockBackend(tmp_path)
    try:
        conn = backend.get_db_connection()
        assert isinstance(conn, duckdb.DuckDBPyConnection)
        # Verify it works
        result = conn.execute("SELECT 42").fetchone()[0]
        assert result == 42
    finally:
        backend.close()


def test_mock_backend_get_contract_dir(tmp_path: Path) -> None:
    """MockBackend returns a tmp_path-based contract directory."""
    backend = MockBackend(tmp_path)
    try:
        contract_dir = backend.get_contract_dir("sales")
        assert contract_dir.exists()
        assert contract_dir == tmp_path / "contracts" / "sales"
    finally:
        backend.close()


def test_mock_backend_write_run_log(tmp_path: Path) -> None:
    """MockBackend stores run log entries in .run_logs list."""
    import datetime
    from pegel.backend import RunLogEntry

    backend = MockBackend(tmp_path)
    try:
        entry = RunLogEntry(
            run_id="mock-001",
            run_at=datetime.datetime.now(datetime.timezone.utc),
            source_path="/tmp/test.csv",
            contract_name="sales",
            contract_version=1,
            recipe_source="stub",
            mode="run",
            rows_in=10,
            rows_out=10,
            pass_count=10,
            fail_count=0,
            pass_rate=1.0,
            status="success",
        )
        backend.write_run_log(entry)
        assert len(backend.run_logs) == 1
        assert backend.run_logs[0].run_id == "mock-001"
    finally:
        backend.close()


def test_mock_backend_save_and_load_recipe(tmp_path: Path) -> None:
    """MockBackend round-trips recipe code and meta."""
    backend = MockBackend(tmp_path)
    try:
        contract_dir = backend.get_contract_dir("sales")
        recipe_code = "def preflight(source_path, db): return {'ok': True, 'headers': []}\n"
        meta = {
            "source_signature": "sig123",
            "contract_hash": "hash456",
            "contract_version": 1,
            "created_at": "2026-01-01T00:00:00Z",
            "recipe_source": "stub",
        }
        backend.save_recipe(contract_dir, recipe_code, meta)
        module = backend.load_cached_recipe(contract_dir, "sig123", "hash456")
        assert module is not None
        assert hasattr(module, "preflight")

        miss = backend.load_cached_recipe(contract_dir, "wrong_sig", "hash456")
        assert miss is None
    finally:
        backend.close()


def test_mock_backend_save_and_load_fingerprint(tmp_path: Path) -> None:
    """MockBackend round-trips fingerprints via DuckDB in-memory storage."""
    import datetime
    backend = MockBackend(tmp_path)
    try:
        conn = backend.get_db_connection()
        # Create table and insert a direct row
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
        conn.execute(
            """
            INSERT INTO pegel_fingerprints
            (contract_name, column_name, null_rate, cardinality, detected_format, row_count, captured_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            ["test_contract", "col_a", 0.0, 10, "text", 100,
             datetime.datetime.now(datetime.timezone.utc)],
        )

        baseline = backend.load_fingerprint_baseline("test_contract")
        assert "col_a" in baseline
        assert baseline["col_a"]["null_rate"] == 0.0
        assert baseline["col_a"]["cardinality"] == 10
    finally:
        backend.close()


# ---------------------------------------------------------------------------
# Namespace package smoke test
# ---------------------------------------------------------------------------


def test_namespace_package_smoke() -> None:
    """Both pegel.pipeline.runner and pegel.cli.app are importable in same test."""
    from pegel.pipeline.runner import run_pipeline
    from pegel.cli.app import app

    assert callable(run_pipeline)
    assert app is not None


# ---------------------------------------------------------------------------
# Reverse-dependency guard: pegel-core must not import pegel.cli
# ---------------------------------------------------------------------------


def test_core_no_cli_import() -> None:
    """Scanning packages/pegel-core/src/pegel/ finds zero imports of pegel.cli."""
    core_dir = pathlib.Path("packages/pegel-core/src/pegel")
    violations = []
    for py_file in core_dir.rglob("*.py"):
        source = py_file.read_text()
        tree = ast.parse(source)
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                module = getattr(node, "module", "") or ""
                names = [a.name for a in getattr(node, "names", [])]
                for name in [module] + names:
                    if name and ("pegel.cli" in name):
                        violations.append(f"{py_file}: imports {name}")
    assert violations == [], f"Core imports CLI: {violations}"


# ---------------------------------------------------------------------------
# Parameterized dual-backend pipeline integration tests
# ---------------------------------------------------------------------------


def _make_dual_backend_params(tmp_path_factory):
    """Factory for backend fixture — creates LocalBackend and MockBackend setups."""
    import yaml
    from pegel.backend import LocalBackend
    from pegel.pipeline.context import RunContext

    sample_contract_dict = {
        "name": "sales_dual",
        "version": 1,
        "description": "Backend-agnostic pipeline test",
        "target": {
            "table": "sales.dual",
            "mode": "append",
            "connection": "local",
            "warehouse": "duckdb",
        },
        "columns": [
            {"name": "region", "type": "string", "required": True},
            {"name": "amount", "type": "float", "required": True},
        ],
    }

    # Create CSV source
    csv_tmp = tmp_path_factory.mktemp("csv")
    csv_path = csv_tmp / "test.csv"
    csv_path.write_text("region;amount\nNord;1234.50\nSüd;2000.00\n", encoding="utf-8")

    # Create .pegel/ dir with contract for LocalBackend
    local_tmp = tmp_path_factory.mktemp("local")
    pegel_dir = local_tmp / ".pegel"
    pegel_dir.mkdir()
    contracts_dir = pegel_dir / "contracts"
    contracts_dir.mkdir()
    contract_dir = contracts_dir / "sales_dual"
    contract_dir.mkdir()
    (contract_dir / "contract.yaml").write_text(
        yaml.dump(sample_contract_dict, default_flow_style=False)
    )

    # Create MockBackend setup
    mock_tmp = tmp_path_factory.mktemp("mock")

    return (
        sample_contract_dict,
        csv_path,
        pegel_dir,
        mock_tmp,
    )


@pytest.fixture(params=["local", "mock"])
def dual_backend_ctx(request, tmp_path_factory):
    """Fixture yielding (ctx, contract, csv_path) for both LocalBackend and MockBackend.

    Parameterized so the same test body runs against both implementations.
    """
    import yaml
    from pegel.backend import LocalBackend
    from pegel.contracts.models import Contract
    from pegel.pipeline.context import RunContext

    sample_contract_dict = {
        "name": "sales_dual",
        "version": 1,
        "description": "Backend-agnostic pipeline test",
        "target": {
            "table": "sales.dual_test",
            "mode": "append",
            "connection": "local",
            "warehouse": "duckdb",
        },
        "columns": [
            {"name": "region", "type": "string", "required": True},
            {"name": "amount", "type": "float", "required": True},
        ],
    }
    contract = Contract.model_validate(sample_contract_dict)

    # Shared CSV
    csv_tmp = tmp_path_factory.mktemp("csv_" + request.param)
    csv_path = csv_tmp / "test.csv"
    csv_path.write_text("region;amount\nNord;1234.50\nSüd;2000.00\n", encoding="utf-8")

    if request.param == "local":
        local_tmp = tmp_path_factory.mktemp("local")
        pegel_dir = local_tmp / ".pegel"
        pegel_dir.mkdir()
        contracts_dir = pegel_dir / "contracts"
        contracts_dir.mkdir()
        contract_dir_path = contracts_dir / "sales_dual"
        contract_dir_path.mkdir()
        (contract_dir_path / "contract.yaml").write_text(
            yaml.dump(sample_contract_dict, default_flow_style=False)
        )
        backend = LocalBackend(pegel_dir, db_path=":memory:")
        conn = backend.get_db_connection()
        ctx = RunContext(
            pegel_dir=pegel_dir,
            db_connection=conn,
            contract_name="sales_dual",
            backend=backend,
        )
        yield ctx, contract, csv_path
        backend.close()
    else:
        mock_tmp = tmp_path_factory.mktemp("mock")
        backend = MockBackend(mock_tmp)
        conn = backend.get_db_connection()
        # MockBackend: contract dir must exist for recipe caching
        backend.get_contract_dir("sales_dual")
        ctx = RunContext(
            pegel_dir=mock_tmp,
            db_connection=conn,
            contract_name="sales_dual",
            backend=backend,
        )
        yield ctx, contract, csv_path
        backend.close()


def test_pipeline_dual_backend(dual_backend_ctx):
    """run_pipeline produces exit 0 with identical behavior for both backends."""
    from pegel.pipeline.runner import run_pipeline

    ctx, contract, csv_path = dual_backend_ctx

    result = run_pipeline(ctx, contract, csv_path)

    assert result == 0, f"Expected exit 0, got {result}"

    # Verify run log was written (both backends persist to their DuckDB conn)
    rows = ctx.db_connection.execute(
        "SELECT status, mode FROM pegel_runs"
    ).fetchall()
    assert len(rows) == 1
    assert rows[0][0] == "success"
    assert rows[0][1] == "run"


def test_validate_pipeline_dual_backend(dual_backend_ctx):
    """validate_pipeline produces exit 0 with identical behavior for both backends."""
    from pegel.pipeline.runner import validate_pipeline

    ctx, contract, csv_path = dual_backend_ctx

    result = validate_pipeline(ctx, contract, csv_path)

    assert result == 0, f"Expected exit 0, got {result}"

    # No warehouse rows loaded in validate mode
    count = ctx.db_connection.execute(
        "SELECT COUNT(*) FROM information_schema.tables WHERE table_name = 'dual_test'"
    ).fetchone()[0]
    assert count == 0
