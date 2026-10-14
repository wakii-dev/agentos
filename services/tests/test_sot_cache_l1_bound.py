"""L1 LRU-bound tests for the unified ``sot_cache`` (Phase-3a cache hardening).

The in-process L1 dict was UNBOUNDED — a high-cardinality keyspace (e.g.
per-(tenant,key) flag reads) could grow process RSS without limit. Phase-3a caps
it with an LRU bound (``OrderedDict`` move-to-end on read + ``popitem(last=False)``
on overflow). These tests prove:

  1. inserting past the bound evicts the OLDEST (LRU) entry;
  2. a recently-READ entry is kept (move-to-end) while a colder one is evicted;
  3. the L1 never exceeds the configured max size;
  4. the existing get / invalidate / version logic is intact under the bound.

Redis is left unavailable (gateway → None) so every read uses the in-proc L1 path
directly — exactly the path the bound guards.
"""
from __future__ import annotations

import pytest

from services.runtime import sot_cache


@pytest.fixture
def no_redis(monkeypatch):
    """Gateway returns None (Redis unavailable) + cold L1; restore the L1 bound."""
    monkeypatch.setattr("services.runtime.cache.get_cache_client", lambda url=None: None)
    sot_cache.clear_all()
    original_max = sot_cache._L1_MAX_SIZE
    yield
    sot_cache._L1_MAX_SIZE = original_max
    sot_cache.clear_all()


def _set_bound(n: int) -> None:
    sot_cache._L1_MAX_SIZE = n


def test_l1_evicts_oldest_past_bound(no_redis):
    _set_bound(3)
    # Insert 4 distinct keys into one namespace; the 1st (oldest) must be evicted.
    for i in range(4):
        sot_cache.cached_get("ns", f"k{i}", lambda i=i: f"v{i}")
    assert len(sot_cache._l1) == 3
    # k0 (oldest, never re-read) is gone; k1..k3 remain.
    keys = set(sot_cache._l1.keys())
    assert sot_cache._l1_key("ns", "k0") not in keys
    for i in (1, 2, 3):
        assert sot_cache._l1_key("ns", f"k{i}") in keys


def test_l1_never_exceeds_bound(no_redis):
    _set_bound(5)
    for i in range(50):
        sot_cache.cached_get("ns", f"k{i}", lambda i=i: i)
        assert len(sot_cache._l1) <= 5
    assert len(sot_cache._l1) == 5


def test_recently_read_entry_survives_eviction(no_redis):
    _set_bound(3)
    # Fill: k0, k1, k2.
    for i in range(3):
        sot_cache.cached_get("ns", f"k{i}", lambda i=i: f"v{i}")
    # Re-READ k0 → moves it to MRU end (loader must NOT run; it's a hit).
    sot_cache.cached_get("ns", "k0", lambda: pytest.fail("k0 should be a cache hit"))
    # Insert k3 → evicts the now-oldest, which is k1 (k0 was refreshed).
    sot_cache.cached_get("ns", "k3", lambda: "v3")
    keys = set(sot_cache._l1.keys())
    assert sot_cache._l1_key("ns", "k0") in keys   # survived (recently read)
    assert sot_cache._l1_key("ns", "k1") not in keys  # evicted (LRU)
    assert sot_cache._l1_key("ns", "k3") in keys


def test_eviction_spans_namespaces(no_redis):
    """The bound is global across namespaces (one shared L1 dict)."""
    _set_bound(2)
    sot_cache.cached_get("ns_a", "k", lambda: 1)
    sot_cache.cached_get("ns_b", "k", lambda: 2)
    sot_cache.cached_get("ns_c", "k", lambda: 3)  # evicts ns_a:k (oldest)
    assert len(sot_cache._l1) == 2
    assert sot_cache._l1_key("ns_a", "k") not in sot_cache._l1


def test_get_invalidate_version_logic_intact_under_bound(no_redis):
    """Bounding must not break cache-aside / invalidate semantics."""
    _set_bound(4)
    calls = {"n": 0}

    def loader():
        calls["n"] += 1
        return f"val{calls['n']}"

    # miss → load (val1), hit → cached (still val1)
    assert sot_cache.cached_get("ns", "k", loader) == "val1"
    assert sot_cache.cached_get("ns", "k", loader) == "val1"
    assert calls["n"] == 1
    # invalidate → next read reloads (val2)
    sot_cache.invalidate("ns", "k")
    assert sot_cache.cached_get("ns", "k", loader) == "val2"
    assert calls["n"] == 2


def test_default_bound_is_positive():
    """The module bound resolves to a sane positive value (config or fallback)."""
    assert sot_cache._l1_max_size() > 0
    assert sot_cache._L1_MAX_SIZE > 0


def test_bound_falls_back_when_config_unavailable(monkeypatch):
    """If Settings is unreadable, the bound degrades to the safe constant."""
    import builtins

    real_import = builtins.__import__

    def boom(name, *args, **kwargs):
        if name == "services.api.config":
            raise RuntimeError("config unavailable")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", boom)
    assert sot_cache._l1_max_size() == sot_cache._L1_MAX_SIZE_FALLBACK
