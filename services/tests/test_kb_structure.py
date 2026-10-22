"""T-3 (spec kb-policy-chatbot): structural section/chunk splitting — PURE unit tests.

No DB, no LLM, no I/O: :mod:`services.runtime.knowledge.structure` must be
deterministic so ``content_hash`` is a stable incremental-sync key (R-19) and
``section_path`` is a citable address (R-04).
"""
from __future__ import annotations

from services.runtime.knowledge import structure as st

LEGAL_DOC = """Quyết định số QĐ-2026-015 về chế độ nghỉ phép.

Chương I
Quy định chung

Điều 1. Phạm vi áp dụng
Quy định này áp dụng cho toàn bộ nhân viên.

Chương II
Chế độ nghỉ

Mục 1
Nghỉ hằng năm

Điều 5. Nghỉ phép hằng năm
1. Nhân viên được nghỉ 12 ngày phép mỗi năm.
2. Nhân viên có 5 năm công tác liên tục được cộng thêm 1 ngày.
"""


def _paths(text: str) -> list[str]:
    return [s.section_path for s in st.split_sections(text)]


class TestSectionPaths:
    def test_vietnamese_legal_ladder(self):
        assert _paths(LEGAL_DOC) == [
            "",  # preamble before the first marker
            "Chương I",
            "Chương I › Điều 1",
            "Chương II",
            "Chương II › Mục 1",
            "Chương II › Mục 1 › Điều 5",
            "Chương II › Mục 1 › Điều 5 › Khoản 1",
            "Chương II › Mục 1 › Điều 5 › Khoản 2",
        ]

    def test_markdown_headings_nest_with_legal_markers(self):
        doc = "# Quy định nghỉ phép\n\n## Chương II\n\n### Điều 5. Nghỉ phép\nnội dung"
        assert _paths(doc) == [
            "Quy định nghỉ phép",
            "Quy định nghỉ phép › Chương II",
            "Quy định nghỉ phép › Chương II › Điều 5",
        ]

    def test_roman_numerals_normalised_upper(self):
        assert _paths("chương ii\nnội dung") == ["Chương II"]

    def test_explicit_khoan_marker(self):
        doc = "Điều 7. Thủ tục\nKhoản 1. Nộp đơn\nKhoản 2. Phê duyệt"
        assert _paths(doc) == [
            "Điều 7", "Điều 7 › Khoản 1", "Điều 7 › Khoản 2",
        ]

    def test_numbered_list_outside_dieu_is_not_a_khoan(self):
        """A plain numbered list must not explode into one section per bullet."""
        doc = "Hướng dẫn sử dụng\n1. Mở ứng dụng\n2. Đăng nhập\n3. Chọn menu"
        sections = st.split_sections(doc)
        assert [s.section_path for s in sections] == [""]
        assert "3. Chọn menu" in sections[0].text

    def test_flat_document_is_one_pathless_section(self):
        sections = st.split_sections("Chỉ là văn bản thuần.\nKhông có cấu trúc.")
        assert len(sections) == 1
        assert sections[0].section_path == ""
        assert sections[0].ord == 0

    def test_marker_line_stays_in_the_body_for_full_text_search(self):
        sections = st.split_sections(LEGAL_DOC)
        dieu5 = next(s for s in sections if s.section_path.endswith("Điều 5"))
        assert dieu5.text.startswith("Điều 5.")

    def test_ords_are_dense_and_ordered(self):
        sections = st.split_sections(LEGAL_DOC)
        assert [s.ord for s in sections] == list(range(len(sections)))


class TestContentHash:
    def test_deterministic_and_whitespace_insensitive(self):
        a = st.content_hash("Điều 5.  Nghỉ phép\n\nhằng   năm")
        b = st.content_hash(" Điều 5. Nghỉ phép hằng năm ")
        assert a == b
        assert len(a) == 64

    def test_different_text_different_hash(self):
        assert st.content_hash("12 ngày") != st.content_hash("13 ngày")

    def test_split_is_repeatable(self):
        first = [(s.section_path, s.content_hash) for s in st.split_sections(LEGAL_DOC)]
        second = [(s.section_path, s.content_hash) for s in st.split_sections(LEGAL_DOC)]
        assert first == second


