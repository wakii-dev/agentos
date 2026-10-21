"""Tests for the dialog-level golden checks (:mod:`.kb_golden_dialog`).

No model, no cluster, no network: every check is a pure function, so the fixture
is the text itself.

The central fixture :data:`REAL_REPLIES` is the **real** output of conversation
``kbc_5f1e98406ed6`` (B's hand-run chat, 2026-10-12), copied from
``kb_message`` — the seven replies the bot actually answered with. It is kept
verbatim on purpose: these checks exist *because* that transcript scored green,
so the regression guard has to be that transcript and not a stylised imitation.
It contains HR policy text and no personal data (names, ids, contacts and the
two guard-blocked turns are not part of it).

``test_real_conversation_is_flagged`` is therefore the red-when-removed test for
every group: delete any single check and one of its assertions fails.
"""
from __future__ import annotations

import json

import pytest

from services.runtime.ai import kb_display as display
from services.runtime.ai import kb_persona as persona
from services.runtime.ai import kb_tone
from services.runtime.ai.eval import kb_golden_dialog as dlg
from services.runtime.ai.eval import kb_golden_dialog_rules as rules
from services.runtime.ai.eval import kb_golden_report as report_mod
from services.runtime.ai.eval import kb_golden_score as scorer
from services.runtime.ai.eval.kb_golden_probes import (
    ANSWERED,
    INTENT_LABELS,
    PROBE_CONVERSATIONS,
    REAL_DIALOG_PROBE,
    VERDICTS,
)

# ── the real transcript (answered turns only, in order) ──────────────────────

#: ``(question, reply)`` for the 7 turns of ``kbc_5f1e98406ed6`` that answered.
#: The 8 non-answered turns (two guard blocks, three "no document" refusals, one
#: unsupported-action refusal, one verify_failed, one guard timeout) carry no
#: persona frame to compare and are excluded exactly as the scorer excludes them.
REAL_REPLIES: tuple[tuple[str, str], ...] = (
    ("Nghỉ phép năm được mấy ngày?",
     "Câu này Tím trả lời liền được:\n\n"
     "Một năm anh chị có 12 ngày phép. Cứ đủ 5 năm làm việc thì số ngày nghỉ "
     "phép năm được tăng thêm 1 ngày."),
    ("làm sao để xin nghỉ việc",
     "Tím hiểu là việc này quan trọng với anh chị. Văn bản ghi thế này:\n\n"
     "Nếu anh chị muốn xin nghỉ việc trong thời gian thử việc thì cần báo trước "
     "3 ngày đối với hợp đồng thử việc.\n\n"
     "Khi thực hiện các thủ tục nghỉ việc, anh chị cần lưu ý:\n"
     "- Cung cấp thông tin: Họ và tên NV, mã inside, lý do thôi việc, xin thôi "
     "hay cho thôi và thời gian bắt đầu nghỉ chính thức.\n"
     "- Lưu ý: Phải nhập thông tin trước hoặc ngay ngày NV nghỉ chính thức, "
     "không được phép nhập ngày trong quá khứ.\n"
     "- Để hoàn tất thủ tục nghỉ việc, cần đảm bảo không còn công nợ và đơn "
     "nghỉ việc đã được duyệt hoàn tất. ✨"),
    ("nhân viên chính thức thì làm sao xin nghỉ việc em",
     "Tím hiểu là việc này quan trọng với anh chị. Văn bản ghi thế này:\n\n"
     "Để xin nghỉ việc, anh chị có thể thực hiện theo các cách sau:\n\n"
     "- Tạo đơn thôi việc trên hệ thống SSC bằng cách chọn dịch vụ nhân sự -> "
     "Thôi việc -> Xin thôi việc.\n"
     "- Gửi Email hoặc đơn thôi việc về cho Nhân sự với hồ sơ gồm có: Đơn xin "
     "thôi việc và Biên bản bàn giao.\n\n"
     "Sau khi đơn được phê duyệt, QLCH/ASM/Trưởng bộ phận sẽ tiến hành cho anh "
     "chị thực hiện bàn giao công việc. ✨\n\n"
     "Anh chị cần Tím tra thêm mục nào không?"),
    ("ngày mấy nhận lương em?",
     "Tím thấy văn bản ghi rõ luôn:\n\n"
     "Tím xin trả lời anh chị về thời gian nhận lương ạ:\n\n"
     "- Nhân viên thôi việc sẽ nhận lương vào ngày 15 hoặc 25 của tháng kế "
     "tiếp.\n"
     "- Nếu tiền lương trùng vào Chủ nhật hay ngày Lễ, tiền lương sẽ được "
     "chuyển sang ngày hôm sau. ✨"),
    ("còn nhân viên bình thường thì nhận lương ngày nào em?",
     "Câu này Tím trả lời liền được:\n\n"
     "- Chế độ: Lương căn cứ đóng BHXH theo vùng làm việc (Thể hiện trên "
     "HĐLĐ)/24 * 7 ngày nếu sinh mổ hoặc * 5 ngày nếu sinh thường\n\n"
     "Có gì thắc mắc anh chị nói Tím biết nhé 😊"),
    ("đang hỏi ngày nhận lương, sao trả lời bảo hiểm em ?",
     "Tím tra được rồi nè:\n\n"
     "Công ty chi trả lương vào ngày 15 hàng tháng.\n\n"
     "Anh chị cần Tím tra thêm mục nào không?"),
    ("làm sao xin nghỉ phép",
     "Câu này Tím trả lời liền được:\n\n"
     "- TRẢ LỜI: Bạn có thể tạo đơn nghỉ phép theo nhu cầu trên hệ thống inside "
     "bằng cách truy cập vào đường dẫn: Nhân sự >> Nhân viên >> Tạo đơn nghỉ "
     "phép.\n\n"
     "Anh chị cần Tím tra thêm mục nào không?"),
)

