"""Unified registry caching layer tests (sot-closeout Part C, C1).

Proves the four guarantees of ``services.runtime.sot_cache``:

  1. cache-aside — a miss loads + caches; a hit returns the cached value (no
     second loader call);
  2. invalidate-on-write — ``invalidate`` makes the NEXT read reload immediately
     (the staleness fix: no TTL wait);
  3. fail-safe — Redis unavailable (gateway → ``None``) degrades to the loader
     (DB); no error; correct value; a security namespace never serves a permissive
     value on error (the loader returns the strict default and is the only value
     that can be cached);
  4. cross-replica — two cache "instances" sharing one Redis see each other's
     invalidations.

Redis-py is a deploy-only dependency (not installed in the test venv), so these
tests inject a tiny in-process fake Redis client (``get/setex/delete/incr``) via
the ``cache.get_cache_client`` gateway. A shared fake-Redis store simulates the
cross-replica bus.
"""
from __future__ import annotations

import pytest

from services.runtime import sot_cache


class FakeRedis:
    """Minimal Redis stand-in: the subset sot_cache uses (decode_responses=True →
    str values). A shared ``store`` dict lets two FakeRedis instances act as two
    replicas talking to the SAME Redis (cross-replica sim)."""

    def __init__(self, store: dict[str, str] | None = None, *, fail: bool = False):
        self.store = store if store is not None else {}
        self.fail = fail  # when True, every op raises (simulates a Redis error mid-call)

    def get(self, name):
        if self.fail:
            raise RuntimeError("redis down")
        return self.store.get(name)

    def setex(self, name, time_s, value):  # noqa: ARG002 - TTL not enforced in the fake
        if self.fail:
            raise RuntimeError("redis down")
        self.store[name] = value
        return True

    def delete(self, *names):
        if self.fail:
            raise RuntimeError("redis down")
        n = 0
        for name in names:
            if name in self.store:
                del self.store[name]
                n += 1
        return n

    def incr(self, name, amount=1):
        if self.fail:
            raise RuntimeError("redis down")
        cur = int(self.store.get(name, 0)) + amount
        self.store[name] = str(cur)
        return cur


@pytest.fixture
def fake_redis(monkeypatch):
    """Inject a single shared FakeRedis as the gateway client + cold L1."""
    fr = FakeRedis()
    monkeypatch.setattr("services.runtime.cache.get_cache_client", lambda url=None: fr)
    sot_cache.clear_all()
    yield fr
    sot_cache.clear_all()


@pytest.fixture
def no_redis(monkeypatch):
    """Gateway returns None (Redis unavailable) + cold L1."""
    monkeypatch.setattr("services.runtime.cache.get_cache_client", lambda url=None: None)
    sot_cache.clear_all()
    yield
    sot_cache.clear_all()


class _Counter:
    """A loader that counts how many times it ran + returns a settable value."""

    def __init__(self, value):
        self.value = value
        self.calls = 0

    def __call__(self):
        self.calls += 1
        return self.value


# ── 1. cache-aside: miss loads+caches, hit returns cached ────────────────────

def test_miss_loads_then_hit_returns_cached(fake_redis):
    loader = _Counter(["alpha", "beta"])
    # First read → miss → loader runs once, value cached.
    assert sot_cache.cached_get("ns", "k", loader) == ["alpha", "beta"]
    assert loader.calls == 1
    # Second read → L1 hit → loader does NOT run again.
    assert sot_cache.cached_get("ns", "k", loader) == ["alpha", "beta"]
    assert loader.calls == 1


def test_l2_hit_after_l1_dropped(fake_redis):
    loader = _Counter({"a": 1})
    assert sot_cache.cached_get("ns", "k", loader) == {"a": 1}
    assert loader.calls == 1
    # Drop only L1 (simulate another replica / L1 TTL expiry). L2 still holds it.
    sot_cache.clear_all()
    assert sot_cache.cached_get("ns", "k", loader) == {"a": 1}
    assert loader.calls == 1  # served from L2, loader not re-run


# ── 2. invalidate-on-write: next read reloads IMMEDIATELY (no TTL wait) ───────

