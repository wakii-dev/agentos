"""``plan_time_slices`` operation — turn time-bucket counts into time slices to fetch.

Spec ams-log-trace-multi-chain T-9 (R-14, R-19, AD-13). A generic, deterministic
Orchestration step (no model, no I/O): a table of time buckets ``{ts, count}`` (a
histogram of how many rows a source holds per interval) becomes a list of time slices, each
small enough to fetch in one call, so a fan-out (``for_each``) never asks for empty time and
never asks for more than ``target`` rows at once.

Input: ONE table. Columns: ``ts_column`` (default ``ts``; bucket start), ``count_column``
(default ``count``), optional ``partition_by`` columns (planned independently) and ``carry``
columns (copied to every slice; must be constant within a partition).

Params::

    {"interval_seconds": 300,        # int > 0 — bucket i covers [ts, ts + interval)
     "target": 300,                  # int > 0 — most rows one slice should hold
     "max_slices": 200,              # int > 0 — total slices over ALL partitions
     "ts_column": "ts", "count_column": "count",
     "partition_by": [col, …], "carry": [col, …],
     "window_from": iso, "window_to": iso}   # optional — clamp the slice edges

Algorithm (per partition, buckets sorted by ``ts``; buckets with count 0 ignored):

* CONTIGUOUS buckets (next ``ts`` == previous end) merge while the running sum ≤ ``target``;
* a gap (a missing bucket = no rows) always closes the slice — empty time is never queried;
* a single bucket with count > ``target`` is its own slice with ``dense = true`` (the caller
  decides how to read it — it cannot be split further from bucket counts alone);
* with a window, buckets wholly outside ``[window_from, window_to)`` are dropped and the
  first/last edges are clamped to the window (expressed in the bucket's own offset).

Output: one row per slice — partition columns · carry columns · ``from`` · ``to`` (ISO-8601,
the input's own offset; ``to`` = end of the last bucket, clamped) · ``expected`` (sum of
counts) · ``dense`` (bool) · ``slice_index`` (0-based within the partition). Partitions in
sorted order of their values, slices by time — independent of the input row order.

Fail loud (:class:`OperationError`), never truncate or guess: more slices than
``max_slices``; a carry value that varies within a partition; a missing column; a bad
param; a ts that is not ISO-8601 (or datetime); naive mixed with offset-aware times; a
count that is not a whole number ≥ 0; two buckets with the same ts or overlapping buckets
in one partition; an output column name already used by a partition/carry column.
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta
from typing import Any

import pandas as pd

from .base import OpContext, OperationError, register

KIND = "plan_time_slices"

OUT_FROM, OUT_TO, OUT_EXPECTED, OUT_DENSE, OUT_INDEX = (
    "from", "to", "expected", "dense", "slice_index")
_OUT_COLUMNS = (OUT_FROM, OUT_TO, OUT_EXPECTED, OUT_DENSE, OUT_INDEX)


def _fail(message: str) -> OperationError:
    return OperationError(f"{KIND}: {message}", kind=KIND)


def _missing(value: Any) -> bool:
    if value is None:
        return True
    try:
        return bool(pd.isna(value))
    except (TypeError, ValueError):  # list/dict cell — not a scalar missing marker
        return False


def _time(value: Any, where: str) -> datetime:
    if isinstance(value, pd.Timestamp):
        if pd.isna(value):
            raise _fail(f"{where} trống")
        return value.to_pydatetime()
    if isinstance(value, datetime):
        return value
    if isinstance(value, str) and value.strip():
        try:
            return datetime.fromisoformat(value.strip())
        except ValueError:
            pass
    raise _fail(f"{where} không phải thời điểm ISO-8601")


def _aware(moment: datetime) -> bool:
    return moment.tzinfo is not None and moment.utcoffset() is not None


def _positive_int(params: dict, name: str) -> int:
    value = params.get(name)
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise _fail(f"'{name}' phải là số nguyên > 0")
    return value


def _column_list(params: dict, name: str) -> list[str]:
    value = params.get(name, [])
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(c, str) and c for c in value):
        raise _fail(f"'{name}' phải là danh sách tên cột")
    if len(set(value)) != len(value):
        raise _fail(f"'{name}' lặp tên cột")
    return list(value)


def _column_name(params: dict, name: str, default: str) -> str:
    value = params.get(name, default)
    if not isinstance(value, str) or not value.strip():
        raise _fail(f"'{name}' phải là tên cột")
    return value


def _count(value: Any, row: int) -> int:
    if isinstance(value, bool) or _missing(value):
        raise _fail(f"dòng {row + 1}: số lượng trống hoặc không phải số")
    if isinstance(value, str):
        value = value.strip()
        if not value.isdigit():
            raise _fail(f"dòng {row + 1}: số lượng không phải số nguyên ≥ 0")
        return int(value)
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise _fail(f"dòng {row + 1}: số lượng không phải số") from None
    if not math.isfinite(number) or number < 0 or number != int(number):
        raise _fail(f"dòng {row + 1}: số lượng không phải số nguyên ≥ 0")
    return int(number)


def _window(params: dict) -> tuple[datetime | None, datetime | None]:
    lo = params.get("window_from")
    hi = params.get("window_to")
    lo_t = None if lo in (None, "") else _time(lo, "'window_from'")
    hi_t = None if hi in (None, "") else _time(hi, "'window_to'")
    if lo_t is not None and hi_t is not None:
        if _aware(lo_t) != _aware(hi_t):
            raise _fail("'window_from' và 'window_to' phải cùng có (hoặc cùng không) múi giờ")
        if lo_t >= hi_t:
            raise _fail("'window_from' phải trước 'window_to'")
    return lo_t, hi_t


def _same_kind(moment: datetime, ref: datetime | None, what: str) -> None:
    if ref is not None and _aware(moment) != _aware(ref):
        raise _fail(f"{what}: không trộn thời điểm có và không có múi giờ")


def _in_tz(moment: datetime, like: datetime) -> datetime:
    """``moment`` expressed in ``like``'s offset (both aware or both naive — checked)."""
    return moment.astimezone(like.tzinfo) if _aware(like) else moment


