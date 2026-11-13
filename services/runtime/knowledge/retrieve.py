"""RAG retrieval with vector search and cross-encoder re-ranking.

Vector search (top-k=20) → cross-encoder re-rank (top-n=5).
Cite returned chunks with score.

Vector search is delegated to the serving-tier :class:`VectorBackend`
abstraction (ADR-0031) so the store can be swapped (pgvector → Qdrant) by config
without touching this caller. The former inline pgvector / brute-force SQL now
lives in :mod:`services.runtime.knowledge.vector_backend`.
"""
from __future__ import annotations

import logging
from typing import Any

from .ingest import _embed_text
from .vector_backend import NS_KNOWLEDGE, cosine_similarity

logger = logging.getLogger(__name__)

# Back-compat alias: external callers / tests historically imported
# ``_cosine_similarity`` from this module. The canonical implementation now lives
# in vector_backend (DRY); keep the name working.
_cosine_similarity = cosine_similarity


def _embed_query(text: str) -> list[float]:
    """Embed the search text, NAMING the leg when the embedder is down (R-1).

    The provider fails as a plain ``RuntimeError`` (missing dependency, model/dim
    mismatch) or as whatever the model library raises — types far too generic for the
    answer cascade to classify safely. Wrapping it HERE, at the call site that knows
    what it was doing, is what lets ``ai.kb_turn_outcome.shielding`` end the turn with
    "hệ thống đang bận" instead of a refusal that reads like a missing document (and
    files our own outage as a documentation gap).

    The typed failure (:mod:`ai.kb_turn_outcome`, kb-v2-port T-11) is imported on the
    failure path only, so the happy path never depends on the answer layer; if that
    import itself fails, the ImportError propagates chained to the embedder's error —
    still loud, never swallowed.
    """
    try:
        return _embed_text(text, kind="query")
    except Exception as exc:  # noqa: BLE001 — re-raised, typed, with the leg named
        from services.runtime.ai.kb_turn_outcome import STAGE_EMBEDDING, InfraFailure

        raise InfraFailure(STAGE_EMBEDDING, exc) from exc


def lexical_expansion_for(query: str, *, tenant_id: str) -> str:
    """Dictionary/synonym wording the LEXICAL leg may ALSO match on — R-7.

    ``kb_query_norm.expand_query`` APPENDS the other wording of every synonym the
    query contains and never rewrites it (its own contract: "ADDS, never replaces";
    the result always ``startswith`` the input). Only that ADDED tail belongs to the
    lexical leg:

    * the VECTOR leg must embed the question the employee actually asked — a tail of
      dictionary words dilutes the embedding (``test_kb_synonyms`` already warns
      "an unbounded tail would dilute the vector leg's embedding");
    * the RERANKER scores "does this passage answer THIS question" — scoring against
      words nobody typed is scoring the wrong question.

    This is exactly how the entity-expansion path has always worked
    (``hybrid._expansion_qtext`` → the FTS statement's ``exp_qtext`` bind only); R-7
    aligns the dictionary path with it instead of widening the query for all three
    legs at once.

    Returns ``""`` when nothing was added — and also if the append contract ever
    stops holding, in which case the leg simply matches on the question's own words
    (pre-R-8 lexical behaviour: a lost widening, never a wrong query).
    """
    from services.runtime.ai.kb_query_norm import expand_query

    widened = expand_query(query, tenant_id=tenant_id)
    if widened == query or not widened.startswith(query):
        return ""
    return widened[len(query):].strip()


def _cross_encoder_rerank(query: str, chunks: list[dict], top_n: int = 5) -> list[dict]:
    """Re-rank chunks using a keyword-overlap heuristic.

    LEGACY — despite the name this is NOT a cross-encoder (ADR-0047 §2 / spec D-3
    retired it). It is kept ONLY for :meth:`KnowledgeRetriever.retrieve`, whose
    existing callers depend on the ``rerank_score`` key. The KB chat path uses
    :meth:`KnowledgeRetriever.search` (hybrid + RRF) and never calls this.
    """
    query_terms = set(query.lower().split())
    for chunk in chunks:
        text_terms = set(chunk["text"].lower().split())
        overlap = len(query_terms & text_terms)
        chunk["rerank_score"] = chunk["score"] * 0.7 + (overlap / max(len(query_terms), 1)) * 0.3
    chunks.sort(key=lambda c: c["rerank_score"], reverse=True)
    return chunks[:top_n]


