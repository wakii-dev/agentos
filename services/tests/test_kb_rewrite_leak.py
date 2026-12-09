"""#2876 (class #2846 "lẫn câu trả lời") — a follow-up rewrite must take its referent
from what the EMPLOYEE asked, not from the assistant's reply (spec
``kb-faq-generation-coverage``, Autonomous Decisions #2876).

Reproduced on ci-agentos (golden chain ``mt_followup_dossier_02`` through the BFF
ingress, run ``multiturn-final-c``; synthetic ``[GOLDEN MT]`` documents):

    t0 "Nhân viên nam có vợ sinh con được nghỉ mấy ngày?"          answered
    t1 "thủ tục hồ sơ gồm những gì?"
       → "Anh chị xem thông tin về hồ sơ tại văn bản GMT-HS-01."   answered
    t2 "hạn nộp là khi nào?"
       rewrite "Hạn nộp hồ sơ theo văn bản GMT-HS-01 là khi nào?"   abstained

``validate_rewrite`` returned ``()``. The model is the ``kb_rewrite._complete`` seam and the
rewrite cache is off by TTL — no DB / network.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from services.runtime import redis_keys as rk
from services.runtime.ai import kb_conversation_state as cs
from services.runtime.ai import kb_rewrite as rw
from services.runtime.ai import kb_rewrite_cache as rwcache
from services.runtime.ai import kb_rewrite_leak as leak

T0 = "Nhân viên nam có vợ sinh con được nghỉ mấy ngày?"
A0 = ("- Vợ sinh thường, nhân viên nam được nghỉ 6 ngày làm việc hưởng nguyên lương.\n"
      "- Vợ sinh phẫu thuật, nhân viên nam được nghỉ 9 ngày làm việc hưởng nguyên lương.")
T1 = "thủ tục hồ sơ gồm những gì?"
A1 = ("Anh chị xem thông tin về hồ sơ tại văn bản GMT-HS-01. ✨  Còn gì chưa rõ anh chị "
      "hỏi Tím tiếp nha 💜")
T2 = "hạn nộp là khi nào?"
#: Measured on ci (verbatim, run multiturn-final-c).
LEAKED = "Hạn nộp hồ sơ theo văn bản GMT-HS-01 là khi nào?"
#: The same turn's correct rewrite (run multiturn-1209, answered "10 ngày làm việc").
CORRECT = "Hạn nộp hồ sơ nghỉ khi vợ sinh con là khi nào?"
HISTORY = [{"role": "user", "content": T0}, {"role": "assistant", "content": A0},
           {"role": "user", "content": T1}, {"role": "assistant", "content": A1}]


def _state(asked: str = T1, standalone: str = "") -> cs.ConversationState:
    return cs.ConversationState(document_ids=frozenset({409}), asked_question=asked,
                                standalone_question=standalone)


def _leak(candidate, *, question=T2, history=HISTORY, state=None):
    return leak.answer_leak(candidate, question=question, history=history,
                            state=state or _state())


def _rewrite(candidate, monkeypatch, *, question=T2, history=HISTORY, state=None):
    monkeypatch.setattr(rw, "_complete", lambda **_: candidate)
    monkeypatch.setattr(rwcache, "ttl", lambda: 0)
    return rw.rewrite_question(
        question=question, history=history, scopes=[], tenant_id="fptshop",
        conversation_id="kbc_2876", turn_id="kbt_2876", state=state or _state())


# ── 1 · the reproduced chain — RED WHEN REVERTED ─────────────────────────────

def test_a_referent_taken_from_the_answer_discards_the_rewrite(monkeypatch):
    """The document code only the ANSWER said replaced the thread's subject ⇒ the
    hypothesis is discarded and the question is searched as typed (no ask-back)."""
    assert _leak(LEAKED) is True
    out = _rewrite(LEAKED, monkeypatch)
    assert out.outcome == rw.OUTCOME_LEAK_REJECTED
    assert out.question == T2 and out.standalone_question == ""
    assert out.detail == (rw.REASON_ANSWER_LEAK,)
    assert not out.needs_clarify  # #2846: never an ask-back


def test_validate_rewrite_names_the_reason():
    reasons = rw.validate_rewrite(
        LEAKED, question=T2, history_text="\n".join(r["content"] for r in HISTORY),
        scopes=[], prior_user_turns=[T0, T1], state=_state(), history=HISTORY)
    assert reasons == (rw.REASON_ANSWER_LEAK,)


def test_the_answers_sentence_pasted_into_the_question_is_a_leak():
    """Rule 2 (no number involved): most topic words of the candidate only the
    assistant said — the answer's own sentence became the question."""
    history = [{"role": "user", "content": T1},
               {"role": "assistant", "content": "Hồ sơ gồm: đơn đề nghị theo mẫu và bản sao "
                                                "giấy chứng sinh của con."}]
    pasted = "Đơn đề nghị theo mẫu và bản sao giấy chứng sinh của con nộp ở đâu?"
    assert _leak(pasted, question="nộp ở đâu?", history=history) is True


