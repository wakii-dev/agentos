"""Redis serving-tier gateway (ADR-0031; enterprise-scale-25k R-11/R-17).

The single factory for every Redis client the runtime uses. It is the ONE place
that creates a connection (code-health §4.1 — one gateway per external client) and
is **fail-safe**: if Redis is unreachable the gateway returns ``None`` and callers
degrade to their durable store (Postgres). A cache/lock/pub-sub outage must never
take the runtime down.

**Per-purpose clients (R-17 — separate logical DB/instance by purpose).** Three
process-singleton clients, each resolving its own URL from Settings with a fallback
to ``REDIS_URL``:

* :func:`get_cache_client`  — cache keys (``maxmemory-policy allkeys-lru`` upstream);
* :func:`get_lock_client`   — singleflight locks / results (must not be LRU-evicted);
* :func:`get_pubsub_client` — pub/sub fan-out (own instance so a cache flush/evict
  never disturbs event delivery).

Pub/sub also needs an ASYNC, DEDICATED connection (a subscriber holds its connection
for the whole subscription, so it must not share a pooled command client):
:func:`make_async_pubsub_client` builds one — same URL/Sentinel resolution, same
socket budget, but deliberately NOT memoized (the caller owns + closes it). The SSE
cross-pod bus gets BOTH of its clients here rather than dialling Redis itself
(TD-0344), so there is exactly one place that knows how to reach Redis.

In a single-Redis deployment (only ``REDIS_URL`` set) all three resolve to the same
server; distinct URLs opt into true separation. :func:`get_redis_client` stays as
the backward-compatible alias (= the cache client) so existing callers are unchanged.

**Sentinel-aware (R-11).** When ``settings.redis_sentinels`` is set, each client is
built via ``redis.sentinel.Sentinel(...).master_for(master)`` so a Redis failover is
followed automatically (master re-discovery) instead of pinning a dead node.

Short socket timeouts + a periodic health-check make a wedged node fail FAST and
degrade, keeping Redis p99 low (R-17). Every connection failure increments
``agentops_redis_errors_total{purpose}`` so a silently-degraded tier is visible.

This module also hosts the shared **bounded reverse-index** helpers (R-17 — a
reverse index must be size-capped + TTL'd) so the answer cache + semantic index use
ONE implementation rather than each reinventing an unbounded SET.
"""
from __future__ import annotations

import logging
import threading
import time
from typing import Any
from urllib.parse import urlparse

logger = logging.getLogger(__name__)

try:  # metric is best-effort — never let its absence break the gateway
    from prometheus_client import Counter

    REDIS_ERRORS = Counter(
        "agentops_redis_errors_total",
        "Redis gateway connection/health errors by purpose",
        ["purpose"],  # cache | lock | pubsub
    )
except Exception:  # pragma: no cover - prometheus optional
    REDIS_ERRORS = None  # type: ignore[assignment]

# ── purposes (R-17 logical separation) ───────────────────────────────────────
PURPOSE_CACHE = "cache"
PURPOSE_LOCK = "lock"
PURPOSE_PUBSUB = "pubsub"
_PURPOSES = (PURPOSE_CACHE, PURPOSE_LOCK, PURPOSE_PUBSUB)

# Fail-fast socket budget: a wedged Redis degrades to PG in ~1-2 s instead of
# hanging a request thread (R-11 degrade-safe / R-17 p99 < 5 ms). ``health_check_
# interval`` makes redis-py PING an idle connection before reuse so a silently-
# dropped TCP connection is re-established, not surfaced as a mid-request error.
_SOCKET_TIMEOUT_S = 2.0
_SOCKET_CONNECT_TIMEOUT_S = 1.0
_HEALTH_CHECK_INTERVAL_S = 30

_clients: dict[str, Any] = {}
_initialized: set[str] = set()
#: purpose → monotonic time of the last FAILED connect (``None`` = connected).
_failed_at: dict[str, float | None] = {}
#: Cooldown before a failed purpose client is re-dialled (see _get_purpose_client).
_RETRY_AFTER_S = 30.0
_lock = threading.Lock()
_sentinel_obj: Any = None
_sentinel_tried = False


def _count_error(purpose: str) -> None:
    if REDIS_ERRORS is None:
        return
    try:
        REDIS_ERRORS.labels(purpose=purpose).inc()
    except Exception:  # noqa: BLE001 - metric best-effort
        logger.debug("cache: redis-error metric emit failed", exc_info=True)


def _conn_kwargs() -> dict[str, Any]:
    return {
        "decode_responses": True,
        "socket_timeout": _SOCKET_TIMEOUT_S,
        "socket_connect_timeout": _SOCKET_CONNECT_TIMEOUT_S,
        "health_check_interval": _HEALTH_CHECK_INTERVAL_S,
    }


