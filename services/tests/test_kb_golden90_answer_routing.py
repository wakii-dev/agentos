"""Golden ≥90 — T0 routing (R-6) and the rewrite's subject (R-7), from the CI run.

Every case below is a REAL failing turn of golden ``20261017-ci-restore-s200t``
(endpoint ``https://ci-worker-v2.frt.vn/api``), reproduced in the api pod with
read-only probes, and grouped by ROOT CAUSE rather than by question — so none of
them can be made green by a per-question shortcut (rules.md §13.3).

====  ===================================================================  =========
R-6   ``g_para_001258`` t0 (long_chau) — *"toi muon dc ho tro xac nhan      kNN out
      thoi gian cong tac tai cong ty"*, a request for a service-            of
      confirmation letter, was ENDED at ``T0_smalltalk`` with the           distribution
      greeting copy. Typed WITH diacritics the same request routes
      ``policy_question`` at 0.9894.
R-7   ``g_multi_000106`` t1 — the rewrite put the THREAD's subject where    fixed
      the employee's own belonged. A subtractive guard was implemented,      ADDITIVELY
      MEASURED on all 47 rewritten turns and rejected (it fires on 5, four   (see
      of them on artefact fragments); the same root cause is fixed by        kb_anaphora)
      retrieving on BOTH wordings instead.
====  ===================================================================  =========

Red when the fix is reverted:

* delete the ``distribution.comparable`` branch in ``kb_answer_router.decide_intent``
  ⇒ the unaccented request short-circuits to smalltalk again;
* make :func:`kb_intent_distribution.comparable` return ``True`` unconditionally
  ⇒ same;
* repoint ``kb_rewrite``'s gate patterns at a private copy ⇒ the one-home test fails;
* drop the anaphora stripping in :func:`kb_anaphora.own_subject` ⇒ the frame word
  "còn" is counted as the employee's subject;
* make :func:`kb_formulations.formulations` return only the rewrite ⇒ the additive
  fix for R-7 is gone.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from services.runtime.ai import kb_answer_router as router
from services.runtime.ai import kb_intent_distribution as distribution
from services.runtime.ai import kb_rewrite
from services.runtime.ai import kb_anaphora as anaphora

# ── measured in the api pod, tenant long_chau, 2026-10-17 (``_INTENT_SQL``) ──
#: The SAME request, typed two ways. The ranking between labels INVERTS on
#: diacritics alone, which is what makes the kNN label unusable for ending a turn.
UNACCENTED = "toi muon dc ho tro xac nhan thoi gian cong tac tai cong ty"
ACCENTED = "tôi muốn được hỗ trợ xác nhận thời gian công tác tại công ty"
MEASURED_UNACCENTED = {
    "smalltalk": 0.8800, "policy_question": 0.8426,
    "out_of_scope": 0.8331, "action:leave_request": 0.7962,
}
MEASURED_ACCENTED = {
    "policy_question": 0.9894, "action:leave_request": 0.9030,
    "smalltalk": 0.8381, "out_of_scope": 0.8186,
}


# ══════════════════════════════════════════════════════════════════════════
# R-6 — a turn-ending label needs an IN-DISTRIBUTION comparison
# ══════════════════════════════════════════════════════════════════════════


def test_the_measured_numbers_really_do_pass_the_old_short_circuit_rule():
    """The fixture is not a straw man: smalltalk cleared the bar AND the margin,
    so nothing weaker than a distribution rule could have stopped this turn."""
    score = MEASURED_UNACCENTED["smalltalk"]
    assert score >= router.TAU_SHORT_CIRCUIT
    assert score - MEASURED_UNACCENTED["policy_question"] >= router.SHORT_CIRCUIT_MARGIN


def test_an_unaccented_policy_request_is_no_longer_greeted():
    """``g_para_001258`` t0: the one turn of the run that ended at T0_smalltalk."""
    decision = router.decide_intent(MEASURED_UNACCENTED, question=UNACCENTED)
    assert decision.intent == router.INTENT_POLICY
    assert decision.path == "unaccented"


def test_the_same_request_with_diacritics_is_untouched():
    """The accented form never needed the rule — it routes on its own numbers."""
    decision = router.decide_intent(MEASURED_ACCENTED, question=ACCENTED)
    assert decision.intent == router.INTENT_POLICY
    assert decision.path == "knn"


def test_an_accented_out_of_scope_question_still_short_circuits():
    """The rule may not cost the classes that DO work: an accented out-of-scope
    question keeps its canned reply (measured bar/margin from
    ``test_kb_intent_routing``)."""
    decision = router.decide_intent(
        {"out_of_scope": 0.954, "smalltalk": 0.866, "policy_question": 0.832},
        question="hôm nay trời có mưa không")
    assert decision.intent == router.INTENT_OUT_OF_SCOPE
    assert decision.path == "knn"


@pytest.mark.parametrize("question", ["hello", "hi", "hi ad", "chao em", "ok"])
def test_an_unaccented_greeting_is_still_smalltalk(question):
    """The deterministic greeting guard runs BEFORE any similarity rule, so the
    distribution rule cannot cost a greeting its warm reply (R-8)."""
    decision = router.decide_intent(
        {"policy_question": 0.81, "smalltalk": 0.84}, question=question)
    assert decision.intent == router.INTENT_SMALLTALK
    assert decision.path == "greeting"


def test_a_pure_similarity_call_is_unchanged():
    """``decide_intent(best)`` with no question text — the shape the router's own
    unit tests use — must behave exactly as before: no question, no rule."""
    assert router.decide_intent({"smalltalk": 0.95, "policy_question": 0.80}).intent \
        == router.INTENT_SMALLTALK


@pytest.mark.parametrize("text,expected", [
    (ACCENTED, True), ("nghỉ phép năm", True), ("đi công tác", True),
    (UNACCENTED, False), ("nghi phep nam", False), ("reset password email", False),
    ("", True), ("123 456", True), ("?!", True),
])
def test_the_distribution_rule_is_alphabet_driven_not_a_word_list(text, expected):
    """``comparable`` is ``True`` for accented text and for text with no letters at
    all (nothing to judge); ``False`` only for letters without diacritics."""
    assert distribution.comparable(text) is expected


def test_d_is_a_diacritic_even_though_nfd_cannot_see_it():
    """"đ" carries no combining mark, so a pure NFD test would call "được" plain."""
    assert distribution.has_diacritics("duoc") is False
    assert distribution.has_diacritics("được") is True
    assert distribution.has_diacritics("dong") is False
    assert distribution.has_diacritics("đong") is True


# ══════════════════════════════════════════════════════════════════════════
# R-7 — the anaphoric vocabulary has ONE home (and why no subtractive guard)
# ══════════════════════════════════════════════════════════════════════════

#: ``g_multi_000106`` t1, verbatim from the golden set: the thread had settled
#: "thưởng gold tập thể" and this turn introduces "ecom".
ASKED_106 = "Còn cách tính thưởng ecom thì có khác không?"
HISTORY_106 = "Cách tính thưởng gold tập thể như thế nào?"
RETARGETED_106 = "Cách tính thưởng gold tập thể có khác không?"
#: ``g_multi_000160`` t3 — the same SHAPE with no defect: the rewrite grafts the
#: thread's subject correctly and only an artefact fragment ("xin") is absent.
ASKED_160 = "Còn cho em xin chi tiết số tiền thì có khác không?"
HISTORY_160 = "Em mới nghỉ thai sản đi làm lại, chế độ thế nào?"
RESOLVED_160 = ("Nếu em mới nghỉ thai sản đi làm lại thì chi tiết số tiền "
                "có khác không?")


def test_the_rewrite_gate_and_the_vocabulary_read_the_same_patterns():
    """ONE definition of "anaphoric frame": the standalone gate imports it back
    under its original private names, so the two readers cannot drift."""
    assert kb_rewrite._GATE_LEAD is anaphora.LEAD
    assert kb_rewrite._GATE_TRAIL is anaphora.TRAIL
    assert kb_rewrite._GATE_DEICTIC is anaphora.DEICTIC


def test_the_standalone_gate_is_unchanged_by_the_split():
    """Behaviour pinned on both sides of the gate's decision."""
    assert kb_rewrite.is_standalone_question("Nghỉ phép năm được bao nhiêu ngày") is True
    assert kb_rewrite.is_standalone_question("Vậy còn ngành Dược thì sao?") is False
    assert kb_rewrite.is_standalone_question("Quy trình này như thế nào ạ") is True


