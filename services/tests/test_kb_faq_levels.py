"""#2789 (HR feedback 4.2) — one FAQ answer, every level of the block it quotes.

Pure (no DB, no model): ``faq_levels`` is the ONE rule the publish path
(``faq_publish._gate_one_faq`` + every ``faq_revise`` retry), the FAQ golden and the review
screen read. Every case that broke an earlier attempt (vocabulary / audience inference,
question relabelling) is a regression here; none of them may block or rewrite a question.
"""
from __future__ import annotations

from dataclasses import replace

import pytest

from services.runtime.knowledge import faq_gate, faq_levels, faq_levels_section
from services.runtime.knowledge.faq_gen import PROPOSER_LLM, FaqProposal

HR_TABLE = """Điều 5. Hỗ trợ sinh con
Mức hỗ trợ theo đối tượng:
| Đối tượng | Mức hỗ trợ |
|---|---|
| Phó phòng/ASM trở lên | 10 triệu đồng |
| CBQL | 5 triệu đồng |
| CBNV văn phòng | 2 triệu đồng |
Hồ sơ nộp trong 30 ngày."""
HR_ROWS = ["| Đối tượng | Mức hỗ trợ |", "|---|---|", "| Phó phòng/ASM trở lên | 10 triệu đồng |",
           "| CBQL | 5 triệu đồng |", "| CBNV văn phòng | 2 triệu đồng |"]
GENERIC = "Mức hỗ trợ sinh con là bao nhiêu?"


def _expand(question: str, spans: list[str], text: str) -> faq_levels.LevelsVerdict:
    return faq_levels.verdict(question, spans, text)


# ── L1: one row ⇒ the whole block, verbatim ────────────────────────────────────────────

def test_hr_example_one_row_expands_to_the_whole_table_verbatim():
    result = _expand(GENERIC, ["| CBQL | 5 triệu đồng |"], HR_TABLE)
    assert result.state == faq_levels.STATE_EXPANDED and result.label == "CBQL"
    assert list(result.spans) == HR_ROWS
    assert faq_gate.verify_spans(HR_TABLE, result.spans).ok   # condition 1 still proves it


def test_question_already_naming_the_row_verbatim_is_kept():
    for question in ("Mức hỗ trợ sinh con cho CBQL là bao nhiêu?",
                     "mức hỗ trợ sinh con cho  cbql là bao nhiêu?"):   # case / spacing only
        result = _expand(question, ["| CBQL | 5 triệu đồng |"], HR_TABLE)
        assert result.state == faq_levels.STATE_KEPT
        assert result.spans == ("| CBQL | 5 triệu đồng |",)


def test_the_gate_accepts_a_question_that_names_the_row():
    """HR may split into per-audience FAQs: no audience check refuses them any more."""
    outcome = faq_gate.verify_answer_quality("Mức hỗ trợ sinh con cho CBQL là bao nhiêu?",
                                             ["| CBQL | 5 triệu đồng |"])
    assert outcome.ok, outcome


def test_a_total_row_is_copied_with_the_block_never_used_as_a_label():
    text = ("| Khoản | Số tiền |\n|---|---|\n| Tiền ăn | 3 triệu đồng |\n"
            "| Tiền xe | 2 triệu đồng |\n| Tổng cộng | 5 triệu đồng |")
    proposal = FaqProposal(section_ord=1, question="Tổng chi phí hỗ trợ là bao nhiêu?",
                           answer_spans=("| Tổng cộng | 5 triệu đồng |",))
    out = faq_levels.complete(proposal, text)
    assert out.question == proposal.question                     # no "Đối với Tổng cộng, …"
    assert out.answer_spans[-1] == "| Tổng cộng | 5 triệu đồng |"
    assert len(out.answer_spans) == 5                            # header, |---|, 3 rows


def test_unknown_titles_need_no_word_list():
    text = ("Phụ cấp trách nhiệm:\n- Trưởng nhà thuốc: 3.000.000 đồng/tháng\n"
            "- Dược sĩ: 1.500.000 đồng/tháng\n- Nhân viên kho: 800.000 đồng/tháng")
    result = _expand("Phụ cấp trách nhiệm là bao nhiêu?",
                     ["- Trưởng nhà thuốc: 3.000.000 đồng/tháng"], text)
    assert result.state == faq_levels.STATE_EXPANDED
    assert list(result.spans) == text.splitlines()[1:]          # the lead-in is not a row


