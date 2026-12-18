"""The sheet "Tổng quan" of the ticket dashboard's whole-screen Excel file (spec
insights-ticket-dashboard §Design 5, R-7): the NUMBERS of the screen and nothing else — no raw
ticket / reminder / approval row.

Every number is the one ``insights_tickets.summary_of`` returned (never counted again here);
the difference, the % change and the share are derived from those numbers only. A block the
department did not configure says "Chưa cấu hình"; a reminder point where no scan ran is
EMPTY with the note "Không có lượt quét" (never 0) and the line chart leaves a gap there. Two native charts sit
RIGHT of the tables (columns J and beyond; the tables use A..G, a hidden column H holds the
short labels of the line chart), so no chart covers a cell with content. Every table ends at
the right edge of its section band (column G). Needs openpyxl, so callers import this module
lazily.
"""
from __future__ import annotations

import math
from datetime import date
from typing import Any, Iterable

from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.chart.axis import ChartLines
from openpyxl.chart.label import DataLabelList
from openpyxl.chart.marker import DataPoint, Marker
from openpyxl.chart.shapes import GraphicalProperties
from openpyxl.chart.text import RichText
from openpyxl.drawing.line import LineProperties
from openpyxl.drawing.text import (CharacterProperties, Paragraph, ParagraphProperties,
                                   RichTextProperties)
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.pagebreak import Break

from . import insights_export_style as sx
from .insights_export_labels import (HOW_ALL, HOW_APPROVAL_ALL, HOW_AUTO, HOW_HUMAN, NOT_FINISHED,
                                     STATUS_HOW, STATUS_LABELS, bucket_short, bucket_text,
                                     date_range, tone_of, type_label)
from .insights_tickets import TOP_TYPES, Snapshot

REPORT_TITLE = "Tổng quan ticket"
NOT_CONFIGURED = "Chưa cấu hình"
NO_SCAN = "Không có lượt quét"
NEW = "mới"
WIDTHS = (42, 14, 14, 14, 14, 14, 30)   # columns A..G: every table lives here
LAST = len(WIDTHS)
#: Column H holds the SHORT axis labels of the line chart ("16/12"); it is hidden, so the chart
#: draws hidden cells too (``visible_cells_only = False``).
LABEL_COLUMN = 8
GAP_COLUMN, CHART_COLUMN = "I", "J"      # a narrow gap, then the charts, right of the tables
CHART_SIZE_CM = (18, 8)
#: Rows a chart occupies (8 cm of 14 pt rows, with a margin): the next chart starts below it.
CHART_ROWS = 18
#: Chart look: grid 0.5 pt, series line 2 pt (EMU), marker size (a long period gets a small one
#: so a point between two gaps stays visible without crowding), labels per axis at most.
GRID_WIDTH_EMU, LINE_WIDTH_EMU = 6350, 25400
MARKER_SIZE, SMALL_MARKER_SIZE, LONG_PERIOD = 6, 3, 31
MAX_LABELS = 16
LABEL_FONT_SIZE = 900                    # 1/100 pt
PERIOD_NOTE = "Ngày lịch giờ Việt Nam, gồm hôm nay; kỳ trước dài bằng kỳ này, liền trước nó."
PERIOD_HEAD = ("Kỳ này", "Kỳ trước")


def share(count: int, total: int) -> float | None:
    """``count`` as a share of ``total`` (``None`` when there is no total)."""
    return count / total if total else None


def pct_change(current: int, previous: int) -> float | str:
    """% change from ``previous`` to ``current``; from 0 to something is "mới", never ∞."""
    if previous == 0:
        return NEW if current > 0 else 0.0
    return (current - previous) / previous


