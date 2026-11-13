"""``interval_continuity`` operation — per key, are the date intervals CONTINUOUS or broken?

Factory S2b (OQ-S2a-2, "nghỉ xuyên suốt hay đứt quãng"). A generic, deterministic
capability (no model): rows carry a start and an end date; per key (``keys``, may be ``[]``
= the whole table) the intervals are sorted by start, overlapping / touching ones are
merged, and every hole between two merged runs is a GAP.

Params::

    {"keys": [col, …],            # grouping columns ([] = one group)
     "start_field": col, "end_field": col,
     "end_inclusive": true,       # see the rule below (default true)
     "allowed_gap_days": 0}       # a hole of ≤ this many days still counts as continuous

**Inclusive / exclusive rule (documented contract).**

* ``end_inclusive: true`` (default; a leave record ``from 05/10 to 06/10`` covers both
  days): an interval covers ``start … end``; the next one is CONTIGUOUS when it starts on
  ``end + 1 day``; the gap between two runs is ``next.start - prev.end - 1`` days.
* ``end_inclusive: false`` (half-open ``[start, end)``): contiguous when ``next.start ==
  prev.end``; the gap is ``next.start - prev.end`` days.

In both, an interval that starts inside (or on the boundary of) the current run extends
it — overlaps never create a gap and are never double counted. A gap of ``≤
allowed_gap_days`` is still reported in ``gaps`` but does not break ``continuous``.

Output: one row per key, key order = first appearance, columns ``keys…`` +
``intervals`` (input rows) · ``first_start`` · ``last_end`` (ISO dates) · ``covered_days``
(days in the merged runs) · ``continuous`` (bool) · ``gap_count`` · ``gap_days`` (sum) ·
``gaps`` (``[{after, before, days}]``: ``after`` = last day covered before the hole (the
``end`` as given), ``before`` = first day of the next run).

Fail closed: missing column, empty start/end, a value that is not a date (ISO
``YYYY-MM-DD`` text, a date/datetime, a pandas Timestamp), ``end`` before ``start`` (row
index only in the message — no cell value, rules §9). Deterministic, stable order.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

import pandas as pd

from .base import OpContext, OperationError, register

KIND = "interval_continuity"


def _date(value: Any, field: str, row: int) -> date:
    if isinstance(value, pd.Timestamp):
        return value.date()
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str) and value.strip():
        try:
            return date.fromisoformat(value.strip()[:10])
        except ValueError:
            pass
    raise OperationError(f"interval_continuity: dòng {row} cột {field!r} không phải ngày "
                         "(YYYY-MM-DD)", kind=KIND)


def _fields(params: dict, frame: pd.DataFrame) -> tuple[list[str], str, str]:
    keys = params.get("keys", [])
    if not isinstance(keys, list) or not all(isinstance(k, str) and k for k in keys):
        raise OperationError("interval_continuity 'keys' phải là danh sách tên cột", kind=KIND)
    start, end = params.get("start_field"), params.get("end_field")
    if not (isinstance(start, str) and start and isinstance(end, str) and end):
        raise OperationError("interval_continuity cần start_field và end_field", kind=KIND)
    missing = [c for c in [*keys, start, end] if c not in frame.columns]
    if missing:
        raise OperationError(f"interval_continuity: thiếu cột {missing}", kind=KIND)
    return keys, start, end


def _group(spans: list[tuple[date, date]], inclusive: bool, allowed: int) -> dict:
    spans = sorted(spans)
    step = timedelta(days=1 if inclusive else 0)
    runs: list[list[date]] = [list(spans[0])]
    gaps: list[dict] = []
    for start, end in spans[1:]:
        run = runs[-1]
        if start <= run[1] + step:  # overlaps or touches the current run
            run[1] = max(run[1], end)
            continue
        days = (start - run[1]).days - (1 if inclusive else 0)
        gaps.append({"after": run[1].isoformat(), "before": start.isoformat(), "days": days})
        runs.append([start, end])
    extra = 1 if inclusive else 0
    return {"first_start": runs[0][0].isoformat(), "last_end": runs[-1][1].isoformat(),
            "covered_days": sum((e - s).days + extra for s, e in runs),
            "continuous": all(g["days"] <= allowed for g in gaps),
            "gap_count": len(gaps), "gap_days": sum(g["days"] for g in gaps), "gaps": gaps}


@register(KIND)
async def execute(params: dict, data: Any, ctx: OpContext) -> pd.DataFrame:
    if not isinstance(data, pd.DataFrame):
        raise OperationError("interval_continuity cần một bảng", kind=KIND)
    keys, start_f, end_f = _fields(params, data)
    inclusive = params.get("end_inclusive", True)
    allowed = params.get("allowed_gap_days", 0)
    if not isinstance(inclusive, bool):
        raise OperationError("interval_continuity 'end_inclusive' phải là true/false", kind=KIND)
    if isinstance(allowed, bool) or not isinstance(allowed, int) or allowed < 0:
        raise OperationError("interval_continuity 'allowed_gap_days' phải là số nguyên ≥ 0",
                             kind=KIND)
    groups: dict[tuple, list[tuple[date, date]]] = {}
    for row, rec in enumerate(data.to_dict("records")):
        start, end = _date(rec[start_f], start_f, row), _date(rec[end_f], end_f, row)
        if end < start:
            raise OperationError(f"interval_continuity: dòng {row} có ngày kết thúc trước "
                                 "ngày bắt đầu", kind=KIND)
        groups.setdefault(tuple(rec[k] for k in keys), []).append((start, end))
    out = [{**dict(zip(keys, key, strict=True)), "intervals": len(spans),
            **_group(spans, inclusive, allowed)} for key, spans in groups.items()]
    columns = [*keys, "intervals", "first_start", "last_end", "covered_days", "continuous",
               "gap_count", "gap_days", "gaps"]
    return pd.DataFrame(out, columns=columns)


__all__ = ["KIND", "execute"]
