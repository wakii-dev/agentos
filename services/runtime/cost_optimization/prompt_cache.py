"""Prompt caching — LRU + content-hash with per-tenant namespace.

Opt-out for prompts containing PII (respects redactor).
TTL configurable per tenant.
"""
from __future__ import annotations

import hashlib
import logging
import time
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger("agentops.cost_optimization.prompt_cache")


@dataclass
class CacheEntry:
    """Single cached prompt response."""
    key: str
    response: str
    created_at: float
    ttl_seconds: float
    hit_count: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)

    def is_expired(self, now: float | None = None) -> bool:
        now = now or time.time()
        return (now - self.created_at) > self.ttl_seconds


class PromptCache:
    """LRU prompt cache with content-hash keys and PII opt-out.

    Per-tenant namespace isolation. Respects redactor by refusing to cache
    prompts flagged as containing PII.
    """

    def __init__(
        self,
        max_size: int = 1000,
        default_ttl: float = 3600.0,
    ) -> None:
        self.max_size = max_size
        self.default_ttl = default_ttl
        # tenant_id → OrderedDict[hash_key, CacheEntry]
        self._stores: dict[str, OrderedDict[str, CacheEntry]] = {}
        self._hits = 0
        self._misses = 0

    @staticmethod
    def _hash_prompt(prompt: str, model: str) -> str:
        """Content-hash for cache key."""
        content = f"{model}:{prompt}"
        return hashlib.sha256(content.encode()).hexdigest()[:32]

    def get(
        self, prompt: str, model: str, tenant_id: str = "default",
        now: float | None = None,
    ) -> str | None:
        """Lookup cached response. Returns None on miss or expired."""
        now = now or time.time()
        store = self._stores.get(tenant_id)
        if store is None:
            self._misses += 1
            return None

        key = self._hash_prompt(prompt, model)
        entry = store.get(key)
        if entry is None:
            self._misses += 1
            return None

        if entry.is_expired(now):
            del store[key]
            self._misses += 1
            return None

        # Move to end (most recently used)
        store.move_to_end(key)
        entry.hit_count += 1
        self._hits += 1
        return entry.response

    def put(
        self,
        prompt: str,
        model: str,
        response: str,
        tenant_id: str = "default",
        ttl: float | None = None,
        contains_pii: bool = False,
        now: float | None = None,
    ) -> bool:
        """Cache a response. Returns False if rejected (PII opt-out)."""
        if contains_pii:
            logger.debug("Cache SKIP: prompt contains PII, tenant=%s", tenant_id)
            return False

        now = now or time.time()
        ttl = ttl if ttl is not None else self.default_ttl
        key = self._hash_prompt(prompt, model)

        if tenant_id not in self._stores:
            self._stores[tenant_id] = OrderedDict()
        store = self._stores[tenant_id]

        # Evict LRU if at capacity
        while len(store) >= self.max_size:
            store.popitem(last=False)

        store[key] = CacheEntry(
            key=key, response=response, created_at=now, ttl_seconds=ttl,
        )
        return True

    def invalidate(self, tenant_id: str) -> int:
        """Invalidate all entries for a tenant. Returns count evicted."""
        store = self._stores.pop(tenant_id, None)
        return len(store) if store else 0

    def stats(self) -> dict[str, Any]:
        """Cache statistics."""
        total_entries = sum(len(s) for s in self._stores.values())
        total_requests = self._hits + self._misses
        hit_rate = (self._hits / total_requests) if total_requests > 0 else 0.0
        return {
            "total_entries": total_entries,
            "tenants": len(self._stores),
            "hits": self._hits,
            "misses": self._misses,
            "hit_rate": round(hit_rate, 4),
        }