def _settings() -> Any | None:
    try:
        from services.api.config import settings

        return settings
    except Exception as exc:  # noqa: BLE001 - config unavailable → caller degrades
        logger.debug("cache: settings unavailable: %s", exc)
        return None


def _fallback_url() -> str:
    try:
        from services.api.config import get_redis_url

        return get_redis_url() or ""
    except Exception:  # noqa: BLE001 - no REDIS_URL → unconfigured (degrade)
        return ""


def _purpose_url(purpose: str) -> str:
    """Resolve a purpose's Redis URL from Settings, falling back to ``REDIS_URL``
    (R-17 per-purpose; single-Redis deploys set only ``REDIS_URL``)."""
    s = _settings()
    attr = {
        PURPOSE_CACHE: "redis_cache_url",
        PURPOSE_LOCK: "redis_lock_url",
        PURPOSE_PUBSUB: "redis_pubsub_url",
    }.get(purpose)
    url = (getattr(s, attr, "") or "") if (s is not None and attr) else ""
    return url or _fallback_url()


def _sentinel_hosts() -> list[tuple[str, int]]:
    s = _settings()
    raw = getattr(s, "redis_sentinels", "") if s is not None else ""
    hosts: list[tuple[str, int]] = []
    for part in str(raw or "").split(","):
        part = part.strip()
        if not part:
            continue
        host, _sep, port = part.rpartition(":")
        if host and port.isdigit():
            hosts.append((host, int(port)))
    return hosts


def _sentinel_master_name() -> str:
    s = _settings()
    return str(getattr(s, "redis_sentinel_master", "mymaster") or "mymaster") if s else "mymaster"


def _db_from_url(url: str) -> int:
    """Redis DB index from a URL path (``redis://host/2`` → 2); 0 when absent."""
    try:
        seg = (urlparse(url).path or "").strip("/")
        return int(seg) if seg.isdigit() else 0
    except Exception:  # noqa: BLE001
        return 0


def _get_sentinel(hosts: list[tuple[str, int]]) -> Any | None:
    """Lazy process-singleton ``Sentinel`` over the configured sentinel nodes.
    ``None`` when redis / sentinel is unavailable (caller degrades)."""
    global _sentinel_obj, _sentinel_tried
    if _sentinel_tried:
        return _sentinel_obj
    try:
        from redis.sentinel import Sentinel

        _sentinel_obj = Sentinel(
            hosts,
            socket_timeout=_SOCKET_TIMEOUT_S,
            sentinel_kwargs={"socket_timeout": _SOCKET_TIMEOUT_S},
        )
    except Exception as exc:  # noqa: BLE001 - no redis/sentinel → degrade
        logger.warning("Redis Sentinel unavailable: %s", exc)
        _sentinel_obj = None
    _sentinel_tried = True
    return _sentinel_obj


def _connect(purpose: str, url: str) -> Any | None:
    """Create + health-check a client for ``purpose``. Sentinel-aware when sentinels
    are configured (master discovery, R-11), else a plain URL client. Any failure →
    ``None`` + an ``agentops_redis_errors_total`` increment (fail-safe degrade)."""
    try:
        import redis  # noqa: F401 - presence check; concrete import below
    except ImportError:
        logger.warning("redis package not installed; %s tier degrades to DB", purpose)
        return None

    hosts = _sentinel_hosts()
    try:
        if hosts:
            sentinel = _get_sentinel(hosts)
            if sentinel is None:
                _count_error(purpose)
                return None
            client = sentinel.master_for(
                _sentinel_master_name(), db=_db_from_url(url), **_conn_kwargs())
        else:
            if not url:
                return None  # unconfigured — not an error, just degrade to DB
            import redis

            client = redis.Redis.from_url(url, **_conn_kwargs())
        client.ping()
        return client
    except Exception as exc:  # noqa: BLE001 - any redis/connection error → degrade
        logger.warning("Redis unavailable (%s), serving tier degrades to DB: %s", purpose, exc)
        _count_error(purpose)
        return None


def _get_purpose_client(purpose: str) -> Any | None:
    """Process-singleton per purpose. A FAILED connect (``None``) is not cached for
    the pod's lifetime: it is re-attempted after :data:`_RETRY_AFTER_S`, so a Redis
    that was down at pod start (HA rollout, failover) is picked up again instead of
    leaving quota per-pod / singleflight + caches off until a restart. The cooldown
    keeps a down Redis from being dialled on every request."""
    if purpose in _initialized and not _retry_due(purpose):
        return _clients.get(purpose)
    with _lock:
        if purpose in _initialized and not _retry_due(purpose):
            return _clients.get(purpose)
        client = _connect(purpose, _purpose_url(purpose))
        _clients[purpose] = client
        _initialized.add(purpose)
        _failed_at[purpose] = time.monotonic() if client is None else None
        return client


