"""R-10 (spec ``kb-learning-loop`` T-8) — lead-in sentences + table figures in the verifier.

Pure (no DB, no model): a composed answer + this turn's hits go through the ONE
verifier (:func:`kb_answer_verify.verify_answer`) and, on failure, the salvage.

Red-when-removed map:

* ``TestLeadInInherits`` — drop the ``leadin.inherits_citation`` call in
  ``content_sentences`` and the framing sentence fails ``uncited_content_sentence``.
* ``TestLeadInStaysAClaim`` — the four conditions; loosen one and a claim borrows a
  marker it does not deserve.
* ``TestSalvageDropsALeadIn`` — drop ``_orphans_nothing`` and the salvage refuses
  (``refused_dependency``) again; the condition/deictic vetoes stay.
* ``TestTableFigures`` — drop the ``table.still_ungrounded`` call and a wrapped /
  comma-grouped cell fails ``claim_not_in_cited_chunk``; the wrong row / wrong column
  / fabricated figure tests are red if the row-column rule is loosened.
"""
from __future__ import annotations

import pytest

from services.runtime.ai import kb_verify_leadin as leadin
from services.runtime.ai import kb_verify_salvage as salvage_mod
from services.runtime.ai import kb_verify_table as table
from services.runtime.ai.kb_answer_verify import (
    REASON_UNCITED_SENTENCE,
    REASON_UNGROUNDED_CLAIM,
    verify_answer,
)

_PROSE = [{"chunk_id": 1, "text": "Anh chị nộp đơn tại phòng nhân sự. Hồ sơ được duyệt "
                                  "trong 3 ngày làm việc."}]


@pytest.fixture
def prune_on(monkeypatch):
    monkeypatch.setenv("AGENTOS_KB_CLAIM_PRUNE", "true")
    assert salvage_mod.enabled() is True


# ── lead-in inherits the citation of the unit it introduces ──────────────────


class TestLeadInInherits:

    def test_a_sentence_introducing_a_cited_list_without_a_colon(self):
        answer = ("Anh chị làm theo các bước sau nhé.\n"
                  "- Nộp đơn tại phòng nhân sự [c:1]\n"
                  "- Hồ sơ được duyệt trong 3 ngày làm việc [c:1]")
        assert verify_answer(answer, _PROSE).ok

    def test_a_cataphoric_sentence_before_a_cited_sentence_on_its_line(self):
        answer = "Thủ tục như sau. Anh chị nộp đơn tại phòng nhân sự [c:1]."
        assert verify_answer(answer, _PROSE).ok

    def test_a_numbered_item_heading_its_cited_sub_items(self):
        """The item-lead-in shape the salvage could never drop (rule (a))."""
        answer = ("1. Bước nộp hồ sơ\n"
                  "- Nộp đơn tại phòng nhân sự [c:1]\n"
                  "- Hồ sơ được duyệt trong 3 ngày làm việc [c:1]")
        assert verify_answer(answer, _PROSE).ok

    def test_the_header_row_of_a_table_the_model_wrote(self):
        answer = ("| Bước | Nơi thực hiện |\n|---|---|\n"
                  "| Nộp đơn | phòng nhân sự [c:1] |")
        assert verify_answer(answer, _PROSE).ok

    def test_a_figure_in_the_lead_in_may_be_the_item_count(self):
        """Check 3 still needs the figure in a cited chunk; the COUNT is attribution."""
        hits = [{"chunk_id": 1, "text": "Thủ tục có 2 bước: nộp đơn tại phòng nhân sự, "
                                        "chờ duyệt trong 3 ngày làm việc."}]
        answer = ("Có 2 bước anh chị nhé.\n"
                  "- Nộp đơn tại phòng nhân sự [c:1]\n"
                  "- Chờ duyệt trong 3 ngày làm việc [c:1]")
        assert verify_answer(answer, hits).ok


