"""D-9/D-10/D-12 (spec ``kb-faq-generation-coverage``, #2817) — a follow-up that switches
the subject keeps the topic + the cited documents and never carries the OLD subject's
condition onto the new subject.

Reproduced on ci-agentos 2026-12-08 (``docs/_handoff/kb-faq-generation-coverage-stage-0-
multiturn-repro.md`` §3, chains a / a_rep / a_rev, document 408 synthetic):

    a      Q1 "Nhân viên nam có vợ sinh con được nghỉ mấy ngày hưởng lương?"  answered [408]
           Q2 "còn nhân viên nữ thì sao?"
           rewrite "Nhân viên nữ có vợ sinh con được nghỉ mấy ngày hưởng lương?"  abstained
    a_rev  Q1 "Nhân viên nữ sinh con được nghỉ bao lâu?"                         answered [408]
           Q2 "còn nhân viên nam thì sao?"
           rewrite "Nhân viên nam sinh con được nghỉ bao lâu?"                    abstained

The measured-correct forms (same run): "Nhân viên nữ sinh con được nghỉ mấy ngày hưởng
lương?" (ctl_a_right, answered [408]) and "Nhân viên nam được nghỉ bao lâu?" with the
408 anchor (g_rev_drop, answered [408]). The model is the ``kb_rewrite._complete`` seam
and the rewrite cache is off by TTL — no DB / endpoint / network.
"""
from __future__ import annotations

import pytest

from services.runtime.ai import kb_answer_frames as frames
from services.runtime.ai import kb_conversation_state as cs
from services.runtime.ai import kb_persona_copy as persona_copy
from services.runtime.ai import kb_rewrite as rw
from services.runtime.ai import kb_rewrite_cache as rwcache
from services.runtime.ai import kb_rewrite_slots as slots
from services.runtime.ai import kb_tone

#: Synthetic document 408 as uploaded for T-12 (Điều 2 / 3 / 4 — chunks 5034-5036).
DOC_408 = (
    "Điều 2. Nhân viên nam có vợ sinh con được nghỉ hưởng nguyên lương: "
    "| Vợ sinh thường | 5 ngày làm việc | | Vợ sinh mổ | 7 ngày làm việc |",
    "Điều 3. Nhân viên nữ sinh con được nghỉ 6 tháng thai sản theo BHXH. "
    "Ngoài ra, công ty hỗ trợ thêm 1 tháng lương.",
    "Điều 4. Hồ sơ nộp trong vòng 30 ngày kể từ ngày sinh con.",
)
#: A synthetic support table like document 402 (chains b / d).
DOC_402 = (
    "Mức hỗ trợ cho mỗi lần sinh con: | CBNV văn phòng | 2.000.000 đồng | "
    "| CBQL | 5.000.000 đồng |. Hồ sơ nộp trong vòng 30 ngày.",
)
#: Generic HR passages naming the !1187 review subjects, so the check RUNS on them.
DOC_HR = (
    "Nhân viên có con nhỏ dưới 12 tháng được nghỉ thêm 60 phút mỗi ngày.",
    "Shop trưởng có doanh số vượt chỉ tiêu được thưởng theo bậc.",
    "Nam đã nộp hồ sơ thì được xét trong 5 ngày.",
)
PASSAGES = DOC_408 + DOC_402 + DOC_HR

A_Q1 = "Nhân viên nam có vợ sinh con được nghỉ mấy ngày hưởng lương?"
A_Q2 = "còn nhân viên nữ thì sao?"
A_WRONG = "Nhân viên nữ có vợ sinh con được nghỉ mấy ngày hưởng lương?"
A_RIGHT = "Nhân viên nữ sinh con được nghỉ mấy ngày hưởng lương?"
REV_Q1 = "Nhân viên nữ sinh con được nghỉ bao lâu?"
REV_Q2 = "còn nhân viên nam thì sao?"
REV_WRONG = "Nhân viên nam sinh con được nghỉ bao lâu?"
REV_RIGHT = "Nhân viên nam được nghỉ bao lâu?"


def _hist(question: str) -> list[dict[str, str]]:
    return [{"role": "user", "content": question},
            {"role": "assistant", "content": "Tím trả lời theo văn bản."}]


def _state(question: str) -> cs.ConversationState:
    return cs.ConversationState(document_ids=frozenset({408}), asked_question=question)


def _rewrite(prior, follow_up, candidate, monkeypatch, passages=PASSAGES):
    monkeypatch.setattr(rw, "_complete", lambda **_: candidate)
    monkeypatch.setattr(rwcache, "ttl", lambda: 0)
    return rw.rewrite_question(question=follow_up, history=_hist(prior), scopes=[],
                               tenant_id="fptshop", conversation_id="kbc_2817",
                               turn_id="kbt_2817", state=_state(prior), passages=passages)