class _Sheet:
    """A row cursor over the sheet: sections, headings, lines, notes."""

    def __init__(self, ws: Any) -> None:
        self.ws, self.row, self.chart_row = ws, 1, 1

    def width(self, first: int, last: int = LAST) -> int:
        return sx.chars_between(self.ws, first, last)

    def section(self, title: str, note: str = "") -> int:
        """A coloured title row (and a how-it-is-counted note); returns the title's row."""
        start = self.row
        sx.put_merged(self.ws, start, 1, LAST, title, "ix_section")
        self.ws.row_dimensions[start].height = 20
        self.row += 1
        if note:
            sx.put_merged(self.ws, self.row, 1, LAST, note, "ix_meta_note")
            sx.fit_height(self.ws, self.row, note, self.width(1))
            self.row += 1
        return start

    def message(self, text: str) -> None:
        sx.put_merged(self.ws, self.row, 1, LAST, text, "ix_note")
        self.row += 1

    def heading(self, labels: Iterable[str], *, wide_last: bool = False) -> None:
        labels = list(labels)
        for index, text in enumerate(labels, start=1):
            end = LAST if wide_last and index == len(labels) else index
            sx.put_merged(self.ws, self.row, index, end, text, "ix_head")
        self.ws.row_dimensions[self.row].height = sx.HEAD_ROW_HEIGHT
        self.row += 1

    def line(self, cells: list[tuple[Any, str]], *, wide_last: bool = False) -> int:
        """One table row of ``(value, style)``; ``wide_last`` merges the last cell to column G."""
        row = self.row
        for index, (value, style) in enumerate(cells, start=1):
            if wide_last and index == len(cells):
                sx.put_merged(self.ws, row, index, LAST, value, style)
                sx.fit_height(self.ws, row, str(value or ""), self.width(index))
            else:
                sx.put(self.ws, row, index, value, style)
        self.row += 1
        return row

    def blank(self) -> None:
        self.row += 1

    def chart_anchor(self, at: int) -> str:
        """Where a chart whose block starts at row ``at`` goes: not over the previous chart."""
        row = max(at, self.chart_row)
        self.chart_row = row + CHART_ROWS
        return f"{CHART_COLUMN}{row}"


# ── charts ───────────────────────────────────────────────────────────────────

def label_skip(points: int) -> int:
    """``tickLblSkip`` for ``points`` categories: at most :data:`MAX_LABELS` labels, and the LAST
    point labelled too (``(points - 1) % skip == 0``) when such a skip is near the minimum, else
    the skip whose last label is closest to the last point."""
    if points <= MAX_LABELS:
        return 1
    base = math.ceil(points / MAX_LABELS)
    for skip in range(base, 2 * base + 1):
        if (points - 1) % skip == 0:
            return skip
    return min(range(base, 2 * base + 1), key=lambda skip: (points - 1) % skip)


def _titled(chart: Any, title: str) -> None:
    """A title ABOVE the plot: openpyxl leaves ``overlay`` unset, which Excel draws over it."""
    chart.title = title
    chart.title.overlay = False


def _light_grid() -> ChartLines:
    """Thin light-grey grid lines (the default is black)."""
    return ChartLines(spPr=GraphicalProperties(
        ln=LineProperties(solidFill=sx.GRID, w=GRID_WIDTH_EMU)))


def _horizontal_labels() -> RichText:
    """Axis text that is never rotated."""
    font = CharacterProperties(sz=LABEL_FONT_SIZE)
    return RichText(bodyPr=RichTextProperties(rot=0, vert="horz"),
                    p=[Paragraph(pPr=ParagraphProperties(defRPr=font), endParaRPr=font)])


def _bar_chart(ws: Any, first: int, last: int, anchor: str, tones: list[str]) -> None:
    """Status groups: one bar per group (``A`` = names, ``B`` = counts), in table order, each in
    the colour of its status tone (``tones[i]`` for the i-th group)."""
    chart = BarChart()
    chart.type = "bar"
    _titled(chart, "Trạng thái ticket")
    chart.legend = None
    chart.varyColors = False   # absent = Excel varies colours; the colours below are explicit
    chart.add_data(Reference(ws, min_col=2, min_row=first, max_row=last), titles_from_data=False)
    chart.set_categories(Reference(ws, min_col=1, min_row=first, max_row=last))
    series = chart.series[0]
    series.invertIfNegative = False
    series.graphicalProperties.solidFill = sx.CHART_TONES["neutral"]
    series.dPt = [DataPoint(idx=index, invertIfNegative=False,
                            spPr=GraphicalProperties(solidFill=sx.CHART_TONES[tone]))
                  for index, tone in enumerate(tones)]
    chart.x_axis.scaling.orientation = "maxMin"   # first group on top, as in the table
    chart.y_axis.crosses = "max"                  # keeps the value axis at the bottom
    chart.y_axis.majorGridlines = _light_grid()
    chart.x_axis.delete = False
    chart.y_axis.delete = False
    chart.dataLabels = DataLabelList(showVal=True, showSerName=False, showCatName=False,
                                     showLegendKey=False, showPercent=False)
    chart.width, chart.height = CHART_SIZE_CM
    ws.add_chart(chart, anchor)