#: A clean set: no frame on most answers, no repeat, no artefact, body in voice.
#: What the same seven turns should look like once G1–G3 are fixed.
CLEAN_REPLIES: tuple[tuple[str, str], ...] = (
    ("Nghỉ phép năm được mấy ngày?",
     "Câu này Tím trả lời liền được:\n\nMột năm anh chị có 12 ngày phép."),
    ("làm sao để xin nghỉ việc",
     "Anh chị báo trước 3 ngày nếu đang trong thời gian thử việc."),
    ("nhân viên chính thức thì làm sao xin nghỉ việc em",
     "Anh chị tạo đơn thôi việc trên hệ thống SSC, rồi gửi biên bản bàn giao "
     "cho Nhân sự."),
    ("ngày mấy nhận lương em?", "Công ty chi trả lương vào ngày 15 hàng tháng."),
    ("còn nhân viên bình thường thì nhận lương ngày nào em?",
     "Vẫn là ngày 15 hàng tháng nha."),
    ("đang hỏi ngày nhận lương, sao trả lời bảo hiểm em ?",
     "Tím nhầm, xin lỗi anh chị. Lương trả vào ngày 15 hàng tháng."),
    ("làm sao xin nghỉ phép",
     "Anh chị tạo đơn trên Inside: Nhân sự >> Nhân viên >> Tạo đơn nghỉ phép."),
)


def _turns(pairs, *, answered: bool = True, intent: str = "",
           expected_intent: tuple[str, ...] = ()) -> list[dlg.DialogTurn]:
    return [dlg.DialogTurn(index=i, question=q, reply=a, answered=answered,
                           intent=intent, expected_intent=expected_intent)
            for i, (q, a) in enumerate(pairs)]


#: The persona frame pool **as it was on 2026-10-12**, when the transcript above
#: was produced. Pinned here rather than read from the live module because the
#: persona is being fixed concurrently (G1/G2 removed the empathy opener that
#: this transcript used): a regression fixture whose expected numbers move when
#: someone edits a tuple elsewhere measures nothing. The live pool is covered by
#: :func:`test_voice_bridge_binds_to_the_live_persona` and
#: :func:`test_real_conversation_is_flagged_against_the_live_persona`.
TRANSCRIPT_FRAME_LINES: tuple[str, ...] = (
    "Cái này Tím có sẵn trong văn bản nha:",
    "Tím tra được rồi nè:",
    "Câu này Tím trả lời liền được:",
    "Tím thấy văn bản ghi rõ luôn:",
    "Tím biết chuyện này không dễ, để Tím tra kỹ giúp anh chị nha:",
    "Tím hiểu là việc này quan trọng với anh chị. Văn bản ghi thế này:",
    "Anh chị giữ sức nhé. Phần quy định thì Tím tra được đây:",
    "Còn gì chưa rõ anh chị hỏi Tím tiếp nha 💜",
    "Anh chị cần Tím tra thêm mục nào không?",
    "Có gì thắc mắc anh chị nói Tím biết nhé 😊",
)

TRANSCRIPT_SENSITIVE: tuple[str, ...] = (
    "Tím biết chuyện này không dễ, để Tím tra kỹ giúp anh chị nha:",
    "Tím hiểu là việc này quan trọng với anh chị. Văn bản ghi thế này:",
    "Anh chị giữ sức nhé. Phần quy định thì Tím tra được đây:",
)


@pytest.fixture
def transcript_voice() -> dlg.PersonaVoice:
    """The 2026-10-12 persona pool + the live (deterministic) tone lint."""
    return dlg.PersonaVoice(
        frame_lines=frozenset(TRANSCRIPT_FRAME_LINES),
        sensitive_openers=frozenset(TRANSCRIPT_SENSITIVE),
        lint=kb_tone.lint, is_hard=kb_tone.is_hard, issue_kind=kb_tone.issue_kind,
        available=True, reason="test: persona pool as of 2026-10-12")


@pytest.fixture
def voice() -> dlg.PersonaVoice:
    """The live persona + tone rules (whatever they are right now)."""
    return dlg.default_voice()


# ── the real transcript must be flagged (red when a check is removed) ────────


def test_voice_bridge_binds_to_the_live_persona(voice):
    assert voice.available and "kb_persona" in voice.reason
    assert voice.frame_lines == frozenset(persona.PERSONA_FRAME_LINES)
    assert voice.sensitive_openers <= voice.frame_lines


