"""Spreadsheet (.xlsx) → canonical Markdown for the KB (generic, no per-file rules).

HR policy is often published as a workbook: free-text cells (a policy written
inside a sheet) or a header + rows table (allowance grids, Q&A lists). The
KB ingests Markdown, and its splitter keeps a Markdown table in ONE piece — a
900-row table would become one unsearchable chunk. So each row is rendered as
its own small block:

    ## <sheet name>
    ### <sheet> · dòng <n>            (one block per non-empty data row)
    - <header 1>: <value>
    - <header 2>: <value>

* The header row is the first row with ≥ 2 non-empty cells; a sheet with no
  such row (free text in column A) is rendered as paragraphs, one per row.
* Values are read with ``data_only=True`` (cached formula results, never the
  formula text). Empty cells are skipped; no value is invented or reformatted
  beyond ``str()`` + whitespace collapse (verbatim matters: the verifier and
  the FAQ gate compare numbers against this text).
* Hard caps (rows per sheet, total chars) fail LOUD with a Vietnamese message
  rather than silently truncating a policy.
"""
from __future__ import annotations

import io
import re
import zipfile
from typing import Any, Iterable

MAX_ROWS_PER_SHEET = 5000
MAX_TOTAL_CHARS = 2_000_000
_WS = re.compile(r"\s+")


class SheetParseError(ValueError):
    """The workbook could not be rendered (message is user-facing Vietnamese)."""

    def __init__(self, message: str, *, code: str) -> None:
        self.code = code
        super().__init__(message)


def _cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return _WS.sub(" ", str(value)).strip()


def _rows(ws: Any) -> Iterable[list[str]]:
    for row in ws.iter_rows(values_only=True):
        cells = [_cell(v) for v in row]
        while cells and not cells[-1]:
            cells.pop()
        if any(cells):
            yield cells


def _render_sheet(name: str, rows: list[list[str]]) -> list[str]:
    out = [f"## {name}"]
    header_idx = next((i for i, r in enumerate(rows) if sum(1 for c in r if c) >= 2), None)
    if header_idx is None:
        out.extend(" ".join(c for c in r if c) for r in rows)
        return out
    # Rows above the header (titles, "Ban hành kèm theo …") stay as paragraphs —
    # they usually carry the decision number and the effective date.
    out.extend(" ".join(c for c in r if c) for r in rows[:header_idx])
    header = rows[header_idx]
    labels = [h or f"Cột {i + 1}" for i, h in enumerate(header)]
    for n, row in enumerate(rows[header_idx + 1:], start=1):
        pairs = []
        for i, value in enumerate(row):
            if not value:
                continue
            label = labels[i] if i < len(labels) else f"Cột {i + 1}"
            pairs.append(f"- {label}: {value}")
        if pairs:
            out.append(f"### {name} · dòng {n}")
            out.extend(pairs)
    return out


def xlsx_to_markdown(content: bytes, filename: str = "") -> str:
    """Render every visible sheet; raise :class:`SheetParseError` on failure."""
    try:
        from openpyxl import load_workbook
        from openpyxl.utils.exceptions import InvalidFileException
    except ImportError as exc:  # pragma: no cover — openpyxl is a pinned dependency
        raise SheetParseError("Thiếu thư viện đọc Excel (openpyxl).", code="parse_failed") from exc
    try:
        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except (InvalidFileException, zipfile.BadZipFile, KeyError, OSError, ValueError) as exc:
        raise SheetParseError(
            f"Không đọc được tệp Excel {filename or ''}: {type(exc).__name__}.",
            code="parse_failed") from exc
    blocks: list[str] = []
    total = 0
    try:
        for ws in wb.worksheets:
            if getattr(ws, "sheet_state", "visible") != "visible":
                continue
            rows = []
            for row in _rows(ws):
                rows.append(row)
                if len(rows) > MAX_ROWS_PER_SHEET:
                    raise SheetParseError(
                        f"Sheet «{ws.title}» có hơn {MAX_ROWS_PER_SHEET} dòng — hãy tách tệp.",
                        code="oversize")
            if not rows:
                continue
            text = "\n\n".join(_render_sheet(ws.title, rows))
            total += len(text)
            if total > MAX_TOTAL_CHARS:
                raise SheetParseError("Tệp Excel quá lớn để nạp — hãy tách tệp.", code="oversize")
            blocks.append(text)
    finally:
        wb.close()
    return "\n\n".join(blocks).strip()


__all__ = ["MAX_ROWS_PER_SHEET", "MAX_TOTAL_CHARS", "SheetParseError", "xlsx_to_markdown"]
