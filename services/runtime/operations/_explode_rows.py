"""``explode`` transform rule (spec ams-inc-08-1-aegis AD-54): one row per element of a list
column — a nested list (``payments[]`` of a read result) becomes rows of its own.

Rule shape: ``{type: "explode", column: <list column>, carry?: [<column>…], keep_empty?: false}``.

* Rows keep their input order; the elements of one row keep their list order.
* ``carry`` = the columns copied onto every element row, in the listed order; absent
  (``None`` / ``""``, an unset usage param) ⇒ every other column, in frame order. A listed
  column that is absent, or ``column`` itself, fails loud.
* Elements that are OBJECTS (``dict``) spread their keys into columns — no prefix, keys in
  first-seen order, a key an element lacks is empty. A key equal to a carried column fails
  loud (rename one side first: a prior ``rename`` rule, or a smaller ``carry``) — never a
  silent overwrite. Elements that are not objects land in ONE column named ``column``.
  A column mixing objects and non-objects fails loud.
* An empty list / null cell drops the row (``keep_empty: false``); ``keep_empty: true``
  keeps it once with the element column(s) empty. A cell that is not a list (text, number,
  an object) fails loud, named by row — never read as a one-element list.
* More than :data:`MAX_EXPLODE_ROWS` result rows fails loud (the rows are built per row in
  Python, same order of bound as the predicate path).
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from services.runtime.reconciliation.provenance import select_lineage
from .base import OperationError

#: Most rows one ``explode`` may produce.
MAX_EXPLODE_ROWS = 200_000


def _fail(message: str) -> OperationError:
    return OperationError(f"explode: {message}", kind="transform")


def _elements(cell: Any, row: int, column: str) -> list:
    """The list in one cell; null ⇒ ``[]``; anything else that is not a list fails loud."""
    if isinstance(cell, (list, tuple)):
        return list(cell)
    if isinstance(cell, np.ndarray):  # a list column read back from Parquet
        return cell.tolist()
    if cell is None or (isinstance(cell, float) and cell != cell):
        return []
    raise _fail(f"dòng {row} cột {column!r} là {type(cell).__name__}, không phải danh sách")


def _carry(df: pd.DataFrame, rule: dict, column: str) -> list:
    carry = rule.get("carry")
    if carry in (None, ""):
        return [c for c in df.columns if c != column]
    if not isinstance(carry, list) or not all(isinstance(c, str) and c for c in carry):
        raise _fail("carry phải là danh sách tên cột")
    missing = [c for c in carry if c not in df.columns]
    if missing:
        raise _fail(f"cột carry không có: {missing}; các cột: {list(df.columns)}")
    if column in carry:
        raise _fail(f"cột {column!r} vừa là cột trải vừa ở carry")
    return list(dict.fromkeys(carry))


def explode_rows(df: pd.DataFrame, rule: dict) -> pd.DataFrame:
    column = rule.get("column")
    if not isinstance(column, str) or not column:
        raise _fail("cần column (tên cột danh sách)")
    if column not in df.columns:
        raise _fail(f"không có cột {column!r}; các cột: {list(df.columns)}")
    keep_empty = rule.get("keep_empty", False)
    if keep_empty in (None, ""):
        keep_empty = False
    if not isinstance(keep_empty, bool):
        raise _fail("keep_empty phải là true/false")
    carry = _carry(df, rule, column)

    lists = [_elements(cell, i, column) for i, cell in enumerate(df[column].tolist())]
    flat = [e for items in lists for e in items]
    objects = [isinstance(e, dict) for e in flat]
    if any(objects) and not all(objects):
        raise _fail(f"cột {column!r} lẫn đối tượng với giá trị khác")
    keys: list = list(dict.fromkeys(k for e in flat for k in e)) if flat and objects[0] else []
    clash = [k for k in keys if k in carry]
    if clash:
        raise _fail(f"khoá phần tử trùng cột giữ lại {clash} — đổi tên một bên trước")
    total = sum(max(len(items), 1 if keep_empty else 0) for items in lists)
    if total > MAX_EXPLODE_ROWS:
        raise _fail(f"{total} dòng kết quả vượt giới hạn {MAX_EXPLODE_ROWS}")

    if not df.index.is_unique:
        raise _fail("bảng vào có chỉ số dòng trùng — không giữ được nguồn gốc dòng")
    labels: list = []
    parts: list[dict] = []
    for label, items in zip(df.index, lists):
        for element in items or ([None] if keep_empty else []):
            labels.append(label)
            parts.append({k: (element or {}).get(k) for k in keys} if keys
                         else {column: element})
    names = keys or [column]
    if not labels:
        return pd.DataFrame({c: pd.Series(dtype=df[c].dtype) for c in carry}
                            | {n: pd.Series(dtype=object) for n in names})
    # carried cells taken with .loc keep their dtype; element values stay as read (object:
    # no int→float, no None→NaN) — the ``_nested_values`` convention of ``select``.
    out = df.loc[labels, carry].copy() if carry else pd.DataFrame(index=pd.Index(labels))
    for name in names:
        out[name] = pd.Series([p[name] for p in parts], index=out.index, dtype=object)
    return select_lineage(df, out).reset_index(drop=True)