def test_durations_of_one_kind_that_differ_are_levels():
    text = "Thời gian thử thách:\n- Nhân viên: 2 năm\n- Quản lý: 3 năm"
    result = _expand("Thời gian thử thách là bao lâu?", ["- Nhân viên: 2 năm"], text)
    assert result.state == faq_levels.STATE_EXPANDED
    assert list(result.spans) == ["- Nhân viên: 2 năm", "- Quản lý: 3 năm"]


def test_a_non_audience_table_is_expanded_or_kept_never_refused():
    """``| Vị trí | Sức chứa |`` lists rooms, not people — no inference either way."""
    text = "| Vị trí | Sức chứa |\n|---|---|\n| Phòng họp A | 20 người |\n| Hội trường | 120 người |"
    named = _expand("Phòng họp A chứa được bao nhiêu người?", ["| Phòng họp A | 20 người |"],
                    text)
    assert named.state == faq_levels.STATE_KEPT
    generic = _expand("Sức chứa phòng họp là bao nhiêu?", ["| Phòng họp A | 20 người |"], text)
    assert generic.state == faq_levels.STATE_EXPANDED and len(generic.spans) == 4
    assert faq_gate.verify_answer_quality("Sức chứa phòng họp là bao nhiêu?",
                                          list(generic.spans)).ok


# ── not a levels block ⇒ untouched ─────────────────────────────────────────────────────

def test_a_sheet_row_block_of_mixed_fields_is_not_a_levels_block():
    """``- Đối tượng: CBQL`` / ``- Mức hỗ trợ: 5 triệu`` is ONE record, not two levels."""
    text = "### Sheet1 · CBQL\n- Đối tượng: CBQL\n- Mức hỗ trợ: 5 triệu đồng\n- Ghi chú: theo QĐ"
    result = _expand(GENERIC, ["- Mức hỗ trợ: 5 triệu đồng"], text)
    assert result.spans == ("- Mức hỗ trợ: 5 triệu đồng",)
    assert faq_levels.review_state(GENERIC, ["- Mức hỗ trợ: 5 triệu đồng"], text) is None


@pytest.mark.parametrize("rows", [
    ["| A | 5 triệu đồng |", "| B | 5 triệu đồng |"],          # same value — no level
    ["| A | Theo quy định |", "| B | Theo hợp đồng |"],          # no number at all
])
def test_same_values_or_text_are_left_alone(rows):
    text = "| Đối tượng | Mức |\n|---|---|\n" + "\n".join(rows)
    assert _expand(GENERIC, [rows[0]], text).state == faq_levels.STATE_NONE


# ── notes, never blocks ────────────────────────────────────────────────────────────────

def test_prose_levels_are_a_note_only():
    text = ("Mức hỗ trợ: Phó phòng trở lên được 10 triệu đồng, CBQL được 5 triệu đồng, "
            "CBNV văn phòng được 2 triệu đồng.")
    span = "CBQL được 5 triệu đồng"
    result = _expand(GENERIC, [span], text)
    assert result.state == faq_levels.STATE_PROSE and result.spans == (span,)
    assert faq_levels.review_state(GENERIC, [span], text) == faq_levels.STATE_PROSE
    whole = _expand(GENERIC, [text], text)                         # the whole sentence: fine
    assert whole.state == faq_levels.STATE_NONE


def test_a_block_over_the_cap_keeps_its_row_and_carries_a_note():
    rows = [f"| Cấp {i} | {i} triệu đồng |" for i in range(1, faq_levels.MAX_BLOCK_ROWS + 2)]
    text = "| Cấp | Mức |\n|---|---|\n" + "\n".join(rows)
    result = _expand(GENERIC, [rows[3]], text)
    assert result.state == faq_levels.STATE_OVER_CAP and result.spans == (rows[3],)
    assert faq_levels.review_state(GENERIC, [rows[3]], text) == faq_levels.STATE_OVER_CAP


# ── one rule for publish, revise, golden, review screen ────────────────────────────────

def test_complete_replaces_spans_only_and_the_result_reads_full_block():
    proposal = FaqProposal(section_ord=3, question=GENERIC, paraphrases=("hỗ trợ sinh con",),
                           answer_spans=("| CBQL | 5 triệu đồng |",), proposer=PROPOSER_LLM)
    out = faq_levels.complete(proposal, HR_TABLE)
    assert out == replace(proposal, answer_spans=tuple(HR_ROWS))
    assert faq_levels.complete(proposal, None) is proposal         # section missing
    assert faq_levels.review_state(GENERIC, out.answer_spans, HR_TABLE) == "full_block"
    assert faq_levels.verdict(GENERIC, out.answer_spans, HR_TABLE).state == "full_block"


