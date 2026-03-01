"""pegel run command — run full pipeline: parse -> recipe -> validate -> load."""

from __future__ import annotations

from pathlib import Path

import typer


def run(
    contract: str = typer.Argument(..., help="Contract name (directory name under .pegel/contracts/)"),
    file: Path = typer.Argument(..., help="Source file path (.xlsx or .csv)", exists=True),
) -> None:
    """Run full pipeline: parse -> recipe -> validate -> load."""
    from pegel.cli.app import run_with_error_handling

    run_with_error_handling(_run_impl, contract, file)


def _run_impl(contract_name: str, source_path: Path) -> None:
    """Core run logic wrapped by run_with_error_handling."""
    from pegel.backend import LocalBackend
    from pegel.config import find_pegel_dir, get_contracts_dir, resolve_db_path
    from pegel.contracts.loader import load_contract
    from pegel.pipeline.context import RunContext
    from pegel.pipeline.runner import run_pipeline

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
        exit_code = run_pipeline(ctx, contract, source_path)

        # Print drift warnings accumulated by the pipeline
        for w in ctx.warnings:
            typer.echo(w, err=True)

    if exit_code == 0:
        typer.echo(f"Loaded rows to {contract.target.table}")
    else:
        typer.echo("Validation failures — partial load or no load", err=True)

    raise typer.Exit(code=exit_code)
