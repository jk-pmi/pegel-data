"""RunContext — typed carrier for pipeline state across stages.

This dataclass is passed through every stage of the ingestion pipeline.
It holds the project directory, the open DuckDB connection, and any
per-run state (contract name, source file path, accumulated warnings).

No logic lives here — RunContext is a typed state object only.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import duckdb


@dataclass
class RunContext:
    """Typed state carrier for a single pegel pipeline run.

    Attributes:
        pegel_dir: Absolute path to the .pegel/ project directory.
        db_connection: The open DuckDB connection for this run, managed
            externally via ConnectionManager.
        contract_name: Name of the contract being executed (e.g. "sales_report").
        source_path: Path to the source Excel/CSV file being ingested.
        warnings: Accumulated human-readable warnings generated during the run.
            Callers append to this list; the CLI displays them at completion.
        backend: Optional StorageBackend instance for I/O delegation. Typed as
            Optional[object] to avoid importing StorageBackend (prevents circular
            import). At runtime this should be an instance of StorageBackend.
    """

    pegel_dir: Path
    db_connection: duckdb.DuckDBPyConnection
    contract_name: Optional[str] = None
    source_path: Optional[Path] = None
    warnings: list[str] = field(default_factory=list)
    backend: Optional[object] = None
