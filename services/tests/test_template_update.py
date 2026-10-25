"""Write verified values into a COPY of the person's workbook by row key (spec
cowork-sheet-row-enrich H7, ``template.mode = "update_by_key"``). DB-free.

Synthetic workbooks mirror the real list file: a styled header, hyperlinks in ``Link``, an
existing ``m/d/yy h:mm`` time column, counts, and a second sheet that must survive."""

from __future__ import annotations

import io
import zipfile
from datetime import datetime
from pathlib import Path

import openpyxl
import pandas as pd
import pytest
from openpyxl.styles import Font, PatternFill

from services.runtime.report_delivery.capabilities import normalize_deliverables
from services.runtime.report_delivery.contracts import CanonicalReport
from services.runtime.report_delivery.renderers import render_delivery
from services.runtime.report_delivery.template_update import (
    APPROX_NUMBER_FORMAT,
    TemplateUpdate,
    approx_text,
    reason_text,
    update_cells_by_key,
)
from services.runtime.report_delivery.template_writer import TemplateFill
from services.runtime.sheet_profile import WorkbookUnsupportedError, link_rows

REAL_SAMPLE = Path(__file__).resolve().parents[2] / "tmp/uc01-spike/user-machine/List - Social post.xlsx"
HEADER = ["STT", "Link", "Mô tả", "Thời gian đăng", "Thời gian cập nhật thông tin",
          "Lượt reaction", "Lượt comment", "Lượt chia sẻ"]
TIME_FORMAT = "m/d/yy h:mm"
OLD_STAMP = datetime(2026, 10, 20, 15, 27)
NOW = datetime(2026, 10, 25, 9, 30)
FIELDS = ("reactions", "comments", "shares")
KEY = {"header": None, "from": "__row_key", "kind": "sheet_row"}
SET = [
    {"header": "Lượt reaction", "from": "reactions", "approx_from": "reactions__approx",
     "reason_from": "reactions__reason"},
    {"header": "Lượt comment", "from": "comments", "approx_from": "comments__approx",
     "reason_from": "comments__reason", "label": "Bình luận"},
    {"header": "Lượt chia sẻ", "from": "shares", "approx_from": "shares__approx",
     "reason_from": "shares__reason"},
]
STAMP = {"header": "Thời gian cập nhật thông tin"}
NOTE = {"header": "Ghi chú cập nhật", "create": True}
# Columns this write may change: reaction/comment/share (F,G,H), stamp (E), note (I).
TARGET_COLS = {5, 6, 7, 8, 9}


def _workbook(*, old=((2346, 4, 19), (4385, None, 164), (37485, 391, 1300)), note_col=False) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Sheet1"
    header = HEADER + (["Ghi chú cập nhật"] if note_col else [])
    for col, name in enumerate(header, start=1):
        cell = ws.cell(row=1, column=col, value=name)
        cell.font = Font(bold=True, color="FFFFFFFF")
        cell.fill = PatternFill("solid", fgColor="FF305496")
    for index, counts in enumerate(old, start=1):
        row = index + 1
        ws.cell(row=row, column=1, value=index)
        link = ws.cell(row=row, column=2, value=f"Xem bài {index}")
        link.hyperlink = f"https://social.example/post/{index}"
        link.font = Font(underline="single", color="FF0563C1")
        ws.cell(row=row, column=3, value=f"Mô tả {index}")
        ws.cell(row=row, column=4, value=datetime(2026, 10, index, 8, 0)).number_format = TIME_FORMAT
        ws.cell(row=row, column=5, value=OLD_STAMP).number_format = TIME_FORMAT
        for offset, value in enumerate(counts):
            ws.cell(row=row, column=6 + offset, value=value)
    ws.cell(row=4, column=8).number_format = APPROX_NUMBER_FORMAT  # last run was approx
    for letter, width in {"A": 4, "B": 46.8, "C": 32, "E": 26, "F": 12.4}.items():
        ws.column_dimensions[letter].width = width
    other = wb.create_sheet("Tổng hợp")
    other["A1"] = "Ghi chú tay"
    other["B2"] = 42
    other["B2"].fill = PatternFill("solid", fgColor="FFFFF2CC")
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _row(key, status="ok", read_reason="", **fields):
    record = {"__row_key": key, "__url": f"https://social.example/{key}",
              "__read_status": status, "__read_reason": read_reason}
    for name in FIELDS:
        value, approx, reason = fields.get(name, (None, False, "missing"))
        record[name], record[f"{name}__approx"], record[f"{name}__reason"] = value, approx, reason
    return record


