"""Unified registry caching layer (sot-closeout Part C, C1).

ONE cache-aside layer over the Postgres SoT registries, replacing the scattered
per-module 30s TTL dicts (vertical_detector, rbac_permissions_store, rate_limiter,
…). It buys two things:

  * **Performance** — the hot path (read RBAC roles / domain keyword map / tenant
    flags per request) stops hitting Postgres on every call.
  * **Correctness** — admin writes call :func:`invalidate` AFTER the DB commit, so
    a config change takes effect IMMEDIATELY on every replica (no 30s staleness).

ARCHITECTURE (two tiers + a version counter):

  read(ns, key):  L1 in-proc dict (tiny TTL, version-tagged)
                    → L2 Redis (shared across replicas; ``cache.py`` gateway)
                      → loader()  (Postgres SoT — durable truth)
                        ↑ setex(JSON) on an L2 miss

  invalidate(ns[, key]):  DEL the L2 key(s) + INCR the ns version counter.
    * key given  → DEL ``ns:vN:key`` (that one entry drops everywhere).
    * key None   → INCR ``sotver:ns`` so the WHOLE namespace's keyspace rotates
                   (old ``ns:vN:*`` keys are orphaned + TTL-reaped) AND every
                   replica's L1 self-invalidates on its next read (it reads the
                   bumped version and discards entries tagged with the old one).

FAIL-SAFE (absolute — a cache fault NEVER breaks a request or weakens security):

  * Redis unreachable / any Redis error  → :func:`get_redis_client` returns
    ``None`` (or a call raises) → we degrade to ``loader()`` (a direct DB read).
    Slower, always correct.
  * ``invalidate`` with Redis down is a no-op on L2 but ALWAYS clears L1, so a
    write on this replica is at least locally immediate; the short L1 TTL bounds
    cross-replica staleness when Redis (the cross-replica bus) is down.
  * A loader that RAISES is propagated to the caller and NOTHING is cached — we
    never store a value from a failed load (so a transient DB error can't poison
    the cache with a wrong/permissive value). Security namespaces additionally use
    a short ``ttl`` so any doubt re-reads the DB soon.

The cache is a performance/correctness layer, NOT a new source of truth — Postgres
stays authoritative. Cached values must be JSON-serializable (roles lists, keyword
maps, flag strings/bools); pass ``serialize``/``deserialize`` for richer shapes.
"""
from __future__ import annotations

import json
import logging
import threading
import time
from collections import OrderedDict
from typing import Any, Callable, TypeVar

from services.runtime import cache as _cache
from services.runtime import redis_keys as rk

logger = logging.getLogger(__name__)

T = TypeVar("T")

# L1 (in-proc) TTL — deliberately tiny. It is the cross-replica staleness bound
# only in the degraded case where Redis (the invalidation bus) is unavailable;
# when Redis is up, the version counter makes L1 invalidation effectively instant.
_L1_TTL_SECONDS = 5.0

# Default L2 (Redis) TTL — a backstop so an entry can never live forever even if a
# write somehow skips its invalidate(). Security namespaces override with a shorter
# value (see SECURITY_NAMESPACES / the per-call ``ttl``). Sourced from the central
# redis_keys TTL table so every feature's GC backstop lives in one place (R-17).
DEFAULT_TTL_SECONDS = rk.SOT_DEFAULT_TTL_S

# Namespaces guarding access/PII decisions. They MUST never serve a stale-permissive
# value, so they default to a shorter TTL (any doubt → re-read the DB soon). The
# fail-safe is structural too: the loader itself returns the strict code default on
# a DB error, and we never cache a failed load — so a Redis/DB fault degrades to the
# strict default, never to "allow".
SECURITY_NAMESPACES: frozenset[str] = frozenset({"rbac", "redaction", "nist"})
_SECURITY_TTL_SECONDS = rk.SOT_SECURITY_TTL_S

# Hard upper bound on the L1 entry count (per replica). The L1 was unbounded; this
# caps it so a high-cardinality keyspace (e.g. per-(tenant,key) flag reads) cannot
# grow process RSS without limit. Sourced DB-less from Settings at import; a sane
# constant backstops a config that is briefly unavailable. Read once — this is a
# coarse memory guard, not a hot-tuned value.
_L1_MAX_SIZE_FALLBACK = 2048


def _l1_max_size() -> int:
    try:
        from services.api.config import settings

        size = int(getattr(settings, "sot_cache_l1_max_size", _L1_MAX_SIZE_FALLBACK))
        return size if size > 0 else _L1_MAX_SIZE_FALLBACK
    except Exception as exc:  # noqa: BLE001 - config unavailable → use the safe constant bound
        logger.debug("sot_cache: L1 max-size config unavailable, using fallback: %s", exc)
        return _L1_MAX_SIZE_FALLBACK


