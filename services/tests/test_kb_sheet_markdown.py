"""xlsx → Markdown for KB ingest (knowledge/sheet_markdown + source_parse wiring)."""
from __future__ import annotations

import io

import pytest
from openpyxl import Workbook

from services.runtime.knowledge.sheet_markdown import SheetParseError, xlsx_to_markdown
from services.runtime.knowledge.source_parse import SourceParseError, to_markdown
from services.runtime.knowledge.structure import split_sections


def _xlsx(rows_by_sheet: dict[str, list[list]]) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)
    for name, rows in rows_by_sheet.items():
        ws = wb.create_sheet(name)
        for r in rows:
            ws.append(r)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def test_header_table_becomes_one_block_per_row():
    data = _xlsx({"Phụ cấp": [
        ["Ban hành kèm theo Quyết định số 40/QĐ"],
        ["STT", "Loại phụ cấp", "Mức (VNĐ)"],
        [1, "Thuê nhà", 1500000],
        [2, "Xăng xe", 500000.0],
        [None, None, None],
    ]})
    md = xlsx_to_markdown(data, "pc.xlsx")
    assert "## Phụ cấp" in md
    assert "Ban hành kèm theo Quyết định số 40/QĐ" in md
    # R-3 (kb-feedback-wave): the row is named by its key value, not by "dòng N"
    # and not by the STT cell either — "### Phụ cấp · 1" is the same coordinate in
    # a value's clothes. The full contract (ranking, tie-break, ordinal fallback)
    # is pinned in test_kb_sheet_labels.py.
    assert "### Phụ cấp · Thuê nhà" in md and "- Mức (VNĐ): 1500000" in md
    assert "### Phụ cấp · Xăng xe" in md
    assert not [h for h in md.splitlines()
                if h.startswith("### ") and h.split(" · ")[-1].isdigit()], md
    assert "- Mức (VNĐ): 500000" in md  # integral float is not rendered as 500000.0
    assert md.count("### ") == 2  # the empty row produced no block


def test_free_text_sheet_is_kept_as_paragraphs():
    md = xlsx_to_markdown(_xlsx({"CS": [["I. ĐỊNH NGHĨA"], ["Nhân viên được hỗ trợ 2 ngày."]]}))
    assert "I. ĐỊNH NGHĨA" in md and "Nhân viên được hỗ trợ 2 ngày." in md


def test_rows_split_into_searchable_sections():
    rows = [["Câu hỏi", "Trả lời"]] + [[f"Hỏi {i}?", f"Đáp {i}."] for i in range(30)]
    md = to_markdown(_xlsx({"QA": rows}), "qa.xlsx").markdown
    assert len(split_sections(md)) >= 30


def test_source_parse_accepts_xlsx_and_rejects_xls():
    parsed = to_markdown(_xlsx({"A": [["x", "y"], [1, 2]]}), "a.xlsx")
    assert parsed.format_id == "excel"
    with pytest.raises(SourceParseError) as exc:
        to_markdown(b"\xd0\xcf\x11\xe0" + b"\0" * 600, "old.xls")
    assert exc.value.code == "unsupported_format"


def test_corrupt_workbook_fails_loud():
    with pytest.raises(SheetParseError):
        xlsx_to_markdown(b"PK\x03\x04 not really a zip", "bad.xlsx")


def test_empty_workbook_is_rejected():
    with pytest.raises(SourceParseError):
        to_markdown(_xlsx({"Empty": []}), "e.xlsx")


def test_curated_qa_rows_become_verbatim_faq_proposals():
    """A Q&A sheet row is proposed as-is (question = search key, answer verbatim)."""
    from services.runtime.knowledge.faq_gen import propose_for_sections

    rows = [["STT", "Phân loại", "CÂU HỎI", "TRẢ LỜI (cập nhật 30/09/2026)"],
            [1, "BHXH", "Thẻ BHYT giấy còn dùng được không?", "Từ 01/6/2021 dùng thẻ trên VssID."],
            [2, "Phép", "Khi nào được cộng phép?", "Làm việc > 15 ngày/tháng được cộng 01 ngày phép."]]
    md = to_markdown(_xlsx({"QA": rows}), "qa.xlsx").markdown
    out = propose_for_sections(split_sections(md), tenant_id="t1", mock=True, max_sections=1)
    qa = {f.question: f.answer_spans for f in out.faqs}
    assert qa["Thẻ BHYT giấy còn dùng được không?"] == ("Từ 01/6/2021 dùng thẻ trên VssID.",)
    assert qa["Khi nào được cộng phép?"] == ("Làm việc > 15 ngày/tháng được cộng 01 ngày phép.",)
    for f in out.faqs:  # every span is verbatim in the section text (gate condition 1)
        assert all(span in md for span in f.answer_spans)


def test_short_answer_span_is_widened_to_its_sentence():
    from services.runtime.knowledge.faq_gen import expand_to_sentence

    text = ("### Điều 3. Ca trực cuối tuần\n\n1. Nhân viên ngành ICT trực cuối tuần được "
            "nghỉ bù 1 ngày. Ca trực ghi vào bảng công.")
    assert expand_to_sentence("1 ngày", text) == \
        "Nhân viên ngành ICT trực cuối tuần được nghỉ bù 1 ngày."
    assert expand_to_sentence("không có", text) == "không có"


def test_title_row_with_date_is_not_header():
    md = xlsx_to_markdown(_xlsx({"PC": [
        ["Thời gian áp dụng", "01/07/2022"],
        ["Loại", "Mức"],
        ["Thuê nhà", 1500000],
        ["Xăng xe", 500000],
    ]}))
    assert "Thời gian áp dụng 01/07/2022" in md
    assert "### PC · Thuê nhà" in md and "- Mức: 1500000" in md
    assert "- Thời gian áp dụng:" not in md


def test_long_policy_sentence_is_not_header():
    from services.runtime.knowledge.sheet_markdown import _header_index

    long = "Nhân viên được hưởng chế độ này khi đáp ứng đầy đủ các điều kiện sau đây"
    assert len(long) > 60
    assert _header_index([[long, "x"], ["Loại", "Mức"], ["a", "b"]]) == 1


def test_pure_number_row_is_not_header():
    from services.runtime.knowledge.sheet_markdown import _header_index

    assert _header_index([["2022", "1500000"], ["Loại", "Mức"], ["a", "b"]]) == 1


def test_header_needs_data_in_same_column_below():
    from services.runtime.knowledge.sheet_markdown import _header_index

    rows = [["A", "B", ""], ["", "", "x"], ["Loại", "Mức", ""], ["a", "b", ""]]
    assert _header_index(rows) == 2


def test_no_candidate_falls_back_to_first_two_cell_row():
    from services.runtime.knowledge.sheet_markdown import _header_index

    assert _header_index([["Tiêu đề"], ["01/07/2022", "5"], ["x", "y"]]) == 1
    assert _header_index([["chỉ một ô"], ["khác"]]) is None


def test_year_header_over_numeric_data_stays_header():
    md = xlsx_to_markdown(_xlsx({"PC": [
        ["Loại", "2022", "2023"],
        ["Thuê nhà", "1500000", "1600000"],
        ["Xăng xe", "500000", "550000"],
    ]}))
    assert "### PC · Thuê nhà" in md and "- 2023: 1600000" in md
