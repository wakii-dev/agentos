"""Expected ↔ actual for a teach-time test replay (spec teach-recorded-workflow-e2e
D-6 / R-6). Harness mapping (rules §0): **Validation** — deterministic, no model.

Expectations are DATA on the recording (``skill_recordings.dynamic_param_config
.expectations``), declared while teaching and editable by the person:

    {"file_kind": "xlsx", "required_columns": ["Mã số thuế", "Ngày"],
     "row_range": {"min": 1, "max": 5000}, "account_check": true}

A member that is absent is not checked and reports ``null`` (``DeviceTestReplayDiff``:
"A null member = not declared, not checked"). ``ok`` is the AND of the declared
checks — an undeclared expectation never makes a replay fail, and a declared one is
never skipped.
"""
from __future__ import annotations

import math
from typing import Any

#: Rows shown on the card (``DeviceTestReplay.preview.rows`` maxItems).
PREVIEW_ROWS = 5
#: Characters kept per preview cell — a preview, not an export.
_CELL_MAX = 200


def _norm(name: Any) -> str:
    return " ".join(str(name).split()).casefold()


def _kind_of(suffix: str | None) -> str | None:
    text = (suffix or "").strip().lower().lstrip(".")
    return text or None


def _int_or_none(value: Any) -> int | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return int(value)


def _row_bounds(raw: Any) -> tuple[int | None, int | None] | None:
    if isinstance(raw, dict):
        return _int_or_none(raw.get("min")), _int_or_none(raw.get("max"))
    if isinstance(raw, (list, tuple)) and len(raw) == 2:
        return _int_or_none(raw[0]), _int_or_none(raw[1])
    return None


def compute_diff(expectations: Any, *, columns: list[str] | None, row_count: int | None,
                 file_kind: str | None, account_mismatch: list[str] | None = None,
                 account_checked: bool = False) -> dict:
    """``DeviceTestReplayDiff`` for one replay. ``columns``/``row_count`` are ``None``
    when no table could be read (then a declared column / row check fails)."""
    exp = expectations if isinstance(expectations, dict) else {}
    diff: dict[str, Any] = {"file_kind": None, "required_columns": None,
                            "row_count": None, "account_check": None}
    expected_kind = _kind_of(exp.get("file_kind"))
    if expected_kind:
        actual = _kind_of(file_kind)
        diff["file_kind"] = {"expected": expected_kind, "actual": actual,
                             "ok": actual == expected_kind}
    required = [str(c) for c in (exp.get("required_columns") or []) if str(c).strip()]
    if required:
        present = {_norm(c) for c in (columns or [])}
        missing = [c for c in required if _norm(c) not in present]
        diff["required_columns"] = {"missing": missing, "ok": columns is not None and not missing}
    bounds = _row_bounds(exp.get("row_range"))
    if bounds is not None:
        low, high = bounds
        actual_rows = int(row_count or 0)
        diff["row_count"] = {"actual": actual_rows, "min": low, "max": high,
                             "ok": row_count is not None
                             and (low is None or actual_rows >= low)
                             and (high is None or actual_rows <= high)}
    mismatched = sorted({str(k) for k in (account_mismatch or [])})
    if exp.get("account_check") or account_checked or mismatched:
        diff["account_check"] = {"mismatched_keys": mismatched, "ok": not mismatched}
    diff["ok"] = all(part["ok"] for part in diff.values() if isinstance(part, dict))
    return diff


def _cell(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return None if isinstance(value, float) and math.isnan(value) else value
    if hasattr(value, "isoformat"):
        try:
            return value.isoformat()
        except ValueError:  # NaT
            return None
    text = str(value)
    return text if len(text) <= _CELL_MAX else text[:_CELL_MAX] + "…"


def preview(frame: Any) -> dict:
    """``{columns, rows[≤5]}`` of the downloaded table, JSON-safe."""
    columns = [str(c) for c in getattr(frame, "columns", [])]
    rows = [[_cell(v) for v in row]
            for row in frame.head(PREVIEW_ROWS).itertuples(index=False, name=None)]
    return {"columns": columns, "rows": rows}


__all__ = ["PREVIEW_ROWS", "compute_diff", "preview"]
