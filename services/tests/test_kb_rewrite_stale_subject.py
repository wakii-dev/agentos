"""#2868 (class #2846 "gộp hai câu trước") — a follow-up rewrite must not carry a term
of a subject the thread has LEFT (spec ``kb-faq-generation-coverage`` D-18).

Reproduced on ci-agentos 2026-12-08 (image ``dev-c9b943f527d0``, golden chain
``mt_followup_dossier_03`` through the BFF ingress; synthetic ``[GOLDEN MT]`` documents):

    t0 "Phụ cấp lưu trú của trưởng nhóm khi đi công tác là bao nhiêu?"   answered [travel]
    t1 "đi về thì phải quyết toán trong bao lâu?"                          answered [dossier]
    t2 "có được tạm ứng trước không?"
       rewrite "Có được tạm ứng trước phụ cấp lưu trú của trưởng nhóm khi đi công tác
                không?"                                                     needs_clarify
       (run ``multiturn-final-c``: "Việc quyết toán phụ cấp lưu trú của trưởng nhóm khi đi
        công tác có được tạm ứng trước không?"                              abstained)

Typed as asked, the same turn answered "70%" (run ``multiturn-after-2859``). The model is
the ``kb_rewrite._complete`` seam and the rewrite cache is off by TTL — no DB / network.
"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from services.runtime.ai import kb_conversation_state as cs
from services.runtime.ai import kb_rewrite as rw
from services.runtime.ai import kb_rewrite_cache as rwcache
from services.runtime.ai import kb_rewrite_slots as slots
from services.runtime import redis_keys as rk

_DOCS = Path(__file__).parent / "fixtures" / "kb_multiturn_context" / "documents"
#: The document t1 was answered from — it never names a team lead or a lodging allowance
#: of one. Split on blank lines, the way a chunker hands passages over.
DOSSIER = tuple(p for p in (_DOCS / "claim-dossier-and-deadlines.md").read_text(
    encoding="utf-8").split("\n\n") if p.strip())
TRAVEL = tuple(p for p in (_DOCS / "travel-expense-by-grade.md").read_text(
    encoding="utf-8").split("\n\n") if p.strip())

T0 = "Phụ cấp lưu trú của trưởng nhóm khi đi công tác là bao nhiêu?"
A0 = "Phụ cấp lưu trú của trưởng nhóm khi đi công tác là 310.000 đồng/ngày."
T1 = "đi về thì phải quyết toán trong bao lâu?"
A1 = "Quyết toán trong 7 ngày làm việc sau khi kết thúc chuyến công tác."
T2 = "có được tạm ứng trước không?"
#: The two rewrites measured on ci (verbatim).
MERGED = (
    "Có được tạm ứng trước phụ cấp lưu trú của trưởng nhóm khi đi công tác không?",
    "Việc quyết toán phụ cấp lưu trú của trưởng nhóm khi đi công tác có được tạm ứng "
    "trước không?",
)
HISTORY = [{"role": "user", "content": T0}, {"role": "assistant", "content": A0},
           {"role": "user", "content": T1}, {"role": "assistant", "content": A1}]


def _state(asked: str = T1, standalone: str = "") -> cs.ConversationState:
    return cs.ConversationState(document_ids=frozenset({412}), asked_question=asked,
                                standalone_question=standalone)


def _stale(candidate, *, question=T2, history=HISTORY, state=None, passages=DOSSIER):
    return slots.stale_subject(candidate, question=question, state=state or _state(),
                               history=history, passages=passages)


def _rewrite(candidate, monkeypatch, *, question=T2, history=HISTORY, state=None,
             passages=DOSSIER):
    monkeypatch.setattr(rw, "_complete", lambda **_: candidate)
    monkeypatch.setattr(rwcache, "ttl", lambda: 0)
    return rw.rewrite_question(
        question=question, history=history, scopes=[], tenant_id="fptshop",
        conversation_id="kbc_2868", turn_id="kbt_2868", state=state or _state(),
        passages=passages)


# ── 1 · the reproduced chain — RED WHEN REVERTED ─────────────────────────────

@pytest.mark.parametrize("merged", MERGED)
def test_a_term_of_the_subject_the_thread_left_discards_the_rewrite(merged, monkeypatch):
    assert _stale(merged) is True
    out = _rewrite(merged, monkeypatch)
    assert out.outcome == rw.OUTCOME_STALE_REJECTED
    assert out.detail == (rw.REASON_STALE_SUBJECT,)
    assert out.question == T2                 # searched as typed (anchored by R-4)
    assert out.standalone_question == ""      # nothing to show
    assert out.needs_clarify is False, "never an ask-back (#2846)"


@pytest.mark.parametrize("merged", MERGED)
def test_removing_the_rule_brings_the_defect_straight_back(merged, monkeypatch):
    """RED WHEN REVERTED, as a measurement: without the rule the merged question is
    adopted — the #2868 report."""
    monkeypatch.setattr(slots, "stale_subject", lambda *a, **k: False)
    out = _rewrite(merged, monkeypatch)
    assert out.outcome == rw.OUTCOME_APPLIED
    assert out.question == merged


