"""R-10 — the ONE display stage, and the three gate metrics it has to drive to 0.

Red when the stage is removed, which is the point (spec ``kb-harness-wave-3``
§Verification): every case here is a shape the dialog gate counted on the live
corpus, not an invented one.

* ``punct_artifacts`` — ``,,.`` / ``,.`` / ``, .`` left by a marker or coordinate
  removal (probe: 82 of 2023 replies).
* ``conversations_with_multiple_openers`` — the model wrote its own frame line and
  CODE added one on top (release check: 1).
* ``artefact_labels`` — the audit pasted ``Lưu ý thêm:`` in front of a quote that
  already opened with ``Lưu ý:`` (probe: 3).

Plus the two properties the streaming invariant rests on, as property tests over a
corpus rather than one example: :func:`kb_display.display_body` is **idempotent**
and **prefix-stable at a sentence boundary**, so the streamed preview and
``done.reply`` are the same bytes for the text they share.

No DB, no model: every function under test is pure.
"""
from __future__ import annotations

import pytest

from services.runtime.ai import kb_cell_coords as cell_coords
from services.runtime.ai import kb_condition_audit as audit
from services.runtime.ai import kb_display as display
from services.runtime.ai import kb_persona as persona
from services.runtime.ai.eval import kb_golden_dialog as dlg
from services.runtime.ai.eval import kb_golden_dialog_rules as rules
from services.runtime.ai.kb_answer_verify import stable_boundary, verify_answer

OPENER = sorted(persona.FAQ_OPENERS)[0]
CLOSER = sorted(line for line in persona.FAQ_CLOSERS if line.strip())[0]

#: Raw composed answers, in the shape the composer actually emits: trailing
#: ``[c:id]`` markers, Vietnamese prose, a list, an ellipsis, a cell coordinate.
RAW_CORPUS: tuple[str, ...] = (
    "Phép năm của nhân viên chính thức là 12 ngày. [c:11] "
    "Nhân viên thử việc chưa được tính phép. [c:11]",
    "Mức phụ cấp là 500.000 đồng/tháng. [c:7]\n"
    "Anh chị nộp đơn trước 3 ngày. [c:7]",
    "Theo bảng lương, mức là 5 triệu. [c:9] Em gửi anh chị các mốc sau:\n"
    "- Tháng 1: 5 triệu. [c:9]\n"
    "- Tháng 2: 6 triệu. [c:9]",
    "Anh chị đợi một chút... hồ sơ cần 2 giấy tờ. [c:3]",
    "Xem cột A, dòng 2 để biết mức hỗ trợ. [c:5] Mức là 1 triệu. [c:5]",
)


# ── punctuation: the table of live artefacts ──────────────────────────────────


@pytest.mark.parametrize("raw,want", [
    ("Theo quy định ,, . Mức là 5 triệu.", "Theo quy định. Mức là 5 triệu."),
    ("Mức là 5 triệu ,.", "Mức là 5 triệu."),
    ("Mức là 5 triệu , .", "Mức là 5 triệu."),
    ("Nghỉ 12 ngày,, phép năm.", "Nghỉ 12 ngày, phép năm."),
    ("Theo bảng:: mức là 5 triệu.", "Theo bảng: mức là 5 triệu."),
    ("Hai câu.. Ba câu....", "Hai câu. Ba câu."),
    ("Phụ cấp ( ) là 500k.", "Phụ cấp là 500k."),
])
def test_every_live_punct_artefact_is_normalised(raw: str, want: str) -> None:
    assert display.punct_normalize(raw) == want


@pytest.mark.parametrize("text", [
    "Anh chị đợi một chút... Tím tra giúp nha.",   # ellipsis is CONTENT
    "2. Nộp đơn trước 3 ngày.",                     # numbered line
    "Mức là 5 triệu, 3 ngày phép.",                 # a real comma
    "Theo quy định: mức là 5 triệu.",               # a real lead-in colon
])
def test_punct_normalize_never_touches_real_punctuation(text: str) -> None:
    assert display.punct_normalize(text) == text


def test_punct_normalize_has_one_definition(RAW: None = None) -> None:
    """``kb_cell_coords`` must not keep its own copy of the table (§6.4)."""
    assert not hasattr(cell_coords, "_TIDY")
    assert cell_coords.punct_normalize is display.punct_normalize


