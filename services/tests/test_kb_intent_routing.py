"""Intent routing + FAQ selection regressions from the 2026-10-12 transcript.

Every test here is one of the REAL failures of conversation ``kbc_5f1e98406ed6``
(handoff ``docs/_handoff/kb-dialog-quality.md`` G4 + G5), pinned at the tier that
caused it. Grouped by root cause, not by question, so none of them can be made
green by a per-question shortcut:

====  ==================================================================  ========
G5-1  a vent ("kể anh 1 câu chuyện cười…, nay làm việc áp lực quá") was   exemplar
      refused with the "no document found" copy AND filed as a missing    class +
      document                                                            backlog
G5-2  "log nghỉ phép ở đâu em?" was refused as an unsupported ACTION,     exemplar
      although the KB answers it                                          class +
                                                                          mood rule
G5-3  "hoàng sa là của nước nào em" got the "no document found" copy and  bar +
      a backlog row                                                       backlog
G4    "nhân viên bình thường thì nhận lương ngày nào?" was served the     symmetric
      verbatim FAQ "Lương tính bao nhiêu ngày nếu sinh thường?"           overlap
====  ==================================================================  ========

The pure functions (:func:`decide_intent`, :func:`faq_hit_is_unambiguous`) are
tested directly with the similarities MEASURED on the real embedding model in the
api pod on 2026-10-12, so the suite needs no GPU and cannot drift with the model
while still describing the real failure. The DB-backed half (the backlog door,
the per-intent kNN SQL) runs on real Postgres.
"""
from __future__ import annotations

import pytest

from services.runtime.ai import kb_answer_router as router
from services.runtime.ai import kb_answer_store as store
from services.runtime.ai import kb_persona
from services.runtime.knowledge import intent_seed

TENANT = "long_chau"


# ── G5-1: a vent is smalltalk, and smalltalk is warm ─────────────────────────
# Similarities measured in the api pod, tenant fptshop, 2026-10-12.


def test_vent_without_the_exemplar_class_falls_through_to_retrieval():
    """BEFORE: the vent's best neighbours were all under the short-circuit bar."""
    measured_before = {"out_of_scope": 0.843, "smalltalk": 0.841, "policy_question": 0.837}
    decision = router.decide_intent(measured_before, question="kể anh 1 câu chuyện cười")
    assert decision.intent == router.INTENT_POLICY
    assert decision.path == "default"


def test_vent_routes_to_smalltalk_once_the_exemplar_class_exists():
    """AFTER: the venting exemplars lift smalltalk to 0.891 ⇒ it short-circuits."""
    measured_after = {"smalltalk": 0.891, "out_of_scope": 0.843, "policy_question": 0.837,
                      "action:leave_request": 0.827}
    decision = router.decide_intent(
        measured_after, question="kể anh 1 câu chuyện cười được không, nay làm việc áp lực quá")
    assert decision.intent == router.INTENT_SMALLTALK
    assert decision.path == "knn"


@pytest.mark.parametrize("question", [
    "nay làm việc áp lực quá",
    "công việc dạo này căng thẳng lắm",
    "mệt quá à em",
    "buồn quá không muốn làm gì",
    "chán quá em ơi",
])
def test_a_vent_gets_the_warm_smalltalk_copy(question):
    reply = kb_persona.smalltalk_reply(question)
    assert reply == kb_persona.SMALLTALK_VENTING_REPLY
    # It may offer the human channel, but it must invent NO fact and promise no doc.
    assert kb_persona.DEFAULT_CONTACT in reply
    assert "ghi lại" not in reply and "bổ sung tài liệu" not in reply


@pytest.mark.parametrize("question", [
    "xin chào em", "em là ai", "em giúp được gì",
])
def test_a_plain_greeting_still_gets_the_intro_copy(question):
    assert kb_persona.smalltalk_reply(question) == kb_persona.SMALLTALK_REPLY


@pytest.mark.parametrize("question", [
    "cảm ơn em nhé",        # the 2026-10-13 report
    "cảm ơn em nha",        # was asserted to get the INTRO by this very test
    "cám ơn nhiều nha",     # "cám"/"cảm" fold to the same marker
    "ok cảm ơn",
    "thanks nhé",
    "thank you em",
    "tks em",
    "thanh kiu em nhiều",
])
def test_a_closing_thanks_gets_the_thanks_copy_not_the_intro(question):
    """A thank-you is a CLOSING remark — introducing yourself to it is the defect.

    Until 2026-10-13 :func:`kb_persona.smalltalk_reply` had two classes (vent and
    intro), so every thank-you was answered with "Hiii, Tím đây nè 💜 Tím là trợ
    lý tra quy định…" — an introduction delivered as the other person says
    goodbye. It stayed green because the case below was parametrized into
    ``test_a_plain_greeting_still_gets_the_intro_copy`` above: the test asserted
    the defect. Red when :data:`kb_persona.THANKS_TERMS` is removed.
    """
    reply = kb_persona.smalltalk_reply(question)
    assert reply == kb_persona.SMALLTALK_THANKS_REPLY
    assert reply != kb_persona.SMALLTALK_REPLY
    # The load-bearing property: it does NOT re-introduce itself.
    assert "Tím là trợ lý" not in reply
    # …and it still leaves the door open, so a greeting+thanks loses nothing.
    assert "nhắn Tím" in reply