# ── 2 · what the rule must NOT touch ─────────────────────────────────────────

def test_the_correct_rewrite_of_the_same_turn_is_kept(monkeypatch):
    assert _leak(CORRECT) is False
    out = _rewrite(CORRECT, monkeypatch)
    assert out.outcome == rw.OUTCOME_APPLIED and out.question == CORRECT


def test_the_employees_own_earlier_words_are_not_a_leak():
    """Carrying the subject the EMPLOYEE typed earlier is how a follow-up is resolved."""
    history = [{"role": "user", "content": "Phụ cấp lưu trú của trưởng nhóm khi đi công tác "
                                           "là bao nhiêu?"},
               {"role": "assistant", "content": "Phụ cấp lưu trú của trưởng nhóm khi đi công "
                                                "tác là 310.000 đồng/ngày."}]
    candidate = ("Phụ cấp lưu trú của trưởng nhóm khi đi công tác thì đi về phải quyết toán "
                 "trong bao lâu?")
    assert _leak(candidate, question="đi về thì phải quyết toán trong bao lâu?",
                 history=history, state=_state(asked=history[0]["content"])) is False


def test_pointing_at_the_answers_value_may_name_it():
    """"mức đó" points at the one value the answer gave — naming it is what the referent
    rule (:func:`kb_rewrite_slots.referent_unresolved`) requires, so the number rule
    stands down when the follow-up points back."""
    history = [{"role": "user", "content": "Công ty hỗ trợ nhân viên nam bao nhiêu khi vợ sinh?"},
               {"role": "assistant", "content": "Công ty hỗ trợ 800.000 đồng cho mỗi lần vợ sinh."}]
    candidate = "Mức hỗ trợ 800.000 đồng khi vợ sinh có áp dụng cho nhân viên thử việc không?"
    question = "mức đó có áp dụng cho nhân viên thử việc không?"
    assert leak.points_back(question) is True
    assert _leak(candidate, question=question, history=history,
                 state=_state(asked=history[0]["content"])) is False


#: An answer that LISTS what a case covers (review of !1259).
LISTING = [{"role": "user", "content": "Đi công tác được những khoản nào?"},
           {"role": "assistant", "content": "Khi đi công tác, nhân viên được phụ cấp lưu trú, "
                                            "tiền phòng nghỉ và vé đi lại."}]


@pytest.mark.parametrize("question", ["trường hợp đó thì tính thế nào?", "cái đó thì sao?"])
def test_a_follow_up_pointing_at_the_answer_may_name_it_with_its_words(question):
    """RED WHEN REVERTED (``points_back`` guarding only rule 1): the employee pointed at
    the answer, so its words ARE the referent; discarding would search "cái đó thì sao?"."""
    candidate = "Phụ cấp lưu trú của nhân viên được tính thế nào?"
    assert _leak(candidate, question=question, history=LISTING,
                 state=_state(asked=LISTING[0]["content"])) is False


def test_an_elliptical_follow_up_resolved_with_one_answer_term_is_kept():
    """No demonstrative, the referent comes from the answer — ONE term of it next to the
    employee's own words ("giờ mở cửa") is a resolution, not a leak (half, not more).
    RED WHEN REVERTED to a per-syllable count (3 answer syllables of 5 topic words)."""
    history = [{"role": "user", "content": "Quên thẻ nhân viên thì làm sao?"},
               {"role": "assistant", "content": "Anh chị liên hệ phòng Hành chính tầng 3."}]
    assert _leak("Phòng Hành chính mấy giờ mở cửa?", question="mấy giờ mở cửa?",
                 history=history, state=_state(asked=history[0]["content"])) is False


