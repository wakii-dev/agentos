"""#2843 (spec ``kb-faq-generation-coverage`` D-10/D-12) — a vague follow-up whose
referent the thread's DATA does not fix is asked back, never rewritten by a guess.

Reproduced on ci-agentos (real ingress, 6/6 runs, ``rc-2843`` §1): after an ANSWERED
turn 1 the light-tier model rewrote

    mt_ambiguous_03  "còn mức kia?"          → "Mức phụ cấp lưu trú của trưởng phòng khi
                                                công tác tại huyện đảo là bao nhiêu?"
    mt_ambiguous_05  "vậy người đó thì sao?" → "người đó thì sao được phụ cấp đi lại bao
                                                nhiêu?"

and ``validate_rewrite`` returned ``()`` for both. The rule
(:func:`kb_rewrite_slots.referent_unresolved`) reads only data: the cited passages, the
employee's earlier questions, the unit names and the last answer. The documents are the
synthetic golden fixture ``kb_multiturn_context`` (no real policy, figure or person);
the model is the ``kb_rewrite._complete`` seam and the rewrite cache is off by TTL.
"""
from __future__ import annotations

import pathlib

import pytest

from services.runtime import redis_keys as rk
from services.runtime.ai import kb_anaphora as anaphora
from services.runtime.ai import kb_answer_frames as frames
from services.runtime.ai import kb_clarify_terms as clarify_terms
from services.runtime.ai import kb_conversation_state as cs
from services.runtime.ai import kb_persona_copy as persona_copy
from services.runtime.ai import kb_rewrite as rw
from services.runtime.ai import kb_rewrite_cache as rwcache
from services.runtime.ai import kb_rewrite_slots as slots
from services.runtime.ai import kb_scope as scope_mod

_DOCS = pathlib.Path(__file__).parent / "fixtures" / "kb_multiturn_context" / "documents"
_FILES = {
    "birth": "birth-leave-by-gender.md", "leave": "annual-leave-by-seniority.md",
    "commute": "commute-allowance-by-unit.md", "dossier": "claim-dossier-and-deadlines.md",
    "travel": "travel-expense-by-grade.md",
}


def _passages(*keys: str) -> tuple[str, ...]:
    """The fixture documents cut at blank lines — the shape of ``kb_chunk`` texts."""
    out: list[str] = []
    for key in keys:
        text = (_DOCS / _FILES[key]).read_text(encoding="utf-8")
        out.extend(p for p in text.split("\n\n") if p.strip())
    return tuple(out)


# ── the two reproduced chains (verbatim CI candidates) ─────────────────────────
Q03_1 = "Phụ cấp lưu trú của trưởng phòng là bao nhiêu?"
A03_1 = ("Phụ cấp lưu trú của trưởng phòng là 420.000 đồng/ngày. Nếu công tác tại huyện "
         "đảo thì phụ cấp lưu trú được cộng thêm 30%.")
Q03_2 = "còn mức kia?"
C03 = "Mức phụ cấp lưu trú của trưởng phòng khi công tác tại huyện đảo là bao nhiêu?"
Q05_1 = "Khối Lyra được phụ cấp đi lại bao nhiêu?"
A05_1 = ("Khối Lyra (bảo hành) có mức phụ cấp đi lại là 650.000 đồng/tháng hoặc 25.000 "
         "đồng/ngày công.")
Q05_2 = "vậy người đó thì sao?"
C05 = "người đó thì sao được phụ cấp đi lại bao nhiêu?"

REPRODUCED = [
    pytest.param(Q03_1, A03_1, Q03_2, C03, ("travel",), id="mt_ambiguous_03"),
    pytest.param(Q05_1, A05_1, Q05_2, C05, ("commute",), id="mt_ambiguous_05"),
]


def _hist(question: str, answer: str) -> list[dict[str, str]]:
    return [{"role": "user", "content": question}, {"role": "assistant", "content": answer}]


