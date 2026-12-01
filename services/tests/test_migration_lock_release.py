"""#2625 — ``migrations.apply`` never hands its connection back still holding the lock.

A failed DDL aborts the transaction; the old ``finally`` ran ``pg_advisory_unlock`` on the
aborted transaction, it raised, ``except: pass`` swallowed it, and the SESSION lock stayed on
an idle pooled backend (every later ``migrate-db`` init container then polled 120s and crashed).
No PG here: ``FakePgConn`` models the three semantics that matter. After an error every
statement raises until ``rollback()``; a session lock survives ``rollback()``; ``close()``
drops it. Writes are pending until ``commit()`` and discarded by ``rollback()``/``close()``
(``durable`` is what survives), so a test can tell a successful apply's commit from a rollback.
The real-Postgres twin is ``test_migration_advisory_lock.py`` (needs
``AGENTOPS_TEST_PG_URL``).
"""
from __future__ import annotations

import logging

import pytest

from services.runtime import migrations as mig
from services.runtime.migrations._advisory_lock import release_session_lock

KEY = mig._MIGRATION_ADVISORY_LOCK


class InFailedTxn(Exception):
    """psycopg ``InFailedSqlTransaction``: current transaction is aborted."""


class FakePgConn:
    def __init__(self, *, unlock="ok", dict_rows=False, rollback_raises=False):
        self.locks: set[int] = set()
        self.closed = False
        self.aborted = False
        self.unlock_mode = unlock          # ok | false | raises
        self.dict_rows = dict_rows
        self.rollback_raises = rollback_raises
        self.sql: list[str] = []
        self.events: list[str] = []        # statements + commit/rollback, in call order
        self.pending: list[str] = []       # written, not yet committed
        self.durable: list[str] = []       # committed: survives the connection

    def write(self, stmt: str) -> None:    # an uncommitted DML, like _apply_all's UPDATEs
        assert not self.aborted and not self.closed
        self.pending.append(stmt)

    def abort(self) -> None:               # what a failed DDL does to the session
        self.aborted = True

    def cursor(self):
        return _Cursor(self)

    def commit(self) -> None:
        self.events.append("commit")
        self.aborted = False
        self.durable += self.pending
        self.pending.clear()

    def rollback(self) -> None:
        self.events.append("rollback")
        if self.rollback_raises:
            raise OSError("connection reset")
        self.aborted = False               # NB: locks are SESSION state, untouched
        self.pending.clear()

    def close(self) -> None:
        self.closed = True
        self.pending.clear()
        self.locks.clear()                 # closing the session drops its locks


class _Cursor:
    def __init__(self, conn: FakePgConn):
        self.c, self.row = conn, None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=()):
        c = self.c
        assert not c.closed, "statement on a closed connection"
        c.sql.append(sql.split("(")[0].strip())
        c.events.append(c.sql[-1])
        if c.aborted:
            raise InFailedTxn("current transaction is aborted")
        if "pg_try_advisory_lock" in sql:
            c.locks.add(params[0])
            val = True
        elif "pg_advisory_unlock" in sql:
            if c.unlock_mode == "raises":
                raise OSError("server closed the connection")
            val = c.unlock_mode == "ok" and params[0] in c.locks
            if val:
                c.locks.discard(params[0])
        else:
            val = None
        self.row = {"acquired" if "try" in sql else "released": val} if c.dict_rows else (val,)

    def fetchone(self):
        return self.row


def _stub(monkeypatch, *, fail: bool, write: str | None = None):
    def apply_all(conn):
        if write:
            conn.write(write)
        if fail:
            conn.abort()
            raise RuntimeError("DDL lock_timeout")
    monkeypatch.setattr(mig, "_apply_all", apply_all)
    monkeypatch.setattr(mig, "assert_required_schema", lambda conn: None)


@pytest.mark.parametrize("dict_rows", [False, True])
def test_failed_apply_all_does_not_leave_the_lock_on_the_session(monkeypatch, dict_rows):
    conn = FakePgConn(dict_rows=dict_rows)
    _stub(monkeypatch, fail=True)
    with pytest.raises(RuntimeError, match="DDL lock_timeout"):   # original error propagates
        mig.apply(conn)
    assert not conn.locks, "session lock survived a failed apply(): the #2625 leak"
    assert not conn.closed, "rollback + unlock suffice; closing a healthy connection is waste"


def test_failed_schema_assert_does_not_leave_the_lock(monkeypatch):
    conn = FakePgConn()
    monkeypatch.setattr(mig, "_apply_all", lambda c: None)

    def boom(c):
        c.abort()
        raise RuntimeError("missing table")
    monkeypatch.setattr(mig, "assert_required_schema", boom)
    with pytest.raises(RuntimeError, match="missing table"):
        mig.apply(conn)
    assert not conn.locks


@pytest.mark.parametrize("mode", ["false", "raises"])
def test_unreleasable_lock_closes_the_connection_and_logs_error(monkeypatch, caplog, mode):
    conn = FakePgConn(unlock=mode)
    _stub(monkeypatch, fail=False)
    with caplog.at_level(logging.ERROR):
        mig.apply(conn)
    assert conn.closed and not conn.locks
    errors = [r for r in caplog.records if r.levelno == logging.ERROR]
    assert errors and f"{KEY:#x}" in errors[0].getMessage(), "ERROR must name the lock key"


def test_unreleasable_lock_after_failure_still_raises_the_original_error(monkeypatch):
    conn = FakePgConn(unlock="raises")
    _stub(monkeypatch, fail=True)
    with pytest.raises(RuntimeError, match="DDL lock_timeout"):
        mig.apply(conn)
    assert conn.closed


def test_broken_connection_never_raises_out_of_the_release():
    conn = FakePgConn(unlock="raises", rollback_raises=True)
    release_session_lock(conn, KEY)        # must not raise
    assert conn.closed


def test_successful_apply_runs_the_old_sql_sequence_without_rollback(monkeypatch, caplog):
    conn = FakePgConn()
    _stub(monkeypatch, fail=False)
    with caplog.at_level(logging.WARNING):
        mig.apply(conn)
    assert not conn.locks and not conn.closed
    assert conn.events == ["SELECT pg_try_advisory_lock", "commit", "SET lock_timeout = '60s'",
                           "commit", "SELECT pg_advisory_unlock", "commit"]
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]


def test_successful_apply_makes_the_pending_writes_durable(monkeypatch):
    """``_apply_all`` leaves writes uncommitted; the release's ``commit()`` is their commit."""
    conn = FakePgConn()
    _stub(monkeypatch, fail=False, write="UPDATE workers SET persona_name = ...")
    mig.apply(conn)
    assert conn.durable == ["UPDATE workers SET persona_name = ..."], \
        "a successful apply lost the pending work of _apply_all (rollback on the happy path)"
    assert not conn.pending and not conn.locks


def test_failed_apply_keeps_nothing_pending_and_still_releases_the_lock(monkeypatch):
    conn = FakePgConn()
    _stub(monkeypatch, fail=True, write="UPDATE workers SET persona_name = ...")
    with pytest.raises(RuntimeError, match="DDL lock_timeout"):
        mig.apply(conn)
    assert not conn.pending and not conn.durable, "a failed apply must persist nothing"
    assert not conn.locks and not conn.closed
    assert "rollback" in conn.events
