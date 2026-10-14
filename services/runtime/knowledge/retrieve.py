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

        query_embedding = _embed_text(query, kind="query")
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
        """
        from .hybrid import hybrid_search
        from .rls import set_tenant_scope

        if not (query or "").strip():
            return []
        query_embedding = _embed_text(query, kind="query")
        set_tenant_scope(self.conn, self.tenant_id)  # RLS defense-in-depth (R-03)
        return hybrid_search(
            self.conn, tenant_id=self.tenant_id, query_text=query,
            query_vector=query_embedding, groups=groups or [], roles=roles or [],
            scope_ids=scope_ids, collection_name=collection_name,
            top_k=top_k, top_n=top_n,
        )

    def _backend(self):
        """Resolve the serving-tier vector backend.

        Kill-switch (ADR-0031): when store tiering is disabled we bypass the
        configured serving backend and bind pgvector directly to this connection
        — fail-safe degrade so a mis-set ``AGENTOPS_VECTOR_BACKEND`` or a
        serving-tier outage still answers from Postgres.
        """
        from services.api.config import get_store_tiering_enabled
        from .vector_backend import PgVectorBackend, get_vector_backend

        if not get_store_tiering_enabled():
            return PgVectorBackend(self.conn)
        backend = get_vector_backend(self.conn)
        # The in-memory backend has no connection; pgvector/qdrant ignore extras.
        return backend
