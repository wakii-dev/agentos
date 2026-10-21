"""TD-0330 — RRF fusion never drops a leg's rank-1 hit (within the ``top_n`` cap).

A chunk only one leg ranks first scores 1/(k+1); chunks both legs rank mid-pool can sum
past it, so a lexical exact-match champion could fall out of ``top_n`` and the answer
composer never saw the best lexical evidence. Synthetic legs, no DB.
"""
from __future__ import annotations

from services.runtime.knowledge import hybrid


def _row(chunk_id: int, score: float = 0.5) -> dict:
    return {"chunk_id": chunk_id, "document_id": 1, "text": "t", "section_path": "",
            "page_from": None, "doc_code": None, "title": "", "effective_from": None,
            "effective_to": None, "leg_score": score}


def test_a_leg_champion_outranked_by_shared_hits_is_still_returned():
    shared = [_row(i) for i in (10, 11, 12)]
    vector = [_row(99)] + shared          # vector champion 99 seen by no other leg
    fts = [_row(77)] + shared             # lexical champion 77 seen by no other leg
    hits = hybrid._fuse(vector, fts, top_n=3)
    ids = [h["chunk_id"] for h in hits]
    assert len(ids) == 3                  # the top_n cap holds
    assert {99, 77} <= set(ids)           # both champions displaced the weakest shared hits
    assert ids[0] == 10                   # the fused best keeps its place
    scores = [h["score"] for h in hits]
    assert scores == sorted(scores, reverse=True)  # fused order kept


def test_no_extra_hit_when_champions_are_already_in_top_n():
    hits = hybrid._fuse([_row(1), _row(2)], [_row(1), _row(3)], top_n=2)
    assert [h["chunk_id"] for h in hits] == [1, 2]


def test_one_chunk_champion_of_both_legs_is_appended_once():
    shared = [_row(i) for i in (10, 11, 12)]
    hits = hybrid._fuse([_row(5)] + shared, [_row(5)] + shared, top_n=1)
    assert [h["chunk_id"] for h in hits] == [5]
