"""pegel recipe subcommands — recipe inspection and management.

Provides:
    recipe_app: Typer group with 'inspect' subcommand.

Commands:
    pegel recipe inspect <contract>          Show recipe metadata + truncated code
    pegel recipe inspect <contract> --full   Show complete recipe code
    pegel recipe inspect <contract> --json   Machine-readable JSON output
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

import typer
from rich import print as rprint
from rich.panel import Panel
from rich.syntax import Syntax
from rich.table import Table

from pegel.config import find_pegel_dir, get_contracts_dir

# ---------------------------------------------------------------------------
# Typer app
# ---------------------------------------------------------------------------

recipe_app = typer.Typer(name="recipe", help="Recipe management commands.")

# Max lines to show in truncated mode
_TRUNCATE_LINES = 50


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------


@recipe_app.command("inspect")
def inspect(
    contract: str = typer.Argument(..., help="Contract name"),
    full: bool = typer.Option(False, "--full", help="Show complete recipe code"),
    json_output: bool = typer.Option(False, "--json", help="Machine-readable JSON output"),
) -> None:
    """Show cached recipe code and metadata for a contract."""
    from pegel.cli.app import run_with_error_handling

    run_with_error_handling(_inspect_impl, contract, full, json_output)


def _inspect_impl(contract_name: str, full: bool, json_output: bool) -> None:
    """Core inspect logic wrapped by run_with_error_handling."""
    from pegel.cli.app import EXIT_CONFIG

    pegel_dir = find_pegel_dir()
    contract_dir = get_contracts_dir(pegel_dir) / contract_name

    # --- Load recipe_meta.json (optional) ---
    meta: Optional[dict] = None
    meta_path = contract_dir / "recipe_meta.json"
    try:
        with open(meta_path, encoding="utf-8") as f:
            meta = json.load(f)
    except FileNotFoundError:
        pass  # metadata optional — code alone is still useful

    # --- Load recipe.py (required) ---
    recipe_path = contract_dir / "recipe.py"
    try:
        code = recipe_path.read_text(encoding="utf-8")
    except FileNotFoundError:
        typer.echo(
            f"No cached recipe found for '{contract_name}'. "
            f"Run `pegel run {contract_name} <file>` first.",
            err=True,
        )
        raise typer.Exit(code=EXIT_CONFIG)

    # --- JSON output ---
    if json_output:
        typer.echo(json.dumps({"metadata": meta, "code": code}, indent=2))
        return

    # --- Rich formatted output ---
    _render_metadata_panel(contract_name, meta)
    _render_code(code, full)


def _render_metadata_panel(contract_name: str, meta: Optional[dict]) -> None:
    """Render a Rich panel showing recipe metadata."""
    grid = Table.grid(padding=(0, 2))
    grid.add_column(style="bold cyan", min_width=20)
    grid.add_column()

    if meta is None:
        grid.add_row("Metadata", "unavailable (recipe_meta.json not found)")
    else:
        grid.add_row("Generated", meta.get("created_at", "unknown"))
        grid.add_row("Recipe source", meta.get("recipe_source", "unknown"))
        grid.add_row("Source signature", meta.get("source_signature", "unknown"))
        grid.add_row("Contract hash", meta.get("contract_hash", "unknown"))
        grid.add_row("Contract version", str(meta.get("contract_version", "unknown")))

    rprint(Panel(grid, title=f"[bold]Recipe: {contract_name}[/bold]", expand=False))


def _render_code(code: str, full: bool) -> None:
    """Render recipe source code, optionally truncated."""
    lines = code.splitlines()
    total = len(lines)

    if not full and total > _TRUNCATE_LINES:
        display_lines = lines[:_TRUNCATE_LINES]
        display_code = "\n".join(display_lines)
        remaining = total - _TRUNCATE_LINES
        trailer = (
            f"\n... ({remaining} more lines — use --full to show all)"
        )
    else:
        display_code = code
        trailer = None

    syntax = Syntax(display_code, "python", line_numbers=True, theme="monokai")
    rprint(syntax)

    if trailer:
        typer.echo(trailer)
