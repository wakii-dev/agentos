"""Locale-tolerant numeric coercion — the shared number parser for ops that REQUIRE numbers.

WHY: real exports (Excel / portal CSVs, esp. VN finance) write numbers with THOUSAND
SEPARATORS — ``"4,428.57"``, ``"34,000"``, ``"283,809.99"``. pandas/CSV reads such a column as
STRING (a comma is not part of a bare number), so a downstream ``sum`` silently CONCATENATES
the strings ("4,428.5734,000") and an arithmetic ``derive`` (gross profit = revenue − cost) or a
numeric compare coerces the comma-number to NaN — a SILENT-WRONG result, not an error. This is
generic: ANY locale-formatted numeric column, ANY use case.

The fix lives where a number is genuinely REQUIRED (aggregate sum/mean/min/max, derive arithmetic)
— NOT in the structured-filter compare path, which keeps strict parity with the per-row expr
engine (see ``_conditions_vectorised``). Coercion is applied to a TEMP/throwaway series, never
persisted onto the frame, so it never changes which rows survive a filter.

Safety: only a comma that is a genuine THOUSANDS separator is stripped — a comma between digits
with EXACTLY three digits following (then a non-digit or end): ``34,000`` → ``34000``,
``4,428.57`` → ``4428.57``, ``1,234,567`` → ``1234567``. A decimal-comma (``"1,5"`` — one digit
after) and free text (``"Hà Nội, VN"``) are left untouched → they coerce to NaN exactly as before
(no new misparse). An already-numeric series passes straight through (real numerics preserved).
"""
from __future__ import annotations

import re

import pandas as pd

#: A comma acting as a thousands separator: between digits, with EXACTLY three digits
#: following, then a boundary (non-digit or end). Deliberately strict so a decimal-comma
#: locale ("1,5") and prose ("Hà Nội, VN") are NOT touched.
_THOUSANDS_SEP = re.compile(r"(?<=\d),(?=\d{3}(?:\D|$))")


def to_numeric_locale(series: pd.Series) -> pd.Series:
    """Coerce ``series`` to numeric, tolerating locale thousand-separators.

    Already-numeric → ``pd.to_numeric`` pass-through (real floats/ints preserved exactly).
    Object/string → strip genuine thousands separators, then coerce; un-parseable cells
    become ``NaN`` (same as a bare ``pd.to_numeric(errors='coerce')``). Pure, no mutation.
    """
    if pd.api.types.is_numeric_dtype(series):
        return pd.to_numeric(series, errors="coerce")
    text = series.astype("string")
    cleaned = text.str.replace(_THOUSANDS_SEP, "", regex=True)
    return pd.to_numeric(cleaned, errors="coerce")


__all__ = ["to_numeric_locale"]
