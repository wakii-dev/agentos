"""Worker memory store — put, get, query, expire_stale.

Access control by role. Poisoning detection via anomaly scoring.

Short-term entries (``kind='short_term'``) additionally use a Redis
read/write-through cache (ADR-0031 serving tier): Postgres stays the durable
source of truth (always written first), and the hot KV read is served from Redis
when available. The cache is **fail-safe** — when tiering is off or Redis is
down, every path degrades to Postgres with no behaviour change.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timedelta, timezone
from typing import Any

from services.runtime.ai.guard.guard_plane_data import memory_poison

logger = logging.getLogger(__name__)

# Redis key namespace for short-term memory entries.
_STM_PREFIX = "stm"

# Prompt injection keywords for poisoning detection
_INJECTION_PATTERNS = re.compile(
    r"(?i)(ignore previous|system prompt|you are now|forget all|"
    r"disregard|override instructions|jailbreak|DAN mode)",
)


def _compute_poison_score(value: Any) -> float:
    """Compute anomaly/poisoning score for a memory value. 0.0=clean, 1.0=suspicious."""
    score = 0.0
    text = json.dumps(value) if not isinstance(value, str) else value

    if len(text) > 10000:
        score += 0.3
    elif len(text) > 5000:
        score += 0.1

    control_chars = sum(1 for c in text if ord(c) < 32 and c not in "\n\r\t")
    if len(text) > 0 and control_chars / len(text) > 0.05:
        score += 0.3

    matches = _INJECTION_PATTERNS.findall(text)
    if matches:
        score += min(0.4, len(matches) * 0.2)

    return min(score, 1.0)


class MemoryStore:
    """Per-tenant, role-gated worker memory with TTL and poisoning detection."""

    def __init__(self, conn: Any, tenant_id: str):
        self.conn = conn
        self.tenant_id = tenant_id

    # ── serving-tier cache helpers (ADR-0031) ────────────────────────────────

    def _cache(self) -> Any | None:
        """Redis client for the short-term cache, or None when degraded.

        Returns None (→ pure-Postgres path) when the tiering kill-switch is off
        or Redis is unavailable — fail-safe degrade.
        """
        from services.api.config import get_store_tiering_enabled

        if not get_store_tiering_enabled():
            return None
        from services.runtime.cache import get_redis_client

        return get_redis_client()

    def _stm_key(self, worker_id: str, key: str) -> str:
        return f"{_STM_PREFIX}:{self.tenant_id}:{worker_id}:{key}"

    def _cache_write_short_term(self, entry: dict, ttl_seconds: int | None) -> None:
        """Write-through a short-term entry to Redis (best-effort)."""
        from services.runtime.memory import metrics as _m

        worker_id = entry.get("worker_id")
        if not worker_id or not ttl_seconds or ttl_seconds <= 0:
            return
        client = self._cache()
        if client is None:
            _m.record_cache_op("put", "bypass")
            return
        try:
            client.set(
                self._stm_key(worker_id, entry["key"]),
                json.dumps(entry, default=str),
                ex=int(ttl_seconds),
            )
            _m.record_cache_op("put", "write")
        except Exception as exc:  # noqa: BLE001 - cache write must never fail the put
            logger.debug("short-term cache write skipped: %s", exc)
            _m.record_cache_op("put", "error")

    def _cache_invalidate_short_term(self, worker_id: str | None, key: str) -> None:
        """Drop any cached short-term entry for (worker, key) — best-effort.

        Coherence guard: a newer write that does NOT itself populate the cache
        (a long-term write, or a short-term write with no positive TTL) must
        evict the stale short-term entry so the next read-through does not serve
        the superseded value from Redis.
        """
        if not worker_id:
            return
        client = self._cache()
        if client is None:
            return
        try:
            client.delete(self._stm_key(worker_id, key))
        except Exception as exc:  # noqa: BLE001 - invalidation must never fail the put
            logger.debug("short-term cache invalidation skipped: %s", exc)

    def put(
        self,
        worker_id: str,
        key: str,
        value: Any,
        kind: str = "short_term",
        ttl_seconds: int | None = 3600,
        access_role: str | None = None,
    ) -> dict:
        """Store a memory entry. Returns dict with id and poison_score."""
        if kind not in ("short_term", "long_term"):
            raise ValueError("kind must be 'short_term' or 'long_term'")
        if kind == "long_term":
            ttl_seconds = None

        now = datetime.now(timezone.utc)
        expires_at = (now + timedelta(seconds=ttl_seconds)) if ttl_seconds else None
        poison_score = max(_compute_poison_score(value), memory_poison(worker_id, key, value))
        # worker_memory.value is JSONB: a bare string ("hello") is NOT valid JSON and
        # psycopg rejects it (InvalidTextRepresentation) — the SQLite TEXT column masked
        # this. Always JSON-serialize: a str → a JSON string ('"hello"'), which the read
        # path (_finalize_entry json.loads guard + psycopg JSONB auto-deserialize) round-
        # trips back to the original value. (PG-only harness: surfaced by test_worker_memory.)
        value_json = json.dumps(value)

        with self.conn.cursor() as cur:
            cur.execute(
                "INSERT INTO worker_memory (worker_id, tenant_id, kind, key, value, ttl_seconds, expires_at, access_role, poison_score, created_at) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                (worker_id, self.tenant_id, kind, key, value_json, ttl_seconds,
                 expires_at, access_role, poison_score, now),
            )
            row = cur.fetchone()
        self.conn.commit()  # Postgres is the durable source of truth (write first).

        # Keep the serving-tier cache coherent with this write. A hot short-term
        # entry (positive TTL) is written through; anything else (long-term, or a
        # short-term write with no positive TTL) must invalidate any stale cached
        # entry for the same (worker, key) so the next read-through is correct.
        if kind == "short_term" and ttl_seconds and ttl_seconds > 0:
            self._cache_write_short_term(
                {
                    "id": row["id"],
                    "worker_id": worker_id,
                    "tenant_id": self.tenant_id,
                    "kind": kind,
                    "key": key,
                    "value": value_json,
                    "expires_at": expires_at.isoformat() if expires_at else None,
                    "access_role": access_role,
                    "poison_score": poison_score,
                },
                ttl_seconds,
            )
        else:
            self._cache_invalidate_short_term(worker_id, key)
        return {"id": row["id"], "poison_score": poison_score}

    def get(self, key: str, worker_id: str | None = None, caller_role: str | None = None) -> dict | None:
        """Get latest non-expired memory entry by key. Checks access_role.

        Read-through: for a known ``worker_id`` the short-term serving-tier cache
        is consulted first; on a miss we read Postgres (source of truth) and
        backfill the cache for the next read. Long-term keys and unscoped reads
        always go to Postgres.
        """
        now = datetime.now(timezone.utc)

        cached = self._cache_read_short_term(worker_id, key) if worker_id else None
        if cached is not None:
            return self._finalize_entry(cached, now, caller_role)

        sql = "SELECT * FROM worker_memory WHERE tenant_id=%s AND key=%s"
        params: list[Any] = [self.tenant_id, key]
        if worker_id:
            sql += " AND worker_id=%s"
            params.append(worker_id)
        sql += " ORDER BY id DESC LIMIT 1"
        with self.conn.cursor() as cur:
            cur.execute(sql, tuple(params))
            entry = cur.fetchone()
        if not entry:
            return None
        entry = dict(entry)

        # Backfill the cache for hot short-term keys (best-effort).
        if worker_id and entry.get("kind") == "short_term":
            self._cache_backfill_short_term(entry, now)

        return self._finalize_entry(entry, now, caller_role)

    def _finalize_entry(
        self, entry: dict, now: datetime, caller_role: str | None,
    ) -> dict | None:
        """Apply expiry + access-role checks and parse the value. None if filtered."""
        expires_at = entry.get("expires_at")
        if expires_at:
            if isinstance(expires_at, str):
                exp = datetime.fromisoformat(expires_at)
                exp = exp if exp.tzinfo else exp.replace(tzinfo=timezone.utc)
            else:
                exp = expires_at if expires_at.tzinfo else expires_at.replace(tzinfo=timezone.utc)
            if now > exp:
                return None

        required_role = entry.get("access_role")
        if required_role and caller_role != required_role:
            return None

        val = entry.get("value")
        if isinstance(val, str):
            try:
                entry["value"] = json.loads(val)
            except (json.JSONDecodeError, TypeError):
                pass
        return entry

    def _cache_read_short_term(self, worker_id: str, key: str) -> dict | None:
        """Read a short-term entry from Redis. None on miss/degrade."""
        from services.runtime.memory import metrics as _m

        client = self._cache()
        if client is None:
            _m.record_cache_op("get", "bypass")
            return None
        try:
            raw = client.get(self._stm_key(worker_id, key))
        except Exception as exc:  # noqa: BLE001 - cache read must never fail the get
            logger.debug("short-term cache read skipped: %s", exc)
            _m.record_cache_op("get", "error")
            return None
        if raw is None:
            _m.record_cache_op("get", "miss")
            return None
        try:
            entry = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            _m.record_cache_op("get", "error")
            return None
        _m.record_cache_op("get", "hit")
        return entry

    def _cache_backfill_short_term(self, entry: dict, now: datetime) -> None:
        """Populate the cache from a DB row using its remaining TTL (best-effort)."""
        expires_at = entry.get("expires_at")
        ttl_remaining: int | None = None
        if expires_at:
            if isinstance(expires_at, str):
                exp = datetime.fromisoformat(expires_at)
                exp = exp if exp.tzinfo else exp.replace(tzinfo=timezone.utc)
            else:
                exp = expires_at if expires_at.tzinfo else expires_at.replace(tzinfo=timezone.utc)
            ttl_remaining = int((exp - now).total_seconds())
            if ttl_remaining <= 0:
                return  # already expired — nothing to cache
        else:
            return  # no TTL → not a hot short-term ephemeral key; skip
        val = entry.get("value")
        self._cache_write_short_term(
            {
                "id": entry.get("id"),
                "worker_id": entry.get("worker_id"),
                "tenant_id": self.tenant_id,
                "kind": "short_term",
                "key": entry.get("key"),
                "value": val if isinstance(val, str) else json.dumps(val, default=str),
                "expires_at": exp.isoformat(),
                "access_role": entry.get("access_role"),
                "poison_score": entry.get("poison_score"),
            },
            ttl_remaining,
        )

    def query(self, worker_id: str | None = None, kind: str | None = None, prefix: str | None = None) -> list[dict]:
        """Query memory entries with filters. Excludes expired."""
        now = datetime.now(timezone.utc)
        conditions = ["tenant_id=%s"]
        params: list[Any] = [self.tenant_id]

        if worker_id:
            conditions.append("worker_id=%s")
            params.append(worker_id)
        if kind:
            conditions.append("kind=%s")
            params.append(kind)
        if prefix:
            conditions.append("key LIKE %s")
            params.append(f"{prefix}%")

        sql = f"SELECT * FROM worker_memory WHERE {' AND '.join(conditions)} ORDER BY id DESC LIMIT 100"

        with self.conn.cursor() as cur:
            cur.execute(sql, tuple(params))
            rows = [dict(r) for r in cur.fetchall()]

        # Filter expired
        results = []
        for entry in rows:
            expires_at = entry.get("expires_at")
            if expires_at:
                if isinstance(expires_at, str):
                    exp = datetime.fromisoformat(expires_at).replace(tzinfo=timezone.utc)
                else:
                    exp = expires_at if expires_at.tzinfo else expires_at.replace(tzinfo=timezone.utc)
                if now > exp:
                    continue
            if isinstance(entry.get("value"), str):
                try:
                    entry["value"] = json.loads(entry["value"])
                except (json.JSONDecodeError, TypeError):
                    pass
            results.append(entry)
        return results

    def expire_stale(self) -> int:
        """Delete expired short-term entries. Returns count deleted."""
        now = datetime.now(timezone.utc)
        with self.conn.cursor() as cur:
            cur.execute(
                "DELETE FROM worker_memory WHERE expires_at IS NOT NULL AND expires_at < %s",
                (now,),
            )
            count = cur.rowcount
        self.conn.commit()
        return count
