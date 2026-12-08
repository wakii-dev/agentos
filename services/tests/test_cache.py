"""Redis gateway + key-convention tests (spec ``enterprise-scale-25k`` R-11/R-17 / T-15).

No Redis server. The real ``redis`` package IS installed in the venv (pinned to the
version the pods run — TD-0348), but every test here injects tiny fakes into
``sys.modules`` so the gateway's lazy ``import redis`` / ``from redis.sentinel import
Sentinel`` / ``import redis.asyncio`` resolve to them: these assert the gateway's
WIRING, which must hold with or without a reachable server. Covered here:

* ``redis_keys`` convention — namespace + schema version + tenant, free-text hashing,
  length cap, version bump (R-17);
* per-purpose client resolution (cache / lock / pub-sub) from Settings URLs with a
  ``REDIS_URL`` fallback (R-17 logical separation);
* Sentinel-aware master discovery when ``redis_sentinels`` is set (R-11) — for the
  sync purposes AND the async pub/sub builder the SSE bus now uses (TD-0344);
* fail-safe ``None`` + ``agentos_redis_errors_total{purpose}`` on connect/health
  failure, and silent degrade when unconfigured;
* the shared bounded reverse-index helpers (R-17 size-cap + TTL) under 10k inserts.

Pure/unit — runs on any worker, no ``AGENTOPS_TEST_PG_URL`` needed.
"""
from __future__ import annotations

import asyncio
import sys
import types

import pytest

from services.runtime import cache
from services.runtime import redis_keys as rk


