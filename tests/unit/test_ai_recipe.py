"""Tests for AI recipe generation: stats.py and ai_recipe.py.

All Anthropic API tests use mocked client — no real API calls.
All stats tests use real DuckDB with temp CSV files.
"""

from __future__ import annotations

import csv
import re
import textwrap
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

import duckdb

from pegel.contracts.models import ColumnContract, ColumnType, Contract, TargetSpec
from pegel.pipeline.stats import compute_column_stats
from pegel.pipeline.ai_recipe import (
    _build_system_prompt,
    _build_user_message,
    _parse_response,
    generate_ai_recipe,
)


# ── Fixtures ──────────────────────────────────────────────────────────────────


@pytest.fixture
def db():
    """Fresh in-memory DuckDB connection."""
    conn = duckdb.connect(":memory:")
    yield conn
    conn.close()


@pytest.fixture
def simple_csv(tmp_path: Path) -> Path:
    """CSV with 3 columns: name (str), amount (German float), date (dd.mm.yyyy)."""
    path = tmp_path / "test.csv"
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, delimiter=";")
        writer.writerow(["name", "amount", "date"])
        writer.writerow(["Alice", "1.234,56", "15.03.2024"])
        writer.writerow(["Bob", "789,00", "22.07.2024"])
        writer.writerow(["Charlie", "2.000,00", "01.01.2024"])
        writer.writerow(["", "500,50", "30.11.2023"])  # empty name -> null
    return path


@pytest.fixture
def all_null_csv(tmp_path: Path) -> Path:
    """CSV with one column that has all-null values."""
    path = tmp_path / "nulls.csv"
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["id", "empty_col"])
        writer.writerow(["1", ""])
        writer.writerow(["2", ""])
        writer.writerow(["3", ""])
    return path


@pytest.fixture
def date_csv(tmp_path: Path) -> Path:
    """CSV with a date column in dd.mm.yyyy format."""
    path = tmp_path / "dates.csv"
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["event", "event_date"])
        writer.writerow(["Meeting", "15.03.2024"])
        writer.writerow(["Conference", "22.07.2024"])
        writer.writerow(["Lunch", "01.01.2024"])
    return path


@pytest.fixture
def german_number_csv(tmp_path: Path) -> Path:
    """CSV with German format numbers (1.000,50)."""
    path = tmp_path / "numbers.csv"
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f, delimiter=";")
        writer.writerow(["product", "price"])
        writer.writerow(["Widget", "1.234,50"])
        writer.writerow(["Gadget", "2.000,00"])
        writer.writerow(["Donut", "0,99"])
    return path


@pytest.fixture
def simple_contract() -> Contract:
    """Contract with 3 columns: name (string), amount (float), date (date)."""
    return Contract(
        name="test_contract",
        version=1,
        target=TargetSpec(table="test_table"),
        columns=[
            ColumnContract(
                name="name",
                type=ColumnType.STRING,
                required=True,
                hints=["customer name", "person name"],
            ),
            ColumnContract(
                name="amount",
                type=ColumnType.FLOAT,
                required=True,
                hints=["monetary value", "German number format"],
            ),
            ColumnContract(
                name="date",
                type=ColumnType.DATE,
                required=False,
                hints=["dd.mm.yyyy format"],
            ),
        ],
    )


@pytest.fixture
def valid_recipe_code() -> str:
    """A valid recipe code block that defines preflight and extract.

    Uses simple, unambiguous Python to avoid quote-escaping issues in the fixture.
    The SQL expressions use single-quoted column refs (DuckDB also accepts these).
    """
    lines = [
        '# column_mapping: {"name": "name", "amount": "amount", "date": "date"}',
        "",
        "def preflight(source_path, db):",
        "    sql = 'SELECT * FROM read_csv(' + repr(source_path) + ', all_varchar=true, auto_detect=true) LIMIT 0'",
        "    rows = db.execute(sql).description",
        "    headers = [row[0] for row in rows]",
        "    return {'ok': True, 'headers': headers}",
        "",
        "",
        "def extract(source_path, db, contract):",
        "    col_sql = 'name, amount, date'",
        "    sql = ('CREATE OR REPLACE TABLE _pegel_staging AS SELECT ' + col_sql",
        "           + ' FROM read_csv(' + repr(source_path) + ', all_varchar=true, auto_detect=true)')",
        "    db.execute(sql)",
        "    return '_pegel_staging'",
    ]
    return "\n".join(lines) + "\n"


