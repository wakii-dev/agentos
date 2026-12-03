"""Issue #2230: every boot step logs its start and its end with a duration, so the
next stalled boot names the step it is waiting in (the last ``phase=start`` line with
no ``phase=done``), and a busy migration advisory lock is never a silent wait.

No live database: the Store factory, the connection and ``time.sleep`` are doubles.
"""
from __future__ import annotations

import logging

import pytest

from services.runtime import migrations
from services.runtime.store_boot import boot_step, boot_step_begin, boot_step_end, store_with_retry


def _messages(caplog, logger: str) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == logger]


def test_boot_step_logs_start_and_done_with_duration(caplog):
    caplog.set_level(logging.INFO, logger="agentos.store_boot")
    with boot_step("demo.step"):
        pass
    msgs = _messages(caplog, "agentos.store_boot")
    assert msgs[0] == "boot_step=demo.step phase=start"
    assert msgs[1].startswith("boot_step=demo.step phase=done duration_s=")


def test_boot_step_logs_failure_and_reraises(caplog):
    caplog.set_level(logging.INFO, logger="agentos.store_boot")
    with pytest.raises(RuntimeError, match="boom"):
        with boot_step("demo.fail"):
            raise RuntimeError("boom")
    failed = [r for r in caplog.records if "phase=failed" in r.getMessage()]
    assert len(failed) == 1 and failed[0].levelno == logging.ERROR
    assert "boot_step=demo.fail" in failed[0].getMessage()
    assert "error=RuntimeError: boom" in failed[0].getMessage()


def test_boot_step_begin_end_pair_and_decorator_form(caplog):
    caplog.set_level(logging.INFO, logger="agentos.store_boot")
    started = boot_step_begin("demo.pair")
    assert boot_step_end("demo.pair", started) >= 0.0

    @boot_step("demo.decorated")
    def _work() -> int:
        return 7

    assert _work() == 7 and _work() == 7  # the decorator is reusable across calls
    msgs = _messages(caplog, "agentos.store_boot")
    assert sum(m.startswith("boot_step=demo.decorated phase=done") for m in msgs) == 2
    assert "boot_step=demo.pair phase=start" in msgs


def test_store_with_retry_is_a_timed_boot_step(caplog):
    caplog.set_level(logging.INFO, logger="agentos.store_boot")
    store_with_retry("postgresql://x:y@db:5432/z", store_factory=lambda dsn: object(),
                     sleep=lambda _s: None)
    msgs = _messages(caplog, "agentos.store_boot")
    assert "boot_step=store.connect_migrate phase=start" in msgs
    assert any(m.startswith("boot_step=store.connect_migrate phase=done") for m in msgs)


def test_bootstrap_store_failure_is_logged_as_its_boot_step(caplog, monkeypatch):
    from services.api import _app_bootstrap
    from services.runtime import migrations_phase4b

    def _broken(_store):
        raise RuntimeError("phase4b broke")

    monkeypatch.setattr(migrations_phase4b, "ensure_phase4b", _broken)
    caplog.set_level(logging.INFO, logger="agentos.store_boot")
    with pytest.raises(RuntimeError, match="phase4b broke"):
        _app_bootstrap.bootstrap_store(object())
    msgs = _messages(caplog, "agentos.store_boot")
    assert "boot_step=bootstrap_store phase=start" in msgs
    assert any(m.startswith("boot_step=bootstrap_store phase=failed") for m in msgs)
    assert hasattr(_app_bootstrap.seed_registries, "__wrapped__")  # timed the same way


class _Cursor:
    def __init__(self, conn):
        self.conn = conn
        self._rows: list = []

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params=None):
        self.conn.sql.append(sql)
        if "pg_try_advisory_lock" in sql:
            self._rows = [{"acquired": self.conn.free_after <= 0}]
            self.conn.free_after -= 1
        elif sql == migrations._ADVISORY_HOLDERS_SQL:
            assert params == (migrations._MIGRATION_ADVISORY_LOCK,)
            self._rows = [{"pid": 4242, "application_name": "agentos-runtime",
                           "addr": "10.0.0.9", "state": "idle"}]
        elif "pg_advisory_unlock" in sql:  # apply() checks the unlock result (#2625)
            self._rows = [{"released": True}]
        else:
            self._rows = []
        return self

    def fetchone(self):
        return self._rows[0]

    def fetchall(self):
        return list(self._rows)


class _Conn:
    def __init__(self, free_after: int):
        self.free_after = free_after
        self.sql: list[str] = []

    def cursor(self):
        return _Cursor(self)

    def commit(self):
        pass

    def rollback(self):
        pass

    def close(self):
        pass


@pytest.fixture
def _no_ddl(monkeypatch):
    monkeypatch.setattr(migrations, "_apply_all", lambda conn: None)
    monkeypatch.setattr(migrations, "assert_required_schema", lambda conn: None)
    monkeypatch.setattr("time.sleep", lambda _s: None)


def test_busy_migration_lock_logs_its_holder_once(caplog, _no_ddl):
    caplog.set_level(logging.WARNING, logger="services.runtime.migrations")
    conn = _Conn(free_after=3)  # busy for 3 polls, then acquired
    migrations.apply(conn, lock_wait_seconds=60)
    busy = [r.getMessage() for r in caplog.records if "advisory lock" in r.getMessage()]
    assert len(busy) == 1, busy
    assert "0x41474f50 busy" in busy[0] and "4242" in busy[0] and "agentos-runtime" in busy[0]
    assert conn.sql.count(migrations._ADVISORY_HOLDERS_SQL) == 1


def test_free_migration_lock_logs_nothing(caplog, _no_ddl):
    caplog.set_level(logging.WARNING, logger="services.runtime.migrations")
    conn = _Conn(free_after=0)
    migrations.apply(conn, lock_wait_seconds=60)
    assert not [r for r in caplog.records if "advisory lock" in r.getMessage()]
    assert migrations._ADVISORY_HOLDERS_SQL not in conn.sql
