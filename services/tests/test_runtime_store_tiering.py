"""Runtime store tiering (ADR-0031) — VectorBackend abstraction + Redis cache.

Covers nhịp 1: the serving-tier abstraction that separates the system-of-record
(Postgres) from low-latency runtime reads.

* :func:`cosine_similarity` correctness (norm-safe).
* :class:`InMemoryBackend` — top-k ranking, tenant isolation, filter match,
  expiry exclusion.
* :class:`PgVectorBackend` — knowledge (brute-force fallback on the SQLite
  double) + semantic (capped cosine scan) parity, tenant+worker isolation.
* Factory selection by ``AGENTOS_VECTOR_BACKEND`` (+ qdrant-not-built guard).
* ``KnowledgeRetriever`` / ``recall_semantic`` still work through the backend,
  including the kill-switch (``AGENTOS_STORE_TIERING_ENABLED=false``) degrade.
* Short-term memory Redis read/write-through: write-through on put, read-through
  hit on get, long-term not cached, fail-safe bypass when Redis is unavailable.

Runs on the PG fidelity lane (``pg_conn`` — a real ``psycopg`` connection on an
isolated cloned cluster-PG DB with the full production schema migrated, incl. the
pgvector ``kb_chunk.embedding`` column) with the mock embedding backend (conftest
sets ``AGENTOS_EMBEDDING_BACKEND=mock``) and a dict-backed fake Redis — real
PostgreSQL + pgvector, no real Redis.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest
from psycopg.types.json import Json

from services.runtime.knowledge.ingest import KnowledgeIngestor, _embed_text
from services.runtime.knowledge.retrieve import KnowledgeRetriever
from services.runtime.knowledge.vector_backend import (
    NS_KNOWLEDGE,
    NS_SEMANTIC,
    InMemoryBackend,
    PgVectorBackend,
    VectorHit,
    cosine_similarity,
    get_vector_backend,
)
from services.runtime.memory.store import MemoryStore
from services.runtime.memory.typed_store import TypedMemoryStore


@pytest.fixture
def db(pg_conn):
    """PG fidelity lane: a real ``psycopg`` connection (``dict_row``) on an
    isolated cloned cluster-PG DB whose full production schema is already migrated
    (incl. the pgvector ``kb_chunk.embedding`` column + ``worker_semantic`` /
    ``worker_memory``). Replaces the former in-memory SQLite ``PgLikeConn`` double
    so the vector-backend + memory-store behaviour is exercised against real
    Postgres + pgvector."""
    return pg_conn


@pytest.fixture
def db_kb(db):
    """``db`` for the knowledge-base (kb_*) namespace tests. pgvector + pgcrypto and
    the ``kb_collection`` / ``kb_document`` / ``kb_chunk`` tables are now provisioned
    in the cluster template, so each ``pg_conn`` clone HAS them — these pgvector ANN
    knowledge tests RUN on real Postgres now (the former kb_*-absent skip-gate is
    removed)."""
    return db


class FakeRedis:
    """Minimal dict-backed Redis double (get/set/ping); ex is accepted, not timed."""

    def __init__(self) -> None:
        self.store: dict[str, str] = {}
        self.sets = 0

    def ping(self) -> bool:
        return True

    def get(self, key):
        return self.store.get(key)

    def set(self, key, value, ex=None):
        self.store[key] = value
        self.sets += 1
        return True

    def delete(self, *keys):
        removed = 0
        for key in keys:
            if self.store.pop(key, None) is not None:
                removed += 1
        return removed


# ── cosine ───────────────────────────────────────────────────────────────────

class TestCosine:
    def test_identical_is_one(self):
        v = [0.1, 0.2, 0.3, 0.4]
        assert cosine_similarity(v, v) == pytest.approx(1.0)

    def test_orthogonal_is_zero(self):
        assert cosine_similarity([1.0, 0.0], [0.0, 1.0]) == pytest.approx(0.0)

    def test_zero_vector_is_zero(self):
        assert cosine_similarity([0.0, 0.0], [1.0, 1.0]) == 0.0

    def test_norm_safe_unnormalized(self):
        # Same direction, different magnitude → cosine still 1.0.
        assert cosine_similarity([1.0, 2.0], [2.0, 4.0]) == pytest.approx(1.0)


# ── InMemoryBackend ──────────────────────────────────────────────────────────

class TestInMemoryBackend:
    def test_topk_ranking(self):
        b = InMemoryBackend()
        b.upsert(namespace=NS_KNOWLEDGE, tenant_id="t1", id=1, vector=[1.0, 0.0])
        b.upsert(namespace=NS_KNOWLEDGE, tenant_id="t1", id=2, vector=[0.0, 1.0])
        b.upsert(namespace=NS_KNOWLEDGE, tenant_id="t1", id=3, vector=[0.9, 0.1])
        hits = b.search(namespace=NS_KNOWLEDGE, tenant_id="t1",
                        query_vector=[1.0, 0.0], top_k=2)
        assert [h.id for h in hits] == [1, 3]
        assert hits[0].score >= hits[1].score

    def test_tenant_isolation(self):
        b = InMemoryBackend()
        b.upsert(namespace=NS_KNOWLEDGE, tenant_id="t1", id=1, vector=[1.0, 0.0])
        b.upsert(namespace=NS_KNOWLEDGE, tenant_id="t2", id=2, vector=[1.0, 0.0])
        hits = b.search(namespace=NS_KNOWLEDGE, tenant_id="t1",
                        query_vector=[1.0, 0.0], top_k=10)
        assert [h.id for h in hits] == [1]

    def test_filter_match(self):
        b = InMemoryBackend()
        b.upsert(namespace=NS_SEMANTIC, tenant_id="t1", id=1, vector=[1.0, 0.0],
                 filters={"worker_id": "a1"})
        b.upsert(namespace=NS_SEMANTIC, tenant_id="t1", id=2, vector=[1.0, 0.0],
                 filters={"worker_id": "a2"})
        hits = b.search(namespace=NS_SEMANTIC, tenant_id="t1",
                        query_vector=[1.0, 0.0], top_k=10, filters={"worker_id": "a1"})
        assert [h.id for h in hits] == [1]

    def test_expiry_excluded(self):
        b = InMemoryBackend()
        past = (datetime.now(timezone.utc) - timedelta(seconds=5)).isoformat()
        b.upsert(namespace=NS_KNOWLEDGE, tenant_id="t1", id=1, vector=[1.0, 0.0],
                 expires_at=past)
        hits = b.search(namespace=NS_KNOWLEDGE, tenant_id="t1",
                        query_vector=[1.0, 0.0], top_k=10)
        assert hits == []

    def test_empty_tenant_rejected(self):
        with pytest.raises(ValueError, match="non-empty tenant_id"):
            InMemoryBackend().search(namespace=NS_KNOWLEDGE, tenant_id="",
                                     query_vector=[1.0], top_k=1)


# ── Factory ──────────────────────────────────────────────────────────────────

class TestFactory:
    def test_default_pgvector(self, db, monkeypatch):
        monkeypatch.delenv("AGENTOS_VECTOR_BACKEND", raising=False)
        backend = get_vector_backend(db)
        assert isinstance(backend, PgVectorBackend)
        assert backend.name == "pgvector"

    def test_memory_backend(self, monkeypatch):
        monkeypatch.setenv("AGENTOS_VECTOR_BACKEND", "memory")
        backend = get_vector_backend()
        assert isinstance(backend, InMemoryBackend)

    def test_pgvector_requires_conn(self, monkeypatch):
        monkeypatch.setenv("AGENTOS_VECTOR_BACKEND", "pgvector")
        with pytest.raises(ValueError, match="requires a database connection"):
            get_vector_backend(None)

    def test_qdrant_not_built(self, monkeypatch):
        monkeypatch.setenv("AGENTOS_VECTOR_BACKEND", "qdrant")
        with pytest.raises(NotImplementedError, match="nhịp 2"):
            get_vector_backend(None)

    def test_unknown_backend(self, monkeypatch):
        monkeypatch.setenv("AGENTOS_VECTOR_BACKEND", "weaviate")
        with pytest.raises(ValueError, match="unknown AGENTOS_VECTOR_BACKEND"):
            get_vector_backend(None)


# ── PgVectorBackend: knowledge ───────────────────────────────────────────────

class TestPgVectorKnowledge:
    def test_search_returns_hits(self, db_kb):
        ing = KnowledgeIngestor(db_kb, tenant_id="t1")
        ing.ingest("docs", "Python is a programming language for AI and ML.")
        ing.ingest("docs", "Rust is a systems programming language.")
        backend = PgVectorBackend(db_kb)
        hits = backend.search(
            namespace=NS_KNOWLEDGE, tenant_id="t1",
            query_vector=_embed_text("Python AI"), top_k=5,
        )
        assert hits
        assert all(isinstance(h, VectorHit) for h in hits)
        assert hits == sorted(hits, key=lambda h: h.score, reverse=True)

    def test_tenant_isolation(self, db_kb):
        KnowledgeIngestor(db_kb, tenant_id="t1").ingest("docs", "tenant one secret data")
        KnowledgeIngestor(db_kb, tenant_id="t2").ingest("docs", "tenant two secret data")
        hits = PgVectorBackend(db_kb).search(
            namespace=NS_KNOWLEDGE, tenant_id="t1",
            query_vector=_embed_text("secret"), top_k=50,
        )
        # Every returned chunk text must belong to t1's document only.
        assert all("tenant one" in (h.payload.get("text") or "") for h in hits)

    def test_unknown_namespace(self, db):
        with pytest.raises(ValueError, match="unknown vector namespace"):
            PgVectorBackend(db).search(namespace="nope", tenant_id="t1",
                                       query_vector=[1.0], top_k=1)


# ── PgVectorBackend: semantic ────────────────────────────────────────────────

class TestPgVectorSemantic:
    def test_topk_and_isolation(self, db):
        s1 = TypedMemoryStore(db, tenant_id="t1")
        s1.remember_semantic("a1", "invoice tax filing deadline")
        s1.remember_semantic("a1", "weather forecast tomorrow")
        # Different worker + different tenant must not leak.
        s1.remember_semantic("a2", "invoice tax filing deadline")
        TypedMemoryStore(db, tenant_id="t2").remember_semantic("a1", "invoice tax")

        hits = PgVectorBackend(db).search(
            namespace=NS_SEMANTIC, tenant_id="t1",
            query_vector=_embed_text("invoice tax filing deadline"),
            top_k=10, filters={"worker_id": "a1"},
        )
        assert len(hits) == 2  # only t1/a1 rows
        assert "invoice tax filing deadline" in hits[0].payload["text"]

    def test_requires_worker_id(self, db):
        with pytest.raises(ValueError, match="worker_id"):
            PgVectorBackend(db).search(namespace=NS_SEMANTIC, tenant_id="t1",
                                       query_vector=[1.0], top_k=1, filters={})

    def test_expiry_excluded(self, db):
        past = datetime.now(timezone.utc) - timedelta(seconds=10)
        vec = json.dumps(_embed_text("expired memory"))
        db.execute(
            "INSERT INTO worker_semantic (tenant_id, worker_id, text, embedding, expires_at, created_at) "
            "VALUES (%s, %s, %s, %s, %s, %s)",
            ("t1", "a1", "expired memory", vec, past,
             datetime.now(timezone.utc)),
        )
        db.commit()
        hits = PgVectorBackend(db).search(
            namespace=NS_SEMANTIC, tenant_id="t1",
            query_vector=_embed_text("expired memory"), top_k=10,
            filters={"worker_id": "a1"},
        )
        assert hits == []


# ── Caller integration + kill-switch ─────────────────────────────────────────

class TestCallerIntegration:
    def test_retriever_through_backend(self, db_kb):
        ing = KnowledgeIngestor(db_kb, tenant_id="t1")
        ing.ingest("docs", "Quarterly tax report filing instructions for finance.")
        out = KnowledgeRetriever(db_kb, tenant_id="t1").retrieve("tax report", top_n=3)
        assert out and "chunk_id" in out[0] and "rerank_score" in out[0]

    def test_recall_semantic_killswitch_off(self, db, monkeypatch):
        monkeypatch.setenv("AGENTOS_STORE_TIERING_ENABLED", "false")
        store = TypedMemoryStore(db, tenant_id="t1")
        store.remember_semantic("a1", "invoice tax filing deadline")
        out = store.recall_semantic("a1", "invoice tax", k=3)
        assert out and out[0]["text"]

    def test_recall_semantic_killswitch_on(self, db, monkeypatch):
        monkeypatch.setenv("AGENTOS_STORE_TIERING_ENABLED", "true")
        store = TypedMemoryStore(db, tenant_id="t1")
        store.remember_semantic("a1", "invoice tax filing deadline")
        out = store.recall_semantic("a1", "invoice tax", k=3)
        assert out and out[0]["text"]


# ── Short-term Redis cache ───────────────────────────────────────────────────

class TestShortTermCache:
    def test_write_through_and_read_through(self, db, monkeypatch):
        monkeypatch.setenv("AGENTOS_STORE_TIERING_ENABLED", "true")
        fake = FakeRedis()
        monkeypatch.setattr("services.runtime.cache.get_redis_client", lambda *a, **k: fake)

        store = MemoryStore(db, tenant_id="t1")
        store.put("a1", "session.step", {"v": 1}, kind="short_term", ttl_seconds=3600)
        # Write-through populated Redis.
        assert fake.sets == 1
        assert "stm:t1:a1:session.step" in fake.store

        # Read-through hit: corrupt the DB row to prove the value came from cache.
        db.execute("UPDATE worker_memory SET value=%s WHERE key=%s",
                   (Json({"v": 999}), "session.step"))
        db.commit()
        got = store.get("session.step", worker_id="a1")
        assert got is not None and got["value"] == {"v": 1}

    def test_long_term_not_cached(self, db, monkeypatch):
        monkeypatch.setenv("AGENTOS_STORE_TIERING_ENABLED", "true")
        fake = FakeRedis()
        monkeypatch.setattr("services.runtime.cache.get_redis_client", lambda *a, **k: fake)
        store = MemoryStore(db, tenant_id="t1")
        store.put("a1", "durable.key", {"v": 1}, kind="long_term")
        assert fake.sets == 0

    def test_fail_safe_bypass_when_redis_down(self, db, monkeypatch):
        monkeypatch.setenv("AGENTOS_STORE_TIERING_ENABLED", "true")
        monkeypatch.setattr("services.runtime.cache.get_redis_client", lambda *a, **k: None)
        store = MemoryStore(db, tenant_id="t1")
        store.put("a1", "session.step", {"v": 1}, kind="short_term", ttl_seconds=3600)
        # Falls back to Postgres read; no crash, correct value.
        got = store.get("session.step", worker_id="a1")
        assert got is not None and got["value"] == {"v": 1}

    def test_killswitch_off_skips_cache(self, db, monkeypatch):
        monkeypatch.setenv("AGENTOS_STORE_TIERING_ENABLED", "false")
        fake = FakeRedis()
        monkeypatch.setattr("services.runtime.cache.get_redis_client", lambda *a, **k: fake)
        store = MemoryStore(db, tenant_id="t1")
        store.put("a1", "session.step", {"v": 1}, kind="short_term", ttl_seconds=3600)
        # Kill-switch off → cache never touched.
        assert fake.sets == 0
        got = store.get("session.step", worker_id="a1")
        assert got is not None and got["value"] == {"v": 1}

    def test_long_term_write_invalidates_stale_short_term_cache(self, db, monkeypatch):
        # Coherence guard: a short-term entry is cached, then the same (worker,key)
        # is rewritten as long-term (which is never cached). The next read must
        # return the long-term value from Postgres, not the stale cached one.
        monkeypatch.setenv("AGENTOS_STORE_TIERING_ENABLED", "true")
        fake = FakeRedis()
        monkeypatch.setattr("services.runtime.cache.get_redis_client", lambda *a, **k: fake)
        store = MemoryStore(db, tenant_id="t1")
        store.put("a1", "k", {"v": "short"}, kind="short_term", ttl_seconds=3600)
        assert "stm:t1:a1:k" in fake.store
        store.put("a1", "k", {"v": "long"}, kind="long_term")
        assert "stm:t1:a1:k" not in fake.store  # invalidated
        got = store.get("k", worker_id="a1")
        assert got is not None and got["value"] == {"v": "long"}

    def test_short_term_overwrite_refreshes_cache(self, db, monkeypatch):
        monkeypatch.setenv("AGENTOS_STORE_TIERING_ENABLED", "true")
        fake = FakeRedis()
        monkeypatch.setattr("services.runtime.cache.get_redis_client", lambda *a, **k: fake)
        store = MemoryStore(db, tenant_id="t1")
        store.put("a1", "k", {"v": 1}, kind="short_term", ttl_seconds=3600)
        store.put("a1", "k", {"v": 2}, kind="short_term", ttl_seconds=3600)
        got = store.get("k", worker_id="a1")
        assert got is not None and got["value"] == {"v": 2}

    def test_access_role_enforced_on_cache_hit(self, db, monkeypatch):
        monkeypatch.setenv("AGENTOS_STORE_TIERING_ENABLED", "true")
        fake = FakeRedis()
        monkeypatch.setattr("services.runtime.cache.get_redis_client", lambda *a, **k: fake)
        store = MemoryStore(db, tenant_id="t1")
        store.put("a1", "secret", {"v": 1}, kind="short_term",
                  ttl_seconds=3600, access_role="finance")
        # Wrong role must be denied even though the entry is cached.
        assert store.get("secret", worker_id="a1", caller_role="hr") is None
        assert store.get("secret", worker_id="a1", caller_role="finance") is not None