@pytest.mark.parametrize("question", [
    "cảm ơn em, nay mệt quá",
    "thanks em nhưng công việc dạo này căng thẳng lắm",
])
def test_a_vent_outranks_a_thanks(question):
    """Precedence pin: a low mood needs the human channel, not "có gì đâu"."""
    assert kb_persona.smalltalk_reply(question) == kb_persona.SMALLTALK_VENTING_REPLY


def test_the_three_smalltalk_classes_are_distinct_strings():
    """One picker, three outcomes — a collision would silently merge two classes."""
    replies = {kb_persona.SMALLTALK_REPLY, kb_persona.SMALLTALK_VENTING_REPLY,
               kb_persona.SMALLTALK_THANKS_REPLY}
    assert len(replies) == 3


def test_thanks_terms_never_leak_into_the_faq_opener_pools():
    """Same G2 guard as the mood words: a thanks marker is not a heavy topic."""
    for term in kb_persona.THANKS_TERMS:
        assert not kb_persona.is_sensitive(term)


def test_venting_terms_never_leak_into_the_faq_opener_pools():
    """G2 guard: a mood word must not trigger an EMPATHY opener on a procedure
    question — that mechanism stays :func:`kb_persona.is_sensitive`."""
    for term in kb_persona.LOW_MOOD_TERMS:
        assert not kb_persona.is_sensitive(term)


# ── G5-2: an informational procedure question is never an action ─────────────


def test_informational_leave_question_was_refused_as_an_action_before():
    """BEFORE: action 0.890 vs policy 0.869 — the 0.021 gap cleared the margin."""
    measured_before = {"action:leave_request": 0.890, "policy_question": 0.869,
                       "smalltalk": 0.814, "out_of_scope": 0.807}
    assert router.decide_intent(measured_before).intent == router.INTENT_ACTION_LEAVE


def test_informational_leave_question_routes_to_policy_after_the_exemplars():
    """AFTER (data): the informational exemplars put policy on top at 0.923."""
    measured_after = {"policy_question": 0.923, "action:leave_request": 0.890,
                      "smalltalk": 0.845, "out_of_scope": 0.813}
    decision = router.decide_intent(measured_after, question="log nghỉ phép ở đâu em ?")
    assert decision.intent == router.INTENT_POLICY


def test_an_informational_question_is_demoted_even_if_action_wins_on_similarity():
    """AFTER (deterministic): the mood rule holds when the corpus shifts the scores
    back — a WHERE/HOW question can never end the turn with "Tím chưa thực hiện
    được", because the embedding cannot separate two sentence moods that share
    every content word."""
    action_wins = {"action:leave_request": 0.95, "policy_question": 0.86}
    decision = router.decide_intent(action_wins, question="log nghỉ phép ở đâu em ?")
    assert decision.intent == router.INTENT_POLICY
    assert decision.path == "informational"


def test_a_genuine_action_request_still_reaches_the_action_tier():
    """The measured imperative request: action 0.967 vs policy 0.945. The mood rule
    must NOT swallow it, or the assistant would pretend to answer a write request."""
    measured = {"action:leave_request": 0.967, "policy_question": 0.945,
                "smalltalk": 0.858, "out_of_scope": 0.853}
    decision = router.decide_intent(
        measured, question="tạo đơn xin nghỉ phép giúp em với")
    assert decision.intent == router.INTENT_ACTION_LEAVE
    assert decision.path == "knn"


@pytest.mark.parametrize("question,informational", [
    ("log nghỉ phép ở đâu em ?", True),
    ("làm sao xin nghỉ phép", True),
    ("quy trình xin nghỉ phép thế nào", True),
    ("nộp đơn nghỉ phép cho ai", True),
    ("thủ tục nghỉ không lương gồm những gì", True),
    ("xem ngày phép còn lại ở đâu", True),
    ("tạo đơn xin nghỉ phép giúp em với", False),
    ("đăng ký nghỉ phép giúp tôi", False),
    ("huỷ đơn nghỉ phép của tôi", False),
    ("cho tôi xin nghỉ phép ngày mai", False),
    ("gửi đơn nghỉ không lương", False),
])
def test_informational_marker_set_separates_question_from_request(question, informational):
    assert router.asks_for_information(question) is informational


def test_the_informational_rule_only_touches_action_intents():
    """A smalltalk or out_of_scope hit is not an action, so the rule leaves it
    alone — otherwise "thời tiết hôm nay thế nào" would be forced into retrieval."""
    weather = {"out_of_scope": 0.93, "policy_question": 0.80}
    assert router.decide_intent(
        weather, question="thời tiết hôm nay thế nào").intent == router.INTENT_OUT_OF_SCOPE


# ── G5-3: why the out_of_scope bar did NOT move ─────────────────────────────