class KnowledgeRetriever:
    """Retrieves relevant chunks from knowledge base with re-ranking."""

    def __init__(self, conn: Any, tenant_id: str):
        # Fail-closed tenant (R-03): a None/empty tenant must never resolve to a
        # shared bucket. Upstream routes derive tenant from identity (tenant_of);
        # this is defense-in-depth at the data layer.
        if not tenant_id:
            raise ValueError(
                "KnowledgeRetriever requires a non-empty tenant_id (fail-closed)"
            )
        self.conn = conn
        self.tenant_id = tenant_id

    def retrieve(
        self,
        query: str,
        collection_name: str | None = None,
        top_k: int = 20,
        top_n: int = 5,
    ) -> list[dict]:
        """LEGACY vector-only retrieval + keyword-overlap re-rank.

        Kept unchanged for the pre-KB callers (builder/diagnostic routes and the
        Wave-B tests) that ingest through :meth:`KnowledgeIngestor.ingest`. Those
        documents carry **no** ``kb_document_audience`` and **no**
        ``kb_applicability`` rows, so routing them through :meth:`search` would make
        every one of them invisible (audience fail-closed, R-03) — i.e. a silent
        regression. The documented choice: legacy documents keep legacy
        (tenant-only) visibility here; everything that must honour audience +
        applicability + effectivity goes through :meth:`search`.

        Returns list of dicts with: chunk_id, text, score, rerank_score, metadata.
        """
        from .rls import set_tenant_scope

        query_embedding = _embed_query(query)
        set_tenant_scope(self.conn, self.tenant_id)  # RLS defense-in-depth (R-03)

        backend = self._backend()
        from .metrics import measure_vector_search
        with measure_vector_search(backend=backend.name, namespace=NS_KNOWLEDGE):
            hits = backend.search(
                namespace=NS_KNOWLEDGE,
                tenant_id=self.tenant_id,
                query_vector=query_embedding,
                top_k=top_k,
                filters={"collection_name": collection_name},
            )

        if not hits:
            return []

        candidates = [
            {
                "chunk_id": h.id,
                "text": h.payload.get("text"),
                "score": h.score,
                "metadata": h.payload.get("metadata") or {},
                "document_id": h.payload.get("document_id"),
            }
            for h in hits
        ]
        return _cross_encoder_rerank(query, candidates, top_n)

    def search(
        self,
        query: str,
        *,
        groups: list[str],
        roles: list[str],
        scope_ids: list[int] | None = None,
        collection_name: str | None = None,
        top_k: int = 20,
        top_n: int = 5,
    ) -> list[dict]:
        """Hybrid (vector ∪ full-text, RRF) retrieval with ACL + lifecycle in SQL.

        The canonical KB retrieval entry point (T-4; ADR-0047 §2/§6). ``groups`` and
        ``roles`` come from the authenticated principal — NEVER from user/tool input;
        an empty list matches nothing but ``audience.kind='all'``. ``scope_ids``
        (optional) narrows to an applicability scope (R-17); ``None`` means "do not
        filter by scope" — the caller (scope resolver, T-14) decides.

        Each hit: ``{chunk_id, document_id, text, section_path, page_from, doc_code,
        title, effective_from, effective_to, score, vector_rank, fts_rank,
        vector_score, fts_score, scope_ids}``. Dates are ISO strings (JSON-safe);
        ``score`` is the RRF score; a leg's ``*_rank`` is ``None`` when that leg did
        not return the chunk.

        R-7: ``query`` is embedded and reranked AS GIVEN; the synonym/shorthand
        dictionary widens the LEXICAL leg only (:func:`lexical_expansion_for`), the
        same seam the entity expansion uses. Callers therefore pass the employee's
        normalised question — never a pre-widened one.
        """
        from .hybrid import hybrid_search
        from .rls import set_tenant_scope

        if not (query or "").strip():
            return []
        query_embedding = _embed_query(query)
        set_tenant_scope(self.conn, self.tenant_id)  # RLS defense-in-depth (R-03)
        return hybrid_search(
            self.conn, tenant_id=self.tenant_id, query_text=query,
            query_vector=query_embedding, groups=groups or [], roles=roles or [],
            scope_ids=scope_ids, collection_name=collection_name,
            top_k=top_k, top_n=top_n,
            lexical_expansion=lexical_expansion_for(query, tenant_id=self.tenant_id),
            embed=_embed_query,  # R-8: unaccented question → re-spelt vector search
        )

    def _backend(self):
        """Resolve the serving-tier vector backend.

        Kill-switch (ADR-0031): when store tiering is disabled we bypass the
        configured serving backend and bind pgvector directly to this connection
        — fail-safe degrade so a mis-set ``AGENTOS_VECTOR_BACKEND`` or a
        serving-tier outage still answers from Postgres.
        """
        from services.api.config import get_store_tiering_enabled
        from .vector_backend import PgVectorBackend, get_vector_backend

        if not get_store_tiering_enabled():
            return PgVectorBackend(self.conn)
        backend = get_vector_backend(self.conn)
        # The in-memory backend has no connection; pgvector/qdrant ignore extras.
        return backend
