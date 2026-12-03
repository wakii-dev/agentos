"""Postgres integration test for the boot-DDL advisory-lock serialization.

Guards the fix for the worker CrashLoopBackOff: every pod (api + N workers) runs
``services.runtime.migrations.apply`` on boot, and concurrent idempotent DDL still
takes ``AccessExclusiveLock`` on the same relation, so two pods deadlock
(``psycopg.errors.DeadlockDetected``). ``apply()`` wraps ``_apply_all`` in a
Postgres SESSION advisory lock (``_MIGRATION_ADVISORY_LOCK = 0x41474F50``) so only
one pod runs DDL at a time; the rest block, then execute idempotent no-ops.

These tests prove:
  1. The lock KEY is exclusive — while connection A holds
     ``pg_advisory_lock(0x41474F50)``, connection B's ``pg_try_advisory_lock`` on
     the same key returns FALSE; after A unlocks, B can acquire.
  2. ``apply()`` actually HOLDS that lock for the duration of ``_apply_all`` (a
     second connection cannot acquire it mid-DDL) and RELEASES it afterwards.

SAFETY / ISOLATION (identical contract to test_migration_pg_integration.py):
  * Runs ONLY when ``AGENTOPS_TEST_PG_URL`` is set (a dedicated test server the
    operator opts into); otherwise the whole module is skipped. It does NOT use
    ``AGENTOS_DB_URL`` and never touches shared/dev infrastructure by default, so
    it is gated like the other pg-integration tests (runs in CI's
    ``phase4-postgres-contract`` job) and never breaks the DB-free gates.
  * Each test creates a UNIQUELY-named throwaway database, runs against it, and
    DROPs it in teardown. No shared schema is mutated.

Run locally against a disposable Postgres, e.g.:
    AGENTOPS_TEST_PG_URL=postgresql://user:pass@localhost:5432/postgres \
        .venv/bin/pytest services/tests/test_migration_advisory_lock.py -n0 -q
"""
from __future__ import annotations

import os
import uuid

import pytest

_PG_URL = os.environ.get("AGENTOPS_TEST_PG_URL")
psycopg = pytest.importorskip("psycopg") if _PG_URL else None

pytestmark = pytest.mark.skipif(
    not _PG_URL,
    reason="AGENTOPS_TEST_PG_URL not set — Postgres advisory-lock integration "
           "tests skipped (same contract as test_migration_pg_integration.py)",
)

from services.runtime.migrations import _MIGRATION_ADVISORY_LOCK  # noqa: E402


def _split_dsn(dsn: str) -> tuple[str, str]:
    """Return (admin_dsn_to_postgres_db, base_without_dbname)."""
    head, _, _tail = dsn.rpartition("/")
    return head + "/postgres", head


@pytest.fixture
def pg_factory():
    """Yield a callable that opens fresh connections to ONE throwaway DB.

    The throwaway DB is created once per test and dropped in teardown; the factory
    lets a test open multiple INDEPENDENT sessions against it (needed to prove the
    session-scoped advisory lock blocks a *second* connection)."""
    admin_dsn, base = _split_dsn(_PG_URL)
    dbname = f"agentos_test_lock_{uuid.uuid4().hex[:12]}"
    admin = psycopg.connect(admin_dsn, autocommit=True)
    try:
        admin.execute(f'CREATE DATABASE "{dbname}"')
    finally:
        admin.close()

    opened: list = []

    def _open(**kwargs):
        conn = psycopg.connect(f"{base}/{dbname}", **kwargs)
        opened.append(conn)
        return conn

    try:
        yield _open
    finally:
        for conn in opened:
            try:
                conn.close()
            except Exception:  # noqa: BLE001 - best-effort cleanup
                pass
        admin = psycopg.connect(admin_dsn, autocommit=True)
        try:
            admin.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = %s AND pid <> pg_backend_pid()", (dbname,))
            admin.execute(f'DROP DATABASE IF EXISTS "{dbname}"')
        finally:
            admin.close()


def _try_lock(conn, key: int = _MIGRATION_ADVISORY_LOCK) -> bool:
    """Non-blocking attempt to take the advisory lock on ``conn``. True == acquired."""
    with conn.cursor() as cur:
        cur.execute("SELECT pg_try_advisory_lock(%s)", (key,))
        return bool(cur.fetchone()[0])


# ─────────────────────────── 1. lock key is exclusive ───────────────────────

