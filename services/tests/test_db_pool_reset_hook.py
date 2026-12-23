"""#2625 — the pool's return hook leaves no session state behind.

A session advisory lock survives ``rollback()``, so a connection returned to the pool while
holding one keeps it for as long as the backend lives. ``_reset_role`` (psycopg_pool ``reset=``)
is the single point every pooled connection passes on return.
"""
from __future__ import annotations

from services.runtime import db_pool


class _Cur:
    def __init__(self, log, fail_on=None):
        self.log, self.fail_on = log, fail_on

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=()):
        if self.fail_on and self.fail_on in sql:
            raise RuntimeError("connection broken")
        self.log.append(sql)


class _Conn:
    def __init__(self, fail_on=None):
        self.log: list[str] = []
        self.fail_on = fail_on

    def cursor(self):
        return _Cur(self.log, self.fail_on)

    def commit(self):
        self.log.append("COMMIT")


def test_return_hook_resets_role_and_drops_session_advisory_locks():
    conn = _Conn()
    db_pool._reset_role(conn)
    assert conn.log == ["RESET ROLE", "SELECT pg_advisory_unlock_all()", "COMMIT"]


def test_return_hook_swallows_a_broken_connection():
    for fail_on in ("RESET ROLE", "pg_advisory_unlock_all"):
        conn = _Conn(fail_on=fail_on)
        db_pool._reset_role(conn)          # must not raise: the pool discards a broken conn
        assert "COMMIT" not in conn.log
