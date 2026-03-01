"""Sandboxed recipe execution engine.

SECURITY NOTE — Best-effort boundary
-------------------------------------
This sandbox is **not** a container-level isolation mechanism. It uses:
- A fresh in-memory DuckDB connection per run (no warehouse data accessible)
- A custom ``__import__`` hook to enforce an import allowlist
- A restricted ``open()`` builtin to block filesystem reads other than source_path
- A filesystem access check on DuckDB SQL to block ``read_csv`` on non-source paths
- A thread-based timeout (Python threads cannot be forcibly killed — best-effort)
- ``resource.setrlimit`` for memory limits (best-effort; not enforced on macOS)

Do NOT rely on this as a production-grade security boundary for untrusted code.

Public API
----------
run_in_sandbox(recipe_code, source_path, contract, *, time_limit, memory_limit)
    -> pyarrow.Table
"""

from __future__ import annotations

import builtins
import re
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Any

import duckdb
import pyarrow

if TYPE_CHECKING:
    from pegel.contracts.models import Contract

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

ALLOWED_IMPORTS: frozenset[str] = frozenset(
    {"duckdb", "re", "datetime", "math", "decimal"}
)

# Pattern to detect file-access functions in SQL (conservative allow-list approach)
_FILE_READ_PATTERN = re.compile(
    r"read_csv|read_xlsx|read_parquet|read_json|read_text|scan_csv|import\s+database",
    re.IGNORECASE,
)

_PATH_STRING_PATTERN = re.compile(r"'([^']+)'|\"([^\"]+)\"")


# ---------------------------------------------------------------------------
# Restricted builtins
# ---------------------------------------------------------------------------

def _make_restricted_import(allowed_modules: frozenset[str]) -> Any:
    """Return a ``__import__`` hook that only allows *allowed_modules*."""
    original_import = builtins.__import__

    def _restricted_import(name: str, *args: Any, **kwargs: Any) -> Any:
        # Allow top-level module and any sub-modules of allowed packages
        top_level = name.split(".")[0]
        if top_level not in allowed_modules:
            raise ImportError(
                f"Import of '{name}' is not allowed in sandbox. "
                f"Allowed modules: {sorted(allowed_modules)}"
            )
        return original_import(name, *args, **kwargs)

    return _restricted_import


def _make_restricted_open(allowed_path: Path) -> Any:
    """Return an ``open()`` replacement that only allows reading *allowed_path*."""
    allowed_resolved = allowed_path.resolve() if allowed_path.exists() else allowed_path

    def _restricted_open(file: Any, mode: str = "r", *args: Any, **kwargs: Any) -> Any:
        # Resolve the requested path
        try:
            requested = Path(str(file)).resolve()
        except Exception:
            raise PermissionError(
                f"Filesystem access denied in sandbox: {file!r}"
            )
        if requested != allowed_resolved:
            raise PermissionError(
                f"Filesystem access denied: recipe may only access '{allowed_path}', "
                f"not '{file}'"
            )
        return builtins.open(file, mode, *args, **kwargs)

    return _restricted_open


def _make_restricted_builtins(allowed_path: Path) -> dict[str, Any]:
    """Build a restricted ``__builtins__`` dict for use in ``exec()``."""
    # Start from a full copy of builtins so we don't break normal Python behavior
    restricted: dict[str, Any] = dict(vars(builtins))

    # Replace import hook
    restricted["__import__"] = _make_restricted_import(ALLOWED_IMPORTS)

    # Replace open with restricted version
    restricted["open"] = _make_restricted_open(allowed_path)

    # Remove dangerous builtins
    for name in ("exec", "eval", "compile", "breakpoint", "__loader__"):
        restricted.pop(name, None)

    return restricted


# ---------------------------------------------------------------------------
# DuckDB execute wrapper for filesystem isolation
# ---------------------------------------------------------------------------

