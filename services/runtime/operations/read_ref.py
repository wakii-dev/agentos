"""``read_ref`` operation — an object-store REF an MCP tool returned → a table or a document.

Factory S2b (P1 debt of S2a). Harness: **Context** (a later step gets the REAL rows / text
the tool wrote, not a string it cannot use) · **Validation** (caps + schema fail loud) ·
**Security** (one object-store door, platform bucket only, no row/text in logs). The I/O
boundary of the ``fetch`` family, next to ``fetch`` itself: it reads ONLY the platform's own
object store, never an external system (an MCP read stays ``fetch`` + ``source: mcp``).

Params::

    {"content_kind": "table" | "document" | "header",
     # table
     "format": "auto" | "csv" | "xlsx",   # auto = from the key's extension
     "columns": [name, …],                # schema check: every name must be a column
     "max_rows": int,                     # ≤ MAX_ROWS_CEILING; more rows ⇒ refuse
     "sheet": str,                        # workbook sheet (default: the first)
     # document | header
     "max_files": int,                    # ≤ MAX_FILES_CEILING attachments
     # header
     "sample_rows": int}                  # 0..MAX_SAMPLE_ROWS data rows per file (default 0)

Input (``input_ref``): a ref string; for ``document`` also an attachment object
``{ref, mime?}``, or a LIST of refs / attachment objects (a records list arrives as a frame
with a ``ref`` column — the interpreter's records seam — and is read the same way).

* **table** — the bytes go through the canonical reader ``services/runtime/csv_io.py``
  (``read_csv_robust`` / ``read_excel_robust``, rules §6.4). More than ``max_rows`` rows,
  a missing declared column, an unknown format ⇒ :class:`OperationError` (never a silently
  truncated or reshaped table).
* **document** — ``operations/_ref_document.py``: text layer first, the KB OCR path for the
  pages without one (vision tier through the gateway), page/region anchors.
* **header** (spec ams-sr-data-export R-4) — only the COLUMN NAMES of one or more
  spreadsheet files (a template the requester attached): ``{"columns": [union, first-seen
  order], "files": [{"name", "columns"}]}``; by default no data row leaves the op. Opt-in
  ``sample_rows`` = N (0..``MAX_SAMPLE_ROWS``, more ⇒ refuse; owner 2026-12-17, the W7 approval
  mail shows the template's data) adds per file ``rows``: the first N rows having at least one
  non-empty cell, aligned to that file's ``columns``, as display text (Excel date → dd/mm/yyyy,
  ``12.0`` → ``12``, empty/NaN → ``""``, each cell capped at ``SAMPLE_CELL_CHARS``). Same reader
  (``csv_io``: CSV delimiter/encoding detection, Excel title rows above the header), same
  size cap. A file item is a ref, ``{ref, mime?}``, or ``{text, filename?}`` (a CSV a tool
  answered as text). A file that is not a spreadsheet, does not parse, or has no named
  column ⇒ :class:`OperationError` whose message starts with ``[table_unreadable]`` (the
  file's fault — a ``for_each`` item report keeps that code); a store failure has no code.

Every object is read size-capped (``MAX_REF_BYTES``) through ``object_refs.read_ref_bytes``.
"""
from __future__ import annotations

import io
import re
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
#: ``header``: rows parsed under the header (CSV delimiter scoring); never returned.
HEADER_SAMPLE_ROWS = 50
#: ``header`` opt-in data rows: hard ceiling per file, rows scanned to find them, cell cap.
MAX_SAMPLE_ROWS = 50
SAMPLE_SCAN_ROWS = 2000
SAMPLE_CELL_CHARS = 200
#: Stable cause code at the head of a ``header`` refusal about the FILE itself.
TABLE_UNREADABLE = "table_unreadable"
_MIME_FORMAT = {"text/csv": "csv", "text/plain": "csv", "text/tab-separated-values": "csv",
                "application/vnd.ms-excel": "xlsx",
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "xlsx"}
_UNNAMED = re.compile(r"^Unnamed: \d+(_level_\d+)?$")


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


def _unreadable(message: str) -> OperationError:
    return OperationError(f"read_ref (header): [{TABLE_UNREADABLE}] {message}", kind=KIND)


def _header_items(data: Any) -> list[tuple[str | None, str | None, str, str]]:
    """``[(ref, text, name, mime)]`` from a ref / ``{ref, mime?}`` / ``{text, filename?}`` /
    a list of them / a records frame (the interpreter's records seam)."""
    from services.runtime.object_refs import filename_of

    if isinstance(data, pd.DataFrame):
        data = data.to_dict("records")
    out = []
    for item in data if isinstance(data, list) else [data]:
        item = {"ref": item} if isinstance(item, str) else item
        if not isinstance(item, dict):
            raise OperationError("read_ref (header): mỗi tệp phải là chuỗi tham chiếu, "
                                 "{ref, mime} hoặc {text, filename}", kind=KIND)
        ref, text = item.get("ref"), item.get("text")
        ref = ref if isinstance(ref, str) and ref else None
        text = text if isinstance(text, str) and ref is None else None
        if ref is None and text is None:
            raise OperationError("read_ref (header): tệp không có tham chiếu (ref) hay nội "
                                 "dung chữ (text)", kind=KIND)
        given = item.get("filename") or item.get("name")
        name = given if isinstance(given, str) and given else (
            filename_of(ref) if ref else "")
        mime = item.get("mime") or item.get("mime_type")
        out.append((ref, text, name, mime if isinstance(mime, str) else ""))
    if not out:
        raise OperationError("read_ref (header): không có tệp nào", kind=KIND)
    return out


