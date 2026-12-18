"""The look of the ticket dashboard's Excel files (spec insights-ticket-dashboard §Design 5):
palette, the shared cell styles, the header block, the list table and the print setup.

Styles are workbook-level NAMED styles registered ONCE (:func:`register`); a cell takes one by
name (``cell.style = name``), so a 20,000-row list never builds a font / fill / border per cell.
Every text a person or a ticket can influence goes through ``cell_safety.safe_text`` — in
:func:`put` here, or in the ``cell`` callback of :func:`write_table`. Needs openpyxl, so
callers import this module lazily (as ``tabular_export`` does).
"""
from __future__ import annotations

import textwrap
from datetime import datetime
from typing import Any, Callable, Sequence

from openpyxl.styles import Alignment, Border, Font, NamedStyle, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.properties import PageSetupProperties

from .insights_export_labels import Col, tone_of
from .report_delivery import tabular_export as tabular
from .report_delivery.cell_safety import safe_text

# ── palette ──────────────────────────────────────────────────────────────────
NAVY, INK, MUTED, LINK = "1F3A5F", "1F2937", "6B7280", "0563C1"
PANEL, LINE = "E8EEF6", "B7C0CC"
#: status cell colours: (fill, font)
TONE_COLOURS = {"ok": ("DCF3EC", "0F6B5C"), "warn": ("FCEFD2", "8A5300"),
                "error": ("FBE0E1", "A3262B"), "neutral": ("E8EAEE", "4B5563")}
#: chart colours: the line / marker of the line chart, the thin grid, one bar colour per tone
ACCENT, GRID = "3157D5", "D9D9D9"
CHART_TONES = {"ok": "2E9E6B", "warn": "E0A21B", "error": "D64545", "neutral": "8A94A6"}
DATETIME_FORMAT = "dd/mm/yyyy hh:mm"
INT_FORMAT, SIGNED_FORMAT, PCT_FORMAT = "#,##0", "+#,##0;-#,##0;0", "0.0%"
HEAD_ROW_HEIGHT = 30
#: Row height of one wrapped line (Calibri 10 ≈ 12.75 pt) and the padding of a multi-line row.
LINE_HEIGHT, HEIGHT_PAD = 13, 3
#: Calibri 10 fits about this many characters per column-width unit (the unit is a Calibri 11
#: digit); one character is kept free for the cell padding.
CHARS_PER_UNIT = 1.2

#: How many columns the header block of a list spans at most.
META_COLS = 6
#: Footer and margins (inches) of both files.
FOOTER = "Trang &P / &N"
MARGINS = {"left": 0.4, "right": 0.4, "top": 0.5, "bottom": 0.65, "header": 0.25, "footer": 0.3}


def _font(**kw: Any) -> Font:
    return Font(name="Calibri", size=kw.pop("size", 10), color=kw.pop("color", INK), **kw)


