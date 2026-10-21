"""T-9 / R-9 — the rewrite is ADDITIVE context, and it may not swap the question.

Pure unit tests: the rewrite model is the ``kb_rewrite._complete`` seam and the
rewrite cache is switched off by TTL, so no DB / endpoint / network is touched.

The defect being locked (conversation ``kbc_d4d8ca03fdea``, "#36", measured 3/628
turns carrying a ``standalone_question`` over 7 days on CI):

===========  ====================================================================
t1 (user)    "Thử việc có được nghỉ phép không?"  → abstained ("…chưa thấy chỗ nào
             nói rõ về **thử việc**")
t2 (user)    "tôi muốn nghỉ phép"  — complete, four words
t2 rewrite   **"Thử việc có được nghỉ phép không?"** — the PREVIOUS question,
             verbatim ⇒ the turn repeated t1's abstain. The same question asked in
             a one-turn thread was answered correctly, so the turn lost its answer
             ONLY because of the rewrite.
===========  ====================================================================

Two independent layers are tested, and each is proven RED when reverted:

1. the gate (:func:`kb_rewrite.is_standalone_question`) is now STRUCTURAL, so a
   complete four-word question never reaches the model at all — the old
   ``GATE_MIN_WORDS = 5`` word count is what sent it there;
2. the novelty rule (:func:`kb_anaphora.question_swapped`, read inside
   :func:`kb_rewrite.validate_rewrite`) rejects a candidate that merely ECHOES an
   earlier question, for the questions the gate deliberately lets through (a bare
   one-token follow-up). A rejection uses the RAW question — the pre-rewrite
   behaviour — and is NOT an ask-back.

What must stay untouched is tested too: ``g_multi_000106`` (a retargeted subject)
and ``g_multi_000160`` (a dropped artefact fragment "xin") are the two rows that
measured-and-rejected the subtractive word-level guard (``kb_anaphora`` header).
Both still APPLY. If a change makes either of them fire, the banned guard is back.
"""
from __future__ import annotations

import pathlib

import pytest

from services.runtime.ai import kb_anaphora as anaphora
from services.runtime.ai import kb_answer_stages as stages
from services.runtime.ai import kb_rewrite as rw
from services.runtime.ai import kb_rewrite_cache as rwcache
from services.runtime.ai.kb_scope import ScopeRow

# ── conversation #36, verbatim ───────────────────────────────────────────────
ASKED_36 = "tôi muốn nghỉ phép"
PRIOR_36 = "Thử việc có được nghỉ phép không?"
ABSTAIN_36 = ("Mình chưa thấy chỗ nào nói rõ về thử việc trong các văn bản "
              "hiện có nha.")
HISTORY_36 = [{"role": "user", "content": PRIOR_36},
              {"role": "assistant", "content": ABSTAIN_36}]
#: The gate's deliberate blind spot: one content token, no anaphoric marker. This
#: is the shape the novelty rule exists for — the thread really does complete it,
#: so the model is still asked, and the model may still answer with t1.
BARE_36 = "Lương?"

# ── the two rows that rejected the subtractive guard (golden 20261017) ───────
ASKED_106 = "Còn cách tính thưởng ecom thì có khác không?"
HISTORY_106 = "Cách tính thưởng gold tập thể như thế nào?"
RETARGETED_106 = "Cách tính thưởng gold tập thể có khác không?"
ASKED_160 = "Còn cho em xin chi tiết số tiền thì có khác không?"
HISTORY_160 = "Em mới nghỉ thai sản đi làm lại, chế độ thế nào?"
RESOLVED_160 = ("Nếu em mới nghỉ thai sản đi làm lại thì chi tiết số tiền "
                "có khác không?")

SCOPES = [ScopeRow(1, "fptshop", "ict", "FPTShop · ICT", ("ICT",))]


def _call(question, **over):
    """``rewrite_question`` on the #36 thread, cache off unless overridden."""
    kw = dict(question=question, history=HISTORY_36, scopes=[],
              tenant_id="long_chau", conversation_id="kbc_d4d8ca03fdea",
              turn_id="kbt_t9")
    kw.update(over)
    return rw.rewrite_question(**kw)