def _frame(*records) -> pd.DataFrame:
    frame = pd.DataFrame(list(records))
    for name in FIELDS:  # the H4 frame dtype
        if name in frame.columns:
            frame[name] = frame[name].astype("Int64")
    return frame


def _update(frame, data=None, **kw) -> TemplateUpdate:
    kw.setdefault("stamp", STAMP)
    kw.setdefault("note", NOTE)
    return update_cells_by_key(frame, data or _workbook(), sheet="Sheet1", key=KEY, set=SET,
                               now=NOW, **kw)


def _ws(content: bytes, sheet: str = "Sheet1"):
    return openpyxl.load_workbook(io.BytesIO(content))[sheet]


def _snapshot(ws, skip_cols=frozenset()):
    out = {}
    for row in ws.iter_rows():
        for cell in row:
            if cell.column in skip_cols:
                continue
            out[cell.coordinate] = (
                cell.value, cell.number_format, cell.font.b, cell.font.u, cell.font.color and
                cell.font.color.rgb, cell.fill.fgColor.rgb,
                cell.hyperlink.target if cell.hyperlink else None,
            )
    return out


MIXED = (
    _row("r2", reactions=(2400, False, ""), comments=(5, False, ""), shares=(20, False, "")),
    _row("r3", status="partial", reactions=(4400, False, ""),
         comments=(None, False, "comments_restricted"), shares=(170, False, "")),
    _row("r4", status="failed", read_reason="login_required"),
)


# ── values ────────────────────────────────────────────────────────────────────────


def test_writes_only_verified_cells_and_keeps_failed_rows():
    result = _update(_frame(*MIXED))
    assert isinstance(result, TemplateFill) and result.sheet == "Sheet1" and result.rows == 3
    ws = _ws(result.content)
    assert [ws.cell(row=2, column=c).value for c in (6, 7, 8)] == [2400, 5, 20]
    assert [ws.cell(row=3, column=c).value for c in (6, 7, 8)] == [4400, None, 170]
    assert [ws.cell(row=4, column=c).value for c in (6, 7, 8)] == [37485, 391, 1300]
    assert ws.cell(row=2, column=9).value == "✅ Đã cập nhật đủ 3 chỉ số"
    assert ws.cell(row=3, column=9).value == (
        "⚠ Bình luận: trang giới hạn bình luận, không xác minh được — giữ nguyên")
    assert ws.cell(row=4, column=9).value == (
        "❌ 25/10 09:30 không lấy được dữ liệu: trình duyệt chưa đăng nhập trang này"
        " — giữ nguyên số cũ")


def test_null_value_without_reason_reads_as_missing():
    frame = _frame(_row("r2", reactions=(2400, False, ""), comments=(None, False, None),
                        shares=(20, False, "")))
    ws = _ws(_update(frame).content)
    assert ws.cell(row=2, column=7).value == 4
    assert ws.cell(row=2, column=9).value == "⚠ Bình luận: trang không hiển thị số này — giữ nguyên"


def test_drop_rule_keeps_suspicious_old_value():
    """Red-when-removed: without the drop rule 1000 → 500 would be written."""
    data = _workbook(old=((1000, 40, 19),))
    frame = _frame(_row("r2", reactions=(500, False, ""), comments=(1, False, ""),
                        shares=(16, False, "")))
    result = _update(frame, data)
    ws = _ws(result.content)
    assert ws.cell(row=2, column=6).value == 1000          # 50 % drop on a base ≥ 50 ⇒ kept
    assert ws.cell(row=2, column=7).value == 1             # base 40 < 50 ⇒ not checked
    assert ws.cell(row=2, column=8).value == 16            # 19 → 16 is a 16 % drop ⇒ written
    assert ws.cell(row=2, column=9).value == (
        "⚠ Lượt reaction: giảm bất thường so với lần trước — giữ nguyên")
    reaction = next(d for d in result.diff if d["field"] == "reactions")
    assert reaction["old"] == 1000 and reaction["new"] is None