def _named() -> list[NamedStyle]:
    side = Side(style="thin", color=LINE)
    box = Border(left=side, right=side, top=side, bottom=side)
    top, mid = Alignment(vertical="top"), Alignment(vertical="center")
    wrap = Alignment(vertical="top", wrap_text=True)
    right = Alignment(vertical="top", horizontal="right")

    def make(name: str, font: Font, *, align: Alignment = top, border: Border | None = None,
             background: str | None = None, fmt: str = "General") -> NamedStyle:
        shade = PatternFill("solid", fgColor=background) if background else PatternFill()
        return NamedStyle(name=name, font=font, alignment=align, number_format=fmt,
                          border=border or Border(), fill=shade)

    out = [
        make("ix_title", _font(size=16, bold=True, color=NAVY), align=mid),
        make("ix_meta_key", _font(bold=True, color=MUTED), align=wrap),
        make("ix_meta_text", _font(), align=wrap),
        make("ix_meta_int", _font(bold=True), align=Alignment(vertical="top", horizontal="left"),
             fmt=INT_FORMAT),
        make("ix_meta_dt", _font(), align=Alignment(vertical="top", horizontal="left"),
             fmt=DATETIME_FORMAT),
        make("ix_meta_note", _font(italic=True, color=MUTED), align=wrap),
        make("ix_section", _font(size=12, bold=True, color=NAVY), align=mid, background=PANEL),
        make("ix_head", _font(bold=True, color="FFFFFF"),
             align=Alignment(vertical="center", horizontal="center", wrap_text=True),
             border=box, background=NAVY),
        make("ix_text", _font(), border=box), make("ix_wrap", _font(), align=wrap, border=box),
        make("ix_int", _font(), align=right, border=box, fmt=INT_FORMAT),
        make("ix_signed", _font(), align=right, border=box, fmt=SIGNED_FORMAT),
        make("ix_pct", _font(), align=right, border=box, fmt=PCT_FORMAT),
        make("ix_dt", _font(), align=Alignment(vertical="top", horizontal="left"), border=box,
             fmt=DATETIME_FORMAT),
        make("ix_link", _font(color=LINK, underline="single"), border=box),
        make("ix_note", _font(italic=True, color=MUTED), align=wrap, border=box),
        make("ix_total_text", _font(bold=True), align=wrap, border=box, background=PANEL),
        make("ix_total_int", _font(bold=True), align=right, border=box, background=PANEL,
             fmt=INT_FORMAT),
        make("ix_total_pct", _font(bold=True), align=right, border=box, background=PANEL,
             fmt=PCT_FORMAT)]
    for tone, (background, colour) in TONE_COLOURS.items():
        out.append(make(f"ix_status_{tone}", _font(bold=True, color=colour),
                        align=Alignment(vertical="top", horizontal="center", wrap_text=True),
                        border=box, background=background))
    return out


def register(workbook: Any) -> None:
    """Add the shared named styles to ``workbook`` (once per workbook)."""
    for style in _named():
        workbook.add_named_style(style)


# ── cells ────────────────────────────────────────────────────────────────────

def put(ws: Any, row: int, column: int, value: Any, style: str) -> Any:
    """One cell: text goes through ``safe_text``; the value is set BEFORE the style (a datetime
    would otherwise reset the number format)."""
    cell = ws.cell(row=row, column=column, value=safe_text(value) if isinstance(value, str)
                   else value)
    cell.style = style
    return cell


def put_merged(ws: Any, row: int, first: int, last: int, value: Any, style: str) -> Any:
    """:func:`put` over columns ``first``..``last`` (merged after styling so the border holds)."""
    cell = put(ws, row, first, value, style)
    if last > first:
        ws.merge_cells(start_row=row, start_column=first, end_row=row, end_column=last)
    return cell


def naive_local(value: Any) -> datetime | None:
    """A timestamp as naive business-local time (openpyxl cannot write tz-aware); else ``None``."""
    local = tabular.local_time(value)
    return local.replace(tzinfo=None) if local else None


def set_widths(ws: Any, widths: Sequence[int]) -> None:
    for index, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(index)].width = width


def chars_between(ws: Any, first: int, last: int) -> int:
    """Characters that fit across columns ``first``..``last`` (their set widths)."""
    return int(sum(ws.column_dimensions[get_column_letter(c)].width or 8.43
                   for c in range(first, last + 1)))


def chars_per_line(width: float) -> int:
    """Characters of Calibri 10 that fit one line of a column ``width`` units wide."""
    return max(1, int(width * CHARS_PER_UNIT) - 1)


def text_lines(text: str, width: float) -> int:
    """Lines ``text`` takes wrapped in ``width`` column-width units (word wrap, a word longer
    than a line is broken); never fewer than the real count, so a wrapped text is not cut."""
    per_line = chars_per_line(width)
    lines = 0
    for part in text.split("\n"):
        if len(part) <= per_line:
            lines += 1
        else:
            wrapped = textwrap.wrap(part, per_line, break_long_words=True,
                                    break_on_hyphens=False)
            lines += max(1, len(wrapped))
    return lines


def set_height(ws: Any, row: int, lines: int) -> None:
    """An explicit height for a row that needs 2+ lines; a one-line row keeps the default."""
    if lines > 1:
        ws.row_dimensions[row].height = LINE_HEIGHT * lines + HEIGHT_PAD