def test_a_coordinate_removal_no_longer_leaves_debris() -> None:
    """The defect the move fixes: the scrub left ``,.`` behind."""
    assert cell_coords.scrub("Mức hỗ trợ ở dòng 12 , . Anh chị xem nha.") == \
        "Mức hỗ trợ. Anh chị xem nha."


# ── the two properties the streaming invariant rests on ──────────────────────


@pytest.mark.parametrize("raw", RAW_CORPUS)
def test_display_body_is_idempotent(raw: str) -> None:
    once = display.display_body(raw)
    assert display.display_body(once) == once


@pytest.mark.parametrize("raw", RAW_CORPUS)
def test_display_body_is_prefix_stable_at_a_sentence_boundary(raw: str) -> None:
    """Every verified prefix the composer may ship is a PREFIX of the final text.

    This is the invariant ``_emit_verified`` slices the next batch off
    (``full_display[len(emitted_display):]``): break it and streamed text jumps or
    duplicates mid-answer.
    """
    full = display.display_body(raw)
    for size in range(1, len(raw) + 1):
        cut = stable_boundary(raw[:size], final=False)
        if cut <= 0:
            continue
        prefix = display.display_body(raw[:cut])
        assert full.startswith(prefix), (raw[:cut], prefix, full)


@pytest.mark.parametrize("raw", RAW_CORPUS)
def test_the_streamed_preview_equals_done_reply_byte_for_byte(raw: str) -> None:
    """The batches the composer emits, concatenated, ARE ``done.reply``'s body."""
    emitted, cut = "", 0
    for size in range(1, len(raw) + 1):
        new_cut = stable_boundary(raw[:size], final=False)
        if new_cut <= cut:
            continue
        cut = new_cut
        full = display.display_body(raw[:cut])
        emitted += full[len(emitted):]
    body = display.display_body(raw)
    emitted += body[len(emitted):]       # the final (``done``) batch
    assert emitted == body


# ── frame_strip: the model must not write the frame ──────────────────────────


class _Res:
    """A :class:`VerifyResult` stand-in — only ``ok`` is read."""

    def __init__(self, ok: bool) -> None:
        self.ok = ok


def _ok(_text: str) -> _Res:
    return _Res(True)


def _never(_text: str) -> _Res:
    return _Res(False)


def test_a_curated_line_the_model_echoed_is_dropped_without_a_verifier() -> None:
    """Leg (i): Tím's own line is fact-free, so removing it cannot unground."""
    out = display.frame_strip(f"{OPENER}\n\nPhép năm là 12 ngày.")
    assert out.line == OPENER
    assert out.text == "Phép năm là 12 ngày."


def test_an_invented_opener_is_dropped_only_when_code_adds_a_real_one() -> None:
    """Leg (iii): the double-greeting defect, and only that.

    The fixture moved from "Dạ, Tím xin trả lời anh chị ạ:" to a frame-SHAPED line
    that announces nothing, because the first one is now leg (ii) and goes whether
    or not an opener is due (:func:`kb_display.meta_lead_in`). The invariant this
    test was written for is unchanged and still pinned: a short fact-free
    ``:``-line that is a plausible LIST lead-in is removed only when CODE is
    replacing it with a real opener.
    """
    body = "Các mốc chính gồm có:\n\nPhép năm là 12 ngày. [c:11]"
    kept = display.frame_strip(body, adding_opener=False, verify=_ok)
    assert kept.line == "" and kept.text == body
    stripped = display.frame_strip(body, adding_opener=True, verify=_ok)
    assert stripped.line == "Các mốc chính gồm có:"
    assert stripped.text == "Phép năm là 12 ngày. [c:11]"


def test_a_removal_that_does_not_re_verify_keeps_the_certified_text() -> None:
    """The fail-loud fallback R-10 asks for: never pay an answer for a tidy-up.

    Driven with a double on purpose. No RAW composed text was found that the real
    verifier accepts WITH a frame-shaped head line and rejects without it (the
    list-lead-in carve-out exempts the lead-in itself, never the cited items
    behind it), so the net is here for inputs nobody has seen yet — which is
    exactly when "keep what was proven" has to hold.
    """
    body = "Các mốc gồm:\n\nTháng 1: 5 triệu. [c:9]"
    out = display.frame_strip(body, adding_opener=True, verify=_never)
    assert out.line == "" and out.text == body


