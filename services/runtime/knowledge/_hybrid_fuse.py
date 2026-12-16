"""Fusion of the two hybrid-retrieval legs into one ranked hit list (:mod:`hybrid`).

Split out of :mod:`services.runtime.knowledge.hybrid` (TD-0708): everything here is
pure — rows in, ordered hits out, no connection — so the whole ranking pipeline is
testable without a database.

Fusion is Reciprocal Rank Fusion with the conventional ``k = 60`` constant:
``score = Σ 1 / (k + rank)`` over the legs a chunk appears in. Deterministic: ties
break on ``chunk_id`` ascending, and both legs order deterministically too. After the
RRF sum, :func:`_fuse` applies — in this order — lexical-support ranks, D-2 tenant
precedence, the TD-0330 leg champions and the semantic rerank tier, then the
``top_n`` cut.
"""
from __future__ import annotations

from typing import Any, Sequence

from . import rerank, tenant_scope

# Conventional RRF constant (Cormack et al.); pgvector's hybrid-search example uses
# the same value. Module constant, not config: changing it changes ranking semantics.
RRF_K = 60


def _row_to_hit(row: dict[str, Any]) -> dict[str, Any]:
    """One leg row → the hit shape every consumer reads (scores/ranks start empty)."""
    eff_from = row.get("effective_from")
    eff_to = row.get("effective_to")
    return {
        "chunk_id": int(row["chunk_id"]),
        "document_id": int(row["document_id"]),
        "text": row["text"],
        "section_path": row.get("section_path") or "",
        "page_from": row.get("page_from"),
        "doc_code": row.get("doc_code"),
        "title": row.get("title") or "",
        # Which tenant OWNS this passage (ADR-0067): the reader's own tenant or an
        # ancestor. Additive key — needed by ``tenant_scope.apply_precedence`` and by
        # any consumer labelling a holding-company source.
        "tenant_id": row.get("tenant_id") or "",
        "effective_from": eff_from.isoformat() if eff_from else None,
        "effective_to": eff_to.isoformat() if eff_to else None,
        "score": 0.0,
        "vector_rank": None,
        "fts_rank": None,
        "vector_score": None,
        "fts_score": None,
        "scope_ids": [],
        "metadata": row.get("metadata"),
    }


def _fuse(
    vector_rows: list[dict[str, Any]], fts_rows: list[dict[str, Any]], *, top_n: int,
    home_tenant: str = "", visible: Sequence[str] = (),
    support_rows: Sequence[dict[str, Any]] = (), support_rank: int | None = None,
    query_text: str = "",
) -> list[dict[str, Any]]:
    """Reciprocal Rank Fusion over the two legs (k = :data:`RRF_K`), then, in order:

    1. ``support_rows`` (``hybrid._lexical_support_rows``) are candidates the lexical
       leg did not return but which satisfy :data:`lexical_leg.SUPPORTED`. Each gets
       ``fts_rank = support_rank`` — the same constant for all of them, one past the
       leg's own pool — so they become visible as lexically supported without the
       probe inventing a lexical order it did not measure. Rows the leg ranked are
       untouched; with no support rows this step is a no-op.
    2. D-2 tenant precedence (:func:`knowledge.tenant_scope.apply_precedence`, driven
       by ``home_tenant``/``visible``); with no ancestor in ``visible`` it is a no-op
       and fusion is byte-identical to pre-ADR-0067.
    3. Leg champions (TD-0330, :func:`_with_leg_champions`).
    4. The semantic rerank tier (:func:`_rerank_tail`, R-1) on ``query_text``. RRF
       ranks by leg POSITION and is blind to how well a passage answers the question,
       so the reranker runs AFTER precedence (a visibility rule stays authoritative)
       and BEFORE the cut (rank 6 must be able to reach the top 5); off or
       unavailable ⇒ no-op.
    5. The ``top_n`` cut (at least one hit).
    """
    hits: dict[int, dict[str, Any]] = {}
    for rank, row in enumerate(vector_rows, start=1):
        hit = hits.setdefault(int(row["chunk_id"]), _row_to_hit(row))
        hit["vector_rank"] = rank
        hit["vector_score"] = float(row["leg_score"]) if row.get("leg_score") is not None else None
        hit["score"] += 1.0 / (RRF_K + rank)
    for rank, row in enumerate(fts_rows, start=1):
        hit = hits.setdefault(int(row["chunk_id"]), _row_to_hit(row))
        hit["fts_rank"] = rank
        hit["fts_score"] = float(row["leg_score"]) if row.get("leg_score") is not None else None
        hit["score"] += 1.0 / (RRF_K + rank)
    if support_rows and support_rank is not None:
        for row in support_rows:
            # Never a NEW candidate: the probe is only ever asked about ids a leg
            # already nominated, and a chunk the lexical leg DID rank keeps its rank.
            hit = hits.get(int(row["chunk_id"]))
            if hit is None or hit["fts_rank"] is not None:
                continue
            hit["fts_rank"] = support_rank
            hit["fts_score"] = (float(row["leg_score"])
                                if row.get("leg_score") is not None else None)
            hit["score"] += 1.0 / (RRF_K + support_rank)
    # Equal RRF scores break toward the reader's OWN tenant before chunk_id (D-2);
    # with a single visible tenant every rank is 0 and the key is unchanged.
    ordered = sorted(
        hits.values(),
        key=lambda h: (-h["score"],
                       tenant_scope.precedence_rank(h.get("tenant_id"), home_tenant, visible),
                       h["chunk_id"]),
    )
    ordered = tenant_scope.apply_precedence(
        ordered, home_tenant=home_tenant, visible=visible)
    ordered = _with_leg_champions(ordered, vector_rows, fts_rows, top_n=top_n)
    ordered = _rerank_tail(ordered, query_text=query_text)  # R-1, before the cut
    return ordered[: max(1, int(top_n))]


