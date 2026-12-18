"""The platform summary of the "Tất cả phòng ban" view as ``xlsx`` (issue #3399; spec
platform-overview-dashboard §Design).

Pure rendering over the body ``insights_platform.summary`` built for the screen (no DB, no
HTTP): every number is the one the summary holds, never counted again here. Four sheets:

* "Chỉ số chính"            the KPI tiles (this period / the previous one) and the run outcomes;
* "Theo phòng ban"          one line per department;
* "Top quy trình tự động"   the processes whose schedule is on, most runs first;
* "Top quy trình kích hoạt" the other processes (started by a person or an event).

Each sheet opens with a header block (title, the two periods, the tenant, the export time).
A time is a number of SECONDS (one decimal): a run lasts seconds to minutes, so a ``h:mm`` cell
would read ``0:00``; an empty time (no run ended in the period) is an EMPTY cell, never 0.
Every text a person or a process can influence (a process / department / tenant name) goes
through ``insights_export_style.put`` → ``cell_safety.safe_text``. The look is
``insights_export_style``, the wording ``insights_export_labels``; needs openpyxl, so callers
import this module lazily.
"""
from __future__ import annotations

from datetime import date
from typing import Any, Sequence

from . import insights_export_labels as lb
from . import insights_export_style as sx
from . import insights_platform_parts as pt
from .report_delivery import tabular_export as tabular

KPI_SHEET, DEPARTMENT_SHEET = "Chỉ số chính", "Theo phòng ban"
AUTO_SHEET, MANUAL_SHEET = "Top quy trình tự động", "Top quy trình kích hoạt"
SHEET_NAMES = (KPI_SHEET, DEPARTMENT_SHEET, AUTO_SHEET, MANUAL_SHEET)
ALL_TENANTS = "Tất cả"
NO_RUNS = "Chưa có lượt chạy nào trong kỳ này."
PERIOD_HEAD = ("Kỳ này", "Kỳ trước")
#: A style name that means "seconds": the integer look with one decimal.
SECONDS = "seconds"
SECONDS_FORMAT = "#,##0.0"
SECONDS_NOTE = "Giây; để trống khi chưa có lượt chạy nào kết thúc."

KPI_WIDTHS = (46, 16, 16, 70)
DEPARTMENT_WIDTHS = (28, 28, 16, 12, 12, 12, 16, 10, 16)
TOP_WIDTHS = (6, 44, 24, 24, 12, 12, 16, 10, 18, 18)
OUTCOME_LABELS = {pt.FULL_AUTO: "Trọn luồng", pt.HUMAN: "Có người duyệt", pt.FAILED: "Lỗi",
                  pt.RUNNING: "Đang chạy / chờ người"}
OUTCOME_HOW = {
    pt.FULL_AUTO: "Lượt chạy đã kết thúc và không có phiếu duyệt nào.",
    pt.HUMAN: "Lượt chạy đã kết thúc và có ít nhất một phiếu duyệt.",
    pt.FAILED: "Lượt chạy bị lỗi, lỗi một phần hoặc bị huỷ.",
    pt.RUNNING: "Lượt chạy còn đang chạy hoặc đang chờ người / chờ đăng nhập."}

Cell = tuple[Any, str]


# ── cells and tables ─────────────────────────────────────────────────────────

def _put(ws: Any, row: int, column: int, value: Any, style: str) -> Any:
    if style == SECONDS:
        cell = sx.put(ws, row, column, value, "ix_int")
        cell.number_format = SECONDS_FORMAT
        return cell
    return sx.put(ws, row, column, value, style)


def _heading(ws: Any, row: int, labels: Sequence[str]) -> int:
    for column, text in enumerate(labels, start=1):
        sx.put(ws, row, column, text, "ix_head")
    ws.row_dimensions[row].height = sx.HEAD_ROW_HEIGHT
    return row + 1


def _lines(ws: Any, row: int, lines: Sequence[Sequence[Cell]]) -> int:
    """One table line per entry of ``lines`` from ``row`` on; a wrapped text sets the height of
    its row. Returns the next free row."""
    for cells in lines:
        need = 1
        for column, (value, style) in enumerate(cells, start=1):
            _put(ws, row, column, value, style)
            if style == "ix_wrap" and isinstance(value, str):
                need = max(need, sx.text_lines(value, sx.chars_between(ws, column, column)))
        sx.set_height(ws, row, need)
        row += 1
    return row


def _section(ws: Any, row: int, last: int, title: str) -> int:
    sx.put_merged(ws, row, 1, last, title, "ix_section")
    ws.row_dimensions[row].height = 20
    return row + 1


