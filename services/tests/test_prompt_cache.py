"""Tests for prompt caching — WS 3.5 Deliverable 3."""
from __future__ import annotations

import time

import pytest

from services.runtime.cost_optimization.prompt_cache import PromptCache


class TestPromptCacheBasic:
    """Basic cache operations."""

    def setup_method(self):
        self.cache = PromptCache(max_size=5, default_ttl=60.0)

    def test_put_and_get(self):
        self.cache.put("hello", "sonnet", "world", tenant_id="t1")
        result = self.cache.get("hello", "sonnet", tenant_id="t1")
        assert result == "world"

    def test_miss_returns_none(self):
        result = self.cache.get("nonexistent", "sonnet", tenant_id="t1")
        assert result is None

    def test_different_models_different_keys(self):
        self.cache.put("hello", "sonnet", "response-sonnet", tenant_id="t1")
        self.cache.put("hello", "haiku", "response-haiku", tenant_id="t1")
        assert self.cache.get("hello", "sonnet", tenant_id="t1") == "response-sonnet"
        assert self.cache.get("hello", "haiku", tenant_id="t1") == "response-haiku"


class TestPromptCacheTenantIsolation:
    """Per-tenant namespace isolation."""

    def setup_method(self):
        self.cache = PromptCache(max_size=100)

    def test_tenants_isolated(self):
        self.cache.put("prompt", "sonnet", "resp-a", tenant_id="tenant-a")
        self.cache.put("prompt", "sonnet", "resp-b", tenant_id="tenant-b")
        assert self.cache.get("prompt", "sonnet", tenant_id="tenant-a") == "resp-a"
        assert self.cache.get("prompt", "sonnet", tenant_id="tenant-b") == "resp-b"

    def test_invalidate_tenant(self):
        self.cache.put("p1", "sonnet", "r1", tenant_id="t1")
        self.cache.put("p2", "sonnet", "r2", tenant_id="t1")
        evicted = self.cache.invalidate("t1")
        assert evicted == 2
        assert self.cache.get("p1", "sonnet", tenant_id="t1") is None


class TestPromptCacheTTL:
    """TTL expiration."""

    def test_expired_entry_returns_none(self):
        cache = PromptCache(default_ttl=10.0)
        now = time.time()
        cache.put("p", "sonnet", "r", tenant_id="t1", now=now)
        # After TTL
        assert cache.get("p", "sonnet", tenant_id="t1", now=now + 11) is None

    def test_not_expired_returns_value(self):
        cache = PromptCache(default_ttl=10.0)
        now = time.time()
        cache.put("p", "sonnet", "r", tenant_id="t1", now=now)
        assert cache.get("p", "sonnet", tenant_id="t1", now=now + 5) == "r"

    def test_custom_ttl(self):
        cache = PromptCache(default_ttl=3600.0)
        now = time.time()
        cache.put("p", "sonnet", "r", tenant_id="t1", ttl=5.0, now=now)
        assert cache.get("p", "sonnet", tenant_id="t1", now=now + 6) is None


class TestPromptCachePIIOptOut:
    """PII opt-out: refuse to cache prompts with PII."""

    def test_pii_prompt_not_cached(self):
        cache = PromptCache()
        result = cache.put("sensitive data", "sonnet", "response", contains_pii=True)
        assert result is False
        assert cache.get("sensitive data", "sonnet") is None

    def test_non_pii_cached(self):
        cache = PromptCache()
        result = cache.put("safe prompt", "sonnet", "response", contains_pii=False)
        assert result is True


class TestPromptCacheLRUEviction:
    """LRU eviction when at capacity."""

    def test_evicts_lru(self):
        cache = PromptCache(max_size=3)
        cache.put("p1", "m", "r1", tenant_id="t")
        cache.put("p2", "m", "r2", tenant_id="t")
        cache.put("p3", "m", "r3", tenant_id="t")
        # Access p1 to make it recently used
        cache.get("p1", "m", tenant_id="t")
        # Add p4 — should evict p2 (least recently used)
        cache.put("p4", "m", "r4", tenant_id="t")
        assert cache.get("p2", "m", tenant_id="t") is None
        assert cache.get("p1", "m", tenant_id="t") == "r1"


class TestPromptCacheStats:
    """Statistics tracking."""

    def test_hit_miss_stats(self):
        cache = PromptCache()
        cache.put("p1", "m", "r1", tenant_id="t")
        cache.get("p1", "m", tenant_id="t")  # hit
        cache.get("p2", "m", tenant_id="t")  # miss
        stats = cache.stats()
        assert stats["hits"] == 1
        assert stats["misses"] == 1
        assert stats["hit_rate"] == 0.5
