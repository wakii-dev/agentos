"""Profile a spreadsheet and list its link rows (spec ``cowork-sheet-row-enrich`` H5).

Context tier of the harness: before a plan is shown, the person's file is described in
facts the plan can be grounded on — which sheet, where the header is, how many rows, what
each column holds and, for a column of links, which hosts they point at and which rows
are not a usable http(s) link. :func:`link_rows` then yields one ``{row_key, url}`` per
non-empty row of the chosen column; ``row_key = "r<excel_row>"`` is the SAME key the
write-back (``report_delivery.template_update``, H7) uses to find the row again.

* A cell's **hyperlink target wins over its text** — a list workbook often shows a label
  ("Xem bài") while the real URL is in the link.
* ``.xlsx`` is read with openpyxl (pandas drops hyperlinks); ``.csv``/``.tsv`` through the
  ONE shared reader ``csv_io.read_csv_robust`` (no hyperlinks there). The header row comes
  from the shared detector ``csv_io.detect_excel_header_row`` — the run readers' own.
* ``.xlsm`` (macros), legacy ``.xls``/``.xlsb``/``.ods``, and a workbook carrying
  drawings / charts / images — which openpyxl drops when the copy is re-saved — are refused
  with :class:`WorkbookUnsupportedError` (``ValueError``, ``code = "workbook_unsupported"``)
  so the write-back can never silently lose part of the person's file.

Pure bytes in, plain dicts out; the input bytes are never mutated.
"""

from __future__ import annotations

import io
import re
from collections import Counter
from datetime import date, datetime, time
from pathlib import PurePath
from typing import Any
from urllib.parse import urlsplit

from services.runtime.text_utils import alnum_key_vi

WORKBOOK_UNSUPPORTED = "workbook_unsupported"
_CSV_SUFFIXES = frozenset({".csv", ".tsv"})
_XLSX_SUFFIXES = frozenset({".xlsx"})
_ROW_KEY = re.compile(r"^r([1-9][0-9]*)$")


class WorkbookUnsupportedError(ValueError):
    """The file cannot be profiled / written back without loss (H5 ``workbook_unsupported``).

    ``str(exc)`` starts with the code so a caller that only sees the message still gets it."""

    code = WORKBOOK_UNSUPPORTED

    def __init__(self, reason: str):
        super().__init__(f"{WORKBOOK_UNSUPPORTED}: {reason}")
        self.reason = reason


def row_key(excel_row: int) -> str:
    """``r<n>`` for the 1-based Excel row ``n`` (H5/H7)."""
    return f"r{int(excel_row)}"


def parse_row_key(value: Any) -> int | None:
    """The Excel row of a ``r<n>`` key, or ``None`` when ``value`` is not one."""
    match = _ROW_KEY.match(str(value or "").strip())
    return int(match.group(1)) if match else None


def check_workbook_supported(data: bytes, label: str = "workbook") -> None:
    """Refuse a workbook whose re-save would lose content (macros, drawings, charts, images).

    Reuses the template writer's untrusted-bytes guard (zip-bomb bound + valid-zip check) —
    one implementation of the xlsx zip inspection."""
    from services.runtime.report_delivery.template_writer import (
        _DROPPED_PART_PREFIXES,
        MACRO_PART,
        TEMPLATE_MAX_BYTES,
        _zip_parts,
    )

    if len(data) > TEMPLATE_MAX_BYTES:
        raise WorkbookUnsupportedError(
            f"{label} vượt giới hạn {TEMPLATE_MAX_BYTES // (1024 * 1024)} MB")
    parts = _zip_parts(data, label)
    if MACRO_PART in parts:
        raise WorkbookUnsupportedError(f"{label} có macro (.xlsm) — chỉ hỗ trợ .xlsx")
    if any(part.startswith(_DROPPED_PART_PREFIXES) for part in parts):
        raise WorkbookUnsupportedError(
            f"{label} có hình ảnh/biểu đồ/shape — bản sao ghi lại sẽ làm mất chúng")


