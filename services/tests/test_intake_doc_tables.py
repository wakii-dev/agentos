"""Intake doc-table extraction — the uploaded BRD's process steps live in a TABLE.

Root cause of "the LLM collapsed my 7-step BRD into 1 vague op": ``parse_uploaded_doc``
returned only ``content.text`` (paragraphs), DROPPING ``content.tables`` — so the LLM
saw a 2-line title and guessed. These tests pin that the table rows are now flattened
into the text the extractor receives.
"""
from __future__ import annotations

import services.api._intake_helpers as h
from services.api._intake_helpers import _render_doc_tables, parse_uploaded_doc


def test_render_doc_tables_pipe_delimits_rows():
    tables = [[["Bước", "Hành Động", "Output"], ["2.3", "Xóa dòng", "File đã lọc"]]]
    out = _render_doc_tables(tables)
    assert out == "Bước | Hành Động | Output\n2.3 | Xóa dòng | File đã lọc"


def test_render_doc_tables_skips_empty_rows_and_blocks_tables():
    tables = [
        [["a", "b"], ["", "  "], ["c", "d"]],   # middle row all-blank → skipped
        [["x", "y"]],
    ]
    out = _render_doc_tables(tables)
    assert out == "a | b\nc | d\n\nx | y"


def test_render_doc_tables_flattens_newlines_in_cells():
    assert _render_doc_tables([[["line1\nline2", "z"]]]) == "line1 line2 | z"


def test_render_doc_tables_non_list_degrades_to_empty():
    assert _render_doc_tables(None) == ""
    assert _render_doc_tables("nope") == ""
    assert _render_doc_tables([]) == ""


def test_parse_uploaded_doc_appends_table_rows_to_text(monkeypatch):
    """The fix: a doc whose steps are in a TABLE must surface those rows in the text
    the LLM sees — not just the title paragraph."""
    def _fake_parse_document(_path, *a, **k):
        return {
            "ok": True,
            "content": {
                "text": "Quy trình xử lý dữ liệu báo cáo nội bộ",
                "tables": [[
                    ["2.3", "Loại bỏ dòng", "Xóa dòng cột TenSP chứa 'vật phẩm' VÀ 'cục nóng'"],
                    ["2.5", "Chuẩn hóa ngày", "Cột E → dd/MM/yyyy"],
                ]],
            },
            "metadata": {},
        }
    monkeypatch.setattr(h, "parse_uploaded_doc", parse_uploaded_doc)  # ensure the real fn
    monkeypatch.setattr(
        "services.runtime.onboarding.doc_parser.parse_document", _fake_parse_document
    )
    text = parse_uploaded_doc("/tmp/whatever.docx")
    # the title paragraph survives…
    assert "Quy trình xử lý" in text
    # …AND the table steps the LLM previously never saw are now present
    assert "2.3" in text and "vật phẩm" in text and "cục nóng" in text
    assert "2.5" in text and "dd/MM/yyyy" in text


def test_parse_uploaded_doc_blank_path_is_empty():
    assert parse_uploaded_doc("") == ""
    assert parse_uploaded_doc(None) == ""