def test_real_conversation_is_flagged(transcript_voice):
    row = dlg.score_conversation("kbc_5f1e98406ed6", _turns(REAL_REPLIES),
                                 voice=transcript_voice)
    # (a) frame repetition — same opener 3×, same closer 3×, twice back-to-back.
    assert row["back_to_back_opener"] == 1, row["examples"]
    assert row["back_to_back_closer"] == 1, row["examples"]
    assert row["back_to_back"] == 2 > dlg.MAX_BACK_TO_BACK
    assert row["repeated_opener"] == 5 and row["repeated_opener_share"] > 0.7
    # (b) frame policy — a persona opener on every single answer, so this one
    # conversation greeted seven times. ``frame_rate`` is still reported (1.0) but
    # it is no longer the GATE: the gate counts conversations that greeted twice.
    assert row["answered_replies"] == 7
    assert row["frame_rate"] == 1.0
    assert row["multiple_openers"] == 1
    assert row["frame_curated"] == 7 and row["frame_heuristic"] == 0
    # (c) body voice + Q&A-sheet artefacts: "TRẢ LỜI:" label, "Bạn" inside the
    # body, and the second "Tím xin trả lời anh chị …:" lead-in.
    assert row["body_voice_hard"] == 1 and row["body_voice_kinds"] == [
        kb_tone.KIND_WRONG_PRONOUN]
    assert row["artefact_label_replies"] == 1
    assert row["lead_in_meta"] == 1
    assert row["artefact_labels"] == 2 > dlg.MAX_ARTEFACT_LABELS
    # (d) empathy opener on two procedure questions ("làm sao … xin nghỉ việc").
    assert row["sensitive_opener_replies"] == 2
    assert row["misplaced_empathy"] == 2
    flags = {ex["flag"] for ex in row["examples"]}
    assert dlg.FLAG_ARTEFACT_LABEL in flags and dlg.FLAG_LEAD_IN_META in flags
    assert dlg.FLAG_BACK_TO_BACK_OPENER in flags
    assert dlg.FLAG_MISPLACED_EMPATHY in flags


def test_real_conversation_is_flagged_against_the_live_persona(voice):
    """Whatever the persona pool is today, this transcript must not pass.

    An opener retired from the closed set falls to the heuristic leg instead of
    going unnoticed — that is the whole point of having two legs, so the split
    may move while the total may not.
    """
    row = dlg.score_conversation("kbc_5f1e98406ed6", _turns(REAL_REPLIES),
                                 voice=voice)
    assert row["frame_rate"] == 1.0
    assert row["frame_curated"] + row["frame_heuristic"] == 7
    assert row["back_to_back"] >= 1
    assert row["body_voice_hard"] == 1 and row["artefact_labels"] == 2
    assert dlg.aggregate([row], voice=voice)["gate"]["pass"] is False


def test_real_conversation_fails_the_gate(transcript_voice):
    row = dlg.score_conversation("c", _turns(REAL_REPLIES), voice=transcript_voice)
    agg = dlg.aggregate([row], voice=transcript_voice)
    assert agg["gate"]["pass"] is False
    # OQ-7 (T-18): the body-voice gate is the split metric. The transcript's
    # violations are real self-references, so moving the gate does NOT excuse them
    # — red when the split starts excusing a wrong address.
    assert {f["metric"] for f in agg["gate"]["failures"]} == {
        "conversations_with_multiple_openers", "repeated_opener_share",
        "back_to_back", "body_voice_hard_excl_third_person", "artefact_labels"}


# ── the gate measures the POLICY, not the corpus's turn length ──────────────


def test_greeting_once_passes_however_long_the_conversation(voice):
    """The bug this gate replaces: ``frame_rate ≤ 0.35`` failed by construction.

    One opener on the first answer and none afterwards is EXACTLY the approved
    policy ("greet once per conversation"), yet ``frame_rate`` here is 1/3 ≈ 0.33
    only by luck of the turn count — at 2 answers it would be 0.5 and the old gate
    went red on a perfectly compliant run (post-fix: 148 openers / 148
    conversations, ``frame_rate`` 0.439, gate red). Red when the gate goes back to
    ``frame_rate``.
    """
    opener = sorted(persona.FAQ_OPENERS)[0]
    pairs = [("mấy ngày phép?", f"{opener}\n\nMột năm anh chị có 12 ngày phép."),
             ("ngày mấy nhận lương?", "Công ty trả lương vào ngày 15 hàng tháng."),
             ("còn thưởng?", "Thưởng được chi vào ngày 25 tháng sau.")]
    row = dlg.score_conversation("once", _turns(pairs), voice=voice)
    agg = dlg.aggregate([row], voice=voice)
    assert row["frame_curated"] == 1 and row["multiple_openers"] == 0
    assert agg["conversations_with_multiple_openers"] == 0
    assert agg["gate"] == {"pass": True, "failures": []}

    # two answers only ⇒ frame_rate 0.5, still one greeting, still a pass
    short = dlg.score_conversation("once-short", _turns(pairs[:2]), voice=voice)
    short_agg = dlg.aggregate([short], voice=voice)
    assert short_agg["frame_rate"] == 0.5 > 0.35
    assert short_agg["gate"]["pass"] is True


def test_greeting_twice_in_one_conversation_fails(voice):
    """The defect the policy forbids: a second greeting inside the same chat."""
    first, second = sorted(persona.FAQ_OPENERS)[:2]
    pairs = [("mấy ngày phép?", f"{first}\n\nMột năm anh chị có 12 ngày phép."),
             ("ngày mấy nhận lương?", f"{second}\n\nLương trả vào ngày 15.")]
    row = dlg.score_conversation("twice", _turns(pairs), voice=voice)
    agg = dlg.aggregate([row], voice=voice)
    assert row["frame_curated"] == 2 and row["multiple_openers"] == 1
    assert agg["conversations_with_multiple_openers"] == 1
    assert [f["metric"] for f in agg["gate"]["failures"]] == [
        "conversations_with_multiple_openers"]


