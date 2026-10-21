"""R-4 (spec ``kb-feedback-wave``, HR feedback #1): a citation is COMPACT.

"căn cứ dài dòng; phải tải văn bản mới xem được" — a citation used to carry 320
characters of whatever the passage happened to open with, plus the raw structural
ladder, and no code at all when the uploader left ``doc_code`` blank.

Red-when-removed map (each group fails if its fix is reverted):

* ``TestSectionLabel``   — the readable leaf, not the whole ladder; ``section_path``
                           still travels so nothing is lost
* ``TestSnippet``        — ≤ ``SNIPPET_CHARS``, centred on the sentence that
                           matches the question, cut on WORD boundaries (never a
                           half figure), verbatim
* ``TestDocCode``        — the code printed in the content is used when the column
                           is empty; a date or ordinary prose is NOT a code
* ``TestCitationShape``  — the ``done.data.citations[]`` contract: the new fields
                           are present AND every pre-R-4 field still is (the FE
                           reads one shape), for a chunk hit and for a FAQ

R-5 of spec ``kb-quality-wave-2`` adds four groups below (``TestNoCoordinate…``,
``TestScrubIsSelfConsistent``, ``TestFrameBoundary``): a spreadsheet cell
coordinate must reach NO surface, and the relabel must not be able to put one
back. ``test_no_surface_shows_a_cell_coordinate`` is the spec's red-when-removed
gate — five asserts, one per producer.
"""
from __future__ import annotations

import json

import pytest

from services.runtime.ai import kb_citation_compact as compact
from services.runtime.ai.kb_answer_frames import citation_from_faq, citation_from_hit
from services.runtime.ai.kb_answer_prompt import SNIPPET_CHARS
from services.runtime.ai.kb_answer_router import FaqHit

#: Pre-R-4 keys of ``done.data.citations[]`` — removing any of them is a broken
#: contract for the FE and for ``kb_answer_cache`` replay.
LEGACY_KEYS = {"chunk_id", "document_id", "doc_code", "title", "section_path",
               "page_from", "effective_from", "snippet"}

LONG_PASSAGE = (
    "### Phụ cấp · Trực đêm\n"
    "- Khoản mục: Trực đêm\n"
    "- Mức: 200.000 đồng/ca. "
    + "Các nội dung hành chính khác không liên quan tới câu hỏi. " * 5
    + "Nhân viên trực cuối tuần được phụ cấp 1.500.000 đồng mỗi tháng. "
    + "Phần kết thúc của đoạn văn bản dài. " * 4
)


def _hit(**over):
    base = {
        "chunk_id": 812, "document_id": 41, "text": LONG_PASSAGE,
        "section_path": "Phụ cấp › Phụ cấp · Trực đêm", "page_from": 3,
        "doc_code": "QĐ-2026-015", "title": "Quy định phụ cấp",
        "effective_from": "2026-01-01",
    }
    base.update(over)
    return base


def _faq(**over):
    base = dict(
        id=7, question="Trực cuối tuần được phụ cấp bao nhiêu?", answer=LONG_PASSAGE,
        score=0.91, document_id=41, doc_code="QĐ-2026-015", title="Quy định phụ cấp",
        section_path="Chương II › Điều 5", effective_from="2026-01-01",
        owner_contact="hr@frt",
    )
    base.update(over)
    return FaqHit(**base)


class TestSectionLabel:
    @pytest.mark.parametrize("path,expected", [
        ("Phụ cấp › Phụ cấp · Trực đêm", "Phụ cấp · Trực đêm"),
        ("Chương II › Điều 5 › Khoản 2", "Khoản 2"),
        ("Điều 5. Nghỉ phép hằng năm", "Điều 5. Nghỉ phép hằng năm"),
        ("", ""),
        ("   ", ""),
    ])
    def test_label_is_the_readable_leaf(self, path, expected):
        assert compact.section_label(path) == expected

    def test_label_is_bounded(self):
        assert len(compact.section_label("A › " + "x" * 500)) \
            <= compact.SECTION_LABEL_CHARS

    def test_the_full_ladder_is_not_lost(self):
        """The compact label is ADDED; the FE keeps the path it already had."""
        citation = citation_from_hit(_hit())
        assert citation["section_path"] == "Phụ cấp › Phụ cấp · Trực đêm"
        assert citation["section_label"] == "Phụ cấp · Trực đêm"


