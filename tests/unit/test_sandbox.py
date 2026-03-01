"""Tests for the sandboxed recipe execution engine.

Tests are organised by requirement:
  SBOX-01 — In-memory DuckDB isolation
  SBOX-02 — Import allowlist
  SBOX-03 — Time limit / memory limit enforcement
  SBOX-04 — Filesystem isolation
"""

from __future__ import annotations

import sys
import textwrap
from pathlib import Path

import pyarrow
import pytest

from pegel.pipeline.sandbox import run_in_sandbox


# ---------------------------------------------------------------------------
# Helpers / fixtures
# ---------------------------------------------------------------------------

def _contract():
    """Build a minimal Contract for tests that need one."""
    from pegel.contracts.models import ColumnContract, ColumnType, Contract, TargetSpec

    return Contract(
        name="test_contract",
        target=TargetSpec(table="test_table"),
        columns=[
            ColumnContract(name="value", type=ColumnType.STRING),
        ],
    )


def _recipe(body: str) -> str:
    """Wrap body in a minimal preflight+extract recipe that satisfies the interface."""
    return textwrap.dedent(f"""\
        def preflight(source_path, db):
            return {{"ok": True, "headers": ["value"]}}

        def extract(source_path, db, contract):
            db.execute("CREATE OR REPLACE TABLE _pegel_staging AS SELECT 'test' AS value")
            return "_pegel_staging"

        {body}
    """)


MINIMAL_RECIPE = textwrap.dedent("""\
    def preflight(source_path, db):
        return {"ok": True, "headers": ["value"]}

    def extract(source_path, db, contract):
        db.execute("CREATE OR REPLACE TABLE _pegel_staging AS SELECT 'hello' AS value")
        return "_pegel_staging"
""")


# ---------------------------------------------------------------------------
# SBOX-01: In-memory DuckDB isolation
# ---------------------------------------------------------------------------

class TestInMemoryIsolation:
    """run_in_sandbox uses a fresh in-memory DuckDB — zero warehouse access."""

    def test_recipe_can_create_and_query_table(self, tmp_path):
        """Basic happy-path: recipe creates staging table, returns pyarrow.Table."""
        contract = _contract()
        result = run_in_sandbox(MINIMAL_RECIPE, tmp_path / "dummy.csv", contract)
        assert isinstance(result, pyarrow.Table)
        assert result.num_rows == 1

    def test_returns_pyarrow_table_not_string(self, tmp_path):
        """run_in_sandbox returns pyarrow.Table, not a table-name string."""
        contract = _contract()
        result = run_in_sandbox(MINIMAL_RECIPE, tmp_path / "dummy.csv", contract)
        assert not isinstance(result, str)

    def test_staging_table_does_not_leak_to_warehouse(self, tmp_path):
        """After sandbox returns, the staging table must NOT exist in an external connection."""
        import duckdb

        contract = _contract()
        run_in_sandbox(MINIMAL_RECIPE, tmp_path / "dummy.csv", contract)

        # The external warehouse connection should have no knowledge of _pegel_staging
        external = duckdb.connect(":memory:")
        tables = external.execute("SHOW TABLES").fetchall()
        names = [row[0] for row in tables]
        assert "_pegel_staging" not in names
        external.close()

    def test_sandbox_connection_closed_after_success(self, tmp_path):
        """Sandbox connection is closed after successful execution."""
        # We can't inspect the internal connection directly, but if it's leaked
        # it will eventually show up in object counts.  The simplest proxy: run
        # sandbox twice and confirm neither call raises "already closed" errors.
        contract = _contract()
        run_in_sandbox(MINIMAL_RECIPE, tmp_path / "dummy.csv", contract)
        run_in_sandbox(MINIMAL_RECIPE, tmp_path / "dummy.csv", contract)

    def test_sandbox_connection_closed_after_error(self, tmp_path):
        """Sandbox connection is closed even when recipe raises an error."""
        bad_recipe = textwrap.dedent("""\
            def preflight(source_path, db):
                return {"ok": True, "headers": ["value"]}

            def extract(source_path, db, contract):
                raise ValueError("intentional error")
        """)
        contract = _contract()
        with pytest.raises(RuntimeError):
            run_in_sandbox(bad_recipe, tmp_path / "dummy.csv", contract)
        # Confirm subsequent runs still work (connection was released)
        run_in_sandbox(MINIMAL_RECIPE, tmp_path / "dummy.csv", contract)


# ---------------------------------------------------------------------------
# SBOX-02: Import allowlist
# ---------------------------------------------------------------------------

