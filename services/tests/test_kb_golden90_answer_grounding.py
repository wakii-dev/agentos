"""Golden ≥90 — R-3: a FAQ that loses the T1 TIE-BREAK still GROUNDS T2.

D-4 already turns a merely RELATED published FAQ into evidence (its source section
is pinned into the T2 pool, the composer writes the answer, the deterministic
verifier proves every figure). On CI that detour turned out to be unreachable for a
whole class of turns, because it sits BEHIND the T1 admission gate: when
``faq_hit_is_unambiguous`` fails, ``find_faq`` returns ``None`` and the FAQ
contributes nothing at all — not even its location.

Measured in the api pod on golden ``20261017-ci-restore-s200t`` ("answer-match" =
4-gram coverage of the expected answer by the FAQ's own approved answer, so 1.00
means "this is the right FAQ"):

====================  =====  ======  ========  ==================  ============
turn                  FAQ    sim     margin    gate_unambiguous    answer-match
====================  =====  ======  ========  ==================  ============
``g_multi_000405`` t2 2466   0.876   0.008     False               **1.00**
``g_multi_000712`` t2 2600   0.891   0.003     False               **1.00**
====================  =====  ======  ========  ==================  ============

For ``g_multi_000405`` t2 the pin is the ONLY route to that answer: the retrieved
pool covers 0.00 of it, the pinned section covers 1.00.

**No threshold moves.** ``TAU_FAQ`` is unchanged, the verbatim path is unchanged
(gate AND ``TAU_FAQ_NEAR_EXACT`` on top), and the RELEVANCE half of the gate
(``FAQ_MIN_OVERLAP``, TD-0323) still applies to grounding — only the WHICH-of-two
``FAQ_MARGIN`` tie-break, which was measured for verbatim precision, does not.

Red when the fix is reverted:

* make :func:`kb_faq_gate.faq_hit_is_relevant` an alias of
  ``faq_hit_is_unambiguous`` ⇒ the margin-tied FAQ pins nothing again;
* drop the second (grounding) lookup in :func:`kb_faq_grounding.faq_for_turn` ⇒ same;
* let ``for_grounding`` skip the OVERLAP half as well ⇒
  ``…a_different_subject_is_still_not_evidence`` admits the TD-0323 trap.
"""
from __future__ import annotations

import json
from types import SimpleNamespace

from services.runtime.ai import kb_answer_router as router
from services.runtime.ai import kb_answer_stages as stages
from services.runtime.ai import kb_faq_evidence as evidence
from services.runtime.ai import kb_faq_gate as gate
from services.runtime.ai import kb_faq_grounding as grounding
from services.runtime.ai import kb_answer_store as kbstore
from services.runtime.ai.gateway import capture_spec_policy
from services.runtime.ai.chat_turn_redaction import TurnRedaction
from services.runtime.ai.kb_answer_frames import KbTurn
from services.runtime.knowledge.ingest import _embed_text
from services.tests.test_kb_faq_evidence import (
    ASKED_FAR,
    ASKED_RELATED,
    FAQ_Q,
    GROUPS,
    ROLES,
    TENANT,
    USER,
    _faq,
    _ingest,
    _section_of,
)

#: The two CI turns above, as the shape the gate sees: one row per FAQ, different
#: answers, similarities a hair apart.
MARGIN_TIED = [
    {"sim": 0.876, "question": FAQ_Q, "matched_text": FAQ_Q,
     "answer": "Nhân viên được nghỉ 12 ngày phép mỗi năm."},
    {"sim": 0.868, "question": "Nghỉ phép năm tính thế nào?",
     "matched_text": "Nghỉ phép năm tính thế nào?",
     "answer": "Phép năm được cộng dồn theo thâm niên."},
]


# ══════════════════════════════════════════════════════════════════════════
# the gate's two halves measure two different things
# ══════════════════════════════════════════════════════════════════════════


def test_the_fixture_reproduces_the_ci_tie_break():
    assert MARGIN_TIED[0]["sim"] - MARGIN_TIED[1]["sim"] < router.FAQ_MARGIN
    assert gate.margin_is_clear(MARGIN_TIED) is False
    # …and it is ONLY the margin that fails: the subject matches.
    assert gate.overlap_is_sufficient(FAQ_Q, MARGIN_TIED) is True


def test_a_margin_tied_faq_may_not_be_served_verbatim():
    """The TD-0323 safety is untouched: ambiguity still blocks the verbatim tier,
    where there is no verifier behind the answer."""
    assert gate.faq_hit_is_unambiguous(FAQ_Q, MARGIN_TIED) is False


def test_a_margin_tied_faq_may_still_be_evidence():
    """R-3: "which of two approved answers did you mean" is fatal for quoting one
    and benign for looking at the section both of them point into."""
    assert gate.faq_hit_is_relevant(FAQ_Q, MARGIN_TIED) is True


def test_a_different_subject_is_still_not_evidence():
    """The RELEVANCE half stays on both paths — the TD-0323 trap
    ("nhân viên bình thường … lương ngày nào" vs "… nếu sinh thường") must not
    become a pinning mechanism."""
    far = [{"sim": 0.95, "question": FAQ_Q, "matched_text": FAQ_Q, "answer": "x"}]
    assert router.faq_overlap(ASKED_FAR, FAQ_Q) < router.FAQ_MIN_OVERLAP
    assert gate.faq_hit_is_relevant(ASKED_FAR, far) is False
    assert gate.faq_hit_is_unambiguous(ASKED_FAR, far) is False