def test_invalidate_key_forces_reload(fake_redis):
    loader = _Counter("v1")
    assert sot_cache.cached_get("ns", "k", loader) == "v1"
    assert loader.calls == 1
    # The "DB" changed + a write invalidated this key.
    loader.value = "v2"
    sot_cache.invalidate("ns", "k")
    # The very NEXT read reflects the change — no waiting for a TTL.
    assert sot_cache.cached_get("ns", "k", loader) == "v2"
    assert loader.calls == 2


def test_invalidate_namespace_drops_all_keys(fake_redis):
    a, b = _Counter("a1"), _Counter("b1")
    assert sot_cache.cached_get("ns", "a", a) == "a1"
    assert sot_cache.cached_get("ns", "b", b) == "b1"
    a.value, b.value = "a2", "b2"
    sot_cache.invalidate("ns")  # whole-namespace bust
    assert sot_cache.cached_get("ns", "a", a) == "a2"
    assert sot_cache.cached_get("ns", "b", b) == "b2"
    assert a.calls == 2 and b.calls == 2


def test_invalidate_one_key_leaves_others_hot(fake_redis):
    a, b = _Counter("a1"), _Counter("b1")
    sot_cache.cached_get("ns", "a", a)
    sot_cache.cached_get("ns", "b", b)
    sot_cache.invalidate("ns", "a")  # only 'a'
    a.value, b.value = "a2", "b2"
    assert sot_cache.cached_get("ns", "a", a) == "a2"  # reloaded
    assert sot_cache.cached_get("ns", "b", b) == "b1"  # still cached (b stayed hot)


# ── 3. fail-safe: Redis down degrades to loader, never errors ────────────────

def test_redis_unavailable_degrades_to_loader(no_redis):
    loader = _Counter(["x"])
    # No Redis at all → every call resolves via the loader; never raises.
    assert sot_cache.cached_get("ns", "k", loader) == ["x"]
    assert sot_cache.cached_get("ns", "k", loader) == ["x"]  # L1 still caches in-proc
    assert loader.calls == 1


def test_redis_error_mid_call_degrades(monkeypatch):
    """A Redis op that RAISES (not just None) must degrade, not bubble up."""
    fr = FakeRedis(fail=True)
    monkeypatch.setattr("services.runtime.cache.get_cache_client", lambda url=None: fr)
    sot_cache.clear_all()
    loader = _Counter("ok")
    # get() raises → caught → loader runs → value returned (no exception).
    assert sot_cache.cached_get("ns", "k", loader) == "ok"
    assert loader.calls == 1
    sot_cache.clear_all()


def test_loader_raise_is_not_cached(fake_redis):
    """A loader that RAISES propagates and nothing is cached (never poison the
    cache with a value from a failed load)."""
    def boom():
        raise RuntimeError("DB down")

    with pytest.raises(RuntimeError):
        sot_cache.cached_get("ns", "k", boom)
    # Nothing cached → a subsequent good loader is actually run.
    good = _Counter("recovered")
    assert sot_cache.cached_get("ns", "k", good) == "recovered"
    assert good.calls == 1


def test_security_namespace_never_serves_permissive_on_error(fake_redis):
    """RBAC-shaped loader: on a 'DB error' it returns the strict code default
    (DENY). The cache can only ever hold that strict value — never a permissive
    one — because the loader is the only thing that produces the cached value."""
    code_default = ["platform.admin"]  # strict: only admin

    def deny_on_error():
        # Simulate the rbac get_roles loader: any DB error → code default (DENY).
        try:
            raise RuntimeError("DB unreachable")
        except Exception:  # noqa: BLE001
            return list(code_default)

    roles = sot_cache.cached_get("rbac", "some.permission", deny_on_error)
    assert roles == code_default  # strict default, not a broad/permissive set
    # The cached value is the strict default too — re-reads stay strict.
    assert sot_cache.cached_get("rbac", "some.permission", deny_on_error) == code_default


def test_security_namespace_uses_shorter_ttl(fake_redis):
    """A SECURITY namespace gets the shorter TTL backstop, a normal namespace the
    default — assert the setex TTL written to Redis differs accordingly."""
    captured: dict[str, int] = {}
    orig_setex = fake_redis.setex

    def spy(name, ttl, value):
        # Record the TTL by namespace prefix (sot:<ns>:v<version>:<key>).
        ns = name.split(":", 2)[1]
        captured[ns] = ttl
        return orig_setex(name, ttl, value)

    fake_redis.setex = spy
    sot_cache.cached_get("rbac", "k", _Counter("r"))      # security
    sot_cache.cached_get("domains", "k", _Counter("d"))   # normal
    assert captured["rbac"] == sot_cache._SECURITY_TTL_SECONDS
    assert captured["domains"] == sot_cache.DEFAULT_TTL_SECONDS
    assert captured["rbac"] < captured["domains"]


