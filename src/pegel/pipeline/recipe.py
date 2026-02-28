"""Recipe engine: signature computation, cache load/save, and stub generation.

Public API
----------
compute_source_signature(headers, row_count) -> str
compute_contract_hash(contract) -> str
generate_stub_recipe(contract) -> str
save_recipe(contract_dir, recipe_code, meta) -> None
load_cached_recipe(contract_dir, source_sig, contract_hash) -> module | None

All public functions are pure or rely only on stdlib.
"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import textwrap
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    import types

    from pegel.contracts.models import Contract

RECIPE_FILENAME = "recipe.py"
META_FILENAME = "recipe_meta.json"


# ── Signature / hash helpers ──────────────────────────────────────────────────

def compute_source_signature(headers: list[str], row_count: int) -> str:
    """Return a 16-char hex digest identifying a source file's shape.

    The signature is:
    - **Order-independent**: headers are sorted before hashing.
    - **Bucket-stable**: ``row_count`` is bucketed to the nearest 100 so that
      minor row-count fluctuations (e.g. 150 vs 199) do not invalidate the cache.

    Parameters
    ----------
    headers:
        Column names as read from the source file.
    row_count:
        Approximate number of data rows.

    Returns
    -------
    str
        16-character lower-case hexadecimal string.
    """
    payload = {
        "headers": sorted(headers),
        "row_count_bucket": (row_count // 100) * 100,
    }
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    return digest[:16]


def compute_contract_hash(contract: "Contract") -> str:
    """Return a 12-char hex digest of the contract's column structure.

    Only structure-defining fields are included (version, column names, types,
    required flag). Description, hints, and other metadata are excluded so that
    editorial changes do not invalidate the recipe cache.

    Parameters
    ----------
    contract:
        A validated :class:`~pegel.contracts.models.Contract` instance.

    Returns
    -------
    str
        12-character lower-case hexadecimal string.
    """
    payload = {
        "version": contract.version,
        "columns": [
            {"name": c.name, "type": c.type.value, "required": c.required}
            for c in contract.columns
        ],
    }
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    return digest[:12]


# ── Stub recipe generation ────────────────────────────────────────────────────

def _inline_coerce_expression(column_name: str, column_type: str) -> str:
    """Return the same SQL expression as coerce.coerce_expression, but inline.

    This is a duplicate of the logic in coerce.py because generated recipe.py
    files must be self-contained (they cannot import from pegel at load time).
    """
    safe_name = column_name.replace('"', '""')
    quoted = f'"{safe_name}"'

    if column_type == "float":
        return (
            f"TRY_CAST(regexp_replace(regexp_replace({quoted}, '[.]', '', 'g'), ',', '.') AS DOUBLE)"
        )
    if column_type == "int":
        return f"TRY_CAST(regexp_replace({quoted}, '[.]', '', 'g') AS BIGINT)"
    if column_type == "date":
        return f"try_strptime({quoted}, '%d.%m.%Y')::DATE"
    if column_type == "boolean":
        return (
            f"CASE LOWER({quoted})"
            " WHEN 'ja' THEN TRUE"
            " WHEN 'nein' THEN FALSE"
            " WHEN 'yes' THEN TRUE"
            " WHEN 'no' THEN FALSE"
            " WHEN 'true' THEN TRUE"
            " WHEN 'false' THEN FALSE"
            " WHEN '1' THEN TRUE"
            " WHEN '0' THEN FALSE"
            " ELSE NULL END"
        )
    return quoted


def generate_stub_recipe(contract: "Contract") -> str:
    """Generate a self-contained Python stub recipe for *contract*.

    The generated module exposes two functions:

    ``preflight(source_path, db) -> dict``
        Reads headers from the CSV (all_varchar=True) and verifies that all
        required contract columns are present.  Returns
        ``{"ok": True, "headers": [...]}`` on success, ``{"ok": False, ...}``
        otherwise.

    ``extract(source_path, db, contract) -> str``
        Builds a DuckDB ``_pegel_staging`` table by reading the CSV with
        ``all_varchar=True`` and applying inline coercion SQL expressions.
        Returns the string ``"_pegel_staging"``.

    The generated code imports nothing from pegel so it can be loaded safely
    from the ``.pegel/contracts/`` directory tree via importlib.

    Parameters
    ----------
    contract:
        A validated :class:`~pegel.contracts.models.Contract` instance.

    Returns
    -------
    str
        Valid Python source code.
    """
    # Build column expressions as a SQL string (not Python expressions)
    col_expr_parts: list[str] = []
    required_names: list[str] = []

    for col in contract.columns:
        expr = _inline_coerce_expression(col.name, col.type.value)
        col_expr_parts.append(f"{expr} AS {col.name}")
        if col.required:
            required_names.append(col.name)

    # Embed the complete SQL SELECT expression list as a Python string literal
    col_exprs_sql = ", ".join(col_expr_parts)
    required_names_repr = repr(required_names)

    code = textwrap.dedent(f"""\
        # Auto-generated stub recipe — do NOT edit (will be overwritten on next run)
        # Contract: {contract.name}  version: {contract.version}

        _COL_EXPRS = {repr(col_exprs_sql)}

        def preflight(source_path, db):
            \"\"\"Read headers from source CSV and validate required columns are present.\"\"\"
            rows = db.execute(
                "SELECT * FROM read_csv(" + repr(source_path) + ", all_varchar=true, auto_detect=true) LIMIT 0"
            ).description
            headers = [row[0] for row in rows]
            required = {required_names_repr}
            missing = [c for c in required if c not in headers]
            if missing:
                return {{"ok": False, "headers": headers, "missing": missing}}
            return {{"ok": True, "headers": headers}}


        def extract(source_path, db, contract):
            \"\"\"Load source CSV into _pegel_staging table with coerced column types.\"\"\"
            sql = (
                "CREATE OR REPLACE TABLE _pegel_staging AS SELECT "
                + _COL_EXPRS
                + " FROM read_csv(" + repr(source_path) + ", all_varchar=true, auto_detect=true)"
            )
            db.execute(sql)
            return "_pegel_staging"
    """)

    return code


# ── Cache persistence ─────────────────────────────────────────────────────────

def save_recipe(contract_dir: Path, recipe_code: str, meta: dict[str, Any]) -> None:
    """Write *recipe_code* and *meta* to *contract_dir* atomically.

    Uses write-to-.tmp-then-rename so a crash mid-write never leaves a
    half-written file.  Both ``recipe.py`` and ``recipe_meta.json`` are written
    before either is renamed so that a reader always sees both or neither.

    Parameters
    ----------
    contract_dir:
        Directory in which to write the recipe files (created if missing).
    recipe_code:
        Python source code string (output of :func:`generate_stub_recipe`).
    meta:
        Dict with at minimum: ``source_signature``, ``contract_hash``,
        ``contract_version``, ``created_at``, ``recipe_source``.
    """
    contract_dir = Path(contract_dir)
    contract_dir.mkdir(parents=True, exist_ok=True)

    recipe_path = contract_dir / RECIPE_FILENAME
    meta_path = contract_dir / META_FILENAME
    recipe_tmp = contract_dir / f"{RECIPE_FILENAME}.tmp"
    meta_tmp = contract_dir / f"{META_FILENAME}.tmp"

    try:
        recipe_tmp.write_text(recipe_code, encoding="utf-8")
        meta_tmp.write_text(json.dumps(meta, indent=2), encoding="utf-8")
        # Atomic rename (POSIX guarantees; on Windows this is best-effort)
        os.replace(recipe_tmp, recipe_path)
        os.replace(meta_tmp, meta_path)
    except Exception:
        # Clean up tmp files if anything went wrong
        recipe_tmp.unlink(missing_ok=True)
        meta_tmp.unlink(missing_ok=True)
        raise


def load_cached_recipe(
    contract_dir: Path,
    source_sig: str,
    contract_hash: str,
) -> "types.ModuleType | None":
    """Return the cached recipe module if the cache keys match, else None.

    Cache hit requires **both** ``source_signature`` and ``contract_hash`` in
    ``recipe_meta.json`` to match the provided values.

    Parameters
    ----------
    contract_dir:
        Directory containing ``recipe.py`` and ``recipe_meta.json``.
    source_sig:
        Source signature as returned by :func:`compute_source_signature`.
    contract_hash:
        Contract hash as returned by :func:`compute_contract_hash`.

    Returns
    -------
    types.ModuleType | None
        Loaded Python module with ``preflight`` and ``extract`` attributes,
        or ``None`` on miss.
    """
    contract_dir = Path(contract_dir)
    meta_path = contract_dir / META_FILENAME
    recipe_path = contract_dir / RECIPE_FILENAME

    if not meta_path.exists() or not recipe_path.exists():
        return None

    try:
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None

    if meta.get("source_signature") != source_sig:
        return None
    if meta.get("contract_hash") != contract_hash:
        return None

    # Load the module via importlib
    module_name = f"pegel_recipe_{contract_dir.name}"
    spec = importlib.util.spec_from_file_location(module_name, recipe_path)
    if spec is None or spec.loader is None:
        return None

    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)  # type: ignore[union-attr]
    except Exception:
        return None

    return module
