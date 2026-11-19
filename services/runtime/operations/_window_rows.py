"""``window`` transform rule (spec ams-inc-15-1-aegis R-10): keep the rows inside a window
around the rows that match a condition, in input order, with an optional flag column on the
matched rows and an optional row-number column.

Rule shape: ``{type: "window", conditions: [...] | predicate: "expr: ...", match?: "all"|"any",
before: <int ≥0>, after: <int ≥0>, fill_other_side?: false, flag_column?: <new column>,
flag_value?: "x", row_number_column?: <new column>, on_no_match?: "none"|"all"|"nearest",
nearest_column?: <column>, nearest_value?: <value>}``.

* The condition is the SAME row filter ``keep_rows`` / ``drop_rows`` use (structured
  ``conditions[]`` + ``match``, or a legacy ``predicate``) — ``transform.py`` evaluates it
  and passes the boolean mask in; this module never parses conditions itself.
* Rows are taken in their INPUT order (put a ``sort`` rule before this one). Position =
  0-based place in that order. ``row_number_column`` = 1-based position, numbered BEFORE the
  window cuts, so a kept row shows where it stood in the full table.
* Window = ``before`` rows above the FIRST matched row … ``after`` rows below the LAST matched
  row; every row from the first to the last matched row is kept (matched or not).
* ``fill_other_side``: the quota one side cannot use (the table ends) is taken from the
  other side, so the window keeps ``before + after`` rows besides the matched span while the
  table has them.
* No row matches ⇒ ``on_no_match``: ``none`` (default) = no rows; ``all`` = every row;
  ``nearest`` = the same window around the ONE row whose ``nearest_column`` is closest to
  ``nearest_value`` (numbers by value, otherwise moments: ISO ``yyyy-MM-dd[ HH:mm[:ss]]`` with
  optional offset, or day-first ``dd/MM/yyyy[ HH:mm[:ss]]``; ties → the upper row). That row is
  NOT flagged. A value that is not a number/moment, or a column with no comparable cell, fails
  loud.
* ``group_by`` (optional column): the window is computed independently per value of that
  column (match, ``before``/``after``, ``fill_other_side``, ``on_no_match``/``nearest`` all
  within the group). Groups come in first-appearance order, rows of a group in input order, the
  group column is kept; ``row_number_column`` still numbers the whole table. Unset ⇒ one window
  over the whole table (unchanged). An absent column fails loud.
* ``flag_column`` = ``flag_value`` (default ``"x"``; an unset ``""``/``null`` takes the
  default, a number stays a number) on matched rows, ``""`` elsewhere.
* Fail loud on bad params: ``before``/``after`` not a whole number ≥ 0, unknown
  ``on_no_match``, a new column name that already exists, an absent ``nearest_column``.
* An offset-aware moment compared with a naive one is compared on its own wall-clock time
  (the offset is dropped) — two exports of one system state the same local time.
"""

from __future__ import annotations

import datetime as _dt
import re
from typing import Any

import numpy as np
import pandas as pd

from services.runtime.reconciliation.provenance import select_lineage
from .base import OperationError

_ON_NO_MATCH = ("none", "all", "nearest")
_ISO = re.compile(r"^\s*\d{4}-\d{1,2}-\d{1,2}")
_NUM = re.compile(r"^\s*-?\d+(\.\d+)?\s*$")


def _fail(message: str) -> OperationError:
    return OperationError(f"window: {message}", kind="transform")


def _count(rule: dict, key: str) -> int:
    raw = rule.get(key)
    if isinstance(raw, bool):
        raise _fail(f"{key} phải là số nguyên ≥ 0, nhận {raw!r}")
    if isinstance(raw, int):
        value = raw
    elif isinstance(raw, str) and raw.strip().isdigit():
        value = int(raw.strip())
    else:
        raise _fail(f"{key} phải là số nguyên ≥ 0, nhận {raw!r}")
    if value < 0:
        raise _fail(f"{key} phải là số nguyên ≥ 0, nhận {raw!r}")
    return value


def _flag(rule: dict, key: str) -> bool:
    raw = rule.get(key, False)
    if raw in (None, ""):
        return False
    if not isinstance(raw, bool):
        raise _fail(f"{key} phải là true/false")
    return raw


def _new_column(df: pd.DataFrame, rule: dict, key: str) -> str | None:
    name = rule.get(key)
    if name in (None, ""):
        return None
    if not isinstance(name, str):
        raise _fail(f"{key} phải là tên cột")
    if name in df.columns:
        raise _fail(f"{key} {name!r} đã có trong bảng — chọn tên khác")
    return name


def _span(first: int, last: int, n: int, before: int, after: int, fill: bool) -> tuple[int, int]:
    """Inclusive [lo, hi] positions of the window around the matched span [first, last]."""
    short_top = max(0, before - first)
    short_bottom = max(0, after - (n - 1 - last))
    lo = first - before - (short_bottom if fill else 0)
    hi = last + after + (short_top if fill else 0)
    return max(0, lo), min(n - 1, hi)


def _moment(value: Any) -> pd.Timestamp | None:
    """One cell/value as a moment, else ``None``. ISO text (optional offset) via pandas;
    day-first text via the ONE date-token reader of ``normalize`` (``transform``)."""
    if isinstance(value, (pd.Timestamp, _dt.datetime, np.datetime64)):
        ts = pd.Timestamp(value)
        return None if pd.isna(ts) else ts
    if not isinstance(value, str) or not value.strip():
        return None
    if _ISO.match(value):
        try:
            return pd.Timestamp(value.strip())
        except (ValueError, TypeError):
            return None
    from .transform import _single_date_token  # lazy: transform imports this module

    hit = _single_date_token(value)
    return pd.Timestamp(hit) if hit is not None else None


