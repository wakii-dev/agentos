"""Shared Redis fixed-window quota — per-user + per-tenant (spec enterprise-scale-25k R-8).

The ONE rate-limit/quota component for every conversational surface (KB chat,
``/ai/*``). It replaces the per-process in-memory limiters that pinned the API to
a single replica (``routes_ai._ai_rate_check``) with a counter that lives in Redis,
so the limit is **shared across N pods** (not multiplied N×).

Design (R-8 + R-17):

* **Counter** — a fixed-window counter per minute, keyed by the R-17 convention
  ``quota:v1:<tenant>:<scope>:<id>:<window>`` (``scope`` ∈ ``user`` / ``tenant``,
  ``window`` = the epoch-minute bucket). Every key is created with a TTL (R-17: no
  un-TTL'd keys) via an atomic ``INCR`` + ``EXPIRE``-on-first Lua script, so a crash
  between the two commands can never leave a key without expiry.
* **One Redis client** — reuses the shared serving-tier gateway
  :func:`services.runtime.cache.get_redis_client` (spec §Design: *do not mint a second
  Redis client*). A test may inject a client to simulate two pods on one Redis.
* **Fail-safe** — if Redis is unreachable the gateway returns ``None`` and the check
  degrades to an in-process counter. This is a **documented tradeoff**: with Redis
  down the limit becomes *per-pod*, so N pods allow up to N× the configured rate —
  the same degradation as the pre-existing ``_teams_rate_limit`` fallback. A quota
  check NEVER raises into the request path beyond the intended 429.
* **Ordering** — the per-user bucket is checked first; a user already over their own
  limit does NOT consume the shared per-tenant budget (fairness, R-5).

Exposed to routes as the :func:`quota_guard` FastAPI dependency, which raises
``429`` with a ``Retry-After`` header and a structured ``detail`` body carrying a
friendly Vietnamese ``message_vi`` for the FE (api-contract.md: the ``{detail: …}``
envelope is kept; ``detail`` is a dict, as the KB routes already do).
"""
from __future__ import annotations

import logging
import math
import threading
import time
from dataclasses import dataclass

from fastapi import Depends, HTTPException
from prometheus_client import Counter

from .auth import Principal, current_principal

logger = logging.getLogger("agentops.api.rate_limit_redis")

#: Fixed-window length. 1 minute matches ``quota_user_rpm`` / ``quota_tenant_rpm``.
_WINDOW_S = 60

#: Code-default fallbacks — used only if ``settings`` cannot supply the field (the
#: pydantic-missing ``_Fallback`` path does not mirror these). Mirror the SAFE
#: ``kb_serving_settings`` defaults so quota never silently disables itself.
_DEFAULT_QUOTA_ENABLED = True
_DEFAULT_USER_RPM = 20
_DEFAULT_TENANT_RPM = 3000

#: Atomic INCR + EXPIRE-on-first (R-17: every key gets a TTL, set in the SAME
#: round-trip as the create so a crash cannot leave an un-TTL'd key). ``ARGV[1]``
#: is the TTL in seconds (time left in the window + a small grace).
#:
#: Invoked via ``client.eval(script, numkeys, *keys_and_args)`` — the current,
#: non-deprecated redis-py API (verified via Context7 against redis-py v6.4.0 /
#: v5.2.0). redis-py suggests ``register_script`` *in practice*, but that is an
#: ``EVALSHA``-with-NOSCRIPT-fallback ergonomics helper; plain ``EVAL`` always
#: ships the full (~90-byte) script so there is no NOSCRIPT risk, and it keeps the
#: client lazily resolvable per-check (gateway singleton or an injected test
#: double) without binding a Script object to one client.
_INCR_EXPIRE_LUA = (
    "local c = redis.call('INCR', KEYS[1]) "
    "if c == 1 then redis.call('EXPIRE', KEYS[1], ARGV[1]) end "
    "return c"
)

# ── metrics ──────────────────────────────────────────────────────────────────
#: One sample per scope evaluated: ``scope`` ∈ {user, tenant}, ``result`` ∈
#: {allow, block}. Lets ops see which scope drives blocks (per-user burst vs a
#: tenant-wide saturation) without unbounded cardinality.
QUOTA_DECISIONS = Counter(
    "agentops_quota_decisions_total",
    "Quota decisions by scope and result.",
    ["scope", "result"],
)