def test_approx_value_is_numeric_with_the_approx_format():
    frame = _frame(
        _row("r2", reactions=(2400, False, ""), comments=(5, False, ""), shares=(1300, True, "")),
        _row("r4", reactions=(37500, False, ""), comments=(391, False, ""), shares=(1310, False, "")),
    )
    ws = _ws(_update(frame).content)
    assert ws.cell(row=2, column=8).value == 1300
    assert ws.cell(row=2, column=8).number_format == '[>=1000000]"~"0.0,,"Tr";[>=1000]"~"0.0,"K";0'
    assert ws.cell(row=2, column=9).value == "✅ Lượt chia sẻ: trang chỉ hiện số làm tròn (~1,3K)"
    # The previous run's approx format is cleared once the value is exact again.
    assert ws.cell(row=4, column=8).number_format == "General"
    assert [approx_text(v) for v in (1300, 2_400_000, 19)] == ["~1,3K", "~2,4Tr", "19"]


def test_stamp_only_when_a_value_was_written_and_keeps_the_column_format():
    frame = _frame(
        _row("r2", reactions=(2400, False, ""), comments=(5, False, ""), shares=(20, False, "")),
        _row("r3"),                                   # read ok but every value null
        _row("r4", status="failed", read_reason="timeout"),
    )
    ws = _ws(_update(frame).content)
    assert ws.cell(row=2, column=5).value == NOW
    assert ws.cell(row=2, column=5).number_format == TIME_FORMAT
    assert ws.cell(row=3, column=5).value == OLD_STAMP
    assert ws.cell(row=4, column=5).value == OLD_STAMP


def test_stamp_on_a_general_cell_takes_the_column_date_format():
    data = _workbook()
    wb = openpyxl.load_workbook(io.BytesIO(data))
    wb["Sheet1"].cell(row=3, column=5).value = None
    wb["Sheet1"].cell(row=3, column=5).number_format = "General"
    buf = io.BytesIO()
    wb.save(buf)
    frame = _frame(_row("r3", reactions=(4400, False, "")))
    ws = _ws(_update(frame, buf.getvalue()).content)
    assert ws.cell(row=3, column=5).value == NOW
    assert ws.cell(row=3, column=5).number_format == TIME_FORMAT


# ── layout preservation ───────────────────────────────────────────────────────────


def test_note_column_is_created_with_the_header_style():
    ws = _ws(_update(_frame(*MIXED)).content)
    head = ws.cell(row=1, column=9)
    assert head.value == "Ghi chú cập nhật"
    assert head.font.b is True and head.fill.fgColor.rgb == "FF305496"
    assert ws.column_dimensions["I"].width == 60


def test_existing_note_column_is_reused_and_missing_one_without_create_fails():
    ws = _ws(_update(_frame(*MIXED), _workbook(note_col=True)).content)
    assert ws.cell(row=1, column=10).value is None
    assert ws.cell(row=2, column=9).value.startswith("✅")
    with pytest.raises(ValueError, match="không có cột ghi chú"):
        _update(_frame(*MIXED), note={"header": "Ghi chú cập nhật"})