# ═══════════════ redis_keys — the key convention (pure) ═══════════════
class TestRedisKeysConvention:
    def test_answer_lookup_namespaced_versioned_tenant_and_hashed(self):
        k = rk.answer_lookup_key("fptshop", "nghỉ phép năm?", "-")
        assert k.startswith(f"answer:v{rk.ANSWER_SCHEMA_VERSION}:fptshop:lk:-:")
        assert "nghỉ" not in k and "phép" not in k  # free text is hashed, never raw
        assert k == rk.answer_lookup_key("fptshop", "nghỉ phép năm?", "-")   # deterministic
        assert k != rk.answer_lookup_key("longchau", "nghỉ phép năm?", "-")  # tenant forks
        assert k != rk.answer_lookup_key("fptshop", "nghỉ phép năm?", "5")   # scope forks
        assert k != rk.answer_lookup_key("fptshop", "thai sản?", "-")        # question forks

    def test_guard_key_context_partitions_and_policy_version(self):
        base = rk.guard_verdict_key("input", "kb", "fptshop", 1, "msg")
        assert base.startswith(f"guard:v{rk.GUARD_SCHEMA_VERSION}:fptshop:input:kb:pv1:")
        assert base == rk.guard_verdict_key("input", "kb", "fptshop", 1, "msg")  # no-ctx stable
        assert base != rk.guard_verdict_key("input", "kb", "fptshop", 1, "msg", "ctx")  # ctx forks
        assert base != rk.guard_verdict_key("input", "kb", "fptshop", 2, "msg")  # policy ver forks
        assert base != rk.guard_verdict_key("output", "kb", "fptshop", 1, "msg")  # direction forks

    def test_schema_versions_bumped_to_age_out_old_keys(self):
        # enterprise-scale-25k bumps every pre-existing cache past its old scheme so
        # old keys drain by TTL rather than being read under a changed shape.
        # kb-dialog-quality G1 bumps ANSWER + SEMANTIC again (v2 → v3): a v2 answer
        # entry stores the persona-WRAPPED reply, so replaying it repeats another
        # conversation's greeting; the semantic index only POINTS at those entries,
        # so its pointers retire with them.
        # #2877 bumps them again (v5 → v6, v4 → v5): a v5 entry may hold a condition-
        # audit line quoted from a document the answer never cited.
        # #2871 bumps them again (v6 → v7, v5 → v6): a v6 entry may hold a kb_calc
        # calculation block, replayed with no judge and no display switch.
        # #2889 bumps them again (v7 → v8, v6 → v7): a v7 entry may hold an answer
        # composed from another audience's document than the table row the question names.
        assert rk.ANSWER_SCHEMA_VERSION >= 8
        assert rk.SEMANTIC_SCHEMA_VERSION >= 7
        assert rk.GUARD_SCHEMA_VERSION >= 2
        assert rk.REWRITE_SCHEMA_VERSION >= 2

    def test_length_cap_folds_pathological_keys(self):
        assert len(rk.answer_doc_index_key("x" * 1000, 7)) <= rk.MAX_KEY_LEN
        assert len(rk.singleflight_lock_key("y" * 1000)) <= rk.MAX_KEY_LEN
        assert len(rk.answer_lookup_key("t" * 1000, "q" * 1000, "s" * 100)) <= rk.MAX_KEY_LEN

    def test_tenant_colon_cannot_break_structure(self):
        k = rk.answer_lookup_key("a:b:c", "q", "-")
        # the tenant token is sanitised (no raw ':') so it cannot inject extra segments
        assert ":a:b:c:" not in k
        assert k.startswith(f"answer:v{rk.ANSWER_SCHEMA_VERSION}:a_b_c:")

    def test_singleflight_lock_result_distinct_and_versioned(self):
        assert rk.singleflight_lock_key("k").startswith(f"sf:v{rk.SINGLEFLIGHT_SCHEMA_VERSION}:lock:")
        assert rk.singleflight_result_key("k").startswith(f"sf:v{rk.SINGLEFLIGHT_SCHEMA_VERSION}:res:")
        assert rk.singleflight_lock_key("k") != rk.singleflight_result_key("k")

    def test_sot_key_format_is_byte_stable(self):
        # sot keys keep their historical format (tenant-agnostic registry cache with a
        # DYNAMIC version counter) — do not drift it (invalidation relies on it).
        assert rk.sot_entry_key("rbac", "perm.x", 3) == "sot:rbac:v3:perm.x"
        assert rk.sot_version_key("rbac") == "sotver:rbac"

    def test_rewrite_key_hashes_history_and_question(self):
        a = rk.rewrite_key("t1", [{"role": "user", "content": "hi"}], "q")
        assert a.startswith(f"kbrw:v{rk.REWRITE_SCHEMA_VERSION}:t1:")
        assert a == rk.rewrite_key("t1", [{"role": "user", "content": "hi"}], "q")
        assert a != rk.rewrite_key("t2", [{"role": "user", "content": "hi"}], "q")  # tenant
        assert a != rk.rewrite_key("t1", [{"role": "user", "content": "bye"}], "q")  # history


# ═══════════════ gateway fakes (redis package absent in the venv) ═══════════════
class _FakeClient:
    def __init__(self, *, fail_ping=False):
        self._fail_ping = fail_ping
        self.pinged = False

    def ping(self):
        self.pinged = True
        if self._fail_ping:
            raise RuntimeError("ping failed")
        return True


class _FakeSentinel:
    instances: list = []

    def __init__(self, hosts, **kwargs):
        self.hosts = list(hosts)
        self.kwargs = kwargs
        self.master_for_calls: list = []
        _FakeSentinel.instances.append(self)

    def master_for(self, name, **kwargs):
        self.master_for_calls.append((name, kwargs))
        return _FakeClient()


class _FakeAsyncClient:
    """Async counterpart of :class:`_FakeClient` (``await ping()``)."""

    instances: list = []

    def __init__(self, *, fail_ping=False):
        self._fail_ping = fail_ping
        self.pinged = False
        _FakeAsyncClient.instances.append(self)

    async def ping(self):
        self.pinged = True
        if self._fail_ping:
            raise RuntimeError("ping failed")
        return True

    async def aclose(self):
        return None


class _FakeAsyncSentinel:
    instances: list = []

    def __init__(self, hosts, **kwargs):
        self.hosts = list(hosts)
        self.kwargs = kwargs
        self.master_for_calls: list = []
        _FakeAsyncSentinel.instances.append(self)

    def master_for(self, name, **kwargs):
        self.master_for_calls.append((name, kwargs))
        return _FakeAsyncClient()