def test_the_real_verifier_clears_the_strip_and_still_cites_the_same_chunk() -> None:
    """Against :func:`verify_answer` itself, not a double.

    Also the reason this stage exists: the verifier ACCEPTS the invented opener
    (its list-lead-in carve-out reads a short colon line with a cited block behind
    it as a lead-in), so "the model must not write the frame" can only be enforced
    at the display stage.
    """
    hits = [{"chunk_id": 11, "text": "Phép năm của nhân viên chính thức là 12 "
                                     "ngày. Nhân viên thử việc chưa được tính phép."}]
    raw = ("Dạ, Tím xin trả lời anh chị ạ:\n"
           "Phép năm của nhân viên chính thức là 12 ngày. [c:11]")
    assert verify_answer(raw, hits).ok          # the verifier cannot see the defect
    out = display.frame_strip(
        raw, adding_opener=True, verify=lambda text: verify_answer(text, hits))
    assert out.line == "Dạ, Tím xin trả lời anh chị ạ:"
    assert out.text == "Phép năm của nhân viên chính thức là 12 ngày. [c:11]"
    assert out.result.ok and out.result.cited_ids == (11,)


def test_leg_two_refuses_to_guess_without_a_verifier() -> None:
    """Display text carries no marker, so nothing there can be re-proven."""
    body = "Các mốc gồm:\n\nTháng 1: 5 triệu."
    assert display.frame_strip(body, adding_opener=True).text == body


def test_a_frame_shaped_line_that_is_the_whole_answer_is_kept() -> None:
    assert display.frame_strip(OPENER).text == OPENER


# ── meta lead-in: the model announced the answer instead of giving it ────────

#: Every ``:``-terminated head line of the seven golden runs that ANNOUNCES the
#: answer — all 8 of them, verbatim, with the run and turn they shipped on. The
#: last four are what the phrase list used to catch; the first four are what it
#: let through, each one a reword of a caught sibling in the SAME conversation.
LIVE_META_LEAD_INS: tuple[str, ...] = (
    # r2c seed 11 · g_multi_000196#2 — the turn that turned the gate red (TD-0576)
    "Dạ anh chị ơi, em xin trả lời về vấn đề này ạ:",
    # t0 seed 23 · g_multi_000245#3 — the measured escape (TD-0574): one modifier
    # between "thông tin" and "như sau" and the contiguous phrase stopped matching
    "Tím xin gửi anh chị thông tin về một số định mức Chế độ Công đoàn viên "
    "như sau ạ:",
    # r2c seed 11 · g_multi_000886#1 and g_multi_000164#2
    "Dạ, Tím xin hướng dẫn anh chị cách làm hồ sơ thanh toán như sau ạ:",
    "Tím gửi anh chị các định mức chế độ Công đoàn viên nè:",
    # baseline 20261018-ci-r9 seed 23 · g_multi_000245#2 and #3
    "Dạ, về thắc mắc của anh chị thì Tím xin giải đáp như sau ạ:",
    "Dạ, về định mức Chế độ Công đoàn viên thì em xin gửi anh chị thông tin "
    "như sau ạ:",
    # primary seed 23 · g_multi_000245#2 and #3
    "Dạ, Tím xin trả lời anh chị về các định mức này ạ:",
    "Dạ, Tím gửi anh chị các định mức chế độ Công đoàn viên như sau ạ:",
)

#: Lines the rule must NOT touch, all live too: legitimate list lead-ins (the
#: reader, not Tím, is the subject), a persona frame line that happens to contain
#: "trả lời", and the two content lines that carry a speaking verb WITHOUT the
#: politeness marker — one of them an instruction to the employee to send
#: something, which a looser rule would have deleted from the answer.
LIVE_NOT_META: tuple[str, ...] = (
    "Để ký hợp đồng lao động điện tử, anh chị có thể thực hiện theo hai cách sau:",
    "Các hình thức kỷ luật lao động hiện đang áp dụng gồm:",
    "Dưới đây là các định mức Chế độ Công đoàn mà em tìm thấy cho anh chị nè:",
    "Câu này Tím trả lời liền được:",
    "Anh chị tham khảo thông tin Tím tìm được nhé:",
    "Anh chị liên hệ đến HR phụ trách vùng mình đang làm việc để được hỗ trợ cập "
    "nhật thay đổi số tài khoản nhận lương nhé. Hoặc anh chị có thể gửi thông tin "
    "vào FPT Chat của Nhân sự phụ trách để được hỗ trợ. Cụ thể là:",
    "Anh chị có thể đăng ký sử dụng ứng dụng Vui App bằng thông tin account làm "
    "việc. Định mức ứng như sau:",
    "Để xin nghỉ việc, anh chị cần thực hiện các bước sau ạ:",
)