def test_the_frame_is_stripped_but_the_subject_is_kept():
    subject = anaphora.own_subject(ASKED_106)
    assert "ecom" in subject
    assert not subject.startswith("con ")
    assert "thi sao" not in anaphora.own_subject("Vậy còn khối Vaccine thì sao?")
    assert "vaccine" in anaphora.own_subject("Vậy còn khối Vaccine thì sao?")


def test_why_no_subtractive_rewrite_guard_ships(monkeypatch):
    """The measurement that rejected it, as an executable record (rules.md §13.3).

    A "every content word the employee introduced must survive" guard cannot tell
    the measured DEFECT from the measured NOISE: both drop exactly one token of a
    multi-token subject. Pinning this keeps a future attempt honest — if a guard is
    ever added, it must separate these two rows, not just the first.
    """
    from services.runtime.ai.kb_answer_router import _content_words

    def introduced_but_dropped(asked, rewritten, history):
        own = _content_words(anaphora.own_subject(asked)) - _content_words(history)
        return own - _content_words(rewritten)

    defect = introduced_but_dropped(ASKED_106, RETARGETED_106, HISTORY_106)
    noise = introduced_but_dropped(ASKED_160, RESOLVED_160, HISTORY_160)
    assert defect == {"ecom"}, "the real retarget"
    assert noise == {"xin"}, "an artefact fragment, NOT a subject"
    assert len(defect) == len(noise) == 1, "structurally identical at word level"
    # …and the rewrite stage therefore keeps APPLYING both (no outcome for it)
    assert not [o for o in kb_rewrite.OUTCOMES if "subject" in o]