def _make_redis_module(*, from_url_raises=False, fail_ping=False):
    mod = types.ModuleType("redis")
    mod.from_url_calls = []

    class _Redis:
        @staticmethod
        def from_url(url, **kwargs):
            mod.from_url_calls.append((url, kwargs))
            if from_url_raises:
                raise RuntimeError("connect failed")
            return _FakeClient(fail_ping=fail_ping)

    mod.Redis = _Redis
    sentinel_mod = types.ModuleType("redis.sentinel")
    sentinel_mod.Sentinel = _FakeSentinel
    mod.sentinel = sentinel_mod

    # ── asyncio arm (pub/sub listener — cache.make_async_pubsub_client) ──
    async_mod = types.ModuleType("redis.asyncio")
    async_mod.from_url_calls = []

    class _AsyncRedis:
        @staticmethod
        def from_url(url, **kwargs):
            async_mod.from_url_calls.append((url, kwargs))
            if from_url_raises:
                raise RuntimeError("connect failed")
            return _FakeAsyncClient(fail_ping=fail_ping)

    async_mod.Redis = _AsyncRedis
    async_sentinel_mod = types.ModuleType("redis.asyncio.sentinel")
    async_sentinel_mod.Sentinel = _FakeAsyncSentinel
    async_mod.sentinel = async_sentinel_mod
    mod.asyncio = async_mod
    return mod, sentinel_mod, async_mod, async_sentinel_mod


def _install_fake_redis(monkeypatch, **kw):
    mod, sentinel_mod, async_mod, async_sentinel_mod = _make_redis_module(**kw)
    monkeypatch.setitem(sys.modules, "redis", mod)
    monkeypatch.setitem(sys.modules, "redis.sentinel", sentinel_mod)
    monkeypatch.setitem(sys.modules, "redis.asyncio", async_mod)
    monkeypatch.setitem(sys.modules, "redis.asyncio.sentinel", async_sentinel_mod)
    return mod


def _set(monkeypatch, **attrs):
    from services.api.config import settings

    for k, v in attrs.items():
        monkeypatch.setattr(settings, k, v, raising=False)


@pytest.fixture(autouse=True)
def _isolate(monkeypatch):
    """Cold gateway + neutralised ambient Redis config before and after each test."""
    _FakeSentinel.instances = []
    _FakeAsyncSentinel.instances = []
    _FakeAsyncClient.instances = []
    cache.reset_cache_client()
    from services.api import config

    monkeypatch.setattr(config, "get_redis_url", lambda: None, raising=False)
    from services.api.config import settings

    monkeypatch.setattr(settings, "redis_cache_url", "", raising=False)
    monkeypatch.setattr(settings, "redis_lock_url", "", raising=False)
    monkeypatch.setattr(settings, "redis_pubsub_url", "", raising=False)
    monkeypatch.setattr(settings, "redis_sentinels", "", raising=False)
    monkeypatch.setattr(settings, "redis_sentinel_master", "mymaster", raising=False)
    yield
    cache.reset_cache_client()


