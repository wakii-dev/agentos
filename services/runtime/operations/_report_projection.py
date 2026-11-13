"""Report output projection — the deliverable's own column schema.

A business template names its columns (``STT | Mail | Mã nhân viên | … | Note lý do``) while
the data carries the source names (``Inside Thuốc``, ``Họ và tên``) and lacks the purely
presentational ones (a running ``STT``, a default ``Note lý do``). ``column_map`` builds those
AT THE REPORT, on the final frame:

* ``{as, from}``        — copy/rename a real column (``Mã nhân viên`` ← ``Inside Thuốc``);
  ``{as, from, map}`` also words its values (``{"match": "khớp"}``; an unlisted value stays);
* ``{as, value}``       — a constant (``Note lý do`` = ``Phụ cấp giờ công tăng ca``);
* ``{as, row_number}``  — a running number starting at the given int (``STT`` from 1).

``{…, number: true}`` declares a column a quantity: a png deliverable marks its thousands. Only
the author can tell an amount from a code held as a number, so nothing is grouped undeclared.

Row numbers live HERE, not in ``derive_column``: a derive may run per chunk (it must be
row-independent), so a counter there would silently restart per batch — and the number must
count the rows actually delivered, after every filter.
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from .base import OperationError

_SOURCES = ("from", "value", "row_number")


def normalize_column_map(raw: Any) -> list[dict[str, Any]]:
    """Validated ``column_map`` entries (``[]`` when absent). Fail-closed on a malformed one."""
    if raw in (None, []):
        return []
    if not isinstance(raw, list):
        raise OperationError("report column_map must be a list", kind="report")
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for entry in raw:
        name = entry.get("as") if isinstance(entry, dict) else None
        if not isinstance(name, str) or not name.strip():
            raise OperationError(f"report column_map entry needs 'as': {entry!r}", kind="report")
        given = [k for k in _SOURCES if k in entry]
        if len(given) != 1:
            raise OperationError(
                f"report column {name!r} needs exactly one of {list(_SOURCES)}", kind="report")
        source = given[0]
        value = entry[source]
        if source == "from" and not (isinstance(value, str) and value.strip()):
            raise OperationError(f"report column {name!r}: 'from' must name a column", kind="report")
        if source == "row_number" and (isinstance(value, bool) or not isinstance(value, int)):
            raise OperationError(f"report column {name!r}: 'row_number' must be an int", kind="report")
        if name in seen:
            raise OperationError(f"report column_map repeats {name!r}", kind="report")
        words = entry.get("map")
        if words is not None and (source != "from" or not isinstance(words, dict)):
            raise OperationError(f"report column {name!r}: 'map' needs 'from' and an object",
                                 kind="report")
        number = entry.get("number", False)
        if not isinstance(number, bool):
            raise OperationError(f"report column {name!r}: 'number' must be true or false",
                                 kind="report")
        seen.add(name)
        out.append({"as": name, source: value.strip() if source == "from" else value,
                    **({"map": dict(words)} if words else {}),
                    **({"number": True} if number else {})})
    return out


def apply_column_map(frame: pd.DataFrame, raw: Any) -> pd.DataFrame:
    """``frame`` plus every ``column_map`` column (a copy; the input is never mutated)."""
    entries = normalize_column_map(raw)
    if not entries:
        return frame
    missing = [e["from"] for e in entries if "from" in e and e["from"] not in frame.columns]
    if missing:
        raise OperationError(
            f"report column_map reads absent column(s) {missing} "
            f"(available columns: {list(frame.columns)})", kind="report")
    out = frame.copy()
    for e in entries:
        if "from" in e and e.get("map"):
            out[e["as"]] = frame[e["from"]].map(
                lambda v, m=e["map"]: m.get(v, v) if isinstance(v, str) else v)
        elif "from" in e:
            out[e["as"]] = frame[e["from"]]
        elif "value" in e:
            out[e["as"]] = e["value"]
        else:
            out[e["as"]] = range(e["row_number"], e["row_number"] + len(out))
    return out


def projection_refs(params: dict) -> tuple[set[str], set[str]]:
    """``(read, produced)`` column names of a report's projection — ``read`` must exist in
    the consumed frame; ``produced`` are built by the report itself (never "missing")."""
    read: set[str] = set()
    produced: set[str] = set()
    for e in params.get("column_map") or []:
        if isinstance(e, dict) and isinstance(e.get("as"), str):
            produced.add(e["as"])
            if isinstance(e.get("from"), str):
                read.add(e["from"])
    return read, produced


__all__ = ["apply_column_map", "normalize_column_map", "projection_refs"]