def test_advisory_lock_key_serializes_two_connections(pg_factory):
    """A holds pg_advisory_lock(KEY) → B's pg_try_advisory_lock(KEY) is FALSE;
    after A unlocks, B can acquire. Proves the key is an exclusive mutex."""
    conn_a = pg_factory(autocommit=True)
    conn_b = pg_factory(autocommit=True)

    # A takes the lock.
    with conn_a.cursor() as cur:
        cur.execute("SELECT pg_advisory_lock(%s)", (_MIGRATION_ADVISORY_LOCK,))

    # B cannot acquire while A holds it.
    assert _try_lock(conn_b) is False, "B acquired the lock while A held it — not exclusive"

    # A releases.
    with conn_a.cursor() as cur:
        cur.execute("SELECT pg_advisory_unlock(%s)", (_MIGRATION_ADVISORY_LOCK,))

    # B can now acquire.
    assert _try_lock(conn_b) is True, "B could not acquire after A released — lock leaked"
    with conn_b.cursor() as cur:
        cur.execute("SELECT pg_advisory_unlock(%s)", (_MIGRATION_ADVISORY_LOCK,))


# ──────────────── 2. apply() holds the lock around _apply_all ────────────────

def test_apply_holds_lock_during_ddl_and_releases_after(pg_factory, monkeypatch):
    """Spy on ``_apply_all``: from INSIDE it, a SECOND independent connection must
    fail to take the advisory lock (proves apply() holds it during DDL). After
    apply() returns, that second connection CAN take it (proves release).

    We substitute a trivial idempotent DDL for the real ``_apply_all`` body: the
    real chain assumes the full production bootstrap (e.g. a ``workflows`` table
    created outside this module) and is not self-contained on a bare DB. What we
    are guarding is solely that ``apply()`` WRAPS the ``_apply_all`` call in the
    advisory lock and releases it afterwards — independent of what the body does.
    Test 1 already proves the key itself is exclusive against real DDL locks."""
    from services.runtime import migrations as mig

    probe_conn = pg_factory(autocommit=True)
    observed: dict[str, bool] = {}

    def _spy_apply_all(conn):
        # While apply() is mid-flight, the lock must be held → a second session
        # cannot acquire it.
        observed["locked_during_ddl"] = (_try_lock(probe_conn) is False)
        if observed["locked_during_ddl"] is False:
            # If we somehow acquired it, release so we don't wedge anything.
            with probe_conn.cursor() as cur:
                cur.execute("SELECT pg_advisory_unlock(%s)", (_MIGRATION_ADVISORY_LOCK,))
        # Do a real, idempotent DDL statement so apply()'s commit path is
        # genuinely exercised against the held lock.
        with conn.cursor() as cur:
            cur.execute("CREATE TABLE IF NOT EXISTS _advlock_probe (id INT PRIMARY KEY)")
        conn.commit()

    monkeypatch.setattr(mig, "_apply_all", _spy_apply_all)
    # ``apply()`` also asserts the required schema after ``_apply_all`` (2026-07-27: a
    # swallowed DDL failure must not pass as a green migration). This test deliberately
    # substitutes a trivial body, so the real objects were never created and that guard
    # would fire on an unrelated reason. Stub it too: what is under test here is purely
    # that the advisory lock WRAPS the work, and the guard has its own dedicated tests in
    # ``test_session_policy_regression_fixes.py``.
    monkeypatch.setattr(mig, "assert_required_schema", lambda conn: None)

    apply_conn = pg_factory()
    mig.apply(apply_conn)

    assert observed.get("locked_during_ddl") is True, \
        "advisory lock was NOT held while _apply_all ran — apply() does not serialize DDL"

    # After apply() returns the lock is released → the probe can take it now.
    assert _try_lock(probe_conn) is True, \
        "advisory lock was NOT released after apply() returned — would wedge later boots"
    with probe_conn.cursor() as cur:
        cur.execute("SELECT pg_advisory_unlock(%s)", (_MIGRATION_ADVISORY_LOCK,))


# ───────── 3. a FAILED apply() must not leave the lock on its session (#2625) ─────────

def test_failed_apply_releases_the_lock_for_other_sessions(pg_factory, monkeypatch):
    """``_apply_all`` fails mid-DDL (aborted transaction, like a DDL ``lock_timeout``).
    The session lock survives ``rollback()`` and a pool return, so ``apply()`` itself must
    free it: afterwards a SECOND session CAN take the key, even though the failing
    connection is still open and was only rolled back (what a pool does on return)."""
    from services.runtime import migrations as mig

    def _failing_apply_all(conn):
        with conn.cursor() as cur:
            cur.execute("SELECT 1/0")   # aborts the transaction

    monkeypatch.setattr(mig, "_apply_all", _failing_apply_all)
    monkeypatch.setattr(mig, "assert_required_schema", lambda conn: None)

    failing = pg_factory()
    probe = pg_factory(autocommit=True)
    with pytest.raises(psycopg.errors.DivisionByZero):
        mig.apply(failing)
    failing.rollback()                  # the pool's own return path
    assert _try_lock(probe) is True, \
        "failed apply() left the session advisory lock held — the #2625 deploy-eks leak"
    with probe.cursor() as cur:
        cur.execute("SELECT pg_advisory_unlock(%s)", (_MIGRATION_ADVISORY_LOCK,))