class _RestrictedConnection:
    """Thin wrapper around a DuckDB connection that validates file paths in SQL.

    Any SQL that references a file path other than ``allowed_path`` raises
    ``PermissionError`` before the query is sent to DuckDB.
    """

    def __init__(self, conn: duckdb.DuckDBPyConnection, allowed_path: Path) -> None:
        self._conn = conn
        self._allowed_path = allowed_path
        self._allowed_str = str(allowed_path.resolve()) if allowed_path.exists() else str(allowed_path)

    def _check_sql(self, sql: str) -> None:
        """Raise PermissionError if *sql* references a disallowed file path."""
        if not _FILE_READ_PATTERN.search(sql):
            return

        # Extract all quoted strings that could be file paths.
        # We only care about strings that look like absolute or relative paths
        # (start with / or ./ or .\ or a Windows drive letter, or contain
        # directory separators).  Regex patterns like '[.]' or '%Y.%m.%d' are
        # intentionally excluded by requiring at least one path separator.
        for match in _PATH_STRING_PATTERN.finditer(sql):
            candidate = match.group(1) or match.group(2)
            if not candidate:
                continue
            # Must contain a path separator to be treated as a file path
            if "/" not in candidate and "\\" not in candidate:
                continue
            # Skip obvious SQL/regex fragments (contain regex metacharacters)
            if any(c in candidate for c in ("[", "]", "^", "$", "*", "?", "+")):
                continue
            # Resolve to absolute path for comparison
            try:
                candidate_path = str(Path(candidate).resolve())
            except Exception:
                continue
            allowed_resolved = (
                str(Path(self._allowed_path).resolve())
                if Path(self._allowed_path).exists()
                else str(self._allowed_path)
            )
            if candidate_path != allowed_resolved:
                raise PermissionError(
                    f"Filesystem access denied: recipe may only access "
                    f"'{self._allowed_path}', not '{candidate}'"
                )

    def execute(self, sql: str, *args: Any, **kwargs: Any) -> Any:
        self._check_sql(sql)
        return self._conn.execute(sql, *args, **kwargs)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._conn, name)


# ---------------------------------------------------------------------------
# Core sandbox runner
# ---------------------------------------------------------------------------