def test_the_short_circuit_bar_is_uniform_across_intents():
    """Two attempts at a lower ``out_of_scope`` bar were measured and REVERTED
    (see the comment above :data:`router.BACKLOG_INTENTS`): a flat 0.84, and 0.84
    paid for with a ≥ 0.04 margin. Both refused an answerable HR question. The bar
    stays uniform; this test is the tripwire against re-lowering it without
    repeating that measurement."""
    assert router.TAU_SHORT_CIRCUIT == 0.88
    assert router.SHORT_CIRCUIT_MARGIN == 0.02
    assert not hasattr(router, "TAU_SHORT_CIRCUIT_BY_INTENT")
    assert not hasattr(router, "TAU_SHORT_CIRCUIT_RELAXED")


def test_an_answerable_hr_question_is_never_refused_as_out_of_scope():
    """THE regression that killed the lower bar (caught by the synthetic gate,
    then confirmed on the production corpus): "khoán ăn trưa một suất là bao
    nhiêu" scores out_of_scope 0.855 — its nearest out-of-scope seed is "gợi ý
    quán ăn trưa gần đây" — against policy 0.842. It must go to retrieval."""
    measured = {"out_of_scope": 0.855, "policy_question": 0.842,
                "smalltalk": 0.838, "action:leave_request": 0.826}
    decision = router.decide_intent(
        measured, question="khoán ăn trưa một suất là bao nhiêu")
    assert decision.intent == router.INTENT_POLICY
    assert decision.path == "default"


def test_general_knowledge_degrades_to_retrieval_rather_than_mislabelling():
    """"hoàng sa là của nước nào em" reaches out_of_scope 0.849 once the
    general-knowledge exemplars exist (0.794 before) — a real improvement, but
    still under the bar, so the turn DEGRADES to retrieve-and-refuse instead of
    being labelled. Documented, not pretended: this class' real backstop is the
    content guard, which blocks that question 8/8 when the model is warm."""
    measured_after = {"out_of_scope": 0.849, "smalltalk": 0.814,
                      "policy_question": 0.807, "action:leave_request": 0.790}
    decision = router.decide_intent(measured_after, question="hoàng sa là của nước nào em")
    assert decision.intent == router.INTENT_POLICY
    assert decision.path == "default"


def test_a_clear_out_of_scope_question_still_short_circuits():
    """The class is not broken by keeping the bar: weather/sport sit far above it
    (measured 0.954 / 0.942 against the real corpus)."""
    for question, measured in (
        ("hôm nay trời có mưa không",
         {"out_of_scope": 0.954, "smalltalk": 0.866, "policy_question": 0.832}),
        ("tối nay đội nào thắng bóng đá",
         {"out_of_scope": 0.942, "smalltalk": 0.842, "policy_question": 0.826}),
    ):
        decision = router.decide_intent(measured, question=question)
        assert decision.intent == router.INTENT_OUT_OF_SCOPE
        assert decision.path == "knn"


def test_the_margin_protects_a_real_hr_question():
    """The bar is not what keeps answerable questions safe — the MARGIN over the
    best policy neighbour is."""
    real_hr = {"out_of_scope": 0.895, "policy_question": 0.890}
    decision = router.decide_intent(real_hr, question="chế độ thai sản thế nào")
    assert decision.intent == router.INTENT_POLICY
    assert decision.path == "default"


# ── the backlog door (applies to every non-knowledge refusal) ───────────────


def test_backlog_intents_are_only_the_knowledge_questions():
    assert router.BACKLOG_INTENTS == (router.INTENT_POLICY, router.INTENT_FAQ)
    for intent in router.SHORT_CIRCUIT_INTENTS:
        assert intent not in router.BACKLOG_INTENTS


@pytest.mark.parametrize("intent", [
    "smalltalk", "out_of_scope", "action:leave_request",
])
def test_a_non_knowledge_refusal_writes_no_backlog_row(pg_conn, intent):
    before = _backlog_count(pg_conn)
    assert store.log_unanswered(
        pg_conn, TENANT, question_redacted="kể anh 1 câu chuyện cười được không",
        reason="composer_no_answer", stopped_at_tier="T2", intent=intent) is None
    assert _backlog_count(pg_conn) == before


@pytest.mark.parametrize("intent", ["policy_question", "faq"])
def test_an_unanswered_knowledge_question_is_still_filed(pg_conn, intent):
    before = _backlog_count(pg_conn)
    row_id = store.log_unanswered(
        pg_conn, TENANT, question_redacted="chế độ thai sản bao nhiêu ngày",
        reason="evidence_below_threshold", stopped_at_tier="T1_gate", intent=intent)
    assert row_id is not None
    assert _backlog_count(pg_conn) == before + 1


def test_the_backlog_door_requires_an_intent(pg_conn):
    """Omission must be a TypeError, not a silent write: a new tier cannot opt out
    of the rule by forgetting the argument."""
    with pytest.raises(TypeError):
        store.log_unanswered(pg_conn, TENANT, question_redacted="x",
                             reason="r", stopped_at_tier="T2")


