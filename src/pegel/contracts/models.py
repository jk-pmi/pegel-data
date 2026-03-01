"""Contract Pydantic models for pegel.

These models map exactly to the TDD Section 6 YAML schema.
Column names are normalized to lowercase on load.
"""

from __future__ import annotations

from enum import Enum
from typing import Optional

from pydantic import BaseModel, field_validator, model_validator


class ColumnType(str, Enum):
    STRING = "string"
    INTEGER = "int"
    FLOAT = "float"
    DATE = "date"
    BOOLEAN = "boolean"
    ENUM = "enum"


class ConstraintSpec(BaseModel):
    """Optional sub-object for advanced validation config (Phase 4+)."""

    min: Optional[float] = None
    max: Optional[float] = None
    regex: Optional[str] = None
    enum: Optional[list[str]] = None
    unique: bool = False
    fingerprint: str = "warn"  # strict | warn | off


class ColumnContract(BaseModel):
    """Definition of a single column in a contract."""

    name: str
    type: ColumnType
    required: bool = True
    description: Optional[str] = None
    hints: list[str] = []
    # Shorthand constraint fields (top-level on column for brevity)
    enum: Optional[list[str]] = None
    min: Optional[float] = None
    max: Optional[float] = None
    unique: bool = False
    regex: Optional[str] = None
    # Advanced validation sub-object (Phase 4 concerns, optional now)
    validation: Optional[ConstraintSpec] = None
    # Fingerprint mode for drift detection (Phase 4)
    fingerprint: str = "warn"  # strict | warn | off

    @field_validator("fingerprint")
    @classmethod
    def fingerprint_is_valid(cls, v: str) -> str:
        valid = {"strict", "warn", "off"}
        if v not in valid:
            raise ValueError(
                f"fingerprint must be one of {sorted(valid)!r}, got '{v}'"
            )
        return v

    @field_validator("name")
    @classmethod
    def name_is_identifier(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Column name must not be empty")
        if not v[0].isalpha():
            raise ValueError(
                f"Column name '{v}' must start with a letter and contain only letters, digits, underscores"
            )
        if not all(c.isalnum() or c == "_" for c in v):
            raise ValueError(
                f"Column name '{v}' must start with a letter and contain only letters, digits, underscores"
            )
        return v.lower()

    @model_validator(mode="after")
    def enum_type_requires_values(self) -> "ColumnContract":
        """If the column type is enum, an enum list must be provided."""
        if self.type == ColumnType.ENUM and not self.enum:
            raise ValueError(
                f"Column '{self.name}': type 'enum' requires a non-empty 'enum' list"
            )
        return self


class TargetSpec(BaseModel):
    """Output target configuration."""

    table: str
    mode: str = "append"  # append | replace
    connection: str = "local"
    warehouse: str = "duckdb"
    # Optional target database override (Phase 4): md:... for MotherDuck or custom path
    database: Optional[str] = None


class Contract(BaseModel):
    """Top-level contract definition."""

    name: str
    version: int = 1
    description: Optional[str] = None
    target: TargetSpec
    columns: list[ColumnContract]

    @model_validator(mode="after")
    def no_duplicate_columns(self) -> "Contract":
        """Reject contracts with duplicate column names."""
        names = [c.name for c in self.columns]
        seen: set[str] = set()
        dupes: set[str] = set()
        for n in names:
            if n in seen:
                dupes.add(n)
            seen.add(n)
        if dupes:
            raise ValueError(f"Duplicate column names: {sorted(dupes)}")
        return self