def _number(value: Any) -> float | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float, np.integer, np.floating)):
        return None if value != value else float(value)
    if isinstance(value, str) and _NUM.match(value):
        return float(value)
    return None


def _wall(ts: pd.Timestamp, as_utc: bool) -> pd.Timestamp:
    if ts.tzinfo is None:
        return ts
    return ts.tz_convert("UTC").tz_localize(None) if as_utc else ts.tz_localize(None)


def _nearest(df: pd.DataFrame, rule: dict) -> int:
    column = rule.get("nearest_column")
    if not isinstance(column, str) or not column:
        raise _fail("on_no_match nearest cần nearest_column")
    if column not in df.columns:
        raise _fail(f"không có cột {column!r}; các cột: {list(df.columns)}")
    target = rule.get("nearest_value")
    cells = df[column].tolist()
    number = _number(target)
    if number is not None:
        values = [_number(c) for c in cells]
        distance = [abs(v - number) if v is not None else None for v in values]
    else:
        anchor = _moment(target)
        if anchor is None:
            raise _fail(f"nearest_value {target!r} không phải số hay thời điểm")
        moments = [_moment(c) for c in cells]
        aware = [m.tzinfo is not None for m in [anchor, *moments] if m is not None]
        as_utc = all(aware)
        anchor = _wall(anchor, as_utc)
        distance = [abs((_wall(m, as_utc) - anchor).total_seconds()) if m is not None else None
                    for m in moments]
    ranked = [(d, i) for i, d in enumerate(distance) if d is not None]
    if not ranked:
        raise _fail(f"cột {column!r} không có ô nào so được với {target!r}")
    return min(ranked)[1]


def window_rows(df: pd.DataFrame, rule: dict, mask: pd.Series) -> pd.DataFrame:
    """Rows of ``df`` inside the window around ``mask`` (see module doc), input order kept."""
    before = _count(rule, "before")
    after = _count(rule, "after")
    fill = _flag(rule, "fill_other_side")
    on_no_match = rule.get("on_no_match")
    on_no_match = "none" if on_no_match in (None, "") else on_no_match
    if on_no_match not in _ON_NO_MATCH:
        raise _fail(f"on_no_match {on_no_match!r} phải là một trong {list(_ON_NO_MATCH)}")
    flag_column = _new_column(df, rule, "flag_column")
    number_column = _new_column(df, rule, "row_number_column")
    if flag_column and flag_column == number_column:
        raise _fail("flag_column và row_number_column trùng tên")
    flag_value = rule.get("flag_value")
    flag_value = "x" if flag_value in (None, "") else flag_value  # unset usage param ⇒ default
    if not df.index.is_unique:
        raise _fail("bảng vào có chỉ số dòng trùng — không giữ được nguồn gốc dòng")

    group_column = _group_column(df, rule)
    hits = np.asarray(mask, dtype=bool)

    def bounds(part: pd.DataFrame, part_hits: np.ndarray) -> tuple[int, int]:
        """Inclusive [lo, hi] of one window, positions inside ``part``; (0, -1) = no rows."""
        size = len(part)
        matched = np.flatnonzero(part_hits)
        if len(matched):
            return _span(int(matched[0]), int(matched[-1]), size, before, after, fill)
        if on_no_match == "all" and size:
            return 0, size - 1
        if on_no_match == "nearest" and size:
            anchor = _nearest(part, rule)
            return _span(anchor, anchor, size, before, after, fill)
        return 0, -1

    out = df.copy()
    n = len(df)
    if number_column:
        out[number_column] = range(1, n + 1)
    if flag_column:
        flags = [flag_value if hit else "" for hit in hits]
        out[flag_column] = pd.Series(flags, index=out.index, dtype=object)
    if group_column is None:
        lo, hi = bounds(df, hits)
        out = out.iloc[lo:hi + 1]
    else:
        # One window per group value, groups in first-appearance order, each group's rows in
        # input order; the group column stays on every kept row.
        kept: list[int] = []
        for positions in _groups(df[group_column]):
            lo, hi = bounds(df.iloc[positions], hits[positions])
            kept.extend(positions[lo:hi + 1])
        out = out.iloc[kept]
    return select_lineage(df, out).reset_index(drop=True)


def group_key(value: Any) -> str:
    """A group value as text, like the match compare: null → ``""``, 5.0 → ``"5"``."""
    if value is None or (not isinstance(value, str) and pd.isna(value)):
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return str(value).strip()


def _groups(column: pd.Series) -> list[list[int]]:
    """Row positions per distinct group value, groups in first-appearance order."""
    groups: dict[str, list[int]] = {}
    for position, value in enumerate(column.tolist()):
        groups.setdefault(group_key(value), []).append(position)
    return list(groups.values())


def _group_column(df: pd.DataFrame, rule: dict) -> str | None:
    """``group_by``: the column the window is computed per value of (unset ⇒ one window)."""
    name = rule.get("group_by")
    if name in (None, ""):
        return None
    if not isinstance(name, str):
        raise _fail("group_by phải là tên cột")
    if name not in df.columns:
        raise _fail(f"group_by: không có cột {name!r}; các cột: {list(df.columns)}")
    return name
