"""Tests for recipe engine: signatures, hash, cache, stub generation."""

import json
from pathlib import Path

import pytest


# ── compute_source_signature tests ───────────────────────────────────────────

def test_source_signature_deterministic():
    """Same inputs always produce the same signature."""
    from pegel.pipeline.recipe import compute_source_signature
    sig1 = compute_source_signature(["Col_A", "Col_B"], 150)
    sig2 = compute_source_signature(["Col_A", "Col_B"], 150)
    assert sig1 == sig2


def test_source_signature_order_independent():
    """Column order does not affect the signature."""
    from pegel.pipeline.recipe import compute_source_signature
    sig1 = compute_source_signature(["Col_B", "Col_A"], 150)
    sig2 = compute_source_signature(["Col_A", "Col_B"], 150)
    assert sig1 == sig2


def test_source_signature_same_bucket():
    """150 and 199 are in the same row bucket (100-199)."""
    from pegel.pipeline.recipe import compute_source_signature
    sig1 = compute_source_signature(["A", "B"], 150)
    sig2 = compute_source_signature(["A", "B"], 199)
    assert sig1 == sig2


def test_source_signature_different_bucket():
    """150 and 200 are in different row buckets."""
    from pegel.pipeline.recipe import compute_source_signature
    sig1 = compute_source_signature(["A", "B"], 150)
    sig2 = compute_source_signature(["A", "B"], 200)
    assert sig1 != sig2


def test_source_signature_header_sensitive():
    """Different column names produce different signatures."""
    from pegel.pipeline.recipe import compute_source_signature
    sig1 = compute_source_signature(["A", "B"], 100)
    sig2 = compute_source_signature(["A", "C"], 100)
    assert sig1 != sig2


def test_source_signature_returns_hex_string():
    """Signature is a hex string of 16 characters."""
    from pegel.pipeline.recipe import compute_source_signature
    sig = compute_source_signature(["X"], 50)
    assert isinstance(sig, str)
    assert len(sig) == 16
    assert all(c in "0123456789abcdef" for c in sig)


# ── compute_contract_hash tests ───────────────────────────────────────────────

def test_contract_hash_deterministic(sample_contract):
    """Same contract always produces the same hash."""
    from pegel.pipeline.recipe import compute_contract_hash
    h1 = compute_contract_hash(sample_contract)
    h2 = compute_contract_hash(sample_contract)
    assert h1 == h2


def test_contract_hash_column_sensitive(sample_contract_dict):
    """Different column structures produce different hashes."""
    from pegel.contracts.models import Contract
    from pegel.pipeline.recipe import compute_contract_hash

    c1 = Contract.model_validate(sample_contract_dict)

    modified = dict(sample_contract_dict)
    modified["columns"] = [
        {"name": "region", "type": "string"},
        {"name": "revenue_eur", "type": "int"},  # changed type
        {"name": "report_date", "type": "date"},
        {"name": "sales_rep", "type": "string"},
    ]
    c2 = Contract.model_validate(modified)

    assert compute_contract_hash(c1) != compute_contract_hash(c2)


def test_contract_hash_name_sensitive(sample_contract_dict):
    """Changing a column name changes the hash."""
    from pegel.contracts.models import Contract
    from pegel.pipeline.recipe import compute_contract_hash

    c1 = Contract.model_validate(sample_contract_dict)

    modified = dict(sample_contract_dict)
    modified["columns"] = [
        {"name": "region", "type": "string"},
        {"name": "umsatz_eur", "type": "float"},  # different name
        {"name": "report_date", "type": "date"},
        {"name": "sales_rep", "type": "string"},
    ]
    c2 = Contract.model_validate(modified)

    assert compute_contract_hash(c1) != compute_contract_hash(c2)


def test_contract_hash_returns_hex_string(sample_contract):
    """Contract hash is a hex string of 12 characters."""
    from pegel.pipeline.recipe import compute_contract_hash
    h = compute_contract_hash(sample_contract)
    assert isinstance(h, str)
    assert len(h) == 12
    assert all(c in "0123456789abcdef" for c in h)


# ── generate_stub_recipe tests ────────────────────────────────────────────────

def test_stub_recipe_is_valid_python(sample_contract):
    """Generated stub recipe compiles without errors."""
    from pegel.pipeline.recipe import generate_stub_recipe
    code = generate_stub_recipe(sample_contract)
    assert isinstance(code, str)
    # compile() raises SyntaxError if invalid
    compile(code, "<stub>", "exec")


def test_stub_recipe_has_preflight_and_extract(sample_contract):
    """Generated code defines both preflight and extract functions."""
    from pegel.pipeline.recipe import generate_stub_recipe
    code = generate_stub_recipe(sample_contract)
    assert "def preflight(" in code
    assert "def extract(" in code