@pytest.mark.parametrize("line", LIVE_META_LEAD_INS)
def test_every_live_announcement_classifies_as_a_meta_lead_in(line: str) -> None:
    """Recall: 8 of 8, including the four the phrase list missed (TD-0574)."""
    assert display.meta_lead_in(line) is True
    assert rules.lead_in_kind(line) == "meta"


@pytest.mark.parametrize("line", LIVE_NOT_META)
def test_a_live_list_lead_in_or_instruction_is_not_a_meta_lead_in(line: str) -> None:
    """Precision: 0 of the other 4388 live reply lines, these 8 being the ones a
    looser rule would have taken (a speaking verb, but nobody speaking)."""
    assert display.meta_lead_in(line) is False
    assert rules.lead_in_kind(line) != "meta"


@pytest.mark.parametrize("line", [
    "Dạ, Tím xin trả lời anh chị về thời gian nhận lương:",   # states no fact
    "Lương được trả vào ngày 15, Tím xin gửi anh chị thông tin như sau:",  # figure
    "Dạ, Tím xin trả lời anh chị về thời gian nhận lương ạ",  # no colon
])
def test_the_contract_is_a_fact_free_colon_line(line: str) -> None:
    assert display.meta_lead_in(line) is (line.endswith(":")
                                          and "ngày 15" not in line)


def test_a_meta_lead_in_is_dropped_even_when_no_opener_is_due() -> None:
    """Leg (ii), and the defect it closes.

    ``g_multi_000196#2`` is the SECOND answer of its thread, so no greeting was
    due (G1) — which is exactly why the frame-shaped leg never looked at it and
    the announcement shipped into a gate set to zero. An announcement is debris
    whichever turn it sits on.
    """
    body = (f"{LIVE_META_LEAD_INS[0]}\n\n"
            "Anh chị được nghỉ 6 tháng thai sản. [c:11]")
    out = display.frame_strip(body, adding_opener=False, verify=_ok)
    assert out.line == LIVE_META_LEAD_INS[0]
    assert out.text == "Anh chị được nghỉ 6 tháng thai sản. [c:11]"


def test_a_meta_lead_in_is_never_guessed_away_without_a_verifier() -> None:
    """A curated FAQ body (T1, served VERBATIM under R-32) reaches the display
    door with no verifier, so the two guessing legs stay off: its voice is a
    publish-time matter (``faq_clean``), never a serve-time rewrite."""
    body = f"{LIVE_META_LEAD_INS[0]}\n\nAnh chị được nghỉ 6 tháng thai sản."
    assert display.frame_strip(body).text == body
    assert display.display_reply(
        body, turn_id="kbt_t1", question="thai sản").endswith(body)


def test_the_real_verifier_clears_a_meta_strip() -> None:
    """Against :func:`verify_answer` itself: the removal keeps the citation."""
    hits = [{"chunk_id": 11, "text": "Nhân viên nữ được nghỉ 6 tháng thai sản."}]
    raw = f"{LIVE_META_LEAD_INS[0]}\nNhân viên nữ được nghỉ 6 tháng thai sản. [c:11]"
    out = display.frame_strip(
        raw, adding_opener=False, verify=lambda text: verify_answer(text, hits))
    assert out.line == LIVE_META_LEAD_INS[0]
    assert out.result.ok and out.result.cited_ids == (11,)


def test_a_reworded_announcement_cannot_slip_past_the_gate() -> None:
    """The TD-0574 blind spot, as the gate sees it.

    Both lines are the same act in the same conversation (``g_multi_000245``) one
    reword apart; the phrase list counted the first and read 0 for the second, so
    the gate reported "clean" on a run that was not. Red when ``meta_lead_in``
    goes back to matching contiguous phrases.
    """
    caught = LIVE_META_LEAD_INS[5]        # baseline turn 3, phrase list: meta
    escaped = LIVE_META_LEAD_INS[1]       # t0 turn 3, phrase list: generic
    for line in (caught, escaped):
        row = dlg.score_conversation(
            "c", [dlg.DialogTurn(index=0, question="định mức công đoàn?",
                                 reply=f"{line}\n\n- Thăm hỏi: 500.000 đồng.",
                                 answered=True, tier="T2")],
            voice=dlg.default_voice())
        assert row["lead_in_meta"] == 1 and row["artefact_labels"] >= 1, line
        assert dlg.aggregate([row], voice=dlg.default_voice())["gate"]["pass"] \
            is False