# ═══════════════ gateway — per-purpose client resolution (R-17) ═══════════════
class TestGatewayPurposes:
    def test_distinct_urls_per_purpose(self, monkeypatch):
        mod = _install_fake_redis(monkeypatch)
        _set(monkeypatch, redis_cache_url="redis://cache:6379/0",
             redis_lock_url="redis://lock:6379/1",
             redis_pubsub_url="redis://ps:6379/2")
        assert cache.get_cache_client() is not None
        assert cache.get_lock_client() is not None
        assert cache.get_pubsub_client() is not None
        urls = [u for (u, _kw) in mod.from_url_calls]
        assert set(urls) == {"redis://cache:6379/0", "redis://lock:6379/1", "redis://ps:6379/2"}

    def test_conn_kwargs_carry_timeouts_and_healthcheck(self, monkeypatch):
        mod = _install_fake_redis(monkeypatch)
        _set(monkeypatch, redis_cache_url="redis://c:6379/0")
        cache.get_cache_client()
        _url, kw = mod.from_url_calls[-1]
        assert kw["decode_responses"] is True
        assert kw["socket_timeout"] > 0 and kw["socket_connect_timeout"] > 0
        assert kw["health_check_interval"] > 0

    def test_fallback_to_redis_url(self, monkeypatch):
        mod = _install_fake_redis(monkeypatch)
        from services.api import config

        monkeypatch.setattr(config, "get_redis_url",
                            lambda: "redis://fallback:6379/0", raising=False)
        assert cache.get_cache_client() is not None
        assert mod.from_url_calls[-1][0] == "redis://fallback:6379/0"

    def test_purpose_client_is_a_singleton(self, monkeypatch):
        mod = _install_fake_redis(monkeypatch)
        _set(monkeypatch, redis_cache_url="redis://c:6379/0")
        a = cache.get_cache_client()
        b = cache.get_cache_client()
        assert a is b and len(mod.from_url_calls) == 1  # connected once, then cached

    def test_get_redis_client_backcompat_is_cache_client(self, monkeypatch):
        _install_fake_redis(monkeypatch)
        _set(monkeypatch, redis_cache_url="redis://c:6379/0")
        assert cache.get_redis_client() is cache.get_cache_client()

    def test_get_redis_client_explicit_url_bypasses_singleton(self, monkeypatch):
        mod = _install_fake_redis(monkeypatch)
        _set(monkeypatch, redis_cache_url="redis://c:6379/0")
        c = cache.get_redis_client("redis://explicit:6379/7")
        assert c is not None and mod.from_url_calls[-1][0] == "redis://explicit:6379/7"

    def test_reset_lets_a_changed_url_take_effect(self, monkeypatch):
        mod = _install_fake_redis(monkeypatch)
        _set(monkeypatch, redis_cache_url="redis://one:6379/0")
        cache.get_cache_client()
        _set(monkeypatch, redis_cache_url="redis://two:6379/0")
        cache.reset_cache_client()
        cache.get_cache_client()
        assert mod.from_url_calls[-1][0] == "redis://two:6379/0"


# ═══════════════ gateway — Sentinel master discovery (R-11) ═══════════════
class TestGatewaySentinel:
    def test_master_discovery_with_db_from_url(self, monkeypatch):
        _install_fake_redis(monkeypatch)
        _set(monkeypatch, redis_sentinels="s1:26379, s2:26379",
             redis_sentinel_master="mymaster",
             redis_cache_url="redis://ignored-host:6379/4")
        assert cache.get_cache_client() is not None
        assert len(_FakeSentinel.instances) == 1
        s = _FakeSentinel.instances[0]
        assert s.hosts == [("s1", 26379), ("s2", 26379)]
        name, kw = s.master_for_calls[-1]
        assert name == "mymaster"
        assert kw["db"] == 4  # DB index parsed from the purpose URL path
        assert kw["decode_responses"] is True and kw["socket_timeout"] > 0

    def test_sentinel_shared_across_purposes(self, monkeypatch):
        _install_fake_redis(monkeypatch)
        _set(monkeypatch, redis_sentinels="s1:26379")
        cache.get_cache_client()
        cache.get_lock_client()
        assert len(_FakeSentinel.instances) == 1  # one Sentinel object, reused


