"""#2666 — ``migrations.apply`` never parks the lock queue: short lock_timeout + whole-sweep retry.

Incident (dev EKS, 2026-12-02): the ``migrate-db`` init ran ``ALTER TABLE workers ALTER COLUMN
tenant_id DROP DEFAULT`` behind two ``idle in transaction`` worker sessions; with a 60s
``lock_timeout`` that queued ACCESS EXCLUSIVE request blocked every later INSERT/SELECT on the
table for 60s. Real-PG tests below reproduce exactly that statement and blocker; the unit
tests (a fake connection, no PG) pin the retry/no-retry/budget decisions.
"""
from __future__ import annotations

import logging
import threading
import time
from types import SimpleNamespace

import psycopg
import pytest
from psycopg.errors import DeadlockDetected, LockNotAvailable

from services.runtime import migrations as mig
from services.runtime.migrations import _lock_retry

KEY = mig._MIGRATION_ADVISORY_LOCK
INCIDENT_DDL = "ALTER TABLE workers ALTER COLUMN tenant_id DROP DEFAULT"


# ───────────────────────────── unit: no PG ─────────────────────────────

class _FakeConn:
    def __init__(self):
        self.sql: list[str] = []
        self.events: list[str] = []

    def cursor(self):
        return _Cur(self)

    def commit(self):
        self.events.append("commit")

    def rollback(self):
        self.events.append("rollback")


class _Cur:
    def __init__(self, conn):
        self.c = conn

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=()):
        self.c.sql.append(sql)
        self.c.events.append(sql)


@pytest.fixture
def no_sleep(monkeypatch):
    waits: list[float] = []
    monkeypatch.setattr(_lock_retry, "_sleep", waits.append)
    return waits


def test_non_lock_error_is_not_retried_and_propagates_unchanged(no_sleep):
    conn, calls = _FakeConn(), []

    def boom():
        calls.append(1)
        raise DeadlockDetected("deadlock")      # a DIFFERENT 'lock-ish' error: not our case

    with pytest.raises(DeadlockDetected):
        _lock_retry.run_with_lock_retry(conn, boom, budget_seconds=120)
    assert calls == [1] and no_sleep == [], "a non-lock error must not be retried"
    assert conn.sql == [f"SET lock_timeout = '{_lock_retry.LOCK_TIMEOUT_SECONDS}s'",
                        "RESET lock_timeout"], "session lock_timeout must be restored"


def test_lock_error_reruns_the_whole_sweep_after_rollback_and_warns(no_sleep, caplog):
    conn, calls = _FakeConn(), []

    def flaky():
        calls.append(len(conn.events))
        if len(calls) < 3:
            raise LockNotAvailable("canceling statement due to lock timeout")

    with caplog.at_level(logging.WARNING, logger=_lock_retry.__name__):
        _lock_retry.run_with_lock_retry(conn, flaky, budget_seconds=120)
    assert len(calls) == 3 and len(no_sleep) == 2
    assert conn.events.count("rollback") == 2, "each failed sweep must be rolled back"
    warns = [r.getMessage() for r in caplog.records if r.levelno == logging.WARNING]
    assert len(warns) == 2 and "attempt 1" in warns[0] and "attempt 2" in warns[1]
    # backoff grows (equal jitter: attempt n waits in [c/2, c], c = 0.5 * 2**(n-1))
    assert 0.25 <= no_sleep[0] <= 0.5 and 0.5 <= no_sleep[1] <= 1.0
    assert conn.sql[-1] == "RESET lock_timeout"


def test_budget_exhaustion_raises_a_clear_error_naming_the_blocker_query(no_sleep, monkeypatch):
    conn = _FakeConn()
    clock = iter([0.0, 0.0, 10.0, 10.0])   # started · attempt-1 check (fits) · attempt-2 check · msg
    # Swap the module's ``time`` (not the global one: pytest reads the real clock too).
    monkeypatch.setattr(_lock_retry, "time", SimpleNamespace(monotonic=lambda: next(clock)))

    def always_blocked():
        raise LockNotAvailable("canceling statement due to lock timeout")

    with pytest.raises(RuntimeError, match=r"blocked by a lock.*pg_blocking_pids") as ei:
        _lock_retry.run_with_lock_retry(conn, always_blocked, budget_seconds=5)
    assert isinstance(ei.value.__cause__, LockNotAvailable), "the original error must chain"
    assert len(no_sleep) == 1, "one retry fit the budget; none once it was spent"


