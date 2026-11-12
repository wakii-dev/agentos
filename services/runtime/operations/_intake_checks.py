"""Checks of a table received from a file (spec ``hr-12-bhxh-decrease-resigned`` R-19 / R-20;
``hr-07a-econtract-import-prep`` R-15).

Applied by the ``merge`` op (the ingest op of ``uploaded_table_intake``) AFTER the parts are
combined, each one only when declared (by the usage; ``drop_blank_rows`` by the definition) —
an op without them is byte-identical to before:

* ``required_columns`` — header names (exact) the table must have; any missing ⇒
  :class:`OperationError` naming the sheet (``params.sheet``, the one the upload bridge read)
  and every missing column, with the columns found.
* ``text_columns`` — header names whose cells become TEXT: an Excel number ``57013`` (or
  ``57013.0``, a number column with gaps) ⇒ ``"57013"``; text such as ``"00791"`` is kept as
  written; an empty cell stays empty. A key compared with another system's text code must
  never depend on how Excel stored the cell.
* ``unique_key`` — a header name whose non-empty values must be unique (checked after the
  text coercion, so ``57013`` and ``"57013"`` collide); a duplicate ⇒ :class:`OperationError`
  naming the value. Empty keys (empty / NaN / NaT / ``pd.NA``) are not keys (nothing can
  look them up) and are not counted.
* ``unique_key_columns`` — the same check on a key of 2 or more distinct columns (``uploaded_
  table_intake@1.2.0``): a repeated combination ⇒ :class:`OperationError` naming every column
  and value of it. A row with any empty cell in the key is not a key. Exclusive with
  ``unique_key`` (declaring both fails loud): the single-column key keeps its string type.
* ``max_rows`` — an integer ≥ 1: a table with no row, or with more than ``max_rows`` rows,
  ⇒ :class:`OperationError` naming the count (and the bound). Counted on the combined table
  this op receives, after ``drop_blank_rows`` when the op declares it (the reader,
  ``csv_io.read_excel_robust``, trims only the end of a sheet — its trailing blank rows and a
  sparse footer row, ``_table_end``; a blank row BETWEEN data rows reaches this op).
* ``drop_blank_rows`` — ``true``: every row whose cells are ALL blank (empty, NaN / NaT,
  whitespace-only text) is dropped before any other check — it carries no data, so it is
  neither counted against ``max_rows`` nor handed on as a row to refuse. Row order and
  lineage kept; a partly blank row stays. A constant of ``uploaded_table_intake@1.2.0``'s
  op, not a usage parameter; 1.0.0 / 1.1.0 never send it and drop no row.

Deterministic, no model; fail loud — a reference table that is not what the usage declares
stops the run before anything is looked up in it.
"""
from __future__ import annotations

import math
from typing import Any

import pandas as pd

from services.runtime.reconciliation.provenance import select_lineage

from .base import OperationError

KEYS = ("required_columns", "text_columns", "unique_key", "unique_key_columns", "max_rows",
        "drop_blank_rows")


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


def _key_columns(params: dict) -> list[str]:
    """The declared key: ``[unique_key]``, the ``unique_key_columns`` list, or none."""
    key, columns = params.get("unique_key"), params.get("unique_key_columns")
    if key is not None and columns is not None:
        raise OperationError("merge chỉ khai một trong 'unique_key' hoặc 'unique_key_columns'",
                             kind="merge")
    if key is not None:
        if not (isinstance(key, str) and key):
            raise OperationError("merge 'unique_key' phải là một tên cột", kind="merge")
        return [key]
    if columns is None:
        return []
    names_ok = isinstance(columns, list) and all(isinstance(c, str) and c for c in columns)
    if not names_ok or len(columns) < 2 or len(set(columns)) < len(columns):
        raise OperationError(
            "merge 'unique_key_columns' phải là danh sách từ 2 tên cột khác nhau", kind="merge")
    return list(columns)


def _row_bound(params: dict) -> int | None:
    value = params.get("max_rows")
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise OperationError("merge 'max_rows' phải là số nguyên ≥ 1", kind="merge")
    return value


def _drops_blank_rows(params: dict) -> bool:
    value = params.get("drop_blank_rows")
    if value is None:
        return False
    if not isinstance(value, bool):
        raise OperationError("merge 'drop_blank_rows' phải là true/false", kind="merge")
    return value


def _blank_cell(value: Any) -> bool:
    """:func:`_blank`, or the missing marker of a date / nullable column: the reader gives
    ``NaT`` for the empty cell of a date column on a fully blank row."""
    return _blank(value) or value is pd.NaT or value is pd.NA


def _without_blank_rows(frame: pd.DataFrame) -> pd.DataFrame:
    """``frame`` minus every row whose cells are ALL blank (order and row lineage kept)."""
    keep = [not all(_blank_cell(v) for v in row)
            for row in frame.itertuples(index=False, name=None)]
    if all(keep):
        return frame
    # the merge op's own row-subset path (dedupe / union): lineage by label, then 0..n-1
    return select_lineage(frame, frame[keep]).reset_index(drop=True)


def _check_row_count(frame: pd.DataFrame, limit: int, params: dict) -> None:
    count = len(frame)
    if count == 0:
        raise OperationError(f"{_where(params)}: không có dòng dữ liệu nào", kind="merge")
    if count > limit:
        raise OperationError(
            f"{_where(params)} có {count} dòng, quá {limit} dòng một lần chạy", kind="merge")


def _check_unique(frame: pd.DataFrame, columns: list[str], params: dict) -> None:
    """Every non-empty key (all its cells filled) appears on one row only. An empty cell is
    :func:`_blank_cell` — also the ``NaT`` / ``pd.NA`` of a date or nullable column, which
    would otherwise collide with itself and stop the run on a false duplicate."""
    seen: set = set()
    for values in zip(*(frame[c].tolist() for c in columns)):
        if any(_blank_cell(v) for v in values):
            continue
        if values in seen:
            if len(columns) == 1:
                raise OperationError(
                    f"{_where(params)}: giá trị '{values[0]}' của cột khoá '{columns[0]}' bị "
                    "trùng — mỗi giá trị chỉ được có một dòng", kind="merge")
            pair = " / ".join(f"{c} = '{v}'" for c, v in zip(columns, values))
            raise OperationError(
                f"{_where(params)}: cặp giá trị ({pair}) của khoá bị trùng — "
                "mỗi cặp chỉ được có một dòng", kind="merge")
        seen.add(values)


def apply(frame: pd.DataFrame, params: dict) -> pd.DataFrame:
    """``frame`` checked / coerced per the declared keys (unchanged when none is declared)."""
    if not any(params.get(k) is not None for k in KEYS):
        return frame
    required = _names(params, "required_columns")
    text_columns = _names(params, "text_columns")
    key_columns = _key_columns(params)
    limit = _row_bound(params)
    if _drops_blank_rows(params):
        frame = _without_blank_rows(frame)
    _require(frame, required, params, "bắt buộc")
    _require(frame, [c for c in text_columns if c not in required], params, "cần đọc dạng chữ")
    _require(frame, [c for c in key_columns if c not in required], params, "khoá")
    out = frame.copy() if text_columns else frame
    for name in text_columns:
        out[name] = out[name].map(_as_text).astype(object)
    if limit is not None:
        _check_row_count(out, limit, params)
    if key_columns:
        _check_unique(out, key_columns, params)
    return out


__all__ = ["KEYS", "apply"]
