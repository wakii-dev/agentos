"""Spreadsheet cell safety shared by every tabular writer (OWASP CSV Injection / DDE).

ONE neutralizer for every export that lands in a spreadsheet: the delivery renderers
(``report_delivery.renderers``), the materialized-artifact streamer
(``perf.artifact_streamer``) and the API exports (``routes_kb_unanswered``,
``routes_feedback_export``) through :func:`safe_text`. Report data comes from UNTRUSTED documents/URLs; a value
being "verified" only means it was grounded in its source, not that it is safe active
content. Pure, pandas-only — safe to import from any layer.
"""

from __future__ import annotations

# A spreadsheet (Excel/Sheets/LibreOffice) executes any cell whose text starts with one
# of these as a formula/DDE. Leading tab/CR can also be a formula lead-in for some
# parsers, so they are neutralized too.
FORMULA_TRIGGERS = frozenset("=+-@\t\r")

#: C0 control characters openpyxl refuses to write (``IllegalCharacterError``), i.e.
#: everything below 0x20 except tab / LF / CR. Stripped rather than raised on: one odd
#: byte a person typed must not 500 a whole export.
_ILLEGAL_C0 = {c: None for c in range(0x20) if c not in (0x09, 0x0A, 0x0D)}


def neutralize_cell(cell):
    """Prefix a formula-trigger STRING with ``'`` so it renders as literal text."""
    if isinstance(cell, str) and cell[:1] in FORMULA_TRIGGERS:
        return f"'{cell}"
    return cell


def safe_text(value: str) -> str:
    """One untrusted string → a cell text a spreadsheet will never execute and openpyxl
    can always write (illegal C0 stripped, then :func:`neutralize_cell`)."""
    return neutralize_cell(value.translate(_ILLEGAL_C0))


def neutralize_formula_cells(frame):
    """Return a copy of ``frame`` whose string data cells cannot run as formulas.

    Every column is mapped and the gate is ``isinstance(cell, str)`` INSIDE the
    callable — never pre-filter by ``dtype == object``: newer pandas infers a dedicated
    ``str`` (``string``/pyarrow) dtype for text columns, so an object-only gate would
    skip exactly the injection vector. Non-string cells pass through unchanged (numeric
    dtype preserved). Headers are not data cells and are left as-is.
    """
    safe = frame.copy()
    for column in safe.columns:
        safe[column] = safe[column].map(neutralize_cell)
    return safe


__all__ = ["FORMULA_TRIGGERS", "neutralize_cell", "neutralize_formula_cells", "safe_text"]