class TestPageMarkers:
    DOC = ("<!-- page: 3 -->\nĐiều 1. Mở đầu\nnội dung\n"
           "<!-- page: 4 -->\nĐiều 2. Tiếp theo\nnội dung")

    def test_page_from_tracks_markers(self):
        sections = st.split_sections(self.DOC)
        assert [(s.section_path, s.page_from) for s in sections] == [
            ("Điều 1", 3), ("Điều 2", 4),
        ]

    def test_markers_are_stripped_from_stored_text(self):
        assert all("page:" not in s.text for s in st.split_sections(self.DOC))

    def test_find_page_markers(self):
        assert st.find_page_markers(self.DOC) == (3, 4)
        assert st.find_page_markers(LEGAL_DOC) == ()

    def test_no_markers_means_no_page(self):
        assert all(s.page_from is None for s in st.split_sections(LEGAL_DOC))

    def test_preamble_before_first_marker_gets_its_page(self):
        doc = "<!-- page: 1 -->\nLời mở đầu\n<!-- page: 2 -->\nĐiều 1. Nội dung\nchi tiết"
        assert [(s.section_path, s.page_from) for s in st.split_sections(doc)] == [
            ("", 1), ("Điều 1", 2),
        ]


TABLE_SECTION = """Điều 6. Bảng quy đổi ngày phép
| Thâm niên | Số ngày |
| --- | --- |
| 1 năm | 12 |
| 5 năm | 13 |
| 10 năm | 14 |"""


class TestChunking:
    def test_table_block_is_never_split(self):
        chunks = st.chunk_section_text(TABLE_SECTION, budget=50, overlap=10)
        whole = [c for c in chunks if "| 1 năm | 12 |" in c]
        assert len(whole) == 1
        # every row of the table landed in that single chunk
        for row in ("| 1 năm | 12 |", "| 5 năm | 13 |", "| 10 năm | 14 |"):
            assert row in whole[0]

    def test_fenced_code_block_is_never_split(self):
        body = "Ví dụ cấu hình\n```yaml\na: 1\nb: 2\nc: 3\n```"
        chunks = st.chunk_section_text(body, budget=20, overlap=5)
        holder = [c for c in chunks if "a: 1" in c]
        assert len(holder) == 1
        assert "c: 3" in holder[0] and holder[0].count("```") == 2

    def test_long_text_respects_budget_and_overlaps(self):
        body = " ".join(f"tu{i}" for i in range(400))
        chunks = st.chunk_section_text(body, budget=200, overlap=40)
        assert len(chunks) > 1
        assert max(len(c) for c in chunks) <= 200
        # the second chunk re-states the tail of the first (retrieval overlap)
        assert chunks[1].split(" ")[0] in chunks[0]

    def test_zero_overlap_produces_disjoint_chunks(self):
        body = " ".join(f"w{i}" for i in range(200))
        chunks = st.chunk_section_text(body, budget=120, overlap=0)
        assert sum(len(c.split(" ")) for c in chunks) == 200

    def test_default_budget_constants(self):
        assert st.CHUNK_BUDGET_CHARS == 1200
        assert st.CHUNK_OVERLAP_CHARS == 150

    def test_chunks_inherit_section_path_and_page(self):
        doc = "<!-- page: 2 -->\nĐiều 5. Nghỉ phép\n" + " ".join(f"tu{i}" for i in range(500))
        sections, chunks = st.split_document(doc, budget=200, overlap=20)
        assert len(sections) == 1
        assert len(chunks) > 1
        assert {c.section_path for c in chunks} == {"Điều 5"}
        assert {c.page_from for c in chunks} == {2}
        assert [c.ord for c in chunks] == list(range(len(chunks)))
        assert {c.section_ord for c in chunks} == {0}

    def test_split_document_loses_no_section_text(self):
        """R-8 packs an Điều with its Khoản, so there is no longer one chunk per
        section — but every section's text must still sit inside some chunk, and every
        chunk must still anchor to a real section ord (its citation address, and the
        FAQ binding key ``(document_id, ord)``)."""
        sections, chunks = st.split_document(LEGAL_DOC)
        assert {c.section_ord for c in chunks} <= {s.ord for s in sections}
        joined = "\n".join(c.text for c in chunks)
        for section in sections:
            assert section.text in joined

    def test_empty_input(self):
        assert st.split_sections("") == []
        assert st.chunk_sections([]) == []
        assert st.split_document("   ") == ([], [])
