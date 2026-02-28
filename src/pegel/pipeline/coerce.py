"""German locale coercion SQL expression builders for DuckDB.

Provides a single public function that translates a ColumnType value to a
DuckDB SQL expression string which coerces a VARCHAR column into the target
type using German locale conventions (comma decimal separator, period thousand
separator, %d.%m.%Y date format).
"""

from __future__ import annotations


def coerce_expression(column_name: str, column_type: str) -> str:
    """Return a DuckDB SQL expression that coerces *column_name* to *column_type*.

    The column name is safely double-quoted in the output; embedded double-quotes
    in the name are escaped as two consecutive double-quotes (SQL standard).

    Parameters
    ----------
    column_name:
        Raw column name as it appears in the source table.
    column_type:
        A :class:`~pegel.contracts.models.ColumnType` value string:
        ``"string"``, ``"int"``, ``"float"``, ``"date"``, ``"boolean"``, or ``"enum"``.

    Returns
    -------
    str
        A DuckDB SQL expression (no trailing semicolon).
    """
    # Escape embedded double-quotes per SQL standard
    safe_name = column_name.replace('"', '""')
    quoted = f'"{safe_name}"'

    if column_type == "float":
        # Remove German thousand separator (.), replace decimal comma with dot, cast to DOUBLE
        return (
            f"TRY_CAST(regexp_replace(regexp_replace({quoted}, '[.]', '', 'g'), ',', '.') AS DOUBLE)"
        )

    if column_type == "int":
        # Remove German thousand separator (.), cast to BIGINT
        return f"TRY_CAST(regexp_replace({quoted}, '[.]', '', 'g') AS BIGINT)"

    if column_type == "date":
        # Parse German date format dd.mm.yyyy
        return f"try_strptime({quoted}, '%d.%m.%Y')::DATE"

    if column_type == "boolean":
        # Case-insensitive match of all 8 boolean variants (German + English + numeric)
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

    # "string" and "enum" — identity passthrough, column already in correct form
    return quoted