def test_golden_counts_a_one_row_answer_as_not_self_contained():
    assert faq_levels.missing(GENERIC, ["| CBQL | 5 triệu đồng |"], HR_TABLE) == ["dòng “CBQL”"]
    assert faq_levels.missing(GENERIC, HR_ROWS, HR_TABLE) == []
    assert faq_levels.missing("Mức cho CBQL?", ["| CBQL | 5 triệu đồng |"], HR_TABLE) == []


def test_golden_metric_reads_the_same_rule():
    from services.runtime.ai.eval import kb_faq_golden_metrics as gm

    sections = [{"id": "s1", "ord": 1, "path": "Điều 5", "text": HR_TABLE}]
    faqs = [{"id": "f1", "section": "s1", "question": GENERIC,
             "answer_spans": ["| CBQL | 5 triệu đồng |"]},
            {"id": "f2", "section": "s1", "question": GENERIC, "answer_spans": HR_ROWS}]
    out = gm.structure(faqs, sections, min_words=1)
    assert out["not_self_contained_ids"] == ["f1"] and out["levels_notes"] == 0


def test_a_revise_retry_is_expanded_before_it_is_judged(monkeypatch):
    from services.runtime.knowledge import faq_revise

    monkeypatch.setattr(faq_revise, "_ask", lambda proposal, *a, **k: replace(
        proposal, answer_spans=("| CBQL | 5 triệu đồng |",)))
    judged: list[tuple[str, ...]] = []

    def verify(candidate):
        judged.append(tuple(candidate.answer_spans))
        return faq_gate.GateOutcome(True)

    proposal = FaqProposal(section_ord=3, question=GENERIC, answer_spans=("Điều 5.",),
                           proposer=PROPOSER_LLM)
    out = faq_revise.revise_proposal(
        proposal, faq_gate.GateOutcome(False, faq_gate.REASON_ANSWER_HEADING_ONLY, ""),
        HR_TABLE, verify=verify)
    assert judged == [tuple(HR_ROWS)] and out.answer_spans == tuple(HR_ROWS)


# ── review 2026-12-08: every silent miss is a regression ───────────────────────────────

def test_bare_numbers_take_the_unit_their_header_names():
    """P1-1: ``| Đối tượng | Mức (triệu đồng) |`` + ``| CBQL | 5 |`` — the canonical HR shape."""
    text = "| Đối tượng | Mức (triệu đồng) |\n|---|---|\n| Phó phòng | 10 |\n| CBQL | 5 |\n| CBNV | 2 |"
    result = _expand(GENERIC, ["| CBQL | 5 |"], text)
    assert result.state == faq_levels.STATE_EXPANDED and list(result.spans) == text.splitlines()
    assert faq_levels.value_kind("5", "Mức (triệu đồng)") == "money"


def test_a_row_number_column_is_not_the_label():
    """Only the LEADING 1..n / STT column is dropped — a bare-number VALUE cell stays."""
    text = ("| STT | Đối tượng | Mức (triệu đồng) |\n|---|---|---|\n| 1 | Phó phòng | 10 |\n"
            "| 2 | CBQL | 5 |")
    named = _expand("Mức hỗ trợ cho CBQL là bao nhiêu?", ["| 2 | CBQL | 5 |"], text)
    assert named.state == faq_levels.STATE_KEPT and named.label == "CBQL"
    generic = _expand(GENERIC, ["| 2 | CBQL | 5 |"], text)
    assert generic.state == faq_levels.STATE_EXPANDED and generic.label == "CBQL"
    numbered = text.replace("| STT |", "| Số |")                     # 1..n without a header
    assert _expand(GENERIC, ["| 2 | CBQL | 5 |"], numbered).label == "CBQL"


@pytest.mark.parametrize("label,question", [
    ("A", "Mức hỗ trợ là bao nhiêu?"),                 # "A" is not "a" inside a word
    ("Vùng 1", "Mức lương tối thiểu Vùng 12 là bao nhiêu?"),
])
def test_the_label_must_be_named_as_whole_tokens(label, question):
    """P1-2: a raw substring check called these questions already named."""
    text = (f"| Vùng | Mức |\n|---|---|\n| {label} | 4 triệu đồng |\n| Khác 2 | 3 triệu đồng |")
    result = _expand(question, [f"| {label} | 4 triệu đồng |"], text)
    assert result.state == faq_levels.STATE_EXPANDED


