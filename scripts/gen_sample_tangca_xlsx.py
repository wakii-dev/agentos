#!/usr/bin/env python3
"""Sinh file Excel input mẫu cho quy trình ghi nhận giờ công tăng ca.

Tạo đúng 3 sheet theo tài liệu
``sample_data/Quy_trinh_ghi_nhan_gio_cong_tang_ca.requirements.txt``:

  - "Danh bạ"          : bảng tham chiếu nhân viên (join key = Mail ngắn gọn)
  - "Tăng ca Tháng 9"  : chấm công thô dạng wide, 1 cột / 1 ngày
  - "Biểu mẫu"         : sheet kết quả, chỉ có tiêu đề + 1 dòng ví dụ

Dữ liệu sinh deterministic (seed cố định) để chạy lại cho ra file giống nhau.

Usage:
    python3 scripts/gen_sample_tangca_xlsx.py [--month 9] [--year 2026] [--rows 130]
"""

from __future__ import annotations

import argparse
import calendar
import random
import unicodedata
from datetime import date
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

SEED = 20260928
REPO_ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = REPO_ROOT / "sample_data"

WEEKDAY_VI = ["T2", "T3", "T4", "T5", "T6", "T7", "CN"]

# Khung giờ tăng ca hợp lệ, theo mẫu "[giờ]h[phút]-[giờ]h[phút]" (phút 00 viết tắt).
TIME_SLOTS = [
    "15h-19h30",
    "15h-19h",
    "15h-19h00",
    "15h-20h00",
    "15h-21h00",
    "16h-20h00",
    "16h30-20h30",
    "17h-21h00",
    "17h-21h30",
    "18h-21h00",
    "13h-17h00",
    "19h-22h00",
]

GROUPS = ["Chat", "Leader Chat", "Hotline", "Inbound", "Outbound"]
CHANNELS = ["Online", "Telesale", "CSKH"]
DEPARTMENTS = ["Phòng CSKH", "Phòng Kinh doanh Online", "Phòng Vận hành"]

