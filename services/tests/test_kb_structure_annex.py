"""T-10 of ``docs/specs/kb-harness-wave-3.html`` — ``Phụ lục`` as a level marker (R-1).

Why this exists: all four annex tables of doc 227 — the rate grids this whole wave is
about — were stored with ``section_path="Điều 5 › Khoản 4"``, because
:mod:`~services.runtime.knowledge.structure` knew only Chương/Mục/Điều/Khoản. A
citation therefore could not say *"Phụ lục 02"*, and retrieval had no signal that a
table had started.

Red-when-removed map:

* ``TestRank`` — ``Phụ lục`` ranks ABOVE ``Chương``, so an annex closes the body of
  the decision instead of nesting inside its last clause. Give it rank 14 and the
  annex becomes a child of ``Khoản 4`` again.
* ``TestHeadingShapeGuard`` — the measured false positive. Doc 227 refers to its own
  annex MID-SENTENCE ("Phụ lục 03 (01.03-QD/TC/HDCV/FRT) ban hành kèm theo quy định
  này."), so a marker that only matches ``^phụ\\s*lục\\s+N`` — the regex as the spec
  writes it — opens a bogus section inside ``Điều 5`` and silently re-addresses every
  chunk under it. Drop the shape guard and this class fails.
* ``TestAnnexCitation`` — the acceptance criterion, end to end: the rate table's
  ``section_path`` contains "Phụ lục 02". The last test reverts the marker in place
  and shows the exact "before" state measured on doc 227.

Fixture text is doc 227's own shape (a body with Điều/Khoản, then four annexes, one
carrying the rate grid) with synthetic numbers.
"""
from __future__ import annotations

import pytest

from services.runtime.knowledge import structure

#: The annex heading as doc 227 writes it, and the rate row as T-10's grid renders it.
ANNEX_TITLE = "PHỤ LỤC 02: PHỤ CẤP CÔNG TÁC VÀ TIỀN Ở TẠI NƠI CÔNG TÁC"
RATE_ROWS = (
    "|Cấp cán bộ|Phụ cấp công tác (VNĐ/ngày)|Phụ cấp công tác (VNĐ/ngày)|",
    "|---|---|---|",
    "|Cấp cán bộ|Từ 30 ngày trở xuống|Từ 31 ngày trở lên|",
    "|7 trở lên|200.000|180.000|",
    "|4|200.000|180.000|",
)
#: The in-sentence reference. VERBATIM from doc 227 (page 2), which is why the guard
#: exists at all — it is not a hypothetical.
INLINE_REFERENCE = ("Phụ lục 03 (01.03-QD/TC/HDCV/FRT) ban hành kèm theo quy định "
                    "này.")


def _document(*, annex: bool = True, reference: bool = True) -> str:
    lines = [
        "Chương II. Chế độ công tác",
        "Điều 5. Định mức chi",
        "4. Mức chi được quy định tại các phụ lục ban hành kèm theo.",
    ]
    if reference:
        lines.append(INLINE_REFERENCE)
    if annex:
        lines.append(ANNEX_TITLE)
    lines.extend(RATE_ROWS)
    return "\n".join(lines)


def _path_of(sections, needle: str) -> str:
    return next(s.section_path for s in sections if needle in s.text)


class TestRank:
    """An annex is a PEER of the body of the decision, not a child of its last clause."""

    def test_phu_luc_outranks_chuong_and_everything_below_it(self):
        assert structure.RANK_PHU_LUC == 9
        assert structure.RANK_PHU_LUC < structure.RANK_CHUONG < structure.RANK_DIEU

    def test_opening_an_annex_closes_chuong_dieu_and_khoan(self):
        sections = structure.split_sections(_document())

        assert _path_of(sections, "|4|200.000|") == "Phụ lục 02"
        assert _path_of(sections, "Mức chi được quy định") == (
            "Chương II › Điều 5 › Khoản 4")

    def test_a_second_annex_replaces_the_first_instead_of_nesting(self):
        text = "\n".join([ANNEX_TITLE, "bảng 2", "PHỤ LỤC 03: DANH MỤC PHÂN NHÓM",
                          "danh mục"])

        sections = structure.split_sections(text)

        assert [s.section_path for s in sections] == ["Phụ lục 02", "Phụ lục 03"]

    def test_a_dieu_inside_an_annex_still_nests_under_it(self):
        text = "\n".join([ANNEX_TITLE, "Điều 1. Phạm vi của phụ lục", "nội dung"])

        sections = structure.split_sections(text)

        assert sections[-1].section_path == "Phụ lục 02 › Điều 1"


