"""The rerank tier at its INSERTION POINT in ``hybrid._fuse`` (kb-v2-port T-6, R-4/R-5).

Ported from v2 ``test_kb_rerank.py`` (``TestTheInsertionPoint`` + the fuse-level part
of ``TestTheBudget``); the tier itself (wire, degrade, config, metrics) is tested by
T-8 at :func:`rerank.rerank_hits`. Red when removed: drop the rerank step from
``_fuse`` (or cut before it) and ``test_the_tier_reranks_before_the_cut`` fails while
its control stays green; move precedence after the tier and
``test_tenant_precedence_still_wins_over_the_rerank`` fails. Champions (TD-0330) run
before the tier and do not change these pools (each leg's rank-1 is already in the cut).
No model, no network, no DB: the ``mock`` backend is deterministic.
"""
from __future__ import annotations

import pytest

from services.runtime.knowledge import hybrid, rerank


@pytest.fixture(autouse=True)
def _rerank_env(monkeypatch):
    """Every test starts from the production default (tier OFF) and a cold cache."""
    for key in ("AGENTOS_RERANK_BACKEND", "AGENTOS_RERANK_BASE_URL",
                "AGENTOS_RERANK_MODEL", "AGENTOS_RERANK_TOP_K",
                "AGENTOS_RERANK_TIMEOUT_S", "AGENTOS_RERANK_MAX_DOC_CHARS"):
        monkeypatch.delenv(key, raising=False)
    rerank.reset_provider_cache()
    yield
    rerank.reset_provider_cache()


def _row(chunk_id: int, text: str, score: float = 0.1, *,
         doc_code: str | None = None, tenant: str = "fptshop") -> dict:
    """A leg row in the shape ``hybrid._row_to_hit`` consumes."""
    return {"chunk_id": chunk_id, "document_id": chunk_id, "text": text,
            "section_path": "", "page_from": None, "doc_code": doc_code,
            "title": "", "tenant_id": tenant, "effective_from": None,
            "effective_to": None, "leg_score": score}


# The question and a pool built from the real benchmark's failure shape: several
# look-alike passages of the SAME tenant rank ahead of the one that answers, which
# the lexical leg ranked last on cover density (benchmark group `wrong_source`,
# 16 of 105 graded turns).
QUESTION = "nghỉ phép năm được bao nhiêu ngày"
_ANSWER_TEXT = "Chế độ nghỉ phép năm: nhân viên được nghỉ phép năm 12 ngày mỗi năm"
_DECOYS = (
    "Quy định đồng phục: nhân viên shop mặc đồng phục theo mẫu",
    "Nghỉ không lương: thủ tục xin nghỉ không lương tại cửa hàng",
    "Quy định chấm công: nhân viên chấm công mỗi ngày",
    "Chế độ bảo hiểm: nhân viên tham gia bảo hiểm theo luật",
    "Quy định công tác: nhân viên đi công tác được thanh toán",
)


def _pool_with_the_answer_last():
    """``(vector_rows, fts_rows)`` where the answering chunk is fused rank 6."""
    fts_rows = [_row(i + 1, text, score=0.9 - i * 0.1)
                for i, text in enumerate(_DECOYS)]
    fts_rows.append(_row(99, _ANSWER_TEXT, score=0.01))
    return [], fts_rows