def test_the_same_opener_twice_also_fails_on_repetition(voice):
    """The other half of the policy: "never repeat a frame line" is gated too."""
    opener = sorted(persona.FAQ_OPENERS)[0]
    pairs = [("mấy ngày phép?", f"{opener}\n\nMột năm anh chị có 12 ngày phép."),
             ("thưởng khi nào?", "Thưởng chi vào ngày 25."),
             ("ngày mấy nhận lương?", f"{opener}\n\nLương trả vào ngày 15.")]
    agg = dlg.aggregate(
        [dlg.score_conversation("dup", _turns(pairs), voice=voice)], voice=voice)
    assert agg["repeated_opener_share"] > dlg.MAX_REPEATED_OPENER_SHARE
    assert {f["metric"] for f in agg["gate"]["failures"]} == {
        "conversations_with_multiple_openers", "repeated_opener_share"}


def test_frame_rate_is_reported_but_never_gated():
    """A number nobody agreed to a limit for must not colour or block anything."""
    assert "frame_rate" not in dlg.THRESHOLDS
    assert "conversations_with_multiple_openers" in dlg.THRESHOLDS
    assert "repeated_opener_share" in dlg.THRESHOLDS
    assert not hasattr(dlg, "MAX_FRAME_RATE")
    agg = dlg.aggregate([dlg.score_conversation(
        "c", _turns([("q", "Một năm có 12 ngày phép.")]))])
    assert "frame_rate" in agg          # still reported


# ── a meta lead-in is debris wherever it sits (no opener needed) ────────────

@pytest.mark.parametrize("reply", [
    # live reply g_multi_000537: no persona opener at all, 22 words ⇒ not even a
    # heuristic frame, so the old "only right after an opener" check saw nothing.
    "Dạ, Tím xin trả lời anh chị về các trường hợp không được áp dụng giảm giá máy "
    "tính xách tay ạ:\n\n- Máy đã qua sử dụng.",
    # live reply g_multi_000291: short enough to look like a heuristic frame, so
    # the frame leg used to consume it before the artefact scan ran.
    "Tím xin trả lời anh chị về thời gian thanh toán lương như sau:\n\n"
    "- Lương được trả vào ngày 15 hàng tháng.",
])
def test_a_meta_lead_in_without_an_opener_is_still_an_artefact(reply, voice):
    """Both shapes reported ``lead_in_meta = 0`` before; both are debris."""
    row = dlg.score_conversation("c", _turns([("ngày mấy nhận lương?", reply)]),
                                 voice=voice)
    assert row["lead_in_meta"] == 1, row
    assert row["artefact_labels"] >= 1
    assert dlg.aggregate([row], voice=voice)["gate"]["pass"] is False
    assert dlg.FLAG_LEAD_IN_META in {ex["flag"] for ex in row["examples"]}


def test_a_meta_lead_in_behind_a_curated_opener_is_still_caught(voice):
    """The case that already worked must keep working (REAL_REPLIES turn 4)."""
    opener = sorted(persona.FAQ_OPENERS)[0]
    reply = (f"{opener}\n\nTím xin trả lời anh chị về thời gian nhận lương ạ:\n\n"
             "- Lương trả vào ngày 15.")
    row = dlg.score_conversation("c", _turns([("q", reply)]), voice=voice)
    assert row["lead_in_meta"] == 1 and row["frame_curated"] == 1


def test_the_gate_reads_the_rule_the_display_stage_removes_with(voice):
    """§6.4: one vocabulary, two readers — and the reword that proved it matters.

    ``lead_in_kind`` held a list of contiguous phrases, so this line
    (``g_multi_000245#3`` of ``t0-s200-seed23``) read ``generic`` while its
    baseline sibling one modifier shorter read ``meta``: the gate scored 0 on a
    reply carrying the defect (TD-0574). It now classifies with what the display
    stage REMOVES such a line with (:func:`kb_display.meta_lead_in`).
    """
    escaped = ("Tím xin gửi anh chị thông tin về một số định mức Chế độ Công "
               "đoàn viên như sau ạ:")
    assert rules.meta_lead_in is display.meta_lead_in is dlg.meta_lead_in
    assert rules.lead_in_kind(escaped) == "meta"
    reply = f"{escaped}\n\n- Thăm hỏi: 500.000 đồng."
    row = dlg.score_conversation("c", _turns([("định mức công đoàn?", reply)]),
                                 voice=voice)
    assert row["lead_in_meta"] == 1 and row["artefact_labels"] >= 1
    assert dlg.aggregate([row], voice=voice)["gate"]["pass"] is False


# ── salutation artefact (what fix (1) removes from the FAQ bodies) ──────────


@pytest.mark.parametrize("body", [
    # the four live greeting shapes, as they reach the employee through T1
    "Chào Anh/Chị! - Trường hợp Anh/Chị tạo ngày phép trên app mRS thì được huỷ.",
    "Chào Anh/Chị, Hiện tại Công ty đang hỗ trợ chi phí học liên thông.",
    "Chào Anh/ Chị, Giờ công trên App RSA có hiển thị chi tiết.",
    "Chào Anh/Chị Mục tiêu tiếp theo của Anh/Chị là đạt level 2 chuyên môn.",
])
def test_a_body_opening_with_a_greeting_is_an_artefact(body, voice):
    """40 answered replies of the post-fix run open like this (``artefact`` 0)."""
    row = dlg.score_conversation("c", _turns([("q", body)]), voice=voice)
    assert row["salutation"] == 1, row
    assert row["artefact_labels"] >= 1
    assert dlg.aggregate([row], voice=voice)["gate"]["pass"] is False
    assert dlg.FLAG_SALUTATION in {ex["flag"] for ex in row["examples"]}


