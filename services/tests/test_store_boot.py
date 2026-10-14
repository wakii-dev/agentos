"""Unit tests for the shared boot-Store retry helper (P1-C / P2-A).

Covers ``services.runtime.store_boot.store_with_retry``:
  * retries on a TRANSIENT ``psycopg.OperationalError`` then succeeds;
  * the backoff is BOUNDED (exponential, capped at ``max_delay``) and JITTERED
    (each sleep ≥ the base delay and < base + min(1.0, base));
  * a NON-``OperationalError`` (e.g. a bad-DSN ``RuntimeError``) re-raises
    IMMEDIATELY (no retry);
  * the hard ``attempts`` cap re-raises the last ``OperationalError`` rather than
    hanging forever.

No live database is touched — the Store factory and the sleep function are
injected (the helper's test seams).
"""
from __future__ import annotations

import psycopg
import pytest

from services.runtime.store_boot import jittered_delay, store_with_retry


class _Sentinel:
    """Stand-in for a successfully constructed Store."""


def _make_factory(fail_times: int, exc: BaseException):
    """A factory that raises ``exc`` the first ``fail_times`` calls, then returns
    a ``_Sentinel``. Records every invocation."""
    state = {"calls": 0}

    def factory(*args, **kwargs):
        state["calls"] += 1
        if state["calls"] <= fail_times:
            raise exc
        return _Sentinel()

    factory.state = state  # type: ignore[attr-defined]
    return factory


def test_retries_operational_error_then_succeeds():
    """OperationalError twice → 3rd attempt succeeds; sleeps recorded twice."""
    sleeps: list[float] = []
    factory = _make_factory(2, psycopg.OperationalError("connection refused"))

    result = store_with_retry(
        "postgresql://x:y@db:5432/z",
        base_delay=1.0,
        max_delay=30.0,
        store_factory=factory,
        sleep=sleeps.append,
    )

    assert isinstance(result, _Sentinel)
    assert factory.state["calls"] == 3  # 2 failures + 1 success
    assert len(sleeps) == 2  # slept before attempt 2 and attempt 3


def test_backoff_is_bounded_and_jittered():
    """Each sleep is ≥ its base delay and < base + jitter ceiling; the base grows
    exponentially and is capped at ``max_delay``."""
    sleeps: list[float] = []
    # Fail enough times to exercise several backoff steps and hit the cap.
    factory = _make_factory(5, psycopg.OperationalError("down"))

    store_with_retry(
        "postgresql://x:y@db:5432/z",
        attempts=8,
        base_delay=1.0,
        max_delay=4.0,
        store_factory=factory,
        sleep=sleeps.append,
    )

    # Base delays before each retry: 1, 2, 4, 4(capped), 4(capped) — 5 sleeps.
    expected_bases = [1.0, 2.0, 4.0, 4.0, 4.0]
    assert len(sleeps) == 5
    for slept, base in zip(sleeps, expected_bases):
        # Jitter is U(0, min(1.0, base)): slept ∈ [base, base + min(1.0, base)).
        assert slept >= base
        assert slept < base + min(1.0, base) + 1e-9
    # Bounded: never exceeds max_delay + the jitter ceiling.
    assert max(sleeps) < 4.0 + 1.0 + 1e-9


def test_non_operational_error_reraises_immediately():
    """A bad-DSN RuntimeError (Store.__init__ raises this) is NOT a transient
    condition — it must re-raise on the FIRST attempt with no sleep."""
    sleeps: list[float] = []
    factory = _make_factory(1, RuntimeError("AGENTOPS_DB_URL must be a postgresql:// URL"))

    with pytest.raises(RuntimeError, match="postgresql"):
        store_with_retry(
            "not-a-valid-url",
            store_factory=factory,
            sleep=sleeps.append,
        )

    assert factory.state["calls"] == 1  # no retry
    assert sleeps == []  # never slept


def test_gives_up_after_attempts_and_reraises_last_operational_error():
    """When Postgres never recovers, the last OperationalError propagates after
    exactly ``attempts`` tries (fail-loud, no infinite hang)."""
    sleeps: list[float] = []
    factory = _make_factory(99, psycopg.OperationalError("never recovers"))

    with pytest.raises(psycopg.OperationalError, match="never recovers"):
        store_with_retry(
            "postgresql://x:y@db:5432/z",
            attempts=4,
            base_delay=0.5,
            store_factory=factory,
            sleep=sleeps.append,
        )

    assert factory.state["calls"] == 4  # exactly `attempts` tries
    assert len(sleeps) == 3  # slept between the 4 tries, not after the last


def test_no_arg_factory_for_worker_path():
    """The worker constructs ``Store()`` (no DSN). With dsn=None the factory is
    called with NO positional arg (config resolves the DSN internally)."""
    received: list[tuple] = []

    def factory(*args):
        received.append(args)
        return _Sentinel()

    result = store_with_retry(dsn=None, store_factory=factory)

    assert isinstance(result, _Sentinel)
    assert received == [()]  # called with no positional arg


def test_dsn_passed_positionally_for_api_path():
    """The api passes a resolved DSN; the factory receives it positionally."""
    received: list[tuple] = []

    def factory(*args):
        received.append(args)
        return _Sentinel()

    dsn = "postgresql://u:p@h:5432/d"
    store_with_retry(dsn, store_factory=factory)

    assert received == [(dsn,)]


def test_jittered_delay_bounds():
    """``jittered_delay(d)`` ∈ [d, d + min(1.0, d)) for both small and large d."""
    for d in (0.5, 1.0, 5.0, 30.0):
        for _ in range(200):
            j = jittered_delay(d)
            assert j >= d
            assert j < d + min(1.0, d) + 1e-9