def test_duplicate_values_with_a_value_only_span_are_a_partial_note():
    text = ("| Đối tượng | Mức |\n|---|---|\n| A1 | 5 triệu đồng |\n| B1 | 5 triệu đồng |\n"
            "| C1 | 2 triệu đồng |")
    result = _expand(GENERIC, ["5 triệu đồng"], text)
    assert result.state == faq_levels.STATE_PARTIAL and result.spans == ("5 triệu đồng",)
    assert faq_levels.review_state(GENERIC, ["5 triệu đồng"], text) == "partial"


def test_a_not_applicable_cell_makes_a_partial_note_not_silence():
    text = ("| Đối tượng | Mức |\n|---|---|\n| Phó phòng | 10 triệu đồng |\n"
            "| CBQL | 5 triệu đồng |\n| Thực tập sinh | Không áp dụng |")
    result = _expand(GENERIC, ["| CBQL | 5 triệu đồng |"], text)
    assert result.state == faq_levels.STATE_PARTIAL


def test_mixed_kinds_are_a_partial_note():
    text = "| Đối tượng | Mức |\n|---|---|\n| A | 5 triệu đồng |\n| B | 2 năm |"
    assert _expand(GENERIC, ["| A | 5 triệu đồng |"], text).state == faq_levels.STATE_PARTIAL


def test_an_empty_cell_keeps_its_position():
    text = ("| Đối tượng | Mức | Ghi chú |\n|---|---|---|\n| Phó phòng | 10 triệu đồng | |\n"
            "| CBQL | 5 triệu đồng | theo QĐ |")
    result = _expand(GENERIC, ["| CBQL | 5 triệu đồng | theo QĐ |"], text)
    assert result.state == faq_levels.STATE_EXPANDED and len(result.spans) == 4


def test_two_tables_without_a_blank_line_are_a_note_never_expanded():
    """#2813 (same rule as the chat): only a run's first line is a header; a glued second
    table is not provably two blocks — a note, the text unchanged."""
    text = ("| Đối tượng | Mức |\n|---|---|\n| Phó phòng | 10 triệu đồng |\n| CBQL | 5 triệu đồng |\n"
            "| Hạng | Số ngày |\n|---|---|\n| Hạng 1 | 12 ngày |\n| Hạng 2 | 14 ngày |")
    result = _expand(GENERIC, ["| CBQL | 5 triệu đồng |"], text)
    assert result.state == faq_levels.STATE_PARTIAL
    assert result.spans == ("| CBQL | 5 triệu đồng |",)


def test_a_list_followed_by_a_colon_sentence_stops_before_it():
    text = ("Mức hỗ trợ:\n- Phó phòng: 10 triệu đồng\n- CBQL: 5 triệu đồng\n"
            "Lưu ý: tối đa 3 lần mỗi năm.")
    result = _expand(GENERIC, ["- CBQL: 5 triệu đồng"], text)
    assert list(result.spans) == ["- Phó phòng: 10 triệu đồng", "- CBQL: 5 triệu đồng"]


def test_a_stored_single_row_answer_shows_single_row_on_the_review_screen():
    """P1-4: older / imported / hand-written FAQs that quote one row are marked too."""
    assert faq_levels.review_state(GENERIC, ["| CBQL | 5 triệu đồng |"], HR_TABLE) == "single_row"
    assert "single_row" in faq_levels.REVIEW_STATES


@pytest.mark.parametrize("text,kind", [
    ("0901 234 567", "text"), ("19006600", "count"), ("028.3933.6789", "text"),
    ("15 tháng 5 năm 2025", "date"), ("tháng 5 năm 2025", "date"), ("2 năm", "duration"),
])
def test_phones_are_not_counts_and_dates_in_words_are_not_durations(text, kind):
    assert faq_levels.value_kind(text) == kind


def test_phone_lists_are_not_levels():
    text = "Liên hệ:\n- Hà Nội: 024 3933 6789\n- TP HCM: 028 3933 6790"
    result = _expand("Số điện thoại là gì?", ["- Hà Nội: 024 3933 6789"], text)
    assert result.state == faq_levels.STATE_NONE


def test_other_spans_inside_a_block_line_are_kept():
    """P2-6: only the quoted row, a whole line or a whole cell is replaced by the block."""
    spans = ["Phó phòng", "| CBQL | 5 triệu đồng |"]
    result = _expand(GENERIC, spans, HR_TABLE)
    assert result.spans[0] == "Phó phòng" and list(result.spans[1:]) == HR_ROWS


# ── review round 3: act only when certain, otherwise a visible note ────────────────────

