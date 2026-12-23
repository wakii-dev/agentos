"""Tests for the once-per-process-per-DSN schema-apply guard.

``PgStore.__init__`` used to call ``migrations.apply(conn)`` on EVERY construction,
and ``Store()`` is built per-request / per-call in ~11 places (``ai/audit.py``
builds one per LLM invocation) — so the full idempotent DDL sweep could run inside
a request and take ``AccessExclusiveLock`` on tables a live query was reading
(observed: a 60 s lock stall on a KB chat turn).

``services/runtime/migrations/_apply_guard.py`` makes that apply run at most once
per process per DSN. Covered here:

  * second construction for the SAME DSN skips the apply — and opens NO connection;
  * a DIFFERENT DSN still migrates (this is what keeps the per-test PG clone
    harness working, since each clone has its own DSN);
  * a FAILED apply is NOT cached — the next construction retries;
  * ``reset_applied_cache()`` forgets everything (the test seam);
  * concurrent first constructions of one DSN produce exactly ONE apply;
  * end-to-end through the real ``Store(dsn)`` on live Postgres.
"""
from __future__ import annotations

import threading
from contextlib import contextmanager

import pytest

from services.runtime import migrations
from services.runtime.migrations import _apply_guard

DSN_A = "postgresql://u:p@localhost:5432/db_a"
DSN_B = "postgresql://u:p@localhost:5432/db_b"


@pytest.fixture(autouse=True)
def _clean_cache():
    _apply_guard.reset_applied_cache()
    yield
    _apply_guard.reset_applied_cache()


class _Spy:
    """Stand-in for ``migrations.apply`` recording each call (and optionally raising)."""

    def __init__(self, exc: BaseException | None = None) -> None:
        self.calls: list[object] = []
        self.exc = exc

    def __call__(self, conn, *, lock_wait_seconds: int = 120) -> None:
        self.calls.append(conn)
        if self.exc is not None:
            raise self.exc


class _ConnFactory:
    """Counts how many times a connection was actually OPENED."""

    def __init__(self) -> None:
        self.opens = 0

    @contextmanager
    def __call__(self):
        self.opens += 1
        yield object()


# ── guard semantics (no DB) ──────────────────────────────────────────────────

class TestEnsureSchemaGuard:
    def test_second_call_same_dsn_skips_apply(self, monkeypatch):
        spy = _Spy()
        monkeypatch.setattr(migrations, "apply", spy)
        factory = _ConnFactory()

        assert _apply_guard.ensure_schema(DSN_A, factory) is True
        assert _apply_guard.ensure_schema(DSN_A, factory) is False

        assert len(spy.calls) == 1

    def test_second_call_opens_no_connection(self, monkeypatch):
        """The whole point: the skipped path must not even acquire a connection,
        so a per-request ``Store()`` costs a set lookup."""
        monkeypatch.setattr(migrations, "apply", _Spy())
        factory = _ConnFactory()

        _apply_guard.ensure_schema(DSN_A, factory)
        _apply_guard.ensure_schema(DSN_A, factory)
        _apply_guard.ensure_schema(DSN_A, factory)

        assert factory.opens == 1

    def test_different_dsn_applies_again(self, monkeypatch):
        """Keeps the PG harness working: each per-test clone is its own DSN."""
        spy = _Spy()
        monkeypatch.setattr(migrations, "apply", spy)
        factory = _ConnFactory()

        _apply_guard.ensure_schema(DSN_A, factory)
        _apply_guard.ensure_schema(DSN_B, factory)
        _apply_guard.ensure_schema(DSN_A, factory)
        _apply_guard.ensure_schema(DSN_B, factory)

        assert len(spy.calls) == 2
        assert factory.opens == 2

    def test_failure_is_not_cached(self, monkeypatch):
        """A raised apply must propagate AND leave the DSN unmarked, so the next
        construction retries instead of trusting a half-migrated schema."""
        boom = _Spy(exc=RuntimeError("DDL blew up"))
        monkeypatch.setattr(migrations, "apply", boom)
        factory = _ConnFactory()

        with pytest.raises(RuntimeError, match="DDL blew up"):
            _apply_guard.ensure_schema(DSN_A, factory)
        assert _apply_guard.schema_applied(DSN_A) is False

        with pytest.raises(RuntimeError, match="DDL blew up"):
            _apply_guard.ensure_schema(DSN_A, factory)
        assert len(boom.calls) == 2

        # …and once it finally succeeds it IS cached.
        ok = _Spy()
        monkeypatch.setattr(migrations, "apply", ok)
        assert _apply_guard.ensure_schema(DSN_A, factory) is True
        assert _apply_guard.ensure_schema(DSN_A, factory) is False
        assert len(ok.calls) == 1

    def test_schema_applied_and_reset(self, monkeypatch):
        monkeypatch.setattr(migrations, "apply", _Spy())
        factory = _ConnFactory()

        assert _apply_guard.schema_applied(DSN_A) is False
        _apply_guard.ensure_schema(DSN_A, factory)
        assert _apply_guard.schema_applied(DSN_A) is True

        _apply_guard.reset_applied_cache()
        assert _apply_guard.schema_applied(DSN_A) is False
        assert _apply_guard.ensure_schema(DSN_A, factory) is True

    def test_lock_wait_seconds_is_forwarded(self, monkeypatch):
        seen: list[int] = []
        monkeypatch.setattr(
            migrations, "apply",
            lambda conn, *, lock_wait_seconds=120: seen.append(lock_wait_seconds),
        )
        _apply_guard.ensure_schema(DSN_A, _ConnFactory(), lock_wait_seconds=7)
        assert seen == [7]

    def test_concurrent_first_constructions_apply_once(self, monkeypatch):
        """Two threads racing the FIRST construction must produce exactly one
        apply (double-checked under the per-DSN lock), not two concurrent DDL
        sweeps deadlocking each other."""
        started = threading.Event()
        spy_calls: list[object] = []

        def slow_apply(conn, *, lock_wait_seconds: int = 120) -> None:
            spy_calls.append(conn)
            started.set()
            threading.Event().wait(0.2)  # hold the lock long enough to race

        monkeypatch.setattr(migrations, "apply", slow_apply)
        factory = _ConnFactory()
        errors: list[BaseException] = []

        def worker() -> None:
            try:
                _apply_guard.ensure_schema(DSN_A, factory)
            except BaseException as exc:  # noqa: BLE001 — surfaced via assert below
                errors.append(exc)

        threads = [threading.Thread(target=worker) for _ in range(4)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=10)

        assert not errors
        assert len(spy_calls) == 1
        assert factory.opens == 1