def _note(ws: Any, row: int, last: int, text: str) -> int:
    sx.put_merged(ws, row, 1, last, text, "ix_note")
    return row + 1


# ── the header block ─────────────────────────────────────────────────────────

def _span(period: dict[str, str]) -> str:
    return lb.date_range(date.fromisoformat(period["from"][:10]),
                         date.fromisoformat(period["to"][:10]))


def _tenant_label(summary: dict[str, Any]) -> str:
    slug = summary.get("tenant")
    if not slug:
        return ALL_TENANTS
    names = {t["id"]: t["name"] for t in summary.get("tenants") or ()}
    return str(names.get(slug) or slug)


def _meta(ws: Any, title: str, summary: dict[str, Any], last: int) -> int:
    """The header block; returns the row of the first table line's section (one blank row
    below the block)."""
    today = lb.NOT_FINISHED if summary.get("hourly") else ""
    after = sx.write_meta(ws, title, [
        (PERIOD_HEAD[0], _span(summary["period"]) + today, "ix_meta_text"),
        (PERIOD_HEAD[1], _span(summary["previous"]), "ix_meta_text"),
        ("Pháp nhân", _tenant_label(summary), "ix_meta_text"),
        ("Xuất lúc", sx.naive_local(summary["as_of"]), "ix_meta_dt")], last)
    return after + 1


def _sheet(workbook: Any, name: str, first: bool, widths: Sequence[int]) -> Any:
    ws = workbook.active if first else workbook.create_sheet()
    ws.title = name
    sx.set_widths(ws, widths)
    return ws


# ── the sheets ───────────────────────────────────────────────────────────────

def _kpi_lines(summary: dict[str, Any]) -> list[list[Cell]]:
    kpis = summary["kpis"]
    workers, flows, runs = kpis["workers_active"], kpis["workflows"], kpis["runs"]
    auto, error, took = kpis["full_auto_rate"], kpis["error_rate"], kpis["duration_p50_s"]

    def row(label: str, now: Any, before: Any, style: str, note: str) -> list[Cell]:
        return [(label, "ix_text"), (now, style), (before, style), (note, "ix_wrap")]

    return [
        row("Nhân viên số có chạy trong kỳ", workers["current"], workers["previous"], "ix_int",
            "Nhân viên số đang hoạt động có ít nhất một lượt chạy bắt đầu trong kỳ."),
        row("Nhân viên số đã tạo (đang hoạt động)", workers["total"], None, "ix_int",
            "Tổng lúc xuất, không chia theo kỳ."),
        row("Quy trình đã phát hành", flows["published"], None, "ix_int",
            "Quy trình ở trạng thái đã phát hành lúc xuất, không chia theo kỳ."),
        row("Quy trình có chạy", flows["ran"], flows["previous_ran"], "ix_int",
            "Quy trình đã phát hành có ít nhất một lượt chạy bắt đầu trong kỳ."),
        row("Lượt chạy", runs["current"], runs["previous"], "ix_int",
            "Lượt chạy bắt đầu trong kỳ."),
        row("Tỉ lệ trọn luồng", auto["current"], auto["previous"], "ix_pct",
            "Lượt chạy trọn luồng trên tổng lượt chạy của kỳ; trống khi kỳ không có lượt chạy."),
        row("Tỉ lệ lỗi", error["current"], error["previous"], "ix_pct",
            "Lượt chạy lỗi trên tổng lượt chạy của kỳ; trống khi kỳ không có lượt chạy."),
        row("Thời gian xử lý p50 (giây)", took["current"], took["previous"], SECONDS,
            f"Trung vị của cả lượt chạy, từ lúc bắt đầu đến lúc kết thúc. {SECONDS_NOTE}"),
        row("   Trong đó máy chạy p50 (giây)", took["machine"], None, SECONDS,
            "Trung vị thời gian máy chạy (tổng trừ thời gian chờ duyệt), chỉ kỳ này. "
            + SECONDS_NOTE),
        row("   Trong đó chờ duyệt p50 (giây)", took["wait"], None, SECONDS,
            f"Trung vị thời gian chờ người duyệt, chỉ kỳ này. {SECONDS_NOTE}")]


def _outcome_lines(summary: dict[str, Any]) -> list[list[Cell]]:
    total = summary["kpis"]["runs"]["current"]
    return [[(OUTCOME_LABELS[name], "ix_text"), (summary["outcomes"][name], "ix_int"),
             (summary["outcomes"][name] / total if total else None, "ix_pct"),
             (OUTCOME_HOW[name], "ix_wrap")] for name in pt.OUTCOMES]