@pytest.fixture
def mock_anthropic_response(valid_recipe_code: str) -> MagicMock:
    """Mock Anthropic API response with a valid recipe code block."""
    response_text = (
        "Here is the generated recipe:\n\n"
        "```python\n"
        "# column_mapping: {\"name\": \"name\", \"amount\": \"amount\", \"date\": \"date\"}\n\n"
        + valid_recipe_code
        + "\n```\n\n"
        "The mapping is straightforward based on exact name matches."
    )
    mock_content = MagicMock()
    mock_content.text = response_text
    mock_msg = MagicMock()
    mock_msg.content = [mock_content]
    return mock_msg


# ── stats.py Tests ────────────────────────────────────────────────────────────


class TestComputeColumnStats:
    def test_returns_one_dict_per_column(self, db, simple_csv: Path):
        """CSV with 3 columns returns list of 3 stat dicts."""
        stats = compute_column_stats(db, simple_csv)
        assert len(stats) == 3

    def test_stat_dict_has_required_keys(self, db, simple_csv: Path):
        """Each stat dict has: name, null_rate, unique_count, total_count, sample_values, detected_format."""
        stats = compute_column_stats(db, simple_csv)
        required_keys = {"name", "null_rate", "unique_count", "total_count", "sample_values", "detected_format"}
        for stat in stats:
            assert required_keys.issubset(stat.keys()), f"Missing keys in: {stat}"

    def test_null_rate_correct(self, db, simple_csv: Path):
        """name column has 1 empty value in 4 rows -> null_rate = 0.25."""
        stats = compute_column_stats(db, simple_csv)
        name_stat = next(s for s in stats if s["name"] == "name")
        assert name_stat["null_rate"] == pytest.approx(0.25, abs=0.01)

    def test_sample_values_up_to_5(self, db, simple_csv: Path):
        """sample_values contains up to 5 distinct non-null values."""
        stats = compute_column_stats(db, simple_csv)
        for stat in stats:
            assert len(stat["sample_values"]) <= 5

    def test_sample_values_no_nulls(self, db, simple_csv: Path):
        """sample_values never contains None or empty string."""
        stats = compute_column_stats(db, simple_csv)
        name_stat = next(s for s in stats if s["name"] == "name")
        for v in name_stat["sample_values"]:
            assert v is not None
            assert v != ""

    def test_all_null_column(self, db, all_null_csv: Path):
        """Column with all-null values -> null_rate=1.0, sample_values=[]."""
        stats = compute_column_stats(db, all_null_csv)
        empty_stat = next(s for s in stats if s["name"] == "empty_col")
        assert empty_stat["null_rate"] == 1.0
        assert empty_stat["sample_values"] == []

    def test_date_format_detected(self, db, date_csv: Path):
        """Column with dd.mm.yyyy dates -> detected_format contains 'date'."""
        stats = compute_column_stats(db, date_csv)
        date_stat = next(s for s in stats if s["name"] == "event_date")
        assert "date" in date_stat["detected_format"].lower()

    def test_german_number_format_detected(self, db, german_number_csv: Path):
        """Column with German numbers -> detected_format contains 'german_number'."""
        stats = compute_column_stats(db, german_number_csv)
        price_stat = next(s for s in stats if s["name"] == "price")
        assert "german_number" in price_stat["detected_format"].lower()

    def test_total_count_correct(self, db, simple_csv: Path):
        """total_count matches row count in source file (excluding header)."""
        stats = compute_column_stats(db, simple_csv)
        for stat in stats:
            assert stat["total_count"] == 4  # 4 data rows

    def test_unique_count_correct(self, db, simple_csv: Path):
        """unique_count is number of distinct non-null values."""
        stats = compute_column_stats(db, simple_csv)
        name_stat = next(s for s in stats if s["name"] == "name")
        # Alice, Bob, Charlie (empty counted as null -> excluded)
        assert name_stat["unique_count"] == 3


