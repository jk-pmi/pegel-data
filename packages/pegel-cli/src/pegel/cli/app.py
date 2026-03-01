"""Root Typer app with global error handling for pegel CLI.

Exit codes (explicit constants — never use bare typer.Exit()):
    EXIT_SUCCESS    = 0  — command completed successfully
    EXIT_VALIDATION = 1  — data or validation failure
    EXIT_CONFIG     = 2  — config/contract/project error
    EXIT_INTERNAL   = 3  — unexpected internal error

All unhandled exceptions write full tracebacks to .pegel/debug.log and print
a short human-readable message to stderr. Raw Python tracebacks are NEVER
shown to the user.

Error messages use typer.echo(msg, err=True) — plain text to stderr.
Rich formatting (colors, tables) is for stdout success output only.
"""

from __future__ import annotations

import traceback
from pathlib import Path
from typing import Any, Callable, Optional

import typer

from pegel._version import __version__
from pegel.config import PegelNotFoundError

# ---------------------------------------------------------------------------
# Exit code constants
# ---------------------------------------------------------------------------

EXIT_SUCCESS: int = 0
EXIT_VALIDATION: int = 1
EXIT_CONFIG: int = 2
EXIT_INTERNAL: int = 3

# ---------------------------------------------------------------------------
# Root Typer application
# ---------------------------------------------------------------------------

app = typer.Typer(
    name="pegel",
    help="Contract-first Excel/CSV to DuckDB ingestion.",
    no_args_is_help=True,
    add_completion=False,
)

# Sub-commands registered at module import time
# Import must come AFTER `app` is defined to avoid circular imports.
from pegel.cli.cmd_fingerprint import fingerprint_app  # noqa: E402
from pegel.cli.cmd_init import init as _init_fn  # noqa: E402
from pegel.cli.cmd_recipe import recipe_app  # noqa: E402
from pegel.cli.cmd_run import run as _run_fn  # noqa: E402
from pegel.cli.cmd_status import status as _status_fn  # noqa: E402
from pegel.cli.cmd_validate import validate as _validate_fn  # noqa: E402

app.command()((_init_fn))
app.command()(_run_fn)
app.command()(_validate_fn)
app.command()(_status_fn)
app.add_typer(recipe_app)
app.add_typer(fingerprint_app)


# ---------------------------------------------------------------------------
# Version callback
# ---------------------------------------------------------------------------


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"pegel {__version__}")
        raise typer.Exit(code=EXIT_SUCCESS)


@app.callback()
def main(
    version: Optional[bool] = typer.Option(
        None,
        "--version",
        "-V",
        help="Show version and exit.",
        callback=_version_callback,
        is_eager=True,
    ),
) -> None:
    """pegel — contract-first Excel/CSV to DuckDB ingestion."""


# ---------------------------------------------------------------------------
# Error handling helpers
# ---------------------------------------------------------------------------


def _write_debug_log(exc: Exception) -> Optional[Path]:
    """Append full traceback to .pegel/debug.log.

    Returns the log Path on success, or None if writing fails (e.g. no
    .pegel/ directory exists yet, or permission error).
    """
    try:
        log_path = Path(".pegel") / "debug.log"
        with open(log_path, "a") as f:
            traceback.print_exc(file=f)
        return log_path
    except Exception:
        return None


def run_with_error_handling(func: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
    """Wrap a function call with structured, user-friendly error handling.

    Maps exception types to human-readable stderr messages and explicit exit
    codes. Tracebacks are written to .pegel/debug.log, never shown to users.

    Handled exceptions:
        typer.Exit         — re-raised as-is (already handled by the command)
        typer.Abort        — prints "Aborted." to stderr, exits 0
        PegelNotFoundError — prints project-not-found hint, exits 2
        ValueError         — prints formatted error message, exits 2
        Exception          — writes debug log, prints friendly message, exits 3

    Args:
        func: Callable to invoke.
        *args: Positional arguments passed to func.
        **kwargs: Keyword arguments passed to func.

    Returns:
        Whatever func returns on success.
    """
    try:
        return func(*args, **kwargs)
    except typer.Exit:
        raise
    except typer.Abort:
        typer.echo("Aborted.", err=True)
        raise typer.Exit(code=EXIT_SUCCESS)
    except PegelNotFoundError:
        typer.echo(
            "Not a pegel project. Run `pegel init` first.",
            err=True,
        )
        raise typer.Exit(code=EXIT_CONFIG)
    except ValueError as e:
        typer.echo(f"Error: {e}", err=True)
        raise typer.Exit(code=EXIT_CONFIG)
    except Exception as e:
        log_path = _write_debug_log(e)
        msg = f"Unexpected error: {e}"
        if log_path:
            msg += f"\nDetails written to {log_path}"
        typer.echo(msg, err=True)
        raise typer.Exit(code=EXIT_INTERNAL)