# ── 1 · the #2817 chain and its reverse — RED WHEN REVERTED ──────────────────

@pytest.mark.parametrize("prior,follow_up,wrong,right,condition", [
    (A_Q1, A_Q2, A_WRONG, A_RIGHT, "có vợ"),
    (REV_Q1, REV_Q2, REV_WRONG, REV_RIGHT, "sinh con"),
])
def test_the_old_subjects_condition_never_reaches_the_new_subject(
        prior, follow_up, wrong, right, condition, monkeypatch):
    """RED WHEN REVERTED: drop the ``state=``/``passages=`` slot check from
    ``kb_rewrite.rewrite_question`` (or make ``kb_rewrite_slots.check`` return ``None``)
    and the turn searches the measured contradiction (``wrong``) — abstained on CI."""
    out = _rewrite(prior, follow_up, wrong, monkeypatch)
    assert out.outcome == rw.OUTCOME_APPLIED and not out.needs_clarify
    assert out.question == right and out.standalone_question == right
    assert out.detail == (slots.DETAIL_SLOT_DROP,)
    assert out.slot.condition == condition and out.slot.decision == slots.DROP


def test_the_repair_only_removes_words_the_candidate_already_held():
    check = slots.check(A_WRONG, question=A_Q2, prior_question=A_Q1, passages=PASSAGES)
    assert check is not None and check.subject == "Nhân viên nữ"
    assert set(check.question.split()) <= set(A_WRONG.split())


def test_the_decision_is_measured():
    before = slots.SLOT_TOTAL.labels(decision=slots.DROP)._value.get()
    slots.record(slots.DROP)
    slots.record("bogus")
    assert slots.SLOT_TOTAL.labels(decision=slots.DROP)._value.get() == before + 1
    assert slots.SLOT_TOTAL.labels(decision="other")._value.get() >= 1


def test_without_cited_data_nothing_is_decided(monkeypatch):
    """Gate only when certain: no passages ⇒ the candidate is used exactly as today."""
    out = _rewrite(A_Q1, A_Q2, A_WRONG, monkeypatch, passages=())
    assert out.outcome == rw.OUTCOME_APPLIED and out.question == A_WRONG and out.slot is None
    assert rw.validate_rewrite(A_WRONG, question=A_Q2, history_text=A_Q1, scopes=[],
                               state=_state(A_Q1)) == ()


# ── 2 · correct rewrites must NOT be asked back (nor changed) ───────────────
#: 9 correct rewrites from closed MR !1187's test file (its 7 "untouched" rows + the 2
#: review rows where the clause IS the asked condition) + 6 correct rewrites measured
#: on CI in T-12 (chains b, a_cond, d, d2, a_full and a rephrased subject switch).
#: The data check runs on every one of them (PASSAGES name their subjects).
MUST_NOT_ASK = [
    ("Nam có vợ sinh con được mấy ngày lương?", "còn nhân viên nữ thì sao?",
     "Nhân viên nữ sinh con được mấy ngày lương?"),
    ("Nam có vợ sinh con được mấy ngày lương?", "còn lại mấy ngày lương?",
     "Nhân viên nữ có vợ sinh con được mấy ngày lương?"),
    ("Nam có nghỉ được không?", "còn nữ thì sao?", "Nữ có nghỉ được không?"),
    ("Nam có được nghỉ không?", "còn nữ thì sao?", "Nữ có được nghỉ không?"),
    ("Mức hỗ trợ sinh con cho CBQL là bao nhiêu?", "còn CBNV văn phòng thì sao?",
     "Mức hỗ trợ sinh con cho CBNV văn phòng là bao nhiêu?"),
    ("Nam có vợ sinh con được mấy ngày lương?", "còn nhân viên nữ thì sao?",
     "Nam có vợ sinh con được mấy ngày lương cho nhân viên nữ?"),
    ("Nam đã nộp hồ sơ chưa?", "còn nữ thì sao?", "Nữ đã nộp hồ sơ chưa?"),
    ("Nhân viên có con nhỏ được nghỉ mấy ngày?", "còn CBQL thì sao?",
     "CBQL có con nhỏ được nghỉ mấy ngày?"),
    ("Shop trưởng có doanh số vượt chỉ tiêu được thưởng bao nhiêu?", "còn ASM?",
     "ASM có doanh số vượt chỉ tiêu được thưởng bao nhiêu?"),
    ("Mức hỗ trợ sinh con?", "còn CBNV văn phòng thì sao?",
     "Mức hỗ trợ sinh con đối với CBNV văn phòng là gì?"),
    ("Nhân viên nam có vợ sinh thường được nghỉ mấy ngày?", "còn sinh mổ thì sao?",
     "Nhân viên nam có vợ sinh mổ được nghỉ mấy ngày?"),
    ("Mức hỗ trợ sinh con cho CBQL là bao nhiêu?",
     "vậy CBQL sinh 2 lần thì được tổng bao nhiêu tiền?",
     "CBQL sinh 2 lần thì được tổng bao nhiêu tiền?"),
    (A_Q1, "vậy sinh mổ được nghỉ nhiều hơn sinh thường mấy ngày?",
     "Nhân viên nam có vợ sinh mổ được nghỉ hưởng lương nhiều hơn sinh thường mấy ngày?"),
    (A_Q1, "còn nhân viên nữ sinh con thì sao?", A_RIGHT),
    ("Mức hỗ trợ sinh con cho CBQL là bao nhiêu?", "còn CBNV thì sao?",
     "Mức hỗ trợ sinh con cho CBNV là bao nhiêu?"),
]