# (họ và tên, nhóm, leader, tình trạng)
EMPLOYEES: list[tuple[str, str, str, str]] = [
    ("Nguyễn Phạm Quỳnh Anh", "Chat", "Trần Minh Khoa", "Đang làm"),
    ("Trần Thị Bích Ngọc", "Chat", "Trần Minh Khoa", "Đang làm"),
    ("Lê Văn Hùng", "Hotline", "Phạm Thu Hà", "Đang làm"),
    ("Phạm Thị Thu Trang", "Chat", "Trần Minh Khoa", "Đang làm"),
    ("Hoàng Minh Tuấn", "Outbound", "Phạm Thu Hà", "Đang làm"),
    ("Vũ Thị Kim Chi", "Inbound", "Nguyễn Hải Đăng", "Đang làm"),
    ("Đặng Quốc Bảo", "Hotline", "Phạm Thu Hà", "Đang làm"),
    ("Bùi Thị Mai Lan", "Chat", "Trần Minh Khoa", "Đang làm"),
    ("Ngô Văn Thành", "Outbound", "Nguyễn Hải Đăng", "Đang làm"),
    ("Dương Thị Hồng Nhung", "Inbound", "Nguyễn Hải Đăng", "Đang làm"),
    ("Trịnh Đức Anh", "Chat", "Trần Minh Khoa", "Đang làm"),
    ("Lý Thị Thanh Thảo", "Hotline", "Phạm Thu Hà", "Đang làm"),
    ("Cao Văn Dũng", "Outbound", "Nguyễn Hải Đăng", "Đang làm"),
    ("Đỗ Thị Ngọc Hân", "Chat", "Trần Minh Khoa", "Đang làm"),
    ("Nguyễn Văn Sơn", "Inbound", "Nguyễn Hải Đăng", "Đang làm"),
    ("Phan Thị Thùy Dung", "Chat", "Trần Minh Khoa", "Đang làm"),
    ("Võ Minh Nhật", "Hotline", "Phạm Thu Hà", "Đang làm"),
    ("Hồ Thị Kiều Oanh", "Inbound", "Nguyễn Hải Đăng", "Đang làm"),
    ("Tạ Văn Long", "Outbound", "Nguyễn Hải Đăng", "Đang làm"),
    ("Lương Thị Phương Thảo", "Chat", "Trần Minh Khoa", "Đang làm"),
    ("Mai Đức Thắng", "Hotline", "Phạm Thu Hà", "Đang làm"),
    ("Chu Thị Hải Yến", "Chat", "Trần Minh Khoa", "Đang làm"),
    ("Đinh Văn Khánh", "Outbound", "Nguyễn Hải Đăng", "Đang làm"),
    ("Nguyễn Thị Lan Hương", "Inbound", "Nguyễn Hải Đăng", "Đang làm"),
    ("Trương Minh Quân", "Hotline", "Phạm Thu Hà", "Đang làm"),
    ("Lâm Thị Bảo Châu", "Chat", "Trần Minh Khoa", "Đang làm"),
    ("Hà Văn Tài", "Outbound", "Nguyễn Hải Đăng", "Đang làm"),
    ("Nguyễn Thị Diễm My", "Chat", "Trần Minh Khoa", "Đang làm"),
    ("Phùng Quang Huy", "Hotline", "Phạm Thu Hà", "Đang làm"),
    ("Tô Thị Ánh Tuyết", "Inbound", "Nguyễn Hải Đăng", "Đang làm"),
    ("Nguyễn Minh Trí", "Leader Chat", "Trần Minh Khoa", "Đang làm"),
    ("Trần Thị Thu Hiền", "Leader Chat", "Trần Minh Khoa", "Đang làm"),
    ("Đoàn Văn Phúc", "Outbound", "Nguyễn Hải Đăng", "Đang làm"),
    ("Kiều Thị Nhật Linh", "Chat", "Trần Minh Khoa", "Đang làm"),
    ("Nguyễn Hoàng Nam", "Hotline", "Phạm Thu Hà", "Đang làm"),
    # --- nhân viên đã nghỉ việc (dùng cho rule V3 / E5) ---
    ("Lê Thị Cẩm Tú", "Chat", "Trần Minh Khoa", "Đã nghỉ việc"),
    ("Nguyễn Văn Đạt", "Outbound", "Nguyễn Hải Đăng", "Đã nghỉ việc"),
    ("Phạm Thị Yến Nhi", "Inbound", "Nguyễn Hải Đăng", "Đã nghỉ việc"),
    ("Vương Minh Hiếu", "Hotline", "Phạm Thu Hà", "Đã nghỉ việc"),
    ("Bùi Văn Lộc", "Chat", "Trần Minh Khoa", "Đã nghỉ việc"),
]

# Mail có trong sheet Tăng ca nhưng KHÔNG có trong Danh bạ (rule E1).
UNMAPPED = [
    ("Nguyễn Thị Hoài Thương", "ThuongNTH9", "Chat"),
    ("Trần Văn Kiên", "KienTV7", "Hotline"),
]

THIN = Side(style="thin", color="D0D0D0")
BORDER = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
HEADER_FILL = PatternFill("solid", fgColor="1F4E78")
HEADER_FONT = Font(bold=True, color="FFFFFF")
TITLE_FONT = Font(bold=True, size=14)
WEEKEND_FILL = PatternFill("solid", fgColor="FFF2CC")
QUIT_FILL = PatternFill("solid", fgColor="FCE4E4")


def strip_accents(text: str) -> str:
    """Bỏ dấu tiếng Việt, giữ chữ cái ASCII."""
    text = text.replace("đ", "d").replace("Đ", "D")
    nfkd = unicodedata.normalize("NFD", text)
    return "".join(ch for ch in nfkd if unicodedata.category(ch) != "Mn")


def make_mail(full_name: str, seq: int) -> str:
    """AnhNPQ3 = tên riêng + initials của các từ còn lại + số thứ tự."""
    parts = strip_accents(full_name).split()
    given = parts[-1]
    initials = "".join(p[0].upper() for p in parts[:-1])
    return f"{given}{initials}{seq}"