@pytest.mark.parametrize("text", [
    # a continuation row (empty label cell) — the table is not provably one row per level
    "| Đối tượng | Mức |\n|---|---|\n| CBQL | 5 triệu đồng |\n| | 6 triệu đồng |\n| CBNV | 2 triệu đồng |",
    # an escaped pipe inside a cell
    "| Đối tượng | Mức |\n|---|---|\n| CBQL \\| HCM | 5 triệu đồng |\n| CBNV \\| HN | 2 triệu đồng |",
    # a row wider than the header
    "| Đối tượng | Mức |\n|---|---|\n| CBQL | 5 triệu đồng | x |\n| CBNV | 2 triệu đồng | y |",
])
def test_a_malformed_table_is_a_partial_note_never_expanded(text):
    row = text.splitlines()[2]
    result = _expand(GENERIC, [row], text)
    assert result.state == faq_levels.STATE_PARTIAL and result.spans == (row,)


def test_text_beside_a_row_in_one_span_is_kept_as_its_own_span():
    span = "| CBQL | 5 triệu đồng |\nHồ sơ nộp trong 30 ngày."
    result = _expand(GENERIC, [span], HR_TABLE)
    assert result.state == faq_levels.STATE_EXPANDED
    assert list(result.spans) == [*HR_ROWS, "Hồ sơ nộp trong 30 ngày."]
    assert faq_gate.verify_spans(HR_TABLE, result.spans).ok


def test_a_row_inside_a_sentence_cannot_be_split_so_it_is_a_note():
    text = "| Đối tượng | Mức |\n|---|---|\n| CBQL | 5 triệu đồng |\n| CBNV | 2 triệu đồng |"
    span = "Xem | CBQL | 5 triệu đồng |"
    result = _expand(GENERIC, [span], text + "\n" + span)
    assert result.state == faq_levels.STATE_PARTIAL and result.spans == (span,)


def test_kept_only_when_the_quoted_row_is_the_longest_label_named():
    text = ("| Đối tượng | Mức |\n|---|---|\n| CBQL | 5 triệu đồng |\n"
            "| CBQL cấp cao | 8 triệu đồng |\n| CBNV | 2 triệu đồng |")
    wrong = _expand("Mức hỗ trợ cho CBQL cấp cao là bao nhiêu?", ["| CBQL | 5 triệu đồng |"], text)
    assert wrong.state == faq_levels.STATE_EXPANDED and len(wrong.spans) == 5
    right = _expand("Mức hỗ trợ cho CBQL cấp cao là bao nhiêu?",
                    ["| CBQL cấp cao | 8 triệu đồng |"], text)
    assert right.state == faq_levels.STATE_KEPT


def test_a_truncated_value_is_a_partial_note():
    text = "Mức hỗ trợ:\n- Phó phòng: 10 triệu đồng\n- CBQL: 5 triệu đồng\n- CBNV: 2 triệu đồng"
    result = _expand(GENERIC, ["CBQL: 5 triệu"], text)
    assert result.state == faq_levels.STATE_PARTIAL and result.spans == ("CBQL: 5 triệu",)


# ── #2813: full_block carries the header; the section floor closes the silent shapes ───

def test_full_block_without_header_gets_the_header_and_separator_verbatim():
    body = HR_ROWS[2:]                                       # the model quoted the rows only
    result = _expand(GENERIC, body, HR_TABLE)
    assert result.state == faq_levels.STATE_FULL_BLOCK and list(result.spans) == HR_ROWS
    assert faq_gate.verify_spans(HR_TABLE, result.spans).ok
    proposal = FaqProposal(section_ord=3, question=GENERIC, answer_spans=tuple(body))
    assert faq_levels.complete(proposal, HR_TABLE).answer_spans == tuple(HR_ROWS)
    whole = replace(proposal, answer_spans=tuple(HR_ROWS))
    assert faq_levels.complete(whole, HR_TABLE) is whole     # already whole: untouched


