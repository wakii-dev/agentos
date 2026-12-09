"""#2822 — a refusal / ask-back never echoes personal data from the question.

Reproduced on ci-agentos 2026-12-08 with INVENTED names: "Anh Trần Thị Mơ nghỉ ốm
dài ngày thì có được hưởng lương không?" was refused with "… chưa thấy chỗ nào nói
rõ về trần Thị Mơ nghỉ ốm dài ngày 🥲" — the topic phrase was cut from the
UN-redacted ``search_question`` and its head lower-cased mid-sentence.

The rule pinned here: every user-text echo in a frame reads the question through the
turn's ONE redactor (``KbTurn.redacted_search_question``); a redaction sentinel is a
phrase boundary in :func:`kb_clarify.topic_phrase`; a capital typed mid-sentence is
kept. All names below are invented (synthetic fixtures).
"""
from __future__ import annotations

import time

import pytest

from services.runtime.ai import kb_answer_frames as frames
from services.runtime.ai import kb_clarify as clarify
from services.runtime.ai import kb_persona
from services.runtime.ai import kb_persona_copy as copy
from services.runtime.ai.chat_turn_redaction import TurnRedaction
from services.runtime.ai.gateway import capture_spec_policy

#: (question, invented name, topic the refusal must still name)
NAMED = [
    ("Anh Trần Thị Mơ nghỉ ốm dài ngày thì có được hưởng lương không?",
     "Trần Thị Mơ", "nghỉ ốm dài ngày"),
    ("Chị Lê Hoàng Yến đi công tác nước ngoài được phụ cấp ngoại tệ bao nhiêu?",
     "Lê Hoàng Yến", "đi công tác nước ngoài"),
    ("Anh Phạm Quốc Bảo nghỉ hưu sớm có được trợ cấp thôi việc không?",
     "Phạm Quốc Bảo", "trợ cấp thôi việc"),
]


def _turn(question: str, **extra) -> frames.KbTurn:
    """A real :class:`KbTurn` (the property under test lives on it) with the
    production redaction policy; no DB — ``emit_done`` is captured below."""
    return frames.KbTurn(
        conn=None, tenant_id="", user_sub="nv.2822", conversation_id="c-2822",
        question=question, clean_question=question, groups=[], roles=[],
        turn_id="t-2822", locale="vi", red=TurnRedaction(capture_spec_policy(), ""),
        started=time.perf_counter(), **extra,
    )


@pytest.fixture()
def sent(monkeypatch):
    out: list[dict] = []
    monkeypatch.setattr(frames, "emit_done", lambda t, **kw: out.append(kw) or kw)
    monkeypatch.setattr(frames, "_ask_back_spent", lambda t: False)
    return out


def _has(reply: str, name: str) -> bool:
    """Any of the name's syllables (case-folded — the bug lower-cased the head)."""
    low = reply.lower()
    return any(part.lower() in low for part in name.split())


@pytest.mark.parametrize("question,name,topic", NAMED)
def test_the_refusal_never_quotes_the_name(question, name, topic, sent):
    """RED WHEN REVERTED: ``refuse`` reading ``turn.search_question`` again quotes
    "trần Thị Mơ nghỉ ốm dài ngày"."""
    frames.refuse(_turn(question), tier="T2", verdict=frames.VERDICT_ABSTAINED,
                  body=copy.REFUSAL_NO_EVIDENCE, reason="kb_no_evidence",
                  log_backlog=False)
    reply = sent[0]["reply"]
    assert not _has(reply, name), reply
    assert "«" not in reply and "NAME_" not in reply
    assert f"về {topic} " in reply


@pytest.mark.parametrize("question,name,topic", NAMED)
def test_the_case_ask_back_never_quotes_the_name(question, name, topic, sent):
    """Same leak in the R-31 ask-back (``needs_clarify_frame``)."""
    frames.needs_clarify_frame(_turn(question), None, (), contact="")
    assert not _has(sent[0]["reply"], name)


def test_a_question_without_personal_data_still_names_its_topic(sent):
    frames.refuse(_turn("Nghỉ phép năm được mấy ngày?"), tier="T2",
                  verdict=frames.VERDICT_ABSTAINED, body=copy.REFUSAL_NO_EVIDENCE,
                  reason="kb_no_evidence", log_backlog=False)
    assert "về nghỉ phép năm " in sent[0]["reply"]


def test_a_redaction_sentinel_is_a_phrase_boundary_never_quoted():
    """RED WHEN REVERTED (sentinel branch of ``topic_phrase``): the sentinel word
    is either glued into the span or rejects it whole ⇒ ``""``."""
    assert clarify.topic_phrase("«NAME_1» nghỉ ốm dài ngày thì sao?") == "nghỉ ốm dài ngày"
    assert clarify.topic_phrase("Hồ sơ của «NAME_2», nghỉ ốm thì sao?") == "nghỉ ốm"


def test_a_capital_typed_mid_sentence_keeps_its_case():
    """RED WHEN REVERTED: the head is lower-cased only when the span opens the
    sentence ("Nghỉ phép năm" → "nghỉ phép năm"); mid-sentence it is a name."""
    assert clarify.topic_phrase("Nghỉ phép năm được mấy ngày?") == "nghỉ phép năm"
    assert clarify.topic_phrase("cho em hỏi Quy chế Lyra nghỉ phép thế nào?") \
        .startswith("Quy chế Lyra")


def test_the_slot_ask_back_never_quotes_a_name(sent):
    """#2817 slot ask-back: a span the redactor changes is not quoted ⇒ generic
    copy. RED WHEN REVERTED: the raw spans fill REWRITE_SLOT_ASK_TEMPLATE."""
    turn = _turn("còn anh Trần Văn Bính thì sao?", turn_state={"slot": {
        "decision": "ask", "subject": "anh Trần Văn Bính", "condition": "vợ sinh con"}})
    frames.rewrite_unclear_frame(turn)
    assert sent[0]["reply"] == copy.REWRITE_UNCLEAR_REPLY


def test_the_slot_ask_back_honours_a_mask_made_in_context(sent):
    """G8 Pass 11: a value the turn's map masked in context ("Bính", invented) is
    never quoted, even when the span alone would not be masked. RED WHEN REVERTED
    (``_echoable`` re-redacting the span in isolation only)."""
    turn = _turn("còn anh Bính thì sao?", turn_state={"slot": {
        "decision": "ask", "subject": "anh Bính", "condition": "vợ sinh con"}})
    turn.red.token_map.get_or_create("NAME", "Bính")  # as if masked in context
    frames.rewrite_unclear_frame(turn)
    assert sent[0]["reply"] == copy.REWRITE_UNCLEAR_REPLY


def test_the_slot_ask_back_still_quotes_spans_without_personal_data(sent):
    turn = _turn("còn nhân viên nữ thì sao?", turn_state={"slot": {
        "decision": "ask", "subject": "nhân viên nữ", "condition": "có vợ sinh con"}})
    frames.rewrite_unclear_frame(turn)
    assert sent[0]["reply"] == kb_persona.slot_ask_reply("nhân viên nữ", "có vợ sinh con")
