"""Spec ``kb-chat-clarify-pick`` R-8 — a merged docx cell is written ONCE.

python-docx returns a horizontally merged cell once per grid column it spans; the pipe
table used to carry every such cell twice (dev kb_chunk 4212: 3759 chars for 1904 of
content). The fixture is built the way the real policy table is: 5 grid columns
(Stt | gap | Nội dung | gap | Thông tin) where each body row merges columns 1-2 and 3-4.
"""
from __future__ import annotations

from io import BytesIO

from docx import Document

from services.runtime.onboarding import doc_parser


def _docx_bytes(build) -> bytes:
    doc = Document()
    build(doc)
    out = BytesIO()
    doc.save(out)
    return out.getvalue()


def _rows(content: bytes) -> list[list[str]]:
    parsed = doc_parser.parse_document_bytes(content, "x.docx", max_pages=50)
    assert parsed["ok"], parsed
    blocks = [b for b in parsed["content"]["blocks"] if b["kind"] == "table"]
    return blocks[0]["rows"]


def _policy_table(doc) -> None:
    table = doc.add_table(rows=3, cols=5)
    for j, text in enumerate(["Stt", "", "Nội dung", "", "Thông tin chi tiết"]):
        table.cell(0, j).text = text
    for i, (label, body) in enumerate([("Đối tượng", "CBNV ký HĐLĐ"), ("Hạn mức khám", "Tối đa 700.000 đồng/người")], 1):
        table.cell(i, 0).text = str(i)
        table.cell(i, 1).merge(table.cell(i, 2)).text = label
        table.cell(i, 3).merge(table.cell(i, 4)).text = body


def test_a_merged_cell_is_written_once_and_the_widths_stay_uniform():
    rows = _rows(_docx_bytes(_policy_table))
    assert rows == [
        ["Stt", "Nội dung", "Thông tin chi tiết"],
        ["1", "Đối tượng", "CBNV ký HĐLĐ"],
        ["2", "Hạn mức khám", "Tối đa 700.000 đồng/người"],
    ]
    assert len({len(r) for r in rows}) == 1


def test_the_flat_text_view_has_no_doubled_cell_either():
    parsed = doc_parser.parse_document_bytes(_docx_bytes(_policy_table), "x.docx", max_pages=50)
    assert parsed["content"]["tables"][0][2] == ["2", "Hạn mức khám", "Tối đa 700.000 đồng/người"]


def test_two_neighbours_with_the_same_words_but_no_merge_stay_two_cells():
    def build(doc):
        table = doc.add_table(rows=2, cols=3)
        for j, text in enumerate(["Loại", "Có", "Không"]):
            table.cell(0, j).text = text
        for j, text in enumerate(["Thưởng", "Có", "Có"]):
            table.cell(1, j).text = text

    assert _rows(_docx_bytes(build)) == [["Loại", "Có", "Không"], ["Thưởng", "Có", "Có"]]


def test_a_full_width_merged_row_is_written_once_and_blank_after():
    def build(doc):
        table = doc.add_table(rows=2, cols=3)
        for j, text in enumerate(["A", "B", "C"]):
            table.cell(0, j).text = text
        table.cell(1, 0).merge(table.cell(1, 2)).text = "Ghi chú chung"

    assert _rows(_docx_bytes(build)) == [["A", "B", "C"], ["Ghi chú chung", "", ""]]


def test_a_table_with_no_merge_is_unchanged():
    def build(doc):
        table = doc.add_table(rows=2, cols=2)
        for i, row in enumerate([["Mục", "Mức"], ["Ăn trưa", "35.000"]]):
            for j, text in enumerate(row):
                table.cell(i, j).text = text

    assert _rows(_docx_bytes(build)) == [["Mục", "Mức"], ["Ăn trưa", "35.000"]]