@pytest.mark.parametrize("line", [
    "Dạ, Tím xin trả lời anh chị ạ:",                       # xin tra loi
    "Tím xin phép trả lời anh chị như sau:",                 # xin phep tra loi
    "Tím trả lời anh chị như sau:",                          # tra loi anh chi
    "Dạ, em xin giải đáp cho anh chị ạ:",                    # xin giai dap
    "Dạ, Tím xin giải đáp thắc mắc của anh chị như sau:",    # giai dap nhu sau
    "Tím xin gửi anh chị nội dung như sau:",                 # noi dung nhu sau
    "Tím xin gửi anh chị thông tin như sau:",                # thong tin nhu sau
    "Câu trả lời là:",                                       # cau tra loi la
    "Câu trả lời như sau:",                                  # cau tra loi nhu sau
])
def test_no_shape_the_old_phrase_list_caught_is_lost(line: str) -> None:
    """Recall floor. Each line is one of the ten phrases ``LEAD_IN_MARKERS`` held
    before this rule replaced it, written as the line it would appear in — the
    structural rule must still cover every one of them."""
    assert display.meta_lead_in(line) is True


@pytest.mark.parametrize("line", [
    "Một năm có 12 ngày phép:",                      # states a figure
    "Phép năm là 12 ngày",                           # no colon
])
def test_a_content_line_is_never_a_frame(line: str) -> None:
    body = f"{line}\n\nNội dung. [c:1]"
    assert display.frame_strip(body, adding_opener=True, verify=_ok).line == ""


def test_display_reply_does_not_stack_two_openers() -> None:
    """The end-to-end shape of the defect, measured by the gate that counts it.

    The model echoed one of Tím's lines and this thread is getting an opener, so
    the shipped reply must carry exactly ONE curated frame line at its head —
    whichever line the frame policy picked — and no second one behind it.
    """
    body = f"{OPENER}\n\nPhép năm là 12 ngày."
    reply = display.display_reply(body, turn_id="kbt_r10", question="phép năm")
    head = display.blocks(reply)
    assert sum(1 for block in head
               if block in persona.PERSONA_FRAME_LINES
               and block not in persona.FAQ_CLOSERS) == 1
    row = dlg.score_conversation(
        "c", [dlg.DialogTurn(index=0, question="phép năm", reply=reply,
                             answered=True)],
        voice=dlg.default_voice())
    assert row["frame_curated"] == 1 and row["frame_heuristic"] == 0
    # Red when the stage is removed: the raw body keeps both openers.
    unstripped = persona.faq_reply(body, turn_id="kbt_r10", question="phép năm")
    assert sum(1 for block in display.blocks(unstripped)
               if block in persona.PERSONA_FRAME_LINES
               and block not in persona.FAQ_CLOSERS) == 2


# ── frames_used: only where CODE can put a frame ─────────────────────────────


def test_a_quoted_opener_inside_a_body_is_not_a_used_frame() -> None:
    """Red before R-10: the whole reply was scanned, so a thread whose body
    QUOTED one of Tím's lines could never greet again."""
    quoting = f"Phép năm là 12 ngày.\n\nVăn bản ghi: {OPENER}\n\nAnh chị xem nha."
    assert persona.frames_used([quoting]) == frozenset()
    assert display.frame_lines_in(quoting) == set()


def test_an_opener_or_closer_in_its_own_position_still_counts() -> None:
    assert persona.frames_used([f"{OPENER}\n\nNội dung."]) == {OPENER}
    assert persona.frames_used([f"Nội dung.\n\n{CLOSER}"]) == {CLOSER}
    assert persona.frames_used([f"{OPENER}\n\nNội dung.\n\n{CLOSER}"]) == \
        {OPENER, CLOSER}


def test_the_frame_policy_still_greets_a_thread_that_only_quoted_one() -> None:
    quoting = [f"Phép năm là 12 ngày.\n\nVăn bản ghi: {OPENER}"]
    assert persona.frame_for("kbt_quote", prior_replies=quoting)[0] != ""


