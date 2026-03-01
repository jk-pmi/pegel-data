"""Tests for config.find_pegel_dir — walk-up directory discovery."""

from pathlib import Path

import pytest

from pegel.config import PegelNotFoundError, find_pegel_dir, get_db_path, get_contracts_dir, resolve_db_path
from pegel.contracts.models import Contract


class TestFindPegelDir:
    """find_pegel_dir walks up from start to find .pegel/ directory."""

    def test_finds_pegel_dir_in_start_directory(self, tmp_path: Path) -> None:
        pegel_dir = tmp_path / ".pegel"
        pegel_dir.mkdir()
        result = find_pegel_dir(start=tmp_path)
        assert result == pegel_dir

    def test_finds_pegel_dir_from_subdirectory(self, tmp_path: Path) -> None:
        """find_pegel_dir walks up from a subdirectory."""
        pegel_dir = tmp_path / ".pegel"
        pegel_dir.mkdir()
        subdir = tmp_path / "subdir" / "nested"
        subdir.mkdir(parents=True)
        result = find_pegel_dir(start=subdir)
        assert result == pegel_dir

    def test_finds_pegel_dir_from_deep_subdirectory(self, tmp_path: Path) -> None:
        """Walk-up works across multiple levels."""
        pegel_dir = tmp_path / ".pegel"
        pegel_dir.mkdir()
        deep_subdir = tmp_path / "a" / "b" / "c" / "d"
        deep_subdir.mkdir(parents=True)
        result = find_pegel_dir(start=deep_subdir)
        assert result == pegel_dir

    def test_raises_when_no_pegel_dir_found(self, tmp_path: Path) -> None:
        """Raises PegelNotFoundError when no .pegel/ exists in tree."""
        subdir = tmp_path / "nopegel"
        subdir.mkdir()
        with pytest.raises(PegelNotFoundError):
            find_pegel_dir(start=subdir)

    def test_raises_pegel_not_found_error_type(self, tmp_path: Path) -> None:
        """PegelNotFoundError is a subclass of Exception."""
        with pytest.raises(PegelNotFoundError):
            find_pegel_dir(start=tmp_path)

    def test_pegel_dir_must_be_directory_not_file(self, tmp_path: Path) -> None:
        """A file named .pegel is not accepted as the project directory."""
        pegel_file = tmp_path / ".pegel"
        pegel_file.write_text("not a directory")
        with pytest.raises(PegelNotFoundError):
            find_pegel_dir(start=tmp_path)

    def test_start_defaults_to_cwd(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        """find_pegel_dir() without start= uses CWD."""
        pegel_dir = tmp_path / ".pegel"
        pegel_dir.mkdir()
        monkeypatch.chdir(tmp_path)
        result = find_pegel_dir()
        assert result == pegel_dir

    def test_start_path_is_resolved(self, tmp_path: Path) -> None:
        """Result is an absolute path."""
        pegel_dir = tmp_path / ".pegel"
        pegel_dir.mkdir()
        result = find_pegel_dir(start=tmp_path)
        assert result.is_absolute()

    def test_returns_path_object(self, tmp_path: Path) -> None:
        pegel_dir = tmp_path / ".pegel"
        pegel_dir.mkdir()
        result = find_pegel_dir(start=tmp_path)
        assert isinstance(result, Path)


class TestHelperFunctions:
    """Test get_db_path and get_contracts_dir helpers."""

    def test_get_db_path_returns_correct_path(self, tmp_path: Path) -> None:
        pegel_dir = tmp_path / ".pegel"
        result = get_db_path(pegel_dir)
        assert result == pegel_dir / "data.duckdb"

    def test_get_contracts_dir_returns_correct_path(self, tmp_path: Path) -> None:
        pegel_dir = tmp_path / ".pegel"
        result = get_contracts_dir(pegel_dir)
        assert result == pegel_dir / "contracts"

    def test_get_db_path_is_path_object(self, tmp_path: Path) -> None:
        result = get_db_path(tmp_path / ".pegel")
        assert isinstance(result, Path)


class TestPegelNotFoundError:
    """PegelNotFoundError behaves correctly as an exception."""

    def test_is_exception_subclass(self) -> None:
        assert issubclass(PegelNotFoundError, Exception)

    def test_has_message(self) -> None:
        err = PegelNotFoundError("No .pegel/ found")
        assert str(err) == "No .pegel/ found"


# ---------------------------------------------------------------------------
# resolve_db_path (Phase 4)
# ---------------------------------------------------------------------------


def _make_contract(database: str | None = None) -> Contract:
    """Build a minimal Contract for resolve_db_path tests."""
    target = {"table": "sales.report"}
    if database is not None:
        target["database"] = database
    return Contract.model_validate(
        {
            "name": "test",
            "target": target,
            "columns": [{"name": "revenue", "type": "float"}],
        }
    )


class TestResolveDbPath:
    """resolve_db_path returns correct connection string based on contract config."""

    def test_resolve_db_path_default(self, tmp_path: Path) -> None:
        """Returns pegel_dir/data.duckdb when contract.target.database is None."""
        pegel_dir = tmp_path / ".pegel"
        contract = _make_contract(database=None)
        result = resolve_db_path(pegel_dir, contract)
        assert result == pegel_dir / "data.duckdb"

    def test_resolve_db_path_motherduck(self, tmp_path: Path) -> None:
        """Returns 'md:my_db' string when contract.target.database='md:my_db'."""
        pegel_dir = tmp_path / ".pegel"
        contract = _make_contract(database="md:my_db")
        result = resolve_db_path(pegel_dir, contract)
        assert result == "md:my_db"

    def test_resolve_db_path_custom(self, tmp_path: Path) -> None:
        """Returns './custom.duckdb' when contract.target.database='./custom.duckdb'."""
        pegel_dir = tmp_path / ".pegel"
        contract = _make_contract(database="./custom.duckdb")
        result = resolve_db_path(pegel_dir, contract)
        assert result == "./custom.duckdb"