class TestLeadInStaysAClaim:

    def test_a_negating_sentence_never_borrows_a_marker(self):
        answer = ("Nhân viên thử việc không được làm các bước sau.\n"
                  "- Nộp đơn tại phòng nhân sự [c:1]")
        result = verify_answer(answer, _PROSE)
        assert result.reason == REASON_UNCITED_SENTENCE

    def test_a_plain_sentence_before_a_cited_one_stays_uncited(self):
        """No shape (no colon, no list after it, no cataphora) ⇒ today's verdict."""
        answer = ("Mức khoán được duyệt theo từng đợt đi. "
                  "Anh chị nộp đơn tại phòng nhân sự [c:1].")
        assert verify_answer(answer, _PROSE).reason == REASON_UNCITED_SENTENCE

    def test_a_trailing_lead_in_with_nothing_after_it(self):
        answer = "Anh chị nộp đơn tại phòng nhân sự [c:1]. Chi tiết như sau."
        assert verify_answer(answer, _PROSE).reason == REASON_UNCITED_SENTENCE

    def test_a_figure_must_live_in_the_chunk_the_introduced_unit_cites(self):
        """The union check passes (chunk 2 is cited elsewhere) — attribution does not."""
        hits = _PROSE + [{"chunk_id": 2, "text": "Có 7 loại phụ cấp."}]
        answer = ("Có 7 loại phụ cấp [c:2].\n"
                  "Trong 7 loại đó anh chị làm theo các bước sau.\n"
                  "- Nộp đơn tại phòng nhân sự [c:1]")
        assert verify_answer(answer, hits).reason == REASON_UNCITED_SENTENCE

    def test_a_long_sentence_is_saying_something(self):
        long = " ".join(["anh chị"] * 13) + " làm theo các bước sau."
        answer = f"{long}\n- Nộp đơn tại phòng nhân sự [c:1]"
        assert leadin.framing_only(long) is False
        assert verify_answer(answer, _PROSE).reason == REASON_UNCITED_SENTENCE

    def test_the_vocabularies_are_closed(self):
        assert leadin.CATAPHORA == ("nhu sau", "sau day", "duoi day")
        assert "khong" in leadin.NEGATION and leadin.MAX_WORDS == 24


# ── the salvage may DROP a lead-in that cannot inherit ───────────────────────


class TestSalvageDropsALeadIn:

    def test_an_uninheritable_lead_in_is_dropped_not_vetoed(self, prune_on):
        answer = ("Anh chị không cần lo, làm theo các bước sau nhé.\n"
                  "- Nộp đơn tại phòng nhân sự [c:1]\n"
                  "- Hồ sơ được duyệt trong 3 ngày làm việc [c:1]")
        failure = verify_answer(answer, _PROSE)
        assert failure.reason == REASON_UNCITED_SENTENCE
        rescue = salvage_mod.salvage(answer, _PROSE, failure,
                                     question="Thủ tục nộp đơn thế nào?")
        assert rescue.ok, rescue.outcome
        assert rescue.outcome == salvage_mod.OUTCOME_PRUNED
        assert "không cần lo" not in rescue.text and "[c:1]" in rescue.text

    def test_a_conditional_lead_in_still_vetoes(self, prune_on):
        """"Khi … thì làm theo các bước sau" qualifies the steps: dropping it would
        state them without their condition."""
        answer = ("Khi nghỉ không báo trước thì làm theo các bước sau.\n"
                  "- Nộp đơn tại phòng nhân sự [c:1]")
        failure = verify_answer(answer, _PROSE)
        rescue = salvage_mod.salvage(answer, _PROSE, failure, question="Nộp đơn ở đâu?")
        assert not rescue.ok
        assert rescue.outcome == salvage_mod.OUTCOME_REFUSED_DEPENDENCY

    def test_a_deictic_item_still_vetoes(self, prune_on):
        answer = ("Anh chị không cần lo, làm theo các bước sau nhé.\n"
                  "- Việc này nộp tại phòng nhân sự [c:1]")
        failure = verify_answer(answer, _PROSE)
        rescue = salvage_mod.salvage(answer, _PROSE, failure, question="Nộp đơn ở đâu?")
        assert not rescue.ok

    def test_a_prose_sentence_a_condition_leans_on_still_vetoes(self, prune_on):
        """The pre-R-10 rule (c) case is not a lead-in and keeps refusing."""
        hits = [{"chunk_id": 1, "text": "Nếu nghỉ quá 12 ngày thì trừ vào phép năm."}]
        answer = ("Mức khoán công tác được duyệt theo từng đợt đi. "
                  "Nếu nghỉ quá 12 ngày thì trừ vào phép năm [c:1].")
        failure = verify_answer(answer, hits)
        rescue = salvage_mod.salvage(answer, hits, failure, question="Nghỉ phép năm?")
        assert rescue.outcome == salvage_mod.OUTCOME_REFUSED_DEPENDENCY


