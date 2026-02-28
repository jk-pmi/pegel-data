"""Pipeline orchestrator: run_pipeline and validate_pipeline.

Coordinates: parse -> signature -> recipe -> extract -> validate -> load -> log.

Public API
----------
run_pipeline(ctx, contract, source_path) -> int
validate_pipeline(ctx, contract, source_path) -> int

Both return 0 on success (no validation failures), 1 if any rows fail validation.
Both write a run log entry to pegel_runs.
Staging table (_pegel_staging) is always cleaned up in a finally block.
"""

from __future__ import annotations

import datetime
from pathlib import Path
from uuid import uuid4

import typer

from pegel.contracts.models import Contract
from pegel.pipeline.context import RunContext
from pegel.pipeline.loader import load_to_warehouse, write_run_log
from pegel.pipeline.recipe import (
    compute_contract_hash,
    compute_source_signature,
    generate_stub_recipe,
    load_cached_recipe,
    save_recipe,
)
from pegel.pipeline.validate import validate


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _get_contract_dir(ctx: RunContext) -> Path:
    """Resolve contract directory from RunContext."""
    from pegel.config import get_contracts_dir

    contracts_dir = get_contracts_dir(ctx.pegel_dir)
    return contracts_dir / (ctx.contract_name or "")


def _parse_source(source_path: Path, db):
    """Dispatch to the correct parser based on file extension."""
    ext = source_path.suffix.lower()
    if ext in (".xlsx", ".xls"):
        from pegel.parsing.excel import parse_excel

        return parse_excel(source_path, db)
    else:
        from pegel.parsing.csv_parser import parse_csv

        return parse_csv(source_path, db)


def _get_or_create_recipe(contract_dir: Path, parse_result, contract: Contract):
    """Load cached recipe or generate + save stub, then return (module, recipe_source)."""
    source_sig = compute_source_signature(parse_result.headers, parse_result.row_count)
    contract_hash = compute_contract_hash(contract)

    recipe_mod = load_cached_recipe(contract_dir, source_sig, contract_hash)
    if recipe_mod is not None:
        return recipe_mod, "cached"

    # Generate stub recipe
    code = generate_stub_recipe(contract)
    meta = {
        "source_signature": source_sig,
        "contract_hash": contract_hash,
        "contract_version": contract.version,
        "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "recipe_source": "stub",
    }
    save_recipe(contract_dir, code, meta)
    recipe_mod = load_cached_recipe(contract_dir, source_sig, contract_hash)
    return recipe_mod, "stub"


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


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def run_pipeline(ctx: RunContext, contract: Contract, source_path: Path) -> int:
    """Execute full pipeline: parse -> recipe -> validate -> load -> log.

    Returns 0 if all rows pass validation, 1 if any rows fail.
    Always writes a run log entry and cleans up the staging table.
    """
    db = ctx.db_connection
    contract_dir = _get_contract_dir(ctx)

    # Drop staging table before extract (Pitfall 4 prevention)
    db.execute("DROP TABLE IF EXISTS _pegel_staging")

    rows_out = 0
    status = "failed"
    recipe_source = "stub"
    parse_result = None
    report = None

    try:
        # 1. Parse
        parse_result = _parse_source(source_path, db)

        # 2-4. Recipe (signature + hash + cache check + generate if needed)
        recipe_mod, recipe_source = _get_or_create_recipe(contract_dir, parse_result, contract)

        # 5. Preflight
        try:
            recipe_mod.preflight(str(source_path), db)
        except ValueError as exc:
            # Record failed run and re-raise
            write_run_log(
                db,
                uuid4().hex,
                str(source_path),
                contract.name,
                contract.version,
                recipe_source,
                "run",
                parse_result.row_count if parse_result else 0,
                0,
                0,
                0,
                0.0,
                "failed",
            )
            raise exc

        # 6. Extract
        staging_table = recipe_mod.extract(str(source_path), db, contract)

        # 7. Validate
        report = validate(db, staging_table, contract)

        # 8. Load (only rows that passed)
        if report.pass_count > 0:
            rows_out = load_to_warehouse(db, staging_table, contract)
        else:
            rows_out = 0

        # 9. Determine status
        if report.fail_count == 0:
            status = "success"
        elif report.pass_count > 0 and report.fail_count > 0:
            status = "partial"
        else:
            status = "failed"

    finally:
        # 10. Write run log
        write_run_log(
            db,
            uuid4().hex,
            str(source_path),
            contract.name,
            contract.version,
            recipe_source,
            "run",
            parse_result.row_count if parse_result else 0,
            rows_out,
            report.pass_count if report else 0,
            report.fail_count if report else 0,
            report.pass_rate if report else 0.0,
            status,
        )

        # 11. Cleanup staging table
        db.execute("DROP TABLE IF EXISTS _pegel_staging")

    return 0 if (report is not None and report.fail_count == 0) else 1


def validate_pipeline(ctx: RunContext, contract: Contract, source_path: Path) -> int:
    """Dry-run pipeline: parse -> recipe -> validate -> log (no load).

    Prints a Rich table showing per-row pass/fail status.
    Returns 0 if all rows pass validation, 1 if any rows fail.
    Always writes a run log entry with mode="validate" and rows_out=0.
    """
    db = ctx.db_connection
    contract_dir = _get_contract_dir(ctx)

    # Drop staging table before extract (Pitfall 4 prevention)
    db.execute("DROP TABLE IF EXISTS _pegel_staging")

    status = "failed"
    recipe_source = "stub"
    parse_result = None
    report = None

    try:
        # 1. Parse
        parse_result = _parse_source(source_path, db)

        # 2-4. Recipe
        recipe_mod, recipe_source = _get_or_create_recipe(contract_dir, parse_result, contract)

        # 5. Preflight
        try:
            recipe_mod.preflight(str(source_path), db)
        except ValueError as exc:
            write_run_log(
                db,
                uuid4().hex,
                str(source_path),
                contract.name,
                contract.version,
                recipe_source,
                "validate",
                parse_result.row_count if parse_result else 0,
                0,
                0,
                0,
                0.0,
                "failed",
            )
            raise exc

        # 6. Extract
        staging_table = recipe_mod.extract(str(source_path), db, contract)

        # 7. Validate
        report = validate(db, staging_table, contract)

        # 8. Print report
        _print_validation_report(report)

        # 9. Determine status
        if report.fail_count == 0:
            status = "success"
        elif report.pass_count > 0:
            status = "partial"
        else:
            status = "failed"

    finally:
        # 10. Write run log (mode=validate, rows_out=0)
        write_run_log(
            db,
            uuid4().hex,
            str(source_path),
            contract.name,
            contract.version,
            recipe_source,
            "validate",
            parse_result.row_count if parse_result else 0,
            0,
            report.pass_count if report else 0,
            report.fail_count if report else 0,
            report.pass_rate if report else 0.0,
            status,
        )

        # 11. Cleanup staging table
        db.execute("DROP TABLE IF EXISTS _pegel_staging")

    return 0 if (report is not None and report.fail_count == 0) else 1