def profile_sheet(data: bytes, filename: str) -> dict[str, Any]:
    """Describe the first visible sheet of ``data`` (H5 shape)."""
    table = _open_table(data, filename, sheet=None)
    columns: list[dict[str, Any]] = []
    link_columns: list[dict[str, Any]] = []
    for name, cells in table["columns"].items():
        kinds = [_cell_kind(value) for _row, value in cells]
        filled = [kind for kind in kinds if kind != "empty"]
        kind = _column_kind(filled)
        columns.append({"name": name, "filled": len(filled), "kind": kind})
        if kind == "url":
            link_columns.append(_link_column(name, cells))
    return {
        "sheet": table["sheet"],
        "sheets": table["sheets"],
        "header_row": table["header_row"],
        "row_count": table["row_count"],
        "columns": columns,
        "link_columns": link_columns,
    }


def link_rows(
    data: bytes, filename: str, column: str, *, sheet: str | None = None,
) -> list[dict[str, str]]:
    """``[{row_key, url}]`` for every non-empty cell of ``column`` (hyperlink target first).

    A value that is not an http(s) URL is still returned, so the run can report that row as
    ``link_invalid`` instead of silently dropping it."""
    table = _open_table(data, filename, sheet=sheet)
    name = _match_header(column, list(table["columns"]))
    if name is None:
        raise ValueError(
            f"không có cột '{column}' trong bảng; cột hiện có: {', '.join(table['columns'])}")
    out: list[dict[str, str]] = []
    for row, value in table["columns"][name]:
        text = _text(value)
        if text:
            out.append({"row_key": row_key(row), "url": text})
    return out


def is_http_url(value: str) -> bool:
    """An absolute ``http``/``https`` URL with a host."""
    try:
        parts = urlsplit(str(value or "").strip())
    except ValueError:
        return False
    return parts.scheme.lower() in ("http", "https") and bool(parts.hostname)


# ── internals ────────────────────────────────────────────────────────────────────


def _open_table(data: bytes, filename: str, *, sheet: str | None) -> dict[str, Any]:
    """``{sheet, sheets, header_row, row_count, columns{name: [(excel_row, value)]}}``.

    ``value`` is the hyperlink target when the cell carries one, else the cell value."""
    suffix = PurePath(str(filename or "")).suffix.lower()
    if suffix in _CSV_SUFFIXES:
        return _csv_table(data)
    if suffix not in _XLSX_SUFFIXES:
        raise WorkbookUnsupportedError(
            f"định dạng '{suffix or filename}' chưa hỗ trợ — hãy lưu lại thành .xlsx hoặc .csv")
    return _xlsx_table(data, filename, sheet)


def _csv_table(data: bytes) -> dict[str, Any]:
    from services.runtime.csv_io import read_csv_robust

    frame = read_csv_robust(io.BytesIO(data), dtype=str)
    columns: dict[str, list[tuple[int, Any]]] = {}
    for position, name in enumerate(frame.columns):
        label = str(name).strip()
        if not label or label in columns:
            continue
        # Row 1 is the header line, so data row i (0-based) is line i + 2.
        columns[label] = [(index + 2, _none_if_nan(value))
                          for index, value in enumerate(frame.iloc[:, position].tolist())]
    rows = _non_empty_rows(columns)
    return {"sheet": None, "sheets": [], "header_row": 1, "row_count": len(rows),
            "columns": _only_rows(columns, rows)}


def _xlsx_table(data: bytes, filename: str, sheet: str | None) -> dict[str, Any]:
    from openpyxl import load_workbook

    from services.runtime.excel_sheets import list_sheets, resolve_configured_sheet

    label = PurePath(str(filename or "workbook")).name
    check_workbook_supported(data, label)
    sheets = list_sheets(data)
    visible = [item.name for item in sheets if item.visible]
    target = resolve_configured_sheet(sheets, sheet=sheet) if sheet else None
    if target is None:
        if not visible:
            raise ValueError(f"{label} không có sheet nào hiển thị")
        target = visible[0]
    header_row = sheet_header_row(data, target)
    workbook = load_workbook(io.BytesIO(data), data_only=True)
    try:
        worksheet = workbook[target]
        columns = sheet_columns(worksheet, header_row)
    finally:
        workbook.close()
    rows = _non_empty_rows(columns)
    return {"sheet": target, "sheets": visible, "header_row": header_row,
            "row_count": len(rows), "columns": _only_rows(columns, rows)}