def _partition_key(value: Any) -> tuple[int, str]:
    return (1, "") if _missing(value) else (0, str(value))


def _plan(buckets: list[tuple[datetime, int]], step: timedelta, target: int,
          window: tuple[datetime | None, datetime | None], where: str) -> list[dict]:
    """Slices of ONE partition: ``[{from, to, expected, dense}]`` in time order."""
    lo, hi = window
    buckets.sort(key=lambda b: b[0])
    slices: list[dict] = []
    current: dict | None = None
    prev_end: datetime | None = None
    for start, count in buckets:
        end = start + step
        if prev_end is not None and start < prev_end:
            raise _fail(f"{where}: hai ô thời gian trùng hoặc chồng nhau")
        prev_end = end
        if count == 0:
            continue
        if (lo is not None and end <= lo) or (hi is not None and start >= hi):
            continue  # wholly outside the window: no row of it is asked for
        contiguous = current is not None and current["to"] == start
        if count > target:
            current = None
            slices.append({"from": start, "to": end, "expected": count, "dense": True})
            continue
        if contiguous and current["expected"] + count <= target:
            current["to"] = end
            current["expected"] += count
            continue
        current = {"from": start, "to": end, "expected": count, "dense": False}
        slices.append(current)
    for piece in slices:
        if lo is not None and piece["from"] < lo:
            piece["from"] = _in_tz(lo, piece["from"])
        if hi is not None and piece["to"] > hi:
            piece["to"] = _in_tz(hi, piece["to"])
    return slices


@register(KIND)
async def execute(params: dict, data: Any, ctx: OpContext) -> pd.DataFrame:
    if not isinstance(data, pd.DataFrame):
        raise _fail("cần đúng một bảng các ô thời gian")
    step = timedelta(seconds=_positive_int(params, "interval_seconds"))
    target = _positive_int(params, "target")
    max_slices = _positive_int(params, "max_slices")
    ts_col = _column_name(params, "ts_column", "ts")
    count_col = _column_name(params, "count_column", "count")
    partition_by = _column_list(params, "partition_by")
    carry = _column_list(params, "carry")
    if set(partition_by) & set(carry):
        raise _fail("một cột không thể vừa ở 'partition_by' vừa ở 'carry'")
    taken = [c for c in (*partition_by, *carry) if c in _OUT_COLUMNS]
    if taken:
        raise _fail(f"cột {taken} trùng tên cột đầu ra {list(_OUT_COLUMNS)}")
    missing = [c for c in (ts_col, count_col, *partition_by, *carry) if c not in data.columns]
    if missing:
        raise _fail(f"thiếu cột {missing}")
    window = _window(params)
    ref = window[0] or window[1]

    groups: dict[tuple, dict] = {}
    for row, rec in enumerate(data.to_dict("records")):
        key = tuple(None if _missing(rec[c]) else rec[c] for c in partition_by)
        start = _time(rec[ts_col], f"dòng {row + 1} cột {ts_col!r}")
        _same_kind(start, ref, f"dòng {row + 1}")
        ref = ref or start
        group = groups.setdefault(key, {"buckets": [], "carry": None})
        values = tuple(None if _missing(rec[c]) else rec[c] for c in carry)
        if group["carry"] is None:
            group["carry"] = values
        elif group["carry"] != values:
            raise _fail(f"dòng {row + 1}: cột mang theo {carry} đổi giá trị trong một nhóm "
                        f"{partition_by}")
        group["buckets"].append((start, _count(rec[count_col], row)))

    plans = [(key, groups[key], _plan(groups[key]["buckets"], step, target, window,
                                      f"nhóm {list(key)}"))
             for key in sorted(groups, key=lambda k: tuple(_partition_key(v) for v in k))]
    total = sum(len(slices) for _, _, slices in plans)
    if total > max_slices:
        raise _fail(f"cần {total} lát, vượt 'max_slices' = {max_slices} — không cắt bớt; "
                    "tăng 'target' / 'max_slices' hoặc thu hẹp khoảng thời gian")
    out: list[dict] = []
    for key, group, slices in plans:
        for index, piece in enumerate(slices):
            out.append({**dict(zip(partition_by, key)), **dict(zip(carry, group["carry"])),
                        OUT_FROM: piece["from"].isoformat(), OUT_TO: piece["to"].isoformat(),
                        OUT_EXPECTED: piece["expected"], OUT_DENSE: piece["dense"],
                        OUT_INDEX: index})
    columns = [*partition_by, *carry, *_OUT_COLUMNS]
    frame = pd.DataFrame(out, columns=columns)
    if frame.empty:
        return frame
    return frame.astype({OUT_EXPECTED: "int64", OUT_DENSE: "bool", OUT_INDEX: "int64"})