def _backlog_count(conn) -> int:
    with conn.cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM kb_unanswered WHERE tenant_id = %s",
                    (TENANT,))
        return int(cur.fetchone()["n"])


# ── G4 / TD-0323: symmetric FAQ overlap ─────────────────────────────────────

#: The real pair, verbatim from the 2026-10-12 transcript and from kb_faq id 2103.
TRAP_QUESTION = "nhân viên bình thường thì nhận lương ngày nào?"
TRAP_FAQ = "Lương tính bao nhiêu ngày nếu sinh thường?"


def test_the_wrong_faq_is_no_longer_served_verbatim():
    rows = [{"id": 2103, "question": TRAP_FAQ, "answer": "… * 5 ngày nếu sinh thường",
             "sim": 0.923}]
    assert router.faq_hit_is_unambiguous(TRAP_QUESTION, rows) is False


def test_the_old_asymmetric_ratio_is_what_let_it_through():
    """Why it passed: 3 shared words / 7 FAQ words = 0.43 ≥ the old 0.34 bar, even
    though "thường" matched "bình thường" against "sinh thường" (childbirth)."""
    asked = router._content_words(TRAP_QUESTION)
    faq = router._content_words(TRAP_FAQ)
    assert len(asked & faq) == 3
    assert len(asked & faq) / len(faq) >= 0.34          # the old, asymmetric rule
    assert router.faq_overlap(TRAP_QUESTION, TRAP_FAQ) < router.FAQ_MIN_OVERLAP


def test_overlap_is_symmetric():
    a, b = "nghỉ phép năm được mấy ngày", "số ngày nghỉ phép năm của nhân viên"
    assert router.faq_overlap(a, b) == router.faq_overlap(b, a)


def test_an_exact_question_always_passes_the_overlap_gate():
    """The primary recall leg: a published FAQ asked in its own words must still be
    served at T1 (measured self-recall unchanged at 94.0% over 2352 FAQs)."""
    for question in (TRAP_FAQ, "Nhân viên gửi đơn xin nghỉ phép cho ai?",
                     "Đường link để tạo đơn nghỉ phép là gì?"):
        assert router.faq_overlap(question, question) == 1.0
        rows = [{"id": 1, "question": question, "answer": "x", "sim": 0.99}]
        assert router.faq_hit_is_unambiguous(question, rows) is True


def test_a_close_paraphrase_still_passes():
    rows = [{"id": 1, "question": "Nhân viên được nghỉ phép năm bao nhiêu ngày?",
             "answer": "12 ngày", "sim": 0.95}]
    assert router.faq_hit_is_unambiguous(
        "nhân viên được nghỉ phép năm mấy ngày", rows) is True


def test_overlap_is_skipped_when_either_side_has_no_content_word():
    assert router.faq_overlap("", "Lương trả ngày nào?") == 0.0
    assert router.faq_overlap("Lương trả ngày nào?", "") == 0.0
    # An FAQ question made entirely of stop-words cannot gate anything, so the
    # margin check alone decides (unchanged behaviour).
    rows = [{"id": 1, "question": "là gì thì sao", "answer": "x", "sim": 0.99}]
    assert router.faq_hit_is_unambiguous("chế độ thai sản", rows) is True


def test_the_runner_up_margin_rule_is_unchanged():
    rows = [{"id": 1, "question": "Lương trả vào ngày nào trong tháng?",
             "answer": "ngày 15", "sim": 0.930},
            {"id": 2, "question": "Lương trả vào ngày nào nếu trùng lễ?",
             "answer": "ngày làm việc liền trước", "sim": 0.925}]
    assert router.faq_hit_is_unambiguous("lương trả vào ngày nào trong tháng", rows) is False


# ── the per-intent kNN contract (class imbalance) ───────────────────────────


def _unit_vector(dim: int, hot: int, weight: float = 1.0) -> list[float]:
    """A vector pointing at axis ``hot`` — cosine distance is then fully
    controlled by which axis each row uses, so the test geometry is exact."""
    vec = [0.0] * dim
    vec[hot] = weight
    return vec


def _put_example(conn, tenant, intent, text, vec):
    with conn.cursor() as cur:
        cur.execute(
            "INSERT INTO kb_intent_example (tenant_id, intent, text, origin, embedding) "
            "VALUES (%s, %s, %s, 'seed', %s::vector) "
            "ON CONFLICT (tenant_id, intent, text) DO NOTHING",
            (tenant, intent, text, "[" + ",".join(str(float(v)) for v in vec) + "]"))