def _state(question: str) -> cs.ConversationState:
    return cs.ConversationState(document_ids=frozenset({411}), asked_question=question)


def _validate(prior, answer, follow_up, candidate, passages, scopes=()):
    return rw.validate_rewrite(
        candidate, question=follow_up, history_text=f"{prior}\n{answer}", scopes=list(scopes),
        prior_user_turns=(prior,), state=_state(prior), passages=passages, last_answer=answer)


def _rewrite(prior, answer, follow_up, candidate, passages, monkeypatch):
    monkeypatch.setattr(rw, "_complete", lambda **_: candidate)
    monkeypatch.setattr(rwcache, "ttl", lambda: 0)
    return rw.rewrite_question(question=follow_up, history=_hist(prior, answer), scopes=[],
                               tenant_id="fptshop", conversation_id="kbc_2843",
                               turn_id="kbt_2843", state=_state(prior), passages=passages)


# ── 1 · the reproduced guesses are asked back — RED WHEN REVERTED ──────────────

@pytest.mark.parametrize("prior,answer,follow_up,candidate,docs", REPRODUCED)
def test_a_guessed_referent_is_rejected(prior, answer, follow_up, candidate, docs):
    """RED WHEN REVERTED: drop the ``referent_unresolved`` call from
    ``kb_rewrite.validate_rewrite`` and both CI candidates validate to ``()``."""
    reasons = _validate(prior, answer, follow_up, candidate, _passages(*docs))
    assert reasons == (rw.REASON_UNGROUNDED_REFERENT,)


@pytest.mark.parametrize("prior,answer,follow_up,candidate,docs", REPRODUCED)
def test_the_turn_asks_back_in_tims_voice(prior, answer, follow_up, candidate, docs,
                                          monkeypatch):
    """The seam: the model's guess comes back ``invalid`` ⇒ ``needs_clarify`` ⇒ the
    EXISTING generic ask-back copy (no slot spans to quote), and the decision is
    counted under the bounded ``ask_referent`` label."""
    metric = slots.SLOT_TOTAL.labels(decision=slots.ASK_REFERENT)
    before = metric._value.get()
    out = _rewrite(prior, answer, follow_up, candidate, _passages(*docs), monkeypatch)
    assert out.outcome == rw.OUTCOME_INVALID and out.needs_clarify
    assert out.detail == (rw.REASON_UNGROUNDED_REFERENT,) and out.question == follow_up
    assert metric._value.get() == before + 1

    turn = type("T", (), {})()
    turn.red = type("R", (), {"unredact_obj": lambda s, o: o, "leftover": lambda s, o: []})()
    cs.record_rewrite(turn, out)
    assert turn.turn_state["rewrite"]["detail"] == [rw.REASON_UNGROUNDED_REFERENT]
    sent: list[dict] = []
    monkeypatch.setattr(frames, "_ask_back_spent", lambda t: False)
    monkeypatch.setattr(frames, "emit_done", lambda t, **kw: sent.append(kw) or kw)
    frames.rewrite_unclear_frame(turn)
    assert sent[0]["reply"] == persona_copy.REWRITE_UNCLEAR_REPLY
    assert sent[0]["verdict"] == frames.VERDICT_NEEDS_CLARIFY


# ── 2 · the demonstrative branch: the data decides, not the word ───────────────

def test_a_demonstrative_noun_with_several_values_in_the_data_is_asked_back():
    """The rc-2843 fragility: "mức" IS in the commute document, so the word check
    alone accepts any branch. The document lists several "mức …" values (tháng /
    theo ngày công / phụ cấp), so picking one is a guess. RED WHEN REVERTED: remove
    the demonstrative branch of ``referent_unresolved``."""
    passages = _passages("commute")
    assert "muc" in {w for p in passages for w in clarify_terms.words(p)}
    for candidate in ("Mức tháng phụ cấp đi lại của Khối Lyra là bao nhiêu?",
                      "Mức theo ngày công của Khối Lyra là bao nhiêu?"):
        assert _validate(Q05_1, A05_1, Q03_2, candidate, passages) == (
            rw.REASON_UNGROUNDED_REFERENT,)