def sheet_header_row(data: bytes, sheet: str) -> int:
    """1-based header row of ``sheet`` by the shared detector (last row of a multi-row header)."""
    from services.runtime.csv_io import detect_excel_header_row

    header = detect_excel_header_row(data, sheet_name=sheet)
    return (max(header) if isinstance(header, list) else int(header)) + 1


def sheet_columns(worksheet: Any, header_row: int) -> dict[str, list[tuple[int, Any]]]:
    """``{header text: [(excel_row, value)]}`` for the rows under ``header_row``."""
    headers: dict[str, int] = {}
    for cell in worksheet[header_row]:
        text = _text(cell.value)
        if text and text not in headers:
            headers[text] = cell.column
    last = int(worksheet.max_row or header_row)
    return {
        name: [(row, _cell_payload(worksheet.cell(row=row, column=col)))
               for row in range(header_row + 1, last + 1)]
        for name, col in headers.items()
    }


def _cell_payload(cell: Any) -> Any:
    link = getattr(cell, "hyperlink", None)
    target = getattr(link, "target", None) if link is not None else None
    if isinstance(target, str) and target.strip():
        return target.strip()
    return cell.value


def _non_empty_rows(columns: dict[str, list[tuple[int, Any]]]) -> set[int]:
    return {row for cells in columns.values() for row, value in cells if _text(value)}


def _only_rows(columns: dict[str, list[tuple[int, Any]]], rows: set[int]) -> dict[str, list]:
    return {name: [(row, value) for row, value in cells if row in rows]
            for name, cells in columns.items()}


def _cell_kind(value: Any) -> str:
    if value is None or (isinstance(value, str) and not value.strip()):
        return "empty"
    if isinstance(value, bool):
        return "text"
    if isinstance(value, (datetime, date, time)):
        return "date"
    if isinstance(value, (int, float)):
        return "number"
    text = str(value).strip()
    if is_http_url(text):
        return "url"
    if _NUMBER_TEXT.match(text):
        return "number"
    if _DATE_TEXT.match(text):
        return "date"
    return "text"


_NUMBER_TEXT = re.compile(r"^-?[0-9]+(?:[.,][0-9]+)?$")
#: Date texts a CSV carries: ``dd/mm/yyyy`` / ``yyyy-mm-dd``, optionally followed by a time.
_DATE_TEXT = re.compile(r"^(?:[0-9]{1,2}/[0-9]{1,2}/[0-9]{4}|[0-9]{4}-[0-9]{2}-[0-9]{2})(?:[ T][0-9]{1,2}:[0-9]{2}(?::[0-9]{2})?)?$")


def _column_kind(filled: list[str]) -> str:
    """Most frequent cell kind among the filled cells; a tie reads as ``text``."""
    if not filled:
        return "empty"
    ranked = Counter(filled).most_common()
    if len(ranked) > 1 and ranked[0][1] == ranked[1][1]:
        return "text"
    return ranked[0][0]


def _link_column(name: str, cells: list[tuple[int, Any]]) -> dict[str, Any]:
    hosts: Counter[str] = Counter()
    invalid: list[str] = []
    valid = 0
    for row, value in cells:
        text = _text(value)
        if not text:
            continue
        if is_http_url(text):
            valid += 1
            hosts[(urlsplit(text).hostname or "").lower()] += 1
        else:
            invalid.append(row_key(row))
    return {"name": name, "hosts": dict(hosts.most_common()), "valid": valid,
            "invalid_rows": invalid}


def _match_header(column: str, names: list[str]) -> str | None:
    """Exact header text, else the unique accent/case/spacing-folded match."""
    wanted = str(column or "").strip()
    if wanted in names:
        return wanted
    folded = [name for name in names if alnum_key_vi(name) == alnum_key_vi(wanted)]
    return folded[0] if len(folded) == 1 and alnum_key_vi(wanted) else None


def _text(value: Any) -> str:
    value = _none_if_nan(value)
    return "" if value is None else str(value).strip()


def _none_if_nan(value: Any) -> Any:
    if isinstance(value, float) and value != value:  # NaN
        return None
    return value


__all__ = [
    "WORKBOOK_UNSUPPORTED",
    "WorkbookUnsupportedError",
    "check_workbook_supported",
    "is_http_url",
    "link_rows",
    "parse_row_key",
    "profile_sheet",
    "row_key",
    "sheet_columns",
    "sheet_header_row",
]