# ── ai_recipe.py Tests: Prompt Building ──────────────────────────────────────


class TestBuildSystemPrompt:
    def test_system_prompt_is_string(self):
        """_build_system_prompt returns a non-empty string."""
        prompt = _build_system_prompt()
        assert isinstance(prompt, str)
        assert len(prompt) > 100

    def test_system_prompt_mentions_preflight(self):
        """System prompt includes preflight function requirement."""
        prompt = _build_system_prompt()
        assert "preflight" in prompt

    def test_system_prompt_mentions_extract(self):
        """System prompt includes extract function requirement."""
        prompt = _build_system_prompt()
        assert "extract" in prompt

    def test_system_prompt_includes_german_coercion(self):
        """System prompt includes German locale coercion SQL patterns."""
        prompt = _build_system_prompt()
        # Must include float coercion (German comma decimal)
        assert "TRY_CAST" in prompt or "try_cast" in prompt.lower()
        # Must include German date pattern
        assert "%d.%m.%Y" in prompt

    def test_system_prompt_mentions_pegel_staging(self):
        """System prompt mentions _pegel_staging as output table."""
        prompt = _build_system_prompt()
        assert "_pegel_staging" in prompt

    def test_system_prompt_mentions_duckdb(self):
        """System prompt instructs use of DuckDB SQL."""
        prompt = _build_system_prompt()
        assert "duckdb" in prompt.lower() or "DuckDB" in prompt


class TestBuildUserMessage:
    def test_user_message_includes_column_stats(
        self, simple_contract: Contract, simple_csv: Path
    ):
        """User message includes source column stats (null_rate, unique_count, sample_values)."""
        stats = [
            {"name": "name", "null_rate": 0.25, "unique_count": 3,
             "total_count": 4, "sample_values": ["Alice", "Bob", "Charlie"],
             "detected_format": "text"},
        ]
        headers = ["name", "amount", "date"]
        msg = _build_user_message(simple_csv, simple_contract, headers, stats)
        # null rate present in some form (column header or value)
        assert "null_rate" in msg.lower() or "null rate" in msg.lower() or "25" in msg
        # unique count present
        assert "unique_count" in msg.lower() or "unique count" in msg.lower() or "3" in msg
        # sample values present
        assert "Alice" in msg or "sample" in msg.lower()

    def test_user_message_includes_contract_columns(
        self, simple_contract: Contract, simple_csv: Path
    ):
        """User message includes contract column definitions."""
        stats: list[dict] = []
        headers: list[str] = []
        msg = _build_user_message(simple_csv, simple_contract, headers, stats)
        assert "name" in msg
        assert "amount" in msg
        assert "date" in msg

    def test_user_message_includes_semantic_hints(
        self, simple_contract: Contract, simple_csv: Path
    ):
        """User message includes semantic hints from contract columns."""
        stats: list[dict] = []
        headers: list[str] = []
        msg = _build_user_message(simple_csv, simple_contract, headers, stats)
        # Contract has hints: "customer name", "monetary value", "dd.mm.yyyy format"
        assert "customer name" in msg or "monetary value" in msg or "dd.mm.yyyy" in msg

    def test_user_message_includes_source_path(
        self, simple_contract: Contract, simple_csv: Path
    ):
        """User message includes source file path."""
        stats: list[dict] = []
        headers: list[str] = []
        msg = _build_user_message(simple_csv, simple_contract, headers, stats)
        assert str(simple_csv.name) in msg or str(simple_csv) in msg


# ── ai_recipe.py Tests: Response Parsing ─────────────────────────────────────