def test_a_greeting_behind_a_curated_opener_is_an_artefact_too(voice):
    opener = sorted(persona.FAQ_OPENERS)[0]
    reply = f"{opener}\n\nChào Anh/Chị! Ngày nghỉ phép năm là 12 ngày."
    row = dlg.score_conversation("c", _turns([("q", reply)]), voice=voice)
    assert row["salutation"] == 1 and row["frame_curated"] == 1


@pytest.mark.parametrize("body", [
    "Chào mừng ngày 8/3, công ty tặng mỗi CBNV nữ 1 phần quà.",
    "Chào mừng Anh/Chị đến với FPT Retail, Anh/Chị vui lòng đọc nội quy.",
    "Chào hỏi khách hàng là bước đầu tiên trong quy trình bán hàng.",
])
def test_a_greeting_shaped_fact_is_not_an_artefact(body, voice):
    """Shares the rule with the publish-time stripper, so it shares the guard."""
    row = dlg.score_conversation("c", _turns([("q", body)]), voice=voice)
    assert row["salutation"] == 0 and row["artefact_labels"] == 0


def test_the_salutation_rule_comes_from_the_publish_time_cleaner():
    """One definition of "greeting" (§6.4) — not a second regex in the eval."""
    from services.runtime.knowledge import faq_clean_rules as rules

    assert dlg.salutation_artefact("Chào Anh/Chị! Nghỉ 12 ngày.") is True
    assert rules.salutation_span("Chào Anh/Chị! Nghỉ 12 ngày.") > 0
    assert dlg.salutation_artefact("Chào mừng ngày 8/3.") is False
    assert rules.salutation_span("Chào mừng ngày 8/3.") == 0


def test_a_legitimate_list_lead_in_is_not_an_artefact(transcript_voice):
    """"… theo các cách sau:" is the answer, not debris: observed, not gated."""
    row = dlg.score_conversation("c", _turns(REAL_REPLIES[2:3]),
                                 voice=transcript_voice)
    assert row["artefact_labels"] == 0
    assert row["lead_in_generic"] == 1


def test_clean_conversation_passes(voice):
    row = dlg.score_conversation("clean", _turns(CLEAN_REPLIES), voice=voice)
    agg = dlg.aggregate([row], voice=voice)
    assert agg["gate"] == {"pass": True, "failures": []}
    assert row["frame_rate"] == pytest.approx(1 / 7, abs=1e-3)
    assert row["back_to_back"] == 0 and row["artefact_labels"] == 0
    assert row["body_voice_hard"] == 0 and row["misplaced_empathy"] == 0
    assert row["examples"] == []


# ── the individual rules ────────────────────────────────────────────────────


def test_a_brand_new_canned_opener_is_still_caught(voice):
    """The heuristic leg: a frame nobody added to the closed set yet."""
    reply = "Dạ anh chị ơi, em gửi anh chị nội dung sau:\n\nPhép năm là 12 ngày."
    row = dlg.score_conversation("c", _turns([("mấy ngày phép?", reply)]),
                                 voice=voice)
    assert row["frame_rate"] == 1.0
    assert row["frame_heuristic"] == 1 and row["frame_curated"] == 0


@pytest.mark.parametrize("line", [
    "Một năm có 12 ngày phép:",                       # states a figure
    "Nội dung chi tiết của quy định về việc nghỉ phép hằng năm cho nhân viên "
    "chính thức và nhân viên thử việc tại công ty như sau:",   # too long
    "Phép năm là 12 ngày",                            # no colon
])
def test_frame_heuristic_does_not_swallow_content(line, voice):
    assert dlg.frame_kind(line, frame_lines=voice.frame_lines,
                          has_body=True) == ""


def test_frame_needs_a_body_behind_it(voice):
    """A one-paragraph reply that happens to end with ':' is not a frame."""
    assert dlg.frame_kind("Em gửi anh chị nội dung sau:",
                          frame_lines=voice.frame_lines, has_body=False) == ""


def test_curated_frame_wins_even_without_a_body(voice):
    opener = sorted(persona.FAQ_OPENERS)[0]
    assert dlg.frame_kind(opener, frame_lines=voice.frame_lines,
                          has_body=False) == "curated"


@pytest.mark.parametrize("label", ["TRẢ LỜI:", "Trả lời:", "Câu trả lời:", "A:",
                                   "- TRẢ LỜI:", "Đáp án:"])
def test_every_sheet_label_shape_is_flagged(label, voice):
    reply = f"Tím tra được rồi nè:\n\n{label} Một năm có 12 ngày phép."
    row = dlg.score_conversation("c", _turns([("q", reply)]), voice=voice)
    assert row["artefact_labels"] >= 1, label


def test_a_label_inside_a_sentence_is_left_alone(voice):
    reply = ("Tím tra được rồi nè:\n\nAnh chị xem phần trả lời: trong 12 ngày "
             "phép thì 5 ngày được chuyển tiếp.")
    row = dlg.score_conversation("c", _turns([("q", reply)]), voice=voice)
    assert row["artefact_labels"] == 0


@pytest.mark.parametrize(("question", "procedural"), [
    ("làm sao để xin nghỉ việc", True),
    ("lam sao xin nghi phep", True),            # typed without diacritics
    ("thủ tục nghỉ thai sản thế nào", True),
    ("log nghỉ phép ở đâu em ?", True),
    ("chế độ nghỉ thai sản?", False),
    ("Nghỉ phép năm được mấy ngày?", False),
])
def test_procedural_hook(question, procedural):
    assert dlg.is_procedural(question) is procedural


