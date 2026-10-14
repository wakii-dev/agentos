"""Single-flight de-duplication for expensive calls (spec ``llm-cache-and-serving``
R-5): N concurrent requests for the same key share ONE computation.

Primary use: the T2 composer. When several identical questions arrive at once we
want exactly ONE LLM call, with the others reusing its result — not N calls. This
is a harness **Orchestration** control, not a correctness mechanism: each caller
still runs its own ACL re-check on the shared result upstream (R-2), so sharing a
computation never shares a visibility decision.

Two coordination modes, chosen automatically:

* **cross-process** (Redis available): the leader wins ``SET <lock> NX`` and, when
  done, publishes the serialized result under a result key with a short TTL;
  followers poll that result key ("the cache key") until it appears. Uses the
  fail-safe :mod:`services.runtime.cache` gateway.
* **in-process** (Redis missing): a module-level registry of ``threading.Event``s;
  the leader computes, stores the object directly, and signals followers.

NEVER deadlocks: a follower that does not receive the result within ``wait_s``
computes it ITSELF (``role=timeout``). ``agentops_singleflight_total{role}`` counts
leader / follower / timeout.
"""
from __future__ import annotations

import json
import logging
import math
import threading
import time
import uuid
from typing import Any, Callable, TypeVar

from prometheus_client import Counter

from services.runtime import redis_keys as rk

logger = logging.getLogger("agentops.runtime.ai.singleflight")

T = TypeVar("T")

SINGLEFLIGHT_TOTAL = Counter(
    "agentops_singleflight_total",
    "Single-flight participations by role",
    ["role"],  # leader | follower | timeout
)

_POLL_INTERVAL_S = 0.05
#: Keep the leader's lock a little longer than the wait window so a slow follower
#: cannot steal leadership mid-wave (it polls the result key, it never re-locks).
_LOCK_TTL_BUFFER_S = 5

# in-process coordination (Redis-less fallback)
_INPROC_LOCK = threading.Lock()


class _Sentinel:
    pass


_USE_GATEWAY = _Sentinel()


def _count(role: str) -> None:
    try:
        SINGLEFLIGHT_TOTAL.labels(role=role).inc()
    except Exception:  # noqa: BLE001 — metric best-effort
        logger.debug("singleflight: metric emit failed", exc_info=True)


class _Flight:
    """One in-flight in-process computation shared by concurrent callers."""

    __slots__ = ("event", "result", "exc", "ok")

    def __init__(self) -> None:
        self.event = threading.Event()
        self.result: Any = None
        self.exc: BaseException | None = None
        self.ok = False


_INPROC: dict[str, _Flight] = {}


def _resolve_redis(redis: Any) -> Any | None:
    if redis is not _USE_GATEWAY:
        return redis  # explicit client, or None to force in-process (tests)
    try:
        from services.runtime.cache import get_lock_client

        return get_lock_client()
    except Exception as exc:  # noqa: BLE001 — gateway best-effort → in-process
        logger.debug("singleflight: redis gateway unavailable: %s", exc)
        return None


def singleflight(
    key: str,
    fn: Callable[[], T],
    *,
    wait_s: float,
    serialize: Callable[[T], str] = json.dumps,
    deserialize: Callable[[str], T] = json.loads,
    redis: Any = _USE_GATEWAY,
) -> T:
    """Run ``fn`` once for ``key`` across concurrent callers; share its result.

    ``wait_s`` bounds how long a follower waits for the leader before computing
    itself. ``serialize``/``deserialize`` carry the result across processes
    (default JSON — pass a pair that round-trips your type, e.g. a
    ``CachedAnswer``). ``redis`` defaults to the shared gateway; pass an explicit
    client (tests) or ``None`` to force the in-process path.
    """
    client = _resolve_redis(redis)
    if client is None:
        return _inproc(key, fn, wait_s=wait_s)
    return _crossproc(client, key, fn, wait_s=wait_s,
                      serialize=serialize, deserialize=deserialize)


# ── in-process ────────────────────────────────────────────────────────────────
def _inproc(key: str, fn: Callable[[], T], *, wait_s: float) -> T:
    with _INPROC_LOCK:
        flight = _INPROC.get(key)
        is_leader = flight is None
        if is_leader:
            flight = _Flight()
            _INPROC[key] = flight

    assert flight is not None
    if is_leader:
        try:
            flight.result = fn()
            flight.ok = True
            return flight.result
        except BaseException as exc:  # noqa: BLE001 — propagate to leader, wake followers
            flight.exc = exc
            raise
        finally:
            flight.event.set()
            with _INPROC_LOCK:
                _INPROC.pop(key, None)
            if flight.ok:
                _count("leader")

    # follower
    if flight.event.wait(timeout=max(0.0, wait_s)) and flight.ok:
        _count("follower")
        return flight.result
    # leader timed out OR failed → never deadlock, compute ourselves
    _count("timeout")
    return fn()


# ── cross-process (Redis) ─────────────────────────────────────────────────────
def _crossproc(
    client: Any, key: str, fn: Callable[[], T], *, wait_s: float,
    serialize: Callable[[T], str], deserialize: Callable[[str], T],
) -> T:
    lock_key = rk.singleflight_lock_key(key)
    res_key = rk.singleflight_result_key(key)
    token = uuid.uuid4().hex
    lock_ttl = max(1, math.ceil(wait_s) + _LOCK_TTL_BUFFER_S)

    acquired = False
    try:
        acquired = bool(client.set(lock_key, token, nx=True, ex=lock_ttl))
    except Exception as exc:  # noqa: BLE001 — lock fault ⇒ degrade to "just compute"
        logger.debug("singleflight: lock acquire failed, computing directly: %s", exc)
        return fn()

    if acquired:
        try:
            result = fn()
        except BaseException:  # noqa: BLE001 — release the lock so a follower can lead
            _safe_delete(client, lock_key)
            raise
        try:
            client.setex(res_key, lock_ttl, serialize(result))
        except Exception as exc:  # noqa: BLE001 — publish best-effort (followers time out → recompute)
            logger.debug("singleflight: result publish failed: %s", exc)
        _safe_delete(client, lock_key)
        _count("leader")
        return result

    # follower: poll the result key until it appears or wait_s elapses
    deadline = time.monotonic() + max(0.0, wait_s)
    while time.monotonic() < deadline:
        try:
            raw = client.get(res_key)
        except Exception as exc:  # noqa: BLE001 — read fault ⇒ stop waiting, compute
            logger.debug("singleflight: result poll failed: %s", exc)
            break
        if raw:
            try:
                value = deserialize(raw if isinstance(raw, str) else raw.decode())
                _count("follower")
                return value
            except Exception as exc:  # noqa: BLE001 — undecodable ⇒ compute ourselves
                logger.debug("singleflight: result decode failed: %s", exc)
                break
        time.sleep(_POLL_INTERVAL_S)

    _count("timeout")
    return fn()


def _safe_delete(client: Any, name: str) -> None:
    try:
        client.delete(name)
    except Exception as exc:  # noqa: BLE001 — lock release best-effort (TTL backstops)
        logger.debug("singleflight: lock release failed: %s", exc)


__all__ = ["SINGLEFLIGHT_TOTAL", "singleflight"]