# ═══════ gateway — async pub/sub builder (TD-0344: the SSE bus's one source) ═══════
class TestAsyncPubSubBuilder:
    """``make_async_pubsub_client`` is what moved the SSE cross-pod bus off its own
    ``redis.asyncio.from_url`` call. It must resolve the SAME pub/sub URL, honour
    Sentinel master discovery (the capability the bus's own client lacked) and keep
    the gateway's fail-safe contract — while NOT being memoized, because a
    subscriber holds its connection and an async client is event-loop-bound."""

    def test_uses_the_pubsub_url_and_the_shared_socket_budget(self, monkeypatch):
        mod = _install_fake_redis(monkeypatch)
        _set(monkeypatch, redis_pubsub_url="redis://ps:6379/2")
        client = asyncio.run(cache.make_async_pubsub_client())
        assert client is not None and client.pinged is True
        assert len(mod.asyncio.from_url_calls) == 1
        url, kwargs = mod.asyncio.from_url_calls[0]
        assert url == "redis://ps:6379/2"          # R-17 logical split, not REDIS_URL
        assert not mod.from_url_calls              # the SYNC client was not built
        assert kwargs["decode_responses"] is True
        assert kwargs["socket_timeout"] > 0 and kwargs["health_check_interval"] > 0

    def test_falls_back_to_the_shared_redis_url(self, monkeypatch):
        mod = _install_fake_redis(monkeypatch)
        from services.api import config

        monkeypatch.setattr(config, "get_redis_url", lambda: "redis://shared:6379/0")
        assert asyncio.run(cache.make_async_pubsub_client()) is not None
        assert mod.asyncio.from_url_calls[0][0] == "redis://shared:6379/0"

    def test_sentinel_master_discovery_follows_a_failover(self, monkeypatch):
        """THE TD-0344 gap: with sentinels configured the listener client must come
        from ``master_for`` (async Sentinel), so a failover re-discovers the master
        instead of pinning cross-pod fan-out to a dead node."""
        mod = _install_fake_redis(monkeypatch)
        _set(monkeypatch, redis_sentinels="s1:26379, s2:26379",
             redis_sentinel_master="mymaster",
             redis_pubsub_url="redis://ignored-host:6379/3")
        assert asyncio.run(cache.make_async_pubsub_client()) is not None
        assert not mod.asyncio.from_url_calls  # never a direct URL dial
        assert len(_FakeAsyncSentinel.instances) == 1
        sentinel = _FakeAsyncSentinel.instances[0]
        assert sentinel.hosts == [("s1", 26379), ("s2", 26379)]
        name, kwargs = sentinel.master_for_calls[-1]
        assert name == "mymaster"
        assert kwargs["db"] == 3  # DB index parsed from the pub/sub URL path
        assert kwargs["decode_responses"] is True

    def test_each_call_builds_a_dedicated_client(self, monkeypatch):
        """Not memoized: a subscriber keeps its connection for the whole
        subscription, and an async client belongs to the loop that created it."""
        _install_fake_redis(monkeypatch)
        _set(monkeypatch, redis_pubsub_url="redis://ps:6379/2")
        first = asyncio.run(cache.make_async_pubsub_client())
        second = asyncio.run(cache.make_async_pubsub_client())
        assert first is not None and second is not None and first is not second

    def test_connect_failure_is_fail_safe_and_counted(self, monkeypatch):
        """Any fault ⇒ ``None`` + ``agentos_redis_errors_total{purpose="pubsub"}``;
        a caller that REQUIRES pub/sub (``sse_bus_mode=redis``) raises on its own."""
        _install_fake_redis(monkeypatch, fail_ping=True)
        _set(monkeypatch, redis_pubsub_url="redis://ps:6379/2")
        before = cache.REDIS_ERRORS.labels(purpose="pubsub")._value.get()
        assert asyncio.run(cache.make_async_pubsub_client()) is None
        assert cache.REDIS_ERRORS.labels(purpose="pubsub")._value.get() - before == 1

    def test_unconfigured_degrades_silently_without_an_error_count(self, monkeypatch):
        """No URL and no sentinels is a deployment CHOICE (single replica), not a
        fault — so no metric, no log noise, just no fan-out."""
        _install_fake_redis(monkeypatch)
        before = cache.REDIS_ERRORS.labels(purpose="pubsub")._value.get()
        assert asyncio.run(cache.make_async_pubsub_client()) is None
        assert cache.REDIS_ERRORS.labels(purpose="pubsub")._value.get() == before