def test_the_procedural_hook_is_injectable(voice):
    """No question list is hardcoded: the caller may supply its own classifier."""
    sensitive_opener = sorted(persona.FAQ_SENSITIVE_OPENERS)[0]
    reply = f"{sensitive_opener}\n\nAnh chị báo trước 3 ngày."
    turns = _turns([("chuyện riêng của em", reply)])
    assert dlg.score_conversation("c", turns, voice=voice)["misplaced_empathy"] == 0
    flagged = dlg.score_conversation("c", turns, voice=voice,
                                     procedural=lambda _q: True)
    assert flagged["misplaced_empathy"] == 1


def test_unanswered_replies_never_count(voice):
    """A refusal has no frame to compare; counting it would dilute every share."""
    refusals = [(q, persona.REFUSAL_NO_EVIDENCE) for q, _ in REAL_REPLIES]
    row = dlg.score_conversation("c", _turns(refusals, answered=False), voice=voice)
    assert row["answered_replies"] == 0
    assert row["frame_rate"] is None and row["back_to_back"] == 0
    assert dlg.aggregate([row], voice=voice)["gate"]["pass"] is True


def test_voice_unavailable_degrades_loudly_instead_of_passing(voice):
    """No persona/tone ⇒ heuristic frames only, no body lint, and it says so."""
    blind = dlg.PersonaVoice(reason="unavailable: ImportError")
    row = dlg.score_conversation("c", _turns(REAL_REPLIES), voice=blind)
    assert row["body_voice_hard"] == 0 and row["misplaced_empathy"] == 0
    assert row["frame_heuristic"] == 7 and row["frame_curated"] == 0
    assert dlg.aggregate([row], voice=blind)["voice_backend"].startswith(
        "unavailable")


def test_aggregate_weighs_turns_not_conversations(voice):
    """Shares come from the totals, so a 1-turn chat cannot outvote a 7-turn one."""
    bad = dlg.score_conversation("bad", _turns(REAL_REPLIES), voice=voice)
    clean_one = dlg.score_conversation(
        "ok", _turns([("q", "Một năm có 12 ngày phép.")]), voice=voice)
    agg = dlg.aggregate([bad, clean_one], voice=voice)
    assert agg["conversations"] == 2 and agg["answered_replies"] == 8
    assert agg["frame_rate"] == pytest.approx(7 / 8, abs=1e-4)
    assert agg["conversations_with_back_to_back"] == 1
    assert agg["body_voice_kinds"] == [kb_tone.KIND_WRONG_PRONOUN]


def test_aggregate_of_nothing_has_no_opinion(voice):
    agg = dlg.aggregate([], voice=voice)
    assert agg["conversations"] == 0 and agg["frame_rate"] is None
    assert agg["gate"]["pass"] is True


def test_worst_conversations_puts_artefacts_first(voice):
    rows = [
        dlg.score_conversation("repeat-only", _turns(REAL_REPLIES[1:3]), voice=voice),
        dlg.score_conversation("artefact", _turns(REAL_REPLIES[6:7]), voice=voice),
    ]
    assert [r["conversation_id"] for r in dlg.worst_conversations(rows)] == [
        "artefact", "repeat-only"]


def test_paragraph_split_tolerates_padding():
    assert dlg.paragraphs("  a \n\n\n  b  \n") == ["a", "b"]
    assert dlg.paragraphs("") == []


# ── wiring into the scorer ──────────────────────────────────────────────────


class _NoSimilarity(scorer.Similarity):
    def __init__(self):  # noqa: D107 - test double
        self.available = False
        self.reason = "test: disabled"
        self._provider = None


class _NoTone(scorer.Tone):
    def __init__(self):  # noqa: D107 - test double
        self.available = False
        self._mod = None


def _golden_and_results(pairs, *, verdict: str = ANSWERED, intent: str = "faq",
                        expect_intent=None):
    expect = {"verdict": verdict, "reference_answer": "", "key_facts": [],
              "must_not": [], "accept": []}
    if expect_intent is not None:
        expect["intent"] = expect_intent
    golden = [{"id": "c1", "kind": "real_dialog", "tenant": "fptshop",
               "category": "Nhân sự",
               "turns": [{"user": q, "expect": dict(expect)} for q, _ in pairs]}]
    results = [{"id": "c1", "turns": [
        {"index": i, "user": q, "done": {"verdict": verdict, "reply": a,
                                         "citations": [{"title": "Quy định"}],
                                         "tier": "T1_faq", "intent": intent},
         "error": None, "rewrite": None, "tool_calls": [], "stream_text": "",
         "latency_s": 1.0}
        for i, (q, a) in enumerate(pairs)]}]
    return golden, results