def _line_chart(ws: Any, first: int, last: int, anchor: str) -> None:
    """Reminders: tickets per point (``B`` = number or EMPTY, never 0) with a GAP where blank;
    short horizontal labels from the hidden column ``H``, one colour, small markers."""
    points = last - first + 1
    chart = LineChart()
    _titled(chart, "Nhắc ticket im lặng")
    chart.legend = None
    chart.varyColors = False   # absent = Excel gives every segment and marker its own colour
    chart.add_data(Reference(ws, min_col=2, min_row=first, max_row=last), titles_from_data=False)
    chart.set_categories(Reference(ws, min_col=LABEL_COLUMN, min_row=first, max_row=last))
    chart.visible_cells_only = False   # the labels sit in a hidden column
    chart.display_blanks = "gap"
    chart.y_axis.scaling.min = 0
    chart.y_axis.majorGridlines = _light_grid()
    chart.x_axis.delete = False
    chart.y_axis.delete = False
    chart.x_axis.txPr = _horizontal_labels()
    chart.x_axis.tickLblSkip = label_skip(points)
    series = chart.series[0]
    series.graphicalProperties.line.solidFill = sx.ACCENT
    series.graphicalProperties.line.width = LINE_WIDTH_EMU
    # a small marker, never none: a point between two gaps has no line to show it
    series.marker = Marker(
        symbol="circle", size=SMALL_MARKER_SIZE if points > LONG_PERIOD else MARKER_SIZE,
        spPr=GraphicalProperties(solidFill=sx.ACCENT, ln=LineProperties(solidFill=sx.ACCENT)))
    series.smooth = False
    chart.width, chart.height = CHART_SIZE_CM
    ws.add_chart(chart, anchor)


# ── blocks ───────────────────────────────────────────────────────────────────

def _status_block(sheet: _Sheet, block: dict | None) -> None:
    start = sheet.section("Trạng thái ticket")
    if block is None:
        sheet.message(NOT_CONFIGURED)
        sheet.blank()
        return
    sheet.heading(["Trạng thái", "Số ticket", "Tỉ lệ", "Cách tính"], wide_last=True)
    total = block["total"]
    sheet.line([("Ticket tiếp nhận", "ix_total_text"), (total, "ix_total_int"),
                (share(total, total), "ix_total_pct"), (HOW_ALL, "ix_total_text")], wide_last=True)
    first = sheet.row
    for group in block["groups"]:
        sheet.line([(STATUS_LABELS[group["id"]], "ix_text"), (group["count"], "ix_int"),
                    (share(group["count"], total), "ix_pct"),
                    (STATUS_HOW[group["id"]], "ix_wrap")], wide_last=True)
    _bar_chart(sheet.ws, first, sheet.row - 1, sheet.chart_anchor(start),
               [tone_of(group["id"]) for group in block["groups"]])
    sheet.blank()


def _compare(sheet: _Sheet, head: str, rows: Iterable[tuple[str, int, int]]) -> None:
    """A two-period table; the last column is merged to the band's right edge (column G)."""
    sheet.heading([head, *PERIOD_HEAD, "Chênh lệch", "% thay đổi"], wide_last=True)
    for label, current, previous in rows:
        sheet.line([(label, "ix_text"), (current, "ix_int"), (previous, "ix_int"),
                    (current - previous, "ix_signed"),
                    (pct_change(current, previous), "ix_pct")], wide_last=True)


def _projects_block(sheet: _Sheet, projects: list[dict] | None) -> None:
    sheet.section("Ticket theo dự án",
                  "Dự án là phần chữ trước dấu - của mã ticket; ticket tính vào kỳ có lần đầu "
                  "hệ thống thấy nó.")
    if projects is None:
        sheet.message(NOT_CONFIGURED)
    elif not projects:
        sheet.message("Chưa có ticket nào trong kỳ này.")
    else:
        _compare(sheet, "Dự án", ((p["key"], p["count"], p["previous"]) for p in projects))
    sheet.blank()


def _types_block(sheet: _Sheet, types: dict | None) -> None:
    sheet.section("Ticket theo loại yêu cầu",
                  f"Mã loại ở lượt tiếp nhận mới nhất của ticket; hiện {TOP_TYPES} loại nhiều "
                  "nhất của kỳ này.")
    if types is None:
        sheet.message(NOT_CONFIGURED)
        sheet.blank()
        return
    _compare(sheet, "Loại yêu cầu",
             ((type_label(t["code"], t["name"]), t["count"], t["previous"])
              for t in types["top"]))
    for label, count in (("Đã phân loại", types["classified"]),
                         ("Chưa phân loại", types["unclassified"])):
        sheet.line([(label, "ix_total_text"), (count, "ix_total_int"), (None, "ix_total_text"),
                    (None, "ix_total_text"), (None, "ix_total_text")], wide_last=True)
    sheet.blank()