def test_the_unchanged_gate_is_exactly_both_halves():
    """One definition, so the verbatim bar cannot drift away from its two parts."""
    for rows, question in ((MARGIN_TIED, FAQ_Q), (MARGIN_TIED, ASKED_FAR)):
        assert gate.faq_hit_is_unambiguous(question, rows) is (
            gate.margin_is_clear(rows) and gate.overlap_is_sufficient(question, rows))


# ══════════════════════════════════════════════════════════════════════════
# the wiring, on real Postgres
# ══════════════════════════════════════════════════════════════════════════


def _two_faqs_one_section(conn) -> dict:
    """Two published FAQs, same source section, DIFFERENT answers, both embedded as
    ``ASKED_RELATED`` — cosine 1.0 each, so the margin is 0.000 (the CI shape) while
    the content-word overlap stays above ``FAQ_MIN_OVERLAP``."""
    doc = _ingest(conn, TENANT)
    section_id, chunk_id = _section_of(conn, doc["document_id"], "12 ngày phép")
    first = _faq(conn, TENANT, question=FAQ_Q, embed_as=ASKED_RELATED,
                 document_id=doc["document_id"], section_id=section_id,
                 scope_ids=[doc["scope_id"]])
    second = _faq(conn, TENANT, question="Nghỉ phép năm được mấy ngày nghỉ bù?",
                  embed_as=ASKED_RELATED, document_id=doc["document_id"],
                  section_id=section_id, scope_ids=[doc["scope_id"]],
                  span="Phép năm được cộng dồn theo thâm niên.")
    return {**doc, "section_id": section_id, "chunk_id": chunk_id,
            "faq_ids": (first, second)}


def _turn_for(conn, question: str) -> KbTurn:
    cid = kbstore.create_conversation(conn, TENANT, USER, title="")
    return KbTurn(
        conn=conn, tenant_id=TENANT, user_sub=USER, conversation_id=cid,
        question=question, clean_question=question, groups=list(GROUPS),
        roles=list(ROLES), turn_id="kbt_g90_r3", locale="vi",
        red=TurnRedaction(capture_spec_policy(), TENANT), started=0.0)


def test_the_tie_break_really_blocks_the_verbatim_lookup(pg_conn):
    """Baseline for the test below: with the gate ON, this turn finds NO FAQ."""
    _two_faqs_one_section(pg_conn)
    vector = _embed_text(ASKED_RELATED, kind="query")
    assert router.find_faq(pg_conn, TENANT, vector, groups=GROUPS, roles=ROLES,
                           question_text=ASKED_RELATED) is None


def test_a_margin_tied_faq_is_pinned_as_evidence_instead(pg_conn):
    """R-3 end to end: the FAQ may not answer, so its SECTION joins the pool."""
    fx = _two_faqs_one_section(pg_conn)
    turn = _turn_for(pg_conn, ASKED_RELATED)
    vector = _embed_text(ASKED_RELATED, kind="query")

    served = grounding.faq_for_turn(turn, vector, scope_ids=None)

    assert served is None, "a tie-broken FAQ must never be served verbatim"
    parked = evidence.pinned_faq(turn)
    assert parked is not None, "it must still ground T2"
    assert parked.id in fx["faq_ids"]
    assert parked.section_id == fx["section_id"]

    hits = stages.retrieve(turn, SimpleNamespace(scope=None), top_n=5)
    pinned = [h for h in hits if h.get("faq_pinned")]
    assert pinned, "the pinned section must reach the composer's pool"
    assert pinned[0]["chunk_id"] == fx["chunk_id"]
    # provenance is visible, and the ACL/scope labels travel with it
    assert pinned[0]["faq_pinned"] == parked.id
    assert pinned[0]["tenant_id"] == TENANT
    assert pinned[0]["scope_ids"] == [fx["scope_id"]]


def test_an_off_subject_faq_is_not_pinned(pg_conn):
    """The relevance half, wired: ``ASKED_FAR`` fails ``FAQ_MIN_OVERLAP`` on both
    paths, so the turn carries no FAQ evidence at all (TD-0323 preserved)."""
    _two_faqs_one_section(pg_conn)
    turn = _turn_for(pg_conn, ASKED_FAR)

    served = grounding.faq_for_turn(
        turn, _embed_text(ASKED_FAR, kind="query"), scope_ids=None)

    assert served is None
    assert evidence.pinned_faq(turn) is None
    hits = stages.retrieve(turn, SimpleNamespace(scope=None), top_n=5)
    assert not [h for h in hits if h.get("faq_pinned")]


def test_grounding_costs_no_extra_embedding(pg_conn, monkeypatch):
    """Both lookups reuse ONE set of vectors: the turn must not pay an embedding
    per formulation per lookup."""
    _two_faqs_one_section(pg_conn)
    turn = _turn_for(pg_conn, ASKED_RELATED)
    calls: list[str] = []
    real = router.embed_question
    monkeypatch.setattr(router, "embed_question",
                        lambda text: (calls.append(text), real(text))[1])

    grounding.faq_for_turn(turn, _embed_text(ASKED_RELATED, kind="query"),
                           scope_ids=None)

    # ``search_question`` == the employee's wording here, so ZERO extra embeddings.
    assert calls == [], f"unexpected embeddings: {calls}"
    assert evidence.pinned_faq(turn) is not None, "and the pin still happened"