def test_the_stored_rewrite_of_the_settled_turn_is_not_ground():
    """The 2026-12-08 repro: t1's own stored rewrite already held the older subject
    ("Phụ cấp lưu trú của trưởng nhóm … thì đi về phải quyết toán …"). A stored rewrite
    is a hypothesis, so it must not launder the term into the next turn."""
    state = _state(standalone="Phụ cấp lưu trú của trưởng nhóm khi đi công tác thì đi về "
                              "phải quyết toán trong bao lâu?")
    assert _stale(MERGED[0], state=state) is True


# ── 2 · gate only when certain — a correct rewrite is never discarded ────────

def test_a_term_the_settled_turns_documents_hold_is_kept(monkeypatch):
    """Same thread, but t1 was answered from the travel document (which names the team
    lead): the subject is still the thread's ⇒ the rewrite stands."""
    assert _stale(MERGED[0], passages=TRAVEL) is False
    assert _rewrite(MERGED[0], monkeypatch, passages=TRAVEL).outcome == rw.OUTCOME_APPLIED


def test_the_topic_the_settled_turn_still_carries_is_kept():
    """"khi đi công tác" comes from t0 too, but the dossier document and t1's answer
    state it ⇒ it is not stale; only the team lead's allowance is."""
    assert _stale("Khi đi công tác có được tạm ứng trước không?") is False


def test_a_term_of_the_settled_turn_itself_is_kept():
    """A two-turn thread: everything the rewrite carries is the settled turn's."""
    history = HISTORY[:2]
    candidate = "Phụ cấp lưu trú của trưởng nhóm khi đi công tác có được tạm ứng trước không?"
    assert _stale(candidate, history=history, state=_state(T0), passages=DOSSIER) is False


def test_a_term_the_settled_answer_states_is_kept():
    history = [*HISTORY[:3], {"role": "assistant",
                              "content": "Trưởng nhóm quyết toán trong 7 ngày làm việc."}]
    assert _stale(MERGED[0], history=history) is False


def test_one_stray_word_is_not_a_term():
    """A model paraphrases with single words an older question happened to hold; one
    word proves nothing (:data:`STALE_TERM_WORDS`)."""
    history = [{"role": "user", "content": "Làm thế nào để đăng ký chuyến bay?"},
               {"role": "assistant", "content": "Đăng ký trên cổng nhân sự."}, *HISTORY[2:]]
    assert _stale("Làm thế nào để được tạm ứng trước?", history=history) is False


@pytest.mark.parametrize("kwargs", [
    {"passages": ()},                                   # no documents ⇒ no verdict
    {"state": cs.EMPTY},                                # nothing settled
    {"state": _state("một câu không có trong cửa sổ")},  # settled turn outside the window
])
def test_without_data_nothing_is_decided(kwargs):
    assert _stale(MERGED[0], **kwargs) is False


def test_the_words_the_employee_typed_now_are_never_stale():
    typed = "trưởng nhóm có được tạm ứng trước không?"
    assert _stale("Trưởng nhóm có được tạm ứng trước khi đi công tác không?",
                  question=typed) is False


# ── 2b · discarding is only SAFE for a question that stands on its own (review of
#         !1252): behaviour documented on both sides ────────────────────────────

LEAVE_FORM = ("Mẫu đơn nghỉ phép HS-09 có trên cổng nhân sự, mục Biểu mẫu. Nhân viên tải "
              "về, điền và gửi quản lý trực tiếp duyệt trước ít nhất 3 ngày làm việc.",)
MOVED_ON = [HISTORY[0], HISTORY[1],
            {"role": "user", "content": "Mẫu đơn nghỉ phép ở đâu?"},
            {"role": "assistant", "content": "Mẫu đơn nghỉ phép HS-09 có trên cổng nhân sự."}]