# ═══════════════ gateway — fail-safe (R-11 degrade-safe) ═══════════════
class TestGatewayFailSafe:
    def test_connect_failure_returns_none_and_meters(self, monkeypatch):
        _install_fake_redis(monkeypatch, from_url_raises=True)
        _set(monkeypatch, redis_cache_url="redis://c:6379/0")
        before = cache.REDIS_ERRORS.labels(purpose="cache")._value.get()
        assert cache.get_cache_client() is None
        assert cache.REDIS_ERRORS.labels(purpose="cache")._value.get() == before + 1

    def test_ping_failure_returns_none(self, monkeypatch):
        _install_fake_redis(monkeypatch, fail_ping=True)
        _set(monkeypatch, redis_lock_url="redis://l:6379/0")
        assert cache.get_lock_client() is None

    def test_a_failed_connect_is_retried_after_the_cooldown_not_cached_forever(
            self, monkeypatch):
        """Redis down at pod start must not leave the tier degraded for the pod's
        lifetime (quota per-pod, singleflight off). Red when the failure is cached."""
        mod = _install_fake_redis(monkeypatch, from_url_raises=True)
        _set(monkeypatch, redis_cache_url="redis://c:6379/0")
        clock = [1000.0]
        monkeypatch.setattr(cache.time, "monotonic", lambda: clock[0])
        assert cache.get_cache_client() is None
        calls = len(mod.from_url_calls)
        clock[0] += cache._RETRY_AFTER_S / 2
        assert cache.get_cache_client() is None
        assert len(mod.from_url_calls) == calls      # inside the cooldown: no re-dial
        recovered = _install_fake_redis(monkeypatch)  # Redis is back
        clock[0] += cache._RETRY_AFTER_S
        client = cache.get_cache_client()
        assert client is not None and recovered.from_url_calls
        clock[0] += cache._RETRY_AFTER_S * 10
        assert cache.get_cache_client() is client    # healthy ⇒ singleton again

    def test_unconfigured_degrades_silently_without_error(self, monkeypatch):
        _install_fake_redis(monkeypatch)  # no urls, no sentinels, no REDIS_URL
        before = cache.REDIS_ERRORS.labels(purpose="pubsub")._value.get()
        assert cache.get_pubsub_client() is None
        # unconfigured is NOT an error (just degrade to DB) — the counter is untouched
        assert cache.REDIS_ERRORS.labels(purpose="pubsub")._value.get() == before


# ═══════════════ bounded reverse index (R-17) ═══════════════
class _FakeSetRedis:
    def __init__(self):
        self.sets: dict[str, set] = {}
        self.ttls: dict[str, int] = {}

    def sadd(self, k, *m):
        self.sets.setdefault(k, set()).update(m)
        return 1

    def scard(self, k):
        return len(self.sets.get(k, set()))

    def spop(self, k, count=1):
        s = self.sets.get(k, set())
        out = []
        for _ in range(min(int(count), len(s))):
            out.append(s.pop())
        return out

    def smembers(self, k):
        return set(self.sets.get(k, set()))

    def srem(self, k, *m):
        s = self.sets.get(k, set())
        for x in m:
            s.discard(x)
        return 1

    def delete(self, *k):
        for x in k:
            self.sets.pop(x, None)
        return 1

    def expire(self, k, ttl):
        self.ttls[k] = ttl
        return True


