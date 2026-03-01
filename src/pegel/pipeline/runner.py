"""Pipeline orchestrator: run_pipeline and validate_pipeline.

Coordinates: parse -> signature -> recipe -> sandbox execute -> validate -> load -> log.

On cache miss:
- If ANTHROPIC_API_KEY is set: generates recipe via Claude AI
- Otherwise: falls back to stub recipe generation

Execution goes through run_in_sandbox (in-memory DuckDB, restricted imports,
time/memory limits). The sandbox returns a pyarrow.Table which is ingested
into the warehouse DuckDB for validation and loading.

Retry logic: if sandbox execution raises OR contract validation fails,
the pipeline retries up to 3 total attempts (with error context forwarded
to Claude on each retry). After 3 failures the failed recipe is saved for
inspection and a RuntimeError is raised.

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
import os
from pathlib import Path
from uuid import uuid4

import typer

from pegel.contracts.models import Contract
from pegel.pipeline.ai_recipe import generate_ai_recipe
from pegel.pipeline.context import RunContext
from pegel.pipeline.fingerprint import check_drift, save_fingerprint_baseline
from pegel.pipeline.loader import load_to_warehouse, write_run_log
from pegel.pipeline.recipe import (
    compute_contract_hash,
    compute_source_signature,
    generate_stub_recipe,
    load_cached_recipe,
    save_recipe,
)
from pegel.pipeline.sandbox import run_in_sandbox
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
        from pegel.parsing.csv import parse_csv

        return parse_csv(source_path, db)


def _get_or_create_recipe(
    contract_dir: Path,
    parse_result,
    contract: Contract,
    db,
    source_path: Path,
) -> tuple[object, str, dict]:
    """Load cached recipe or generate + save, then return (code, recipe_source, column_mapping).

    On cache miss:
    - If ANTHROPIC_API_KEY is set: calls generate_ai_recipe for AI-based generation
    - Otherwise: falls back to generate_stub_recipe

    Returns
    -------
    tuple[str, str, dict]
        (recipe_code, recipe_source, column_mapping) where recipe_code is the
        Python source string, recipe_source is 'cached', 'ai', or 'stub', and
        column_mapping is {} for cached/stub recipes or the AI mapping dict.
    """
    source_sig = compute_source_signature(parse_result.headers, parse_result.row_count)
    contract_hash = compute_contract_hash(contract)

    # Check cache first — return (code, "cached", {}) on hit
    recipe_mod = load_cached_recipe(contract_dir, source_sig, contract_hash)
    if recipe_mod is not None:
        # Read the raw code for sandbox execution
        recipe_path = contract_dir / "recipe.py"
        code = recipe_path.read_text(encoding="utf-8")
        return code, "cached", {}

    # Cache miss — decide: AI or stub
    if os.environ.get("ANTHROPIC_API_KEY"):
        from pegel.pipeline.stats import compute_column_stats

        stats = compute_column_stats(db, source_path)
        code, column_mapping = generate_ai_recipe(
            source_path, contract, parse_result.headers, stats
        )
        recipe_source = "ai"
    else:
        code = generate_stub_recipe(contract)
        column_mapping = {}
        recipe_source = "stub"

    # Save recipe (with column_mapping in meta for AI-generated recipes)
    meta: dict = {
        "source_signature": source_sig,
        "contract_hash": contract_hash,
        "contract_version": contract.version,
        "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "recipe_source": recipe_source,
    }
    if column_mapping:
        meta["column_mapping"] = column_mapping

    save_recipe(contract_dir, code, meta)
    return code, recipe_source, column_mapping


def _build_validation_error_summary(report) -> str:
    """Build a human-readable summary of validation failures."""
    if report is None or report.fail_count == 0:
        return ""

    failed_cols: dict[str, list[str]] = {}
    for v in report.violations:
        col = v.get("column", "unknown")
        viol = v.get("violation", "unknown constraint")
        failed_cols.setdefault(col, []).append(viol)

    lines = [
        f"Validation failed: {report.fail_count}/{report.total_rows} rows failed.",
        "Columns with violations:",
    ]
    for col, viols in failed_cols.items():
        unique_viols = list(dict.fromkeys(viols))  # deduplicate preserving order
        lines.append(f"  - {col}: {'; '.join(unique_viols[:3])}")

    return "\n".join(lines)


def _execute_with_retry(
    contract_dir: Path,
    recipe_code: str,
    recipe_source: str,
    source_path: Path,
    contract: Contract,
    ctx: RunContext,
    parse_result,
    *,
    max_attempts: int = 3,
    status=None,
) -> tuple[str, object]:
    """Execute recipe via sandbox with retry on failure.

    Attempts sandbox execution and contract validation. On failure (sandbox
    exception or validation failure), retries with AI regeneration (error
    forwarded to Claude) up to *max_attempts* total.

    Parameters
    ----------
    contract_dir:
        Directory for saving recipe files.
    recipe_code:
        Initial recipe Python source code.
    recipe_source:
        Label for initial attempt: "ai", "stub", or "cached".
    source_path:
        Path to source CSV for sandbox and stats computation.
    contract:
        Contract instance for sandbox execution and validation.
    ctx:
        RunContext with db_connection (warehouse DuckDB).
    parse_result:
        Parse result from _parse_source (provides headers).
    max_attempts:
        Maximum number of execution attempts. Default: 3.
    status:
        Optional Rich Status object for spinner updates.

    Returns
    -------
    tuple[str, object]
        (final_recipe_source, report) where report is the ValidationReport.

    Raises
    ------
    RuntimeError
        After all attempts exhausted, with message indicating how many attempts
        were made and the last error encountered.
    """
    db = ctx.db_connection
    current_code = recipe_code
    current_source = recipe_source
    last_error: str | None = None
    last_code: str | None = None
    report = None

    for attempt in range(1, max_attempts + 1):
        if status is not None:
            if attempt == 1:
                status.update("Executing recipe in sandbox...")
            else:
                status.update(f"Retrying (attempt {attempt}/{max_attempts})...")

        try:
            # Execute recipe in sandbox — returns pyarrow.Table
            arrow_table = run_in_sandbox(current_code, source_path, contract)

            # Ingest arrow data into warehouse DuckDB
            db.register("arrow_table", arrow_table)
            try:
                db.execute(
                    "CREATE OR REPLACE TABLE _pegel_staging AS SELECT * FROM arrow_table"
                )
            finally:
                db.unregister("arrow_table")

            # Run contract validation against _pegel_staging
            if status is not None:
                status.update("Validating output against contract...")

            report = validate(db, "_pegel_staging", contract)

            if report.fail_count == 0 or not os.environ.get("ANTHROPIC_API_KEY"):
                # Success, or no API key to retry with
                return current_source, report

            # Validation failed — check if we have retries left
            if attempt >= max_attempts:
                # No more retries — save failed recipe for inspection
                failed_path = contract_dir / "recipe_failed.py"
                failed_path.write_text(current_code, encoding="utf-8")
                raise RuntimeError(
                    f"All {max_attempts} recipe generation attempts failed. "
                    f"Last error: {_build_validation_error_summary(report)}"
                )

            # Build error message for retry
            last_error = _build_validation_error_summary(report)
            last_code = current_code

        except RuntimeError as exc:
            if "All" in str(exc) and "attempts failed" in str(exc):
                raise  # Re-raise our own final error

            # Sandbox execution failed
            if attempt >= max_attempts or not os.environ.get("ANTHROPIC_API_KEY"):
                # Save failed recipe and re-raise
                failed_path = contract_dir / "recipe_failed.py"
                failed_path.write_text(current_code, encoding="utf-8")
                raise RuntimeError(
                    f"All {max_attempts} recipe generation attempts failed. "
                    f"Last error: {exc}"
                ) from exc

            last_error = str(exc)
            last_code = current_code

        except (TimeoutError, MemoryError, ImportError, PermissionError) as exc:
            # Non-recoverable sandbox errors
            failed_path = contract_dir / "recipe_failed.py"
            failed_path.write_text(current_code, encoding="utf-8")
            raise RuntimeError(
                f"All {max_attempts} recipe generation attempts failed. "
                f"Last error: {exc}"
            ) from exc

        # Retry: call generate_ai_recipe with error context
        from pegel.pipeline.stats import compute_column_stats

        if status is not None:
            status.update(f"Generating retry recipe (attempt {attempt + 1}/{max_attempts})...")

        stats = compute_column_stats(db, source_path)
        retry_code, column_mapping = generate_ai_recipe(
            source_path,
            contract,
            parse_result.headers,
            stats,
            error_message=last_error,
            previous_code=last_code,
        )

        retry_source = f"ai-retry-{attempt}"
        source_sig = compute_source_signature(parse_result.headers, parse_result.row_count)
        contract_hash = compute_contract_hash(contract)
        meta = {
            "source_signature": source_sig,
            "contract_hash": contract_hash,
            "contract_version": contract.version,
            "created_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
            "recipe_source": retry_source,
        }
        if column_mapping:
            meta["column_mapping"] = column_mapping
        save_recipe(contract_dir, retry_code, meta)

        current_code = retry_code
        current_source = retry_source

    # Should never reach here (loop raises before this point)
    raise RuntimeError(f"All {max_attempts} recipe generation attempts failed.")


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
    """Execute full pipeline: parse -> recipe -> sandbox -> validate -> load -> log.

    Returns 0 if all rows pass validation, 1 if any rows fail.
    Always writes a run log entry and cleans up the staging table.
    """
    from rich.console import Console
    from rich.status import Status

    db = ctx.db_connection
    contract_dir = _get_contract_dir(ctx)

    # Drop staging table before extract (Pitfall 4 prevention)
    db.execute("DROP TABLE IF EXISTS _pegel_staging")

    rows_out = 0
    status_str = "failed"
    recipe_source = "stub"
    parse_result = None
    report = None
    drift_warnings: list[str] = []

    try:
        # 1. Parse
        parse_result = _parse_source(source_path, db)

        with Console().status("Generating recipe...") as spinner:
            # 2-4. Recipe (signature + hash + cache check + generate if needed)
            recipe_code, recipe_source, _column_mapping = _get_or_create_recipe(
                contract_dir, parse_result, contract, db, source_path
            )

            # 5-7. Execute via sandbox + validate with retry
            recipe_source, report = _execute_with_retry(
                contract_dir,
                recipe_code,
                recipe_source,
                source_path,
                contract,
                ctx,
                parse_result,
                status=spinner,
            )

        # 7.5 Drift check (before load — staging table still exists)
        drift_warnings, drift_blocked = check_drift(db, "_pegel_staging", contract)
        if drift_blocked:
            status_str = "failed"
            raise RuntimeError(
                "Drift detected in strict columns — load blocked. "
                + "; ".join(drift_warnings)
            )

        # 8. Load (only rows that passed)
        if report.pass_count > 0:
            rows_out = load_to_warehouse(db, "_pegel_staging", contract)
        else:
            rows_out = 0

        # 8.5 Update fingerprint baseline (staging table still alive before finally cleanup)
        save_fingerprint_baseline(db, contract.name, contract)

        # 9. Determine status
        if report.fail_count == 0:
            status_str = "success"
        elif report.pass_count > 0 and report.fail_count > 0:
            status_str = "partial"
        else:
            status_str = "failed"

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
            status_str,
        )

        # 11. Cleanup staging table
        db.execute("DROP TABLE IF EXISTS _pegel_staging")

    # Print drift warnings as inline summary lines after the run
    for w in drift_warnings:
        typer.echo(w, err=True)

    return 0 if (report is not None and report.fail_count == 0) else 1


def validate_pipeline(ctx: RunContext, contract: Contract, source_path: Path) -> int:
    """Dry-run pipeline: parse -> recipe -> sandbox -> validate -> log (no load).

    Prints a Rich table showing per-row pass/fail status.
    Returns 0 if all rows pass validation, 1 if any rows fail.
    Always writes a run log entry with mode="validate" and rows_out=0.
    """
    from rich.console import Console
    from rich.status import Status

    db = ctx.db_connection
    contract_dir = _get_contract_dir(ctx)

    # Drop staging table before extract (Pitfall 4 prevention)
    db.execute("DROP TABLE IF EXISTS _pegel_staging")

    status_str = "failed"
    recipe_source = "stub"
    parse_result = None
    report = None
    validate_drift_warnings: list[str] = []

    try:
        # 1. Parse
        parse_result = _parse_source(source_path, db)

        with Console().status("Generating recipe...") as spinner:
            # 2-4. Recipe
            recipe_code, recipe_source, _column_mapping = _get_or_create_recipe(
                contract_dir, parse_result, contract, db, source_path
            )

            # 5-7. Execute via sandbox + validate with retry
            recipe_source, report = _execute_with_retry(
                contract_dir,
                recipe_code,
                recipe_source,
                source_path,
                contract,
                ctx,
                parse_result,
                status=spinner,
            )

        # 8. Print report
        _print_validation_report(report)

        # 8.5 Drift check — informational only in validate mode (never blocks)
        validate_drift_warnings, _ = check_drift(db, "_pegel_staging", contract)

        # 9. Determine status
        if report.fail_count == 0:
            status_str = "success"
        elif report.pass_count > 0:
            status_str = "partial"
        else:
            status_str = "failed"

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
            status_str,
        )

        # 11. Cleanup staging table
        db.execute("DROP TABLE IF EXISTS _pegel_staging")

    # Print drift warnings as informational summary lines after validate
    for w in validate_drift_warnings:
        typer.echo(w, err=True)

    return 0 if (report is not None and report.fail_count == 0) else 1
