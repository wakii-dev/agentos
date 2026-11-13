"""R-2 — evidence ADMISSION: which retrieved passages may ground an answer.

Spec ``kb-quality-wave-2`` R-2 (N2 / E-6). Pure unit tests: the whole rule is a
function of a list of hit dicts, so ``vector_only_top_hit_is_admitted`` is a real
red-when-removed test rather than an end-to-end approximation — revert
:func:`kb_evidence_admit.admit` to the pre-wave rule
(``fts_rank is not None or faq_pinned``) and it fails.

Why no PG: admission never reads the database. The cascade-level behaviour is
covered by ``test_kb_answer_cascade.py``; this file pins the RULE.
"""
from __future__ import annotations

import pytest

from services.runtime.ai import kb_evidence_admit as admit


def _hit(chunk_id: int, **kwargs) -> dict:
    """One retrieval hit in the shape ``hybrid._fuse`` emits."""
    hit = {
        "chunk_id": chunk_id,
        "document_id": kwargs.pop("document_id", 100),
        "score": kwargs.pop("score", 1.0 / 61),
        "fts_rank": None,
        "vector_rank": None,
        "vector_score": None,
        "text": kwargs.pop("text", "nội dung đoạn văn"),
    }
    hit.update(kwargs)
    return hit


@pytest.fixture
def semantic(monkeypatch) -> None:
    """A SEMANTIC embedding backend — the only lane where a vector similarity
    means anything (see ``kb_evidence_admit.SEMANTIC_BACKENDS``)."""
    monkeypatch.setattr("services.api.config.get_embedding_backend", lambda: "local")


# ── the defect E-6 ───────────────────────────────────────────────────────────


def test_vector_only_top_hit_is_admitted(semantic):
    """R-2 red-when-removed. E-6: 8 real turns refused with ``no_lexical_support``
    while carrying ``top_score = 1/61`` — the vector leg had ranked the right
    passage FIRST and the old one-line rule threw it away because the employee did
    not use the document's own words."""
    top = _hit(1, vector_rank=1, vector_score=0.90)

    assert [h["chunk_id"] for h in admit.admit([top])] == [1]


def test_the_old_rule_would_have_refused_that_turn(semantic):
    """Pins WHY the fix is needed: under the pre-wave rule the same pool is empty,
    which is the refusal E-6 measured."""
    top = _hit(1, vector_rank=1, vector_score=0.90)

    old = [h for h in [top] if h.get("fts_rank") is not None or h.get("faq_pinned")]
    assert old == []
    assert admit.admit([top])  # the wave-2 rule keeps it


# ── the three hard caps (R-2 "trần cứng") ────────────────────────────────────


def test_a_deep_vector_rank_is_not_admitted(semantic):
    """Rank cap: the vector leg returns its whole top-k by construction, so a
    passage far down it is the tail of the pool, not evidence."""
    deep = _hit(1, vector_rank=admit.VECTOR_ONLY_MAX_RANK + 1, vector_score=0.95)

    assert admit.admit([deep]) == []


def test_a_dissimilar_vector_hit_is_not_admitted(semantic):
    """Similarity cap: rank alone is meaningless — the rank-1 of an unanswerable
    question is simply whatever was least far away."""
    weak = _hit(1, vector_rank=1, vector_score=admit.VECTOR_ONLY_MIN_SIMILARITY - 0.01)

    assert admit.admit([weak]) == []


def test_at_most_a_bounded_number_of_vector_only_hits_is_admitted(semantic):
    """Count cap: widening is bounded whatever the pool looks like, so an
    unanswerable question can never fill the composer's context with neighbours."""
    pool = [_hit(i, vector_rank=1, vector_score=0.95) for i in range(1, 6)]

    assert len(admit.admit(pool)) == admit.VECTOR_ONLY_MAX_KEPT


def test_a_hit_without_a_vector_score_is_not_admitted(semantic):
    """No reported similarity ⇒ no evidence of similarity. Fail-safe, not fail-open."""
    assert admit.admit([_hit(1, vector_rank=1)]) == []


# ── the non-semantic lane (ADR-0048 cost property) ───────────────────────────