class TestReverseIndexBounded:
    def test_bounded_under_10k_inserts(self):
        r = _FakeSetRedis()
        key = rk.answer_doc_index_key("fptshop", 1)
        for i in range(10_000):
            cache.reverse_index_add(r, key, f"lk{i}", ttl=100, max_members=2000)
        assert r.scard(key) <= 2000          # never an unbounded bigkey (R-17)
        assert r.ttls.get(key) == 100        # TTL refreshed on every add

    def test_default_cap_is_the_module_constant(self):
        r = _FakeSetRedis()
        for i in range(rk.MAX_REVERSE_INDEX_MEMBERS + 500):
            cache.reverse_index_add(r, "k", f"m{i}", ttl=60)
        assert r.scard("k") <= rk.MAX_REVERSE_INDEX_MEMBERS

    def test_members_remove_drop(self):
        r = _FakeSetRedis()
        cache.reverse_index_add(r, "k", "a", ttl=60)
        cache.reverse_index_add(r, "k", "b", ttl=60)
        assert cache.reverse_index_members(r, "k") == {"a", "b"}
        cache.reverse_index_remove(r, "k", "a")
        assert cache.reverse_index_members(r, "k") == {"b"}
        cache.reverse_index_drop(r, "k")
        assert cache.reverse_index_members(r, "k") == set()

    def test_failsafe_none_client_never_raises(self):
        cache.reverse_index_add(None, "k", "m", ttl=1)
        cache.reverse_index_remove(None, "k", "m")
        cache.reverse_index_drop(None, "k")
        assert cache.reverse_index_members(None, "k") == set()

    def test_best_effort_expire_tolerates_missing_method(self):
        class _NoExpire:
            pass

        cache.best_effort_expire(_NoExpire(), "k", 100)  # must NOT raise
        cache.best_effort_expire(None, "k", 100)         # None client → no-op
        r = _FakeSetRedis()
        cache.best_effort_expire(r, "k", 50)
        assert r.ttls["k"] == 50


# ═══════════════ R-17: every write carries a positive TTL ═══════════════
class _TTLFake:
    """Records the TTL of every write so a test can assert ``ttl > 0`` on each path.
    Supports the small command subset the write paths use."""

    def __init__(self):
        self.kv: dict[str, str] = {}
        self.ttls: dict[str, int] = {}

    def get(self, name):
        return self.kv.get(name)

    def set(self, name, value, nx=False, ex=None):  # noqa: A003 - redis API name
        if nx and name in self.kv:
            return None
        self.kv[name] = value
        if ex is not None:
            self.ttls[name] = ex
        return True

    def setex(self, name, ttl, value):
        self.kv[name] = value
        self.ttls[name] = ttl
        return True

    def delete(self, *names):
        for n in names:
            self.kv.pop(n, None)
        return 1

    def incr(self, name):
        self.kv[name] = str(int(self.kv.get(name, "0")) + 1)
        return int(self.kv[name])

    def expire(self, name, ttl):
        self.ttls[name] = ttl
        return True


class TestWritesCarryTTL:
    def test_rewrite_cache_store_sets_ttl(self):
        from services.runtime.ai import kb_rewrite_cache as rw

        fake = _TTLFake()
        assert rw.ttl() > 0
        key = rw.key("t1", [{"role": "user", "content": "hi"}], "q")
        rw.store(fake, key, {"outcome": "ok"}, rw.ttl())
        assert fake.ttls.get(key, 0) > 0

    def test_singleflight_lock_and_result_carry_ttl(self):
        from services.runtime.ai.singleflight import singleflight

        fake = _TTLFake()
        out = singleflight("k", lambda: {"v": 1}, wait_s=1.0, redis=fake)
        assert out == {"v": 1}
        assert fake.ttls.get(rk.singleflight_lock_key("k"), 0) > 0
        assert fake.ttls.get(rk.singleflight_result_key("k"), 0) > 0

    def test_guard_verdict_cache_set_carries_ttl(self):
        from services.runtime.ai.guard import engine

        fake = _TTLFake()
        key = engine._cache_key("input", "kb", "fptshop", 1, "msg")
        ttl = engine._cache_ttl()
        assert ttl > 0
        engine._cache_set(fake, key, "block", "politics", ttl)
        assert fake.ttls.get(key, 0) > 0

    def test_sot_version_counter_carries_ttl(self, monkeypatch):
        from services.runtime import sot_cache

        fake = _TTLFake()
        monkeypatch.setattr(cache, "get_cache_client", lambda: fake)
        sot_cache.clear_all()
        # whole-namespace invalidate bumps + TTLs the version counter (R-17).
        sot_cache.invalidate("rbac")
        vkey = rk.sot_version_key("rbac")
        assert int(fake.kv.get(vkey, "0")) >= 1
        assert fake.ttls.get(vkey, 0) > 0
        sot_cache.clear_all()
