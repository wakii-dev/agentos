"""Singleflight tests (spec ``llm-cache-and-serving`` R-5).

No Postgres, no Redis server: the in-process path uses the module's own threading
registry; the cross-process path uses a thread-safe in-proc ``FakeRedis`` injected
as the ``redis=`` argument (the ``SET NX`` lock + result-key handoff work across
threads in one process). Roles are asserted via the ``agentops_singleflight_total``
counter (the same ``._value.get()`` delta pattern ``test_guard_engine`` uses).
"""
from __future__ import annotations

import threading
import time

from services.runtime.ai import singleflight as sf
from services.runtime.ai.singleflight import singleflight


class FakeRedisTS:
    """Thread-safe get/setex/set-NX/delete subset for the cross-process lock."""

    def __init__(self) -> None:
        self._kv: dict[str, str] = {}
        self._lock = threading.Lock()

    def set(self, name, value, nx=False, ex=None):  # noqa: A003 - redis API name
        with self._lock:
            if nx and name in self._kv:
                return None
            self._kv[name] = value
            return True

    def setex(self, name, _ttl, value):
        with self._lock:
            self._kv[name] = value
            return True

    def get(self, name):
        with self._lock:
            return self._kv.get(name)

    def delete(self, *names):
        with self._lock:
            n = 0
            for name in names:
                n += 1 if self._kv.pop(name, None) is not None else 0
            return n


def _role(role: str) -> float:
    return sf.SINGLEFLIGHT_TOTAL.labels(role=role)._value.get()


def _run_concurrent(key, *, n, wait_s, redis, leader_sleep=0.3):
    """Fire ``n`` threads at one key; return (call_count, results)."""
    calls = {"n": 0}
    calls_lock = threading.Lock()
    results: list = []
    results_lock = threading.Lock()

    def fn():
        with calls_lock:
            calls["n"] += 1
        time.sleep(leader_sleep)
        return {"value": 42}

    def worker():
        r = singleflight(key, fn, wait_s=wait_s, redis=redis)
        with results_lock:
            results.append(r)

    threads = [threading.Thread(target=worker) for _ in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return calls["n"], results


def test_inprocess_n_threads_call_fn_once():
    leader_before = _role("leader")
    calls, results = _run_concurrent("sf-inproc-1", n=8, wait_s=5.0, redis=None)
    assert calls == 1                       # exactly one computation shared
    assert all(r == {"value": 42} for r in results)
    assert len(results) == 8
    assert _role("leader") == leader_before + 1


def test_crossprocess_n_threads_call_fn_once():
    leader_before = _role("leader")
    fake = FakeRedisTS()
    calls, results = _run_concurrent("sf-xproc-1", n=6, wait_s=5.0, redis=fake)
    assert calls == 1                       # one leader computed; others polled the result key
    assert all(r == {"value": 42} for r in results)
    assert len(results) == 6
    assert _role("leader") == leader_before + 1


def test_follower_timeout_computes_itself():
    """A follower that does not get the result within ``wait_s`` computes itself —
    never deadlocks (R-5). Leader sleeps 0.5s; the follower waits only 0.05s."""
    timeout_before = _role("timeout")
    # 2 threads, tiny wait: the leader is still computing when the follower's wait
    # elapses, so the follower falls back to its own computation.
    calls, results = _run_concurrent("sf-timeout-1", n=2, wait_s=0.05, redis=None,
                                     leader_sleep=0.5)
    assert calls == 2                       # leader + the timed-out follower
    assert all(r == {"value": 42} for r in results)
    assert _role("timeout") >= timeout_before + 1


def test_leader_exception_propagates_and_releases():
    """A leader whose ``fn`` raises propagates the error and frees the key, so a
    later caller can lead a fresh computation (no stuck in-flight entry)."""
    def boom():
        raise RuntimeError("compute failed")

    try:
        singleflight("sf-exc-1", boom, wait_s=1.0, redis=None)
        raise AssertionError("expected RuntimeError")
    except RuntimeError as exc:
        assert "compute failed" in str(exc)

    # Key is free again: a fresh call leads and succeeds.
    assert singleflight("sf-exc-1", lambda: 7, wait_s=1.0, redis=None) == 7


def test_single_caller_is_leader_and_returns():
    assert singleflight("sf-solo-1", lambda: "ok", wait_s=1.0, redis=None) == "ok"
    # cross-process solo caller too
    assert singleflight("sf-solo-2", lambda: "ok", wait_s=1.0, redis=FakeRedisTS()) == "ok"