def test_apply_routes_through_the_retry_and_keeps_the_lock_contract(monkeypatch, no_sleep):
    """``apply`` retries a lock timeout, still asserts the schema, and frees the advisory lock."""
    from services.tests.test_migration_lock_release import FakePgConn

    conn, calls = FakePgConn(), []

    def apply_all(c):
        calls.append(1)
        if len(calls) == 1:
            raise LockNotAvailable("canceling statement due to lock timeout")

    monkeypatch.setattr(mig, "_apply_all", apply_all)
    monkeypatch.setattr(mig, "assert_required_schema", lambda c: None)
    mig.apply(conn)
    assert len(calls) == 2 and not conn.locks and not conn.closed
    assert "rollback" in conn.events


def test_phase4_ensure_paths_use_the_same_wrapper_and_retry(monkeypatch, no_sleep):
    """``ensure_phase4b/4c`` (API lifespan) share ``_apply_postgres`` with ``apply_up``: short
    lock_timeout, a lock timeout is retried, the session ends RESET and committed (#2666)."""
    from contextlib import contextmanager

    from services.runtime import migrations_phase4b, migrations_phase4c
    from services.tests.test_migration_lock_release import FakePgConn

    for mod, ensure in ((migrations_phase4b, migrations_phase4b.ensure_phase4b),
                        (migrations_phase4c, migrations_phase4c.ensure_phase4c)):
        conn = FakePgConn()
        monkeypatch.setattr(mod, "_read_sql", lambda n: "PHASE4-SQL")
        seen = []
        orig = FakePgConn.cursor

        class _Boom:      # first execution of the SQL hits a lock timeout, second succeeds
            n = 0

        def cursor(self, _orig=orig, _seen=seen):
            cur = _orig(self)
            real = cur.execute

            def execute(sql, params=(), _real=real):
                if sql == "PHASE4-SQL":
                    _Boom.n += 1
                    _seen.append(self.setting)
                    if _Boom.n == 1:
                        raise LockNotAvailable("canceling statement due to lock timeout")
                _real(sql, params)
            cur.execute = execute
            return cur
        monkeypatch.setattr(FakePgConn, "cursor", cursor)

        class _Store:
            dialect = "postgres"

            @contextmanager
            def _conn(self, _c=conn):
                yield _c

        ensure(_Store())
        monkeypatch.setattr(FakePgConn, "cursor", orig)
        assert seen == [f"{_lock_retry.LOCK_TIMEOUT_SECONDS}s"] * 2, "retried under the short timeout"
        assert len(no_sleep) >= 1 and conn.setting_committed is None, mod.__name__
        no_sleep.clear()


def test_knowledge_layer_lets_a_lock_timeout_reach_the_retry_but_keeps_other_behaviour(caplog):
    """#2666 P3: ``CREATE EXTENSION`` blocked by a lock is NOT 'pgvector unavailable'."""
    from services.runtime.migrations import knowledge_layer

    class Cur:
        def __init__(self, exc):
            self.exc = exc
            self.stmts = []

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def execute(self, sql, params=()):
            self.stmts.append(sql)
            raise self.exc

    class Conn:
        def __init__(self, exc):
            self.cur, self.events = Cur(exc), []

        def cursor(self):
            return self.cur

        def commit(self):
            self.events.append("commit")

        def rollback(self):
            self.events.append("rollback")

    locked = Conn(LockNotAvailable("lock timeout"))
    with pytest.raises(LockNotAvailable):
        knowledge_layer.apply_postgres(locked)
    assert locked.events == ["rollback"]

    other = Conn(psycopg.errors.InsufficientPrivilege("permission denied to create extension"))
    with caplog.at_level(logging.WARNING, logger=knowledge_layer.logger.name):
        knowledge_layer.apply_postgres(other)          # old behaviour: warn + skip, no raise
    assert other.events == ["rollback"] and len(other.cur.stmts) == 1
    assert any("pgvector extension unavailable" in r.getMessage() for r in caplog.records)


# ───────────────────────────── real Postgres ─────────────────────────────

def _incident_apply_all(conn) -> None:
    """The statement that hung dev EKS: idempotent, yet ACCESS EXCLUSIVE on ``workers``."""
    with conn.cursor() as cur:
        cur.execute(INCIDENT_DDL)
    conn.commit()


@pytest.fixture
def blocker(pg_store):
    """A session holding ACCESS SHARE on ``workers`` inside an open transaction (an
    ``idle in transaction`` worker). ``release()`` ends it."""
    conn = psycopg.connect(pg_store.dsn)
    conn.execute("LOCK TABLE workers IN ACCESS SHARE MODE")

    def release() -> None:
        conn.rollback()
    try:
        yield release
    finally:
        conn.close()


