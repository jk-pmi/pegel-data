"""pegel status command — contract health dashboard.

Shows contract version, recipe state, fingerprint baseline age, and run history.

Modes:
    pegel status                    Project-wide overview (all contracts)
    pegel status <contract>         Single contract detail view
    pegel status <contract> --json  Machine-readable JSON output
"""

from __future__ import annotations

import datetime
import json
from pathlib import Path
from typing import Optional

import duckdb
import typer
from rich import print as rprint
from rich.panel import Panel
from rich.table import Table

from pegel.config import find_pegel_dir, get_contracts_dir, get_db_path


# ---------------------------------------------------------------------------
# Command
# ---------------------------------------------------------------------------


def status(
    contract: Optional[str] = typer.Argument(None, help="Contract name (omit for all)"),
    json_output: bool = typer.Option(False, "--json", help="Machine-readable JSON output"),
) -> None:
    """Show contract status, recipe state, and run history."""
    from pegel.cli.app import run_with_error_handling

    run_with_error_handling(_status_impl, contract, json_output)


# ---------------------------------------------------------------------------
# Implementation
# ---------------------------------------------------------------------------


def _status_impl(contract_name: Optional[str], json_output: bool) -> None:
    """Core status logic wrapped by run_with_error_handling."""
    pegel_dir = find_pegel_dir()
    contracts_dir = get_contracts_dir(pegel_dir)
    db_path = get_db_path(pegel_dir)

    if contract_name is None:
        _status_all(pegel_dir, contracts_dir, db_path, json_output)
    else:
        _status_single(pegel_dir, contracts_dir, db_path, contract_name, json_output)


# ---------------------------------------------------------------------------
# Project-wide overview
# ---------------------------------------------------------------------------


def _status_all(
    pegel_dir: Path,
    contracts_dir: Path,
    db_path: Path,
    json_output: bool,
) -> None:
    """Display a summary table of all contracts."""
    from pegel.cli.app import EXIT_CONFIG

    if not contracts_dir.exists():
        typer.echo("No contracts found. Run `pegel init` and add contracts.", err=True)
        raise typer.Exit(code=EXIT_CONFIG)

    contract_dirs = [d for d in contracts_dir.iterdir() if d.is_dir()]
    if not contract_dirs:
        typer.echo("No contracts defined yet.", err=True)
        raise typer.Exit(code=EXIT_CONFIG)

    db = duckdb.connect(str(db_path))

    rows: list[dict] = []
    for contract_dir in sorted(contract_dirs):
        cname = contract_dir.name
        version = _read_contract_version(contract_dir)
        recipe_state = _get_recipe_state(contract_dir)
        last_run = _get_last_run_status(db, cname)
        rows.append({
            "name": cname,
            "version": version,
            "recipe_state": recipe_state,
            "last_run": last_run,
        })

    if json_output:
        typer.echo(json.dumps(rows, indent=2))
        return

    table = Table(title="pegel contracts", show_header=True)
    table.add_column("Contract", style="bold cyan")
    table.add_column("Version")
    table.add_column("Recipe")
    table.add_column("Last Run")

    for row in rows:
        recipe_style = _recipe_state_style(row["recipe_state"])
        table.add_row(
            row["name"],
            str(row["version"]),
            f"[{recipe_style}]{row['recipe_state']}[/{recipe_style}]",
            row["last_run"] or "—",
        )
    rprint(table)


# ---------------------------------------------------------------------------
# Single contract detail
# ---------------------------------------------------------------------------


def _status_single(
    pegel_dir: Path,
    contracts_dir: Path,
    db_path: Path,
    contract_name: str,
    json_output: bool,
) -> None:
    """Display detailed status for one contract."""
    from pegel.cli.app import EXIT_CONFIG

    contract_dir = contracts_dir / contract_name
    if not contract_dir.exists():
        typer.echo(
            f"Contract '{contract_name}' not found. "
            f"Check spelling or run `pegel init` to create it.",
            err=True,
        )
        raise typer.Exit(code=EXIT_CONFIG)

    # Load contract metadata
    version = _read_contract_version(contract_dir)
    description = _read_contract_description(contract_dir)
    recipe_state = _get_recipe_state(contract_dir)

    # Open DB
    db = duckdb.connect(str(db_path))

    # Get last 5 runs
    runs = _get_runs(db, contract_name)

    # Get fingerprint baseline age
    baseline_age = _get_baseline_age(db, contract_name)

    if json_output:
        typer.echo(json.dumps({
            "contract": contract_name,
            "version": version,
            "description": description,
            "recipe_state": recipe_state,
            "fingerprint_baseline": baseline_age,
            "runs": runs,
        }, indent=2))
        return

    # --- Rich output ---
    # Header panel
    header_grid = Table.grid(padding=(0, 2))
    header_grid.add_column(style="bold cyan", min_width=20)
    header_grid.add_column()
    header_grid.add_row("Contract", contract_name)
    header_grid.add_row("Version", str(version))
    if description:
        header_grid.add_row("Description", description)
    recipe_style = _recipe_state_style(recipe_state)
    header_grid.add_row("Recipe state", f"[{recipe_style}]{recipe_state}[/{recipe_style}]")
    fp_display = baseline_age if baseline_age else "No baseline"
    header_grid.add_row("Fingerprint baseline", fp_display)
    rprint(Panel(header_grid, title=f"[bold]Status: {contract_name}[/bold]", expand=False))

    # Runs table
    if not runs:
        typer.echo("No runs yet.")
        return

    runs_table = Table(title="Last Runs", show_header=True)
    runs_table.add_column("Date")
    runs_table.add_column("Mode")
    runs_table.add_column("Status")
    runs_table.add_column("Rows In", justify="right")
    runs_table.add_column("Rows Out", justify="right")
    runs_table.add_column("Pass Rate", justify="right")

    for r in runs:
        pass_rate_str = f"{r['pass_rate'] * 100:.1f}%" if r["pass_rate"] is not None else "—"
        runs_table.add_row(
            r["run_at"],
            r["mode"],
            r["status"],
            str(r["rows_in"] or "—"),
            str(r["rows_out"] or "—"),
            pass_rate_str,
        )
    rprint(runs_table)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _read_contract_version(contract_dir: Path) -> int:
    """Read version from contract.yaml, returning 1 if not available."""
    yaml_path = contract_dir / "contract.yaml"
    if not yaml_path.exists():
        return 1
    try:
        import yaml
        raw = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
        return int(raw.get("version", 1))
    except Exception:
        return 1