# ── the audit: no stacked label, no clause said twice ────────────────────────


@pytest.mark.parametrize("quote,want", [
    ("Lưu ý: người thử việc không được hưởng.",
     "Lưu ý thêm: người thử việc không được hưởng. [c:8]"),
    ("- Người thử việc không được hưởng.",
     "Lưu ý thêm: Người thử việc không được hưởng. [c:8]"),
    ("1. Người thử việc không được hưởng.",
     "Lưu ý thêm: Người thử việc không được hưởng. [c:8]"),
])
def test_the_lead_in_never_stacks_on_the_passages_own_label(
        quote: str, want: str) -> None:
    assert audit.appended_block([(8, quote)]) == want
    assert "Lưu ý thêm: Lưu ý" not in audit.appended_block([(8, quote)])


def test_a_label_only_quote_keeps_its_text() -> None:
    """Only the LABEL goes; a quote that is nothing else is left alone."""
    assert audit.unlabelled("Lưu ý:") == "Lưu ý:"


def _payload(*quotes: tuple[int, str]) -> dict[str, object]:
    return {"missing": [{"source_id": sid, "quote": q} for sid, q in quotes]}


CLAUSE = "Nhân viên thử việc không được hưởng phụ cấp này."
PASSAGE = [{"chunk_id": 8, "text": f"Mức là 500.000 đồng. {CLAUSE} Áp dụng từ 2026."}]


def test_a_quote_the_answer_already_states_is_dropped() -> None:
    body = f"Mức phụ cấp là 500.000 đồng. {CLAUSE}"
    assert audit.accepted_quotes(_payload((8, CLAUSE)), PASSAGE, body=body) == []
    # …and the same quote IS accepted for an answer that never said it.
    assert audit.accepted_quotes(
        _payload((8, CLAUSE)), PASSAGE,
        body="Mức phụ cấp là 500.000 đồng.") == [(8, CLAUSE)]


def test_a_near_duplicate_is_dropped_too() -> None:
    """The paraphrase case: the composer re-punctuated the clause it copied.

    Measured 2026-10-19 on these strings (``kb_display._similarity`` over folded
    4-char shingles), which is what :data:`kb_display.DUPLICATE_TAU` = 0.85 sits
    between: identical 1.0 · same clause without its full stop 0.977 · ONE word
    swapped 0.848 (just under the bar) · the OPPOSITE condition from the same
    section, same vocabulary 0.527 · a different clause 0.0. Not calibrated on the
    real corpus (TD-0521): rejected answer text is not persisted, so there is no
    population of true duplicates to score against yet.
    """
    body = f"Mức là 500.000 đồng. {CLAUSE.rstrip('.')} "
    assert display.already_said(CLAUSE, body)
    assert audit.accepted_quotes(_payload((8, CLAUSE)), PASSAGE, body=body) == []


def test_a_clause_that_says_the_opposite_is_not_a_duplicate() -> None:
    """The discrimination the bar has to keep: same words, other condition."""
    body = "Mức là 500.000 đồng. Nhân viên chính thức được hưởng phụ cấp này."
    assert not display.already_said(CLAUSE, body)
    assert audit.accepted_quotes(
        _payload((8, CLAUSE)), PASSAGE, body=body) == [(8, CLAUSE)]


def test_a_different_clause_from_the_same_section_survives() -> None:
    other = "Áp dụng từ 2026."
    body = f"Mức phụ cấp là 500.000 đồng. {CLAUSE}"
    assert not display.already_said(other, body)


def test_duplicate_rejected_is_a_metric_of_its_own() -> None:
    """A clause said twice and an INVENTED clause are different signals."""
    assert audit.RESULT_DUPLICATE_REJECTED in audit.RESULTS
    assert audit.RESULT_DUPLICATE_REJECTED != audit.RESULT_QUOTE_REJECTED


# ── one definition of "what an opener looks like" (§6.4) ─────────────────────


def test_the_dialog_gate_reads_the_production_frame_rule() -> None:
    """Two copies of the rule and the gate stops measuring the fix."""
    assert rules.frame_kind is display.frame_kind
    assert dlg.frame_kind is display.frame_kind
    assert rules.paragraphs is display.blocks
    assert rules.MAX_FRAME_WORDS == display.MAX_FRAME_WORDS
