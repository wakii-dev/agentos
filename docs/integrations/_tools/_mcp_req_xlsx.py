"""Workbook writer of the MCP requirements (``build_mcp_requirements.py``).

Sheet "Môi trường" follows the importer contract ``mcp_endpoint_sheet`` exactly (header =
``COLUMNS``, help row = ``HELP``); the environment rule rides in the help row (the importer
skips that row by its first cell), so the filled file imports as is.

Deterministic bytes: fixed document dates and fixed zip entry timestamps.
"""
from __future__ import annotations

import io
import json
import re
import zipfile
from datetime import datetime
from pathlib import Path

import mcp_endpoint_sheet as sheet
import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

FIXED_DATE = datetime(2026, 1, 1)
ZIP_DATE = (2026, 1, 1, 0, 0, 0)
_W3CDTF = "%Y-%m-%dT%H:%M:%SZ"
_MODIFIED = re.compile(rb"(<dcterms:modified[^>]*>)[^<]*(</dcterms:modified>)")
HEAD = PatternFill("solid", fgColor="1F3A5F")
HEAD_TEAM = PatternFill("solid", fgColor="7F7F7F")
FILL_TEAM = PatternFill("solid", fgColor="E7E6E6")
FILL_HELP = PatternFill("solid", fgColor="FFF2CC")
THIN = Side(style="thin", color="BFBFBF")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
WRAP = Alignment(wrap_text=True, vertical="top")

SYSTEM_COLS = ["Mã hệ thống", "Tên hệ thống", "Nhân viên số dùng", "Số workflow dùng",
               "Workflow dùng", "Số tool (đọc / ghi)", "Cách xác thực", "Phạm vi đơn vị",
               "Loại dữ liệu", "Ưu tiên"]
TOOL_COLS = ["Hệ thống", "Tool", "Đọc / Ghi", "Mức uỷ quyền", "Dữ liệu vào (tên: kiểu, bắt "
             "buộc — ý nghĩa)", "Dữ liệu ra", "Chi tiết dữ liệu ra", "Đối số phạm vi đơn vị",
             "Chống ghi trùng", "Ghi chú", "Workflow dùng", "Ví dụ lời gọi (dữ liệu giả)"]
DEFER_COLS = ["Hệ thống", "Tool / hệ thống", "Đọc / Ghi", "Mức uỷ quyền", "Lý do"]
#: S3i-gen: third-party platforms behind the external MCP gateway (not an internal team's ask)
EXTERNAL_COLS = ["Hệ thống", "Tool", "Đọc / Ghi", "Mức uỷ quyền", "Dữ liệu vào", "Dữ liệu ra",
                 "Workflow dùng", "Trạng thái"]
EXTERNAL_TITLE = "Hệ thống ngoài (qua MCP gateway ngoài)"
QUESTION_COLS = ["Hệ thống", "Câu hỏi", "Nguồn"]


def rw_label(effect: str) -> str:
    return {"read": "Đọc", "write": "Ghi"}.get(effect, effect)


def inputs_text(tool) -> str:
    return "\n".join(
        f"{i['name']}: {i['type']}, {'bắt buộc' if i['required'] else 'tuỳ chọn'}"
        + (f" — {i['meaning']}" if i["meaning"] else "")
        + (" [AgentOS gắn người khởi tạo]" if i["bind"] == "initiator" else "")
        for i in tool.inputs)


def outputs_text(tool) -> str:
    return "\n".join(f"{o['name']}: {o['type']}" for o in tool.outputs)


def idem_text(tool) -> str:
    if tool.effect == "write":
        return "Bắt buộc: nhận header Idempotency-Key, gọi lại cùng khoá không ghi đôi"
    return "Không cần (chỉ đọc)"


def note_text(tool) -> str:
    notes = []
    if tool.dry_run:
        notes.append("CHẠY THỬ — không ghi gì; trả lỗi dự kiến")
    if tool.effect == "write" and tool.level >= "L3":
        notes.append("Chỉ gọi sau khi người duyệt")
    if tool.planned:
        notes.append(f"ĐANG LÊN KẾ HOẠCH — {tool.planned}")
    if tool.via_alias:
        notes.append(f"Dùng qua bộ định tuyến {tool.via_alias} (cùng hợp đồng cho mọi hệ "
                     "thống cùng loại)")
    return "; ".join(notes)


def scope_text(tool) -> str:
    return ", ".join(f"{n} — lọc theo đơn vị" for n in tool.tenant_scope) or "—"


def example_text(tool) -> str:
    return json.dumps(tool.example, ensure_ascii=False, sort_keys=True)


def system_rows(model) -> list[list]:
    return [[s.key, s.name, ", ".join(s.workers) or "—", len(s.workflows),
             ", ".join(s.workflows) or "—",
             f"{len(s.tools)} ({sum(t.effect == 'read' for t in s.tools)} / "
             f"{sum(t.effect == 'write' for t in s.tools)})",
             s.auth, s.tenant, s.data_classes, s.priority] for s in model.systems]


def tool_rows(model) -> list[list]:
    return [[t.server, t.name, rw_label(t.effect), t.level, inputs_text(t), outputs_text(t),
             t.outputs_detail, scope_text(t), idem_text(t), note_text(t),
             ", ".join(t.workflows) or "—", example_text(t)]
            for s in model.systems for t in s.tools]


def external_rows(model) -> list[list]:
    return [[t.server, t.name, rw_label(t.effect), t.level, inputs_text(t), outputs_text(t),
             ", ".join(t.workflows) or "—", t.planned or "—"] for t in model.external]


