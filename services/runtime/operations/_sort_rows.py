"""``sort`` transform rule (spec hr-16 G-3): a STABLE multi-key row sort.

Rule shape: ``{type: "sort", by: [{field, order: "asc"|"desc"}], group_first_seen?: <column>,
nulls?: "last"}``. Ties keep their input order (mergesort, one pass per key from the last
key to the first). Empty cells (null / NaN / NaT) always go last, in both directions.
``group_first_seen`` keeps the groups of that column in the order each value first
appears and sorts by ``by`` only INSIDE a group. Values compare by the column's own type:
a column that mixes text and numbers fails loud instead of being guessed. An absent
column fails loud, named.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from services.runtime.reconciliation.provenance import select_lineage
from .base import OperationError

_ORDERS = {"asc": True, "desc": False}


def _plan(df: pd.DataFrame, rule: dict) -> "tuple[list[tuple[str, bool]], str | None]":
    by = rule.get("by")
    if not isinstance(by, list) or not by:
        raise OperationError("sort rule needs a non-empty by list", kind="transform")
    if rule.get("nulls", "last") != "last":
        raise OperationError(
            f"sort nulls {rule.get('nulls')!r} unsupported (only 'last')", kind="transform")
    keys: list = []
    for entry in by:
        field = entry.get("field") if isinstance(entry, dict) else None
        order = entry.get("order", "asc") if isinstance(entry, dict) else None
        if not isinstance(field, str) or not field or order not in _ORDERS:
            raise OperationError(
                f"sort by entry {entry!r} must be {{field, order: asc|desc}}", kind="transform")
        keys.append((field, _ORDERS[order]))
    group = rule.get("group_first_seen")
    if group in (None, ""):  # an unset optional usage param binds as empty
        group = None
    elif not isinstance(group, str):
        raise OperationError("sort group_first_seen must be a column name", kind="transform")
    wanted = [k for k, _ in keys] + ([group] if group else [])
    missing = [c for c in dict.fromkeys(wanted) if c not in df.columns]
    if missing:
        raise OperationError(
            f"sort columns absent: {missing}; available: {list(df.columns)}", kind="transform")
    return keys, group


def _stable_positions(values: pd.Series, ascending: bool, field: str) -> np.ndarray:
    try:
        return values.sort_values(
            ascending=ascending, kind="mergesort", na_position="last").index.to_numpy()
    except TypeError as exc:
        raise OperationError(
            f"sort column {field!r} mixes values that cannot be compared: {exc}",
            kind="transform") from exc


def sort_rows(df: pd.DataFrame, rule: dict) -> pd.DataFrame:
    keys, group = _plan(df, rule)
    order = np.arange(len(df))
    for field, ascending in reversed(keys):
        col = pd.Series(df[field].to_numpy()[order])
        order = order[_stable_positions(col, ascending, field)]
    if group:
        codes, _ = pd.factorize(df[group].to_numpy(), use_na_sentinel=False)  # first-seen order
        order = order[np.argsort(codes[order], kind="stable")]
    return select_lineage(df, df.iloc[order]).reset_index(drop=True)
