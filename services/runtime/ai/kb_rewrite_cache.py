"""Rewrite cache (T-6 / R-6) — Redis via the shared gateway, fail-safe.

Mechanical half of the follow-up rewrite cache: build the key, read, write. The
OUTCOME POLICY (which rewrites may be stored/served) lives with its owner in
:mod:`kb_rewrite`, so this module stays a pure, dependency-light helper (no import
of ``kb_rewrite`` → no cycle) and mirrors the guard engine's verdict cache
(:mod:`services.runtime.ai.guard.engine`) — the one caching pattern in the AI
layer, reused rather than reinvented.

Key = ``kbrw:<tenant>:<sha256(redacted model-history window + question)>``.

The window is the EXACT redacted text the model would see, so a hit serves a
rewrite computed from a **byte-identical** input — as correct as recomputing (both
pass the same deterministic :func:`kb_rewrite.validate_rewrite`), and the only key
that is: a question-only or user-turns-only key collides ACROSS different threads
and would resolve an anaphor against the wrong conversation (measured 767 / 396
cross-context serves on golden ``20261011-guard-full-v6`` — see the stage handoff).

Every entry point is best-effort: the gateway returns ``None`` when Redis is
unreachable and every read/write swallows its own fault, so a cache outage only
costs a recomputation, never a failed turn (code-health §4.1 / §6.6).
"""
from __future__ import annotations

import json
import logging
from typing import Any, Sequence

from prometheus_client import Counter

from services.runtime import redis_keys as rk

logger = logging.getLogger("agentops.runtime.ai.kb_rewrite")

#: Default TTL (1 day) when Settings is unavailable; spec OQ-2 — correctness comes
#: from the input-identical key, TTL is only garbage collection.
_DEFAULT_TTL_S = rk.REWRITE_TTL_S

REWRITE_CACHE = Counter(
    "agentops_kb_rewrite_cache_total",
    "KB follow-up rewrite cache events (a hit avoids a model call)",
    ["event"],  # hit | miss | store
)


def redis_client() -> Any | None:
    """Shared CACHE-purpose Redis client or ``None`` (never raises — fail-safe)."""
    try:
        from services.runtime.cache import get_cache_client

        return get_cache_client()
    except Exception as exc:  # noqa: BLE001 - gateway import/connect best-effort → no cache
        logger.debug("kb_rewrite: redis gateway unavailable, cache off: %s", exc)
        return None


def ttl() -> int:
    """Rewrite-cache TTL (seconds) from Settings; ``0`` disables (spec OQ-2)."""
    try:
        from services.api.config import settings

        return int(getattr(settings, "rewrite_cache_ttl_s", _DEFAULT_TTL_S))
    except Exception:  # noqa: BLE001 - config unavailable → safe default (1 day)
        return _DEFAULT_TTL_S


def key(tenant_id: str, history: Sequence[dict[str, str]], question: str) -> str:
    """``kbrw:v<ver>:<tenant>:<sha256(role\\x1fcontent … \\x1fQ\\x1fquestion)>`` — built
    by the central :mod:`redis_keys`.

    ``history`` is the REDACTED model view (same object :mod:`kb_rewrite` hands the
    model), hashed verbatim so the key matches the model's exact input.
    """
    return rk.rewrite_key(tenant_id, list(history or ()), question)


def load(client: Any | None, cache_key: str) -> dict | None:
    """Decoded payload dict or ``None`` (miss / Redis fault / corrupt). The caller
    decides whether the payload's outcome is servable — this never raises."""
    if client is None:
        return None
    try:
        raw = client.get(cache_key)
    except Exception as exc:  # noqa: BLE001 - Redis read fault → treat as miss (fail-safe)
        logger.debug("kb_rewrite: cache get failed: %s", exc)
        return None
    if not raw:
        return None
    try:
        payload = json.loads(raw)
        return payload if isinstance(payload, dict) else None
    except Exception as exc:  # noqa: BLE001 - corrupt entry → miss
        logger.debug("kb_rewrite: cache entry corrupt: %s", exc)
        return None


def store(client: Any | None, cache_key: str, payload: dict, ttl_s: int) -> None:
    """Write ``payload`` (JSON) with TTL (best-effort; a write fault is fine)."""
    if client is None or ttl_s <= 0:
        return
    try:
        client.setex(cache_key, int(ttl_s), json.dumps(payload, ensure_ascii=False))
        REWRITE_CACHE.labels(event="store").inc()
    except Exception as exc:  # noqa: BLE001 - cache write best-effort; correctness already met
        logger.debug("kb_rewrite: cache set failed: %s", exc)


__all__ = ["REWRITE_CACHE", "key", "load", "redis_client", "store", "ttl"]