@pytest.mark.parametrize("typed,rewrite,outcome", [
    # an anaphoric frame: the predicate comes from SOME earlier question — no data says
    # the older one is wrong, so the model's resolution stands
    ("còn nhân viên thì sao?", "Phụ cấp lưu trú của nhân viên khi đi công tác là bao nhiêu?",
     rw.OUTCOME_APPLIED),
    # an explicit way back to the older subject: the typed topic is not the settled
    # turn's, so the rule is silent (today this one never reaches the model: #2861 gate)
    ("quay lại câu đầu, có được tạm ứng không?",
     "Trưởng nhóm đi công tác có được tạm ứng phụ cấp lưu trú không?", rw.OUTCOME_GATED),
])
def test_going_back_to_an_older_subject_is_never_discarded(typed, rewrite, outcome,
                                                           monkeypatch):
    state = _state("Mẫu đơn nghỉ phép ở đâu?")
    assert _stale(rewrite, question=typed, history=MOVED_ON, state=state,
                  passages=LEAVE_FORM) is False
    out = _rewrite(rewrite, monkeypatch, question=typed, history=MOVED_ON, state=state,
                   passages=LEAVE_FORM)
    assert out.outcome == outcome
    assert out.question == (rewrite if outcome == rw.OUTCOME_APPLIED else typed)


def test_known_trade_off_a_complete_question_on_the_settled_topic_is_searched_as_typed():
    """Recorded trade-off (spec, Autonomous Decisions #2868): a complete question whose
    topic the settled documents hold is searched AS TYPED even if the employee did mean
    the older subject — the typed question is answerable there, and the counter-metric
    is the ``stale_rejected`` share."""
    typed = "nhân viên gửi quản lý duyệt trước mấy ngày?"
    assert _stale("Trưởng nhóm đi công tác gửi quản lý duyệt trước mấy ngày?", question=typed,
                  history=MOVED_ON, state=_state("Mẫu đơn nghỉ phép ở đâu?"),
                  passages=LEAVE_FORM) is True


def test_the_settled_question_is_found_by_row_not_by_substring():
    """An assistant row QUOTING the settled question later in the thread must not move
    the boundary (review of !1252: ``rfind`` on the joined text did)."""
    quoted = [*HISTORY[:3],
              {"role": "assistant", "content": "Trưởng nhóm quyết toán trong 7 ngày làm việc."},
              {"role": "user", "content": "cảm ơn"},
              {"role": "assistant", "content": f"Tím vừa trả lời câu \"{T1}\" nha."}]
    # the settled ANSWER states the term ⇒ not stale; a boundary moved to the quote
    # would drop that answer from the settled turn and discard a correct rewrite
    assert _stale(MERGED[0], history=quoted) is False


# ── 2c · with the slot repair (D-10 DROP): cut first, then validate the cut ───

SLOT_T0 = "Quy chế trưởng nhóm áp dụng từ khi nào?"
SLOT_ASKED = "Nhân viên nam có vợ sinh con được nghỉ mấy ngày hưởng lương?"
SLOT_STORED = SLOT_ASKED.replace("?", " theo quy chế trưởng nhóm?")
SLOT_DOC = (
    "Điều 2. Nhân viên nam có vợ sinh con được nghỉ hưởng nguyên lương: 5 ngày làm việc.",
    "Điều 3. Nhân viên nữ sinh con được nghỉ 6 tháng thai sản theo BHXH.",
)


def test_slot_conflict_and_stale_together_discard_instead_of_asking(monkeypatch):
    """Both rules fire on one candidate: the deterministic cut runs first, the cut
    question is validated again and — still holding the stale term — is discarded.
    Before the review fix the pair fell through to INVALID ⇒ an ask-back."""
    history = [{"role": "user", "content": SLOT_T0},
               {"role": "assistant", "content": "Quy chế áp dụng từ 01/01."},
               {"role": "user", "content": SLOT_ASKED},
               {"role": "assistant", "content": "Vợ sinh thường: 5 ngày làm việc."}]
    state = _state(SLOT_ASKED, standalone=SLOT_STORED)
    candidate = SLOT_STORED.replace("Nhân viên nam", "Nhân viên nữ")
    reasons = rw.validate_rewrite(candidate, question="nhân viên nữ", history_text="", scopes=[],
                                  state=state, passages=SLOT_DOC, history=history)
    assert set(reasons) == {rw.REASON_SLOT_CONFLICT, rw.REASON_STALE_SUBJECT}
    out = _rewrite(candidate, monkeypatch, question="nhân viên nữ", history=history,
                   state=state, passages=SLOT_DOC)
    assert out.outcome == rw.OUTCOME_STALE_REJECTED
    assert out.needs_clarify is False and out.question == "nhân viên nữ"


