"""pegel init command — initialize a pegel project in the current directory.

Two modes:
    Wizard (default): interactive prompts for contract name, table, and columns.
    Quick (--quick):  one-shot scaffold — user edits the YAML directly after.

Both modes produce the same .pegel/ directory structure:
    .pegel/
        contracts/{name}/
            contract.yaml   # Pydantic-validated, atomic write
            sample.csv      # Example data matching the contract columns
        recipes/            # empty, for Phase 2+
        runs/               # empty, for Phase 2+
        fingerprints/       # empty, for Phase 4
        .gitignore          # tracks contracts/recipes, ignores data.duckdb/runs/fingerprints

CRITICAL: pegel init does NOT open a DuckDB connection. The data.duckdb file
is created lazily on first `pegel run`. This avoids the DuckDB file-lock
pitfall during interactive wizard input (RESEARCH.md Pitfall 1).
"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Optional

import typer

from pegel.contracts.models import ColumnContract, ColumnType, Contract, TargetSpec
from pegel.contracts.versioning import save_contract

# Exit codes (mirrors constants in cli/app.py — kept separate to avoid circular import)
_EXIT_CONFIG: int = 2

# ---------------------------------------------------------------------------
# .pegel/.gitignore content
# ---------------------------------------------------------------------------

_GITIGNORE_CONTENT = """\
# Managed by pegel — do not edit manually.
# Track: contracts/ and recipes/ (source of truth for pipeline definitions)
# Ignore: runtime files (DuckDB database, logs, run artifacts, fingerprints)
data.duckdb
data.duckdb.wal
runs/
fingerprints/
debug.log
"""

# ---------------------------------------------------------------------------
# Default sample CSV columns (used when no columns defined in --quick mode)
# ---------------------------------------------------------------------------

_DEFAULT_SAMPLE_HEADERS = ["Region", "Umsatz", "Datum", "Vertrieb"]
_DEFAULT_SAMPLE_ROWS = [
    ["Nord", "1.234,56", "28.02.2026", "Schmidt"],
    ["Süd", "2.345,67", "28.02.2026", "Müller"],
    ["Ost", "3.456,78", "28.02.2026", "Schulz"],
    ["West", "4.567,89", "28.02.2026", "Wagner"],
    ["Mitte", "5.678,90", "28.02.2026", "Fischer"],
]


# ---------------------------------------------------------------------------
# Command implementation
# ---------------------------------------------------------------------------


def init(
    contract_name: Optional[str] = typer.Argument(
        None,
        help="Contract name (slug). Used as directory name under .pegel/contracts/.",
    ),
    quick: bool = typer.Option(
        False,
        "--quick",
        "-q",
        help="Skip wizard, create scaffold for manual editing.",
    ),
) -> None:
    """Initialize a pegel project in the current directory.

    Creates .pegel/ with a contract scaffold, sample CSV, and .gitignore.
    Run without arguments to start the interactive wizard.
    Use --quick to skip prompts and create a scaffold for manual editing.
    """
    # Import here (lazy) to avoid circular import: app imports cmd_init imports app
    from pegel.cli.app import run_with_error_handling  # noqa: PLC0415
    run_with_error_handling(_init_impl, contract_name, quick)


def _init_impl(contract_name: Optional[str], quick: bool) -> None:
    """Core init logic (wrapped by run_with_error_handling for error mapping)."""
    pegel_dir = Path(".pegel")

    # Guard: already initialized
    if pegel_dir.is_dir():
        typer.echo(
            "Error: .pegel/ already exists in this directory. "
            "Remove it first to re-initialize.",
            err=True,
        )
        raise typer.Exit(code=_EXIT_CONFIG)

    # --- Determine name, table, and columns ---------------------------------
    if quick and contract_name:
        name = contract_name
        table = contract_name.replace("-", "_")
        columns: list[ColumnContract] = []
    else:
        # Interactive wizard
        name = typer.prompt("Contract name", default=contract_name or "my_contract")
        table = typer.prompt("Target table name", default=name.replace("-", "_"))
        columns = _run_column_wizard()

    # --- Create .pegel/ directory structure ---------------------------------
    contracts_dir = pegel_dir / "contracts" / name
    (pegel_dir / "recipes").mkdir(parents=True, exist_ok=True)
    (pegel_dir / "runs").mkdir(parents=True, exist_ok=True)
    (pegel_dir / "fingerprints").mkdir(parents=True, exist_ok=True)
    contracts_dir.mkdir(parents=True, exist_ok=True)

    # .gitignore inside .pegel/
    gitignore_path = pegel_dir / ".gitignore"
    gitignore_path.write_text(_GITIGNORE_CONTENT, encoding="utf-8")

    # --- Build and save the Contract ----------------------------------------
    contract = Contract(
        name=name,
        version=1,
        description=f"Contract for {name} data ingestion.",
        target=TargetSpec(table=table),
        columns=columns,
    )
    save_contract(contracts_dir, contract)

    # --- Create sample CSV alongside contract --------------------------------
    sample_path = contracts_dir / "sample.csv"
    _write_sample_csv(sample_path, columns)

    # --- Success message ------------------------------------------------------
    typer.echo(
        f"Initialized .pegel/ with contract '{name}'. "
        f"Edit .pegel/contracts/{name}/contract.yaml to customize."
    )
    if not quick or not contract_name:
        typer.echo(
            f"Run `pegel run {name} .pegel/contracts/{name}/sample.csv` to test."
        )


def _run_column_wizard() -> list[ColumnContract]:
    """Interactive column definition wizard.

    Prompts for column name (empty string to finish), type, and required flag.
    Returns a list of ColumnContract objects.
    """
    columns: list[ColumnContract] = []
    typer.echo("\nDefine contract columns (press Enter with empty name to finish):")

    valid_types = [t.value for t in ColumnType]
    type_hint = "/".join(valid_types)

    while True:
        col_name = typer.prompt("  Column name (empty to finish)", default="")
        if not col_name.strip():
            break

        col_type_str = typer.prompt(
            f"  Type ({type_hint})", default="string"
        )
        required = typer.confirm("  Required?", default=True)

        try:
            col = ColumnContract(
                name=col_name.strip(),
                type=ColumnType(col_type_str.strip().lower()),
                required=required,
            )
            columns.append(col)
            typer.echo(f"  + Added column '{col.name}' ({col.type.value})")
        except Exception as e:
            typer.echo(f"  Warning: skipped column '{col_name}' — {e}", err=True)

    return columns


def _write_sample_csv(path: Path, columns: list[ColumnContract]) -> None:
    """Write a sample CSV file next to the contract.

    If columns are defined, writes a minimal example with 3 data rows.
    If no columns (--quick scaffold), uses a default German sales example.
    """
    if columns:
        headers = [c.name for c in columns]
        # Generate minimal sample rows (placeholder values by type)
        rows = []
        for i in range(3):
            row = []
            for col in columns:
                if col.type == ColumnType.INTEGER:
                    row.append(str(i + 1))
                elif col.type == ColumnType.FLOAT:
                    row.append(f"{(i + 1) * 100.0:.2f}")
                elif col.type == ColumnType.DATE:
                    row.append(f"2026-01-{i + 1:02d}")
                elif col.type == ColumnType.BOOLEAN:
                    row.append("true" if i % 2 == 0 else "false")
                elif col.type == ColumnType.ENUM and col.enum:
                    row.append(col.enum[i % len(col.enum)])
                else:
                    row.append(f"example_{i + 1}")
            rows.append(row)
    else:
        headers = _DEFAULT_SAMPLE_HEADERS
        rows = _DEFAULT_SAMPLE_ROWS

    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(headers)
        writer.writerows(rows)