def build_danh_ba(ws) -> list[dict]:
    headers = [
        "STT",
        "Họ và tên",
        "Mail ngắn gọn",
        "Inside Thuốc",
        "Leader",
        "Kênh",
        "Phòng",
        "Tình trạng",
    ]
    ws.append(headers)
    for idx, cell in enumerate(ws[1], start=1):
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = BORDER
        _ = idx

    rows: list[dict] = []
    for i, (name, group, leader, status) in enumerate(EMPLOYEES, start=1):
        mail = make_mail(name, i)
        rec = {
            "stt": i,
            "name": name,
            "mail": mail,
            "code": f"{105000 + i}",
            "leader": leader,
            "channel": CHANNELS[i % len(CHANNELS)],
            "dept": DEPARTMENTS[i % len(DEPARTMENTS)],
            "status": status,
            "group": group,
        }
        rows.append(rec)
        ws.append(
            [
                rec["stt"],
                rec["name"],
                rec["mail"],
                rec["code"],
                rec["leader"],
                rec["channel"],
                rec["dept"],
                rec["status"],
            ]
        )
        if status != "Đang làm":
            for cell in ws[ws.max_row]:
                cell.fill = QUIT_FILL

    for row in ws.iter_rows(min_row=2, max_row=ws.max_row):
        for cell in row:
            cell.border = BORDER

    widths = [6, 26, 16, 14, 20, 12, 26, 16]
    for col, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(col)].width = width
    ws.freeze_panes = "A2"
    return rows


def build_tang_ca(ws, roster: list[dict], month: int, year: int, target_cells: int):
    """Sheet chấm công thô dạng wide. Trả về danh sách ô có khung giờ."""
    days_in_month = calendar.monthrange(year, month)[1]
    dates = [date(year, month, d) for d in range(1, days_in_month + 1)]

    # Dòng 1: thứ trong tuần. Dòng 2: ngày dương lịch.
    ws.cell(row=1, column=1, value="Tên Nhân Viên").font = HEADER_FONT
    ws.cell(row=1, column=2, value="Mail").font = HEADER_FONT
    ws.cell(row=1, column=3, value="Nhóm").font = HEADER_FONT
    for i in (1, 2, 3):
        ws.cell(row=1, column=i).fill = HEADER_FILL
        ws.cell(row=2, column=i).fill = HEADER_FILL

    for offset, d in enumerate(dates):
        col = 4 + offset
        wd = ws.cell(row=1, column=col, value=WEEKDAY_VI[d.weekday()])
        dc = ws.cell(row=2, column=col, value=d)
        dc.number_format = "DD/MM/YYYY"
        for cell in (wd, dc):
            cell.alignment = Alignment(horizontal="center")
            cell.border = BORDER
            cell.font = Font(bold=True)
            if d.weekday() >= 5:
                cell.fill = WEEKEND_FILL
        ws.column_dimensions[get_column_letter(col)].width = 12

    # Người có mặt trong bảng chấm công: toàn bộ "Đang làm" + 2 người đã nghỉ
    # việc (để test V3) + 2 mail không có trong Danh bạ (để test E1).
    active = [r for r in roster if r["status"] == "Đang làm"]
    quit_sample = [r for r in roster if r["status"] != "Đang làm"][:2]
    participants = [
        (r["name"], r["mail"], r["group"]) for r in active + quit_sample
    ] + UNMAPPED

    rng = random.Random(SEED)
    weekdays = [i for i, d in enumerate(dates) if d.weekday() < 5]

    per_person = max(1, round(target_cells / len(participants)))
    filled: list[tuple[str, date, str]] = []

    for r_idx, (name, mail, group) in enumerate(participants, start=3):
        ws.cell(row=r_idx, column=1, value=name)
        ws.cell(row=r_idx, column=2, value=mail)
        ws.cell(row=r_idx, column=3, value=group)
        count = max(1, per_person + rng.choice([-1, 0, 0, 1]))
        picked = rng.sample(weekdays, min(count, len(weekdays)))
        for offset in sorted(picked):
            slot = rng.choice(TIME_SLOTS)
            cell = ws.cell(row=r_idx, column=4 + offset, value=slot)
            cell.alignment = Alignment(horizontal="center")
            filled.append((mail, dates[offset], slot))
        for col in range(1, 4):
            ws.cell(row=r_idx, column=col).border = BORDER

    # Ô lỗi có chủ ý: giờ kết thúc < giờ bắt đầu (rule E3 / V9).
    bad_row, bad_offset = 5, weekdays[3]
    ws.cell(row=bad_row, column=4 + bad_offset, value="19h-15h00").alignment = Alignment(
        horizontal="center"
    )
    filled.append((ws.cell(row=bad_row, column=2).value, dates[bad_offset], "19h-15h00"))

    ws.column_dimensions["A"].width = 26
    ws.column_dimensions["B"].width = 16
    ws.column_dimensions["C"].width = 14
    ws.freeze_panes = "D3"
    return filled