def test_a_swap_keeps_its_own_label_when_both_discards_fire():
    reasons = (rw.REASON_REWRITE_QUESTION_SWAP, rw.REASON_STALE_SUBJECT)
    assert next(o for r, o in rw._DISCARDS.items() if r in reasons) == rw.OUTCOME_SWAP_REJECTED


# ── 3 · the outcome is a first-class, observable discard ─────────────────────

def test_the_stale_outcome_is_a_bounded_label_and_not_an_ask_back():
    assert rw.OUTCOME_STALE_REJECTED in rw.OUTCOMES
    assert rw.OUTCOME_STALE_REJECTED not in (rw.OUTCOME_INVALID, rw.OUTCOME_UNSURE)


def test_another_rejection_reason_still_asks_back(monkeypatch):
    """Stale AND an invented number: not a pure discard ⇒ the existing ask-back."""
    out = _rewrite(MERGED[0].replace("không?", "trong 99 ngày không?"), monkeypatch)
    assert out.outcome == rw.OUTCOME_INVALID
    assert set(out.detail) == {rw.REASON_NEW_NUMBER, rw.REASON_STALE_SUBJECT}


def test_a_discarded_rewrite_is_never_cached(monkeypatch):
    store: dict[str, str] = {}

    class _Redis:
        def get(self, key):
            return store.get(key)

        def setex(self, key, ttl, val):
            store[key] = val

    monkeypatch.setattr(rw, "_complete", lambda **_: MERGED[0])
    monkeypatch.setattr(rwcache, "redis_client", lambda: _Redis())
    monkeypatch.setattr(rwcache, "ttl", lambda: 3600)
    out = rw.rewrite_question(
        question=T2, history=HISTORY, scopes=[], tenant_id="fptshop",
        conversation_id="kbc_2868", turn_id="kbt_2868", state=_state(), passages=DOSSIER)
    assert out.outcome == rw.OUTCOME_STALE_REJECTED
    assert store == {}


def test_entries_cached_before_the_rule_are_never_served(monkeypatch):
    """RED WHEN REVERTED (``REWRITE_SCHEMA_VERSION`` back to 6): a v6 ``applied`` entry
    holding the merged rewrite would be served for its 24 h TTL without validation."""
    v7 = rwcache.key("fptshop", HISTORY, T2)
    monkeypatch.setattr(rk, "REWRITE_SCHEMA_VERSION", 6)
    v6 = rwcache.key("fptshop", HISTORY, T2)
    store = {v6: '{"q": "%s", "sa": "%s", "o": "applied", "d": []}' % (MERGED[0], MERGED[0])}
    monkeypatch.undo()

    class _Redis:
        def get(self, key):
            return store.get(key)

        def setex(self, key, ttl, val):
            store[key] = val

    monkeypatch.setattr(rw, "_complete", lambda **_: MERGED[0])
    monkeypatch.setattr(rwcache, "redis_client", lambda: _Redis())
    monkeypatch.setattr(rwcache, "ttl", lambda: 3600)
    out = rw.rewrite_question(
        question=T2, history=HISTORY, scopes=[], tenant_id="fptshop",
        conversation_id="kbc_2868", turn_id="kbt_2868", state=_state(), passages=DOSSIER)
    assert v7 != v6 and v7.startswith(f"kbrw:v{rk.REWRITE_SCHEMA_VERSION}:")
    assert out.outcome == rw.OUTCOME_STALE_REJECTED


def test_the_turn_state_records_the_discard():
    turn = SimpleNamespace(red=SimpleNamespace(), turn_state=None)
    cs.record_rewrite(turn, rw.Rewrite(question=T2, outcome=rw.OUTCOME_STALE_REJECTED,
                                       detail=(rw.REASON_STALE_SUBJECT,)))
    assert turn.turn_state["rewrite"] == {
        "outcome": rw.OUTCOME_STALE_REJECTED, "source": cs.SOURCE_MODEL,
        "detail": [rw.REASON_STALE_SUBJECT]}