_UNSET = object()


@dataclass(frozen=True)
class QuotaDecision:
    """Outcome of one quota evaluation."""

    allowed: bool
    #: The scope that blocked (``user`` / ``tenant``), or ``""`` when allowed.
    scope: str = ""
    #: Seconds until the current window resets (``>= 1`` when blocked, else 0).
    retry_after: int = 0
    #: The limit (rpm) of the blocking scope (0 when allowed) — for diagnostics.
    limit: int = 0


def quota_key(tenant_id: str, scope: str, ident: str, window_id: int) -> str:
    """Build the R-17 quota key ``quota:v1:<tenant>:<scope>:<id>:<window>``."""
    return f"quota:v1:{tenant_id}:{scope}:{ident}:{window_id}"


class _LocalCounter:
    """Process-local fixed-window counter — the fail-safe fallback when Redis is
    down. Per-pod (not shared across replicas); see the module docstring tradeoff.

    Keys already embed the window id, so a new window uses a fresh key and the old
    one is dropped lazily (bounded memory even under churn)."""

    #: Sweep expired keys once the map grows past this (cheap, keeps memory bounded).
    _GC_THRESHOLD = 4096

    def __init__(self) -> None:
        self._counts: dict[str, int] = {}
        self._expiry: dict[str, float] = {}
        self._lock = threading.Lock()

    def incr(self, key: str, ttl_s: int) -> int:
        now = time.time()
        with self._lock:
            if self._expiry.get(key, 0.0) <= now:
                self._counts[key] = 0
                self._expiry[key] = now + ttl_s
            self._counts[key] += 1
            count = self._counts[key]
            if len(self._counts) > self._GC_THRESHOLD:
                self._gc(now)
            return count

    def _gc(self, now: float) -> None:
        """Drop expired keys (caller holds the lock)."""
        dead = [k for k, exp in self._expiry.items() if exp <= now]
        for k in dead:
            self._counts.pop(k, None)
            self._expiry.pop(k, None)

    def clear(self) -> None:
        with self._lock:
            self._counts.clear()
            self._expiry.clear()


