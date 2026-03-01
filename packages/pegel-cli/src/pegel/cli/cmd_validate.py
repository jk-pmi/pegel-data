"""pegel validate command — dry-run validation without loading data."""

from __future__ import annotations

from pathlib import Path

import typer


def validate(
    contract: str = typer.Argument(..., help="Contract name"),
    file: Path = typer.Argument(..., help="Source file path (.xlsx or .csv)", exists=True),
) -> None:
    """Validate source file against contract (dry run, no data loaded)."""
    from pegel.cli.app import run_with_error_handling

    run_with_error_handling(_validate_impl, contract, file)


def _validate_impl(contract_name: str, source_path: Path) -> None:
    """Core validate logic wrapped by run_with_error_handling."""
    from pegel.backend import LocalBackend
    from pegel.config import find_pegel_dir, get_contracts_dir, resolve_db_path
    from pegel.contracts.loader import load_contract
    from pegel.pipeline.context import RunContext
    from pegel.pipeline.runner import validate_pipeline

    pegel_dir = find_pegel_dir()
    contract_dir = get_contracts_dir(pegel_dir) / contract_name
    contract = load_contract(contract_dir / "contract.yaml")

    with LocalBackend(pegel_dir, resolve_db_path(pegel_dir, contract)) as backend:
        ctx = RunContext(
            pegel_dir=pegel_dir,
            db_connection=backend.get_db_connection(),
            contract_name=contract_name,
            source_path=source_path,
            backend=backend,
        )
        exit_code = validate_pipeline(ctx, contract, source_path)

        # Print validation report (moved from runner.py — presentation belongs in CLI)
        report = getattr(ctx, "_validation_report", None)
        if report is not None:
            _print_validation_report(report)

        # Print drift warnings accumulated by the pipeline
        for w in ctx.warnings:
            typer.echo(w, err=True)

    raise typer.Exit(code=exit_code)


def _print_validation_report(report) -> None:
    """Print a Rich table of validation results to stdout."""
    from rich.console import Console
    from rich.table import Table

    table = Table(title="Validation Report")
    table.add_column("Row", style="dim", justify="right")
    table.add_column("Status")
    table.add_column("Violations")

    # Build per-row violation map
    violation_map: dict[int, list[str]] = {}
    for v in report.violations:
        row_num = v["row"]
        violation_map.setdefault(row_num, []).append(f"{v['column']}: {v['violation']}")

    displayed = 0
    for row_num in range(1, report.total_rows + 1):
        if displayed >= 50:
            break
        viols = violation_map.get(row_num, [])
        if viols:
            table.add_row(str(row_num), "[red]FAIL[/red]", "; ".join(viols))
        else:
            table.add_row(str(row_num), "[green]PASS[/green]", "")
        displayed += 1

    Console().print(table)

    if report.total_rows > 50:
        typer.echo(f"(Showing first 50 of {report.total_rows} rows)")

    typer.echo(
        f"{report.pass_count}/{report.total_rows} rows passed ({report.pass_rate:.1%})"
    )
