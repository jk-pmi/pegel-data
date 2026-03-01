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
    from pegel.config import find_pegel_dir, get_contracts_dir, resolve_db_path
    from pegel.contracts.loader import load_contract
    from pegel.db.connection import ConnectionManager
    from pegel.pipeline.context import RunContext
    from pegel.pipeline.runner import validate_pipeline

    pegel_dir = find_pegel_dir()
    contract_dir = get_contracts_dir(pegel_dir) / contract_name
    contract = load_contract(contract_dir / "contract.yaml")

    with ConnectionManager(resolve_db_path(pegel_dir, contract)) as conn:
        ctx = RunContext(
            pegel_dir=pegel_dir,
            db_connection=conn,
            contract_name=contract_name,
            source_path=source_path,
        )
        exit_code = validate_pipeline(ctx, contract, source_path)

    raise typer.Exit(code=exit_code)