class TestApplyOnceWithOpenConnection:
    def test_guards_an_already_open_connection(self, monkeypatch):
        spy = _Spy()
        monkeypatch.setattr(migrations, "apply", spy)
        conn = object()

        assert migrations.apply_once(conn, DSN_A) is True
        assert migrations.apply_once(conn, DSN_A) is False
        assert spy.calls == [conn]

    def test_shares_the_cache_with_ensure_schema(self, monkeypatch):
        spy = _Spy()
        monkeypatch.setattr(migrations, "apply", spy)

        migrations.apply_once(object(), DSN_A)
        assert _apply_guard.ensure_schema(DSN_A, _ConnFactory()) is False
        assert len(spy.calls) == 1


class TestPackageSurface:
    def test_guard_is_exported_from_migrations(self):
        """``store.py`` imports ``ensure_schema`` from the package, not the private
        module — keep that surface stable."""
        for name in ("apply_once", "ensure_schema", "reset_applied_cache", "schema_applied"):
            assert callable(getattr(migrations, name)), name

    def test_apply_itself_is_unguarded(self, monkeypatch):
        """``migrate.py`` and the test harness deliberately call ``apply`` TWICE per
        DSN (a fresh DB cannot migrate in one pass). The guard must NOT have been
        pushed into ``apply``, or that required second pass becomes a silent no-op."""
        import inspect

        src = inspect.getsource(migrations.apply)
        assert "schema_applied" not in src
        assert "_applied" not in src


# ── end-to-end on live Postgres ──────────────────────────────────────────────

class TestStoreConstructionLive:
    def test_store_twice_runs_apply_once(self, pg_store, monkeypatch):
        """The actual regression: two ``Store(dsn)`` constructions → ONE apply.

        Runs against the cloned, already-migrated per-test DB, so stubbing the
        apply changes no schema — we are measuring the call count through the real
        ``PgStore.__init__`` path."""
        from services.runtime.store import Store

        spy = _Spy()
        monkeypatch.setattr(migrations, "apply", spy)
        _apply_guard.reset_applied_cache()

        first = Store(pg_store.dsn)
        second = Store(pg_store.dsn)

        assert first.dsn == second.dsn == pg_store.dsn
        assert len(spy.calls) == 1

    def test_store_still_usable_after_skipped_apply(self, pg_store):
        """A Store whose apply was skipped is fully functional (the schema is
        already there) — the guard must not leave it half-initialised."""
        from services.runtime.store import Store

        Store(pg_store.dsn)
        store = Store(pg_store.dsn)
        with store._conn() as c:
            with c.cursor() as cur:
                cur.execute("SELECT count(*) AS n FROM runs")
                assert cur.fetchone()["n"] >= 0
