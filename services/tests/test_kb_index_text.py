"""#2967 B10 — what a chunk is INDEXED as carries the document title, cell breaks as spaces.

RED before the fix: ``chunk_embedding_text`` took no title and kept ``<br>`` glued to
the cell words, so a one-chunk table document whose subject is only in its title
("… cho cấp quản lý 2026") and a hotel-limit cell split by ``<br>`` were indexed
without the words a question uses.
"""
from __future__ import annotations

from services.runtime.knowledge import chunk_pack as cp
from services.runtime.knowledge import reembed

TITLE = "Chính sách khám sức khoẻ cho cấp quản lý 2026"
TABLE = "|Stt|Nội dung|\n|---|---|\n|1|Khám tập trung<br>tại bệnh viện|"


def test_title_leads_the_embedded_head():
    text = cp.chunk_embedding_text("", TABLE, TITLE)
    assert text.splitlines()[0] == TITLE
    assert "quản lý" in text


def test_title_and_breadcrumb_share_one_head():
    text = cp.chunk_embedding_text("Điều 5 › Khoản 4", "Mức phòng", "Quy định đi công tác")
    assert text == "Quy định đi công tác › Điều 5 › Khoản 4\nMức phòng"


def test_cell_breaks_become_spaces_in_the_indexed_body():
    text = cp.chunk_embedding_text("", "|Khách<br>sạn<BR/>tối đa<br />500.000|", "")
    assert "<br" not in text.lower()
    assert "Khách sạn tối đa 500.000" in text


def test_no_title_keeps_the_previous_shape():
    assert cp.chunk_embedding_text("Chương II › Điều 5", "Điều 5. Nghỉ phép") == (
        "Chương II › Điều 5\nĐiều 5. Nghỉ phép")
    assert cp.chunk_embedding_text("", "Lời mở đầu.") == "Lời mở đầu."


def test_reembed_composes_the_same_text_as_ingest():
    """The re-embed CLI must embed exactly what ingest embeds (title included)."""
    pair = reembed._BY_NAME["kb_chunk"].pairs[0]
    assert pair.title_col == "doc_title"
    row = {"t0": TABLE, "ctx0": "Điều 1", "ti0": TITLE}
    assert reembed._embed_source(pair, row) == cp.chunk_embedding_text("Điều 1", TABLE, TITLE)


def test_a_title_the_breadcrumb_already_leads_with_is_not_repeated():
    """A Markdown H1 puts the title at the head of ``section_path`` already."""
    text = cp.chunk_embedding_text("Quy định nghỉ phép › Điều 5", "Mười hai ngày.",
                                   "Quy định nghỉ phép")
    assert text == "Quy định nghỉ phép › Điều 5\nMười hai ngày."