def test_untouched_cells_sheets_and_widths_are_kept():
    """Red-when-removed for hyperlink preservation: the Link column keeps its targets."""
    data = _workbook()
    before_wb = openpyxl.load_workbook(io.BytesIO(data))
    result = _update(_frame(*MIXED), data)
    after_wb = openpyxl.load_workbook(io.BytesIO(result.content))
    before, after = before_wb["Sheet1"], after_wb["Sheet1"]
    assert _snapshot(after, TARGET_COLS) == _snapshot(before, TARGET_COLS)
    assert [after.cell(row=r, column=2).hyperlink.target for r in (2, 3, 4)] == [
        "https://social.example/post/1", "https://social.example/post/2",
        "https://social.example/post/3"]
    assert _snapshot(after_wb["Tổng hợp"]) == _snapshot(before_wb["Tổng hợp"])
    for letter in "ABCEF":
        assert after.column_dimensions[letter].width == before.column_dimensions[letter].width
    assert after_wb.sheetnames == before_wb.sheetnames


def test_rows_not_in_the_frame_are_untouched():
    data = _workbook()
    result = _update(_frame(MIXED[0]), data)
    ws, old = _ws(result.content), _ws(data)
    for row in (3, 4):
        assert [ws.cell(row=row, column=c).value for c in range(1, 9)] == [
            old.cell(row=row, column=c).value for c in range(1, 9)]
        assert ws.cell(row=row, column=9).value is None


# ── notes + diff ──────────────────────────────────────────────────────────────────


def test_reason_text_covers_codes_and_falls_back_with_the_code():
    for code in ("login_wall", "post_id_not_found", "id_mismatch", "post_not_in_page",
                 "page_no_data", "missing", "unparsed", "comments_restricted",
                 "drop_suspicious", "link_invalid"):
        assert reason_text(code) and code not in reason_text(code)
    assert reason_text("step_3_capture_too_large") == "trang quá lớn để lưu lại"
    # R-20 — RED when the code falls back to the generic sentence (or to page_no_data's).
    unreachable = "không mở được trang (mạng/VPN chặn hoặc trang không phản hồi)"
    assert reason_text("step_1_page_unreachable") == unreachable
    assert reason_text("page_unreachable") == unreachable
    assert reason_text("weird_code") == "lỗi khi đọc trang (weird_code)"
    assert reason_text(None) == "không rõ lý do"


def test_failed_row_note_uses_the_generic_text_for_unknown_codes():
    frame = _frame(_row("r2", status="failed", read_reason="device_exploded"))
    ws = _ws(_update(frame).content)
    assert ws.cell(row=2, column=9).value == (
        "❌ 25/10 09:30 không lấy được dữ liệu: lỗi khi đọc trang (device_exploded)"
        " — giữ nguyên số cũ")


def test_diff_lists_every_row_and_field():
    result = _update(_frame(*MIXED))
    assert len(result.diff) == 9
    first = result.diff[0]
    assert first == {"row_key": "r2", "label": "Lượt reaction", "field": "reactions",
                     "old": 2346, "new": 2400, "approx": False,
                     "note": "✅ Đã cập nhật đủ 3 chỉ số"}
    comment_r3 = next(d for d in result.diff if d["row_key"] == "r3" and d["field"] == "comments")
    assert comment_r3["label"] == "Bình luận" and comment_r3["old"] is None
    assert comment_r3["new"] is None and comment_r3["note"].startswith("⚠")
    failed = [d for d in result.diff if d["row_key"] == "r4"]
    assert [(d["old"], d["new"]) for d in failed] == [(37485, None), (391, None), (1300, None)]


def test_all_rows_failed_frame_without_field_columns_is_accepted():
    frame = pd.DataFrame([{"__row_key": "r2", "__url": "x", "__read_status": "failed",
                           "__read_reason": "device_offline"}])
    result = _update(frame)
    assert _ws(result.content).cell(row=2, column=9).value.startswith("❌")
    assert {d["new"] for d in result.diff} == {None}


# ── text fields (H11 §6) ─────────────────────────────────────────────────────────

TEXT_ITEM = {"header": "Mô tả", "from": "title", "approx_from": "title__approx",
             "reason_from": "title__reason", "label": "Tiêu đề", "kind": "text"}
SET_TEXT = [*SET, TEXT_ITEM]