_SILENT_SHAPES = {   # the 7 shapes of #2813 — each was STATE_NONE / kept before the floor
    "two_labels_named_one_quoted": (
        "Mức hỗ trợ cho CBQL và CBNV là bao nhiêu?",
        "| Đối tượng | Mức hỗ trợ |\n|---|---|\n| CBQL | 5 triệu đồng |\n| CBNV | 2 triệu đồng |",
        ["| CBQL | 5 triệu đồng |"]),
    "merged_label_cell": (
        GENERIC,
        "| Đối tượng | Thâm niên | Mức |\n|---|---|---|\n| CBQL | dưới 5 năm | 5 triệu đồng |\n"
        "| | từ 5 năm | 7 triệu đồng |\n| CBNV | dưới 5 năm | 2 triệu đồng |",
        ["| CBQL | dưới 5 năm | 5 triệu đồng |", "| CBNV | dưới 5 năm | 2 triệu đồng |"]),
    "second_separator_before_total": (   # every row quoted: not levels ⇒ the floor
        GENERIC,
        "| Khoản | Số tiền |\n|---|---|\n| Tiền ăn | 3 triệu đồng |\n| Tiền xe | 2 triệu đồng |\n"
        "|---|---|\n| Tổng cộng | 5 triệu đồng |",
        ["| Tiền ăn | 3 triệu đồng |", "| Tiền xe | 2 triệu đồng |",
         "| Tổng cộng | 5 triệu đồng |"]),
    "figure_in_first_column": (
        GENERIC,
        "| Mức | Đối tượng |\n|---|---|\n| 10 triệu đồng | Phó phòng |\n| 5 triệu đồng | CBQL |",
        ["| 5 triệu đồng | CBQL |"]),
    "blank_line_list": (
        GENERIC, "Mức hỗ trợ:\n\n- Phó phòng: 10 triệu đồng\n\n- CBQL: 5 triệu đồng",
        ["- CBQL: 5 triệu đồng"]),
    "long_bullet_values": (
        GENERIC, "- Phó phòng: 10 triệu đồng cho mỗi lần sinh con\n"
                 "- CBQL: 5 triệu đồng cho mỗi lần sinh con",
        ["- CBQL: 5 triệu đồng cho mỗi lần sinh con"]),
    "numbered_list_without_colon": (
        GENERIC, "1. Phó phòng được 10 triệu đồng\n2. CBQL được 5 triệu đồng",
        ["2. CBQL được 5 triệu đồng"]),
}


@pytest.mark.parametrize("name", sorted(_SILENT_SHAPES))
def test_every_silent_shape_now_carries_the_section_note(name):
    question, text, spans = _SILENT_SHAPES[name]
    result = _expand(question, spans, text)
    assert result.state == faq_levels.STATE_SECTION_LEVELS
    assert result.spans == tuple(spans)                      # a note: the text is untouched
    assert faq_levels.review_state(question, spans, text) == "section_levels"
    assert faq_levels.review_state(question, spans, text, generated=False) is None  # manual
    proposal = FaqProposal(section_ord=1, question=question, answer_spans=tuple(spans))
    assert faq_levels.complete(proposal, text) is proposal


def test_a_section_with_one_level_carries_no_note():
    text = "Mức hỗ trợ: 5 triệu đồng.\nHồ sơ nộp trong 30 ngày.\nNgày 15/5/2025, ngày 20/6/2025."
    assert _expand(GENERIC, ["Mức hỗ trợ: 5 triệu đồng."], text).state == faq_levels.STATE_NONE
    assert not faq_levels_section.section_has_levels("15 tháng 5 năm 2025\n20 tháng 6 năm 2026")


def test_kept_naming_both_labels_without_section_levels_stays_kept():
    text = ("| Đối tượng | Mức |\n|---|---|\n| CBQL | Theo quy định |\n"
            "| CBNV | Theo hợp đồng |")
    result = _expand("Mức cho CBQL và CBNV?", ["| CBQL | Theo quy định |"], text)
    assert result.state == faq_levels.STATE_KEPT


def test_golden_counts_the_section_note():
    from services.runtime.ai.eval import kb_faq_golden_metrics as gm

    question, text, spans = _SILENT_SHAPES["blank_line_list"]
    sections = [{"id": "s1", "ord": 1, "path": "Điều 5", "text": text}]
    out = gm.structure([{"id": "f1", "section": "s1", "question": question,
                         "answer_spans": spans}], sections, min_words=1)
    assert out["levels_notes"] == 1


# ── review of !1180 ────────────────────────────────────────────────────────────────────

TOTALS = ("| Khoản | Số tiền |\n|---|---|\n| Tiền ăn | 3 triệu đồng |\n| Tiền xe | 2 triệu đồng |\n"
          "|---|---|\n| Tiền nhà | 4 triệu đồng |\n| Tổng cộng | 9 triệu đồng |")