SINGLE = ("Mức hỗ trợ học phí cho nhân viên là 500.000 đồng mỗi khóa.",
          "Nhân viên đăng ký khóa học trên cổng nhân sự.")
SINGLE_Q1 = "Nhân viên đăng ký khóa học ở đâu?"


def test_a_demonstrative_noun_with_one_value_resolves_to_that_value():
    """Exactly one "mức" in the data: the rewrite that names it is accepted."""
    assert _validate(SINGLE_Q1, "Trên cổng nhân sự.", "còn mức kia?",
                     "Mức hỗ trợ học phí cho nhân viên là bao nhiêu?", SINGLE) == ()


def test_a_single_value_the_rewrite_does_not_name_is_asked_back():
    """RED WHEN REVERTED: drop the "candidate must say the one value" check."""
    assert _validate(SINGLE_Q1, "Trên cổng nhân sự.", "còn mức kia?",
                     "Mức phụ cấp ăn trưa là bao nhiêu?", SINGLE) == (
        rw.REASON_UNGROUNDED_REFERENT,)


@pytest.mark.parametrize("follow_up", ["còn lương tháng này thì sao?",
                                       "còn tháng này thì sao?", "năm đó thì sao?"])
def test_a_time_phrase_is_not_a_vague_referent(follow_up):
    """A calendar unit + demonstrative points at the clock, not into the thread, even
    though "tháng" takes many values in the data. RED WHEN REVERTED (the bare "còn
    tháng này thì sao?" row): drop the calendar-unit filter of ``_heads``."""
    passages = ("Lương tháng được trả ngày 10. Lương tháng 13 trả theo kết quả năm. "
                "Phụ cấp tháng trả cùng kỳ lương tháng năm.",)
    assert slots._heads(follow_up) == set()
    assert _validate("Lương được trả ngày nào?", "Ngày 10 hằng tháng.", follow_up,
                     "Lương tháng này được trả ngày nào?", passages) == ()


# ── 3 · gate only when certain ────────────────────────────────────────────────

@pytest.mark.parametrize("prior,answer,follow_up,candidate,docs", REPRODUCED)
def test_without_cited_data_nothing_is_decided(prior, answer, follow_up, candidate, docs):
    """No answered turn ⇒ no passages ⇒ no verdict (the pre-#2843 behaviour)."""
    assert rw.REASON_UNGROUNDED_REFERENT not in _validate(
        prior, answer, follow_up, candidate, ())


def test_a_subject_named_only_by_a_unit_alias_is_grounded():
    vega = scope_mod.ScopeRow(7, "fptshop", "vega", "FPTShop · Khối Vega", ("Khối Vega",))
    q2, cand = "còn Khối Vega kia thì sao?", "Khối Vega được phụ cấp đi lại bao nhiêu?"
    passages = _passages("birth")  # names no unit: only the alias can ground it
    prior, answer = "Phụ cấp đi lại được bao nhiêu?", "650.000 đồng/tháng."
    assert rw.REASON_UNGROUNDED_REFERENT in _validate(prior, answer, q2, cand, passages)
    assert _validate(prior, answer, q2, cand, passages, scopes=[vega]) == ()


def test_a_follow_up_that_names_its_subject_outright_is_not_a_referent():
    """"còn ASM?" points back at nothing — its subject is typed. A subject the cited
    documents lack is the evidence gate's abstain, not an ask-back (the #2817 correct
    set of ``test_kb_rewrite_slots`` holds this row)."""
    passages = ("Shop trưởng có doanh số vượt chỉ tiêu được thưởng theo bậc.",)
    prior = "Shop trưởng có doanh số vượt chỉ tiêu được thưởng bao nhiêu?"
    assert _validate(prior, "Theo bậc.", "còn ASM?",
                     "ASM có doanh số vượt chỉ tiêu được thưởng bao nhiêu?", passages) == ()


