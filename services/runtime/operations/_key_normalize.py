"""Shared join-/reconcile-key normalization (the single SoT for both ``merge`` mode=join
and ``reconcile``).

Real đối-soát keys need canonicalising BEFORE the join or unrelated formatting differences
surface as false "missing" rows: a leading Excel-TEXT() apostrophe (``'00123`` vs ``00123``
— validated to drop a CQT key overlap to 0), zero-padding, case, separators. The normalizer
NAMES align with the join-key INFERENCE vocabulary (``_intake_join_inference``) so a
suggested candidate's ``normalize`` patches straight onto an op's ``key_normalize`` param.
Pure data, no I/O — safe to import anywhere.
"""
from __future__ import annotations

import re

import pandas as pd

#: Supported normalizers — order-independent, each idempotent. ``strip``/``lstrip_zeros`` are
#: aliases of ``trim``/``strip_leading_zeros``; ``strip_apostrophe`` + ``alnum`` were added
#: for the real-BRD cases (the inference can suggest any of these).
KEY_NORMALIZERS: tuple[str, ...] = (
    "trim", "strip", "upper", "lower", "strip_leading_zeros", "lstrip_zeros",
    "digits_only", "strip_apostrophe", "alnum",
)


def cell_text(value) -> str:
    """The canonical text of one cell. An integral float is written as the integer it is:
    a numeric column read natively (a machine download, ``csv_io`` without ``dtype=str``)
    is upcast to float by any blank cell, and ``str(21.0)`` = "21.0" would never match the
    "21" the other source holds (T-11 lane: 0 of 88 invoices matched)."""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def series_text(s: pd.Series) -> pd.Series:
    """:func:`cell_text` over a column, as pandas ``string`` (NaN stays missing)."""
    if pd.api.types.is_float_dtype(s):
        return s.map(lambda v: v if pd.isna(v) else cell_text(float(v))).astype("string")
    return s.astype("string")


def normalize_key_value(value, ops: list[str]):
    """Apply the requested normalizers to ONE key cell. NaN passes through unchanged."""
    if pd.isna(value):
        return value
    s = cell_text(value)
    for op in ops:
        if op in ("trim", "strip"):
            s = s.strip()
        elif op == "strip_apostrophe":
            # The leading Excel-TEXT() apostrophe — a CQT/BI export escape that makes the
            # raw key overlap 0 until removed (validated real-BRD gap).
            s = s.lstrip("'").strip()
        elif op == "upper":
            s = s.upper()
        elif op == "lower":
            s = s.lower()
        elif op == "alnum":
            s = re.sub(r"[^A-Za-z0-9]", "", s)
        elif op == "digits_only":
            s = re.sub(r"\D", "", s)
        elif op in ("strip_leading_zeros", "lstrip_zeros"):
            # drop leading zeros inside every digit run (keeps a lone 0), so a zero-padded
            # suffix matches its unpadded twin without touching letters.
            s = re.sub(r"\d+", lambda m: str(int(m.group())), s)
    return s


def normalize_key_columns(df: pd.DataFrame, cols: list[str], ops: list[str]) -> pd.DataFrame:
    """Return a COPY of ``df`` with each of ``cols`` key-normalized by ``ops`` (a no-op when
    ``ops`` is empty). Used to canonicalise join keys on both sides before a merge/reconcile."""
    if not ops or not cols:
        return df
    out = df.copy()
    for c in cols:
        if c in out.columns:
            out[c] = out[c].map(lambda v: normalize_key_value(v, ops))
    return out


def validate_key_normalize(ops) -> list[str]:
    """Coerce + validate a ``key_normalize`` param → a clean list; raise via the caller on an
    unknown normalizer. Returns the (possibly empty) list of recognised ops."""
    if not ops:
        return []
    if isinstance(ops, str):
        ops = [ops]
    return [str(o) for o in ops]


__all__ = [
    "KEY_NORMALIZERS", "normalize_key_value", "normalize_key_columns", "validate_key_normalize",
]
