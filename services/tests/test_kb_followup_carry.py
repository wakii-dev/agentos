"""#2967 B08/B09/B12 — short follow-ups are settled deterministically (pure, no DB).

The rewrite model is the ``kb_rewrite._complete`` seam and the cache is off, so each
test drives the REAL ``rewrite_question`` and then ``kb_rewrite_carry.settle`` — the
two calls ``kb_answer_stages.rewrite_phase`` makes on the live path. Every test is
red with the fix reverted (``settle`` absent / returning its input).
"""
from __future__ import annotations

import pytest

from services.runtime.ai import kb_persona
from services.runtime.ai import kb_rewrite as rw
from services.runtime.ai import kb_rewrite_cache as rwcache
from services.runtime.ai import kb_rewrite_carry as carry
from services.runtime.ai.kb_conversation_state import ConversationState
from services.runtime.ai.kb_scope import ScopeRow

SCOPES = [ScopeRow(1, "t1", "unit_a", "Đơn vị A", ("Đơn vị A",))]


def _thread(*pairs: tuple[str, str]) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    for asked, said in pairs:
        rows += [{"role": "user", "content": asked}, {"role": "assistant", "content": said}]
    return rows


def _settled(history) -> ConversationState:
    """The thread state of an ANSWERED, cited previous turn (what production passes)."""
    return ConversationState(document_ids=frozenset({1}),
                             asked_question=str(history[-2]["content"]) if history else "")


def _turn(question, history, monkeypatch, model_says=None, *, answered=True):
    monkeypatch.setattr(rwcache, "ttl", lambda: 0)
    if model_says is None:
        monkeypatch.setattr(rw, "_complete", lambda **_: question)  # the model echoes
    else:
        monkeypatch.setattr(rw, "_complete", lambda **_: model_says)
    out = rw.rewrite_question(question=question, history=history, scopes=SCOPES,
                              tenant_id="t1", conversation_id="kbc_t", turn_id="kbt_t",
                              state=_settled(history) if answered and history else None)
    return carry.settle(out, question=question, history=history)


ANSWERED = _thread(("nghỉ thai sản được bao lâu", "Nghỉ 6 tháng theo quy định."))
REFUSED = _thread(("Nghỉ phép năm được mấy ngày?", "Tím chưa thấy chỗ nào nói rõ."))


# ── B08: the model echoes / the gate skips — the follow-up is still resolved ──


def test_echoed_short_followup_is_carried_onto_the_thread_subject(monkeypatch):
    out = _turn("nộp trong bao lâu", ANSWERED, monkeypatch)
    assert out.outcome == rw.OUTCOME_APPLIED and carry.DETAIL_CARRY in out.detail
    assert out.standalone_question == "nghỉ thai sản nộp trong bao lâu"


def test_resolution_is_deterministic_across_repeats(monkeypatch):
    first = _turn("nộp trong bao lâu", ANSWERED, monkeypatch)
    again = _turn("nộp trong bao lâu", ANSWERED, monkeypatch)
    assert first.standalone_question == again.standalone_question != ""


@pytest.mark.parametrize("retry", ["ủa sao không có", "lại xem", "tìm lại xem"])
def test_retry_turn_after_a_refusal_reasks_the_earlier_question(retry, monkeypatch):
    history = REFUSED + _thread(("ủa sao không có", "Tím chưa thấy chỗ nào nói rõ."))
    out = _turn(retry, history, monkeypatch, answered=False)
    assert out.standalone_question == "Nghỉ phép năm được mấy ngày?"


def test_elliptic_condition_keeps_its_own_words(monkeypatch):
    history = _thread(("Lương tháng trả vào ngày nào?", "Ngày 15 hằng tháng."))
    out = _turn("trùng ngày nghỉ thì sao", history, monkeypatch)
    assert out.standalone_question.endswith("trùng ngày nghỉ thì sao")
    assert out.standalone_question.startswith("lương tháng")


def test_a_complete_new_question_is_left_alone(monkeypatch):
    monkeypatch.setattr(rw, "_complete", lambda **_: pytest.fail("gated"))
    out = carry.settle(rw.rewrite_question(
        question="chế độ nghỉ ốm có được hưởng lương không", history=ANSWERED,
        scopes=SCOPES, tenant_id="t1", conversation_id="c", turn_id="t"),
        question="chế độ nghỉ ốm có được hưởng lương không", history=ANSWERED)
    assert out.standalone_question == ""


def test_first_turn_is_never_carried(monkeypatch):
    out = _turn("lại xem", [], monkeypatch)
    assert out.outcome == rw.OUTCOME_SKIPPED and out.standalone_question == ""


# ── B09: an accepted rewrite may not bend the employee's own words ──────────


def test_new_subject_does_not_inherit_the_previous_predicate(monkeypatch):
    history = _thread(("thử việc bao lâu", "Không quá 60 ngày."))
    out = _turn("lương thử việc", history, monkeypatch, model_says="lương thử việc bao lâu")
    assert carry.REASON_PREDICATE_CARRIED in out.detail
    assert out.standalone_question == "" and out.question == "lương thử việc"


def test_a_faithful_resolution_is_kept(monkeypatch):
    good = "nộp hồ sơ nghỉ thai sản trong bao lâu"
    out = _turn("nộp trong bao lâu", ANSWERED, monkeypatch, model_says=good)
    assert out.standalone_question == good and carry.DETAIL_CARRY not in out.detail


def test_a_rewrite_dropping_the_turns_own_subject_is_not_used(monkeypatch):
    history = _thread(("Lương tháng trả vào ngày nào?", "Ngày 15 hằng tháng."))
    out = _turn("lương thử việc", history, monkeypatch, model_says="ngày trả lương tháng")
    assert carry.REASON_TOPIC_DROPPED in out.detail
    assert out.standalone_question == "" and out.question == "lương thử việc"


# ── refusal copy never quotes a fragment ─────────────────────────────────────


@pytest.mark.parametrize("fragment", ["lại xem", "nộp trong bao lâu", "ủa sao không có"])
def test_refusal_never_quotes_an_elliptic_fragment(fragment):
    assert carry.quoted_topic(fragment) == ""


def test_refusal_still_quotes_a_real_topic():
    assert carry.quoted_topic("Nghỉ phép năm được mấy ngày?") == "nghỉ phép năm"


# ── B12: mid-thread smalltalk is a short acknowledgement ─────────────────────


@pytest.mark.parametrize("said", ["Ok", "được không"])
def test_mid_thread_smalltalk_is_not_the_opening_greeting(said):
    assert kb_persona.smalltalk_reply(said, in_thread=True) == kb_persona.SMALLTALK_ACK_REPLY
    assert kb_persona.smalltalk_reply(said) == kb_persona.SMALLTALK_REPLY


def test_mid_thread_thanks_keeps_its_own_class():
    assert (kb_persona.smalltalk_reply("cảm ơn nha", in_thread=True)
            == kb_persona.SMALLTALK_THANKS_REPLY)


# ── B13: shorthand / typos are expanded before retrieval (dictionary data) ───


@pytest.mark.parametrize("typed, meant", [
    ("nghỉ ốm có dc lương không", "nghỉ ốm có được lương không"),
    ("phụ cấp bao nhiu", "phụ cấp bao nhiêu"),
    ("nghỉ ốm có được lương khônh", "nghỉ ốm có được lương không"),
])
def test_shared_dictionary_seed_expands_chat_typos(typed, meant):
    """``SHORTHAND`` is the seed of the shared ``kb_shorthand`` rows (and the fallback)."""
    from services.runtime.ai.kb_query_norm import normalize_query

    assert normalize_query(typed) == meant