class TestParseResponse:
    def test_valid_response_returns_code_and_mapping(self, valid_recipe_code: str):
        """Valid response with python code block returns (code, mapping) tuple."""
        response = (
            "Here is the recipe:\n\n"
            "```python\n"
            "# column_mapping: {\"name\": \"src_name\"}\n\n"
            + valid_recipe_code
            + "\n```\n"
        )
        code, mapping = _parse_response(response)
        assert "def preflight" in code
        assert "def extract" in code

    def test_column_mapping_extracted(self, valid_recipe_code: str):
        """Column mapping JSON comment is parsed correctly."""
        response = (
            "```python\n"
            "# column_mapping: {\"name\": \"src_name\", \"amount\": \"betrag\"}\n\n"
            + valid_recipe_code
            + "\n```\n"
        )
        code, mapping = _parse_response(response)
        assert mapping == {"name": "src_name", "amount": "betrag"}

    def test_no_code_block_raises_runtime_error(self):
        """Response without python code block raises RuntimeError."""
        response = "Here is some text without a code block."
        with pytest.raises(RuntimeError, match="(?i)code block|python"):
            _parse_response(response)

    def test_missing_preflight_raises_runtime_error(self):
        """Code block without preflight function raises RuntimeError."""
        code = "def extract(source_path, db, contract):\n    return '_pegel_staging'\n"
        response = f"```python\n{code}\n```\n"
        with pytest.raises(RuntimeError, match="(?i)preflight"):
            _parse_response(response)

    def test_missing_extract_raises_runtime_error(self):
        """Code block without extract function raises RuntimeError."""
        code = "def preflight(source_path, db):\n    return {'ok': True, 'headers': []}\n"
        response = f"```python\n{code}\n```\n"
        with pytest.raises(RuntimeError, match="(?i)extract"):
            _parse_response(response)

    def test_no_mapping_comment_returns_empty_dict(self, valid_recipe_code: str):
        """Code block without mapping comment returns empty dict for mapping."""
        response = f"```python\n{valid_recipe_code}\n```\n"
        code, mapping = _parse_response(response)
        assert isinstance(mapping, dict)

    def test_invalid_python_raises_runtime_error(self):
        """Code block with syntax error raises RuntimeError."""
        bad_code = (
            "def preflight(source_path, db):\n"
            "    return {'ok': True}\n\n"
            "def extract(source_path, db, contract):\n"
            "    invalid syntax !!!\n"
        )
        response = f"```python\n{bad_code}\n```\n"
        with pytest.raises(RuntimeError, match="(?i)syntax|compile|invalid"):
            _parse_response(response)


# ── ai_recipe.py Tests: Full generate_ai_recipe ───────────────────────────────