@pytest.mark.parametrize("spans", [
    ["| Tiền ăn | 3 triệu đồng |"],                                        # one row
    TOTALS.splitlines()[2:4] + TOTALS.splitlines()[5:],                   # every body row
])
def test_a_second_rule_mid_table_never_makes_a_data_row_a_header(spans):
    """P1-a: ``|---|`` not directly under the first line ⇒ not well-formed: no expansion, no
    header prepend ("| Tiền xe |" was copied as a header), a visible note, text unchanged."""
    result = _expand(GENERIC, spans, TOTALS)
    assert result.spans == tuple(spans)
    assert result.state in (faq_levels.STATE_PARTIAL, faq_levels.STATE_SECTION_LEVELS)


def test_kept_on_a_table_with_a_merged_label_cell_is_not_proven():
    """P1-b: the dropped continuation row holds CBQL's other level."""
    text = ("| Đối tượng | Thâm niên | Mức |\n|---|---|---|\n| CBQL | dưới 5 năm | 5 triệu đồng |\n"
            "| | từ 5 năm | 7 triệu đồng |\n| CBNV | dưới 5 năm | 2 triệu đồng |")
    span = ["| CBQL | dưới 5 năm | 5 triệu đồng |"]
    assert _expand("Mức hỗ trợ cho CBQL?", span, text).state == faq_levels.STATE_SECTION_LEVELS


def test_kept_with_the_label_given_another_figure_elsewhere_is_not_proven():
    """P2: prose "Riêng CBQL vùng sâu được 8 triệu đồng" outside the quoted row ⇒ note."""
    text = HR_TABLE + "\nRiêng CBQL vùng sâu được 8 triệu đồng."
    span = ["| CBQL | 5 triệu đồng |"]
    assert _expand("Mức hỗ trợ cho CBQL?", span, text).state == faq_levels.STATE_SECTION_LEVELS
    assert _expand("Mức hỗ trợ cho CBQL?", span, HR_TABLE).state == faq_levels.STATE_KEPT


@pytest.mark.parametrize("text", [
    "1. Phó phòng được 3 suất\n2. CBQL được 2 suất",       # bare counts on numbered lines
    "| Số suất | Đối tượng |\n|---|---|\n| 3 | Phó phòng |\n| 2 | CBQL |",   # first column
])
def test_bare_counts_in_list_lines_and_any_table_column_feed_the_floor(text):
    """P2: counts were read only in value columns of a parsed block."""
    assert faq_levels_section.section_has_levels(text)
    span = [text.splitlines()[-1]]
    assert _expand(GENERIC, span, text).state == faq_levels.STATE_SECTION_LEVELS


def test_a_row_number_column_and_phones_do_not_feed_the_floor():
    text = "| STT | Đối tượng | Ghi chú |\n|---|---|---|\n| 1 | CBQL | theo QĐ |\n| 2 | CBNV | theo HĐ |"
    assert not faq_levels_section.section_has_levels(text)
    assert not faq_levels_section.section_has_levels("- Hà Nội: 024 3933 6789\n- HCM: 028 3933 6790")


# ── #2816: references / dates are not levels; prose levels are not silent ─────────────

@pytest.mark.parametrize("text", [
    "Căn cứ:\n- Điều 3 Quy chế lương\n- Điều 5 Nghị định 145\nMức hỗ trợ: 5 triệu đồng.",
    "Theo Khoản 2 Điều 5 Nghị định 145/2020/NĐ-CP.\nThông tư 05/2023/TT-BLĐTBXH.\n"
    "- Mục 1 Chương 3\nMức hỗ trợ: 5 triệu đồng.",
    "| Văn bản | Nội dung |\n|---|---|\n| Điều 3 | lương |\n| Điều 5 | thưởng |\n"
    "Mức hỗ trợ: 5 triệu đồng.",
])
def test_reference_numbers_are_not_levels(text):
    """P2 false note: "Điều 3" / "Điều 5 Nghị định 145" were read as two different counts."""
    assert not faq_levels_section.section_has_levels(text)
    assert _expand(GENERIC, ["Mức hỗ trợ: 5 triệu đồng."], text).state == faq_levels.STATE_NONE


@pytest.mark.parametrize("text,header,kind", [
    ("15", "Ngày", "duration"), ("3", "Thâm niên (năm)", "duration"), ("Điều 3", "", "count"),
    ("3", "", "count"), ("2024", "", "count"), ("2/năm", "", "count"),
])
def test_value_kind_is_unchanged_by_the_floor_reference_skip(text, header, kind):
    assert faq_levels.value_kind(text, header) == kind