def _retry_due(purpose: str) -> bool:
    failed = _failed_at.get(purpose)
    return failed is not None and time.monotonic() - failed >= _RETRY_AFTER_S


# ── public per-purpose factories (R-17) ──────────────────────────────────────
def get_cache_client() -> Any | None:
    """The CACHE-purpose client (answer/guard/rewrite/sot/stm), or ``None``."""
    return _get_purpose_client(PURPOSE_CACHE)


def get_lock_client() -> Any | None:
    """The LOCK-purpose client (singleflight), or ``None``. Kept on an instance that
    is NOT ``allkeys-lru`` so a held lock cannot be evicted under memory pressure."""
    return _get_purpose_client(PURPOSE_LOCK)


def get_pubsub_client() -> Any | None:
    """The PUB/SUB-purpose client (SSE fan-out), or ``None``."""
    return _get_purpose_client(PURPOSE_PUBSUB)


def _async_sentinel(hosts: list[tuple[str, int]]) -> Any:
    """A FRESH async ``Sentinel`` over the configured nodes.

    Deliberately not the memoized ``_get_sentinel`` singleton: that one holds
    ``redis.sentinel.Sentinel`` (sync sockets), and an async Sentinel owns
    event-loop-bound resources — see :func:`make_async_pubsub_client`."""
    from redis.asyncio.sentinel import Sentinel

    return Sentinel(
        hosts,
        socket_timeout=_SOCKET_TIMEOUT_S,
        sentinel_kwargs={"socket_timeout": _SOCKET_TIMEOUT_S},
    )


async def make_async_pubsub_client() -> Any | None:
    """Build a DEDICATED async client for the PUB/SUB purpose, or ``None``.

    Why this purpose is built, not memoized like its siblings:

    * **A subscriber needs a connection of its own.** ``client.pubsub()`` checks a
      connection out of this client's pool and holds it for the whole subscription
      — so a subscriber must never share a pooled COMMAND client that other
      callers use concurrently (verified against the installed redis-py:
      ``asyncio.client.PubSub`` owns ``self.connection``).
    * **An async client is bound to the event loop that created it.** Memoizing one
      process-wide would eventually hand back a client whose pool belongs to a
      closed loop. The CALLER owns the result and must ``aclose()`` it.

    Sentinel-aware exactly like the sync purposes (R-11): with
    ``settings.redis_sentinels`` set the client comes from
    ``redis.asyncio.sentinel.Sentinel(...).master_for(master)``, which "will detect
    failover and reconnect Redis clients automatically" (Context7 ``/redis/redis-py``
    + the installed 8.1.0 source). That re-discovery is the gap that made the SSE
    bus's own ``redis.from_url`` client wrong during a failover (TD-0344).

    Carries the gateway's shared ``_conn_kwargs`` so pub/sub fails fast like every
    other purpose. NOTE the version coupling this relies on: in redis-py 8.1.0 a
    BLOCKING pubsub read hands ``math.inf`` to ``Connection.read_response``, which
    maps it to "no deadline" instead of falling back to ``socket_timeout`` — so a
    quiet channel does not trip the 2 s socket timeout. Older redis-py passed
    ``timeout=None`` there and DID fall back to ``socket_timeout``, which would make
    an idle listener raise every 2 s and churn reconnects. Hence the exact pin in
    ``services/requirements.txt`` (TD-0348) — do not loosen it without re-reading
    ``redis/asyncio/client.py::PubSub.parse_response``.

    Fail-safe like the rest of the gateway: any fault ⇒ ``None`` +
    ``agentops_redis_errors_total{purpose="pubsub"}``. A caller that REQUIRES pub/sub
    (``sse_bus_mode=redis``) turns that ``None`` into its own loud startup failure.
    """
    url = _purpose_url(PURPOSE_PUBSUB)
    hosts = _sentinel_hosts()
    try:
        if hosts:
            client = _async_sentinel(hosts).master_for(
                _sentinel_master_name(), db=_db_from_url(url), **_conn_kwargs())
        else:
            if not url:
                return None  # unconfigured — not an error, just no cross-pod fan-out
            import redis.asyncio as aredis

            client = aredis.Redis.from_url(url, **_conn_kwargs())
        await client.ping()
        return client
    except Exception as exc:  # noqa: BLE001 - any redis/connection error → degrade
        logger.warning(
            "Redis async pub/sub unavailable, cross-pod fan-out degrades: %s", exc)
        _count_error(PURPOSE_PUBSUB)
        return None