@pytest.fixture
def short_timeout(monkeypatch):
    monkeypatch.setattr(_lock_retry, "LOCK_TIMEOUT_SECONDS", 1)


def _run_apply_in_thread(dsn, result: dict, *, lock_wait_seconds: int):
    def run():
        conn = psycopg.connect(dsn)
        try:
            t0 = time.monotonic()
            try:
                mig.apply(conn, lock_wait_seconds=lock_wait_seconds)
            except Exception as exc:  # noqa: BLE001 - handed to the test thread
                result["error"] = exc
            result["elapsed"] = time.monotonic() - t0
        finally:
            conn.close()

    t = threading.Thread(target=run, daemon=True)
    t.start()
    return t


def _wait_until_apply_is_queued(dsn, timeout=10.0) -> None:
    """Poll until the ALTER sits ungranted in the lock queue of ``workers``."""
    deadline = time.monotonic() + timeout
    with psycopg.connect(dsn, autocommit=True) as probe:
        while time.monotonic() < deadline:
            row = probe.execute("SELECT 1 FROM pg_locks WHERE NOT granted "
                                "AND relation = 'workers'::regclass").fetchone()
            if row:
                return
            time.sleep(0.05)
    raise AssertionError("the DDL never queued behind the blocker")


def test_apply_retries_a_blocked_sweep_and_succeeds_once_the_blocker_ends(
        pg_store, blocker, short_timeout, monkeypatch, caplog):
    monkeypatch.setattr(mig, "_apply_all", _incident_apply_all)
    result: dict = {}
    with caplog.at_level(logging.WARNING, logger=_lock_retry.__name__):
        t = _run_apply_in_thread(pg_store.dsn, result, lock_wait_seconds=30)
        _wait_until_apply_is_queued(pg_store.dsn)
        time.sleep(1.8)          # > one lock_timeout: the first attempt MUST fail and retry
        blocker()
        t.join(30)
    assert not t.is_alive(), "apply hung"
    assert "error" not in result, f"apply failed instead of retrying: {result.get('error')!r}"
    retries = [r for r in caplog.records
               if r.levelno == logging.WARNING and "blocked by a lock" in r.getMessage()]
    assert retries, "no retry WARNING: the blocked sweep was never retried"
    with psycopg.connect(pg_store.dsn, autocommit=True) as probe:
        assert probe.execute("SELECT pg_try_advisory_lock(%s)", (KEY,)).fetchone()[0] is True


def test_apply_raises_within_the_budget_when_the_lock_is_never_released(
        pg_store, blocker, short_timeout, monkeypatch):
    monkeypatch.setattr(mig, "_apply_all", _incident_apply_all)
    result: dict = {}
    t = _run_apply_in_thread(pg_store.dsn, result, lock_wait_seconds=3)
    t.join(30)
    assert not t.is_alive(), "apply hung past its budget"
    err = result.get("error")
    assert isinstance(err, RuntimeError) and "pg_blocking_pids" in str(err), repr(err)
    assert isinstance(err.__cause__, LockNotAvailable)
    assert result["elapsed"] < 3 + 1 + 3, "budget + one lock_timeout + slack"
    with psycopg.connect(pg_store.dsn, autocommit=True) as probe:   # advisory lock was freed
        assert probe.execute("SELECT pg_try_advisory_lock(%s)", (KEY,)).fetchone()[0] is True


def test_a_blocked_ddl_does_not_park_other_sessions_longer_than_lock_timeout(
        pg_store, blocker, short_timeout, monkeypatch):
    """The incident itself: while the ALTER queues, a third session's SELECT on the table
    waits behind it. With lock_timeout=1s that wait is ~1s, not 60s."""
    monkeypatch.setattr(mig, "_apply_all", _incident_apply_all)
    result: dict = {}
    t = _run_apply_in_thread(pg_store.dsn, result, lock_wait_seconds=30)
    try:
        _wait_until_apply_is_queued(pg_store.dsn)
        with psycopg.connect(pg_store.dsn, autocommit=True) as third:
            t0 = time.monotonic()
            third.execute("SELECT 1 FROM workers LIMIT 1").fetchall()
            waited = time.monotonic() - t0
    finally:
        blocker()
        t.join(30)
    assert waited < 1 + 1.5, f"SELECT parked {waited:.1f}s behind the DDL (lock_timeout is 1s)"
    assert "error" not in result, result.get("error")