def _write_kpi(ws: Any, summary: dict[str, Any]) -> int:
    last = len(KPI_WIDTHS)
    row = _meta(ws, "Tổng quan nền tảng: chỉ số chính", summary, last)
    row = _section(ws, row, last, "Chỉ số chính")
    row = _heading(ws, row, ["Chỉ số", *PERIOD_HEAD, "Ghi chú"])
    kpis = _kpi_lines(summary)
    row = _lines(ws, row, kpis)
    row = _section(ws, row + 1, last, "Kết quả các lượt chạy trong kỳ này")
    row = _heading(ws, row, ["Kết quả", "Lượt chạy", "Tỉ lệ", "Cách tính"])
    outcomes = _outcome_lines(summary)
    _lines(ws, row, outcomes)
    sx.finish(ws, freeze="A2")
    return len(kpis) + len(outcomes)


def _write_departments(ws: Any, summary: dict[str, Any]) -> int:
    last = len(DEPARTMENT_WIDTHS)
    row = _meta(ws, "Tổng quan nền tảng: theo phòng ban", summary, last)
    items = summary["departments"]
    if not items:
        _note(ws, row, last, "Chưa có phòng ban nào.")
    else:
        row = _heading(ws, row, [
            "Phòng", "Pháp nhân", "Nhân viên số", "Quy trình", "Lượt chạy", "Trọn luồng",
            "Có người duyệt", "Lỗi", "p50 (giây)"])
        _lines(ws, row, [[
            (d["name"], "ix_wrap"), (", ".join(d["tenants"]) or None, "ix_wrap"),
            (d["workers"], "ix_int"), (d["workflows"], "ix_int"), (d["runs"], "ix_int"),
            (d["full_auto"], "ix_int"), (d["human"], "ix_int"), (d["failed"], "ix_int"),
            (d["p50_s"], SECONDS)] for d in items])
    sx.finish(ws, freeze="A2")
    return len(items)


def _write_top(ws: Any, summary: dict[str, Any], key: str, title: str) -> int:
    last = len(TOP_WIDTHS)
    row = _meta(ws, title, summary, last)
    items = summary[key]
    if not items:
        _note(ws, row, last, NO_RUNS)
    else:
        depts = {d["id"]: d["name"] for d in summary["departments"]}
        tenants = {t["id"]: t["name"] for t in summary.get("tenants") or ()}
        row = _heading(ws, row, [
            "#", "Quy trình", "Phòng", "Pháp nhân", "Lượt chạy", "Trọn luồng", "Có người duyệt",
            "Lỗi", "p50 máy chạy (giây)", "p50 chờ duyệt (giây)"])
        _lines(ws, row, [[
            (rank, "ix_int"), (w["name"], "ix_wrap"),
            (depts.get(w["department"], w["department"]), "ix_wrap"),
            (None if w["tenant"] is None else tenants.get(w["tenant"], w["tenant"]), "ix_wrap"),
            (w["runs"], "ix_int"), (w["full_auto"], "ix_int"), (w["human"], "ix_int"),
            (w["failed"], "ix_int"), (w["machine_p50_s"], SECONDS), (w["wait_p50_s"], SECONDS)]
            for rank, w in enumerate(items, start=1)])
    sx.finish(ws, freeze="A2")
    return len(items)


def platform_workbook(summary: dict[str, Any]) -> tuple[bytes, dict[str, int]]:
    """``(xlsx bytes, data rows per sheet)`` of ``summary`` (the body of
    ``insights_platform.summary``): the four sheets of :data:`SHEET_NAMES`."""
    workbook = tabular.new_workbook()
    sx.register(workbook)
    counts = {
        KPI_SHEET: _write_kpi(_sheet(workbook, KPI_SHEET, True, KPI_WIDTHS), summary),
        DEPARTMENT_SHEET: _write_departments(
            _sheet(workbook, DEPARTMENT_SHEET, False, DEPARTMENT_WIDTHS), summary),
        AUTO_SHEET: _write_top(
            _sheet(workbook, AUTO_SHEET, False, TOP_WIDTHS), summary, "top_workflows_auto",
            "Tổng quan nền tảng: top quy trình tự động"),
        MANUAL_SHEET: _write_top(
            _sheet(workbook, MANUAL_SHEET, False, TOP_WIDTHS), summary, "top_workflows_manual",
            "Tổng quan nền tảng: top quy trình kích hoạt")}
    return tabular.workbook_bytes(workbook), counts


__all__ = ["AUTO_SHEET", "DEPARTMENT_SHEET", "KPI_SHEET", "MANUAL_SHEET", "NO_RUNS",
           "SHEET_NAMES", "platform_workbook"]
