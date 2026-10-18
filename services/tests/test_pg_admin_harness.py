"""TD-0511 regression guards for the PG harness admin/clone lifecycle.

Each test here is RED if the corresponding part of the fix is reverted. They are
pure unit tests over a fake psycopg connection — no live PostgreSQL, no clone — so
they cost nothing and cannot themselves contribute to the connection churn they
exist to prevent.

Context: the autouse per-test isolation fixture used to open FOUR short-lived admin
connections per test (template check, CREATE DATABASE, pg_terminate_backend,
DROP DATABASE). Measured at 4.01 admin connections/test, ~45k TCP handshakes over a
full run, which collapses the macOS Docker Desktop published-port proxy and yields
~1.9k ``OperationalError: … server closed the connection unexpectedly`` at
connection-establishment time.
"""
from __future__ import annotations

import pytest

from services.tests import _pg_admin

DSN = "postgresql://u:p@127.0.0.1:5434/postgres"


class _FakeCursor:
    def __init__(self, rows):
        self._rows = rows

    def fetchone(self):
        return self._rows[0] if self._rows else None

    def fetchall(self):
        return list(self._rows)


class _FakeConn:
    """Minimal psycopg-connection stand-in recording every statement."""

    def __init__(self, log, rows_for=None, raise_on=None):
        self.closed = False
        self._log = log
        self._rows_for = rows_for or {}
        self._raise_on = raise_on or {}

    def execute(self, sql, params=None):
        self._log.append((sql, params))
        exc = self._raise_on.pop(sql, None) if self._raise_on else None
        if exc is not None:
            raise exc
        for needle, rows in self._rows_for.items():
            if needle in sql:
                return _FakeCursor(rows)
        return _FakeCursor([])

    def close(self):
        self.closed = True


@pytest.fixture(autouse=True)
def _isolate_pg_admin_module_state():
    """Snapshot/restore the module globals so these tests never disturb the live
    harness connection that the autouse clone fixture depends on."""
    conns = dict(_pg_admin._CONN)
    ready = set(_pg_admin._TEMPLATE_READY)
    failures = list(_pg_admin.DROP_FAILURES)
    _pg_admin._CONN.clear()
    _pg_admin._TEMPLATE_READY.clear()
    _pg_admin.DROP_FAILURES.clear()
    try:
        yield
    finally:
        _pg_admin._CONN.clear()
        _pg_admin._CONN.update(conns)
        _pg_admin._TEMPLATE_READY.clear()
        _pg_admin._TEMPLATE_READY.update(ready)
        _pg_admin.DROP_FAILURES.clear()
        _pg_admin.DROP_FAILURES.extend(failures)


def _patch_connect(monkeypatch, factory):
    """Make ``_pg_admin`` build connections from ``factory``; count the calls."""
    calls = []

    def fake_connect(dsn, autocommit=False):
        calls.append(dsn)
        return factory()

    import psycopg

    monkeypatch.setattr(psycopg, "connect", fake_connect)
    return calls


def test_many_admin_statements_open_exactly_one_connection(monkeypatch):
    """The whole point of TD-0511: admin statements REUSE one connection.

    Reverting to a fresh ``psycopg.connect()`` per statement makes this 20, which
    is what saturated the Docker published-port proxy."""
    log: list = []
    calls = _patch_connect(monkeypatch, lambda: _FakeConn(log))

    for i in range(20):
        _pg_admin.execute(DSN, f'CREATE DATABASE "clone_{i}"')

    assert len(calls) == 1, f"expected 1 admin connection, opened {len(calls)}"
    assert len(log) == 20


def test_execute_reconnects_once_when_the_admin_socket_dies(monkeypatch):
    """A dropped admin socket must self-heal — but only for the harness's own
    connection, and only once."""
    import psycopg

    log: list = []
    first = _FakeConn(log, raise_on={"SELECT 1": psycopg.OperationalError("socket gone")})
    conns = [first, _FakeConn(log)]
    calls = _patch_connect(monkeypatch, lambda: conns.pop(0))

    _pg_admin.execute(DSN, "SELECT 1")

    assert len(calls) == 2, "should have reconnected exactly once"
    assert first.closed, "the broken connection must be closed, not leaked"


def test_execute_never_retries_a_real_sql_error(monkeypatch):
    """A genuine SQL error must surface immediately and run the statement ONCE.

    Retrying it would both mask real failures and double-apply DDL — exactly the
    'retry that hides a test error' this harness must not do.
    """
    log: list = []
    import psycopg

    dup = psycopg.errors.DuplicateDatabase("already exists")
    conn = _FakeConn(log, raise_on={'CREATE DATABASE "dup"': dup})
    calls = _patch_connect(monkeypatch, lambda: conn)

    with pytest.raises(psycopg.errors.DuplicateDatabase):
        _pg_admin.execute(DSN, 'CREATE DATABASE "dup"')

    assert len(calls) == 1
    assert len(log) == 1, "a real SQL error must not be retried"