def _read_contract_description(contract_dir: Path) -> Optional[str]:
    """Read description from contract.yaml."""
    yaml_path = contract_dir / "contract.yaml"
    if not yaml_path.exists():
        return None
    try:
        import yaml
        raw = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
        return raw.get("description")
    except Exception:
        return None


def _get_recipe_state(contract_dir: Path) -> str:
    """Determine recipe state: 'cached', 'stale', or 'missing'.

    - 'missing': no recipe.py
    - 'stale': recipe.py exists but contract_hash in meta doesn't match current contract
    - 'cached': recipe.py exists and hash matches (or no meta to compare against)
    """
    recipe_path = contract_dir / "recipe.py"
    if not recipe_path.exists():
        return "missing"

    meta_path = contract_dir / "recipe_meta.json"
    if not meta_path.exists():
        return "cached"  # recipe exists, no meta to compare — assume cached

    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except Exception:
        return "cached"

    stored_hash = meta.get("contract_hash")
    if stored_hash is None:
        return "cached"

    # Compute current contract hash
    yaml_path = contract_dir / "contract.yaml"
    if not yaml_path.exists():
        return "cached"

    try:
        from pegel.contracts.loader import load_contract
        from pegel.pipeline.recipe import compute_contract_hash

        contract = load_contract(yaml_path)
        current_hash = compute_contract_hash(contract)
        if current_hash != stored_hash:
            return "stale"
    except Exception:
        return "cached"

    return "cached"


def _get_last_run_status(db: duckdb.DuckDBPyConnection, contract_name: str) -> Optional[str]:
    """Get the status of the most recent run for a contract."""
    try:
        row = db.execute(
            "SELECT status FROM pegel_runs WHERE contract_name = ? ORDER BY run_at DESC LIMIT 1",
            [contract_name],
        ).fetchone()
        return row[0] if row else None
    except Exception:
        return None


def _get_runs(db: duckdb.DuckDBPyConnection, contract_name: str) -> list[dict]:
    """Get last 5 runs for a contract."""
    from pegel.pipeline.loader import ensure_run_log_table

    try:
        ensure_run_log_table(db)
        rows = db.execute(
            """
            SELECT run_at, mode, status, rows_in, rows_out, pass_rate
            FROM pegel_runs
            WHERE contract_name = ?
            ORDER BY run_at DESC
            LIMIT 5
            """,
            [contract_name],
        ).fetchall()
    except Exception:
        return []

    return [
        {
            "run_at": str(r[0]),
            "mode": r[1],
            "status": r[2],
            "rows_in": r[3],
            "rows_out": r[4],
            "pass_rate": r[5],
        }
        for r in rows
    ]


def _get_baseline_age(db: duckdb.DuckDBPyConnection, contract_name: str) -> Optional[str]:
    """Get fingerprint baseline age as a human-readable string."""
    from pegel.pipeline.fingerprint import ensure_fingerprint_table

    try:
        ensure_fingerprint_table(db)
        row = db.execute(
            "SELECT MIN(captured_at) FROM pegel_fingerprints WHERE contract_name = ?",
            [contract_name],
        ).fetchone()
    except Exception:
        return None

    if not row or row[0] is None:
        return None

    captured_at = row[0]
    if isinstance(captured_at, datetime.datetime):
        now = datetime.datetime.now(tz=captured_at.tzinfo)
        delta = now - captured_at
        days = delta.days
        if days == 0:
            return "today"
        elif days == 1:
            return "1 day ago"
        else:
            return f"{days} days ago"
    return str(captured_at)


def _recipe_state_style(state: str) -> str:
    """Return Rich style string for a recipe state."""
    return {
        "cached": "green",
        "stale": "yellow",
        "missing": "red",
    }.get(state, "white")