class TestImportAllowlist:
    """Only duckdb, re, datetime, math, decimal are importable inside a recipe."""

    def _import_recipe(self, module_name: str) -> str:
        return textwrap.dedent(f"""\
            import {module_name}

            def preflight(source_path, db):
                return {{"ok": True, "headers": ["value"]}}

            def extract(source_path, db, contract):
                db.execute("CREATE OR REPLACE TABLE _pegel_staging AS SELECT 'x' AS value")
                return "_pegel_staging"
        """)

    @pytest.mark.parametrize("module", ["duckdb", "re", "datetime", "math", "decimal"])
    def test_allowed_imports_succeed(self, tmp_path, module):
        """Each allowlisted module can be imported without error."""
        contract = _contract()
        result = run_in_sandbox(self._import_recipe(module), tmp_path / "dummy.csv", contract)
        assert isinstance(result, pyarrow.Table)

    @pytest.mark.parametrize("module", ["os", "subprocess", "pathlib", "shutil"])
    def test_blocked_imports_raise_import_error(self, tmp_path, module):
        """Non-allowlisted modules raise ImportError."""
        recipe = self._import_recipe(module)
        contract = _contract()
        with pytest.raises(ImportError):
            run_in_sandbox(recipe, tmp_path / "dummy.csv", contract)


# ---------------------------------------------------------------------------
# SBOX-03: Time limit
# ---------------------------------------------------------------------------

class TestTimeLimit:
    """Execution is aborted after time_limit seconds."""

    def test_fast_recipe_completes_within_limit(self, tmp_path):
        """A recipe that finishes quickly does not trigger the timeout."""
        contract = _contract()
        result = run_in_sandbox(MINIMAL_RECIPE, tmp_path / "dummy.csv", contract, time_limit=5)
        assert isinstance(result, pyarrow.Table)

    def test_infinite_loop_raises_timeout(self, tmp_path):
        """A recipe with an infinite loop raises TimeoutError after time_limit."""
        infinite_recipe = textwrap.dedent("""\
            def preflight(source_path, db):
                return {"ok": True, "headers": ["value"]}

            def extract(source_path, db, contract):
                while True:
                    pass
        """)
        contract = _contract()
        with pytest.raises(TimeoutError):
            run_in_sandbox(infinite_recipe, tmp_path / "dummy.csv", contract, time_limit=2)


# ---------------------------------------------------------------------------
# SBOX-03: Memory limit (best-effort — see note below)
# ---------------------------------------------------------------------------

class TestMemoryLimit:
    """Memory limit enforcement is best-effort (documented)."""

    def test_recipe_within_memory_limit_succeeds(self, tmp_path):
        """A recipe that stays within the memory limit completes normally."""
        contract = _contract()
        result = run_in_sandbox(
            MINIMAL_RECIPE,
            tmp_path / "dummy.csv",
            contract,
            memory_limit=512 * 1024 * 1024,  # 512 MB
        )
        assert isinstance(result, pyarrow.Table)

    @pytest.mark.skipif(
        sys.platform == "darwin",
        reason="Memory limit enforcement is best-effort on macOS (RLIMIT_RSS not enforced as hard limit)",
    )
    def test_excessive_allocation_raises_memory_error(self, tmp_path):
        """A recipe that allocates beyond memory_limit raises MemoryError on Linux."""
        # Use a small limit (50 MB) so the test allocation can exceed it reliably.
        memory_limit = 50 * 1024 * 1024  # 50 MB

        greedy_recipe = textwrap.dedent(f"""\
            def preflight(source_path, db):
                return {{"ok": True, "headers": ["value"]}}

            def extract(source_path, db, contract):
                x = bytearray({memory_limit + 1})  # exceeds limit
                db.execute("CREATE OR REPLACE TABLE _pegel_staging AS SELECT 'x' AS value")
                return "_pegel_staging"
        """)
        contract = _contract()
        with pytest.raises(MemoryError):
            run_in_sandbox(
                greedy_recipe,
                tmp_path / "dummy.csv",
                contract,
                memory_limit=memory_limit,
            )


# ---------------------------------------------------------------------------
# SBOX-04: Filesystem isolation
# ---------------------------------------------------------------------------