def test_every_intent_is_scored_whatever_the_class_balance(pg_conn):
    """``kb_intent_example`` is imbalanced by construction — ``policy_question``
    grows with the corpus (measured 2026-10-12: 1575/2536 rows) while the
    minority intents stay at 8-12. A GLOBAL top-k therefore returned only
    ``policy_question`` rows and left the minority intents unscored, which both
    hides a correct minority label and makes the short-circuit margin compare
    against a missing policy score. One row PER INTENT is the contract."""
    dim = 768
    tenant = "intent_balance_probe"
    for i in range(12):                       # a dense majority class
        _put_example(pg_conn, tenant, "policy_question", f"policy {i}",
                     _unit_vector(dim, 0))
    _put_example(pg_conn, tenant, "smalltalk", "chào", _unit_vector(dim, 1))
    _put_example(pg_conn, tenant, "out_of_scope", "thời tiết", _unit_vector(dim, 2))
    _put_example(pg_conn, tenant, "action:leave_request", "tạo đơn",
                 _unit_vector(dim, 3))
    pg_conn.commit()

    # Query AT the majority class' own vector: the 12 nearest rows are all
    # policy_question, so a global LIMIT k can only ever see that one label.
    with pg_conn.cursor() as cur:
        cur.execute(router._INTENT_SQL, {
            "tenant": tenant,
            "qvec": router._vector_literal(_unit_vector(dim, 0)),
            # R-15: the probe is driven by the closed LABEL SET, one lateral ANN
            # query per label, so no label can be crowded out by a bigger one.
            "intents": list(router.INTENTS),
        })
        rows = [dict(r) for r in cur.fetchall()]

    by_intent = {str(r["intent"]): float(r["sim"]) for r in rows}
    assert set(by_intent) == {"policy_question", "smalltalk", "out_of_scope",
                              "action:leave_request"}
    assert len(rows) == len(by_intent), "exactly one row per intent"
    assert by_intent["policy_question"] == pytest.approx(1.0, abs=1e-5)
    # ... and the minority intents are scored LOW, not missing — which is what
    # keeps both the winner choice and the margin honest.
    for intent in ("smalltalk", "out_of_scope", "action:leave_request"):
        assert by_intent[intent] < 0.5


def test_a_missing_policy_score_would_make_the_margin_fail_unsafe():
    """Why the SQL contract matters to the DECISION: when ``policy_question`` is
    absent from the map the margin is computed against -1.0, so ANY short-circuit
    intent above its bar wins and an answerable question is refused."""
    without_policy = {"out_of_scope": 0.90}
    assert router.decide_intent(without_policy).intent == router.INTENT_OUT_OF_SCOPE
    # With the real policy neighbour present, the same turn goes to retrieval.
    with_policy = {"out_of_scope": 0.90, "policy_question": 0.89}
    assert router.decide_intent(with_policy).intent == router.INTENT_POLICY


# ── R-15: the folded lane, pure half (the pg half is test_kb_intent_folded_schema) ──


def test_the_folded_lane_restores_the_t0_tier_for_a_retrievable_label():
    """TD-0468's real cost: an unaccented question was scored across surfaces, so no
    label reached ``TAU_INTENT`` and the turn left T0 by DEFAULT. On the folded lane
    the score is a real one and ``policy_question`` is a ``knn`` decision."""
    unaccented = "muc ho tro xang xe luan chuyen la bao nhieu"
    cross_surface = {"policy_question": 0.74, "smalltalk": 0.71}   # noise
    assert router.decide_intent(cross_surface, question=unaccented).path == "default"
    same_surface = {"policy_question": 0.93, "smalltalk": 0.70}
    decision = router.decide_intent(same_surface, question=unaccented, folded=True)
    assert decision.intent == router.INTENT_POLICY and decision.path == "knn"


def test_the_folded_lane_still_withholds_every_short_circuit_tier():
    """Kept deliberately (spec T-6): folding makes the ranking meaningful, not
    CALIBRATED, and these tiers have no verifier behind them. The same numbers on an
    ACCENTED question do short-circuit — the withhold is about the SURFACE, not about
    distrusting the folded lane wholesale."""
    scores = {"smalltalk": 0.95, "policy_question": 0.80}
    withheld = router.decide_intent(scores, question="toi met qua em oi", folded=True)
    assert withheld.intent == router.INTENT_POLICY and withheld.path == "unaccented"
    assert router.decide_intent(scores, question="tôi mệt quá em ơi").intent == \
        router.INTENT_SMALLTALK


# ── case 5: a self-contained question must carry NO topic over ──────────────


def test_a_self_contained_question_skips_the_rewrite_entirely():
    """2026-10-12, conversation ``kbc_5f1e98406ed6``: "ngày mấy nhận lương em?"
    (asked right after two resignation turns) was answered only about employees who
    had RESIGNED. The rewrite was ruled out as the cause — the deterministic gate
    classifies the question as self-contained, so no model call is made and
    ``standalone_question`` stays empty (confirmed NULL on the real assistant row).
    Whatever carried "nghỉ việc" into that answer was RETRIEVAL, not the rewrite;
    this test keeps the rewrite side of that conclusion true."""
    from services.runtime.ai import kb_rewrite

    assert kb_rewrite.is_standalone_question("ngày mấy nhận lương em?") is True
    # ... while a genuine follow-up still goes to the rewriter.
    assert kb_rewrite.is_standalone_question(
        "còn nhân viên bình thường thì nhận lương ngày nào em?") is False
    assert kb_rewrite.is_standalone_question("vậy còn thai sản thì sao") is False