def _text_frame(title, *, approx=False, reason=""):
    """Row r2 with every number read, and the text field ``title`` (dtype object, H11 §4)."""
    record = _row("r2", reactions=(2400, False, ""), comments=(5, False, ""),
                  shares=(20, False, ""))
    record.update({"title": title, "title__approx": approx, "title__reason": reason})
    frame = _frame(record)
    frame["title"] = frame["title"].astype(object)
    return frame


def _text_update(frame, data=None):
    return update_cells_by_key(frame, data or _workbook(), sheet="Sheet1", key=KEY,
                               set=SET_TEXT, stamp=STAMP, note=NOTE, now=NOW)


def _edited(**cells) -> bytes:
    """``_workbook()`` with Sheet1 ``cells`` set (value or ``(value, number_format)``)."""
    wb = openpyxl.load_workbook(io.BytesIO(_workbook()))
    for ref, spec in cells.items():
        value, fmt = spec if isinstance(spec, tuple) else (spec, None)
        wb["Sheet1"][ref] = value
        if fmt:
            wb["Sheet1"][ref].number_format = fmt
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_text_field_writes_the_string_and_diffs_it():
    result = _text_update(_text_frame("Video mới — 10 mẹo"))
    ws = _ws(result.content)
    assert ws["C2"].value == "Video mới — 10 mẹo" and ws["C2"].data_type == "s"
    assert [ws.cell(row=2, column=c).value for c in (6, 7, 8)] == [2400, 5, 20]
    assert ws["I2"].value == "✅ Đã cập nhật đủ 4 chỉ số"   # same note as numbers
    title = next(d for d in result.diff if d["field"] == "title")
    assert title == {"row_key": "r2", "label": "Tiêu đề", "field": "title",
                     "old": "Mô tả 1", "new": "Video mới — 10 mẹo", "approx": False,
                     "note": "✅ Đã cập nhật đủ 4 chỉ số"}


@pytest.mark.parametrize("raw", ["=HYPERLINK(\"http://x\")", "+84 tin", "-giảm giá", "@all",
                                 "\tthụt", "\rdòng"])
def test_text_field_escapes_a_formula_looking_value(raw):
    """Red-when-removed: without the guard ``=…`` becomes a live formula in the copy."""
    result = _text_update(_text_frame(raw))
    cell = _ws(result.content)["C2"]
    assert cell.value == "'" + raw and cell.data_type == "s"
    assert next(d for d in result.diff if d["field"] == "title")["new"] == "'" + raw


@pytest.mark.parametrize("raw, written", [("Mở\x00 bán\x08", "Mở bán"),
                                           ("\x01=SUM(A1)", "'=SUM(A1)")])
def test_text_field_drops_characters_a_worksheet_cannot_hold(raw, written):
    """Red-when-removed: openpyxl raised ``IllegalCharacterError`` and the whole copy was
    lost; the formula guard runs on the cleaned text (a hidden ``\x01`` cannot shield ``=``)."""
    result = _text_update(_text_frame(raw))
    cell = _ws(result.content)["C2"]
    assert cell.value == written and cell.data_type == "s"


def test_text_field_skips_the_drop_check():
    """Red-when-removed: a numeric old value ≥ the base would be compared with the text."""
    result = _text_update(_text_frame("Tiêu đề mới"), _edited(C2=1000))
    assert _ws(result.content)["C2"].value == "Tiêu đề mới"


def test_text_field_ignores_approx_and_resets_an_approx_format():
    result = _text_update(_text_frame("Tiêu đề", approx=True),
                          _edited(C2=("cũ", APPROX_NUMBER_FORMAT)))
    ws = _ws(result.content)
    assert ws["C2"].value == "Tiêu đề" and ws["C2"].number_format == "General"
    assert ws["I2"].value == "✅ Đã cập nhật đủ 4 chỉ số"   # no "số làm tròn" part
    assert next(d for d in result.diff if d["field"] == "title")["approx"] is False