def _no_model(monkeypatch, why="the model must not be called"):
    monkeypatch.setattr(rw, "_complete", lambda **_: pytest.fail(why))


def _model_echoes_t1(monkeypatch):
    """The measured failure mode: the model answers with the PREVIOUS question."""
    calls: list[int] = []
    monkeypatch.setattr(rw, "_complete", lambda **_: calls.append(1) or PRIOR_36)
    monkeypatch.setattr(rwcache, "ttl", lambda: 0)
    return calls


# ══════════════════════════════════════════════════════════════════════════
# 1 · the gate is STRUCTURAL, not length-based (R-9 (1))
# ══════════════════════════════════════════════════════════════════════════


def test_the_complete_four_word_question_of_36_is_now_gated():
    """``GATE_MIN_WORDS = 5`` refused this question for being four words long.

    RED WHEN REVERTED: restore a word-count floor and this is ``False``, which is
    exactly how a complete question reached the rewrite model.
    """
    assert rw.is_standalone_question(ASKED_36) is True
    assert anaphora.has_frame(ASKED_36) is False
    assert not hasattr(rw, "GATE_MIN_WORDS"), "the length gate must be gone"


def test_the_gated_question_costs_no_model_call(monkeypatch):
    """The whole turn: #36's t2 never reaches the model, so it cannot be swapped."""
    _no_model(monkeypatch, "a self-contained question must not be rewritten")
    monkeypatch.setattr(rwcache, "redis_client", lambda: pytest.fail(
        "the gate must short-circuit before the cache"))

    out = _call(ASKED_36)
    assert out.outcome == rw.OUTCOME_GATED
    assert out.question == ASKED_36          # searched exactly as typed
    assert out.standalone_question == ""     # no rewrite line in the UI
    assert not out.needs_clarify


def test_structure_decides_the_gate_and_length_does_not():
    """A SHORTER question is gated while a LONGER one is not — so whatever the
    gate reads, it is not the word count."""
    short_complete = ASKED_36                                  # 4 words
    long_anaphoric = "thế nếu tôi đã có sổ BHXH thì thế nào ạ"  # 10 words
    assert len(short_complete.split()) < len(long_anaphoric.split())
    assert rw.is_standalone_question(short_complete) is True
    assert rw.is_standalone_question(long_anaphoric) is False


@pytest.mark.parametrize("question", [
    "vậy còn khối vaccine thì sao",      # LEAD + TRAIL
    "Vậy còn ngành Dược thì sao?",       # LEAD
    "còn cái đó thì sao",                # LEAD + DEICTIC
    "trường hợp đó thì tính sao",        # DEICTIC + TRAIL
    ASKED_106, ASKED_160,                # both golden rows open with "Còn…"
])
def test_an_anaphoric_follow_up_is_never_gated(question):
    assert anaphora.has_frame(question) is True
    assert rw.is_standalone_question(question) is False


def test_a_bare_one_token_follow_up_is_not_gated():
    """The floor the risk note asks for: "Vaccine?" carries no marker, but there
    is no subject to search either, so the thread must still be consulted."""
    assert anaphora.MIN_SUBJECT_TOKENS == 2
    assert rw.is_standalone_question("Vaccine?") is False
    assert rw.is_standalone_question(BARE_36) is False


def test_a_self_contained_interrogative_is_still_gated():
    """Behaviour pinned on both sides of the split (unchanged from T-6)."""
    assert rw.is_standalone_question("Nghỉ phép năm được bao nhiêu ngày") is True
    assert rw.is_standalone_question("Quy trình này như thế nào ạ") is True


# ══════════════════════════════════════════════════════════════════════════
# 2 · the novelty rule rejects a SWAP (R-9 (2))
# ══════════════════════════════════════════════════════════════════════════


def test_conversation_36_rewrite_is_rejected_as_a_question_swap():
    """The validator, on the real strings of ``kbc_d4d8ca03fdea``."""
    reasons = rw.validate_rewrite(
        PRIOR_36, question=ASKED_36, history_text=f"{PRIOR_36}\n{ABSTAIN_36}",
        scopes=[], prior_user_turns=[PRIOR_36])
    assert reasons == (rw.REASON_REWRITE_QUESTION_SWAP,)


