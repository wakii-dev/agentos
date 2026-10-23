"""Per-tenant rate limiting — Redis-backed with in-memory fallback.

WARNING: In-memory fallback is per-process only. Requires replicaCount=1 or Redis.
"""
from __future__ import annotations

import logging
import time
import threading

logger = logging.getLogger("agentos.api.rate_limit")

_tenant_counters: dict[str, list[float]] = {}
_tenant_counters_lock = threading.Lock()
_redis_rl_client: object | None = None  # None = not tried, False = tried & failed


def _get_rl_redis():
    global _redis_rl_client
    if _redis_rl_client is None:
        from .config import get_redis_url
        url = get_redis_url()
        if url:
            try:
                import redis as _redis_mod
                c = _redis_mod.from_url(url, decode_responses=True, socket_timeout=1)
                c.ping()
                _redis_rl_client = c
            except Exception as exc:
                # Degrade to in-memory limiting, but make it observable: a
                # silently-down Redis means per-process (weaker) limits.
                logger.warning("rate-limit Redis unavailable, using in-memory fallback: %s", exc)
                _redis_rl_client = False
        else:
            _redis_rl_client = False
    return _redis_rl_client if _redis_rl_client is not False else None


def check_tenant_limit(tenant_id: str, key: str, limit: int, window_seconds: int) -> bool:
    """Per-tenant rate check. Uses Redis when available, in-memory fallback."""
    r = _get_rl_redis()
    if r:
        try:
            rkey = f"ratelimit:{tenant_id}:{key}"
            count = r.incr(rkey)
            if count == 1:
                r.expire(rkey, window_seconds)
            return count <= limit
        except Exception as exc:
            logger.warning("rate-limit Redis op failed, falling back to in-memory: %s", exc)
    # In-memory fallback (per-process only)
    bucket_key = f"{tenant_id}:{key}"
    now = time.time()
    with _tenant_counters_lock:
        timestamps = _tenant_counters.setdefault(bucket_key, [])
        _tenant_counters[bucket_key] = [t for t in timestamps if now - t < window_seconds]
        if len(_tenant_counters[bucket_key]) >= limit:
            return False
        _tenant_counters[bucket_key].append(now)
        return True


# ── idle-windowed usage totals (teach-compose-v2 OQ-RF1-1: the lesson token budget) ──
# A running total per (tenant, key) that EXPIRES after ``idle_seconds`` without activity:
# every ``add_tenant_usage`` (even of 0) refreshes the window. Redis when available (one
# total across replicas); in-memory per-process fallback otherwise, like the limiter above.
_usage_totals: dict[str, tuple[int, float]] = {}  # bucket → (total, last activity epoch)


def _now() -> float:
    """Clock of the usage windows (one seam, so a test can move time without touching JWTs)."""
    return time.time()


def _usage_alive(bucket_key: str, idle_seconds: int, now: float) -> int:
    total, last = _usage_totals.get(bucket_key, (0, 0.0))
    if now - last >= idle_seconds:
        _usage_totals.pop(bucket_key, None)
        return 0
    return total


def peek_tenant_usage(tenant_id: str, key: str, idle_seconds: int) -> int:
    """The running total of ``key`` (0 once idle for ``idle_seconds``). Never writes."""
    r = _get_rl_redis()
    if r:
        try:
            return int(r.get(f"usage:{tenant_id}:{key}") or 0)
        except Exception as exc:  # noqa: BLE001 - degrade to in-memory, observable
            logger.warning("usage Redis get failed, falling back to in-memory: %s", exc)
    with _tenant_counters_lock:
        return _usage_alive(f"{tenant_id}:{key}", idle_seconds, _now())


def add_tenant_usage(tenant_id: str, key: str, amount: int, idle_seconds: int) -> int:
    """Add ``amount`` (>= 0) to the running total, restart its idle window; the new total."""
    amount = max(0, int(amount))
    r = _get_rl_redis()
    if r:
        try:
            rkey = f"usage:{tenant_id}:{key}"
            total = int(r.incrby(rkey, amount))
            r.expire(rkey, max(1, int(idle_seconds)))
            return total
        except Exception as exc:  # noqa: BLE001 - degrade to in-memory, observable
            logger.warning("usage Redis incr failed, falling back to in-memory: %s", exc)
    bucket_key = f"{tenant_id}:{key}"
    now = _now()
    with _tenant_counters_lock:
        total = _usage_alive(bucket_key, idle_seconds, now) + amount
        _usage_totals[bucket_key] = (total, now)
        return total


def _reset_rate_limits() -> None:
    """Test helper — reset in-memory counters + usage totals (and the TD-0077 probe-bypass grants)."""
    with _tenant_counters_lock:
        _tenant_counters.clear()
        _usage_totals.clear()
    with _probe_bypass_lock:
        _probe_bypass.clear()


# ── TD-0077: one-time post-apply probe-bypass grant ──────────────────────────
# A remediation ``apply`` proves the destination alive/VERIFIED through the ONE session
# gate (``_assert_destination_live``). The FE then MUST re-probe to refresh the badge, but
# that immediate re-probe would be rejected by the per-session probe cooldown (1 / 20s) with
# a FALSE 429 even though liveness was just proven. So apply GRANTS a one-time bypass keyed
# by (tenant, session_key); the probe route CONSUMES it to skip the cooldown for exactly one
# probe. It is truthful — the probe still runs and observes real portal state; only the RATE
# limit is relaxed, and only once. Short TTL so an unused grant self-expires.
_PROBE_BYPASS_TTL_S = 120
_probe_bypass: dict[str, float] = {}
_probe_bypass_lock = threading.Lock()


def _probe_bypass_key(tenant_id: str, session_key: str) -> str:
    return f"probe_bypass:{tenant_id}:{session_key}"


def grant_probe_bypass(tenant_id: str, session_key: str) -> None:
    """Grant a ONE-TIME cooldown bypass for the next probe of ``session_key`` (TD-0077).

    Redis when available (survives across pods for a load-balanced FE); in-memory fallback
    otherwise. Idempotent — re-granting just refreshes the TTL."""
    r = _get_rl_redis()
    if r:
        try:
            r.set(_probe_bypass_key(tenant_id, session_key), "1", ex=_PROBE_BYPASS_TTL_S)
            return
        except Exception as exc:  # noqa: BLE001 - degrade to in-memory, observable
            logger.warning("probe-bypass Redis set failed, using in-memory fallback: %s", exc)
    with _probe_bypass_lock:
        _probe_bypass[_probe_bypass_key(tenant_id, session_key)] = time.time() + _PROBE_BYPASS_TTL_S


def consume_probe_bypass(tenant_id: str, session_key: str) -> bool:
    """Atomically CONSUME a one-time probe-bypass grant; ``True`` when one existed (TD-0077).

    ``DELETE`` (Redis) / ``pop`` (in-memory) is the atomic one-time gate — a second call
    returns ``False``, so the bypass can never be replayed to defeat the cooldown."""
    r = _get_rl_redis()
    if r:
        try:
            return bool(r.delete(_probe_bypass_key(tenant_id, session_key)))
        except Exception as exc:  # noqa: BLE001 - degrade to in-memory, observable
            logger.warning("probe-bypass Redis delete failed, using in-memory fallback: %s", exc)
    with _probe_bypass_lock:
        expiry = _probe_bypass.pop(_probe_bypass_key(tenant_id, session_key), None)
    return expiry is not None and expiry >= time.time()