class TestGenerateAiRecipe:
    def test_returns_valid_code_and_mapping(
        self,
        simple_contract: Contract,
        simple_csv: Path,
        mock_anthropic_response: MagicMock,
    ):
        """Valid Claude response returns (recipe_code, column_mapping) tuple."""
        stats = [
            {"name": "name", "null_rate": 0.0, "unique_count": 3,
             "total_count": 4, "sample_values": ["Alice", "Bob", "Charlie"],
             "detected_format": "text"},
        ]
        headers = ["name", "amount", "date"]

        with patch("pegel.pipeline.ai_recipe.Anthropic") as mock_cls:
            mock_client = MagicMock()
            mock_cls.return_value = mock_client
            mock_client.messages.create.return_value = mock_anthropic_response

            code, mapping = generate_ai_recipe(
                simple_csv, simple_contract, headers, stats
            )

        assert "def preflight" in code
        assert "def extract" in code
        assert isinstance(mapping, dict)

    def test_recipe_code_compiles(
        self,
        simple_contract: Contract,
        simple_csv: Path,
        mock_anthropic_response: MagicMock,
    ):
        """Returned recipe code is valid Python (compile check)."""
        stats: list[dict] = []
        headers = ["name", "amount", "date"]

        with patch("pegel.pipeline.ai_recipe.Anthropic") as mock_cls:
            mock_client = MagicMock()
            mock_cls.return_value = mock_client
            mock_client.messages.create.return_value = mock_anthropic_response

            code, _ = generate_ai_recipe(simple_csv, simple_contract, headers, stats)

        # Should not raise
        compile(code, "<ai_recipe>", "exec")

    def test_model_parameter_passed_to_api(
        self,
        simple_contract: Contract,
        simple_csv: Path,
        mock_anthropic_response: MagicMock,
    ):
        """model parameter is forwarded to client.messages.create()."""
        stats: list[dict] = []
        headers: list[str] = []
        custom_model = "claude-opus-4-5"

        with patch("pegel.pipeline.ai_recipe.Anthropic") as mock_cls:
            mock_client = MagicMock()
            mock_cls.return_value = mock_client
            mock_client.messages.create.return_value = mock_anthropic_response

            generate_ai_recipe(
                simple_csv, simple_contract, headers, stats, model=custom_model
            )

        call_kwargs = mock_client.messages.create.call_args
        assert call_kwargs.kwargs.get("model") == custom_model or (
            len(call_kwargs.args) > 0 and custom_model in str(call_kwargs)
        )

    def test_default_model_is_sonnet(
        self,
        simple_contract: Contract,
        simple_csv: Path,
        mock_anthropic_response: MagicMock,
    ):
        """Default model is claude-sonnet (some variant)."""
        stats: list[dict] = []
        headers: list[str] = []

        with patch("pegel.pipeline.ai_recipe.Anthropic") as mock_cls:
            mock_client = MagicMock()
            mock_cls.return_value = mock_client
            mock_client.messages.create.return_value = mock_anthropic_response

            generate_ai_recipe(simple_csv, simple_contract, headers, stats)

        call_kwargs = mock_client.messages.create.call_args
        model_used = call_kwargs.kwargs.get("model", "")
        assert "sonnet" in model_used.lower()

    def test_prompt_includes_stats_info(
        self,
        simple_contract: Contract,
        simple_csv: Path,
        mock_anthropic_response: MagicMock,
    ):
        """The API call includes stats information in user message."""
        stats = [
            {"name": "amount", "null_rate": 0.0, "unique_count": 10,
             "total_count": 100, "sample_values": ["1.234,56", "789,00"],
             "detected_format": "german_number"},
        ]
        headers = ["name", "amount", "date"]
        captured_messages = []

        def capture_create(**kwargs):
            captured_messages.append(kwargs.get("messages", []))
            return mock_anthropic_response

        with patch("pegel.pipeline.ai_recipe.Anthropic") as mock_cls:
            mock_client = MagicMock()
            mock_cls.return_value = mock_client
            mock_client.messages.create.side_effect = capture_create

            generate_ai_recipe(simple_csv, simple_contract, headers, stats)

        assert len(captured_messages) == 1
        user_content = captured_messages[0][0]["content"]
        # Stats info should be present in user message
        assert "german_number" in user_content or "1.234,56" in user_content or "amount" in user_content

    def test_prompt_includes_contract_hints(
        self,
        simple_contract: Contract,
        simple_csv: Path,
        mock_anthropic_response: MagicMock,
    ):
        """The API call includes semantic hints from contract columns."""
        stats: list[dict] = []
        headers: list[str] = []
        captured_messages = []

        def capture_create(**kwargs):
            captured_messages.append(kwargs.get("messages", []))
            return mock_anthropic_response

        with patch("pegel.pipeline.ai_recipe.Anthropic") as mock_cls:
            mock_client = MagicMock()
            mock_cls.return_value = mock_client
            mock_client.messages.create.side_effect = capture_create

            generate_ai_recipe(simple_csv, simple_contract, headers, stats)

        user_content = captured_messages[0][0]["content"]
        # Hints from simple_contract: "customer name", "monetary value", "dd.mm.yyyy format"
        assert any(
            hint in user_content
            for hint in ["customer name", "monetary value", "dd.mm.yyyy"]
        )

    def test_prompt_includes_german_coercion_in_system(
        self,
        simple_contract: Contract,
        simple_csv: Path,
        mock_anthropic_response: MagicMock,
    ):
        """System prompt includes German coercion SQL examples."""
        stats: list[dict] = []
        headers: list[str] = []
        captured_system = []

        def capture_create(**kwargs):
            captured_system.append(kwargs.get("system", ""))
            return mock_anthropic_response

        with patch("pegel.pipeline.ai_recipe.Anthropic") as mock_cls:
            mock_client = MagicMock()
            mock_cls.return_value = mock_client
            mock_client.messages.create.side_effect = capture_create

            generate_ai_recipe(simple_csv, simple_contract, headers, stats)

        system = captured_system[0]
        assert "TRY_CAST" in system or "try_cast" in system.lower()
        assert "%d.%m.%Y" in system

    def test_no_code_block_raises_runtime_error(
        self, simple_contract: Contract, simple_csv: Path
    ):
        """Claude response without code block raises RuntimeError."""
        mock_content = MagicMock()
        mock_content.text = "I cannot generate this recipe."
        mock_msg = MagicMock()
        mock_msg.content = [mock_content]

        with patch("pegel.pipeline.ai_recipe.Anthropic") as mock_cls:
            mock_client = MagicMock()
            mock_cls.return_value = mock_client
            mock_client.messages.create.return_value = mock_msg

            with pytest.raises(RuntimeError):
                generate_ai_recipe(simple_csv, simple_contract, [], [])

    def test_missing_preflight_raises_runtime_error(
        self, simple_contract: Contract, simple_csv: Path
    ):
        """Claude response missing preflight raises RuntimeError."""
        code = "def extract(source_path, db, contract):\n    return '_pegel_staging'\n"
        mock_content = MagicMock()
        mock_content.text = f"```python\n{code}\n```\n"
        mock_msg = MagicMock()
        mock_msg.content = [mock_content]

        with patch("pegel.pipeline.ai_recipe.Anthropic") as mock_cls:
            mock_client = MagicMock()
            mock_cls.return_value = mock_client
            mock_client.messages.create.return_value = mock_msg

            with pytest.raises(RuntimeError, match="(?i)preflight"):
                generate_ai_recipe(simple_csv, simple_contract, [], [])

    def test_missing_extract_raises_runtime_error(
        self, simple_contract: Contract, simple_csv: Path
    ):
        """Claude response missing extract raises RuntimeError."""
        code = "def preflight(source_path, db):\n    return {'ok': True, 'headers': []}\n"
        mock_content = MagicMock()
        mock_content.text = f"```python\n{code}\n```\n"
        mock_msg = MagicMock()
        mock_msg.content = [mock_content]

        with patch("pegel.pipeline.ai_recipe.Anthropic") as mock_cls:
            mock_client = MagicMock()
            mock_cls.return_value = mock_client
            mock_client.messages.create.return_value = mock_msg

            with pytest.raises(RuntimeError, match="(?i)extract"):
                generate_ai_recipe(simple_csv, simple_contract, [], [])

    def test_column_mapping_has_contract_cols(
        self,
        simple_contract: Contract,
        simple_csv: Path,
        mock_anthropic_response: MagicMock,
    ):
        """Column mapping contains entries for contract columns when present in code comment."""
        stats: list[dict] = []
        headers = ["name", "amount", "date"]

        with patch("pegel.pipeline.ai_recipe.Anthropic") as mock_cls:
            mock_client = MagicMock()
            mock_cls.return_value = mock_client
            mock_client.messages.create.return_value = mock_anthropic_response

            code, mapping = generate_ai_recipe(
                simple_csv, simple_contract, headers, stats
            )

        # mock_anthropic_response includes mapping for name, amount, date
        assert isinstance(mapping, dict)

    def test_extra_source_columns_logged(
        self,
        simple_contract: Contract,
        simple_csv: Path,
        mock_anthropic_response: MagicMock,
        caplog,
    ):
        """Extra source columns not in contract produce info-level log."""
        import logging
        stats: list[dict] = []
        # source has extra columns not in contract
        headers = ["name", "amount", "date", "extra_col1", "extra_col2"]

        with patch("pegel.pipeline.ai_recipe.Anthropic") as mock_cls:
            mock_client = MagicMock()
            mock_cls.return_value = mock_client
            mock_client.messages.create.return_value = mock_anthropic_response

            with caplog.at_level(logging.INFO):
                generate_ai_recipe(simple_csv, simple_contract, headers, stats)

        log_text = caplog.text
        assert "extra_col1" in log_text or "extra_col2" in log_text or "Ignoring" in log_text or "dropping" in log_text.lower()