def fit_height(ws: Any, row: int, text: str, width: float) -> None:
    """A row height for ``text`` wrapped in ``width`` column-width units (merged cells do not
    auto-fit); ``width`` is what :func:`chars_between` returns."""
    set_height(ws, row, text_lines(text, width))


# ── the header block of a one-list file ──────────────────────────────────────

def write_meta(ws: Any, title: str, items: Sequence[tuple[str, Any, str]], last: int) -> int:
    """Title on row 1, then one ``(label, value, style)`` row each, across columns 1..``last``;
    text values are merged to the right edge and the row grows to fit them. Returns the next
    free row."""
    put_merged(ws, 1, 1, last, title, "ix_title")
    ws.row_dimensions[1].height = 28
    row = 2
    for label, value, style in items:
        put(ws, row, 1, label, "ix_meta_key")
        if isinstance(value, str):
            put_merged(ws, row, 2, last, value, style)
            fit_height(ws, row, value, chars_between(ws, 2, last))
        else:
            put(ws, row, 2, value, style)
        row += 1
    return row


# ── the list table ───────────────────────────────────────────────────────────

_KIND_STYLE = {"text": "ix_text", "wrap": "ix_wrap", "dt": "ix_dt"}
#: Column kinds whose cell wraps: they set the height of their row.
_WRAPPED = frozenset({"wrap", "status"})


def write_table(ws: Any, top: int, columns: Sequence[Col], rows: Sequence[dict],
                cell: Callable[[dict, str], Any]) -> int:
    """Heading on row ``top`` and one line per row below it; returns the last used row.
    ``cell(row, key)`` renders a value (text already guarded by ``safe_text``). A row whose
    wrapped columns need 2+ lines gets an explicit height (computed from the column widths);
    a column with a ``link`` key becomes a Jira link, ``http(s)`` only (the
    ``tabular.hyperlink`` rule)."""
    for index, col in enumerate(columns, start=1):
        put(ws, top, index, col.header, "ix_head")
    ws.row_dimensions[top].height = HEAD_ROW_HEIGHT
    styles = [_KIND_STYLE.get(col.kind, "ix_text") for col in columns]
    for row_no, row in enumerate(rows, start=top + 1):
        lines = 1
        for index, col in enumerate(columns, start=1):
            value = cell(row, col.key)
            target = ws.cell(row=row_no, column=index, value=value)
            target.style = (f"ix_status_{tone_of(row.get('state'))}" if col.kind == "status"
                            else styles[index - 1])
            if col.kind in _WRAPPED and isinstance(value, str):
                lines = max(lines, text_lines(value, col.width))
        set_height(ws, row_no, lines)
    last = top + len(rows)
    for index, col in enumerate(columns, start=1):
        if col.link:
            # ``tabular.hyperlink`` counts rows from 2: pad so its row i is this sheet's row i
            tabular.hyperlink(ws, index, col.link, [{}] * (top - 1) + list(rows))
            for row_no in range(top + 1, last + 1):
                target = ws.cell(row=row_no, column=index)
                if target.hyperlink:
                    target.style = "ix_link"
    return last


# ── sheet setup ──────────────────────────────────────────────────────────────

def finish(ws: Any, *, freeze: str, print_titles: str | None = None,
           filter_ref: str | None = None) -> None:
    """Gridlines off, frozen panes, optional auto filter, landscape fit to one page wide with
    the heading row repeated on every printed page, small margins and a "Trang x / y" footer."""
    ws.sheet_view.showGridLines = False
    ws.freeze_panes = freeze
    if filter_ref:
        ws.auto_filter.ref = filter_ref
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr = PageSetupProperties(fitToPage=True)
    for side, inches in MARGINS.items():
        setattr(ws.page_margins, side, inches)
    ws.oddFooter.center.text = FOOTER
    if print_titles:
        ws.print_title_rows = print_titles


__all__ = ["DATETIME_FORMAT", "META_COLS", "chars_between", "chars_per_line", "finish",
           "fit_height", "naive_local", "put", "put_merged", "register", "set_height",
           "set_widths", "text_lines", "write_meta", "write_table"]