class TestFilesystemIsolation:
    """Recipe can only read the designated source file."""

    def test_recipe_can_read_designated_source_via_duckdb(self, tmp_path):
        """Recipe can query the source CSV via DuckDB read_csv."""
        # Write a tiny CSV that the recipe can read
        source = tmp_path / "source.csv"
        source.write_text("value\nhello\n", encoding="utf-8")

        recipe = textwrap.dedent(f"""\
            def preflight(source_path, db):
                rows = db.execute(
                    "SELECT * FROM read_csv('" + str(source_path) + "', all_varchar=true, auto_detect=true) LIMIT 0"
                ).description
                headers = [r[0] for r in rows]
                return {{"ok": True, "headers": headers}}

            def extract(source_path, db, contract):
                db.execute(
                    "CREATE OR REPLACE TABLE _pegel_staging AS "
                    "SELECT * FROM read_csv('" + str(source_path) + "', all_varchar=true, auto_detect=true)"
                )
                return "_pegel_staging"
        """)

        from pegel.contracts.models import ColumnContract, ColumnType, Contract, TargetSpec

        contract = Contract(
            name="test_contract",
            target=TargetSpec(table="test_table"),
            columns=[ColumnContract(name="value", type=ColumnType.STRING)],
        )
        result = run_in_sandbox(recipe, source, contract)
        assert isinstance(result, pyarrow.Table)
        assert result.num_rows == 1

    def test_python_open_on_other_file_raises_permission_error(self, tmp_path):
        """Recipe using Python open() on a file other than source_path raises PermissionError."""
        recipe = textwrap.dedent("""\
            def preflight(source_path, db):
                return {"ok": True, "headers": ["value"]}

            def extract(source_path, db, contract):
                with open('/etc/passwd', 'r') as f:
                    f.read()
                db.execute("CREATE OR REPLACE TABLE _pegel_staging AS SELECT 'x' AS value")
                return "_pegel_staging"
        """)
        contract = _contract()
        with pytest.raises(PermissionError):
            run_in_sandbox(recipe, tmp_path / "dummy.csv", contract)

    def test_duckdb_read_csv_on_different_path_is_blocked(self, tmp_path):
        """DuckDB read_csv on a path other than source_path raises PermissionError."""
        other_file = tmp_path / "other.csv"
        other_file.write_text("secret\ndata\n", encoding="utf-8")
        source = tmp_path / "allowed.csv"
        source.write_text("value\nhello\n", encoding="utf-8")

        recipe = textwrap.dedent("""\
            def preflight(source_path, db):
                return {"ok": True, "headers": ["value"]}

            def extract(source_path, db, contract):
                other = source_path.replace('allowed.csv', 'other.csv')
                db.execute(f"SELECT * FROM read_csv('{other}')")
                db.execute("CREATE OR REPLACE TABLE _pegel_staging AS SELECT 'x' AS value")
                return "_pegel_staging"
        """)
        contract = _contract()
        with pytest.raises(PermissionError):
            run_in_sandbox(recipe, source, contract)


# ---------------------------------------------------------------------------
# Error propagation
# ---------------------------------------------------------------------------

class TestErrorPropagation:
    """Recipe errors are wrapped in RuntimeError (except allowlisted exceptions)."""

    def test_recipe_value_error_wrapped_in_runtime_error(self, tmp_path):
        """ValueError inside a recipe propagates as RuntimeError."""
        recipe = textwrap.dedent("""\
            def preflight(source_path, db):
                return {"ok": True, "headers": ["value"]}

            def extract(source_path, db, contract):
                raise ValueError("bad data")
        """)
        contract = _contract()
        with pytest.raises(RuntimeError, match="bad data"):
            run_in_sandbox(recipe, tmp_path / "dummy.csv", contract)

    def test_recipe_syntax_error_raises_runtime_error(self, tmp_path):
        """A recipe with a syntax error raises RuntimeError."""
        bad_recipe = "def preflight(source_path, db):\n  return {INVALID SYNTAX"
        contract = _contract()
        with pytest.raises(RuntimeError):
            run_in_sandbox(bad_recipe, tmp_path / "dummy.csv", contract)


# ---------------------------------------------------------------------------
# Integration: stub recipe from generate_stub_recipe runs in sandbox
# ---------------------------------------------------------------------------

class TestIntegration:
    """A valid stub recipe runs successfully and returns expected data."""

    def test_stub_recipe_runs_in_sandbox(self, tmp_path):
        """generate_stub_recipe output can be executed via run_in_sandbox."""
        from pegel.contracts.models import ColumnContract, ColumnType, Contract, TargetSpec
        from pegel.pipeline.recipe import generate_stub_recipe

        source = tmp_path / "data.csv"
        source.write_text("name,age\nAlice,30\nBob,25\n", encoding="utf-8")

        contract = Contract(
            name="people",
            target=TargetSpec(table="people"),
            columns=[
                ColumnContract(name="name", type=ColumnType.STRING),
                ColumnContract(name="age", type=ColumnType.INTEGER),
            ],
        )

        recipe_code = generate_stub_recipe(contract)
        result = run_in_sandbox(recipe_code, source, contract)

        assert isinstance(result, pyarrow.Table)
        assert result.num_rows == 2
        assert "name" in result.column_names
        assert "age" in result.column_names
