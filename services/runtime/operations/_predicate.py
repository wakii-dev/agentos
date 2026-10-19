"""Predicate / expression helpers shared by operations.

All row-level predicates in a worker spec are ``expr:``-prefixed strings (e.g.
``"expr: txn_id == null or amount == null"``). They are evaluated by the hardened
:class:`~services.runtime.specs.expr_engine.ExprEngine` with the row's columns
bound as names — never with raw ``eval``.
"""

from __future__ import annotations

import math
from typing import Any

import pandas as pd

from services.runtime.specs.expr_engine import ExprEngine, ExprError, check_bool_expr

_EXPR_PREFIX = "expr:"

#: Cap on rows we will per-row-evaluate, so a giant frame can't turn one predicate
#: into an unbounded Python loop. Operations on larger frames should be vectorised
#: (future work); for now this is a safety valve, not a silent truncation — we
#: raise rather than process a prefix.
MAX_PREDICATE_ROWS = 200_000


def strip_expr_prefix(raw: str) -> str:
    """Return the expression body, with a leading ``expr:`` removed if present."""
    s = raw.strip()
    if s.startswith(_EXPR_PREFIX):
        return s[len(_EXPR_PREFIX):].strip()
    return s


def _cell(value: Any) -> Any:
    """Normalise a pandas cell for expression binding.

    pandas/numpy NaN and ``NaT`` become Python ``None`` so a spec predicate can
    write the natural ``txn_id == null`` (``null`` is bound to ``None`` by the
    engine). numpy scalars are coerced to plain Python scalars.
    """
    if value is None:
        return None
    # NaN / NaT — treat as null.
    try:
        if value is pd.NaT or (isinstance(value, float) and math.isnan(value)):
            return None
    except (TypeError, ValueError):
        pass
    if pd.api.types.is_scalar(value):
        try:
            if pd.isna(value):
                return None
        except (TypeError, ValueError):
            pass
    item = getattr(value, "item", None)
    if callable(item):
        try:
            return item()
        except (ValueError, TypeError):
            return value
    return value


def row_mask(df: pd.DataFrame, predicate: str, expr: ExprEngine) -> pd.Series:
    """Evaluate ``predicate`` per row; return a boolean Series (True = matches).

    Raises :class:`~services.runtime.specs.expr_engine.ExprError` if the
    predicate fails to evaluate (fail-closed — the caller turns this into an
    OperationError so a bad predicate never silently passes/drops rows).
    """
    if len(df) > MAX_PREDICATE_ROWS:
        raise ExprError(
            f"predicate over {len(df)} rows exceeds MAX_PREDICATE_ROWS "
            f"({MAX_PREDICATE_ROWS}); vectorise or pre-filter"
        )
    body = strip_expr_prefix(predicate)
    if len(df):
        # The predicate is context-free: validate it ONCE up-front (fail-loud, incl.
        # the TD-0159 Excel-concat-as-boolean gate) instead of re-checking it inside
        # ``evaluate_bool`` on every one of up to MAX_PREDICATE_ROWS rows. An empty
        # frame short-circuits (no rows to evaluate) — behaviour unchanged.
        check_bool_expr(body)
    columns = list(df.columns)
    results: list[bool] = []
    for row in df.itertuples(index=False, name=None):
        row_map = {col: _cell(val) for col, val in zip(columns, row)}
        # ``col`` dict alias so a predicate can reach a non-identifier header (spaces /
        # Vietnamese) via ``col['Ký hiệu HĐ']`` — bare names still work for clean headers.
        context = {**row_map, "col": row_map}
        # Predicate already validated above; ``evaluate`` (not ``evaluate_bool``) skips
        # the redundant per-row static re-check while keeping the same bool coercion.
        results.append(bool(expr.evaluate(body, context)))
    return pd.Series(results, index=df.index, dtype=bool)
