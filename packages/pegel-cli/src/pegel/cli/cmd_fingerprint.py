"""pegel fingerprint subcommand group — fingerprint management commands."""

from __future__ import annotations

import typer

fingerprint_app = typer.Typer(name="fingerprint", help="Fingerprint management commands.")


@fingerprint_app.command("reset")
def reset(
    contract: str = typer.Argument(..., help="Contract name"),
) -> None:
    """Reset fingerprint baseline for a contract, forcing re-baseline on next run."""
    from pegel.cli.app import run_with_error_handling

    run_with_error_handling(_reset_impl, contract)


def _reset_impl(contract_name: str) -> None:
    """Core reset logic: delete all pegel_fingerprints rows for the given contract."""
    from pegel.backend import LocalBackend
    from pegel.config import find_pegel_dir, get_contracts_dir, resolve_db_path
    from pegel.contracts.loader import load_contract

    pegel_dir = find_pegel_dir()
    contract_dir = get_contracts_dir(pegel_dir) / contract_name
    contract = load_contract(contract_dir / "contract.yaml")

    with LocalBackend(pegel_dir, resolve_db_path(pegel_dir, contract)) as backend:
        db = backend.get_db_connection()
        try:
            db.execute(
                "DELETE FROM pegel_fingerprints WHERE contract_name = ?",
                [contract_name],
            )
        except Exception as exc:
            error_msg = str(exc).lower()
            if "does not exist" in error_msg:
                typer.echo(f"No baseline found for contract '{contract_name}'.")
                return
            raise

    typer.echo(
        f"Fingerprint baseline reset for contract '{contract_name}'. "
        "Next run will establish a new baseline."
    )