class TestSnippet:
    QUESTION = "trực cuối tuần được phụ cấp bao nhiêu"

    def test_snippet_is_centred_on_the_matching_sentence(self):
        snippet = compact.snippet_for(LONG_PASSAGE, self.QUESTION)
        assert "1.500.000 đồng mỗi tháng" in snippet
        # … and NOT simply the passage's opening, which is what it used to be.
        assert not snippet.startswith("Phụ cấp · Trực đêm")

    def test_snippet_respects_the_budget(self):
        assert len(compact.snippet_for(LONG_PASSAGE, self.QUESTION)) <= SNIPPET_CHARS
        assert len(compact.snippet_for(LONG_PASSAGE)) <= SNIPPET_CHARS
        assert SNIPPET_CHARS == 220

    def test_snippet_is_cut_on_word_boundaries(self):
        """A half figure ("1.500." instead of "1.500.000") read as a policy amount
        is exactly the silent-wrong this cut prevents."""
        snippet = compact.snippet_for(LONG_PASSAGE, self.QUESTION)
        body = snippet.strip(compact.ELLIPSIS)
        for word in body.split():
            assert word in LONG_PASSAGE.replace("\n", " "), word

    def test_a_cut_end_is_marked(self):
        snippet = compact.snippet_for(LONG_PASSAGE, self.QUESTION)
        assert snippet.endswith(compact.ELLIPSIS) or \
            snippet.startswith(compact.ELLIPSIS)

    def test_a_short_passage_is_returned_whole_and_verbatim(self):
        text = "Nhân viên được nghỉ 12 ngày phép mỗi năm."
        assert compact.snippet_for(text, "nghỉ phép mấy ngày") == text
        assert compact.ELLIPSIS not in compact.snippet_for(text)

    def test_markdown_heading_markers_are_dropped_but_the_text_stays(self):
        snippet = compact.snippet_for("### Phụ cấp · Trực đêm\n- Mức: 200.000", "mức")
        assert snippet == "Phụ cấp · Trực đêm - Mức: 200.000"

    def test_no_query_falls_back_to_the_passage_opening(self):
        assert compact.snippet_for(LONG_PASSAGE).startswith("Phụ cấp · Trực đêm")

    def test_empty_input_is_empty_output(self):
        assert compact.snippet_for("", "x") == ""
        assert compact.snippet_for(None, "x") == ""


class TestDocCode:
    @pytest.mark.parametrize("text,expected", [
        ("Mã hiệu: 01-QD/TC/HDCV/FRT\nBan hành 01/01/2026", "01-QD/TC/HDCV/FRT"),
        ("Mã tài liệu: HD-01/FRT", "HD-01/FRT"),
        ("Số hiệu : 12-QT/NS", "12-QT/NS"),
        ("Quyết định số 40/QĐ-FRT ngày 01/6/2026", "40/QĐ-FRT"),
    ])
    def test_the_code_printed_in_the_content_is_recognised(self, text, expected):
        assert compact.doc_code_from_text(text) == expected

    @pytest.mark.parametrize("text", [
        "Số: 30/09/2026",                      # a date is not a code
        "số lượng nhân viên là 50",            # ordinary prose after "số"
        "Nhân viên được nghỉ 12 ngày.",
        "",
    ])
    def test_prose_and_dates_are_not_codes(self, text):
        assert compact.doc_code_from_text(text) == ""

    def test_the_column_wins_when_it_is_filled_in(self):
        citation = citation_from_hit(_hit(text="Mã hiệu: 99-ZZ/FRT"))
        assert citation["doc_code"] == "QĐ-2026-015"

    def test_the_content_fills_an_empty_column(self):
        citation = citation_from_hit(
            _hit(doc_code=None, text="Mã hiệu: 01-QD/TC/HDCV/FRT\nNội dung."))
        assert citation["doc_code"] == "01-QD/TC/HDCV/FRT"

    def test_no_code_anywhere_stays_null(self):
        """``None``, not ``""`` — the FE renders "no code" from a null."""
        assert citation_from_hit(_hit(doc_code="", text="Nội dung."))["doc_code"] is None