@pytest.mark.parametrize("prior,follow_up,candidate", MUST_NOT_ASK)
def test_a_correct_rewrite_is_never_asked_back(prior, follow_up, candidate, monkeypatch):
    out = _rewrite(prior, follow_up, candidate, monkeypatch)
    assert not out.needs_clarify
    assert out.outcome == rw.OUTCOME_APPLIED and out.question == candidate
    assert rw.REASON_SLOT_CONFLICT not in rw.validate_rewrite(
        candidate, question=follow_up, history_text=prior, scopes=[], state=_state(prior),
        passages=PASSAGES)


def test_the_ask_back_rate_on_the_correct_set_is_zero():
    asked = [c for p, f, c in MUST_NOT_ASK
             if (slots.check(c, question=f, prior_question=p, passages=PASSAGES)
                 or slots.SlotCheck(slots.KEEP, c, "")).decision != slots.KEEP]
    assert asked == []


# ── 3 · undecidable ⇒ ONE ask-back built from verbatim spans (D-12) ──────────

def test_when_the_drop_leaves_nothing_to_ask_the_turn_asks_back(monkeypatch):
    out = _rewrite("Nhân viên nữ sinh con?", REV_Q2, "Nhân viên nam sinh con?", monkeypatch)
    assert out.needs_clarify and out.outcome == rw.OUTCOME_INVALID
    assert out.detail == (rw.REASON_SLOT_CONFLICT,) and out.question == REV_Q2
    assert (out.slot.decision, out.slot.subject, out.slot.condition) == (
        slots.ASK, "Nhân viên nam", "sinh con")


def test_the_ask_back_quotes_the_spans_in_tims_voice(monkeypatch):
    out = _rewrite("Nhân viên nữ sinh con?", REV_Q2, "Nhân viên nam sinh con?", monkeypatch)
    turn = type("T", (), {})()
    turn.red = type("R", (), {"unredact_obj": lambda s, o: o, "leftover": lambda s, o: [],
                              "redact_text": lambda s, t: t,  # no PII in these spans
                              "token_map": type("M", (), {"items": lambda s: []})()})()
    cs.record_rewrite(turn, out)
    sent = []
    monkeypatch.setattr(frames, "_ask_back_spent", lambda t: False)
    monkeypatch.setattr(frames, "emit_done", lambda t, **kw: sent.append(kw) or kw)
    frames.rewrite_unclear_frame(turn)
    reply = sent[0]["reply"]
    assert "«Nhân viên nam»" in reply and "«sinh con»" in reply
    assert sent[0]["verdict"] == frames.VERDICT_NEEDS_CLARIFY
    assert kb_tone.lint(reply) == []


def test_without_slot_spans_the_generic_copy_stays():
    assert persona_copy.slot_ask_reply("", "sinh con") == persona_copy.REWRITE_UNCLEAR_REPLY
    assert persona_copy.slot_ask_reply("Nhân viên nam", "") == persona_copy.REWRITE_UNCLEAR_REPLY


# ── 4 · the unit switch is untouched (D-13: one span primitive) ─────────────

def test_the_unit_switch_still_resolves_without_the_model(monkeypatch):
    from services.runtime.ai import kb_scope as scope_mod

    ict = scope_mod.ScopeRow(1, "fptshop", "ict", "FPTShop · ICT", ("ICT",))
    dm = scope_mod.ScopeRow(2, "fptshop", "dien_may", "FPTShop · Điện máy", ("Điện máy",))
    monkeypatch.setattr(rw, "_complete", lambda **_: pytest.fail("no model call"))
    out = rw.rewrite_question(question="Còn Điện máy thì sao?",
                              history=_hist("Phụ cấp trực ICT là bao nhiêu?"),
                              scopes=[ict, dm], tenant_id="fptshop", conversation_id="c",
                              turn_id="t", state=_state("Phụ cấp trực ICT là bao nhiêu?"),
                              passages=PASSAGES)
    assert out.question == "Phụ cấp trực Điện máy là bao nhiêu?"
    assert out.detail == (rw.DETAIL_UNIT_SWITCH,)