@pytest.mark.parametrize("title, reason, why", [
    # A text column never says "số" (R-15): field reasons get the text wording …
    (None, "missing", "trang không hiển thị nội dung này"),
    (None, "unparsed", "không đọc được nội dung này"),
    (None, None, "trang không hiển thị nội dung này"),
    ("", "", "trang không hiển thị nội dung này"),
    (12, "", "trang không hiển thị nội dung này"),  # not a str ⇒ never written
    # … page-level reasons keep their one sentence.
    (None, "login_wall", "trang yêu cầu đăng nhập / chặn truy cập"),
])
def test_text_field_without_a_value_keeps_the_old_cell_with_the_reason(title, reason, why):
    result = _text_update(_text_frame(title, reason=reason))
    ws = _ws(result.content)
    assert ws["C2"].value == "Mô tả 1"
    assert ws["I2"].value == f"⚠ Tiêu đề: {why} — giữ nguyên"
    assert ws["E2"].value == NOW                      # the numbers were still written
    entry = next(d for d in result.diff if d["field"] == "title")
    assert entry["old"] == "Mô tả 1" and entry["new"] is None


def test_number_items_keep_their_rules_next_to_a_text_item():
    """A text item in the set changes nothing for numbers: drop rule + approx still apply."""
    record = _row("r2", reactions=(500, False, ""), comments=(5, False, ""),
                  shares=(1300, True, ""))
    record.update({"title": "x", "title__approx": False, "title__reason": ""})
    ws = _ws(_text_update(_frame(record), _workbook(old=((1000, 4, 19),))).content)
    assert ws["F2"].value == 1000                                  # drop kept
    assert ws["H2"].value == 1300 and ws["H2"].number_format == APPROX_NUMBER_FORMAT
    assert ws["I2"].value == ("⚠ Lượt reaction: giảm bất thường so với lần trước — giữ nguyên; "
                              "Lượt chia sẻ: trang chỉ hiện số làm tròn (~1,3K)")


def test_unknown_set_kind_fails_loud_and_the_request_keeps_kind():
    with pytest.raises(ValueError, match="'set\\[\\].kind'"):
        update_cells_by_key(_text_frame("x"), _workbook(), sheet=None, key=KEY,
                            set=[{**TEXT_ITEM, "kind": "date"}])
    template = {"input": "file", "mode": "update_by_key", "key": KEY, "set": SET_TEXT}
    (request,) = normalize_deliverables(_deliverable(template))
    assert request.template["set"][-1]["kind"] == "text"


# ── fail-loud ─────────────────────────────────────────────────────────────────────


def _with_part(data: bytes, name: str) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as src, zipfile.ZipFile(out, "w") as dst:
        for item in src.infolist():
            dst.writestr(item, src.read(item.filename))
        dst.writestr(name, b"\x00")
    return out.getvalue()


@pytest.mark.parametrize("part", ["xl/vbaProject.bin", "xl/media/image1.png", "xl/charts/c1.xml"])
def test_lossy_workbook_is_refused(part):
    with pytest.raises(WorkbookUnsupportedError):
        _update(_frame(*MIXED), _with_part(_workbook(), part))


@pytest.mark.parametrize("frame, message", [
    (_frame(_row("row2")), "khoá dòng không hợp lệ"),
    (_frame(_row("r2"), _row("r2")), "xuất hiện nhiều lần"),
    (_frame(_row("r1")), "không nằm trong bảng"),
    (_frame(_row("r9")), "không nằm trong bảng"),
    (_frame(_row("r2")).drop(columns=["shares"]), "thiếu cột: shares"),
])
def test_bad_frames_fail_loud(frame, message):
    with pytest.raises(ValueError, match=message):
        _update(frame)


def test_bad_config_fails_loud():
    with pytest.raises(ValueError, match="kind='sheet_row'"):
        update_cells_by_key(_frame(_row("r2")), _workbook(), sheet=None,
                            key={"from": "__row_key", "kind": "column"}, set=SET)
    with pytest.raises(ValueError, match="không có cột 'Lượt xem'"):
        update_cells_by_key(_frame(_row("r2")), _workbook(), sheet=None, key=KEY,
                            set=[{"header": "Lượt xem", "from": "reactions"}])
    with pytest.raises(ValueError, match="không có cột 'Ngày cập nhật'"):
        _update(_frame(_row("r2")), stamp={"header": "Ngày cập nhật"})


