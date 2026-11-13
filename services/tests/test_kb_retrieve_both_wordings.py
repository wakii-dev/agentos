"""TD-0341 — T2 retrieves on BOTH the rewrite and the employee's own wording.

A rewrite can graft the previous turn's premise onto a follow-up that already named its
own subject; retrieving only on the rewrite then misses the passage the employee asked
about. Stage-level double: no DB, no embeddings.

kb-v2-port T-11 (R-4): the merge rule is v2's ``kb_formulations.widen`` — the primary
pool keeps its order (the evidence gate's ``hits[0]`` stays bit-identical) and the own
wording's passages are APPENDED. v3's re-sorting ``merge_formulation_hits`` is gone;
its lexical-support carry is pinned by ``test_kb_retrieval_merge``.
"""
from __future__ import annotations

from types import SimpleNamespace

from services.runtime.ai import kb_answer_stages as stages


def _hit(cid, score, fts=None):
    return {"chunk_id": cid, "score": score, "fts_rank": fts, "fts_score": None}


def _turn(standalone: str, clean: str, search: str):
    return SimpleNamespace(tenant_id="t", groups=[], roles=[], conn=None,
                           standalone_question=standalone, clean_question=clean,
                           search_question=search)


def _install(monkeypatch, by_query):
    from services.runtime.knowledge import search_tool

    calls = []

    def fake(*, principal, conn, query, scope_ids, top_n):
        calls.append(query)
        return list(by_query.get(query, []))

    monkeypatch.setattr(search_tool, "knowledge_search", fake)
    return calls


def test_a_rewritten_follow_up_also_searches_its_own_words(monkeypatch):
    calls = _install(monkeypatch, {
        "phép năm khối vaccine": [_hit(1, 0.03, 1)],
        "phép năm của cộng tác viên": [_hit(2, 0.05, 1), _hit(1, 0.01)],
    })
    turn = _turn("phép năm khối vaccine", "phép năm của cộng tác viên",
                 "phép năm khối vaccine")
    hits = stages.retrieve(turn, SimpleNamespace(scope=None), top_n=5)
    assert calls == ["phép năm khối vaccine", "phép năm của cộng tác viên"]
    assert [h["chunk_id"] for h in hits] == [1, 2]  # primary order kept, extras appended
    assert hits[0]["score"] == 0.03 and hits[0]["fts_rank"] == 1


def test_no_rewrite_searches_once(monkeypatch):
    calls = _install(monkeypatch, {"q": [_hit(1, 0.02, 1)]})
    hits = stages.retrieve(_turn("", "q", "q"), SimpleNamespace(scope=None), top_n=5)
    assert calls == ["q"] and [h["chunk_id"] for h in hits] == [1]