@pytest.mark.parametrize("text", [
    "CBNV được 1 suất.\nHồ sơ nộp tại phòng nhân sự.",                  # one figure
    "Có 2 trường hợp.\nHồ sơ gồm 3 bước.",                               # different nouns
    "Năm 2024 áp dụng.\nNăm 2025 áp dụng.\n2024 và 2025 đều áp dụng.",  # years
])
def test_prose_without_levels_stays_silent(text):
    assert not faq_levels_section.section_has_levels(text)
    assert _expand(GENERIC, [text.splitlines()[0]], text).state == faq_levels.STATE_NONE


def test_kept_on_a_clean_table_stays_kept_beside_other_labels_prose_levels():
    text = HR_TABLE + "\nPhó phòng được 3 suất.\nCBNV được 1 suất."
    span = ["| CBQL | 5 triệu đồng |"]
    assert _expand("Mức hỗ trợ cho CBQL?", span, text).state == faq_levels.STATE_KEPT


# ── review of !1183 ────────────────────────────────────────────────────────────────────

def test_a_day_header_alone_is_a_duration_unit_not_a_date_column():
    """P1: header "Ngày" is a duration unit too — rows 5 / 10 are levels, as on ci."""
    text = "| Đối tượng | Ngày |\n|---|---|\n| CBQL | 5 |\n| CBNV | 10 |"
    result = _expand(GENERIC, ["| CBQL | 5 |"], text)
    assert result.state == faq_levels.STATE_EXPANDED and len(result.spans) == 4


@pytest.mark.parametrize("text", [
    "Phó phòng được 10 triệu đồng. CBNV được 2 triệu đồng.",
])
def test_two_sentences_on_one_line_are_two_places(text):
    """P1 silent: the floor read per line, prose per sentence — one line, two sentences."""
    assert faq_levels_section.section_has_levels(text)
    span = [text.split(". ")[1]]
    assert _expand(GENERIC, span, text).state == faq_levels.STATE_PROSE
    assert _expand(GENERIC, [text], text).state == faq_levels.STATE_SECTION_LEVELS


@pytest.mark.parametrize("text", [
    "- Nhân viên làm việc tại văn phòng: được 1 suất mỗi năm theo quy định.\n"
    "- Nhân viên làm việc tại cửa hàng: được 2 suất mỗi năm theo quy định.",
])
def test_levels_behind_a_colon_lead_keep_their_note(text):
    """Review of 51a58a65c: an enumeration rule cut at ":" silenced these (ci: a note)."""
    assert faq_levels_section.section_has_levels(text)
    span = [text.splitlines()[0]]
    assert _expand(GENERIC, span, text).state == faq_levels.STATE_SECTION_LEVELS


@pytest.mark.parametrize("text", [
    "| Đối tượng | Mức |\n|---|---|\n| A | 2/năm |\n| B | 3/năm |",
    "- Quản lý: 100/người\n- Nhân viên: 50/người",
    "| Ca | Số suất |\n|---|---|\n| Ca ngày | 2/ca |\n| Ca đêm | 3/ca |",
    "| Đối tượng | Số lượng |\n|---|---|\n| A | 2000 |\n| B | 1500 |",
])
def test_rates_and_four_digit_counts_stay_levels(text):
    """Owner 08/12: only the number right after a reference word is dropped — a rate
    ("2/năm") or a 4-digit count is a level, expanded as on ci."""
    span = [text.splitlines()[2] if text.startswith("|") else text.splitlines()[0]]
    assert _expand(GENERIC, span, text).state == faq_levels.STATE_EXPANDED


def test_identical_sentences_on_two_lines_are_two_places():
    """Review of dd9cad1c2 (P1): places keyed by text merged repeated sentences."""
    text = ("Đợt một. CBQL 5 triệu đồng, CBNV 2 triệu đồng.\n"
            "Đợt hai. CBQL 5 triệu đồng, CBNV 2 triệu đồng.")
    assert faq_levels_section.section_has_levels(text)
    span = [text.splitlines()[0]]
    assert _expand(GENERIC, span, text).state == faq_levels.STATE_SECTION_LEVELS


def test_reference_cells_in_a_levels_table_expand_as_on_ci():
    """Review of dd9cad1c2 (P2): the reference skip is the floor's, never the block rules'."""
    text = "| Đối tượng | Mức |\n|---|---|\n| CBQL | Mục 2 |\n| CBNV | Mục 3 |"
    assert _expand(GENERIC, ["| CBQL | Mục 2 |"], text).state == faq_levels.STATE_EXPANDED


def test_prose_ordinals_without_a_bullet_stay_as_on_ci():
    text = "Quý 1 nộp báo cáo. Quý 2 nộp kế hoạch."
    assert _expand(GENERIC, ["Quý 1 nộp báo cáo."], text).state == faq_levels.STATE_NONE