def test_a_swap_discards_the_hypothesis_and_searches_the_raw_question(monkeypatch):
    """End to end on the gate's blind spot: a one-token follow-up DOES reach the
    model, the model answers with t1, and the turn still searches what was typed."""
    calls = _model_echoes_t1(monkeypatch)

    out = _call(BARE_36)
    assert calls == [1]                                   # the model WAS asked
    assert out.outcome == rw.OUTCOME_SWAP_REJECTED
    assert out.detail == (rw.REASON_REWRITE_QUESTION_SWAP,)
    assert out.question == BARE_36                        # raw question searched
    assert out.standalone_question == ""                  # nothing to show
    assert out.needs_clarify is False, "the employee's question was never unclear"


def test_removing_the_guard_brings_the_defect_straight_back(monkeypatch):
    """RED WHEN REVERTED, as a measurement: with the novelty rule disabled, the
    very same turn adopts the PREVIOUS question — which is the bug report."""
    _model_echoes_t1(monkeypatch)
    monkeypatch.setattr(anaphora, "question_swapped", lambda *a, **k: False)

    out = _call(BARE_36)
    assert out.outcome == rw.OUTCOME_APPLIED
    assert out.question == PRIOR_36
    assert out.standalone_question == PRIOR_36    # …the #36 defect, reproduced


def test_the_swap_outcome_is_a_bounded_metric_label():
    """``question_swap_rate`` is this label's share, so it must be a real label
    and not fold into ``other`` (R-10 label-space rule)."""
    assert rw.OUTCOME_SWAP_REJECTED in rw.OUTCOMES
    assert rw.OUTCOME_SWAP_REJECTED not in (rw.OUTCOME_INVALID, rw.OUTCOME_UNSURE)


def test_a_swapped_rewrite_is_never_cached(monkeypatch):
    """A rejected hypothesis must not be frozen in for the next identical turn."""
    store: dict[str, str] = {}

    class _Redis:
        def get(self, key):
            return store.get(key)

        def setex(self, key, ttl, val):
            store[key] = val

    monkeypatch.setattr(rw, "_complete", lambda **_: PRIOR_36)
    monkeypatch.setattr(rwcache, "redis_client", lambda: _Redis())
    monkeypatch.setattr(rwcache, "ttl", lambda: 3600)

    out = _call(BARE_36)
    assert out.outcome == rw.OUTCOME_SWAP_REJECTED
    assert store == {}


# ── each of the three conditions is load-bearing ─────────────────────────────


def test_condition_one_a_framed_follow_up_is_out_of_scope_of_the_rule():
    """This is what separates the rule from the REJECTED word-level guard: it
    only ever looks at questions that carried their own subject."""
    assert anaphora.question_swapped(
        RETARGETED_106, question=ASKED_106, prior_user_turns=[HISTORY_106]) is False
    assert anaphora.question_swapped(
        RESOLVED_160, question=ASKED_160, prior_user_turns=[HISTORY_160]) is False


def test_condition_two_a_candidate_that_is_not_an_earlier_question_passes():
    """A genuine resolution adds context instead of replacing the question."""
    resolved = "tôi muốn nghỉ phép thì thủ tục xin nghỉ ra sao"
    assert anaphora.question_swapped(
        resolved, question=ASKED_36, prior_user_turns=[PRIOR_36]) is False
    assert rw.validate_rewrite(resolved, question=ASKED_36, history_text=PRIOR_36,
                               scopes=[], prior_user_turns=[PRIOR_36]) == ()


def test_condition_three_a_surviving_subject_is_not_a_swap():
    """"Phép?" + t1 → t1 keeps the employee's only word, so returning t1 IS a
    resolution. Rejecting it would discard a good rewrite (the measured cost of
    the subtractive guard)."""
    assert anaphora.question_swapped(
        PRIOR_36, question="Phép?", prior_user_turns=[PRIOR_36]) is False


# ── R-37 / TD-0571 crossing the R-9 side: the bare-pronoun fix must not warp
#    the subject the swap rule's condition 3 reads ─────────────────────────────
HO_SO_Q = "Hồ sơ đăng ký người phụ thuộc gồm những gì?"