class TestCitationShape:
    def test_a_chunk_citation_keeps_every_legacy_field_and_adds_the_new_ones(self):
        citation = citation_from_hit(_hit(), query="phụ cấp trực cuối tuần")
        assert LEGACY_KEYS <= set(citation), LEGACY_KEYS - set(citation)
        assert set(citation) == LEGACY_KEYS | {"section_label"}
        assert citation["chunk_id"] == 812 and citation["document_id"] == 41
        assert citation["page_from"] == 3
        assert citation["effective_from"] == "2026-01-01"
        assert citation["title"] == "Quy định phụ cấp"

    def test_a_faq_citation_reads_the_same_shape(self):
        citation = citation_from_faq(_faq(), query="phụ cấp trực cuối tuần")
        assert LEGACY_KEYS <= set(citation), LEGACY_KEYS - set(citation)
        assert citation["chunk_id"] is None          # an FAQ is not a chunk
        assert citation["faq_id"] == 7               # R-25 attribution survives
        assert citation["section_label"] == "Điều 5"
        assert len(citation["snippet"]) <= SNIPPET_CHARS

    def test_the_query_is_optional(self):
        """An unknown caller degrades to the passage opening, never to an error."""
        assert citation_from_hit(_hit())["snippet"]
        assert citation_from_faq(_faq())["snippet"]

    def test_a_missing_section_path_yields_an_empty_label_not_a_guess(self):
        citation = citation_from_hit(_hit(section_path=""))
        assert citation["section_label"] == "" and citation["section_path"] == ""


# ══════════════════════════════════════════════════════════════════════════════
# R-5 (spec ``kb-quality-wave-2``) — a cell coordinate reaches NO surface
# ══════════════════════════════════════════════════════════════════════════════
#
# BUG-2 / E-10: "dòng 154" was clean in the ANSWER but still shown on four other
# surfaces, and E-11 said the backstop metric had never fired. The measured root
# cause (retrieval bench, 2026-10-16, 3 of 3 main-split leaks): the backstop
# NAMED the coordinate with the row's own label — and for a legacy workbook
# section that label IS "… · dòng 154", so the scrub wrote the coordinate back.
# The citation path never relabelled at all.
#
# ``TestNoCoordinateOnAnySurface`` is the red-when-removed gate named in the spec:
# five asserts, one per surface, each failing on its own if the relabel is dropped
# from that producer.

LEGACY_SHEET_PATH = "Bảng tổng hợp hỏi đáp › Bảng tổng hợp hỏi đáp · dòng 154"
LEGACY_SHEET_TEXT = (
    "### Bảng tổng hợp hỏi đáp · dòng 154\n"
    "- Khoản mục: Phí gửi xe tháng\n"
    "- Mức: 280.000 đồng/tháng. "
    + "Nội dung hành chính khác của bảng tổng hợp. " * 6
    + "Phí gửi xe tháng được ghi ở dòng 154 của bảng, cột A. "
    + "Phần kết của đoạn. " * 4
)


class TestNoCoordinateOnAnySurface:
    """R-5: five producers, five asserts — drop any one relabel and this fails."""

    def test_no_surface_shows_a_cell_coordinate(self):
        from services.runtime.ai import kb_cell_coords as coords

        hit = _hit(section_path=LEGACY_SHEET_PATH, text=LEGACY_SHEET_TEXT)
        chunk = citation_from_hit(hit, query="phí gửi xe tháng bao nhiêu")
        faq = citation_from_faq(
            _faq(section_path=LEGACY_SHEET_PATH, answer=LEGACY_SHEET_TEXT),
            query="phí gửi xe tháng bao nhiêu")
        # (a) the Căn cứ chip label, (b) the excerpt, (c) the ladder the FE still
        # shows as a tooltip/fallback, (d) the FAQ "NGUỒN" column label, and
        # (e) the whole frame as one blob — the detector over everything a human
        # can read, which is what the bench driver measures.
        assert not coords.has_cell_coords(chunk["section_label"])
        assert not coords.has_cell_coords(chunk["snippet"])
        assert not coords.has_cell_coords(chunk["section_path"])
        assert not coords.has_cell_coords(faq["section_label"])
        assert not coords.has_cell_coords(
            json.dumps([chunk, faq], ensure_ascii=False))

    def test_the_sheet_name_survives_the_scrub(self):
        """Removing the address must not cost the row its NAME — the label keeps
        the only human-readable part it had."""
        chunk = citation_from_hit(_hit(section_path=LEGACY_SHEET_PATH))
        assert chunk["section_label"] == "Bảng tổng hợp hỏi đáp"

    def test_the_figure_survives_the_scrub(self):
        """The excerpt loses the pointer, never the policy amount."""
        snippet = compact.snippet_for(LEGACY_SHEET_TEXT, "phí gửi xe tháng")
        assert "280.000" in snippet

    def test_a_label_that_was_only_a_coordinate_falls_back_to_its_parent(self):
        """Verbatim from the SAME path, never invented; "" only when the whole
        path is an address."""
        assert compact.section_label("Bảng phí › dòng 12") == "Bảng phí"
        assert compact.section_label("dòng 12") == ""
        assert compact.section_label("dòng 12 › cột A") == ""

    @pytest.mark.parametrize("path,label", [
        ("Phụ cấp › Phụ cấp · Trực đêm", "Phụ cấp · Trực đêm"),
        ("Chương II › Điều 5 › Khoản 2", "Khoản 2"),
        ("Bảng lương › Bảng lương · Bảo vệ ca đêm", "Bảng lương · Bảo vệ ca đêm"),
        # A column NAME is not an address: ``cột`` reads as a coordinate only
        # before a SINGLE letter (see the ``kb_cell_coords`` module docstring),
        # which is what an Excel column is and no Vietnamese column name is.
        ("Bảng phụ cấp · cột Mức (VNĐ)", "Bảng phụ cấp · cột Mức (VNĐ)"),
        ("Điều 3. Nội dung chi tiết theo phụ lục", "Điều 3. Nội dung chi tiết theo phụ lục"),
    ])
    def test_a_coordinate_free_label_is_untouched(self, path, label):
        """Precision: a column NAME, a row named by its key value and ordinary
        prose must not be mangled — a false scrub would delete real content."""
        assert compact.section_label(path) == label