def test_the_gate_outcome_is_not_an_applied_rewrite():
    """A gated question is used RAW downstream: no ``standalone_question``, so no
    topic from the thread can reach retrieval through the rewrite."""
    from services.runtime.ai import kb_rewrite

    result = kb_rewrite.Rewrite(question="ngày mấy nhận lương em?",
                                outcome=kb_rewrite.OUTCOME_GATED)
    assert result.standalone_question == ""
    assert result.needs_clarify is False


# ── the exemplar data itself ─────────────────────────────────────────────────


def test_every_seeded_label_is_a_router_label():
    for intent in intent_seed.SEED_EXAMPLES:
        assert intent in router.INTENTS


def test_the_failing_questions_are_not_seeded_verbatim():
    """The 2026-10-12 questions are the TESTS, not the exemplars: a seed copied
    from the transcript would make this suite green while leaving the CLASS
    broken (rules.md §3.2 "no per-case")."""
    seeded = {text.lower() for texts in intent_seed.SEED_EXAMPLES.values()
              for text in texts}
    for question in ("kể anh 1 câu chuyện cười được không, nay làm việc áp lực quá",
                     "log nghỉ phép ở đâu em ?", "hoàng sa là của nước nào em",
                     "hoàng sa là của nước nào"):
        assert question not in seeded
        assert not any("hoàng sa" in text or "hoang sa" in text for text in seeded)


def test_each_class_the_transcript_broke_has_exemplars():
    smalltalk = intent_seed.SEED_EXAMPLES["smalltalk"]
    assert any(kb_persona.smalltalk_reply(text) == kb_persona.SMALLTALK_VENTING_REPLY
               for text in smalltalk), "no venting exemplar in the smalltalk class"
    informational = intent_seed.SEED_EXAMPLES["policy_question"]
    assert informational and all(
        router.asks_for_information(text) for text in informational), \
        "the policy_question seeds must be informational phrasings"
    actions = intent_seed.SEED_EXAMPLES["action:leave_request"]
    assert not any(router.asks_for_information(text) for text in actions), \
        "an action exemplar that reads as a question would re-break G5-2"


# ── the follow-up regression: formulation order at T1 ───────────────────────
#
# Golden 20261012-dialog-mt150c vs the pre-rewrite baseline tmp/base-mt150 lost 8
# turns of key facts and gained 0. Six were follow-ups whose REWRITE grafted the
# previous turn's premise onto a question that already carried its own subject;
# the other two were the guard's "Em đang bận" (infra). Every (question, FAQ,
# similarity, Jaccard) quadruple below was MEASURED in the api pod on 2026-10-13
# with the real embedding model and the real ``_FAQ_SQL`` — see
# docs/_handoff/kb-alpha-release-stage-1-R-done.md §1.
#
# The rule under test is ORDER, not a threshold: the gate values are untouched.

#: label → the turn, verbatim, with the FAQ leg's MEASURED top-2 for each
#: formulation: ``(faq_id, faq_question, similarity)``. ``right`` is the FAQ the
#: golden's key facts live in. Nothing here is invented — every row is what
#: ``_FAQ_SQL`` returned in the api pod on 2026-10-13.
FOLLOWUP_CASES = {
    # g_multi_000088 / g_multi_000223 — the rewrite SERVED the previous turn's FAQ
    "dossier": {
        "asked": "Vậy còn hồ sơ nhân viên bao gồm những thì sao?",
        "rewritten": "Vậy hồ sơ nhân viên bao gồm những gì khi Sổ hộ khẩu (SHK) của "
                     "gia đình đã bị cơ quan công an thu hồi?",
        "raw_rows": [(2535, "Hồ sơ nhân viên bao gồm những giấy tờ gì?", 0.935),
                     (953, "Trường hợp chưa có bằng THPT và đang chờ cấp bằng, nhân "
                           "viên cần chuẩn bị gì?", 0.870)],
        "rewrite_rows": [(2534, "Sổ hộ khẩu (SHK) của gia đình tôi đã bị cơ quan công "
                                "an thu hồi thì cần giấy tờ thay thế?", 0.940),
                         (2535, "Hồ sơ nhân viên bao gồm những giấy tờ gì?", 0.883)],
        "right": 2535,
    },
    # g_multi_000434 — the rewrite was BLOCKED (margin 0.005) and the turn abstained
    "union": {
        "asked": "Còn chế độ 1/6 hoặc Trung thu các thì có khác không?",
        "rewritten": "Chế độ 1/6 hoặc Trung thu có khác gì so với chế độ công đoàn "
                     "(ốm đau, thai sản, kết hôn…) của công ty không?",
        "raw_rows": [(2485, "Chế độ 1/6 hoặc Trung thu các con được gì", 0.943),
                     (2486, "Chế độ 8/3 hoặc 20/10 được gì", 0.856)],
        "rewrite_rows": [(2499, "Tôi muốn hưởng chế độ công đoàn (ốm đau, thai sản, "
                                "kết hôn…) của công ty thì làm thế nào?", 0.916),
                         (2485, "Chế độ 1/6 hoặc Trung thu các con được gì", 0.911)],
        "right": 2485,
    },
    # g_multi_000537 — same shape; the premise came from a laptop-purchase turn
    "gtgc": {
        "asked": "Thế nếu những trường hợp nào phải ngưng giảm thì thế nào ạ?",
        "rewritten": "Những trường hợp nào phải ngưng giảm khi mua máy tính xách tay "
                     "theo chính sách của Công ty?",
        "raw_rows": [(2742, "Những trường hợp nào phải ngưng giảm trừ gia cảnh "
                            "(GTGC)?", 0.887),
                     (1535, "Các trường hợp khác không thuộc đối tượng được xử lý thế "
                            "nào?", 0.866)],
        "rewrite_rows": [(2740, "Tôi muốn mua máy tính xách tay giảm giá thì làm "
                                "sao?", 0.930),
                         (2307, "Điều kiện giá bán để được áp dụng chính sách giảm "
                                "giá máy tính là gì?", 0.914)],
        "right": 2742,
    },
}


