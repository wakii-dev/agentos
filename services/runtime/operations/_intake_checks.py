"""Checks of a table received from a file (spec ``hr-12-bhxh-decrease-resigned`` R-19 / R-20).

Applied by the ``merge`` op (the ingest op of ``uploaded_table_intake``) AFTER the parts are
combined, each one only when the usage declares it — a usage without them is byte-identical
to before:

* ``required_columns`` — header names (exact) the table must have; any missing ⇒
  :class:`OperationError` naming the sheet (``params.sheet``, the one the upload bridge read)
  and every missing column, with the columns found.
* ``text_columns`` — header names whose cells become TEXT: an Excel number ``57013`` (or
  ``57013.0``, a number column with gaps) ⇒ ``"57013"``; text such as ``"00791"`` is kept as
  written; an empty cell stays empty. A key compared with another system's text code must
  never depend on how Excel stored the cell.
* ``unique_key`` — a header name whose non-empty values must be unique (checked after the
  text coercion, so ``57013`` and ``"57013"`` collide); a duplicate ⇒ :class:`OperationError`
  naming the value. Empty keys are not keys (nothing can look them up) and are not counted.

Deterministic, no model; fail loud — a reference table that is not what the usage declares
stops the run before anything is looked up in it.
"""
from __future__ import annotations

import math
from typing import Any

import pandas as pd

from .base import OperationError

KEYS = ("required_columns", "text_columns", "unique_key")


def _names(params: dict, key: str) -> list[str]:
    value = params.get(key)
    if value is None:
        return []
    if not isinstance(value, list) or not all(isinstance(v, str) and v for v in value):
        raise OperationError(f"merge {key!r} phải là danh sách tên cột", kind="merge")
    return list(value)


def _where(params: dict) -> str:
    sheet = params.get("sheet") or params.get("sheet_pattern")
    return f"sheet '{sheet}'" if sheet else "bảng tải lên"


def _require(frame: pd.DataFrame, names: list[str], params: dict, why: str) -> None:
    present = {str(c) for c in frame.columns}
    missing = [n for n in names if n not in present]
    if missing:
        found = ", ".join(str(c) for c in frame.columns) or "không có cột nào"
        raise OperationError(
            f"{_where(params)} thiếu cột {why}: {', '.join(missing)} (các cột đọc được: {found})",
            kind="merge")


def _as_text(value: Any) -> Any:
    if value is None or isinstance(value, str):
        return value
    if isinstance(value, bool):
        return str(value)
    if isinstance(value, float):
        if math.isnan(value):
            return value
        return str(int(value)) if value.is_integer() else repr(value)
    if isinstance(value, int):
        return str(value)
    try:
        if pd.isna(value):
            return value
    except (TypeError, ValueError):
        pass
    if hasattr(value, "item"):  # numpy scalar
        return _as_text(value.item())
    return str(value)


def _blank(value: Any) -> bool:
    if value is None or (isinstance(value, float) and math.isnan(value)):
        return True
    return isinstance(value, str) and not value.strip()


def apply(frame: pd.DataFrame, params: dict) -> pd.DataFrame:
    """``frame`` checked / coerced per the declared keys (unchanged when none is declared)."""
    if not any(params.get(k) is not None for k in KEYS):
        return frame
    required = _names(params, "required_columns")
    text_columns = _names(params, "text_columns")
    key = params.get("unique_key")
    if key is not None and not (isinstance(key, str) and key):
        raise OperationError("merge 'unique_key' phải là một tên cột", kind="merge")
    _require(frame, required, params, "bắt buộc")
    _require(frame, [c for c in text_columns if c not in required], params, "cần đọc dạng chữ")
    if key is not None:
        _require(frame, [key] if key not in required else [], params, "khoá")
    out = frame.copy() if text_columns else frame
    for name in text_columns:
        out[name] = out[name].map(_as_text).astype(object)
    if key is not None:
        values = [v for v in out[key].tolist() if not _blank(v)]
        seen: set = set()
        for value in values:
            if value in seen:
                raise OperationError(
                    f"{_where(params)}: giá trị '{value}' của cột khoá '{key}' bị trùng — "
                    "mỗi giá trị chỉ được có một dòng", kind="merge")
            seen.add(value)
    return out


__all__ = ["KEYS", "apply"]