def test_terms_are_counted_per_term_not_per_syllable():
    """A two-syllable term of the answer ("Hành chính") weighs one term, like the
    employee's one term ("mở cửa")."""
    employee = {"mo", "cua"}
    answered = {"phong", "hanh", "chinh", "tang"}
    assert leak._terms("Phòng Hành chính mở cửa", employee, answered) == ["answer", "employee"]


def test_a_number_nobody_said_is_the_invented_number_rule_not_this_one():
    assert _leak("Hạn nộp hồ sơ mẫu HS-07 là khi nào?") is False


def test_a_number_the_employee_typed_is_theirs():
    history = [{"role": "user", "content": "Mẫu HS-01 dùng cho chế độ nào?"},
               {"role": "assistant", "content": "Mẫu HS-01 dùng cho chế độ sinh con của "
                                                "nhân viên nữ."}]
    assert _leak("Hạn nộp mẫu HS-01 là khi nào?", history=history,
                 state=_state(asked=history[0]["content"])) is False


def test_no_assistant_row_means_nothing_to_leak():
    assert _leak(LEAKED, history=[{"role": "user", "content": T1}]) is False


@pytest.mark.parametrize("question", ["mức đó là bao nhiêu?", "cái này áp dụng ai?",
                                      "trường hợp ấy thì sao?"])
def test_points_back_reads_demonstratives_and_deictic_phrases(question):
    assert leak.points_back(question) is True


def test_folded_words_are_not_demonstratives():
    """"do" / "nay" folded are ordinary words ("do công ty", "ngày nay")."""
    assert leak.points_back("hạn nộp là khi nào?") is False
    assert leak.points_back("lương do công ty trả khi nào?") is False


# ── 3 · plumbing ─────────────────────────────────────────────────────────────

def test_the_outcome_is_a_discard_label_recorded_as_a_model_source():
    assert rw.OUTCOME_LEAK_REJECTED in rw.OUTCOMES
    assert rw._DISCARDS[rw.REASON_ANSWER_LEAK] == rw.OUTCOME_LEAK_REJECTED
    turn = SimpleNamespace(red=SimpleNamespace(), turn_state=None)
    cs.record_rewrite(turn, rw.Rewrite(question=T2, outcome=rw.OUTCOME_LEAK_REJECTED,
                                       detail=(rw.REASON_ANSWER_LEAK,)))
    assert turn.turn_state["rewrite"] == {
        "outcome": rw.OUTCOME_LEAK_REJECTED, "source": cs.SOURCE_MODEL,
        "detail": [rw.REASON_ANSWER_LEAK]}


def test_entries_cached_before_the_rule_are_never_served(monkeypatch):
    """RED WHEN REVERTED (``REWRITE_SCHEMA_VERSION`` back to 7): a v7 ``applied`` entry
    holding the leaked rewrite would be served for its TTL without validation."""
    new = rwcache.key("fptshop", HISTORY, T2)
    monkeypatch.setattr(rk, "REWRITE_SCHEMA_VERSION", 7)
    old = rwcache.key("fptshop", HISTORY, T2)
    store = {old: '{"q": "%s", "sa": "%s", "o": "applied", "d": []}' % (LEAKED, LEAKED)}
    monkeypatch.undo()

    class _Redis:
        def get(self, key):
            return store.get(key)

        def setex(self, key, ttl, val):
            store[key] = val

    monkeypatch.setattr(rw, "_complete", lambda **_: LEAKED)
    monkeypatch.setattr(rwcache, "redis_client", lambda: _Redis())
    monkeypatch.setattr(rwcache, "ttl", lambda: 3600)
    out = rw.rewrite_question(
        question=T2, history=HISTORY, scopes=[], tenant_id="fptshop",
        conversation_id="kbc_2876", turn_id="kbt_2876", state=_state())
    assert new != old and new.startswith("kbrw:v8:")
    assert out.outcome == rw.OUTCOME_LEAK_REJECTED