def deferred_rows(model) -> list[list]:
    return [[d["server"], d["tool"], rw_label(d["effect"]), d["level"], d["reason"]]
            for d in model.deferred]


def question_rows(model) -> list[list]:
    return [["Mọi hệ thống" if q["server"] == "*" else q["server"], q["question"], q["ref"]]
            for q in model.questions]


def _table(wb, title, cols, rows, widths, team_cols=(), freeze="C2"):
    ws = wb.create_sheet(title)
    allc = list(cols) + list(team_cols)
    ws.append(allc)
    for i, c in enumerate(allc, 1):
        cell = ws.cell(1, i)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = HEAD if i <= len(cols) else HEAD_TEAM
        cell.alignment, cell.border = WRAP, BOX
    for r in rows:
        ws.append(list(r) + [""] * len(team_cols))
    for row in ws.iter_rows(min_row=2):
        for i, cell in enumerate(row):
            cell.alignment, cell.border = WRAP, BOX
            if i >= len(cols):
                cell.fill = FILL_TEAM
    for i, w in enumerate(list(widths) + [24] * len(team_cols), 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = freeze
    ws.auto_filter.ref = ws.dimensions
    return ws


def _overview(wb, model, tot):
    c = model.content
    ws = wb.active
    ws.title = "Tổng quan"
    ws.column_dimensions["A"].width = 28
    ws.column_dimensions["B"].width = 120
    ws.append([c["title"].upper(), ""])
    ws["A1"].font = Font(bold=True, size=14)
    ws.append(["", c["subtitle"]])
    ws.append(["Người yêu cầu", c["requester"]])
    ws.append(["Phiên bản", c["version"]])
    ws.append(["Số liệu", f"{tot['systems']} hệ thống · {tot['tools']} tool cần làm "
               f"({tot['reads']} đọc / {tot['writes']} ghi) · {tot['workflows']} workflow dùng · "
               f"{tot['deferred']} mục không làm đợt này"])
    ws.append(["", ""])
    for k, v in c["overview"]:
        ws.append([k, v])
    ws.append(["Môi trường", c["env_rule"]])
    ws.append(["Cột đầu mối (sheet Hệ thống)", " · ".join(c["contact_columns"])])
    for row in ws.iter_rows(min_row=2):
        row[0].font = Font(bold=True)
        for cell in row:
            cell.alignment = WRAP


def _environments(wb, model):
    ws = wb.create_sheet(sheet.SHEET_NAME)
    help_row = [sheet.HELP.get(col, "") for col in sheet.COLUMNS]
    notes = sheet.COLUMNS.index("notes")
    help_row[notes] = f"{help_row[notes]} {model.content['env_rule']}"
    ws.append(list(sheet.COLUMNS))
    ws.append(help_row)
    for r in model.env_rows:
        ws.append([r.get(col, "") for col in sheet.COLUMNS])
    for i in range(1, len(sheet.COLUMNS) + 1):
        head = ws.cell(1, i)
        head.font, head.fill = Font(bold=True, color="FFFFFF"), HEAD
        ws.cell(2, i).fill = FILL_HELP
        ws.column_dimensions[get_column_letter(i)].width = 30 if i > 2 else 20
    for row in ws.iter_rows(min_row=1):
        for i, cell in enumerate(row):
            cell.alignment, cell.border = WRAP, BOX
            if cell.row > 2 and sheet.COLUMNS[i] not in sheet.REQUIRED:
                cell.fill = FILL_TEAM
    ws.freeze_panes = "C3"


def write_xlsx(model, tot, path: Path) -> None:
    wb = openpyxl.Workbook()
    _overview(wb, model, tot)
    _table(wb, "Hệ thống", SYSTEM_COLS, system_rows(model),
           [18, 36, 34, 10, 40, 12, 30, 20, 20, 14], model.content["contact_columns"])
    _table(wb, "Tools", TOOL_COLS, tool_rows(model),
           [16, 24, 8, 8, 52, 30, 40, 22, 26, 30, 36, 44], model.content["tool_team_columns"])
    _environments(wb, model)
    _table(wb, "Không làm đợt này", DEFER_COLS, deferred_rows(model), [18, 44, 12, 10, 80])
    _table(wb, "Hệ thống ngoài", EXTERNAL_COLS, external_rows(model),
           [16, 24, 8, 8, 40, 30, 36, 44])
    _table(wb, "Câu hỏi mở", QUESTION_COLS, question_rows(model), [18, 90, 22],
           ["Trả lời của team"], freeze="B2")
    wb.properties.created = wb.properties.modified = FIXED_DATE
    wb.properties.creator = wb.properties.lastModifiedBy = "AgentOS"
    raw = io.BytesIO()
    wb.save(raw)
    path.write_bytes(_fixed_zip(raw.getvalue()))


def _fixed_zip(data: bytes) -> bytes:
    """Rewrite the zip with fixed entry timestamps and document dates (openpyxl stamps now)."""
    src = zipfile.ZipFile(io.BytesIO(data))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as dst:
        for info in src.infolist():
            fixed = zipfile.ZipInfo(info.filename, date_time=ZIP_DATE)
            fixed.compress_type = zipfile.ZIP_DEFLATED
            body = src.read(info.filename)
            if info.filename == "docProps/core.xml":  # openpyxl stamps 'modified' at save
                body = _MODIFIED.sub(rb"\g<1>" + FIXED_DATE.strftime(_W3CDTF).encode()
                                     + rb"\g<2>", body)
            dst.writestr(fixed, body)
    return out.getvalue()