def _with_leg_champions(
    ordered: list[dict[str, Any]], vector_rows: Sequence[dict[str, Any]],
    fts_rows: Sequence[dict[str, Any]], *, top_n: int,
) -> list[dict[str, Any]]:
    """Guarantee each leg's rank-1 a slot in the first ``top_n`` (TD-0330, kb-v2-port R-4).

    RRF can push a leg's best passage past the cut when the OTHER leg never saw it —
    the classic case is an exact-wording lexical hit the embedding misses. Each such
    champion takes the slot of the lowest-fused NON-champion inside the first
    ``top_n``; the cap and the fused order of the kept hits are preserved, and the
    displaced hit heads the remainder (so a later step can still promote it).

    Runs AFTER tenant precedence (a champion precedence dropped stays dropped — it is
    simply absent from ``ordered``) and BEFORE the rerank tail, which then has the
    last word on order. No champion outside the cut ⇒ ``ordered`` returned unchanged.
    """
    cap = max(1, int(top_n))
    present = {h["chunk_id"]: h for h in ordered}
    champions = {int(leg[0]["chunk_id"]) for leg in (vector_rows, fts_rows) if leg}
    top, rest = list(ordered[:cap]), list(ordered[cap:])
    displaced: list[dict[str, Any]] = []
    for champ in sorted((champions & present.keys()) - {h["chunk_id"] for h in top}):
        tail = [i for i, h in enumerate(top) if h["chunk_id"] not in champions]
        if not tail:
            break
        displaced.append(top[tail[-1]])
        top[tail[-1]] = present[champ]
        rest = [h for h in rest if h["chunk_id"] != champ]
    if not displaced:
        return ordered
    top.sort(key=lambda h: (-h["score"], h["chunk_id"]))
    displaced.sort(key=lambda h: (-h["score"], h["chunk_id"]))
    return top + displaced + rest


def _rerank_tail(ordered: list[dict[str, Any]], *, query_text: str) -> list[dict[str, Any]]:
    """The semantic rerank tier (:func:`rerank.rerank_hits`, T-8 / R-1).

    One named step so the order of the fusion pipeline is testable (patch this name
    on THIS module); ``off`` or degraded ⇒ ``ordered`` unchanged."""
    return rerank.rerank_hits(ordered, query_text=query_text)
