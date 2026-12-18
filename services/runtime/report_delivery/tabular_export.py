"""Shared builders of a tabular export — ``csv`` bytes and ``xlsx`` sheets (spec
work-intake S0 / AD-2, extracted from ``feedback/export.py``, platform-feedback R-22..R-26).

The COLUMNS and the cell rendering belong to each export module (feedback, work intake…);
this module owns only the shape every export shares:

* :func:`csv_bytes` — header row + one line per row, UTF-8 with BOM (Excel on Windows
  reads Vietnamese right);
* :func:`append_sheet` — header row + one line per row on a workbook sheet, and the listed
  link columns made clickable (:func:`hyperlink`: ``http(s)`` only — a ``javascript:`` or
  ``file:`` value stays plain text);
* :func:`new_workbook` / :func:`workbook_bytes` — openpyxl imported lazily;
* :data:`BUSINESS_TZ` / :func:`local_time` — timestamps rendered in business-local time.

A ``cell(row, key)`` callback renders each value; every text cell of a caller goes through
the ONE spreadsheet guard ``cell_safety.safe_text`` there (formula trigger ⇒ ``'``).
"""
from __future__ import annotations

import csv
import io
from datetime import datetime
from typing import Any, Callable, Iterable, Sequence
from zoneinfo import ZoneInfo

#: ``(header, row key)`` pairs, in column order.
Columns = Sequence[tuple[str, str]]
#: ``cell(row, key)`` → the value written to the cell.
CellFn = Callable[[dict, str], Any]

#: Timestamps are rendered in the business time zone (openpyxl cannot write tz-aware).
BUSINESS_TZ = ZoneInfo("Asia/Ho_Chi_Minh")

_LINK_SCHEMES = ("https://", "http://")
#: The look of a link cell (Excel's own "Hyperlink" blue, underlined).
LINK_COLOR = "0563C1"


def local_time(value: Any) -> datetime | None:
    """A ``datetime`` / ISO string → business-local time (naive values kept as given);
    anything else ⇒ ``None``."""
    if isinstance(value, datetime):
        return value.astimezone(BUSINESS_TZ) if value.tzinfo else value
    if isinstance(value, str) and value:
        return local_time(datetime.fromisoformat(value))
    return None


def csv_bytes(columns: Columns, rows: Iterable[dict], cell: CellFn) -> bytes:
    """Header + rows as CSV; UTF-8 with BOM."""
    buf = io.StringIO(newline="")
    writer = csv.writer(buf)
    writer.writerow([header for header, _ in columns])
    for row in rows:
        writer.writerow([cell(row, key) for _, key in columns])
    return buf.getvalue().encode("utf-8-sig")


def hyperlink(ws: Any, column: int, url_key: str, rows: Sequence[dict]) -> None:
    """Make column ``column`` (1-based) clickable for rows 2.. = ``rows``; the cell text
    stays the URL, in the look of a link (blue, underlined, the cell's own font otherwise).
    Only ``http(s)`` URLs become links."""
    from openpyxl.styles import Font

    for i, row in enumerate(rows, start=2):
        url = row.get(url_key)
        if isinstance(url, str) and url.startswith(_LINK_SCHEMES):
            cell = ws.cell(row=i, column=column)
            cell.hyperlink = url
            font = cell.font
            cell.font = Font(name=font.name, sz=font.sz, b=font.b, i=font.i, color=LINK_COLOR,
                             u="single")


def append_sheet(workbook: Any, title: str, columns: Columns, rows: Sequence[dict],
                 cell: CellFn, *, links: Iterable[str] = (), first: bool = False) -> Any:
    """Write one sheet (``first`` = reuse the workbook's initial sheet) and return it.
    ``links`` = row keys whose column becomes clickable (the key must be a column)."""
    ws = workbook.active if first else workbook.create_sheet(title)
    ws.title = title
    keys = [key for _, key in columns]
    ws.append([header for header, _ in columns])
    for row in rows:
        ws.append([cell(row, key) for key in keys])
    for key in links:
        hyperlink(ws, keys.index(key) + 1, key, rows)
    return ws


def new_workbook() -> Any:
    from openpyxl import Workbook

    return Workbook()


def workbook_bytes(workbook: Any) -> bytes:
    buf = io.BytesIO()
    workbook.save(buf)
    return buf.getvalue()


__all__ = ["BUSINESS_TZ", "CellFn", "Columns", "LINK_COLOR", "append_sheet", "csv_bytes",
           "hyperlink", "local_time", "new_workbook", "workbook_bytes"]