def test_a_ho_so_question_is_self_contained_not_a_framed_follow_up():
    """Before TD-0571, "Hồ sơ …" folded to "ho so …" and the bare arm ``ho`` made
    ``has_frame`` True ⇒ it was never gated, costing a model call on EVERY "hồ sơ"
    question. Now it is a complete, self-contained question.

    RED WHEN REVERTED: restore ``no|ho|chung`` in ``anaphora.DEICTIC`` and this is
    gated-False / framed-True again."""
    assert anaphora.has_frame(HO_SO_Q) is False
    assert anaphora.self_contained(HO_SO_Q) is True
    assert rw.is_standalone_question(HO_SO_Q) is True


def test_the_swap_rules_subject_is_not_mutilated_by_the_bare_arm():
    """Condition 3 of :func:`question_swapped` reads :func:`own_subject`; the old
    ``DEICTIC.sub`` deleted the ``ho`` of "hồ sơ", handing condition 3 a subject
    with a hole in it. The folded subject must now keep "ho so" whole."""
    subject = anaphora.own_subject(HO_SO_Q)
    assert "ho so" in subject and "   " not in subject
    # and because the subject is intact AND there is no frame, a candidate that
    # drops the subject is still correctly NOT reachable as a swap: condition 1
    # (no frame) holds, so the rule is free to inspect — a genuine echo would be
    # caught, a resolution that keeps "hồ sơ" would not.
    assert anaphora.question_swapped(
        "Hồ sơ đăng ký người phụ thuộc gồm những gì?",
        question=HO_SO_Q, prior_user_turns=[HO_SO_Q]) is False


def test_an_echo_is_recognised_by_overlap_not_only_byte_equality():
    """A re-punctuated / reordered copy of t1 is still t1."""
    near = "thử việc có được nghỉ phép không"      # no question mark
    assert anaphora.question_swapped(
        near, question=BARE_36, prior_user_turns=[PRIOR_36]) is True
    assert anaphora.SWAP_JACCARD_TAU == 0.9


def test_only_the_employees_own_turns_count_as_earlier_questions():
    """An assistant reply that quotes the question back is not a question asked."""
    rows = [{"role": "user", "content": PRIOR_36},
            {"role": "assistant", "content": f"Bạn hỏi: {PRIOR_36}"},
            {"role": "user", "content": "   "}]
    assert anaphora.prior_user_questions(rows) == (PRIOR_36,)


# ══════════════════════════════════════════════════════════════════════════
# 3 · the banned direction stays banned (R-9: "không quay lại hướng đó")
# ══════════════════════════════════════════════════════════════════════════


def test_the_retargeted_subject_of_106_is_still_applied(monkeypatch):
    """``g_multi_000106`` is a real defect — and it is NOT fixed here. It is fixed
    additively in :mod:`kb_formulations`. If this turns into a rejection, the
    word-level guard is back and good rewrites are being discarded again.

    The adopted TEXT is the frame-REPAIRED candidate since Stage-5 fix round 2
    (:mod:`kb_rewrite_standalone`): the comparative tail "có khác không?" has no
    referent once the thread is gone, and the composer abstained on it. Every
    content word still survives — that is what keeps this out of the banned
    direction (see ``test_kb_rewrite_standalone.py`` for the measurement).
    """
    monkeypatch.setattr(rw, "_complete", lambda **_: RETARGETED_106)
    monkeypatch.setattr(rwcache, "ttl", lambda: 0)

    out = _call(ASKED_106, history=[{"role": "user", "content": HISTORY_106}])
    assert out.outcome == rw.OUTCOME_APPLIED
    assert out.standalone_question == "Cách tính thưởng gold tập thể như thế nào?"


def test_g_multi_000160_is_not_touched_by_the_guard(monkeypatch):
    """The measured NOISE row: the rewrite drops the fragment "xin". Still APPLIED.

    Frame-repaired as above; the subject the rewrite resolved is untouched.
    """
    monkeypatch.setattr(rw, "_complete", lambda **_: RESOLVED_160)
    monkeypatch.setattr(rwcache, "ttl", lambda: 0)

    out = _call(ASKED_160, history=[{"role": "user", "content": HISTORY_160}])
    assert out.outcome == rw.OUTCOME_APPLIED
    assert out.standalone_question == (
        "Nếu em mới nghỉ thai sản đi làm lại thì chi tiết số tiền như thế nào?")


