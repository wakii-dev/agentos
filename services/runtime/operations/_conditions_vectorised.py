"""Vectorised evaluation of structured filter conditions — the large-frame fast path.

A ``keep_rows``/``drop_rows`` rule with structured ``conditions[]`` (the no-expression
filter builder's ``{column, op, value, ci}`` form) is normally composed into an expr
string and evaluated PER ROW (``_conditions.compose_conditions`` → ``_predicate.row_mask``).
That Python row loop is capped at ``MAX_PREDICATE_ROWS`` (200k) — a real đối-soát report
(1M+ rows) blows the cap ("predicate over N rows exceeds MAX_PREDICATE_ROWS").

Because structured conditions are a CLOSED vocabulary (``_conditions.MULTI_COND_OPS``),
the boolean mask can be built with pandas vectorised ops directly — no Python row loop,
no cap, ~ms on 1M rows. This module is that vectorised backend; ``transform.py`` uses it
for the ``conditions`` path. The free-form ``predicate`` path (arbitrary ``expr:`` string,
raw/expert mode) stays on the per-row engine — it cannot be safely vectorised generically.

SEMANTIC PARITY (the load-bearing invariant): for every condition shape the per-row engine
accepts, ``conditions_mask`` returns a row-for-row IDENTICAL mask. This is pinned by
``services/tests/test_conditions_vectorised_parity.py`` (random frames × all ops × mixed
dtypes/nulls, asserted equal to ``compose_conditions`` → ``row_mask``). So moving large
frames onto the fast path never changes which rows survive. Mirrors ``_conditions.py``'s
buildability rules exactly:
  * empty column-name / unknown op / missing value for contains|startswith|in  → SKIP the
    condition (``compose_one`` returns ``None`` → dropped from the AND/OR join);
  * a column NAME present but ABSENT from the frame                            → ERROR the
    whole filter (the per-row path would raise at eval → ``conditions failed``).
"""
from __future__ import annotations

import re
from typing import Any

import pandas as pd

from ._conditions import (
    MULTI_COND_OPS,
    ORDERING_OPS,
    is_scalar_value,
    in_items,
    is_any_match,
    is_empty_cell_test,
)

#: A bare-number value (mirrors ``_conditions.quote_filter_value`` leaving numbers bare →
#: the per-row engine does a NUMERIC compare). Anything else is a string/literal compare.
_NUM_RE = re.compile(r"^-?\d+(\.\d+)?$")

#: Ordering comparators. On these the per-row engine RAISES for a str-vs-number cell
#: (``"34,000" >= 1000`` → TypeError), so a silent NaN→drop here would be silent-wrong;
#: the guard below restores the fail-loud parity. ``==``/``!=`` need no guard (a NaN
#: compares False/True identically to the per-row str-vs-number result).
_ORDERING = ORDERING_OPS


class _Skip(Exception):
    """Condition is un-buildable the same way ``compose_one`` returns ``None`` → drop it."""


class ConditionError(ValueError):
    """Condition cannot be evaluated (e.g. column absent) → fail the whole filter closed,
    mirroring the per-row path raising ``ExprError`` → ``OperationError('conditions failed')``."""


def _series(df: pd.DataFrame, column: str) -> pd.Series:
    if column not in df.columns:
        if len(df.index) == 0:
            # Parity: the per-row engine evaluates NO row of a 0-row frame, so an absent
            # column there keeps nothing instead of raising. An empty upstream JSON list
            # (``[]`` — e.g. a tool answer with no members) arrives as a 0-column frame.
            return pd.Series([], index=df.index, dtype=object)
        raise ConditionError(f"column {column!r} not found")
    return df[column]


def _cmp(s: pd.Series, op: str, val: Any) -> pd.Series:
    """Element-wise comparison → a clean bool Series (NA comparisons collapse to a concrete
    bool: ``==`` → False, ``!=`` → True, ordering → False — matching ``None`` vs value in the
    per-row engine, where ``None == v`` is False, ``None != v`` is True)."""
    if op == "==":
        m = s == val
    elif op == "!=":
        m = s != val
    elif op == ">":
        m = s > val
    elif op == ">=":
        m = s >= val
    elif op == "<":
        m = s < val
    elif op == "<=":
        m = s <= val
    else:  # pragma: no cover — guarded by MULTI_COND_OPS upstream
        raise ConditionError(f"unsupported comparator {op!r}")
    # NA fill: != defaults True (None != x), everything else False.
    return pd.Series(m, index=s.index).fillna(op == "!=").astype(bool)