class QuotaLimiter:
    """Fixed-window per-user + per-tenant quota, Redis-backed with a local fallback.

    ``redis_client`` left as ``_UNSET`` resolves the shared gateway singleton lazily
    on each check (so a Redis that comes up later is picked up). Pass an explicit
    client (or ``None``) to pin behaviour in tests; pass a ``local`` counter to
    isolate the fallback per instance (simulating distinct pods)."""

    def __init__(self, *, redis_client: object = _UNSET, local: _LocalCounter | None = None):
        self._redis_client = redis_client
        self._local = local if local is not None else _LocalCounter()

    def _client(self) -> object | None:
        if self._redis_client is not _UNSET:
            return self._redis_client
        # Canonical serving-tier gateway — the single Redis instantiation point
        # (spec §Design: no second client). Returns None when Redis is unreachable.
        from services.runtime.cache import get_redis_client

        return get_redis_client()

    def _incr(self, key: str, ttl_s: int) -> int:
        """Increment the window counter for ``key``; return the new count.

        Tries Redis (shared across pods); on ANY Redis error degrades to the
        process-local counter (per-pod) so a cache outage never blocks a request."""
        client = self._client()
        if client is not None:
            try:
                return int(client.eval(_INCR_EXPIRE_LUA, 1, key, ttl_s))
            except Exception as exc:  # noqa: BLE001 — fail-safe: degrade to local, observable
                logger.warning("quota: Redis incr failed, per-pod fallback: %s", exc)
        return self._local.incr(key, ttl_s)

    def check(
        self,
        tenant_id: str,
        user_id: str,
        *,
        user_rpm: int,
        tenant_rpm: int,
        window_s: int = _WINDOW_S,
    ) -> QuotaDecision:
        """Evaluate the per-user then per-tenant quota for one request.

        The user bucket is checked first: a user over their OWN limit is blocked
        without consuming the shared tenant budget (so one noisy user cannot starve
        their tenant-mates). Each scope evaluated emits one ``QUOTA_DECISIONS``
        sample."""
        now = time.time()
        window_id = int(now // window_s)
        reset_at = (window_id + 1) * window_s
        retry_after = max(1, int(math.ceil(reset_at - now)))
        ttl_s = retry_after + 1  # cover the window end, expire promptly after

        user_count = self._incr(quota_key(tenant_id, "user", user_id, window_id), ttl_s)
        if user_count > user_rpm:
            QUOTA_DECISIONS.labels("user", "block").inc()
            return QuotaDecision(allowed=False, scope="user",
                                 retry_after=retry_after, limit=user_rpm)
        QUOTA_DECISIONS.labels("user", "allow").inc()

        tenant_count = self._incr(quota_key(tenant_id, "tenant", tenant_id, window_id), ttl_s)
        if tenant_count > tenant_rpm:
            QUOTA_DECISIONS.labels("tenant", "block").inc()
            return QuotaDecision(allowed=False, scope="tenant",
                                 retry_after=retry_after, limit=tenant_rpm)
        QUOTA_DECISIONS.labels("tenant", "allow").inc()

        return QuotaDecision(allowed=True)

    def reset(self) -> None:
        """Clear the process-local fallback counter (test hook)."""
        self._local.clear()


# ── module singleton ──────────────────────────────────────────────────────────
_limiter: QuotaLimiter | None = None
_limiter_lock = threading.Lock()


def limiter() -> QuotaLimiter:
    """The process-wide quota limiter singleton (lazy)."""
    global _limiter
    if _limiter is None:
        with _limiter_lock:
            if _limiter is None:
                _limiter = QuotaLimiter()
    return _limiter


def reset() -> None:
    """Test hook — clear in-process quota counters (mirrors
    ``_teams_rate_limit._reset_rate_limits``). Call from an autouse fixture so one
    test's requests cannot exhaust the next test's budget."""
    limiter().reset()


# ── settings (fail-safe reads) ─────────────────────────────────────────────────

def _quota_enabled() -> bool:
    from .config import settings

    return bool(getattr(settings, "quota_enabled", _DEFAULT_QUOTA_ENABLED))


def _user_rpm() -> int:
    from .config import settings

    return int(getattr(settings, "quota_user_rpm", _DEFAULT_USER_RPM))


def _tenant_rpm() -> int:
    from .config import settings

    return int(getattr(settings, "quota_tenant_rpm", _DEFAULT_TENANT_RPM))


def _message_vi(scope: str, retry_after: int) -> str:
    """Friendly Vietnamese 429 message for the FE (neutral/system voice — the
    assistant persona copy stays in ``kb_persona`` only, rules §4.7)."""
    if scope == "tenant":
        return (f"Hệ thống đang có nhiều người cùng sử dụng. "
                f"Vui lòng thử lại sau khoảng {retry_after} giây.")
    return (f"Bạn đang gửi yêu cầu hơi nhanh. "
            f"Vui lòng thử lại sau khoảng {retry_after} giây.")


# ── FastAPI dependency ──────────────────────────────────────────────────────────

def quota_guard(p: Principal = Depends(current_principal)) -> Principal:
    """Enforce the shared per-user + per-tenant quota, else 429 (R-8).

    Applied as an additional dependency on conversational surfaces (``/kb/chat``,
    ``/ai/*``). Depends on ``current_principal`` (FastAPI caches it within the
    request, so the token is decoded once even alongside ``require_permission``).
    The tenant key uses the chain claim when present, else ``__default__`` — quota
    is a fairness mechanism, not the hard data-isolation boundary, so a tenant-less
    principal is throttled under a shared default rather than rejected."""
    if not _quota_enabled():
        return p
    tenant_id = getattr(p, "tenant_id", None) or "__default__"
    decision = limiter().check(
        tenant_id, p.username, user_rpm=_user_rpm(), tenant_rpm=_tenant_rpm(),
    )
    if not decision.allowed:
        raise HTTPException(
            status_code=429,
            detail={
                "error": "RATE_LIMITED",
                "scope": decision.scope,
                "retry_after": decision.retry_after,
                "message_vi": _message_vi(decision.scope, decision.retry_after),
            },
            headers={"Retry-After": str(decision.retry_after)},
        )
    return p


__all__ = [
    "QuotaDecision",
    "QuotaLimiter",
    "quota_guard",
    "quota_key",
    "limiter",
    "reset",
    "QUOTA_DECISIONS",
]
