"""VectorBackend — the serving-tier abstraction for vector similarity search.

ADR-0031 separates the **system-of-record** (Postgres: durable source of truth)
from the **serving tier** (low-latency runtime reads). All vector search — RAG
knowledge retrieval *and* semantic-memory recall — now goes through one
:class:`VectorBackend` interface so the underlying store can be swapped
(pgvector → Qdrant → …) by **config**, not a caller rewrite. That is the
reversibility guarantee the ADR depends on.

Implementations shipped at nhịp 1 (code-only, no new system):

* :class:`PgVectorBackend` — production default. Runs the existing pgvector
  ``<=>`` ANN query for the ``knowledge`` namespace and a capped per-(tenant,
  worker) cosine scan for the ``semantic`` namespace (worker_semantic stores
  embeddings as JSON, not a vector column). It is schema-aware per namespace —
  acceptable because each namespace maps to a concrete table.
* :class:`InMemoryBackend` — dependency-free, dict-backed. Used by tests and as
  the fail-safe degrade target; mirrors the scoring semantics exactly.

``QdrantBackend`` arrives at nhịp 2 (metric-gated) — NOT built here.

Tenant isolation is preserved in every backend: the query is always scoped by
``tenant_id`` (derived upstream from caller identity, never a request field),
and additional filters (``collection_name`` / ``worker_id``) narrow further.
Label cardinality on the metrics is bounded (backend / namespace) — never
tenant, worker, or query text (R-10).
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Protocol, runtime_checkable

from .kb_acl_predicates import chunk_servable

logger = logging.getLogger(__name__)

#: ETL-retired chunks are never served (AD-S4-3) — the ONE predicate.
_SERVABLE = chunk_servable("c")

# Logical namespaces (collections) served behind the backend. Bounded set — safe
# to use as a metric label; never derived from tenant/worker/query.
NS_KNOWLEDGE = "knowledge"
NS_SEMANTIC = "semantic"


@dataclass(frozen=True)
class VectorHit:
    """One similarity-search result.

    ``payload`` carries the caller-shaped columns for the namespace (e.g. text +
    metadata + document_id for knowledge; the row dict for semantic memory). The
    caller maps it to its own output shape — the backend stays schema-light.
    """

    id: Any
    score: float
    payload: dict


@runtime_checkable
class VectorBackend(Protocol):
    """Structural contract every serving-tier vector backend honours."""

    name: str

    def search(
        self,
        *,
        namespace: str,
        tenant_id: str,
        query_vector: list[float],
        top_k: int,
        filters: dict | None = None,
    ) -> list[VectorHit]:
        """Top-``top_k`` neighbours of ``query_vector`` in ``namespace``, scoped to
        ``tenant_id`` (+ optional ``filters``). Excludes expired items."""
        ...


# ── Shared scoring / expiry helpers ──────────────────────────────────────────

def cosine_similarity(a: list[float], b: list[float]) -> float:
    """Full cosine similarity between two vectors (norm-safe).

    Embeddings from the R-01 provider are L2-normalized, so this equals the dot
    product in practice — but we keep the full form so a non-normalized vector
    (e.g. a hand-built test fixture) still scores correctly.
    """
    n = min(len(a), len(b))
    if n == 0:
        return 0.0
    dot = 0.0
    na = 0.0
    nb = 0.0
    for i in range(n):
        x = a[i]
        y = b[i]
        dot += x * y
        na += x * x
        nb += y * y
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / ((na ** 0.5) * (nb ** 0.5))


def _is_expired(expires_at: Any, now: datetime) -> bool:
    """True if ``expires_at`` (datetime or ISO string) is in the past.

    A serving-tier item carries its own TTL; a real vector store (Qdrant) would
    filter on the same payload field, so expiry is legitimately a backend
    concern here, not the caller's.
    """
    if not expires_at:
        return False
    if isinstance(expires_at, str):
        exp = datetime.fromisoformat(expires_at)
        exp = exp if exp.tzinfo else exp.replace(tzinfo=timezone.utc)
    else:
        exp = expires_at if expires_at.tzinfo else expires_at.replace(tzinfo=timezone.utc)
    return now > exp


# ── pgvector (production default) ────────────────────────────────────────────

class PgVectorBackend:
    """Serving-tier backend over PostgreSQL/pgvector (the current store).

    Bound to a single connection — instantiated per request next to the caller's
    existing connection, so it inherits the same tenant-scoped transaction (RLS
    GUC set by the caller). It does NOT open its own connection.
    """

    name = "pgvector"

    def __init__(self, conn: Any):
        self.conn = conn

    def search(
        self,
        *,
        namespace: str,
        tenant_id: str,
        query_vector: list[float],
        top_k: int,
        filters: dict | None = None,
    ) -> list[VectorHit]:
        if not tenant_id:
            raise ValueError("PgVectorBackend.search requires a non-empty tenant_id")
        filters = filters or {}
        top_k = max(1, int(top_k))
        if namespace == NS_KNOWLEDGE:
            return self._search_knowledge(tenant_id, query_vector, top_k, filters)
        if namespace == NS_SEMANTIC:
            return self._search_semantic(tenant_id, query_vector, top_k, filters)
        raise ValueError(f"unknown vector namespace {namespace!r}")

    # -- knowledge (real pgvector ANN, brute-force fallback) ------------------

    def _search_knowledge(
        self, tenant_id: str, query_vector: list[float], top_k: int, filters: dict,
    ) -> list[VectorHit]:
        from .metrics import measure_retrieval

        collection_name = filters.get("collection_name")
        try:
            with measure_retrieval(path="pgvector"):
                return self._knowledge_pgvector(tenant_id, query_vector, collection_name, top_k)
        except Exception as exc:  # noqa: BLE001 - degrade to brute-force when the
            # pgvector extension/index is unavailable (e.g. stock Postgres or the
            # SQLite test double). The exception is intentionally broad: any SQL
            # failure on the ANN path must fall through to the portable scan.
            logger.debug("pgvector ANN unavailable, brute-force fallback: %s", exc)
            with measure_retrieval(path="brute_force"):
                return self._knowledge_brute_force(tenant_id, query_vector, collection_name, top_k)

    def _knowledge_pgvector(
        self, tenant_id: str, query_vector: list[float],
        collection_name: str | None, top_k: int,
    ) -> list[VectorHit]:
        embedding_str = "[" + ",".join(str(v) for v in query_vector) + "]"
        if collection_name:
            sql = (
                "SELECT c.id, c.text, c.metadata, c.document_id, "
                "1 - (c.embedding <=> %s::vector) AS score "
                "FROM kb_chunk c "
                "JOIN kb_document d ON c.document_id = d.id "
                "JOIN kb_collection col ON d.collection_id = col.id "
                "WHERE " + _SERVABLE + " AND col.tenant_id=%s AND col.name=%s "
                "ORDER BY c.embedding <=> %s::vector "
                "LIMIT %s"
            )
            params: tuple = (embedding_str, tenant_id, collection_name, embedding_str, top_k)
        else:
            sql = (
                "SELECT c.id, c.text, c.metadata, c.document_id, "
                "1 - (c.embedding <=> %s::vector) AS score "
                "FROM kb_chunk c "
                "JOIN kb_document d ON c.document_id = d.id "
                "JOIN kb_collection col ON d.collection_id = col.id "
                "WHERE " + _SERVABLE + " AND col.tenant_id=%s "
                "ORDER BY c.embedding <=> %s::vector "
                "LIMIT %s"
            )
            params = (embedding_str, tenant_id, embedding_str, top_k)
        with self.conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()
        return [
            VectorHit(
                id=row["id"],
                score=float(row["score"]),
                payload={
                    "text": row["text"],
                    "metadata": row["metadata"] or {},
                    "document_id": row["document_id"],
                },
            )
            for row in rows
        ]

    def _knowledge_brute_force(
        self, tenant_id: str, query_vector: list[float],
        collection_name: str | None, top_k: int,
    ) -> list[VectorHit]:
        if collection_name:
            sql = (
                "SELECT c.id, c.text, c.embedding, c.metadata, c.document_id "
                "FROM kb_chunk c "
                "JOIN kb_document d ON c.document_id = d.id "
                "JOIN kb_collection col ON d.collection_id = col.id "
                "WHERE " + _SERVABLE + " AND col.tenant_id=%s AND col.name=%s"
            )
            params: tuple = (tenant_id, collection_name)
        else:
            sql = (
                "SELECT c.id, c.text, c.embedding, c.metadata, c.document_id "
                "FROM kb_chunk c "
                "JOIN kb_document d ON c.document_id = d.id "
                "JOIN kb_collection col ON d.collection_id = col.id "
                "WHERE " + _SERVABLE + " AND col.tenant_id=%s"
            )
            params = (tenant_id,)
        with self.conn.cursor() as cur:
            cur.execute(sql, params)
            rows = cur.fetchall()

        hits: list[VectorHit] = []
        for row in rows:
            embedding_raw = row["embedding"] if isinstance(row, dict) else row[2]
            embedding = json.loads(embedding_raw) if isinstance(embedding_raw, str) else embedding_raw
            metadata = row["metadata"] if isinstance(row, dict) else row[3]
            if isinstance(metadata, str):
                metadata = json.loads(metadata)
            hits.append(
                VectorHit(
                    id=row["id"] if isinstance(row, dict) else row[0],
                    score=cosine_similarity(query_vector, embedding),
                    payload={
                        "text": row["text"] if isinstance(row, dict) else row[1],
                        "metadata": metadata or {},
                        "document_id": row["document_id"] if isinstance(row, dict) else row[4],
                    },
                )
            )
        hits.sort(key=lambda h: h.score, reverse=True)
        return hits[:top_k]

    # -- semantic memory (capped per-worker cosine scan) ----------------------

    def _search_semantic(
        self, tenant_id: str, query_vector: list[float], top_k: int, filters: dict,
    ) -> list[VectorHit]:
        worker_id = filters.get("worker_id")
        if not worker_id:
            raise ValueError("semantic namespace requires filters['worker_id']")
        with self.conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM worker_semantic WHERE tenant_id=%s AND worker_id=%s",
                (tenant_id, worker_id),
            )
            rows = [dict(r) for r in cur.fetchall()]
        now = datetime.now(timezone.utc)
        hits: list[VectorHit] = []
        for r in rows:
            if _is_expired(r.get("expires_at"), now):
                continue
            try:
                vec = json.loads(r["embedding"])
            except (json.JSONDecodeError, TypeError, KeyError):
                continue
            r.pop("embedding", None)
            hits.append(VectorHit(id=r.get("id"), score=cosine_similarity(query_vector, vec), payload=r))
        hits.sort(key=lambda h: h.score, reverse=True)
        return hits[:top_k]


# ── In-memory (tests / fail-safe degrade) ────────────────────────────────────

class InMemoryBackend:
    """Dependency-free dict-backed backend mirroring the scoring semantics.

    Items are upserted into ``(namespace, tenant_id)`` buckets and scored with
    the same :func:`cosine_similarity`. Used by the dedicated tier tests and as
    the fail-safe target when ``AGENTOS_VECTOR_BACKEND=memory``.
    """

    name = "memory"

    def __init__(self) -> None:
        # bucket: (namespace, tenant_id) -> list of {id, vector, payload, filters, expires_at}
        self._store: dict[tuple[str, str], list[dict]] = {}

    def upsert(
        self, *, namespace: str, tenant_id: str, id: Any,
        vector: list[float], payload: dict | None = None,
        filters: dict | None = None, expires_at: Any = None,
    ) -> None:
        bucket = self._store.setdefault((namespace, tenant_id), [])
        item = {
            "id": id,
            "vector": list(vector),
            "payload": dict(payload or {}),
            "filters": dict(filters or {}),
            "expires_at": expires_at,
        }
        for i, existing in enumerate(bucket):
            if existing["id"] == id:
                bucket[i] = item
                return
        bucket.append(item)

    def search(
        self,
        *,
        namespace: str,
        tenant_id: str,
        query_vector: list[float],
        top_k: int,
        filters: dict | None = None,
    ) -> list[VectorHit]:
        if not tenant_id:
            raise ValueError("InMemoryBackend.search requires a non-empty tenant_id")
        filters = filters or {}
        top_k = max(1, int(top_k))
        now = datetime.now(timezone.utc)
        bucket = self._store.get((namespace, tenant_id), [])
        hits: list[VectorHit] = []
        for item in bucket:
            if _is_expired(item.get("expires_at"), now):
                continue
            if not _filters_match(item.get("filters", {}), filters):
                continue
            hits.append(
                VectorHit(
                    id=item["id"],
                    score=cosine_similarity(query_vector, item["vector"]),
                    payload=dict(item["payload"]),
                )
            )
        hits.sort(key=lambda h: h.score, reverse=True)
        return hits[:top_k]


def _filters_match(item_filters: dict, query_filters: dict) -> bool:
    """All query-filter keys present in the item must match (subset match)."""
    for key, val in query_filters.items():
        if val is None:
            continue
        if item_filters.get(key) != val:
            return False
    return True


# ── Factory ──────────────────────────────────────────────────────────────────

def get_vector_backend(conn: Any = None) -> VectorBackend:
    """Return the configured serving-tier backend.

    ``AGENTOS_VECTOR_BACKEND`` selects the implementation:
    'pgvector' (default — needs ``conn``) | 'memory' | 'qdrant' (nhịp 2, not yet
    built → explicit error). The pgvector path also fail-safe-degrades internally
    (ANN → brute-force) so an unindexed store still answers.
    """
    from services.api.config import get_vector_backend as _cfg_backend

    backend = _cfg_backend()
    if backend == "memory":
        return InMemoryBackend()
    if backend == "pgvector":
        if conn is None:
            raise ValueError("pgvector backend requires a database connection")
        return PgVectorBackend(conn)
    if backend == "qdrant":
        raise NotImplementedError(
            "AGENTOS_VECTOR_BACKEND='qdrant' is a nhịp 2 (metric-gated) target; "
            "the QdrantBackend implementation is not built yet (ADR-0031)."
        )
    raise ValueError(
        f"unknown AGENTOS_VECTOR_BACKEND={backend!r} "
        "(expected 'pgvector', 'memory', or 'qdrant')"
    )