def test_stub_recipe_is_self_contained(sample_contract):
    """Generated code must NOT import from pegel (must be self-contained)."""
    from pegel.pipeline.recipe import generate_stub_recipe
    code = generate_stub_recipe(sample_contract)
    assert "from pegel" not in code
    assert "import pegel" not in code


def test_stub_recipe_references_contract_columns(sample_contract):
    """Generated code references the contract's column names."""
    from pegel.pipeline.recipe import generate_stub_recipe
    code = generate_stub_recipe(sample_contract)
    for col in sample_contract.columns:
        assert col.name in code


# ── save_recipe tests ─────────────────────────────────────────────────────────

def test_save_recipe_creates_files(tmp_path, sample_contract):
    """save_recipe creates recipe.py and recipe_meta.json."""
    from pegel.pipeline.recipe import generate_stub_recipe, save_recipe
    code = generate_stub_recipe(sample_contract)
    meta = {
        "source_signature": "abc123",
        "contract_hash": "def456",
        "contract_version": sample_contract.version,
        "created_at": "2026-02-28T00:00:00Z",
        "recipe_source": "stub",
    }
    save_recipe(tmp_path, code, meta)
    assert (tmp_path / "recipe.py").exists()
    assert (tmp_path / "recipe_meta.json").exists()


def test_save_recipe_no_tmp_file_remains(tmp_path, sample_contract):
    """After save_recipe, no .tmp files remain in the directory."""
    from pegel.pipeline.recipe import generate_stub_recipe, save_recipe
    code = generate_stub_recipe(sample_contract)
    meta = {
        "source_signature": "abc123",
        "contract_hash": "def456",
        "contract_version": 1,
        "created_at": "2026-02-28T00:00:00Z",
        "recipe_source": "stub",
    }
    save_recipe(tmp_path, code, meta)
    assert not list(tmp_path.glob("*.tmp"))


def test_save_recipe_meta_content(tmp_path, sample_contract):
    """recipe_meta.json contains the expected keys."""
    from pegel.pipeline.recipe import generate_stub_recipe, save_recipe
    code = generate_stub_recipe(sample_contract)
    meta = {
        "source_signature": "sig001",
        "contract_hash": "hash001",
        "contract_version": 1,
        "created_at": "2026-02-28T00:00:00Z",
        "recipe_source": "stub",
    }
    save_recipe(tmp_path, code, meta)
    loaded = json.loads((tmp_path / "recipe_meta.json").read_text())
    assert loaded["source_signature"] == "sig001"
    assert loaded["contract_hash"] == "hash001"
    assert loaded["recipe_source"] == "stub"


# ── load_cached_recipe tests ──────────────────────────────────────────────────

def test_load_cached_recipe_empty_dir_returns_none(tmp_path):
    """Returns None when no cache exists."""
    from pegel.pipeline.recipe import load_cached_recipe
    result = load_cached_recipe(tmp_path, "sig", "hash")
    assert result is None


def test_load_cached_recipe_wrong_sig_returns_none(tmp_path, sample_contract):
    """Returns None when source_signature does not match."""
    from pegel.pipeline.recipe import generate_stub_recipe, load_cached_recipe, save_recipe
    code = generate_stub_recipe(sample_contract)
    meta = {
        "source_signature": "correct_sig",
        "contract_hash": "correct_hash",
        "contract_version": 1,
        "created_at": "2026-02-28T00:00:00Z",
        "recipe_source": "stub",
    }
    save_recipe(tmp_path, code, meta)
    result = load_cached_recipe(tmp_path, "wrong_sig", "correct_hash")
    assert result is None


def test_load_cached_recipe_wrong_hash_returns_none(tmp_path, sample_contract):
    """Returns None when contract_hash does not match."""
    from pegel.pipeline.recipe import generate_stub_recipe, load_cached_recipe, save_recipe
    code = generate_stub_recipe(sample_contract)
    meta = {
        "source_signature": "correct_sig",
        "contract_hash": "correct_hash",
        "contract_version": 1,
        "created_at": "2026-02-28T00:00:00Z",
        "recipe_source": "stub",
    }
    save_recipe(tmp_path, code, meta)
    result = load_cached_recipe(tmp_path, "correct_sig", "wrong_hash")
    assert result is None


