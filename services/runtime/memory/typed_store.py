"""Typed worker memory — episodic / semantic / procedural (Wave B2, R-05/R-06/R-08).

Complements the short/long-term KV :class:`~services.runtime.memory.store.MemoryStore`
with the three net-new memory *types*, each with its own typed read/write API,
per-type retention policy (TTL + per-worker row cap), PII redaction before write,
and Prometheus instrumentation.

Isolation: every query is scoped by ``tenant_id`` (fail-closed constructor) and
``worker_id`` — the same tenant+worker isolation the KV store already guarantees.

Semantic recall is brute-force cosine over the per-worker capped row set (the
embeddings are L2-normalized by the R-01 provider, so dot product == cosine).
That stays cheap because the cap bounds the candidate set, and it runs on
PostgreSQL without a pgvector dependency.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Any

from services.api.config import get_memory_policy, get_memory_semantic_top_k
from services.runtime.ai.guard.guard_plane_data import memory_poison
from services.runtime.ai.redactor import RedactionPolicy, Redactor
from services.runtime.knowledge.embedding import get_embedding_provider
from services.runtime.knowledge.metrics import measure_embedding, measure_vector_search
from services.runtime.knowledge.vector_backend import NS_SEMANTIC
from services.runtime.memory import metrics as _m
from services.runtime.memory.store import _compute_poison_score

logger = logging.getLogger(__name__)

# Memory writes are de-identified: mask identity (names/MST/CCCD/invoice → token);
# amounts are NOT PII once de-identified, so they are preserved (per PII policy).
_MEMORY_REDACTION = RedactionPolicy(
    domain="memory",
    feature="worker_memory",
    mask_identity=True,
    mask_sample_values=False,
    preserve_deidentified_amounts=True,
    use_presidio_ner=True,
)


def _redact(payload: Any) -> Any:
    """Redact identity PII from a memory payload before persistence."""
    redacted, _token_map = Redactor().redact(payload, _MEMORY_REDACTION)
    return redacted


class TypedMemoryStore:
    """Per-tenant, per-worker episodic/semantic/procedural memory with policy."""

    def __init__(self, conn: Any, tenant_id: str, *, redact: bool = True):
        if not tenant_id:
            raise ValueError(
                "TypedMemoryStore requires a non-empty tenant_id (fail-closed: "
                "memory is tenant-scoped and must derive from caller identity)."
            )
        self.conn = conn
        self.tenant_id = tenant_id
        self.redact = redact

    # ── internal helpers ────────────────────────────────────────────────────

    @staticmethod
    def _now() -> datetime:
        return datetime.now(timezone.utc)

    def _expires_at(self, kind: str) -> datetime | None:
        ttl, _cap = get_memory_policy(kind)
        return (self._now() + timedelta(seconds=ttl)) if ttl and ttl > 0 else None

    def _maybe_redact(self, payload: Any) -> Any:
        return _redact(payload) if self.redact else payload

    @staticmethod
    def _is_expired(expires_at: Any, now: datetime) -> bool:
        if not expires_at:
            return False
        if isinstance(expires_at, str):
            exp = datetime.fromisoformat(expires_at)
            exp = exp if exp.tzinfo else exp.replace(tzinfo=timezone.utc)
        else:
            exp = expires_at if expires_at.tzinfo else expires_at.replace(tzinfo=timezone.utc)
        return now > exp

    def _enforce_cap(self, table: str, worker_id: str, kind: str) -> int:
        """Evict oldest rows for (tenant, worker) beyond the per-kind cap.

        Retention-order (oldest ``id`` first) eviction — bounds unbounded growth
        per the R-06 "don't store everything" policy. Returns rows evicted.
        """
        _ttl, cap = get_memory_policy(kind)
        if not cap or cap <= 0:
            return 0
        with self.conn.cursor() as cur:
            cur.execute(
                f"SELECT id FROM {table} WHERE tenant_id=%s AND worker_id=%s "  # noqa: S608 - table is a fixed internal literal, never user input
                "ORDER BY id DESC LIMIT 1 OFFSET %s",
                (self.tenant_id, worker_id, cap),
            )
            row = cur.fetchone()
            if row is None:
                return 0
            threshold_id = row["id"] if isinstance(row, dict) else row[0]
            cur.execute(
                f"DELETE FROM {table} WHERE tenant_id=%s AND worker_id=%s AND id<=%s",  # noqa: S608 - fixed internal table literal
                (self.tenant_id, worker_id, threshold_id),
            )
            evicted = cur.rowcount
        self.conn.commit()
        _m.record_evictions(kind, "lru", evicted)
        return evicted

    # ── episodic memory ─────────────────────────────────────────────────────

    def remember_episode(
        self, worker_id: str, event_type: str, payload: Any,
        run_id: str = "",
    ) -> dict:
        """Record a run-episode event (redacted). Returns ``{id, poison_score}``."""
        with _m.measure_memory("remember_episode", "episodic"):
            safe = self._maybe_redact(payload)
            poison = max(_compute_poison_score(safe), memory_poison(worker_id, event_type, safe))
            payload_json = json.dumps(safe, default=str)
            expires_at = self._expires_at("episodic")
            with self.conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO worker_episodic "
                    "(tenant_id, worker_id, run_id, event_type, payload, poison_score, expires_at, created_at) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                    (self.tenant_id, worker_id, run_id, event_type, payload_json,
                     poison, expires_at, self._now()),
                )
                row = cur.fetchone()
            self.conn.commit()
            self._enforce_cap("worker_episodic", worker_id, "episodic")
            return {"id": row["id"] if isinstance(row, dict) else row[0], "poison_score": poison}

    def recall_episodes(
        self, worker_id: str, run_id: str | None = None,
        event_type: str | None = None, limit: int = 20,
    ) -> list[dict]:
        """Recall recent episodes for a worker (newest first), excluding expired."""
        with _m.measure_memory("recall_episodes", "episodic"):
            conds = ["tenant_id=%s", "worker_id=%s"]
            params: list[Any] = [self.tenant_id, worker_id]
            if run_id is not None:
                conds.append("run_id=%s")
                params.append(run_id)
            if event_type is not None:
                conds.append("event_type=%s")
                params.append(event_type)
            sql = (
                "SELECT * FROM worker_episodic WHERE " + " AND ".join(conds)
                + " ORDER BY id DESC LIMIT %s"
            )
            params.append(max(1, limit))
            with self.conn.cursor() as cur:
                cur.execute(sql, tuple(params))
                rows = [dict(r) for r in cur.fetchall()]
        now = self._now()
        out: list[dict] = []
        for r in rows:
            if self._is_expired(r.get("expires_at"), now):
                continue
            if isinstance(r.get("payload"), str):
                try:
                    r["payload"] = json.loads(r["payload"])
                except (json.JSONDecodeError, TypeError):
                    pass
            out.append(r)
        return out

    # ── semantic memory ─────────────────────────────────────────────────────

    def remember_semantic(
        self, worker_id: str, text: str, source_ref: str = "",
        metadata: dict | None = None,
    ) -> dict:
        """Embed + store a semantic memory (text redacted before embed/store)."""
        with _m.measure_memory("remember_semantic", "semantic"):
            safe_text = self._maybe_redact(text)
            if not isinstance(safe_text, str):
                safe_text = json.dumps(safe_text, default=str)
            poison = max(_compute_poison_score(safe_text),
                         memory_poison(worker_id, source_ref or "semantic", safe_text))
            provider = get_embedding_provider()
            from services.api.config import get_embedding_backend
            with measure_embedding(backend=get_embedding_backend()):
                embedding = provider.embed([safe_text], kind="passage")[0]
            expires_at = self._expires_at("semantic")
            with self.conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO worker_semantic "
                    "(tenant_id, worker_id, source_ref, text, embedding, model_id, dim, metadata, poison_score, expires_at, created_at) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                    (self.tenant_id, worker_id, source_ref, safe_text,
                     json.dumps(embedding), provider.model_id, provider.dim,
                     json.dumps(metadata or {}), poison, expires_at, self._now()),
                )
                row = cur.fetchone()
            self.conn.commit()
            self._enforce_cap("worker_semantic", worker_id, "semantic")
            return {"id": row["id"] if isinstance(row, dict) else row[0], "poison_score": poison}

    def recall_semantic(
        self, worker_id: str, query: str, k: int | None = None,
    ) -> list[dict]:
        """Top-k semantic neighbours for ``query`` scoped to (tenant, worker).

        Vector ranking is delegated to the serving-tier :class:`VectorBackend`
        (ADR-0031) — the former inline Python cosine scan now lives in the
        backend, so the store is swappable (pgvector → Qdrant) by config.
        """
        top_k = k if k is not None else get_memory_semantic_top_k()
        with _m.measure_memory("recall_semantic", "semantic"):
            provider = get_embedding_provider()
            from services.api.config import get_embedding_backend
            with measure_embedding(backend=get_embedding_backend()):
                q_vec = provider.embed([query], kind="query")[0]

            backend = self._vector_backend()
            with measure_vector_search(backend=backend.name, namespace=NS_SEMANTIC):
                hits = backend.search(
                    namespace=NS_SEMANTIC,
                    tenant_id=self.tenant_id,
                    query_vector=q_vec,
                    top_k=max(1, top_k),
                    filters={"worker_id": worker_id},
                )

        out: list[dict] = []
        for h in hits:
            r = dict(h.payload)
            if isinstance(r.get("metadata"), str):
                try:
                    r["metadata"] = json.loads(r["metadata"])
                except (json.JSONDecodeError, TypeError):
                    pass
            r.pop("embedding", None)
            r["score"] = h.score
            out.append(r)
        return out

    def _vector_backend(self):
        """Resolve the serving-tier vector backend for semantic recall.

        Kill-switch (ADR-0031): when store tiering is disabled, bind pgvector
        straight to this connection (fail-safe degrade to Postgres).
        """
        from services.api.config import get_store_tiering_enabled
        from services.runtime.knowledge.vector_backend import (
            PgVectorBackend,
            get_vector_backend,
        )

        if not get_store_tiering_enabled():
            return PgVectorBackend(self.conn)
        return get_vector_backend(self.conn)

    # ── procedural memory (curated/human-approved) ──────────────────────────

    def upsert_procedure(
        self, worker_id: str, skill_key: str, steps: list,
        description: str = "", approved: bool = False,
    ) -> dict:
        """Insert or update a curated procedure (idempotent on skill_key)."""
        with _m.measure_memory("upsert_procedure", "procedural"):
            steps_json = json.dumps(steps, default=str)
            now = self._now()
            with self.conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO worker_procedural "
                    "(tenant_id, worker_id, skill_key, steps, description, approved, created_at, updated_at) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, %s) "
                    "ON CONFLICT (tenant_id, worker_id, skill_key) DO UPDATE SET "
                    "steps=EXCLUDED.steps, description=EXCLUDED.description, "
                    "approved=EXCLUDED.approved, updated_at=EXCLUDED.updated_at "
                    "RETURNING id",
                    (self.tenant_id, worker_id, skill_key, steps_json, description,
                     approved, now, now),
                )
                row = cur.fetchone()
            self.conn.commit()
            return {"id": row["id"] if isinstance(row, dict) else row[0]}

    def get_procedure(
        self, worker_id: str, skill_key: str, approved_only: bool = True,
    ) -> dict | None:
        """Fetch a procedure by key. Workers read approved procedures only."""
        with _m.measure_memory("get_procedure", "procedural"):
            sql = "SELECT * FROM worker_procedural WHERE tenant_id=%s AND worker_id=%s AND skill_key=%s"
            params: list[Any] = [self.tenant_id, worker_id, skill_key]
            if approved_only:
                sql += " AND approved=%s"
                params.append(True)
            with self.conn.cursor() as cur:
                cur.execute(sql, tuple(params))
                row = cur.fetchone()
            if row is None:
                return None
            r = dict(row)
            if isinstance(r.get("steps"), str):
                try:
                    r["steps"] = json.loads(r["steps"])
                except (json.JSONDecodeError, TypeError):
                    pass
            return r

    def list_procedures(self, worker_id: str, approved_only: bool = True) -> list[dict]:
        """List procedures for a worker (approved only by default)."""
        with _m.measure_memory("get_procedure", "procedural"):
            sql = "SELECT * FROM worker_procedural WHERE tenant_id=%s AND worker_id=%s"
            params: list[Any] = [self.tenant_id, worker_id]
            if approved_only:
                sql += " AND approved=%s"
                params.append(True)
            sql += " ORDER BY skill_key ASC"
            with self.conn.cursor() as cur:
                cur.execute(sql, tuple(params))
                rows = [dict(r) for r in cur.fetchall()]
        for r in rows:
            if isinstance(r.get("steps"), str):
                try:
                    r["steps"] = json.loads(r["steps"])
                except (json.JSONDecodeError, TypeError):
                    pass
        return rows

    def record_procedure_outcome(self, worker_id: str, skill_key: str, success: bool) -> None:
        """Bump success/failure stats for a procedure (no-op if absent)."""
        col = "success_count" if success else "failure_count"
        with self.conn.cursor() as cur:
            cur.execute(
                f"UPDATE worker_procedural SET {col}={col}+1, updated_at=%s "  # noqa: S608 - col is a fixed internal literal, not user input
                "WHERE tenant_id=%s AND worker_id=%s AND skill_key=%s",
                (self._now(), self.tenant_id, worker_id, skill_key),
            )
        self.conn.commit()