def test_the_rewrite_cache_is_versioned_past_the_unchecked_entries():
    """A v4 entry was stored before the referent rule existed (v5 before it read
    deictic nouns, #2850) and the cache path bypasses validation — it must never be
    served again."""
    assert rk.REWRITE_SCHEMA_VERSION >= 6
    assert rwcache.key("t", [], "q").startswith(f"kbrw:v{rk.REWRITE_SCHEMA_VERSION}:")


# ── 4 · the 10 passing golden chains are not asked back ───────────────────────
#: Every answered follow-up of the chains that PASS on run
#: ``multiturn-after-2817-2839`` (results.jsonl): the employee's earlier questions,
#: the follow-up, what the turn searched (model rewrite, else the question as typed),
#: the last answer and the documents that answer cited. ``mt_ambiguous_02`` (expected
#: ask-back, no rewrite) is section 1's job, not this table's.
GOLDEN_PASS = [
    ("mt_switch_subject_01:t1", ("birth",),
     ("Nhân viên nam có vợ sinh con được nghỉ mấy ngày hưởng lương?",),
     "còn nhân viên nữ thì sao?", "Nhân viên nữ sinh con được nghỉ mấy ngày hưởng lương?",
     "Vợ sinh thường, nhân viên nam được nghỉ 6 ngày làm việc hưởng nguyên lương."),
    ("mt_switch_subject_02:t1", ("birth",),
     ("Nhân viên nữ sinh con được công ty hỗ trợ bao nhiêu tiền?",),
     "còn nhân viên nam có vợ sinh thì sao?",
     "Nhân viên nam có vợ sinh được công ty hỗ trợ bao nhiêu tiền?",
     "Công ty hỗ trợ nhân viên nữ 3.200.000 đồng cho mỗi lần sinh."),
    ("mt_switch_subject_03:t1", ("birth",),
     ("Nhân viên nam có vợ sinh phẫu thuật được nghỉ mấy ngày?",),
     "nếu vợ sinh đôi thì sao?", "Nếu nhân viên nam có vợ sinh đôi thì được nghỉ mấy ngày?",
     "Nhân viên nam có vợ sinh phẫu thuật được nghỉ 9 ngày làm việc hưởng nguyên lương."),
    ("mt_switch_subject_04:t1", ("travel",),
     ("Phụ cấp lưu trú khi đi công tác của nhân viên là bao nhiêu một ngày?",),
     "còn trưởng phòng?",
     "Phụ cấp lưu trú khi đi công tác của trưởng phòng là bao nhiêu một ngày?",
     "Phụ cấp lưu trú mỗi ngày công tác của nhân viên là 230.000 đồng/ngày."),
    ("mt_switch_subject_04:t2", ("travel",),
     ("Phụ cấp lưu trú khi đi công tác của nhân viên là bao nhiêu một ngày?",
      "còn trưởng phòng?"),
     "giám đốc khối thì sao?",
     "Phụ cấp lưu trú mỗi ngày công tác của giám đốc khối là bao nhiêu?",
     "Phụ cấp lưu trú mỗi ngày công tác của Trưởng phòng là 420.000 đồng/ngày."),
    ("mt_switch_subject_06:t1", ("leave",),
     ("Nhân viên đang thử việc có được nghỉ phép năm không?",),
     "còn nhân viên bán thời gian thì sao?",
     "Nhân viên bán thời gian có được nghỉ phép năm không?",
     "Nhân viên đang thử việc không có phép năm."),
    ("mt_followup_dossier_03:t1", ("travel",),
     ("Phụ cấp lưu trú của trưởng nhóm khi đi công tác là bao nhiêu?",),
     "đi về thì phải quyết toán trong bao lâu?", "đi về thì phải quyết toán trong bao lâu?",
     "Phụ cấp lưu trú của trưởng nhóm khi đi công tác là 310.000 đồng/ngày."),
    ("mt_followup_dossier_03:t2", ("dossier",),
     ("Phụ cấp lưu trú của trưởng nhóm khi đi công tác là bao nhiêu?",
      "đi về thì phải quyết toán trong bao lâu?"),
     "có được tạm ứng trước không?", "có được tạm ứng trước không?",
     "Quyết toán trong 7 ngày làm việc sau khi kết thúc chuyến công tác."),
    ("mt_followup_dossier_06:t1", ("leave",),
     ("Phép năm chưa dùng hết có được chuyển sang năm sau không?",),
     "phải dùng hết trước khi nào?", "phải dùng hết trước khi nào?",
     "Anh chị được chuyển tối đa 5 ngày phép năm chưa sử dụng sang năm sau."),
    ("mt_unrelated_new_04:t1", ("leave",),
     ("Nhân viên làm 16 năm được mấy ngày phép năm?",),
     "Hồ sơ quyết toán công tác phí gồm những gì?",
     "Hồ sơ quyết toán công tác phí gồm những gì?",
     "Nhân viên có thâm niên từ đủ 15 năm trở lên được hưởng 19 ngày phép năm."),
    ("mt_unrelated_new_06:t1", ("travel",),
     ("Tiền phòng tối đa của trưởng phòng khi đi công tác là bao nhiêu?",),
     "Phép năm chưa dùng được chuyển sang năm sau tối đa mấy ngày?",
     "Phép năm chưa dùng được chuyển sang năm sau tối đa mấy ngày?",
     "Tiền phòng tối đa mỗi đêm của Trưởng phòng là 1.100.000 đồng/đêm."),
]


