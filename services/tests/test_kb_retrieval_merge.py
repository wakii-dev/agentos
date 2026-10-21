"""kb-v2-port T-6 (R-4) — the three-way retrieval merge, pinned where v2 and v3 meet.

v2 (``a51e47ba``) and v3 fixed the same symptoms independently; each test below is RED
when the merged rule is reverted to either side alone:

* leg champions (v3 TD-0330) re-applied on v2's fusion — after tenant precedence
  (ADR-0067 D-2), before the rerank tail (v2 R-1);
* ``kb_formulations.append_new`` (v2) keeps lexical support found by the employee's
  own wording (v3 TD-0341) without reordering the primary pool;
* the shorthand-source counter is declared once (``ai.metrics``) and re-bound by
  ``kb_query_norm``; ``kb_topic_closure`` does not import the FAQ-evidence layer.

Synthetic rows, no DB (the PG cases live in ``test_kb_tenant_scope.py``).
"""
from __future__ import annotations

from services.runtime.ai import kb_formulations, kb_query_norm, kb_topic_closure
from services.runtime.ai import metrics as ai_metrics
from services.runtime.knowledge import _hybrid_fuse, hybrid


def _row(chunk_id: int, *, tenant: str = "child", code: str | None = None) -> dict:
    return {"chunk_id": chunk_id, "document_id": chunk_id, "text": "t", "section_path": "",
            "page_from": None, "doc_code": code, "title": "", "tenant_id": tenant,
            "effective_from": None, "effective_to": None, "leg_score": 0.5}


# ── leg champions × precedence × rerank ─────────────────────────────────────


def test_a_champion_dropped_by_precedence_stays_dropped():
    """The parent's copy of a doc_code the child also publishes is the vector champion;
    D-2 drops it, and the champion rule must not put it back (visibility first)."""
    parent_champ = _row(99, tenant="parent", code="QD-1")
    shared = [_row(i) for i in (10, 11, 12)] + [_row(13, code="QD-1")]
    vector = [parent_champ] + shared
    fts = list(shared)
    hits = hybrid._fuse(vector, fts, top_n=3, home_tenant="child",
                        visible=["child", "parent"])
    assert 99 not in [h["chunk_id"] for h in hits]
    assert len(hits) == 3


def test_the_reranker_sees_the_champion_inside_its_cut(monkeypatch):
    """Champions are applied BEFORE the rerank tail: what the reranker receives already
    holds each leg's rank-1 inside the first ``top_n``."""
    seen: list[list[int]] = []

    def capture(ordered, *, query_text):
        seen.append([h["chunk_id"] for h in ordered])
        return ordered

    monkeypatch.setattr(_hybrid_fuse, "_rerank_tail", capture)
    shared = [_row(i) for i in (10, 11, 12)]
    hits = hybrid._fuse([_row(99)] + shared, [_row(77)] + shared, top_n=3, query_text="q")
    assert {77, 99} <= set(seen[0][:3])
    assert set(seen[0]) == {10, 11, 12, 77, 99}, "displaced hits stay in the tail"
    assert {77, 99} <= {h["chunk_id"] for h in hits}


def test_the_reranker_has_the_last_word_on_order(monkeypatch):
    monkeypatch.setattr(_hybrid_fuse, "_rerank_tail",
                        lambda ordered, *, query_text: list(reversed(ordered)))
    shared = [_row(i) for i in (10, 11, 12)]
    hits = hybrid._fuse(shared, shared, top_n=2, query_text="q")
    assert [h["chunk_id"] for h in hits] == [12, 11]


# ── formulations: v2 append + v3 lexical support ────────────────────────────


def _hit(cid: int, score: float, fts: int | None = None) -> dict:
    return {"chunk_id": cid, "score": score, "fts_rank": fts, "fts_score": None}


def test_lexical_support_from_the_employees_wording_is_kept():
    primary = [_hit(1, 0.05)]
    merged = kb_formulations.append_new(primary, [_hit(1, 0.02, fts=3)])
    assert merged[0]["score"] == 0.05, "the primary measurement is what the gate reads"
    assert merged[0]["fts_rank"] == 3
    assert primary[0]["fts_rank"] is None, "the caller's pool is never mutated"


def test_the_primary_pool_keeps_its_order_and_extras_are_appended():
    merged = kb_formulations.append_new([_hit(1, 0.03, fts=1)],
                                        [_hit(2, 0.05, fts=1), _hit(1, 0.01)])
    assert [h["chunk_id"] for h in merged] == [1, 2]
    assert merged[0]["fts_rank"] == 1 and merged[0]["score"] == 0.03


def test_an_existing_lexical_rank_is_never_overwritten():
    merged = kb_formulations.append_new([_hit(1, 0.05, fts=2)], [_hit(1, 0.02, fts=7)])
    assert merged[0]["fts_rank"] == 2


# ── declared once / no upward import ────────────────────────────────────────


def test_the_shorthand_source_counter_is_the_one_declared_in_ai_metrics():
    assert kb_query_norm.SHORTHAND_SOURCE is ai_metrics.KB_SHORTHAND_SOURCE


def test_topic_closure_does_not_import_the_faq_evidence_layer():
    assert "faq_evidence" not in vars(kb_topic_closure)