# ── renderer wiring (template.mode) ───────────────────────────────────────────────


def _deliverable(template):
    return {"deliverables": [{"channel": "download", "format": "xlsx",
                              "filename": "posts.xlsx", "template": template}]}


def test_fill_mode_request_shape_is_unchanged():
    (request,) = normalize_deliverables(_deliverable({"input": "file", "sheet": "Sheet1"}))
    assert request.template == {"input": "file", "sheet": "Sheet1"}
    with pytest.raises(ValueError, match="'input' and 'sheet'"):
        normalize_deliverables(_deliverable({"input": "file"}))
    with pytest.raises(ValueError, match="mode must be one of"):
        normalize_deliverables(_deliverable({"input": "file", "sheet": "S", "mode": "merge"}))


def test_update_by_key_request_validates_its_members():
    template = {"input": "file", "mode": "update_by_key", "key": KEY, "set": SET,
                "stamp": STAMP, "note": NOTE}
    (request,) = normalize_deliverables(_deliverable(template))
    assert request.template == {"input": "file", "mode": "update_by_key", "key": KEY,
                                "set": SET, "stamp": STAMP, "note": NOTE}
    for bad in ({"key": {"from": "__row_key"}}, {"set": []}, {"set": [{"header": "x"}]},
                {"note": {"create": True}}):
        with pytest.raises(ValueError, match="update_by_key template"):
            normalize_deliverables(_deliverable({**template, **bad}))


def test_render_delivery_update_by_key_returns_copy_and_diff():
    data = _workbook()
    template = {"input": "file", "sheet": "Sheet1", "mode": "update_by_key", "key": KEY,
                "set": SET, "stamp": STAMP, "note": NOTE}
    (request,) = normalize_deliverables(_deliverable(template))
    frame = _frame(*MIXED)
    report = CanonicalReport("table", (), {}, {}, frame)
    diff: list = []
    warnings: list = []
    delivery = render_delivery(report, request, "vi", template_loader=lambda _t: data,
                               warnings=warnings, diff=diff)
    ws = _ws(delivery.content)
    assert ws.cell(row=2, column=6).value == 2400 and ws.cell(row=4, column=6).value == 37485
    assert len(diff) == 9 and warnings == []
    assert delivery.filename == "posts.xlsx"


# ── the real list file (read-only) ───────────────────────────────────────────────


@pytest.mark.skipif(not REAL_SAMPLE.is_file(), reason="real sample not present on this machine")
def test_real_sample_round_trip_keeps_links_and_layout():
    data = REAL_SAMPLE.read_bytes()
    keys = [r["row_key"] for r in link_rows(data, REAL_SAMPLE.name, "Link")]
    frame = _frame(
        _row(keys[0], reactions=(2400, False, ""), comments=(5, False, ""), shares=(20, False, "")),
        _row(keys[1], status="failed", read_reason="login_wall"),
        _row(keys[2], reactions=(37600, False, ""), comments=(400, False, ""),
             shares=(1400, True, "")),
    )
    result = update_cells_by_key(frame, data, sheet=None, key=KEY, set=SET, stamp=STAMP,
                                 note=NOTE, now=NOW)
    before = openpyxl.load_workbook(io.BytesIO(data)).active
    after = openpyxl.load_workbook(io.BytesIO(result.content)).active
    assert _snapshot(after, TARGET_COLS) == _snapshot(before, TARGET_COLS)
    assert {k: v.width for k, v in after.column_dimensions.items()} == {
        k: v.width for k, v in before.column_dimensions.items()}
    assert after.max_column == before.max_column  # the note column already exists
    assert after["F2"].value == 2400 and after["E2"].value == NOW
    assert after["F3"].value == before["F3"].value and after["E3"].value == before["E3"].value
    assert after["H4"].value == 1400 and after["H4"].number_format == APPROX_NUMBER_FORMAT
    assert after["I3"].value.startswith("❌")