def run_in_sandbox(
    recipe_code: str,
    source_path: Path,
    contract: "Contract",
    *,
    time_limit: int = 60,
    memory_limit: int = 2 * 1024**3,
) -> pyarrow.Table:
    """Execute *recipe_code* in an isolated environment and return staging data.

    Parameters
    ----------
    recipe_code:
        Python source code for the recipe module. Must define ``preflight`` and
        ``extract`` functions following the standard recipe interface.
    source_path:
        Path to the source file the recipe is allowed to read. All other
        filesystem access is blocked.
    contract:
        The :class:`~pegel.contracts.models.Contract` instance passed to
        ``extract()``.
    time_limit:
        Maximum execution time in seconds. ``TimeoutError`` is raised if the
        recipe exceeds this limit. Default: 60 seconds.
    memory_limit:
        Maximum process memory in bytes. ``MemoryError`` is raised on Linux if
        exceeded. Best-effort on macOS. Default: 2 GiB.

    Returns
    -------
    pyarrow.Table
        The contents of ``_pegel_staging`` after recipe execution.

    Raises
    ------
    TimeoutError
        Recipe execution exceeded *time_limit* seconds.
    MemoryError
        Recipe allocated beyond *memory_limit* bytes (Linux only).
    ImportError
        Recipe attempted to import a non-allowlisted module.
    PermissionError
        Recipe attempted to access files other than *source_path*.
    RuntimeError
        Any other error during recipe compilation or execution.
    """
    source_path = Path(source_path)

    # Compile early to surface syntax errors as RuntimeError immediately
    try:
        code_object = compile(recipe_code, "<sandbox>", "exec")
    except SyntaxError as exc:
        raise RuntimeError(f"Recipe has a syntax error: {exc}") from exc

    result_holder: list[pyarrow.Table | Exception] = []

    def _run() -> None:
        sandbox_db: duckdb.DuckDBPyConnection | None = None
        try:
            # Apply memory limit (best-effort)
            _apply_memory_limit(memory_limit)

            sandbox_db = duckdb.connect(":memory:")
            restricted_conn = _RestrictedConnection(sandbox_db, source_path)

            # Build restricted execution globals
            restricted_globals: dict[str, Any] = {
                "__builtins__": _make_restricted_builtins(source_path),
                "__name__": "__sandbox__",
                "__file__": "<sandbox>",
            }

            # Execute the recipe module code in restricted scope
            exec(code_object, restricted_globals)  # noqa: S102

            # Call preflight
            preflight_fn = restricted_globals.get("preflight")
            if preflight_fn is None:
                raise RuntimeError("Recipe must define a 'preflight' function")
            preflight_fn(str(source_path), restricted_conn)

            # Call extract
            extract_fn = restricted_globals.get("extract")
            if extract_fn is None:
                raise RuntimeError("Recipe must define an 'extract' function")
            extract_fn(str(source_path), restricted_conn, contract)

            # Fetch result as pyarrow.Table (bypasses the wrapper for internal fetch)
            arrow_table = sandbox_db.execute(
                "SELECT * FROM _pegel_staging"
            ).fetch_arrow_table()
            result_holder.append(arrow_table)

        except (ImportError, PermissionError, MemoryError):
            # Re-raise security/resource exceptions directly
            result_holder.append(sys.exc_info()[1])  # type: ignore[arg-type]
        except Exception as exc:  # noqa: BLE001
            # Wrap all other recipe errors in RuntimeError
            result_holder.append(RuntimeError(str(exc)) if not isinstance(exc, RuntimeError) else exc)
        finally:
            if sandbox_db is not None:
                try:
                    sandbox_db.close()
                except Exception:
                    pass
            _restore_memory_limit()

    # Import sys here to avoid capturing module-level reference in thread closure
    import sys  # noqa: PLC0415 (local import intentional)

    thread = threading.Thread(target=_run, daemon=True)
    thread.start()
    thread.join(timeout=time_limit)

    if thread.is_alive():
        # Thread is still running — timeout expired
        # We cannot forcibly kill the thread, so this is best-effort
        raise TimeoutError(
            f"Recipe execution exceeded time limit of {time_limit} seconds"
        )

    # Thread finished — inspect result
    if not result_holder:
        raise RuntimeError("Recipe produced no result (unknown error in sandbox thread)")

    outcome = result_holder[0]
    if isinstance(outcome, BaseException):
        raise outcome  # type: ignore[misc]

    return outcome  # type: ignore[return-value]


# ---------------------------------------------------------------------------
# Memory limit helpers (best-effort)
# ---------------------------------------------------------------------------

_original_limits: tuple[int, int] | None = None


def _apply_memory_limit(memory_limit: int) -> None:
    """Apply process memory limit via resource.setrlimit (best-effort).

    On Linux, uses RLIMIT_AS (virtual address space) which enforces a hard limit.
    On macOS, uses RLIMIT_RSS (resident set size) which is advisory only.
    """
    global _original_limits  # noqa: PLW0603
    try:
        import resource  # noqa: PLC0415

        if hasattr(resource, "RLIMIT_AS"):
            # Linux: enforce virtual address space
            _original_limits = resource.getrlimit(resource.RLIMIT_AS)
            resource.setrlimit(resource.RLIMIT_AS, (memory_limit, memory_limit))
        elif hasattr(resource, "RLIMIT_RSS"):
            # macOS: advisory RSS limit (not enforced as hard limit)
            _original_limits = resource.getrlimit(resource.RLIMIT_RSS)
            resource.setrlimit(resource.RLIMIT_RSS, (memory_limit, memory_limit))
    except (ImportError, ValueError, OSError):
        # resource module unavailable or limit cannot be set — skip silently
        _original_limits = None


def _restore_memory_limit() -> None:
    """Restore original memory limits after sandbox execution."""
    global _original_limits  # noqa: PLW0603
    if _original_limits is None:
        return
    try:
        import resource  # noqa: PLC0415

        if hasattr(resource, "RLIMIT_AS"):
            resource.setrlimit(resource.RLIMIT_AS, _original_limits)
        elif hasattr(resource, "RLIMIT_RSS"):
            resource.setrlimit(resource.RLIMIT_RSS, _original_limits)
    except (ImportError, ValueError, OSError):
        pass
    finally:
        _original_limits = None