def _header_format(params: dict, name: str, mime: str, is_text: bool) -> str:
    fmt = params.get("format") or "auto"
    if fmt not in ("auto", "csv", "xlsx"):
        raise OperationError(f"read_ref format {fmt!r} không hỗ trợ", kind=KIND)
    if fmt == "auto":
        low = name.lower()
        fmt = ("csv" if low.endswith(_CSV) else "xlsx" if low.endswith(_XLSX)
               else _MIME_FORMAT.get(mime.split(";", 1)[0].strip().lower(), ""))
        fmt = "csv" if is_text and not fmt else fmt
    if not fmt:
        raise _unreadable("tệp không phải bảng tính (csv, xlsx, xls)")
    if fmt == "xlsx" and is_text:
        raise _unreadable("nội dung chữ không phải tệp Excel")
    return fmt


def _header_frame(body: bytes, fmt: str, params: dict, rows: int, native: bool):
    from services.runtime.csv_io import read_csv_robust, read_excel_robust

    try:
        if fmt == "csv":
            return read_csv_robust(io.BytesIO(body), max_rows=rows, dtype=str)
        return read_excel_robust(io.BytesIO(body), max_rows=rows,
                                 dtype=None if native else str,
                                 sheet_name=params.get("sheet") or 0)
    except Exception as exc:  # noqa: BLE001 — parse failure of an external file: our type
        raise _unreadable(f"không đọc được bảng ({type(exc).__name__})") from exc

def _named(frame) -> list[tuple[int, str]]:
    names = [str(c).strip() for c in frame.columns]
    return [(i, n) for i, n in enumerate(names) if n and not _UNNAMED.match(n)]

def _header_columns(body: bytes, fmt: str, params: dict) -> list[str]:
    return [n for _i, n in _named(_header_frame(body, fmt, params, HEADER_SAMPLE_ROWS, False))]

def _cell_text(value: Any) -> str:
    import datetime as dt

    if value is None or (not isinstance(value, str) and pd.isna(value)):
        return ""
    if isinstance(value, (pd.Timestamp, dt.datetime)):
        text = value.strftime("%d/%m/%Y")
        if (value.hour, value.minute, value.second) != (0, 0, 0):
            text += value.strftime(" %H:%M:%S")
    elif isinstance(value, dt.date):
        text = value.strftime("%d/%m/%Y")
    elif isinstance(value, float) and value.is_integer():
        text = str(int(value))
    else:
        text = str(value)
    return text.strip()[:SAMPLE_CELL_CHARS]

def _sample_rows(body: bytes, fmt: str, params: dict, columns: list[str], n: int) -> list:
    frame = _header_frame(body, fmt, params, SAMPLE_SCAN_ROWS, True)
    named = _named(frame)
    if [c for _i, c in named] != columns:  # the native read must see the same header
        raise _unreadable("dòng tiêu đề đọc hai lần không khớp")
    rows: list[list[str]] = []
    for record in frame.itertuples(index=False, name=None):
        cells = [_cell_text(record[i]) for i, _c in named]
        if any(cells):
            rows.append(cells)
            if len(rows) >= n:
                break
    return rows

def read_header(data: Any, params: dict, extra: dict) -> dict:
    """Column names of the spreadsheet file(s) behind ``data`` — the union in first-seen
    order plus each file's own; data rows only on opt-in ``sample_rows``. Public for the trial runner/tests."""
    from services.runtime.object_refs import read_ref_bytes

    from ._ref_document import MAX_FILES_CEILING, MAX_FILES_DEFAULT

    max_files = _int_param(params, "max_files", MAX_FILES_DEFAULT, MAX_FILES_CEILING)
    sample = params.get("sample_rows", 0)
    if isinstance(sample, bool) or not isinstance(sample, int) or not 0 <= sample <= MAX_SAMPLE_ROWS:
        raise OperationError(f"read_ref 'sample_rows' phải là số nguyên 0..{MAX_SAMPLE_ROWS}",
                             kind=KIND)
    items = _header_items(data)
    if len(items) > max_files:
        raise OperationError(f"read_ref (header): {len(items)} tệp, vượt giới hạn "
                             f"{max_files}", kind=KIND)
    union: list[str] = []
    files = []
    for ref, text, name, mime in items:
        fmt = _header_format(params, name, mime, text is not None)
        if text is not None:
            body = text.encode("utf-8")
            if len(body) > MAX_REF_BYTES:
                raise _unreadable(f"tệp vượt giới hạn {MAX_REF_BYTES} byte")
        else:
            body = read_ref_bytes(ref, max_bytes=MAX_REF_BYTES, extra=extra, kind=KIND)
        columns = _header_columns(body, fmt, params)
        if not columns:
            raise _unreadable("không thấy dòng tiêu đề có tên cột")
        entry: dict = {"name": name, "columns": columns}
        if sample:
            entry["rows"] = _sample_rows(body, fmt, params, columns, sample)
        files.append(entry)
        union.extend(c for c in columns if c not in union)
    return {"columns": union, "files": files}


@register(KIND, accepted_content_kinds=frozenset({"table"}))
async def execute(params: dict, data: Any, ctx: OpContext) -> Any:
    content_kind = params.get("content_kind")
    if content_kind == "table":
        return read_table(data, params, ctx.extra)
    if content_kind == "document":
        from ._ref_document import read_document

        return read_document(data, params, ctx)
    if content_kind == "header":
        return read_header(data, params, ctx.extra)
    raise OperationError("read_ref 'content_kind' phải là table, document hoặc header",
                         kind=KIND)


__all__ = ["DEFAULT_MAX_ROWS", "HEADER_SAMPLE_ROWS", "MAX_REF_BYTES", "MAX_ROWS_CEILING",
           "MAX_SAMPLE_ROWS", "TABLE_UNREADABLE", "execute", "read_header", "read_table"]