def test_a_non_semantic_backend_admits_no_vector_only_hit(monkeypatch):
    """The ``mock`` backend is hash-based and NOT semantic: measured 2026-10-16 it
    returns cosine 0.71–0.81 for completely unrelated text, so no bar separates
    relevant from irrelevant there.

    Admitting on that signal would send every unanswerable question to the
    composer and break ADR-0048's ``llm_calls_on_refusals = 0`` cost property, so
    the whole widening is off unless the vectors mean something.
    """
    monkeypatch.setattr("services.api.config.get_embedding_backend", lambda: "mock")
    top = _hit(1, vector_rank=1, vector_score=0.95)

    assert admit.admit([top]) == []
    assert admit.semantic_vectors() is False


def test_an_unknown_backend_does_not_widen(monkeypatch):
    """Fail-safe: a backend we cannot read is never assumed to be semantic."""
    def boom() -> str:
        raise RuntimeError("config unavailable")

    monkeypatch.setattr("services.api.config.get_embedding_backend", boom)

    assert admit.semantic_vectors() is False
    assert admit.admit([_hit(1, vector_rank=1, vector_score=0.99)]) == []


# ── monotonicity: the rule may only ever ADD ─────────────────────────────────


def test_admission_never_drops_a_lexically_supported_hit(semantic):
    """The wave-2 rule is MONOTONE over the old one. If this ever fails, the fix
    has started REMOVING evidence, which no later stage can put back."""
    pool = [
        _hit(1, fts_rank=1),
        _hit(2, faq_pinned=True),
        _hit(3, vector_rank=2, vector_score=0.10),          # noise, dropped
        _hit(4, fts_rank=7, vector_rank=1, vector_score=0.9),
    ]
    old = {h["chunk_id"] for h in pool
           if h.get("fts_rank") is not None or h.get("faq_pinned")}

    kept = {h["chunk_id"] for h in admit.admit(pool)}
    assert old <= kept
    assert kept == {1, 2, 4}


def test_the_pools_own_order_is_preserved(semantic):
    """Admission filters, it never re-ranks: the fused order is the caller's."""
    pool = [_hit(3, fts_rank=1), _hit(1, fts_rank=2), _hit(2, fts_rank=3)]

    assert [h["chunk_id"] for h in admit.admit(pool)] == [3, 1, 2]


def test_a_faq_pin_is_support_a_human_signed(semantic):
    """A reviewer-approved pin counts as support with no lexical overlap at all
    (``kb_faq_evidence.pinned_hits``) — unchanged by this wave."""
    assert len(admit.admit([_hit(1, faq_pinned=True)])) == 1


# ── the gate door ────────────────────────────────────────────────────────────


class _Turn:
    """Minimal stand-in for ``KbTurn`` (the door reads two attributes)."""

    def __init__(self, question: str = "nghỉ phép năm được mấy ngày") -> None:
        self.turn_id = "kbt_test"
        self.search_question = question
        self._kb_history_rows: list[dict] = []
        self._kb_topic_anchor = False  # computed: no anchor


def test_an_empty_pool_reports_no_reason(semantic):
    """"Retrieval returned nothing" is the caller's own branch (scope resolution
    reports it); reporting it here too would file two backlog rows for one turn."""
    got = admit.candidates(_Turn(), [])

    assert got.hits == [] and got.reason is None


def test_a_pool_with_no_admissible_passage_refuses_with_the_legacy_reason(semantic):
    """The reason code is unchanged from before the wave, so the ``kb_unanswered``
    rows stay comparable across the migration."""
    got = admit.candidates(_Turn(), [_hit(1, vector_rank=9, vector_score=0.1)])

    assert got.hits == []
    assert got.reason == admit.REASON_NO_LEXICAL_SUPPORT == "no_lexical_support"


def test_an_admissible_pool_passes_through_unchanged(semantic):
    """No anchor (a first turn) ⇒ the door is a pass-through."""
    pool = [_hit(1, fts_rank=1), _hit(2, fts_rank=2)]

    got = admit.candidates(_Turn(), pool)
    assert [h["chunk_id"] for h in got.hits] == [1, 2]
    assert got.reason is None