def get_redis_client(url: str | None = None) -> Any | None:
    """Backward-compatible accessor. ``url=None`` → the shared CACHE client (the
    historical default for every existing caller). An explicit ``url`` builds a
    one-off client bypassing the singleton (tests / callers that pin a URL)."""
    if url is not None:
        return _connect(PURPOSE_CACHE, url)
    return get_cache_client()


def reset_cache_client() -> None:
    """Test hook: drop every cached client + the sentinel so changed Settings /
    ``REDIS_URL`` take effect on the next call."""
    global _sentinel_obj, _sentinel_tried
    with _lock:
        _clients.clear()
        _initialized.clear()
        _failed_at.clear()
        _sentinel_obj = None
        _sentinel_tried = False


# ── bounded reverse index (R-17 — size-capped + TTL'd; shared, fail-safe) ─────
def reverse_index_add(client: Any | None, key: str, member: str, *,
                      ttl: int, max_members: int | None = None) -> None:
    """Add ``member`` to a reverse-index SET, refresh its TTL, and keep it BOUNDED.

    If the SET would exceed ``max_members`` (default
    :data:`services.runtime.redis_keys.MAX_REVERSE_INDEX_MEMBERS`) the excess is
    trimmed with ``SPOP`` so it can never grow into an unbounded >1 MB bigkey
    (R-17). Trimming only drops the EAGER-eviction pointer for the trimmed entries;
    each still carries its own TTL and is re-validated on read, so bounding the
    index never serves a stale answer — it only bounds memory. Fail-safe: every
    fault is swallowed (the index is an optimisation, never a correctness source)."""
    if client is None:
        return
    if max_members is None:
        from services.runtime.redis_keys import MAX_REVERSE_INDEX_MEMBERS

        max_members = MAX_REVERSE_INDEX_MEMBERS
    try:
        client.sadd(key, member)
        if ttl and ttl > 0:
            client.expire(key, int(ttl))
        n = client.scard(key)
        if n is not None and n > max_members:
            client.spop(key, int(n) - int(max_members))
    except Exception as exc:  # noqa: BLE001 - reverse index best-effort
        logger.debug("cache: reverse_index_add(%s) failed: %s", key, exc)


def reverse_index_members(client: Any | None, key: str) -> set[str]:
    """All members of a reverse-index SET (decoded), or ``set()`` on miss/fault."""
    if client is None:
        return set()
    try:
        members = client.smembers(key) or set()
        return {m if isinstance(m, str) else m.decode() for m in members}
    except Exception as exc:  # noqa: BLE001 - best-effort
        logger.debug("cache: reverse_index_members(%s) failed: %s", key, exc)
        return set()


def reverse_index_remove(client: Any | None, key: str, member: str) -> None:
    """Remove one member from a reverse-index SET (best-effort)."""
    if client is None:
        return
    try:
        client.srem(key, member)
    except Exception as exc:  # noqa: BLE001 - best-effort
        logger.debug("cache: reverse_index_remove(%s) failed: %s", key, exc)


def reverse_index_drop(client: Any | None, key: str) -> None:
    """Delete a whole reverse-index SET (best-effort)."""
    if client is None:
        return
    try:
        client.delete(key)
    except Exception as exc:  # noqa: BLE001 - best-effort
        logger.debug("cache: reverse_index_drop(%s) failed: %s", key, exc)


def best_effort_expire(client: Any | None, key: str, ttl: int) -> None:
    """Set a GC-backstop TTL on ``key`` without disturbing the caller on any fault
    (including a fake/degraded client that lacks ``expire``). Used for coordination
    keys that must carry a TTL (R-17) but whose write path must stay robust — e.g.
    the sot namespace version counter."""
    if client is None or not ttl or ttl <= 0:
        return
    try:
        client.expire(key, int(ttl))
    except Exception as exc:  # noqa: BLE001 - best-effort; a missing TTL is not fatal
        logger.debug("cache: best_effort_expire(%s) failed: %s", key, exc)


__all__ = [
    "REDIS_ERRORS", "PURPOSE_CACHE", "PURPOSE_LOCK", "PURPOSE_PUBSUB",
    "get_cache_client", "get_lock_client", "get_pubsub_client",
    "make_async_pubsub_client",
    "get_redis_client", "reset_cache_client",
    "reverse_index_add", "reverse_index_members", "reverse_index_remove",
    "reverse_index_drop", "best_effort_expire",
]
