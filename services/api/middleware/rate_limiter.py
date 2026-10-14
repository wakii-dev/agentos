"""Per-tenant + per-endpoint Redis token-bucket rate limiter.

Backwards-compatible: if Redis is unavailable, requests pass through (unlimited).

Per-tenant overrides (SoT-migration B4): the effective rate/burst for a
``(tenant_id, endpoint_group)`` is resolved from the ``tenant_config`` table via
the shared ``services.runtime.tenant_config_store.get_value`` helper, falling
back to the module ``DEFAULT_RATE_LIMIT`` / ``DEFAULT_BURST`` consts:

    tenant_config["rate_limit.<endpoint_group>"]  → e.g. "200" or "200,50"
    tenant_config["rate_limit.default"]           → tenant-wide override
    DEFAULT_RATE_LIMIT / DEFAULT_BURST            → const fallback

The value is either ``"<rate>"`` or ``"<rate>,<burst>"``. Because the limiter is
on the hot path, the config lookup is cached per ``(tenant_id, endpoint_group)``
through the unified ``services.runtime.sot_cache`` layer (namespace ``rate_limit``)
— so an admin override is invalidated immediately on write (no TTL wait) and the
cache is shared across replicas. Any DB/config-read error falls back to the const
default — a config read NEVER blocks a request.

Usage:
    from services.api.middleware.rate_limiter import RateLimiter
    limiter = RateLimiter()  # reads REDIS_URL via the cache gateway
    limiter.check(tenant_id="fptshop", endpoint="runs")
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass

logger = logging.getLogger(__name__)

# Default limits per tenant per minute (overridable via tenant_config).
DEFAULT_RATE_LIMIT = 120  # requests per minute
DEFAULT_BURST = 20  # burst allowance above rate

# sot_cache namespace for resolved (rate, burst) pairs. The unified layer caches
# them (L1 in-proc → L2 Redis) AND lets an admin tenant_config write invalidate the
# tenant immediately (set_value → invalidate("rate_limit", tenant_id)) — no TTL wait.
_CACHE_NAMESPACE = "rate_limit"


@dataclass
class RateLimitResult:
    allowed: bool
    remaining: int
    reset_at: float  # unix timestamp


class RateLimiter:
    """Token-bucket rate limiter backed by Redis.

    Falls back to unlimited if Redis is unavailable (backwards-compatible).
    """

    def __init__(self, redis_url: str | None = None):
        # Single Redis instantiation point (code-health §4.1 DRY): the gateway
        # owns connect + ping + fail-safe-None. An explicit ``redis_url`` bypasses
        # the process singleton (tests); ``None`` uses the configured singleton.
        from services.runtime.cache import get_redis_client

        if redis_url is None:
            self._redis = get_redis_client()
        else:
            self._redis = get_redis_client(redis_url) if redis_url else None

        # Resolved limits are cached via the shared sot_cache layer (namespace
        # "rate_limit"), so the limiter no longer keeps its own TTL dict.
        # Lazily-built config store (the runs/audit PgStore backs tenant_config).
        self._config_store: object | None = None
        self._config_store_resolved = False

    @property
    def available(self) -> bool:
        return self._redis is not None

    # ── tenant_config-driven limit resolution (B4) ───────────────────────────
    def _get_config_store(self) -> object | None:
        """Lazily build the store used for tenant_config reads. Returns ``None``
        if the store cannot be constructed (e.g. no DB configured) — the caller
        then falls back to const defaults. Never raises into the hot path."""
        if not self._config_store_resolved:
            self._config_store_resolved = True
            try:
                from services.runtime.store import Store

                self._config_store = Store()
            except Exception as exc:  # noqa: BLE001 — config-store build is best-effort;
                # a failure here must degrade to const defaults, never block requests.
                logger.debug("rate_limiter: tenant_config store unavailable: %s", exc)
                self._config_store = None
        return self._config_store

    def _load_limits(self, tenant_id: str, group: str) -> tuple[int, int]:
        """Durable resolve of (rate, burst) for ``(tenant_id, group)`` from
        tenant_config. Falls back to const defaults on any miss or error (a config
        read NEVER blocks a request)."""
        rate, burst = DEFAULT_RATE_LIMIT, DEFAULT_BURST
        store = self._get_config_store()
        if store is not None:
            try:
                from services.runtime.tenant_config_store import get_value

                raw = get_value(store, tenant_id, f"rate_limit.{group}")
                if raw is None:
                    raw = get_value(store, tenant_id, "rate_limit.default")
                parsed = _parse_limit(raw)
                if parsed is not None:
                    rate, burst = parsed
            except Exception as exc:  # noqa: BLE001 — hot-path config read is fail-safe;
                # tolerate any DB/parse error and fall back to const defaults.
                logger.debug(
                    "rate_limiter: tenant_config read failed for (%s, %s): %s",
                    tenant_id, group, exc,
                )
        return rate, burst

    def _resolve_limits(self, tenant_id: str, group: str) -> tuple[int, int]:
        """Resolve (rate, burst) for ``(tenant_id, group)`` via the unified sot_cache
        (L1 in-proc → L2 Redis → tenant_config), invalidated immediately when an
        admin writes a rate_limit override (set_value → invalidate). Degrades to a
        direct DB read when the cache is unavailable; const defaults on any error."""
        from services.runtime.sot_cache import cached_get

        rate, burst = cached_get(
            _CACHE_NAMESPACE, f"{tenant_id}\x1f{group}",
            lambda: list(self._load_limits(tenant_id, group)),
        )
        return int(rate), int(burst)

    def check(
        self,
        tenant_id: str,
        endpoint: str = "default",
        rate: int | None = None,
        burst: int | None = None,
    ) -> RateLimitResult:
        """Check rate limit for tenant+endpoint. Returns result synchronously.

        ``rate`` / ``burst`` are explicit overrides (used by tests / callers that
        already know the limit). When ``None`` (the default), the effective limit
        is resolved from tenant_config for ``(tenant_id, endpoint)`` with a
        const-default fallback (B4)."""
        if rate is None or burst is None:
            resolved_rate, resolved_burst = self._resolve_limits(tenant_id, endpoint)
            rate = resolved_rate if rate is None else rate
            burst = resolved_burst if burst is None else burst

        if self._redis is None:
            return RateLimitResult(allowed=True, remaining=rate, reset_at=0)

        key = f"rl:{tenant_id}:{endpoint}"
        now = time.time()
        window = 60.0  # 1-minute window

        try:
            pipe = self._redis.pipeline()
            pipe.get(key)
            pipe.ttl(key)
            count_raw, ttl = pipe.execute()

            count = int(count_raw) if count_raw else 0
            limit = rate + burst

            if count >= limit:
                reset_at = now + (ttl if ttl > 0 else window)
                return RateLimitResult(allowed=False, remaining=0, reset_at=reset_at)

            pipe2 = self._redis.pipeline()
            pipe2.incr(key)
            if count == 0:
                pipe2.expire(key, int(window))
            pipe2.execute()

            remaining = max(0, limit - count - 1)
            return RateLimitResult(allowed=True, remaining=remaining, reset_at=now + window)
        except Exception:  # noqa: BLE001 — Redis failure → allow (backwards-compatible).
            return RateLimitResult(allowed=True, remaining=rate, reset_at=0)


def _parse_limit(raw: str | None) -> tuple[int, int] | None:
    """Parse a tenant_config rate-limit value: ``"<rate>"`` or ``"<rate>,<burst>"``.

    Returns ``(rate, burst)`` or ``None`` if unset / malformed (caller then uses
    const defaults). A bare ``"<rate>"`` keeps the const ``DEFAULT_BURST``."""
    if not raw:
        return None
    parts = [p.strip() for p in str(raw).split(",")]
    try:
        rate = int(parts[0])
        burst = int(parts[1]) if len(parts) > 1 and parts[1] != "" else DEFAULT_BURST
    except (ValueError, IndexError):
        return None
    if rate < 0 or burst < 0:
        return None
    return rate, burst


# Module-level singleton (lazy init)
_limiter: RateLimiter | None = None


def get_limiter() -> RateLimiter:
    """Get or create the module-level rate limiter singleton."""
    global _limiter
    if _limiter is None:
        _limiter = RateLimiter()
    return _limiter