def _approvals_block(sheet: _Sheet, approvals: dict) -> None:
    sheet.section("Phiếu duyệt")
    sheet.heading(["Phiếu đã quyết", PERIOD_HEAD[0], "Tỉ lệ", PERIOD_HEAD[1], "Cách tính"],
                  wide_last=True)
    auto, human, previous = approvals["auto"], approvals["human"], approvals["previous"]
    total = auto + human
    for label, count, before, how in (("Phiếu tự duyệt", auto, previous["auto"], HOW_AUTO),
                                      ("Phiếu người duyệt", human, previous["human"], HOW_HUMAN)):
        sheet.line([(label, "ix_text"), (count, "ix_int"), (share(count, total), "ix_pct"),
                    (before, "ix_int"), (how, "ix_wrap")], wide_last=True)
    sheet.line([("Phiếu đã quyết", "ix_total_text"), (total, "ix_total_int"),
                (share(total, total), "ix_total_pct"),
                (previous["auto"] + previous["human"], "ix_total_int"),
                (HOW_APPROVAL_ALL, "ix_total_text")], wide_last=True)
    sheet.blank()


def _reminders_block(sheet: _Sheet, block: dict | None) -> None:
    start = sheet.section(
        "Nhắc ticket im lặng",
        "Số ticket khác nhau đã được ghi nhắc thành công ở mốc đó, tính một lần. Mốc không có "
        "lượt quét ghi chữ, không ghi 0; đường trên biểu đồ để trống ở mốc đó.")
    if block is None:
        sheet.message(NOT_CONFIGURED)
        return
    sheet.ws.row_breaks.append(Break(id=start - 1))   # print the chart whole, beside its table
    last_run = sx.naive_local(block["last_run_at"])
    sx.put(sheet.ws, sheet.row, 1, "Lần quét xong gần nhất", "ix_text")
    sx.put_merged(sheet.ws, sheet.row, 2, LAST, last_run or "Chưa có lượt quét nào",
                  "ix_dt" if last_run else "ix_note")
    sheet.row += 1
    sheet.heading(["Giờ" if block["granularity"] == "hour" else "Ngày", "Số ticket",
                   "Lần ghi lỗi", "Ghi chú"], wide_last=True)
    first = sheet.row
    for point in block["points"]:
        tickets, failed = point["tickets"], point["failed"]
        row = sheet.line([
            (bucket_text(point["at"]), "ix_text"),
            (tickets, "ix_int"),   # empty where no scan ran: the chart draws a gap, never 0
            (None if tickets is None and not failed else failed, "ix_int"),
            (NO_SCAN if tickets is None else None, "ix_note")], wide_last=True)
        sx.put(sheet.ws, row, LABEL_COLUMN, bucket_short(point["at"]), "ix_meta_text")
    if sheet.row > first:
        sheet.ws.column_dimensions[get_column_letter(LABEL_COLUMN)].hidden = True
        _line_chart(sheet.ws, first, sheet.row - 1, sheet.chart_anchor(start + 1))


# ── the sheet ────────────────────────────────────────────────────────────────

def write_overview(ws: Any, snap: Snapshot, summary: dict[str, Any]) -> int:
    """Fill the sheet ``ws`` from ``summary`` (``summary_of(snap)``); returns the rows used."""
    sx.set_widths(ws, WIDTHS)
    ws.column_dimensions[GAP_COLUMN].width = 2
    current, previous = summary["period"], summary["previous"]
    today = NOT_FINISHED if summary["window"] == "today" else ""
    def span(period: dict[str, str]) -> str:
        return date_range(date.fromisoformat(period["from"]), date.fromisoformat(period["to"]))

    nxt = sx.write_meta(ws, REPORT_TITLE, [
        ("Phòng", snap.dept.name, "ix_meta_text"),
        (PERIOD_HEAD[0], span(current) + today, "ix_meta_text"),
        (PERIOD_HEAD[1], span(previous), "ix_meta_text"),
        ("Cách tính kỳ", PERIOD_NOTE, "ix_meta_text"),
        ("Xuất lúc", sx.naive_local(summary["as_of"]), "ix_meta_dt")], LAST)
    sheet = _Sheet(ws)
    sheet.row = nxt + 1
    _status_block(sheet, summary.get("status"))
    _projects_block(sheet, summary.get("projects"))
    _types_block(sheet, summary.get("request_types"))
    _approvals_block(sheet, summary["approvals"])
    _reminders_block(sheet, summary.get("reminders"))
    sx.finish(ws, freeze="A2")
    return sheet.row - 1


__all__ = ["LABEL_COLUMN", "NOT_CONFIGURED", "NO_SCAN", "REPORT_TITLE", "label_skip", "pct_change",
           "share", "write_overview"]