def build_bieu_mau(ws, roster: list[dict], month: int, year: int):
    ws.cell(row=1, column=1, value=f"GIỜ CÔNG TĂNG CA T{month}.{year}").font = TITLE_FONT
    headers = [
        "STT",
        "Mail",
        "Mã nhân viên",
        "Tên Nhân Viên",
        "Ngày",
        "Số giờ đi làm",
        "Note lý do",
    ]
    for col, name in enumerate(headers, start=1):
        cell = ws.cell(row=2, column=col, value=name)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = BORDER

    # Dòng 3 = ví dụ mẫu có sẵn theo tài liệu.
    sample = roster[0]
    example = [
        1,
        sample["mail"],
        sample["code"],
        sample["name"],
        date(year, month, 1),
        4.5,
        "Phụ cấp giờ công tăng ca",
    ]
    for col, value in enumerate(example, start=1):
        cell = ws.cell(row=3, column=col, value=value)
        cell.border = BORDER
    ws.cell(row=3, column=5).number_format = "DD/MM/YYYY"
    ws.cell(row=3, column=6).number_format = "0.0"

    for col, width in enumerate([6, 16, 14, 26, 14, 16, 30], start=1):
        ws.column_dimensions[get_column_letter(col)].width = width
    ws.freeze_panes = "A3"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--month", type=int, default=9)
    parser.add_argument("--year", type=int, default=2026)
    parser.add_argument(
        "--rows",
        type=int,
        default=130,
        help="Số ô có khung giờ mong muốn (= số dòng Biểu mẫu sẽ sinh ra)",
    )
    args = parser.parse_args()

    wb = Workbook()
    ws_db = wb.active
    ws_db.title = "Danh bạ"
    roster = build_danh_ba(ws_db)

    ws_tc = wb.create_sheet(f"Tăng ca Tháng {args.month}")
    filled = build_tang_ca(ws_tc, roster, args.month, args.year, args.rows)

    ws_bm = wb.create_sheet("Biểu mẫu")
    build_bieu_mau(ws_bm, roster, args.month, args.year)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out = OUT_DIR / f"Tăng ca tháng {args.month}_{args.year}.xlsx"
    wb.save(out)

    mapped = {r["mail"] for r in roster}
    unmapped_cells = sum(1 for mail, _, _ in filled if mail not in mapped)
    quit_mails = {r["mail"] for r in roster if r["status"] != "Đang làm"}
    quit_cells = sum(1 for mail, _, _ in filled if mail in quit_mails)

    print(f"Đã ghi: {out}")
    print(f"  Danh bạ            : {len(roster)} nhân viên "
          f"({sum(1 for r in roster if r['status'] == 'Đang làm')} đang làm, "
          f"{len(quit_mails)} đã nghỉ việc)")
    print(f"  Tăng ca Tháng {args.month}    : {ws_tc.max_row - 2} dòng nhân viên, "
          f"{len(filled)} ô có khung giờ")
    print(f"  → Biểu mẫu kỳ vọng : {len(filled)} dòng "
          f"(trong đó {unmapped_cells} ô mail không map được, "
          f"{quit_cells} ô của nhân viên đã nghỉ việc, 1 ô giờ kết thúc < giờ bắt đầu)")


if __name__ == "__main__":
    main()
