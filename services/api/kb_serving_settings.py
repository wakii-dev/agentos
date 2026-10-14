"""Environment-backed tunables for LLM serving efficiency + stability.

Spec ``docs/specs/llm-cache-and-serving.html`` (answer cache, singleflight, rewrite
cache, FAQ promotion) and TD-0313 (per-pod LLM concurrency, guard timeout). Kept in
this focused mixin so the grandfathered ``config.py`` stays a facade and does not
grow (code-health ratchet). Every default is the SAFE one: the answer cache is on
only for exact keys, semantic hits are OFF (spec OQ-1, B 2026-10-11).
"""
from __future__ import annotations

try:
    from pydantic import Field
except ImportError:  # pragma: no cover
    def Field(**kw):  # type: ignore
        return kw.get("default")

from .extraction_settings import ExtractionSettings


class KbServingSettings(ExtractionSettings):  # type: ignore[misc]
    # ── verified-answer cache (spec R-1…R-4) ──
    answer_cache_enabled: bool = Field(default=True, validation_alias="AGENTOPS_ANSWER_CACHE_ENABLED")
    #: Safety TTL for garbage collection; correctness comes from source-version
    #: invalidation (R-3), not from expiry (spec OQ-2: 7 days).
    answer_cache_ttl_s: int = Field(default=7 * 24 * 3600, validation_alias="AGENTOPS_ANSWER_CACHE_TTL_S", ge=0)
    answer_cache_semantic_enabled: bool = Field(default=False, validation_alias="AGENTOPS_ANSWER_CACHE_SEMANTIC_ENABLED")
    answer_cache_semantic_tau: float = Field(default=0.97, validation_alias="AGENTOPS_ANSWER_CACHE_SEMANTIC_TAU", ge=0.0, le=1.0)
    # ── singleflight (R-5) ──
    singleflight_wait_s: float = Field(default=60.0, validation_alias="AGENTOPS_SINGLEFLIGHT_WAIT_S", ge=0.0)
    # ── rewrite cache (R-6) ──
    rewrite_cache_ttl_s: int = Field(default=24 * 3600, validation_alias="AGENTOPS_REWRITE_CACHE_TTL_S", ge=0)
    # ── FAQ promotion (R-7; spec OQ-3: N=5 within 30 days) ──
    faq_promote_min_hits: int = Field(default=5, validation_alias="AGENTOPS_FAQ_PROMOTE_MIN_HITS", ge=1)
    faq_promote_window_days: int = Field(default=30, validation_alias="AGENTOPS_FAQ_PROMOTE_WINDOW_DAYS", ge=1)
    # ── stability under a slow model (TD-0313) ──
    #: Max simultaneous blocking LLM calls per process; excess waits (bounded) then
    #: fails as unavailable — keeps the request threadpool free for /health.
    llm_max_concurrency: int = Field(default=8, validation_alias="AGENTOPS_LLM_MAX_CONCURRENCY", ge=1)
    llm_concurrency_wait_s: float = Field(default=30.0, validation_alias="AGENTOPS_LLM_CONCURRENCY_WAIT_S", ge=0.0)
    #: Read timeout for the small guard model (it answers ~20 tokens).
    guard_timeout_s: float = Field(default=10.0, validation_alias="AGENTOPS_GUARD_TIMEOUT_S", gt=0.0)

    # ── enterprise-scale-25k (spec R-7…R-17). Stage 0 adds every knob up front so
    #    parallel agents never edit this file concurrently. ──
    #: SSE bus transport: "auto" (Redis pub/sub when reachable, else in-process),
    #: "redis" (required — fail loud at startup), "memory" (single replica only).
    sse_bus_mode: str = Field(default="auto", validation_alias="AGENTOPS_SSE_BUS_MODE")
    #: Logical Redis URLs per purpose (R-17). Empty ⇒ fall back to REDIS_URL.
    redis_cache_url: str = Field(default="", validation_alias="AGENTOPS_REDIS_CACHE_URL")
    redis_lock_url: str = Field(default="", validation_alias="AGENTOPS_REDIS_LOCK_URL")
    redis_pubsub_url: str = Field(default="", validation_alias="AGENTOPS_REDIS_PUBSUB_URL")
    #: Redis Sentinel (R-11): comma list host:port; empty ⇒ plain URL mode.
    redis_sentinels: str = Field(default="", validation_alias="AGENTOPS_REDIS_SENTINELS")
    redis_sentinel_master: str = Field(default="mymaster", validation_alias="AGENTOPS_REDIS_SENTINEL_MASTER")
    #: Read-replica DSN for read-only paths (retrieval, audit reads). Empty ⇒ primary.
    db_read_url: str = Field(default="", validation_alias="AGENTOPS_DB_READ_URL")
    # ── quotas (R-8): token bucket, requests per minute ──
    quota_enabled: bool = Field(default=True, validation_alias="AGENTOPS_QUOTA_ENABLED")
    quota_user_rpm: int = Field(default=20, validation_alias="AGENTOPS_QUOTA_USER_RPM", ge=1)
    quota_tenant_rpm: int = Field(default=3000, validation_alias="AGENTOPS_QUOTA_TENANT_RPM", ge=1)
    # ── admission / backpressure (R-13) ──
    admission_max_inflight: int = Field(default=64, validation_alias="AGENTOPS_ADMISSION_MAX_INFLIGHT", ge=1)
    admission_queue_wait_s: float = Field(default=8.0, validation_alias="AGENTOPS_ADMISSION_QUEUE_WAIT_S", ge=0.0)
    # ── progressive verified streaming (OQ-9 b / T-14) ──
    stream_guard_batch_sentences: int = Field(default=3, validation_alias="AGENTOPS_STREAM_GUARD_BATCH_SENTENCES", ge=1)