def test_the_rewrite_stage_still_applies_a_resolved_follow_up(monkeypatch):
    """The R-29 path is untouched by this slice: a resolved follow-up is APPLIED.

    The adopted text is the frame-REPAIRED candidate since Stage-5 fix round 2
    (:mod:`kb_rewrite_standalone`) — the comparative tail has no referent once the
    thread is gone. Still ``APPLIED``, still every content word.
    """
    monkeypatch.setattr(kb_rewrite, "_complete", lambda **kw: RESOLVED_160)
    monkeypatch.setattr(kb_rewrite.rwcache, "ttl", lambda: 0)
    result = kb_rewrite.rewrite_question(
        question=ASKED_160, history=[{"role": "user", "content": HISTORY_160}],
        scopes=[], tenant_id="long_chau", conversation_id="kbc_t",
        turn_id="kbt_r7_160")
    assert result.outcome == kb_rewrite.OUTCOME_APPLIED
    assert result.standalone_question == (
        "Nếu em mới nghỉ thai sản đi làm lại thì chi tiết số tiền như thế nào?")


def test_a_retargeting_rewrite_no_longer_costs_the_turn_its_evidence(monkeypatch):
    """The ADDITIVE fix for the same root cause: whatever the rewrite says, the
    employee's own wording is still searched (:mod:`kb_formulations`)."""
    from services.runtime.ai import kb_formulations as formulations

    turn = SimpleNamespace(
        clean_question=ASKED_106, search_question=RETARGETED_106,
        standalone_question=RETARGETED_106, turn_id="kbt_r7_add")
    found = formulations.formulations(turn)
    assert found[0] == RETARGETED_106
    assert "ecom" in found[1], "the employee's subject still reaches retrieval"