def _faq_row(faq, *, answer=""):
    """One ``_FAQ_SQL`` row. Answers differ per FAQ by default, because the gate
    SKIPS the margin check when the runner-up says the same thing — a shared
    placeholder would silently disable half the rule under test."""
    faq_id, question, sim = faq
    return {"id": faq_id, "question": question,
            "answer": answer or f"nội dung của FAQ {faq_id}", "sim": sim,
            "source_document_id": None, "doc_code": None, "title": "",
            "section_path": "", "effective_from": None, "faq_effective_from": None,
            "owner_contact": "", "scope_ids": None, "answer_spans": None}


class _FaqConn:
    """Stands in for the pooled connection: returns the rows the real ``_FAQ_SQL``
    returned in the pod, keyed by the question vector the caller passes.

    Since ADR-0067 a read ALSO resolves the reader's visible tenant set
    (``tenant_scope.visible_tenants``), so the double answers that connection's two
    other statements too — the ``pg_attribute`` catalog probe ("has this cluster the
    ``parent_slug`` column?") and the ancestor walk. These cases are single-tenant,
    so the walk returns no ancestors, i.e. ``visible == [tenant]`` — exactly the
    pre-ADR-0067 tenant set, which is why the measured rows below still apply.
    ``tenant_lookups`` records the resolution so a test can assert the router really
    asked instead of hardcoding a tenant.
    """

    def __init__(self, rows_by_question):
        self.rows_by_question = rows_by_question
        self.asked: list[str] = []
        self.tenant_lookups: list[str] = []
        self._rows: list = []
        self._one = None

    def cursor(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False

    def execute(self, _sql, params):
        if "column" in params:                      # catalog probe: column present?
            self._rows, self._one = [], {"present": 1}
            return
        if "max_depth" in params:                   # ancestor walk: none in these cases
            self.tenant_lookups.append(str(params.get("tenant") or ""))
            self._rows, self._one = [], None
            return
        question = params["qvec"]          # the fake embedder returns the text
        self.asked.append(question)
        self._rows = self.rows_by_question.get(question, [])
        self._one = self._rows[0] if self._rows else None

    def fetchall(self):
        return self._rows

    def fetchone(self):
        return self._one


@pytest.fixture()
def text_as_vector(monkeypatch):
    """Embed = identity, so ``_FaqConn`` can key its measured rows by question text.
    Without this a probe would get NO rows and every assertion of "refused" would
    pass for the wrong reason."""
    monkeypatch.setattr(router, "embed_question", lambda text: text)
    monkeypatch.setattr(router, "_vector_literal", lambda vector: str(vector))


@pytest.fixture()
def faq_formulation_probe(text_as_vector):
    """``find_faq_for_turn`` wired to the rows measured in the api pod."""

    def probe(case):
        spec = FOLLOWUP_CASES[case]
        conn = _FaqConn({
            spec["asked"]: [_faq_row(r) for r in spec["raw_rows"]],
            spec["rewritten"]: [_faq_row(r) for r in spec["rewrite_rows"]],
        })
        hit = router.find_faq_for_turn(
            conn, TENANT,
            formulations=((spec["asked"], None), (spec["rewritten"], None)),
            groups=[], roles=[])
        return hit, conn

    return probe


@pytest.mark.parametrize("case", sorted(FOLLOWUP_CASES))
def test_the_employees_own_wording_answers_the_follow_up(case, faq_formulation_probe):
    """The regression: each of these turns answered at T1 before the rewrite stage
    existed, then went to T2 (abstained) or served the previous turn's FAQ."""
    hit, _conn = faq_formulation_probe(case)
    assert hit is not None, "the turn abstained although the KB answers it"
    assert hit.id == FOLLOWUP_CASES[case]["right"]
    assert hit.matched_question == FOLLOWUP_CASES[case]["asked"]


@pytest.mark.parametrize("case", sorted(FOLLOWUP_CASES))
def test_the_rewrite_is_never_the_first_formulation_tried(case, faq_formulation_probe):
    """ORDER is the fix: the rewrite is a hypothesis, the employee's words are not."""
    _hit, conn = faq_formulation_probe(case)
    assert conn.asked[0] == FOLLOWUP_CASES[case]["asked"]


def test_the_rewrite_still_answers_when_the_raw_words_find_nothing(text_as_vector):
    """g_multi_000404 / 000608: a TRUNCATED follow-up ("… khi giới thì sao?") is
    blocked on the raw words and only the rewrite reaches the FAQ. Measured in the
    pod: raw margin 0.017 < 0.02 ⇒ blocked, rewrite sim 0.925 ⇒ served."""
    asked = "Vậy còn quyền lợi của nhân viên khi giới thì sao?"
    rewritten = "Quyền lợi của nhân viên khi giới thiệu ứng viên là gì?"
    served = (2772, "Quyền lợi của nhân viên khi giới thiệu nội bộ cụ thể như thế nào?",
              0.925)
    conn = _FaqConn({
        asked: [_faq_row((2772, served[1], 0.890)),
                _faq_row((1739, "Công ty có chính sách phân biệt đối xử…", 0.873))],
        rewritten: [_faq_row(served),
                    _faq_row((2771, "Em muốn giới thiệu ứng viên thì gửi về đâu ạ?",
                              0.868))],
    })
    hit = router.find_faq_for_turn(conn, TENANT,
                                   formulations=((asked, None), (rewritten, None)),
                                   groups=[], roles=[])
    assert hit is not None and hit.id == 2772
    assert hit.matched_question == rewritten
    assert conn.asked == [asked, rewritten], "both formulations must be offered"


def test_a_turn_without_a_rewrite_runs_exactly_one_query(monkeypatch, text_as_vector):
    """Cost guard: the two formulations fold to one question, and the caller's
    precomputed vector is reused (no second embedding, no second query)."""
    embedded: list[str] = []
    monkeypatch.setattr(router, "embed_question",
                        lambda text: embedded.append(text) or text)
    question = "Nhân viên gửi đơn xin nghỉ phép cho ai?"
    conn = _FaqConn({"VECTOR": [_faq_row((11, question, 0.97))]})
    hit = router.find_faq_for_turn(
        conn, TENANT,
        formulations=((question, "VECTOR"), (question, "VECTOR")),
        groups=[], roles=[])
    assert hit is not None and hit.id == 11
    assert conn.asked == ["VECTOR"], "a non-follow-up must cost ONE FAQ query"
    assert embedded == [], "the caller's vector must be reused"


def test_the_faq_leg_resolves_the_visible_tenant_set(text_as_vector):
    """ADR-0067 boundary: the serving predicate is bound from
    ``tenant_scope.visible_tenants(conn, tenant)``, not from a hardcoded slug — so
    a holding-company FAQ can reach a subsidiary. RED if ``find_faq`` goes back to
    binding a single tenant (nothing asks the connection about ancestry).

    The cross-tenant OUTCOMES are proven on real PG in
    ``test_kb_faq_evidence.py``; this only pins that the resolution happens.
    """
    question = "Nhân viên gửi đơn xin nghỉ phép cho ai?"
    conn = _FaqConn({question: [_faq_row((11, question, 0.97))]})
    assert router.find_faq(conn, TENANT, question, groups=[], roles=[],
                           question_text=question) is not None
    assert conn.tenant_lookups == [TENANT]


def test_every_formulation_faces_the_same_unchanged_gate(text_as_vector):
    """Recall comes from more formulations, never from a softer gate: a candidate
    that fails the T1 gate must be refused no matter which formulation found it."""
    asked = "Vậy còn hồ sơ nhân viên bao gồm những thì sao?"
    trap = _faq_row((2103, TRAP_FAQ, 0.923))      # the TD-0323 pair, still blocked
    conn = _FaqConn({asked: [trap], TRAP_QUESTION: [trap]})
    assert router.find_faq_for_turn(
        conn, TENANT, formulations=((TRAP_QUESTION, None), (asked, None)),
        groups=[], roles=[]) is None
    # below TAU_FAQ is still below TAU_FAQ, whoever asks
    low = _faq_row((2558, "Đường link để tạo đơn nghỉ phép là gì?", 0.851))
    conn = _FaqConn({"log nghỉ phép ở đâu em ?": [low]})
    assert router.find_faq_for_turn(
        conn, TENANT, formulations=(("log nghỉ phép ở đâu em ?", None),),
        groups=[], roles=[]) is None


def test_an_empty_or_repeated_formulation_is_skipped(text_as_vector):
    question = "Nghỉ việc cần thủ tục gì?"
    conn = _FaqConn({question: [_faq_row((2565, question, 0.955))]})
    hit = router.find_faq_for_turn(
        conn, TENANT,
        formulations=(("", None), ("   ", None), (question, None), (question, None)),
        groups=[], roles=[])
    assert hit is not None and hit.id == 2565
    assert conn.asked == [question]