class TestScrubIsSelfConsistent:
    """The postcondition the R-5 defect violated: ``scrub`` leaves no coordinate."""

    def test_the_replacement_label_is_never_itself_a_coordinate(self):
        from services.runtime.ai import kb_cell_coords as coords

        hits = [{"section_path": LEGACY_SHEET_PATH, "text": LEGACY_SHEET_TEXT}]
        labels = coords.labels_from_hits(hits)
        assert labels == ("Bảng tổng hợp hỏi đáp",)
        out = coords.scrub("Phí là 280.000 đồng, ghi ở dòng 154 của bảng.", labels)
        assert not coords.has_cell_coords(out)
        assert "280.000" in out and "Bảng tổng hợp hỏi đáp" in out

    def test_scrub_is_idempotent(self):
        from services.runtime.ai import kb_cell_coords as coords

        labels = coords.labels_from_hits(
            [{"section_path": LEGACY_SHEET_PATH, "text": ""}])
        once = coords.scrub("Xem dòng 154, cột A nhé.", labels)
        assert coords.scrub(once, labels) == once

    def test_without_coords_is_a_no_op_on_clean_text(self):
        from services.runtime.ai import kb_cell_coords as coords

        clean = "Mức phụ cấp cột Mức (VNĐ) là 280.000 đồng."
        assert coords.without_coords(clean) == clean


class TestFrameBoundary:
    """``scrub_frame`` is the one door; it must clean displays and ONLY displays."""

    def _frame(self):
        return {
            "reply": "Phí là 280.000 đồng, ghi ở dòng 154.",
            "verdict": "answered", "tier": "T2", "turn_id": "t1",
            "citations": [citation_from_hit(
                _hit(section_path=LEGACY_SHEET_PATH, text=LEGACY_SHEET_TEXT))],
            "clarify_options": [
                {"section_id": 9, "label": "Bảng phí · dòng 155",
                 "document_title": "Bảng phí"}],
            "scope_options": [{"id": 1, "label": "Khối Shop · dòng 2"}],
            "scope": {"id": 1, "label": "Khối Shop"},
        }

    def test_every_human_readable_field_is_cleaned(self):
        from services.runtime.ai import kb_cell_coords as coords

        frame = self._frame()
        coords.scrub_frame(frame, coords.labels_from_hits(frame["citations"]))
        assert not coords.has_cell_coords(json.dumps(frame, ensure_ascii=False))

    def test_an_ask_back_button_keeps_its_name_without_the_address(self):
        from services.runtime.ai import kb_cell_coords as coords

        frame = self._frame()
        coords.scrub_frame(frame, ())
        assert frame["clarify_options"][0]["label"] == "Bảng phí"
        assert frame["scope_options"][0]["label"] == "Khối Shop"

    def test_machine_fields_are_never_rewritten(self):
        from services.runtime.ai import kb_cell_coords as coords

        frame = self._frame()
        before = (frame["citations"][0]["chunk_id"],
                  frame["citations"][0]["document_id"],
                  frame["clarify_options"][0]["section_id"],
                  frame["verdict"], frame["tier"], frame["turn_id"])
        coords.scrub_frame(frame, coords.labels_from_hits(frame["citations"]))
        assert (frame["citations"][0]["chunk_id"],
                frame["citations"][0]["document_id"],
                frame["clarify_options"][0]["section_id"],
                frame["verdict"], frame["tier"], frame["turn_id"]) == before

    def test_the_metric_counts_what_it_cleaned(self):
        """E-11: the backstop read 0 samples because only the reply was measured.
        A non-zero ``frame`` action is how the other surfaces become observable."""
        from services.runtime.ai import kb_cell_coords as coords

        before = _metric(coords.CELL_COORDS, "frame")
        frame = self._frame()
        frame["citations"][0]["section_label"] = "Bảng phí · dòng 154"
        coords.scrub_frame(frame, ())
        assert _metric(coords.CELL_COORDS, "frame") > before

    def test_a_clean_frame_is_left_exactly_as_it_was(self):
        from services.runtime.ai import kb_cell_coords as coords

        frame = {"reply": "Mức phụ cấp là 200.000 đồng.",
                 "citations": [citation_from_hit(_hit())],
                 "clarify_options": [], "scope_options": [], "scope": None}
        snapshot = json.dumps(frame, ensure_ascii=False)
        coords.scrub_frame(frame, ())
        assert json.dumps(frame, ensure_ascii=False) == snapshot


