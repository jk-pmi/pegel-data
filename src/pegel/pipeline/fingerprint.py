"""Fingerprint engine for pegel data observability.

Computes per-column statistical fingerprints from the _pegel_staging table
and persists them to the pegel_fingerprints DuckDB table. On subsequent runs,
incoming staging data is compared against stored baselines to detect drift.

Public API
----------
ensure_fingerprint_table(db)
compute_staging_fingerprint(db, staging_table, column_name) -> dict
save_fingerprint_baseline(db, contract_name, contract)
load_fingerprint_baseline(db, contract_name) -> dict[str, dict]
check_drift(db, staging_table, contract) -> tuple[list[str], bool]
"""

from __future__ import annotations

import datetime

import duckdb

from pegel.contracts.models import Contract
from pegel.pipeline.stats import _detect_format

# ---------------------------------------------------------------------------
# Drift thresholds
# ---------------------------------------------------------------------------

DEFAULT_NULL_RATE_THRESHOLD_PP = 10   # percentage points
DEFAULT_CARDINALITY_RATIO_THRESHOLD = 0.5  # 50% ratio change


# ---------------------------------------------------------------------------
# DDL
# ---------------------------------------------------------------------------

FINGERPRINT_DDL = """
CREATE TABLE IF NOT EXISTS pegel_fingerprints (
    contract_name    VARCHAR NOT NULL,
    column_name      VARCHAR NOT NULL,
    null_rate        DOUBLE NOT NULL,
    cardinality      INTEGER NOT NULL,
    detected_format  VARCHAR NOT NULL,
    row_count        INTEGER NOT NULL,
    captured_at      TIMESTAMP NOT NULL,
    PRIMARY KEY (contract_name, column_name)
)
"""


def ensure_fingerprint_table(db: duckdb.DuckDBPyConnection) -> None:
    """Create the pegel_fingerprints table if it does not already exist (idempotent)."""
    db.execute(FINGERPRINT_DDL)


# ---------------------------------------------------------------------------
# Compute
# ---------------------------------------------------------------------------


def compute_staging_fingerprint(
    db: duckdb.DuckDBPyConnection,
    staging_table: str,
    column_name: str,
) -> dict:
    """Compute statistical fingerprint for one column in a staging table.

    Parameters
    ----------
    db:
        Open DuckDB connection.
    staging_table:
        Name of the staging table to query (e.g. "_pegel_staging").
    column_name:
        Column name to compute fingerprint for (must exist in staging_table).

    Returns
    -------
    dict with keys:
        - null_rate: float (0.0–1.0)
        - cardinality: int (distinct non-null values)
        - detected_format: str ("text", "date_dd.mm.yyyy", "german_number", "unknown")
        - row_count: int (total rows including nulls)
    """
    safe = column_name.replace('"', '""')
    quoted = f'"{safe}"'

    agg_row = db.execute(
        f"SELECT "
        f"  COUNT(*) AS total, "
        f"  COUNT(CASE WHEN {quoted} IS NOT NULL THEN 1 END) AS non_null_count, "
        f"  COUNT(DISTINCT CASE WHEN {quoted} IS NOT NULL THEN {quoted} END) AS unique_count "
        f"FROM {staging_table}"
    ).fetchone()

    total_count: int = agg_row[0]
    non_null_count: int = agg_row[1]
    cardinality: int = agg_row[2]
    null_count = total_count - non_null_count
    null_rate = null_count / total_count if total_count > 0 else 0.0

    # Sample up to 5 distinct non-null values for format detection
    sample_rows = db.execute(
        f"SELECT DISTINCT CAST({quoted} AS VARCHAR) FROM {staging_table} "
        f"WHERE {quoted} IS NOT NULL "
        f"LIMIT 5"
    ).fetchall()
    sample_values = [str(row[0]) for row in sample_rows]

    detected_format = _detect_format(sample_values)

    return {
        "null_rate": null_rate,
        "cardinality": cardinality,
        "detected_format": detected_format,
        "row_count": total_count,
    }


# ---------------------------------------------------------------------------
# Save / Load baseline
# ---------------------------------------------------------------------------


def save_fingerprint_baseline(
    db: duckdb.DuckDBPyConnection,
    contract_name: str,
    contract: Contract,
) -> None:
    """Compute and store per-column fingerprints from the current staging table.

    Skips columns with fingerprint='off'. Uses UPSERT (ON CONFLICT DO UPDATE)
    so subsequent calls overwrite previous baselines for the same contract+column.

    Calls ensure_fingerprint_table first to guarantee the table exists.
    """
    ensure_fingerprint_table(db)
    captured_at = datetime.datetime.now(datetime.timezone.utc)

    for col in contract.columns:
        fp_mode = getattr(col, "fingerprint", "warn")
        if fp_mode == "off":
            continue

        fp = compute_staging_fingerprint(db, "_pegel_staging", col.name)

        db.execute(
            """
            INSERT INTO pegel_fingerprints
                (contract_name, column_name, null_rate, cardinality, detected_format, row_count, captured_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT (contract_name, column_name)
            DO UPDATE SET
                null_rate       = excluded.null_rate,
                cardinality     = excluded.cardinality,
                detected_format = excluded.detected_format,
                row_count       = excluded.row_count,
                captured_at     = excluded.captured_at
            """,
            [
                contract_name,
                col.name,
                fp["null_rate"],
                fp["cardinality"],
                fp["detected_format"],
                fp["row_count"],
                captured_at,
            ],
        )