_L1_MAX_SIZE = _l1_max_size()

_lock = threading.RLock()

# L1: composite-key → (expires_at_monotonic, version_loaded_at, value). An
# OrderedDict so we can evict the least-recently-used entry (popitem(last=False))
# once the bound is reached, mirroring the LRU pattern in
# ``cost_optimization/prompt_cache.py``. Access order is maintained by move_to_end
# on read and insert-at-end on store.
_l1: "OrderedDict[str, tuple[float, int, Any]]" = OrderedDict()

# Process-local fallback version counters, used ONLY when Redis is unavailable so
# a local invalidate() still rotates this replica's L1 keyspace. When Redis is up,
# the authoritative counter is ``sotver:<ns>`` in Redis (shared cross-replica).
_local_versions: dict[str, int] = {}


def _version_key(namespace: str) -> str:
    return rk.sot_version_key(namespace)


def _l2_key(namespace: str, key: str, version: int) -> str:
    """Redis key for one entry, tagged with the namespace version so a version bump
    logically drops the whole namespace (old-version keys are never read again)."""
    return rk.sot_entry_key(namespace, key, version)


def _l1_key(namespace: str, key: str) -> str:
    return f"{namespace}\x1f{key}"


def _redis() -> Any | None:
    """The shared CACHE-purpose Redis client, or ``None`` when unavailable. Never
    raises — the gateway is itself fail-safe (returns ``None`` on any connection
    error)."""
    try:
        return _cache.get_cache_client()
    except Exception as exc:  # noqa: BLE001 - gateway import/connect is best-effort → degrade to DB
        logger.debug("sot_cache: redis gateway unavailable, degrading to DB: %s", exc)
        return None


def _current_version(client: Any | None, namespace: str) -> int:
    """Read the namespace version. Authoritative source is Redis (``sotver:<ns>``,
    shared cross-replica); when Redis is down we fall back to the process-local
    counter so a local invalidate() still rotates this replica's L1."""
    if client is not None:
        try:
            raw = client.get(_version_key(namespace))
            if raw is not None:
                return int(raw)
            return 0
        except Exception as exc:  # noqa: BLE001 - Redis read failed → use local fallback version
            logger.debug("sot_cache: version read failed for %s: %s", namespace, exc)
    with _lock:
        return _local_versions.get(namespace, 0)


def cached_get(
    namespace: str,
    key: str,
    loader: Callable[[], T],
    *,
    ttl: int | None = None,
    serialize: Callable[[T], Any] | None = None,
    deserialize: Callable[[Any], T] | None = None,
) -> T:
    """Cache-aside read: L1 in-proc → L2 Redis → ``loader()`` (Postgres SoT).

    ``loader`` is the durable read; it MUST already be fail-safe (a DB miss/error
    returns the strict code default — e.g. RBAC fail-DENY). On a hit the cached
    value is returned; on an L2 miss we call ``loader()`` once and ``setex`` it.

    FAIL-SAFE: any Redis error (or Redis unavailable) degrades to a direct
    ``loader()`` call — correct, just uncached. A ``loader()`` that RAISES is
    propagated and NOTHING is cached (never store a value from a failed load).

    ``ttl`` overrides the namespace default (security namespaces use a shorter
    backstop). ``serialize``/``deserialize`` adapt non-JSON-native values; by
    default the value is stored as JSON as-is.
    """
    if ttl is None:
        ttl = _SECURITY_TTL_SECONDS if namespace in SECURITY_NAMESPACES else DEFAULT_TTL_SECONDS

    client = _redis()
    version = _current_version(client, namespace)
    l1k = _l1_key(namespace, key)
    now = time.monotonic()

    # ── L1 (in-proc) ─────────────────────────────────────────────────────────
    with _lock:
        entry = _l1.get(l1k)
        if entry is not None:
            expires_at, loaded_version, value = entry
            if expires_at > now and loaded_version == version:
                # Mark most-recently-used so LRU eviction keeps hot keys.
                _l1.move_to_end(l1k)
                return value
            # Stale (expired or a newer namespace version) → drop it.
            _l1.pop(l1k, None)

    # ── L2 (Redis) ───────────────────────────────────────────────────────────
    if client is not None:
        l2k = _l2_key(namespace, key, version)
        try:
            raw = client.get(l2k)
        except Exception as exc:  # noqa: BLE001 - Redis read failed → degrade to loader (DB)
            logger.debug("sot_cache: L2 get failed (%s): %s", l2k, exc)
            raw = None
            client = None  # skip the setex below; we're degraded for this call
        if raw is not None:
            try:
                decoded = json.loads(raw)
                value = deserialize(decoded) if deserialize else decoded
                _store_l1(l1k, version, value, now)
                return value
            except Exception as exc:  # noqa: BLE001 - corrupt cache entry → reload from DB
                logger.warning("sot_cache: corrupt L2 entry %s, reloading: %s", l2k, exc)

    # ── Miss → loader (Postgres SoT). A raise here propagates uncached. ───────
    value = loader()

    # Cache the freshly-loaded value (best-effort; a Redis write failure is fine).
    if client is not None:
        try:
            payload = serialize(value) if serialize else value
            client.setex(_l2_key(namespace, key, version), int(ttl), json.dumps(payload))
        except Exception as exc:  # noqa: BLE001 - cache write is best-effort; correctness already met
            logger.debug("sot_cache: L2 setex failed for %s:%s: %s", namespace, key, exc)
    _store_l1(l1k, version, value, now)
    return value