class TestMarkerShapes:
    """What counts as an annex heading, written the ways the corpus writes it."""

    @pytest.mark.parametrize("line,label", [
        (ANNEX_TITLE, "Phụ lục 02"),
        ("PHỤ LỤC 01: CHI PHÍ ĐI LẠI", "Phụ lục 01"),
        ("Phụ lục 1", "Phụ lục 1"),
        ("Phụ lục 02", "Phụ lục 02"),
        ("Phụ  lục  03 - Danh mục", "Phụ lục 03"),
        ("PHỤ LỤC II: BẢNG ĐỊNH MỨC", "Phụ lục II"),
        ("phụ lục 04. Biểu mẫu", "Phụ lục 04"),
    ])
    def test_a_heading_opens_a_section_with_its_canonical_label(self, line, label):
        sections = structure.split_sections(f"{line}\nnội dung của phụ lục")

        assert sections[0].section_path == label

    def test_a_markdown_heading_carrying_the_marker_takes_the_annex_rank(self):
        text = "\n".join(["Điều 5. Định mức", f"### {ANNEX_TITLE}", "bảng"])

        sections = structure.split_sections(text)

        assert sections[-1].section_path == "Phụ lục 02", (
            "a heading whose TEXT is a marker takes the Vietnamese rank")

    def test_a_marker_inside_a_table_block_is_never_a_marker(self):
        text = "\n".join(["Điều 5. Định mức", "|Phụ lục 02|200.000|", "|Phụ lục 03|x|"])

        sections = structure.split_sections(text)

        assert len(sections) == 1 and sections[0].section_path == "Điều 5"


class TestHeadingShapeGuard:
    """The measured false positive — doc 227 cites its own annexes in running text."""

    def test_an_in_sentence_reference_does_not_open_a_section(self):
        sections = structure.split_sections(_document(annex=False))

        assert not any("Phụ lục" in s.section_path for s in sections)
        assert _path_of(sections, INLINE_REFERENCE) == "Chương II › Điều 5 › Khoản 4"
        assert _path_of(sections, "|4|200.000|") == "Chương II › Điều 5 › Khoản 4"

    def test_the_reference_and_the_heading_in_one_document_yield_one_annex(self):
        sections = structure.split_sections(_document())

        assert [s.section_path for s in sections].count("Phụ lục 03") == 0
        assert _path_of(sections, INLINE_REFERENCE) == "Chương II › Điều 5 › Khoản 4"

    @pytest.mark.parametrize("line", [
        "Phụ lục 03 (01.03-QD/TC/HDCV/FRT) ban hành kèm theo quy định này.",
        "Các phụ lục 01 và 02 là bộ phận không tách rời của quy định.",
        "Phụ lục kèm theo quy định này gồm bốn bảng.",
        "Xem phụ lục 02 để biết mức chi.",
    ])
    def test_prose_mentioning_an_annex_is_kept_as_text(self, line):
        sections = structure.split_sections(f"Điều 5. Định mức\n{line}")

        assert len(sections) == 1, f"{line!r} opened a section"
        assert sections[0].section_path == "Điều 5"


class TestAnnexCitation:
    """The acceptance criterion: a chunk of the rate table can name its annex."""

    def test_the_chunk_holding_the_rate_row_cites_the_annex(self):
        sections, chunks = structure.split_document(_document())

        holding = [c for c in chunks if "|4|200.000|180.000|" in c.text]
        assert len(holding) == 1
        assert "Phụ lục 02" in holding[0].section_path
        assert "Điều" not in holding[0].section_path, (
            "the annex is not a child of the clause that mentions it")

    def test_the_table_block_stays_whole_under_the_annex(self):
        _, chunks = structure.split_document(_document())

        holding = next(c for c in chunks if "|4|200.000|180.000|" in c.text)
        for line in RATE_ROWS:
            assert line in holding.text, "a half table is unusable as evidence"

    def test_reverting_the_marker_restores_the_measured_before_state(self, monkeypatch):
        """RED when ``RANK_PHU_LUC`` is removed: this is doc 227 as it is stored
        TODAY — every annex table addressed as ``Điều 5 › Khoản 4``."""
        monkeypatch.setattr(structure, "_PHU_LUC_RE",
                            __import__("re").compile(r"^(?!)"))

        sections = structure.split_sections(_document())

        assert _path_of(sections, "|4|200.000|") == "Chương II › Điều 5 › Khoản 4"
