"""Header row detection heuristic for openpyxl fallback path.

detect_header_row(ws, warnings) -> int
    Scan the first 20 rows of an openpyxl worksheet. Return the 0-indexed row
    number of the first row where:
      - There are >= 2 non-None cells, AND
      - All non-None cell values are strings.

    If no such row is found in the first 20 rows, emit a warning and return 0
    (safe fallback to row 1).
"""

from __future__ import annotations


def detect_header_row(ws, warnings: list[str]) -> int:
    """Return 0-indexed row number of the detected header row.

    Heuristic: first row in the first 20 rows where all non-None cell values
    are strings and there are at least 2 non-None cells.

    Args:
        ws: An openpyxl Worksheet object (active sheet).
        warnings: Mutable list of warning strings. Warnings about the assumed
            header row position are appended in-place.

    Returns:
        0-indexed row number of the detected header row (0 = first row).
        Falls back to 0 with a warning when no suitable row is found.
    """
    for i, row in enumerate(ws.iter_rows(max_row=20)):
        non_none = [cell.value for cell in row if cell.value is not None]
        if len(non_none) >= 2 and all(isinstance(v, str) for v in non_none):
            if i > 0:
                warnings.append(
                    f"Header row assumed to be row {i + 1} (skipped {i} title row(s)). "
                    "Set 'header_row' in contract to override."
                )
            return i

    warnings.append(
        "Could not detect header row in first 20 rows. Defaulting to row 1."
    )
    return 0