def _store_l1(l1k: str, version: int, value: Any, now: float) -> None:
    with _lock:
        # Insert/refresh at the MRU end (overwriting an existing key would keep its
        # old position, so pop-then-set guarantees move-to-end semantics).
        _l1.pop(l1k, None)
        _l1[l1k] = (now + _L1_TTL_SECONDS, version, value)
        # Evict the oldest (LRU) entries until within the configured bound.
        while len(_l1) > _L1_MAX_SIZE:
            _l1.popitem(last=False)


def invalidate(namespace: str, key: str | None = None) -> None:
    """Invalidate cached entries after a DB write so the change is visible
    immediately on every replica. Call this AFTER the commit.

    * ``key`` given → DEL just that L2 entry (current version) + drop it from this
      replica's L1. Other replicas miss on L2 → reload (cross-replica via the
      shared L2); their in-proc L1 copy of THIS key clears within the short L1 TTL.
      Sibling keys in the namespace stay hot (no version bump → no keyspace churn).
    * ``key`` None  → bump the namespace version (INCR ``sotver:<ns>``); every
      ``sot:ns:vOLD:*`` key is logically dropped (orphaned + TTL-reaped) and every
      replica's L1 self-invalidates instantly (it reads the bumped version and
      discards old-version entries). Clears this replica's L1 immediately.

    FAIL-SAFE: any Redis error is swallowed AND L1 is still cleared — a write on
    this replica is at least locally immediate, and the short L1 TTL bounds
    cross-replica staleness while Redis (the bus) is down.
    """
    client = _redis()

    # Always clear this replica's L1 first (so a Redis-down write is still locally
    # immediate). Then DEL the L2 key / rotate the shared version.
    _clear_l1(namespace, key)

    if client is None:
        # Redis down → bump the process-local version so this replica's *future*
        # L1 entries (tagged with the new version) supersede any survivors. A
        # whole-namespace bust is local-only here (no cross-replica bus available).
        with _lock:
            _local_versions[namespace] = _local_versions.get(namespace, 0) + 1
        return

    try:
        if key is not None:
            # Single-key: DEL just this entry. No version bump → sibling keys stay
            # hot. Cross-replica: other replicas miss on the shared L2 and reload;
            # their L1 copy of this key clears within the short L1 TTL.
            version = _current_version(client, namespace)
            client.delete(_l2_key(namespace, key, version))
        else:
            # Whole-namespace: bump the shared version → rotates the keyspace +
            # forces every replica's L1 (and L2 reads) onto a fresh version →
            # immediate cross-replica invalidation of the entire namespace.
            vkey = _version_key(namespace)
            client.incr(vkey)
            # R-17: the version counter must carry a GC-backstop TTL — far longer
            # than any entry TTL, so an idle namespace's counter aging out only
            # triggers a safe cache-miss reload (old-version entries are already
            # TTL-reaped), never a stale read. Best-effort (never breaks the bump).
            _cache.best_effort_expire(client, vkey, rk.SOT_VERSION_TTL_S)
    except Exception as exc:  # noqa: BLE001 - Redis invalidate failed; L1 already cleared, L2 TTL backstops
        logger.warning("sot_cache: invalidate(%s, %s) Redis op failed: %s",
                       namespace, key, exc)
        with _lock:
            _local_versions[namespace] = _local_versions.get(namespace, 0) + 1


def _clear_l1(namespace: str, key: str | None) -> None:
    with _lock:
        if key is not None:
            _l1.pop(_l1_key(namespace, key), None)
        else:
            prefix = f"{namespace}\x1f"
            for k in [k for k in _l1 if k.startswith(prefix)]:
                _l1.pop(k, None)


def clear_all() -> None:
    """Drop ALL L1 state (tests). Does not touch Redis (a shared store; tests that
    need a clean L2 use a fresh fakeredis instance / flushdb)."""
    with _lock:
        _l1.clear()
        _local_versions.clear()