class TestEmitDoneIsTheBoundary:
    """The call site, not just the function: delete ``scrub_frame`` from
    ``emit_done`` and these go red.

    This is the difference between "a scrubber exists" and "every tier goes
    through it" — E-10/E-11: the scrubber existed and the citation path simply
    never called it, so the metric read 0 samples while four surfaces leaked.
    ``emit_done`` is the one door every tier emits through, and the scrub runs
    BEFORE the transcript row is written, so the STORED answer (re-opened
    conversation, feedback dialog, FAQ screens) is clean from the same place.
    """

    def _turn(self):
        from types import SimpleNamespace

        return SimpleNamespace(
            conn=None, tenant_id="long_chau", turn_id="t-r5",
            conversation_id="c-r5", intent="policy_question",
            standalone_question="", elapsed=lambda: 0.01,
        )

    def _emit(self, monkeypatch, *, reply, citations):
        """``emit_done`` with the transcript write captured instead of executed."""
        from services.runtime.ai import kb_answer_frames as frames

        stored: dict[str, object] = {}

        def _insert(conn, tenant_id, conversation_id, **kw):
            stored.update(kw)
            return 11

        monkeypatch.setattr(frames.store, "insert_message", _insert)
        frame = frames.emit_done(
            self._turn(), reply=reply, verdict="answered", tier="T2_composer",
            citations=citations)
        return frame, stored

    def test_the_done_frame_a_tier_emits_carries_no_coordinate(self, monkeypatch):
        from services.runtime.ai import kb_cell_coords as coords

        frame, _ = self._emit(
            monkeypatch, reply="Phí là 280.000 đồng, ghi ở dòng 154.",
            citations=[citation_from_hit(
                _hit(section_path=LEGACY_SHEET_PATH, text=LEGACY_SHEET_TEXT))])
        assert not coords.has_cell_coords(
            json.dumps(frame, ensure_ascii=False))
        assert "280.000" in frame["data"]["reply"]

    def test_the_stored_answer_is_the_cleaned_one(self, monkeypatch):
        """R-5 "stored answer": the row written for history must not carry what
        the live frame just removed, or re-opening the thread re-shows it."""
        from services.runtime.ai import kb_cell_coords as coords

        frame, stored = self._emit(
            monkeypatch, reply="Phí là 280.000 đồng, ghi ở dòng 154.",
            citations=[citation_from_hit(
                _hit(section_path=LEGACY_SHEET_PATH, text=LEGACY_SHEET_TEXT))])
        assert not coords.has_cell_coords(str(stored["content"]))
        assert stored["content"] == frame["data"]["reply"]
        assert not coords.has_cell_coords(
            json.dumps(stored["citations"], ensure_ascii=False))


def _metric(counter, action: str) -> float:
    """Current value of ``counter{action=…}`` (0.0 before its first increment)."""
    for sample in counter.collect()[0].samples:
        if sample.labels.get("action") == action and sample.name.endswith("_total"):
            return sample.value
    return 0.0