@pytest.mark.parametrize("case,docs,prior,follow_up,candidate,answer", GOLDEN_PASS,
                         ids=[row[0] for row in GOLDEN_PASS])
def test_a_passing_golden_follow_up_is_not_asked_back(case, docs, prior, follow_up,
                                                      candidate, answer):
    assert not slots.referent_unresolved(
        candidate, question=follow_up, passages=_passages(*docs),
        prior_questions=prior, answer=answer)


def test_the_ask_back_rate_on_the_passing_golden_set_is_zero():
    asked = [row[0] for row in GOLDEN_PASS if slots.referent_unresolved(
        row[4], question=row[3], passages=_passages(*row[1]), prior_questions=row[2],
        answer=row[5])]
    assert asked == []


# ── 5 · #2850: the noun of a fixed DEICTIC phrase is still counted ────────────
#: Reproduced on ci-agentos 2026-12-08 (dev-ddf1e7ed589a): after an answered turn 1
#: "còn mức này?" was rewritten to turn 1's question and answered again, with
#: ``turn_state.rewrite = applied/model``. ``kb_anaphora.own_subject`` strips "mức
#: này" as frame, so the rule saw no own subject and never counted.
Q2850 = "còn mức này?"
C2850 = "Mức phụ cấp lưu trú của trưởng phòng là bao nhiêu?"


def test_a_deictic_phrase_noun_is_counted():
    """RED WHEN REVERTED: drop ``deictic_nouns`` from ``_own_terms`` / ``_heads``."""
    assert _validate(Q03_1, A03_1, Q2850, C2850, _passages("travel")) == (
        rw.REASON_UNGROUNDED_REFERENT,)


def test_the_reproduced_deictic_turn_asks_back(monkeypatch):
    out = _rewrite(Q03_1, A03_1, Q2850, C2850, _passages("travel"), monkeypatch)
    assert out.outcome == rw.OUTCOME_INVALID and out.needs_clarify
    assert out.detail == (rw.REASON_UNGROUNDED_REFERENT,)


@pytest.mark.parametrize("follow_up", ["mức đó?", "còn mức này?", "mức ấy thì sao?",
                                       "vậy mức đó thì sao?"])