class TestTheInsertionPoint:
    """R-1: the tier runs on the fused pool, before the ``top_n`` cut."""

    def test_the_tier_reranks_before_the_cut(self, monkeypatch):
        """THE red-when-removed test: fused rank 6 reaches a top-5 answer."""
        monkeypatch.setenv("AGENTOS_RERANK_BACKEND", "mock")
        vector_rows, fts_rows = _pool_with_the_answer_last()
        hits = hybrid._fuse(vector_rows, fts_rows, top_n=5, query_text=QUESTION)
        assert [h["chunk_id"] for h in hits][:1] == [99], (
            "the passage that answers the question must be reranked to the front")
        assert len(hits) == 5
        assert hits[0][rerank.SCORE_KEY] > hits[1][rerank.SCORE_KEY]
        assert hits[0][rerank.RANK_KEY] == 1

    def test_with_the_backend_off_the_same_pool_loses_the_answer(self):
        """The control that makes the test above meaningful (tier OFF = today)."""
        vector_rows, fts_rows = _pool_with_the_answer_last()
        hits = hybrid._fuse(vector_rows, fts_rows, top_n=5, query_text=QUESTION)
        assert 99 not in [h["chunk_id"] for h in hits]
        assert all(rerank.SCORE_KEY not in h for h in hits)

    def test_the_fused_order_is_unchanged_when_the_tier_is_off(self):
        """Byte-identical to pre-R-1: same ids, same order, no extra keys."""
        vector_rows, fts_rows = _pool_with_the_answer_last()
        off = hybrid._fuse(vector_rows, fts_rows, top_n=6, query_text=QUESTION)
        assert [h["chunk_id"] for h in off] == [1, 2, 3, 4, 5, 99]

    def test_tenant_precedence_still_wins_over_the_rerank(self, monkeypatch):
        """Precedence is a VISIBILITY rule (ADR-0067 D-2) and runs first: the parent
        copy is dropped before the tier sees it, even though it would score best."""
        monkeypatch.setenv("AGENTOS_RERANK_BACKEND", "mock")
        own = _row(1, "Chế độ nghỉ phép năm của công ty con: 14 ngày",
                   score=0.2, doc_code="QD-01", tenant="long_chau")
        parent = _row(2, _ANSWER_TEXT, score=0.9, doc_code="QD-01", tenant="frt")
        hits = hybrid._fuse([], [parent, own], top_n=5, home_tenant="long_chau",
                            visible=["long_chau", "frt"], query_text=QUESTION)
        assert [h["chunk_id"] for h in hits] == [1]

    def test_the_question_is_required_for_the_tier_to_run(self, monkeypatch):
        """No query text (an internal/bare pool fetch) ⇒ nothing to rerank against."""
        monkeypatch.setenv("AGENTOS_RERANK_BACKEND", "mock")
        vector_rows, fts_rows = _pool_with_the_answer_last()
        hits = hybrid._fuse(vector_rows, fts_rows, top_n=5, query_text="")
        assert 99 not in [h["chunk_id"] for h in hits]


class TestTheBudget:
    """D-1: at most ``AGENTOS_RERANK_TOP_K`` candidates are scored per turn."""

    def test_only_the_first_top_k_candidates_are_scored(self, monkeypatch):
        monkeypatch.setenv("AGENTOS_RERANK_BACKEND", "mock")
        monkeypatch.setenv("AGENTOS_RERANK_TOP_K", "3")
        vector_rows, fts_rows = _pool_with_the_answer_last()
        hits = hybrid._fuse(vector_rows, fts_rows, top_n=6, query_text=QUESTION)
        # The answer sits at fused rank 6, outside the budget ⇒ not promoted…
        assert [h["chunk_id"] for h in hits][-1] == 99
        # …and the three scored candidates are the only annotated ones.
        assert sum(rerank.SCORE_KEY in h for h in hits) == 3

    def test_a_candidate_beyond_the_budget_is_never_dropped(self, monkeypatch):
        monkeypatch.setenv("AGENTOS_RERANK_BACKEND", "mock")
        monkeypatch.setenv("AGENTOS_RERANK_TOP_K", "2")
        vector_rows, fts_rows = _pool_with_the_answer_last()
        hits = hybrid._fuse(vector_rows, fts_rows, top_n=10, query_text=QUESTION)
        assert sorted(h["chunk_id"] for h in hits) == [1, 2, 3, 4, 5, 99]
        # the unscored tail keeps its relative fused order
        assert [h["chunk_id"] for h in hits if rerank.SCORE_KEY not in h] == [3, 4, 5, 99]