def test_ensure_template_is_memoised_per_process(monkeypatch):
    """Template readiness is checked ONCE per process, not once per test.

    Before the fix this ran on every single test: one connection plus a
    cluster-wide advisory lock round-trip each time.
    """
    log: list = []
    _patch_connect(monkeypatch, lambda: _FakeConn(log, rows_for={"FROM pg_database": [(1,)]}))
    migrated: list = []

    for _ in range(10):
        _pg_admin.ensure_template(DSN, "tmpl", migrated.append)

    locks = [s for s, _ in log if "pg_advisory_lock" in s]
    assert len(locks) == 1, f"advisory lock taken {len(locks)}× — memoisation lost"


def test_ensure_template_holds_the_lock_across_the_migration(monkeypatch):
    """The lock must span CREATE *and* migrate.

    The old code unlocked right after ``CREATE DATABASE`` and migrated afterwards,
    so a concurrent worker saw 'template exists' and cloned a HALF-MIGRATED
    template — the source of the ``relation "…" does not exist`` cluster.
    """
    log: list = []
    # No existing template → create + migrate path.
    _patch_connect(monkeypatch, lambda: _FakeConn(log, rows_for={"FROM pg_database": []}))
    order: list[str] = []

    def migrate(dsn):
        order.append("migrate")

    def record(sql, _params=None):
        if "pg_advisory_lock" in sql:
            order.append("lock")
        elif "pg_advisory_unlock" in sql:
            order.append("unlock")
        elif sql.startswith("CREATE DATABASE"):
            order.append("create")

    real_execute = _pg_admin.execute

    def spy(dsn, sql, params=None, *, fetch="none"):
        record(sql, params)
        return real_execute(dsn, sql, params, fetch=fetch)

    monkeypatch.setattr(_pg_admin, "execute", spy)
    _pg_admin.ensure_template(DSN, "tmpl", migrate)

    assert order == ["lock", "create", "migrate", "unlock"], order


def test_ensure_template_remigrates_a_half_built_template(monkeypatch):
    """An existing template without ``schema_migrations`` must be re-migrated,
    not silently reused (a run killed mid-migration leaves exactly that)."""
    log: list = []
    _patch_connect(monkeypatch, lambda: _FakeConn(log, rows_for={"FROM pg_database": [(1,)]}))
    monkeypatch.setattr(_pg_admin, "_template_is_migrated", lambda *_a: False)
    migrated: list = []

    _pg_admin.ensure_template(DSN, "tmpl", migrated.append)

    assert migrated, "half-built template was reused without re-migrating"


def test_drop_clone_forces_out_stragglers(monkeypatch):
    """``WITH (FORCE)`` is what stops clone databases leaking.

    Without it a background thread still holding the clone makes ``DROP`` fail;
    the old code swallowed that, which is how 82 stale ``agentos_flip_*`` DBs
    accumulated.
    """
    log: list = []
    _patch_connect(monkeypatch, lambda: _FakeConn(log))

    _pg_admin.drop_clone(DSN, "agentos_flip_gw0_deadbeef")

    assert len(log) == 1, "drop should be a single statement, not terminate+drop"
    sql = log[0][0]
    assert "WITH (FORCE)" in sql, sql
    assert "DROP DATABASE IF EXISTS" in sql, sql


def test_drop_failure_is_recorded_not_swallowed(monkeypatch):
    """A failed drop must leave evidence, and must not fail the test that hit it."""
    log: list = []
    conn = _FakeConn(log, raise_on={
        'DROP DATABASE IF EXISTS "stuck" WITH (FORCE)': RuntimeError("in use"),
    })
    _patch_connect(monkeypatch, lambda: conn)

    _pg_admin.drop_clone(DSN, "stuck")  # must not raise

    assert any("stuck" in f for f in _pg_admin.DROP_FAILURES), _pg_admin.DROP_FAILURES


def test_sweep_honours_keep_and_only_drops_matched_names(monkeypatch):
    """The session-end sweep must never drop a DB another worker is using."""
    log: list = []
    rows = [("agentos_flip_gw0_aaa",), ("agentos_flip_gw0_bbb",), ("agentos_flip_gw0",)]
    _patch_connect(monkeypatch, lambda: _FakeConn(log, rows_for={"FROM pg_database": rows}))

    dropped = _pg_admin.sweep(
        DSN, ["agentos_flip_gw0\\_%"], keep={"agentos_flip_gw0"},
    )

    assert sorted(dropped) == ["agentos_flip_gw0_aaa", "agentos_flip_gw0_bbb"]
    assert "agentos_flip_gw0" not in dropped


def test_clone_names_carry_this_sessions_run_id(monkeypatch):
    """Two concurrent pytest sessions both have a ``gw0``: a worker-only tag let one
    session's end-of-run sweep drop the other's live clones (T-2, 2026-10-18). Red when
    the run id is dropped from the tag."""
    from services.tests import conftest

    monkeypatch.setenv("PYTEST_XDIST_WORKER", "gw0")
    monkeypatch.setenv("PYTEST_XDIST_TESTRUNUID", "aaaaaaaa1111")
    first = conftest._pg_worker_tag()
    monkeypatch.setenv("PYTEST_XDIST_TESTRUNUID", "bbbbbbbb2222")
    second = conftest._pg_worker_tag()
    assert first.startswith("gw0_") and second.startswith("gw0_")
    assert first != second