def test_a_deictic_noun_with_several_values_in_the_data_is_asked_back(follow_up):
    """The commute document lists several "mức …" (tháng / theo ngày công)."""
    for candidate in ("Mức tháng phụ cấp đi lại của Khối Lyra là bao nhiêu?",
                      "Mức theo ngày công của Khối Lyra là bao nhiêu?"):
        assert _validate(Q05_1, A05_1, follow_up, candidate, _passages("commute")) == (
            rw.REASON_UNGROUNDED_REFERENT,)


def test_a_deictic_noun_with_one_value_resolves_to_it():
    good = "Mức hỗ trợ học phí cho nhân viên là bao nhiêu?"
    assert _validate(SINGLE_Q1, "Trên cổng nhân sự.", Q2850, good, SINGLE) == ()
    assert _validate(SINGLE_Q1, "Trên cổng nhân sự.", Q2850,
                     "Mức phụ cấp ăn trưa là bao nhiêu?", SINGLE) == (
        rw.REASON_UNGROUNDED_REFERENT,)


CASES = ("Trường hợp nghỉ ốm được hưởng 75% lương.",
         "Trường hợp tai nạn lao động được hưởng nguyên lương.")


def test_a_multi_word_deictic_noun_is_counted_as_one_phrase():
    """"trường hợp này" — the values are counted after the whole phrase."""
    q1, a1 = "Nghỉ có được hưởng lương không?", "Có, tùy lý do nghỉ."
    q2 = "trường hợp này thì sao?"
    assert _validate(q1, a1, q2, "Trường hợp nghỉ ốm được hưởng bao nhiêu?", CASES) == (
        rw.REASON_UNGROUNDED_REFERENT,)
    assert _validate(q1, a1, q2, "Trường hợp nghỉ ốm được hưởng bao nhiêu?",
                     CASES[:1]) == ()


@pytest.mark.parametrize("follow_up", ["cái đó thì sao?", "còn điều này?", "việc đó thì sao?",
                                       "như vậy thì sao?", "ở đó thì sao?"])
def test_a_pronominal_deictic_is_not_counted(follow_up):
    """No noun: the referent is the state's ONE settled subject — no verdict."""
    assert anaphora.deictic_nouns(follow_up) == ()
    assert _validate(Q05_1, A05_1, follow_up, "Khối Lyra được phụ cấp đi lại bao nhiêu?",
                     _passages("commute")) == ()


def test_every_deictic_noun_head_is_a_deictic_phrase():
    """One vocabulary: a noun head that ``DEICTIC`` does not spell would never fire."""
    for head in anaphora.DEICTIC_NOUN_HEADS:
        assert anaphora.deictic_nouns(f"{head} nay thi sao") == (head,)
    assert slots.DEMONSTRATIVES is anaphora.DEMONSTRATIVES


@pytest.mark.parametrize("answer,follow_up,candidate", [
    ("Trong trường hợp này nhân viên được nghỉ 3 ngày.", "trường hợp này thì sao?",
     "Trường hợp kết hôn được nghỉ mấy ngày?"),
    ("Mức này áp dụng từ năm nay: 500.000 đồng.", "còn mức này?",
     "Mức kết hôn được hỗ trợ bao nhiêu?"),
])
def test_a_demonstrative_in_the_data_is_not_a_second_value(answer, follow_up, candidate):
    """G8 #2850: the answer's own "trường hợp này" / "mức này" POINTS at the one
    value; read as a value ("nay") it made two ⇒ a false ask. RED WHEN REVERTED: drop
    the demonstrative skip in ``_values``."""
    passages = ("Trường hợp kết hôn được nghỉ 3 ngày.", "Mức kết hôn được hỗ trợ 500.000 đồng.")
    assert _validate("Kết hôn được nghỉ mấy ngày?", answer, follow_up, candidate,
                     passages) == ()
