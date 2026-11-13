"""``read_ref`` operation — an object-store REF an MCP tool returned → a table or a document.

Factory S2b (P1 debt of S2a). Harness: **Context** (a later step gets the REAL rows / text
the tool wrote, not a string it cannot use) · **Validation** (caps + schema fail loud) ·
**Security** (one object-store door, platform bucket only, no row/text in logs). The I/O
boundary of the ``fetch`` family, next to ``fetch`` itself: it reads ONLY the platform's own
object store, never an external system (an MCP read stays ``fetch`` + ``source: mcp``).

Params::

    {"content_kind": "table" | "document",
     # table
     "format": "auto" | "csv" | "xlsx",   # auto = from the key's extension
     "columns": [name, …],                # schema check: every name must be a column
     "max_rows": int,                     # ≤ MAX_ROWS_CEILING; more rows ⇒ refuse
     "sheet": str,                        # workbook sheet (default: the first)
     # document
     "max_files": int}                    # ≤ MAX_FILES_CEILING attachments

Input (``input_ref``): a ref string; for ``document`` also an attachment object
``{ref, mime?}``, or a LIST of refs / attachment objects (a records list arrives as a frame
with a ``ref`` column — the interpreter's records seam — and is read the same way).

* **table** — the bytes go through the canonical reader ``services/runtime/csv_io.py``
  (``read_csv_robust`` / ``read_excel_robust``, rules §6.4). More than ``max_rows`` rows,
  a missing declared column, an unknown format ⇒ :class:`OperationError` (never a silently
  truncated or reshaped table).
* **document** — ``operations/_ref_document.py``: text layer first, the KB OCR path for the
  pages without one (vision tier through the gateway), page/region anchors.

Every object is read size-capped (``MAX_REF_BYTES``) through ``object_refs.read_ref_bytes``.
"""
from __future__ import annotations

import io
from typing import Any

import pandas as pd

from .base import OpContext, OperationError, register

KIND = "read_ref"
#: Object size ceiling (a payroll / CV export; the KB upload cap is the same 25 MiB).
MAX_REF_BYTES = 25 * 1024 * 1024
#: Default and hard row ceilings of a table ref (a usage may lower, never raise, the cap).
DEFAULT_MAX_ROWS = 50_000
MAX_ROWS_CEILING = 200_000
_CSV = (".csv", ".tsv", ".txt")
_XLSX = (".xlsx", ".xlsm", ".xls")


def _int_param(params: dict, name: str, default: int, ceiling: int) -> int:
    value = params.get(name, default)
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= ceiling:
        raise OperationError(f"read_ref {name!r} phải là số nguyên 1..{ceiling}", kind=KIND)
    return value


def _format(params: dict, filename: str) -> str:
    fmt = params.get("format") or "auto"
    if fmt == "auto":
        low = filename.lower()
        if low.endswith(_CSV):
            return "csv"
        if low.endswith(_XLSX):
            return "xlsx"
        raise OperationError("read_ref: không nhận ra định dạng bảng từ tên tệp "
                             "(khai format: csv | xlsx)", kind=KIND)
    if fmt not in ("csv", "xlsx"):
        raise OperationError(f"read_ref format {fmt!r} không hỗ trợ", kind=KIND)
    return fmt


def read_table(ref: Any, params: dict, extra: dict) -> pd.DataFrame:
    """The table behind ``ref`` (caps + schema check). Public for the trial runner/tests."""
    from services.runtime.csv_io import read_csv_robust, read_excel_robust
    from services.runtime.object_refs import filename_of, read_ref_bytes

    if not isinstance(ref, str):
        raise OperationError("read_ref (table) cần đúng một tham chiếu tệp (chuỗi)", kind=KIND)
    max_rows = _int_param(params, "max_rows", DEFAULT_MAX_ROWS, MAX_ROWS_CEILING)
    fmt = _format(params, filename_of(ref))
    body = read_ref_bytes(ref, max_bytes=MAX_REF_BYTES, extra=extra, kind=KIND)
    try:
        if fmt == "csv":
            frame = read_csv_robust(io.BytesIO(body), max_rows=max_rows + 1)
        else:
            frame = read_excel_robust(io.BytesIO(body), max_rows=max_rows + 1,
                                      sheet_name=params.get("sheet") or 0)
    except Exception as exc:  # noqa: BLE001 — parse failure of an external file: our type
        raise OperationError(f"read_ref: không đọc được bảng ({type(exc).__name__})",
                             kind=KIND) from exc
    if len(frame) > max_rows:
        raise OperationError(f"read_ref: bảng có hơn {max_rows} dòng (giới hạn) — "
                             "không cắt bớt", kind=KIND)
    columns = params.get("columns")
    if not isinstance(columns, list) or not columns or not all(
            isinstance(c, str) and c for c in columns):
        raise OperationError("read_ref 'columns' phải là danh sách tên cột không rỗng",
                             kind=KIND)
    have = {str(c) for c in frame.columns}
    missing = [c for c in columns if c not in have]
    if missing:
        err = OperationError(f"read_ref: bảng thiếu cột {missing}", kind=KIND)
        err.available_columns = sorted(have)
        raise err
    return frame.reset_index(drop=True)


@register(KIND, accepted_content_kinds=frozenset({"table"}))
async def execute(params: dict, data: Any, ctx: OpContext) -> Any:
    content_kind = params.get("content_kind")
    if content_kind == "table":
        return read_table(data, params, ctx.extra)
    if content_kind == "document":
        from ._ref_document import read_document

        return read_document(data, params, ctx)
    raise OperationError("read_ref 'content_kind' phải là table hoặc document", kind=KIND)


__all__ = ["DEFAULT_MAX_ROWS", "MAX_REF_BYTES", "MAX_ROWS_CEILING", "execute", "read_table"]