def test_load_cached_recipe_returns_module_on_hit(tmp_path, sample_contract):
    """Returns a module with preflight and extract on cache hit."""
    from pegel.pipeline.recipe import generate_stub_recipe, load_cached_recipe, save_recipe
    code = generate_stub_recipe(sample_contract)
    meta = {
        "source_signature": "sig_ok",
        "contract_hash": "hash_ok",
        "contract_version": 1,
        "created_at": "2026-02-28T00:00:00Z",
        "recipe_source": "stub",
    }
    save_recipe(tmp_path, code, meta)
    mod = load_cached_recipe(tmp_path, "sig_ok", "hash_ok")
    assert mod is not None
    assert hasattr(mod, "preflight")
    assert hasattr(mod, "extract")
    assert callable(mod.preflight)
    assert callable(mod.extract)


# ── Full round-trip integration test ─────────────────────────────────────────

def _make_german_csv(path: Path) -> None:
    """Write a small German-formatted CSV for integration tests.

    Uses semicolon as delimiter (German standard) because the comma is used as
    the decimal separator in numeric values.
    """
    path.write_text(
        "region;revenue_eur;report_date;sales_rep\n"
        "Nord;1.000,50;15.03.2024;Hans\n"
        "Sued;2.500,75;01.06.2024;\n",
        encoding="utf-8",
    )


def test_full_round_trip(tmp_path, sample_contract, in_memory_db):
    """generate -> save -> load -> preflight -> extract creates correct staging table."""
    import duckdb
    from pegel.pipeline.recipe import (
        compute_contract_hash,
        compute_source_signature,
        generate_stub_recipe,
        load_cached_recipe,
        save_recipe,
    )

    csv_path = tmp_path / "data.csv"
    _make_german_csv(csv_path)

    # Compute keys
    headers = ["region", "revenue_eur", "report_date", "sales_rep"]
    source_sig = compute_source_signature(headers, 2)
    contract_hash = compute_contract_hash(sample_contract)

    # Generate and save
    code = generate_stub_recipe(sample_contract)
    meta = {
        "source_signature": source_sig,
        "contract_hash": contract_hash,
        "contract_version": sample_contract.version,
        "created_at": "2026-02-28T00:00:00Z",
        "recipe_source": "stub",
    }
    save_recipe(tmp_path, code, meta)

    # Load from cache
    mod = load_cached_recipe(tmp_path, source_sig, contract_hash)
    assert mod is not None

    # preflight
    result = mod.preflight(str(csv_path), in_memory_db)
    assert result["ok"] is True
    assert "headers" in result

    # extract
    staging_name = mod.extract(str(csv_path), in_memory_db, sample_contract)
    assert staging_name == "_pegel_staging"

    # Verify _pegel_staging exists and has expected columns
    cols_result = in_memory_db.execute(
        "SELECT column_name FROM information_schema.columns "
        "WHERE table_name = '_pegel_staging' ORDER BY column_name"
    ).fetchall()
    col_names = {r[0] for r in cols_result}
    expected = {c.name for c in sample_contract.columns}
    assert expected == col_names


def test_staging_table_coerced_values(tmp_path, sample_contract, in_memory_db):
    """_pegel_staging contains correctly coerced values."""
    from datetime import date
    from pegel.pipeline.recipe import (
        compute_contract_hash,
        compute_source_signature,
        generate_stub_recipe,
        load_cached_recipe,
        save_recipe,
    )

    csv_path = tmp_path / "data.csv"
    _make_german_csv(csv_path)

    headers = ["region", "revenue_eur", "report_date", "sales_rep"]
    source_sig = compute_source_signature(headers, 2)
    contract_hash = compute_contract_hash(sample_contract)

    code = generate_stub_recipe(sample_contract)
    meta = {
        "source_signature": source_sig,
        "contract_hash": contract_hash,
        "contract_version": sample_contract.version,
        "created_at": "2026-02-28T00:00:00Z",
        "recipe_source": "stub",
    }
    save_recipe(tmp_path, code, meta)

    mod = load_cached_recipe(tmp_path, source_sig, contract_hash)
    mod.preflight(str(csv_path), in_memory_db)
    mod.extract(str(csv_path), in_memory_db, sample_contract)

    rows = in_memory_db.execute(
        "SELECT region, revenue_eur, report_date, sales_rep FROM _pegel_staging ORDER BY region"
    ).fetchall()

    # Nord row: revenue_eur='1.000,50' -> 1000.5, report_date='15.03.2024' -> 2024-03-15
    nord_row = next(r for r in rows if r[0] == "Nord")
    assert nord_row[1] == pytest.approx(1000.5)
    assert nord_row[2] == date(2024, 3, 15)
    assert nord_row[3] == "Hans"

    # Sued row: revenue_eur='2.500,75' -> 2500.75, sales_rep -> None
    sued_row = next(r for r in rows if r[0] == "Sued")
    assert sued_row[1] == pytest.approx(2500.75)
    assert sued_row[2] == date(2024, 6, 1)