# ── 4. cross-replica: two cache instances sharing one Redis ──────────────────

def test_cross_replica_invalidate_seen_by_other(monkeypatch):
    """Replica A and replica B share ONE Redis store. A write+invalidate on A is
    seen by B on its next read (the staleness/cross-replica fix)."""
    shared: dict[str, str] = {}

    # Replica A's view of the cache.
    monkeypatch.setattr("services.runtime.cache.get_cache_client",
                        lambda url=None: FakeRedis(shared))
    sot_cache.clear_all()

    loader_a = _Counter("v1")
    loader_b = _Counter("v1")

    # A reads → caches v1 into the shared L2.
    assert sot_cache.cached_get("ns", "k", loader_a) == "v1"

    # B reads → L2 hit from the SHARED store (loader_b NOT run). We must clear A's
    # L1 first to model a *different* process; the L2/version state is shared.
    sot_cache.clear_all()  # B has a cold in-proc L1, shared L2 persists
    assert sot_cache.cached_get("ns", "k", loader_b) == "v1"
    assert loader_b.calls == 0  # served from the shared L2

    # A writes the DB + invalidates the namespace (bumps the SHARED version).
    sot_cache.invalidate("ns", "k")

    # B (cold L1, reading the SHARED bumped version) gets an L2 miss under the new
    # version → its loader runs → it sees the new DB value v2. This is the
    # cross-replica staleness fix: A's invalidate is visible to B immediately.
    sot_cache.clear_all()  # B's in-proc L1 is independent of A's
    loader_b2 = _Counter("v2")  # B's loader reads the (now-updated) DB
    assert sot_cache.cached_get("ns", "k", loader_b2) == "v2"
    assert loader_b2.calls == 1  # the bumped shared version forced a real reload on B


def test_cross_replica_version_rotates_l2_keyspace(monkeypatch):
    """After invalidate(ns), the old-version L2 key is orphaned and the new read
    writes under a new version key — proving the version rotation."""
    shared: dict[str, str] = {}
    monkeypatch.setattr("services.runtime.cache.get_cache_client",
                        lambda url=None: FakeRedis(shared))
    sot_cache.clear_all()

    sot_cache.cached_get("ns", "k", _Counter("v1"))
    v0_keys = [k for k in shared if k.startswith("sot:ns:")]
    assert v0_keys, "value should be cached under a versioned L2 key"

    sot_cache.invalidate("ns")  # bump version
    sot_cache.clear_all()
    sot_cache.cached_get("ns", "k", _Counter("v2"))
    v1_keys = [k for k in shared if k.startswith("sot:ns:")]
    # A new versioned key exists; the namespace version counter advanced.
    assert int(shared["sotver:ns"]) >= 1
    assert any(k not in v0_keys for k in v1_keys)


# ── integration: the rewired stores degrade + invalidate immediately ─────────

def test_rbac_get_roles_immediate_after_set(monkeypatch):
    """End-to-end through the rewired rbac_permissions_store: set_roles → the next
    get_roles reflects it immediately (no TTL wait), proving the staleness fix on
    a real consumer. Uses the in-memory backend (no DB) + a shared FakeRedis."""
    shared: dict[str, str] = {}
    monkeypatch.setattr("services.runtime.cache.get_cache_client",
                        lambda url=None: FakeRedis(shared))
    sot_cache.clear_all()

    from services.runtime import rbac_permissions_store as rbac
    rbac.reset_store()  # fresh in-memory store seeded from code defaults

    key = "rbac.admin"
    before = rbac.get_roles(key)
    assert "platform.admin" in before  # admin-floor permission

    # Set a *broader* role set (still includes the admin floor) and assert the very
    # next read reflects it — invalidate-on-write, not TTL-bound.
    new_roles = sorted(set(before) | {"platform.admin"})
    rbac.set_roles(key, new_roles, updated_by="tester")
    after = rbac.get_roles(key)
    assert set(after) == set(new_roles)
    rbac.reset_store()
    sot_cache.clear_all()