def test_score_run_emits_the_dialog_section(voice):
    golden, results = _golden_and_results(REAL_REPLIES)
    out = scorer.score_run(golden, results, similarity=_NoSimilarity(),
                           tone=_NoTone(), voice=voice)
    dialog = out["dialog"]
    assert dialog["conversations"] == 1 and dialog["answered_replies"] == 7
    assert dialog["frame_rate"] == 1.0 and dialog["back_to_back"] == 2
    # OQ-21 (B 2026-10-20): these replies are recorded at tier ``T1_faq``, i.e.
    # curated text served verbatim, so the one body voice finding ("TRẢ LỜI: Bạn
    # có thể …" — the workbook's own wording) is waived out of the gated count and
    # published as ``body_voice_curated``. RED if ``tier`` stops crossing the
    # score_run → dialog boundary, which is the whole mechanism.
    assert dialog["artefact_labels"] == 2 and dialog["body_voice_hard"] == 0
    assert dialog["body_voice_curated"] == 1
    assert dialog["gate"]["pass"] is False
    assert dialog["rows"][0]["conversation_id"] == "c1"
    assert dialog["rows"][0]["kind"] == "real_dialog"
    assert dialog["worst"][0]["conversation_id"] == "c1"
    # the seven per-turn checks are untouched
    assert out["turns_scored"] == 7
    assert out["overall"]["verdict_accuracy"] == 1.0
    assert out["overall"]["citation_present_on_answered"] == 1.0


def test_score_run_reads_expect_intent(voice):
    golden, results = _golden_and_results(
        REAL_REPLIES[:1], intent="action:leave_request",
        expect_intent=["faq", "policy_question"])
    out = scorer.score_run(golden, results, similarity=_NoSimilarity(),
                           tone=_NoTone(), voice=voice)
    assert out["dialog"]["intent_checked"] == 1
    assert out["dialog"]["intent_mismatch"] == 1
    golden, results = _golden_and_results(REAL_REPLIES[:1], intent="faq",
                                          expect_intent="faq")  # single label
    out = scorer.score_run(golden, results, similarity=_NoSimilarity(),
                           tone=_NoTone(), voice=voice)
    assert out["dialog"]["intent_checked"] == 1
    assert out["dialog"]["intent_mismatch"] == 0


def test_score_run_without_expect_intent_checks_nothing(voice):
    golden, results = _golden_and_results(REAL_REPLIES[:2], intent="")
    out = scorer.score_run(golden, results, similarity=_NoSimilarity(),
                           tone=_NoTone(), voice=voice)
    assert out["dialog"]["intent_checked"] == 0
    assert out["dialog"]["intent_mismatch"] == 0


def _write_run(tmp_path, pairs):
    golden, results = _golden_and_results(pairs)
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    golden_path = tmp_path / "golden.jsonl"
    golden_path.write_text(
        "\n".join(json.dumps(c, ensure_ascii=False) for c in golden),
        encoding="utf-8")
    (run_dir / "results.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in results),
        encoding="utf-8")
    return golden_path, run_dir


def test_dialog_gate_is_opt_in(tmp_path, capsys):
    """Default stays report-only so existing CI gates keep their meaning."""
    golden_path, run_dir = _write_run(tmp_path, REAL_REPLIES)
    argv = ["--golden", str(golden_path), "--run", str(run_dir), "--no-similarity"]
    assert scorer.main(argv) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["dialog"]["frame_rate"] == 1.0
    assert printed["dialog"]["gate"]["pass"] is False
    assert "rows" not in printed["dialog"]          # summary stays readable
    assert scorer.main([*argv, "--dialog-gate"]) == 1
    assert "[dialog-gate FAIL]" in capsys.readouterr().err
    saved = json.loads((run_dir / "scores.json").read_text(encoding="utf-8"))
    assert saved["dialog"]["rows"][0]["back_to_back"] == 2


def test_dialog_gate_passes_on_clean_replies(tmp_path):
    golden_path, run_dir = _write_run(tmp_path, CLEAN_REPLIES)
    assert scorer.main(["--golden", str(golden_path), "--run", str(run_dir),
                        "--no-similarity", "--dialog-gate"]) == 0


# ── report ──────────────────────────────────────────────────────────────────


def test_report_renders_the_dialog_section(voice):
    golden, results = _golden_and_results(REAL_REPLIES)
    report = scorer.score_run(golden, results, similarity=_NoSimilarity(),
                              tone=_NoTone(), voice=voice)
    html = report_mod.render(report, title="t", run_meta={})
    assert "Chất lượng hội thoại" in html
    assert "CHƯA ĐẠT" in html and "ngưỡng ≤" in html
    assert dlg.FLAG_ARTEFACT_LABEL in html          # evidence, not just counts
    assert "<script" not in html.lower()


def test_report_tolerates_a_run_scored_before_the_dialog_section():
    html = report_mod.render({"overall": {}, "excl_qa_sheet": {}}, title="t",
                             run_meta={})
    assert "chấm lại để có số" in html


def test_every_gated_dialog_metric_has_a_kpi_card():
    """TD-0335: a gate the report cannot show is a gate nobody reads.

    ``conversations_with_multiple_openers`` was thresholded in
    :data:`kb_golden_dialog.THRESHOLDS` but absent from :data:`DIALOG_KPIS`, so a
    "greet once per conversation" failure surfaced only as gate text with no
    number to read it off. This keeps the two lists in lockstep: add a threshold,
    get a card. Red when either entry is removed.
    """
    shown = {key for key, _label, _kind in report_mod.DIALOG_KPIS}
    assert set(dlg.THRESHOLDS) <= shown, set(dlg.THRESHOLDS) - shown
    assert "conversations_with_multiple_openers" in shown
    # The salutation artefact sub-class is reported too (not gated on its own —
    # it rolls up into the gated ``artefact_labels`` head-debris total).
    assert "salutation" in shown
    assert "salutation" not in dlg.THRESHOLDS