def test_no_outcome_is_about_a_dropped_subject():
    """There is still no word-level verdict in the label set (pinned by
    ``test_kb_golden90_answer_routing`` too — one rule, two readers)."""
    assert not [o for o in rw.OUTCOMES if "subject" in o]


# ══════════════════════════════════════════════════════════════════════════
# 4 · the rule cannot be skipped by a call site (fail-loud plumbing)
# ══════════════════════════════════════════════════════════════════════════


@pytest.mark.parametrize("module", [rw, stages])
def test_every_production_call_site_feeds_the_novelty_rule(module):
    """``prior_user_turns`` has a default (three existing callers), so the only
    thing stopping a silent skip is this contract test: EVERY production call to
    ``validate_rewrite`` must pass the employee's earlier questions."""
    source = pathlib.Path(module.__file__).read_text(encoding="utf-8")
    calls = source.count("validate_rewrite(")
    wired = source.count("prior_user_turns=")
    assert calls >= 1
    # one definition site in kb_rewrite does not count as a call
    expected = calls - (1 if module is rw else 0)
    assert wired >= expected, (
        f"{module.__name__}: {expected} call(s) to validate_rewrite but only "
        f"{wired} pass prior_user_turns")


def test_the_structural_rules_have_exactly_one_home():
    """The gate and the swap rule both read :mod:`kb_anaphora`, and the rewrite
    module keeps the same pattern objects (no second vocabulary)."""
    assert rw.is_standalone_question.__module__ == "services.runtime.ai.kb_rewrite"
    assert rw._GATE_LEAD is anaphora.LEAD
    assert rw._GATE_TRAIL is anaphora.TRAIL
    assert rw._GATE_DEICTIC is anaphora.DEICTIC
    assert anaphora.self_contained("x y") is True


# ── the in-process unit-switch resolver (``kb_answer_stages``) ───────────────
#: Two units so a bare "Còn <unit> thì sao?" has somewhere to switch FROM and TO.
SWITCH_SCOPES = [
    ScopeRow(1, "long_chau", "nha_thuoc", "Long Châu · Nhà thuốc", ("Nhà thuốc",)),
    ScopeRow(2, "long_chau", "ict", "Long Châu · ICT", ("ICT",)),
]
SWITCH_ROWS = [
    {"role": "user", "content": "Nhân viên Nhà thuốc nghỉ phép bao nhiêu?"},
    {"role": "assistant", "content": "Nhân viên Nhà thuốc được nghỉ 12 ngày."},
    {"role": "user", "content": "Còn ICT thì sao?"},      # last row = this turn
]


def _switch_turn(monkeypatch):
    from types import SimpleNamespace

    monkeypatch.setattr(stages, "_model_window", lambda _turn: list(SWITCH_ROWS))
    return SimpleNamespace(clean_question="Còn ICT thì sao?", turn_id="kbt_t9_sw")


def test_the_deterministic_unit_switch_is_not_mistaken_for_a_swap(monkeypatch):
    """A re-targeted prior question LOOKS like an earlier question — it is built
    from one — so the rule's first condition (no anaphoric frame) is what keeps
    this free path working. No model, no DB."""
    out = stages._local_unit_switch(_switch_turn(monkeypatch), SWITCH_SCOPES)
    assert out is not None
    assert out.outcome == rw.OUTCOME_APPLIED
    assert "ICT" in out.standalone_question
    assert "Nhà thuốc" not in out.standalone_question


def test_the_stages_call_site_really_consults_the_rule(monkeypatch):
    """Not just present in the source (see the contract test above) — LIVE: force a
    swap verdict and this path must discard its candidate too."""
    turn = _switch_turn(monkeypatch)
    monkeypatch.setattr(anaphora, "question_swapped", lambda *a, **k: True)
    assert stages._local_unit_switch(turn, SWITCH_SCOPES) is None