def load_fingerprint_baseline(
    db: duckdb.DuckDBPyConnection,
    contract_name: str,
) -> dict[str, dict]:
    """Load stored fingerprints for a contract from pegel_fingerprints.

    Returns an empty dict when the table doesn't exist or no rows are found.

    Returns
    -------
    dict keyed by column_name, each value a dict with:
        null_rate, cardinality, detected_format, row_count
    """
    try:
        rows = db.execute(
            """
            SELECT column_name, null_rate, cardinality, detected_format, row_count
            FROM pegel_fingerprints
            WHERE contract_name = ?
            """,
            [contract_name],
        ).fetchall()
    except Exception:
        # Table doesn't exist or any other error — treat as no baseline
        return {}

    result: dict[str, dict] = {}
    for row in rows:
        col_name, null_rate, cardinality, detected_format, row_count = row
        result[col_name] = {
            "null_rate": null_rate,
            "cardinality": cardinality,
            "detected_format": detected_format,
            "row_count": row_count,
        }
    return result


# ---------------------------------------------------------------------------
# Drift detection
# ---------------------------------------------------------------------------


def check_drift(
    db: duckdb.DuckDBPyConnection,
    staging_table: str,
    contract: Contract,
) -> tuple[list[str], bool]:
    """Compare current staging data against stored fingerprint baseline.

    Returns ([], False) when no baseline exists (first run).

    For each column where fingerprint != 'off':
    - Compares null_rate, cardinality, detected_format against thresholds.
    - Produces formatted warning strings.
    - strict columns that drift set blocked=True.
    - warn columns that drift produce warnings but don't block.

    Parameters
    ----------
    db:
        Open DuckDB connection with pegel_fingerprints table accessible.
    staging_table:
        Name of the staging table (e.g. "_pegel_staging").
    contract:
        Contract definition (used for column names and fingerprint modes).

    Returns
    -------
    tuple[list[str], bool]
        (warning_messages, blocked)
    """
    baseline = load_fingerprint_baseline(db, contract.name)

    # No baseline → first run, skip drift check
    if not baseline:
        return [], False

    warnings: list[str] = []
    blocked = False

    for col in contract.columns:
        fp_mode = getattr(col, "fingerprint", "warn")
        if fp_mode == "off":
            continue

        # If this column has no stored baseline entry, skip it
        if col.name not in baseline:
            continue

        stored = baseline[col.name]
        current = compute_staging_fingerprint(db, staging_table, col.name)

        col_warnings: list[str] = []

        # --- null_rate check (threshold in percentage points) ---
        stored_nr_pp = stored["null_rate"] * 100
        current_nr_pp = current["null_rate"] * 100
        delta_pp = current_nr_pp - stored_nr_pp
        if abs(delta_pp) > DEFAULT_NULL_RATE_THRESHOLD_PP:
            sign = "+" if delta_pp >= 0 else ""
            col_warnings.append(
                f'Drift: column "{col.name}" null_rate '
                f'{stored_nr_pp:.0f}% \u2192 {current_nr_pp:.0f}% '
                f'(\u0394{sign}{delta_pp:.0f}pp)'
            )

        # --- cardinality check (ratio threshold) ---
        stored_card = stored["cardinality"]
        current_card = current["cardinality"]
        if stored_card > 0:
            ratio_change = abs(current_card - stored_card) / stored_card
            if ratio_change > DEFAULT_CARDINALITY_RATIO_THRESHOLD:
                col_warnings.append(
                    f'Drift: column "{col.name}" cardinality '
                    f'{stored_card} \u2192 {current_card} '
                    f'({ratio_change * 100:.0f}% change)'
                )
        elif current_card > 0:
            # Was zero, now non-zero — always flag
            col_warnings.append(
                f'Drift: column "{col.name}" cardinality '
                f'{stored_card} \u2192 {current_card}'
            )

        # --- format check (any change triggers warning) ---
        stored_fmt = stored["detected_format"]
        current_fmt = current["detected_format"]
        if stored_fmt != current_fmt:
            col_warnings.append(
                f'Drift: column "{col.name}" format '
                f'"{stored_fmt}" \u2192 "{current_fmt}"'
            )

        if col_warnings:
            warnings.extend(col_warnings)
            if fp_mode == "strict":
                blocked = True

    return warnings, blocked