def test_dialog_columns_use_the_per_conversation_keys():
    """The chips render ONE conversation, so the 0/1 key is the right one.

    ``conversations_with_multiple_openers`` only exists on the aggregate; putting
    it in the per-conversation column list would render an empty cell for every
    row, which is how a "metric is shown" claim becomes false.
    """
    cols = {key for key, _label, _kind in report_mod._DIALOG_COLS}
    assert "multiple_openers" in cols and "salutation" in cols
    assert "conversations_with_multiple_openers" not in cols
    row = dlg.score_conversation("td0335", _turns(REAL_REPLIES),
                                 voice=dlg.PersonaVoice())
    for key in cols:
        assert key in row, key


def test_report_shows_the_multiple_opener_and_salutation_numbers(voice):
    """End-to-end: the two TD-0335 metrics reach the rendered HTML as cards."""
    golden, results = _golden_and_results(REAL_REPLIES)
    report = scorer.score_run(golden, results, similarity=_NoSimilarity(),
                              tone=_NoTone(), voice=voice)
    html = report_mod.render(report, title="t", run_meta={})
    assert "Hội thoại mở &gt;1 lần" in html or "Hội thoại mở >1 lần" in html
    assert "Chào hỏi rác" in html
    assert "<script" not in html.lower()


def test_compare_shows_the_new_dialog_metrics(voice):
    """``--compare`` walks :data:`DIALOG_KPIS`, so the new rows come for free."""
    bad_golden, bad_results = _golden_and_results(REAL_REPLIES)
    good_golden, good_results = _golden_and_results(CLEAN_REPLIES)
    before = scorer.score_run(bad_golden, bad_results, similarity=_NoSimilarity(),
                              tone=_NoTone(), voice=voice)
    after = scorer.score_run(good_golden, good_results, similarity=_NoSimilarity(),
                             tone=_NoTone(), voice=voice)
    html = report_mod.render_compare(before, after, name_a="A", name_b="B")
    assert "Chào hỏi rác" in html
    assert "Hội thoại mở &gt;1 lần" in html or "Hội thoại mở >1 lần" in html


def test_compare_shows_dialog_deltas(voice):
    bad_golden, bad_results = _golden_and_results(REAL_REPLIES)
    good_golden, good_results = _golden_and_results(CLEAN_REPLIES)
    before = scorer.score_run(bad_golden, bad_results, similarity=_NoSimilarity(),
                              tone=_NoTone(), voice=voice)
    after = scorer.score_run(good_golden, good_results, similarity=_NoSimilarity(),
                             tone=_NoTone(), voice=voice)
    html = report_mod.render_compare(before, after, name_a="A", name_b="B")
    assert "Chất lượng hội thoại" in html
    assert "good-t" in html          # fewer defects is coloured as an improvement
    assert "-2" in html or "−2" in html


# ── the probe conversation ──────────────────────────────────────────────────


def test_real_dialog_probe_is_well_formed():
    probe = REAL_DIALOG_PROBE
    assert probe["id"] == "p_real_dialog_2026_10_12"
    assert PROBE_CONVERSATIONS[probe["id"]] is probe
    assert len(probe["turns"]) == 12
    assert probe["user"] and probe["tenant"] == "fptshop"
    for turn in probe["turns"]:
        expect = turn["expect"]
        assert turn["user"].strip()
        assert expect["verdict"] in VERDICTS
        assert all(v in VERDICTS for v in expect["accept"])
        assert expect["verdict"] not in expect["accept"]
        assert all(label in INTENT_LABELS for label in expect["intent"])
        assert isinstance(expect["key_facts"], list)


def test_real_dialog_probe_keeps_the_verified_kb_facts():
    """Only facts checked against the published KB on 2026-10-12 are asserted."""
    facts = {fact for turn in REAL_DIALOG_PROBE["turns"]
             for fact in turn["expect"]["key_facts"]}
    assert facts == {"12 ngày", "ngày 15",
                     "Nhân sự >> Nhân viên >> Tạo đơn nghỉ phép"}


def test_real_dialog_probe_pins_the_intent_bugs():
    by_question = {t["user"]: t["expect"] for t in REAL_DIALOG_PROBE["turns"]}
    joke = by_question["kể anh 1 câu chuyện cười được không, nay làm việc áp lực quá"]
    assert joke["intent"] == ["smalltalk"]
    assert "out_of_scope" in by_question["hoàng sa là của nước nào em"]["intent"]
    log_leave = by_question["log nghỉ phép ở đâu em ?"]
    assert log_leave["intent"] == ["faq", "policy_question"]   # not an action
    assert log_leave["verdict"] == ANSWERED


def test_real_dialog_probe_runs_through_the_scorer(voice):
    """The probe + the real replies ⇒ the dialog gate fails, as it must."""
    pairs = [(t["user"], reply) for t, (_q, reply)
             in zip(REAL_DIALOG_PROBE["turns"], REAL_REPLIES)]
    golden = [{**REAL_DIALOG_PROBE, "id": "c1",
               "turns": REAL_DIALOG_PROBE["turns"][:len(pairs)]}]
    results = [{"id": "c1", "turns": [
        {"index": i, "user": q,
         "done": {"verdict": ANSWERED, "reply": a, "citations": [{"title": "x"}],
                  "tier": "T1_faq", "intent": "faq"},
         "error": None, "rewrite": None, "tool_calls": [], "stream_text": "",
         "latency_s": 1.0} for i, (q, a) in enumerate(pairs)]}]
    out = scorer.score_run(golden, results, similarity=_NoSimilarity(),
                           tone=_NoTone(), voice=voice)
    assert out["turns_scored"] == len(pairs)
    assert out["dialog"]["gate"]["pass"] is False