def _one_mask(df: pd.DataFrame, cond: dict[str, Any]) -> pd.Series:
    column = str(cond.get("column") or "").strip()
    op = str(cond.get("op") or "").strip().lower()
    raw_val = cond.get("value")
    value = "" if raw_val is None else str(raw_val).strip()
    ci = bool(cond.get("ci", True))  # default-ON, mirrors compose_one + FilterPicker
    if not column or op not in MULTI_COND_OPS:
        raise _Skip
    if op != "in" and raw_val is not None and not is_scalar_value(raw_val):
        raise _Skip  # mirrors compose_one: a list/object on a single-value comparator
    s = _series(df, column)
    text = s.astype("string")  # NA-preserving str view for the string ops

    if op in ("contains", "not_contains"):
        if not value:
            raise _Skip
        m = text.str.contains(re.escape(value), case=not ci, regex=True, na=False)
        m = m.fillna(False).astype(bool)
        return ~m if op == "not_contains" else m
    if op == "startswith":
        if not value:
            raise _Skip
        if ci:
            m = text.str.match("(?i)" + re.escape(value), na=False)
        else:
            m = text.str.startswith(value, na=False)
        return m.fillna(False).astype(bool)
    if op == "in":
        items = in_items(raw_val)
        if not items:
            raise _Skip
        return text.isin(items).fillna(False).astype(bool)

    # ── comparison ops (== != > >= < <=) ──────────────────────────────────────
    if is_empty_cell_test(op, raw_val):
        # Empty-cell rule (``_conditions`` docstring): null OR text blank after strip.
        empty = (s.isna() | text.str.strip().eq("").fillna(False)).astype(bool)
        return empty if op == "==" else ~empty
    if value.lower() == "null":
        # Ordering vs null matches nothing (the per-row engine would raise — but
        # null-ordering never appears in practice).
        return pd.Series(False, index=s.index)

    # ordering with no value defaults to 0 (mirrors compose_one's ``cmp_val``).
    cmp_val = value if value != "" else "0"
    if _NUM_RE.match(cmp_val):
        num: Any = float(cmp_val) if "." in cmp_val else int(cmp_val)
        coerced = pd.to_numeric(s, errors="coerce")
        # Fail-loud parity with the per-row engine on an ORDERING compare. Python raises on
        # ``"34,000" >= 1000`` (str vs int), so the per-row path failed the whole filter
        # loudly; a bare ``pd.to_numeric(coerce)`` instead turns that locale-formatted cell
        # into NaN and SILENTLY drops a row that numerically matches — silent-wrong (the
        # worst failure mode). So when an ordering compare's column is non-numeric and a
        # NON-NULL cell did not parse, raise exactly where the per-row engine raised. This
        # preserves the strict compare-path parity (no locale INTERPRETATION is added — that
        # stays out of the filter path by design; gap C handles aggregate/derive). ``==``/
        # ``!=`` need no guard: a NaN compares False/True identically to the per-row result.
        if (
            op in _ORDERING
            and not pd.api.types.is_numeric_dtype(s)
            and bool((coerced.isna() & s.notna()).any())
        ):
            raise ConditionError(
                f"column {column!r} has non-numeric value(s) a numeric comparison cannot "
                f"evaluate (e.g. thousand-separated text like '34,000') — normalize the "
                f"column to numbers first"
            )
        return _cmp(coerced, op, num)
    if cmp_val.lower() in ("true", "false"):
        return _cmp(s, op, cmp_val.lower() == "true")
    # plain text → string compare (the per-row engine single-quotes it).
    return _cmp(text, op, cmp_val)


def conditions_mask(df: pd.DataFrame, conditions: list[Any], match: str) -> pd.Series:
    """Vectorised boolean mask (True = row matches) for structured ``conditions``.

    AND (``match=all``, default) / OR (``match=any``, also ``or``/``bất kỳ``). Raises
    ``ConditionError`` when NO condition is buildable — the caller then fails closed,
    mirroring ``compose_conditions`` returning ``None``. A single un-buildable condition is
    dropped (mirrors ``compose_one`` → ``None``); an absent COLUMN errors the whole filter."""
    masks: list[pd.Series] = []
    for cond in conditions:
        if not isinstance(cond, dict):
            continue
        try:
            masks.append(_one_mask(df, cond))
        except _Skip:
            continue
    if not masks:
        raise ConditionError("conditions are empty or un-buildable")
    any_mode = is_any_match(match)
    out = masks[0]
    for m in masks[1:]:
        out = (out | m) if any_mode else (out & m)
    return out.astype(bool)


__all__ = ["conditions_mask", "ConditionError"]