# ── table figures by row and column ───────────────────────────────────────────

_GRID = [{"chunk_id": 1, "text": (
    "Phụ lục 02 — Mức công tác phí\n"
    "| Cấp | Nhóm 1 | Nhóm 2 |\n|---|---|---|\n"
    "| Cấp 4 | 1,500,000 | 1.200.<br>000 |\n"
    "| Cấp 7 | 2,000,000 | 1,800,000 |")}]


class TestTableFigures:

    def test_a_comma_grouped_cell_grounds_when_row_and_column_are_named(self):
        answer = "Cấp 4 nhóm 1 được 1.500.000 đồng mỗi ngày [c:1]."
        assert verify_answer(answer, _GRID).ok

    def test_a_wrapped_cell_is_read_as_one_figure(self):
        answer = "Cấp 4 nhóm 2 được 1.200.000 đồng mỗi ngày [c:1]."
        assert verify_answer(answer, _GRID).ok

    def test_the_wrong_row_stays_rejected(self):
        answer = "Cấp 4 nhóm 1 được 2.000.000 đồng mỗi ngày [c:1]."
        result = verify_answer(answer, _GRID)
        assert result.reason == REASON_UNGROUNDED_CLAIM

    def test_the_wrong_column_stays_rejected(self):
        answer = "Cấp 4 nhóm 2 được 1.500.000 đồng mỗi ngày [c:1]."
        assert verify_answer(answer, _GRID).reason == REASON_UNGROUNDED_CLAIM

    def test_an_unnamed_column_of_a_multi_figure_row_stays_rejected(self):
        answer = "Cấp 4 được 1.500.000 đồng mỗi ngày [c:1]."
        assert verify_answer(answer, _GRID).reason == REASON_UNGROUNDED_CLAIM

    def test_a_fabricated_figure_is_still_rejected(self):
        answer = "Cấp 4 nhóm 1 được 1.600.000 đồng mỗi ngày [c:1]."
        result = verify_answer(answer, _GRID)
        assert result.reason == REASON_UNGROUNDED_CLAIM
        assert result.detail == ("1600000",)

    def test_a_table_chunk_that_is_not_cited_grounds_nothing(self):
        hits = _GRID + [{"chunk_id": 2, "text": "Công tác phí theo phụ lục 02."}]
        answer = "Cấp 4 nhóm 1 được 1.500.000 đồng mỗi ngày [c:2]."
        assert verify_answer(answer, hits).reason == REASON_UNGROUNDED_CLAIM

    def test_a_workbook_row_is_named_by_its_heading(self):
        hits = [{"chunk_id": 1, "section_path": "Phụ cấp · Trưởng ca",
                 "text": "- Chức danh: Trưởng ca\n- Phụ cấp điện thoại: 300,000,000"}]
        assert verify_answer(
            "Trưởng ca được phụ cấp điện thoại 300.000.000 đồng [c:1].", hits).ok
        assert verify_answer(
            "Nhân viên được phụ cấp điện thoại 300.000.000 đồng [c:1].",
            hits).reason == REASON_UNGROUNDED_CLAIM

    def test_a_label_recurring_in_every_row_names_no_row(self):
        hits = [{"chunk_id": 1, "text": (
            "| Cấp | Đơn vị | Mức |\n|---|---|---|\n"
            "| Cấp 4 | VNĐ | 1,500,000 |\n| Cấp 7 | VNĐ | 2,000,000 |")}]
        assert verify_answer("Mức là 2.000.000 VNĐ [c:1].", hits).reason \
            == REASON_UNGROUNDED_CLAIM

    def test_a_single_comma_group_is_ambiguous_and_never_regrouped(self):
        assert table.cell_text("1,500") == "1,500"
        assert table.cell_text("1,500,000") == "1.500.000"
        assert table.cell_text("1.500.<br>000") == "1.500.000"
