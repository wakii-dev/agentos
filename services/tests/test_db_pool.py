"""Tests for the Phase-2b psycopg connection pool + bulletproof fallback.

Two tiers:

  * **Unit / routing tests** (always run): verify the fail-safe path selection of
    ``pooled_connection`` and the caching of ``get_pool`` WITHOUT needing a live
    Postgres. They monkeypatch the pool / direct-connect seams and assert which path
    is taken, and that the commit-on-clean-exit contract is honoured on both paths.

  * **Live Postgres tests** (gated on ``AGENTOS_TEST_DB_URL``): the load-bearing
    commit-persistence checks — an INSERT through a pooled connection MUST be visible
    from a fresh connection (commit-on-exit preserved), and the same through the
    forced-fallback direct-connect path. These are skipped when no test DB is set.
"""
from __future__ import annotations

import os
from contextlib import contextmanager

import pytest

from services.runtime import db_pool


@pytest.fixture(autouse=True)
def _reset_pool_state():
    """Each test starts with a clean module pool cache + warn flag."""
    db_pool.close_all_pools()
    db_pool._pools.clear()
    db_pool._warned_unavailable = False
    yield
    db_pool.close_all_pools()
    db_pool._pools.clear()
    db_pool._warned_unavailable = False


# ── Routing / fail-safe unit tests (no live DB needed) ───────────────────────

class TestPooledConnectionRouting:
    def test_sqlite_dsn_never_engages_pool(self, monkeypatch):
        """A non-postgres DSN must NEVER be routed through the psycopg pool — it
        goes straight to the direct-connect path (which TestStore never reaches,
        but defense-in-depth)."""
        calls = {"direct": 0, "pool": 0}

        @contextmanager
        def fake_direct(dsn):
            calls["direct"] += 1
            yield ("direct-conn", dsn)

        monkeypatch.setattr(db_pool, "_direct_connection", fake_direct)
        monkeypatch.setattr(db_pool, "get_pool", lambda dsn: calls.__setitem__("pool", calls["pool"] + 1))

        with db_pool.pooled_connection("sqlite:///tmp/x.sqlite") as con:
            assert con == ("direct-conn", "sqlite:///tmp/x.sqlite")
        assert calls["direct"] == 1
        assert calls["pool"] == 0  # get_pool never even called for sqlite

    def test_disabled_flag_forces_direct_connect(self, monkeypatch):
        """DB_POOL_ENABLED=False → always direct connect, pool never consulted."""
        monkeypatch.setenv("AGENTOS_DB_POOL_ENABLED", "false")
        calls = {"direct": 0, "pool": 0}

        @contextmanager
        def fake_direct(dsn):
            calls["direct"] += 1
            yield "direct-conn"

        def boom_get_pool(dsn):
            calls["pool"] += 1
            raise AssertionError("get_pool must not be called when pooling disabled")

        monkeypatch.setattr(db_pool, "_direct_connection", fake_direct)
        monkeypatch.setattr(db_pool, "get_pool", boom_get_pool)

        with db_pool.pooled_connection("postgresql://u:p@h:5432/db") as con:
            assert con == "direct-conn"
        assert calls["direct"] == 1
        assert calls["pool"] == 0

    def test_pool_unavailable_falls_back_to_direct(self, monkeypatch):
        """get_pool returns None (pool unavailable) → direct connect."""
        monkeypatch.setenv("AGENTOS_DB_POOL_ENABLED", "true")
        calls = {"direct": 0}

        @contextmanager
        def fake_direct(dsn):
            calls["direct"] += 1
            yield "direct-conn"

        monkeypatch.setattr(db_pool, "_direct_connection", fake_direct)
        monkeypatch.setattr(db_pool, "get_pool", lambda dsn: None)

        with db_pool.pooled_connection("postgresql://u:p@h:5432/db") as con:
            assert con == "direct-conn"
        assert calls["direct"] == 1

    def test_psycopg_pool_import_failure_returns_none(self, monkeypatch):
        """Simulate psycopg_pool not installed → get_pool returns None (caller falls
        back). Also asserts the failure is cached so it is not retried."""
        import builtins

        real_import = builtins.__import__

        def fake_import(name, *args, **kwargs):
            if name == "psycopg_pool":
                raise ImportError("simulated: psycopg_pool not installed")
            return real_import(name, *args, **kwargs)

        monkeypatch.setattr(builtins, "__import__", fake_import)

        dsn = "postgresql://u:p@h:5432/db"
        assert db_pool.get_pool(dsn) is None
        # cached as the None sentinel → second call does not re-attempt the import
        assert dsn in db_pool._pools
        assert db_pool._pools[dsn] is None
        assert db_pool.get_pool(dsn) is None

    def test_pool_acquire_error_falls_back(self, monkeypatch):
        """If acquiring from the pool raises a pool/psycopg error, fall back to a
        direct connect rather than propagating — DB access must never break.

        Uses an exception type that is always in ``_pool_acquire_errors()`` so the
        test does not require ``psycopg_pool`` to be installed locally."""
        monkeypatch.setenv("AGENTOS_DB_POOL_ENABLED", "true")
        acquire_err = db_pool._pool_acquire_errors()[0]

        class FakePool:
            def connection(self):
                raise acquire_err("simulated acquire timeout")

        calls = {"direct": 0}

        @contextmanager
        def fake_direct(dsn):
            calls["direct"] += 1
            yield "direct-conn"

        monkeypatch.setattr(db_pool, "get_pool", lambda dsn: FakePool())
        monkeypatch.setattr(db_pool, "_direct_connection", fake_direct)

        with db_pool.pooled_connection("postgresql://u:p@h:5432/db") as con:
            assert con == "direct-conn"
        assert calls["direct"] == 1

    def test_caller_exception_propagates_and_rolls_back_pooled(self, monkeypatch):
        """An error from the caller's body is NOT swallowed: it propagates after the
        pool CM rolls back. (We must never turn a caller error into a silent fallback.)"""
        monkeypatch.setenv("AGENTOS_DB_POOL_ENABLED", "true")
        events = []

        class FakeCM:
            def __enter__(self):
                return "pooled-conn"

            def __exit__(self, exc_type, exc, tb):
                events.append(("exit", exc_type))
                return False  # do not suppress

        class FakePool:
            def connection(self):
                return FakeCM()

        monkeypatch.setattr(db_pool, "get_pool", lambda dsn: FakePool())
        # If we fell back, this would record a direct call — it must NOT.
        @contextmanager
        def fake_direct(dsn):
            events.append(("direct", dsn))
            yield "direct"

        monkeypatch.setattr(db_pool, "_direct_connection", fake_direct)

        with pytest.raises(ValueError, match="boom"):
            with db_pool.pooled_connection("postgresql://u:p@h:5432/db") as con:
                assert con == "pooled-conn"
                raise ValueError("boom")

        assert events == [("exit", ValueError)]  # pool CM saw the error; no fallback

    def test_clean_exit_commits_pooled(self, monkeypatch):
        """On clean exit of the pooled path we issue an explicit commit (idempotent
        belt-and-suspenders so a write is never silently lost) AND return the conn."""
        monkeypatch.setenv("AGENTOS_DB_POOL_ENABLED", "true")
        committed = {"n": 0}
        exited = {"n": 0}

        class FakeConn:
            def commit(self):
                committed["n"] += 1

        class FakeCM:
            def __enter__(self):
                return FakeConn()

            def __exit__(self, *a):
                exited["n"] += 1
                return False

        class FakePool:
            def connection(self):
                return FakeCM()

        monkeypatch.setattr(db_pool, "get_pool", lambda dsn: FakePool())

        with db_pool.pooled_connection("postgresql://u:p@h:5432/db") as con:
            assert isinstance(con, FakeConn)
        assert committed["n"] == 1
        assert exited["n"] == 1

    def test_commit_failure_propagates_pooled(self, monkeypatch):
        """CRITICAL (silent-data-loss guard): if the explicit commit on clean exit
        FAILS, the write did NOT persist — the error MUST propagate to the caller
        (NOT be swallowed and reported as success), and the pool CM must see the
        error so the conn is rolled back + returned cleanly. Mirrors the legacy
        direct path, where a failing ``con.commit()`` propagates."""
        monkeypatch.setenv("AGENTOS_DB_POOL_ENABLED", "true")
        exit_excs = []

        class FakeConn:
            def commit(self):
                raise RuntimeError("commit failed — disk full / serialization error")

        class FakeCM:
            def __enter__(self):
                return FakeConn()

            def __exit__(self, exc_type, exc, tb):
                exit_excs.append(exc_type)
                return False  # do not suppress

        class FakePool:
            def connection(self):
                return FakeCM()

        monkeypatch.setattr(db_pool, "get_pool", lambda dsn: FakePool())
        # A fallback here would be wrong (would mask data loss) — assert it is NOT taken.
        @contextmanager
        def boom_direct(dsn):
            raise AssertionError("must not fall back on a commit failure")
            yield

        monkeypatch.setattr(db_pool, "_direct_connection", boom_direct)

        with pytest.raises(RuntimeError, match="commit failed"):
            with db_pool.pooled_connection("postgresql://u:p@h:5432/db"):
                pass  # clean caller body; the COMMIT is what fails
        # pool CM was handed the commit error so it can roll back + return the conn
        assert exit_excs == [RuntimeError]

    def test_cm_exit_failure_does_not_mask_caller_error(self, monkeypatch):
        """If the pool CM's teardown itself raises while handling a caller error, the
        ORIGINAL caller error must still propagate (secondary teardown error swallowed),
        exactly as the legacy direct path guards ``con.rollback()``."""
        monkeypatch.setenv("AGENTOS_DB_POOL_ENABLED", "true")

        class FakeCM:
            def __enter__(self):
                return "pooled-conn"

            def __exit__(self, exc_type, exc, tb):
                raise RuntimeError("rollback blew up on a dead connection")

        class FakePool:
            def connection(self):
                return FakeCM()

        monkeypatch.setattr(db_pool, "get_pool", lambda dsn: FakePool())

        with pytest.raises(ValueError, match="original caller error"):
            with db_pool.pooled_connection("postgresql://u:p@h:5432/db"):
                raise ValueError("original caller error")


class TestGetPoolCaching:
    def test_get_pool_caches_one_pool_per_dsn(self, monkeypatch):
        """get_pool called twice for the same DSN → builds once, returns the same
        object. Different DSNs get distinct pools."""
        built = []

        def fake_build(dsn):
            obj = object()
            built.append((dsn, obj))
            return obj

        monkeypatch.setattr(db_pool, "_build_pool", fake_build)

        dsn_a = "postgresql://u:p@h:5432/a"
        dsn_b = "postgresql://u:p@h:5432/b"
        p1 = db_pool.get_pool(dsn_a)
        p2 = db_pool.get_pool(dsn_a)
        p3 = db_pool.get_pool(dsn_b)

        assert p1 is p2  # same object — built once
        assert p1 is not p3  # distinct DSN → distinct pool
        assert len(built) == 2  # only two builds total

    def test_get_pool_sqlite_returns_none_without_building(self, monkeypatch):
        monkeypatch.setattr(db_pool, "_build_pool",
                            lambda dsn: pytest.fail("must not build for sqlite"))
        assert db_pool.get_pool("sqlite:///x") is None

    def test_failed_build_cached_as_none(self, monkeypatch):
        """A failed build is cached as the None sentinel so we don't thrash retrying
        a broken DSN on every request."""
        builds = {"n": 0}

        def fake_build(dsn):
            builds["n"] += 1
            return None

        monkeypatch.setattr(db_pool, "_build_pool", fake_build)
        dsn = "postgresql://u:p@h:5432/broken"
        assert db_pool.get_pool(dsn) is None
        assert db_pool.get_pool(dsn) is None
        assert builds["n"] == 1  # built (failed) once, then served the cached None


class TestCloseAllPools:
    def test_close_all_pools_is_safe_and_clears(self, monkeypatch):
        closed = []

        class FakePool:
            def close(self):
                closed.append(True)

        db_pool._pools["postgresql://u:p@h:5432/a"] = FakePool()
        db_pool._pools["postgresql://u:p@h:5432/none"] = None  # sentinel skipped
        db_pool.close_all_pools()
        assert closed == [True]
        assert db_pool._pools == {}

    def test_close_all_pools_swallows_errors(self, monkeypatch):
        class BoomPool:
            def close(self):
                raise RuntimeError("close failed")

        db_pool._pools["postgresql://u:p@h:5432/a"] = BoomPool()
        # Must not raise.
        db_pool.close_all_pools()
        assert db_pool._pools == {}


# ── Live Postgres commit-persistence tests (gated) ───────────────────────────

_TEST_DB = os.environ.get("AGENTOS_TEST_DB_URL")
_TABLE = "_db_pool_persist_test"


@pytest.mark.skipif(not _TEST_DB, reason="AGENTOS_TEST_DB_URL not set — skipping live Postgres tests")
class TestCommitPersistenceLive:
    @pytest.fixture(autouse=True)
    def _table(self):
        import psycopg
        with psycopg.connect(_TEST_DB) as c:
            c.execute(f"DROP TABLE IF EXISTS {_TABLE}")
            c.execute(f"CREATE TABLE {_TABLE} (id SERIAL PRIMARY KEY, val TEXT)")
            c.commit()
        yield
        with psycopg.connect(_TEST_DB) as c:
            c.execute(f"DROP TABLE IF EXISTS {_TABLE}")
            c.commit()

    def _count(self, val):
        import psycopg
        from psycopg.rows import dict_row
        with psycopg.connect(_TEST_DB, row_factory=dict_row) as c:
            row = c.execute(f"SELECT count(*) AS n FROM {_TABLE} WHERE val=%s", (val,)).fetchone()
            return row["n"]

    def test_pooled_insert_persists(self, monkeypatch):
        """INSERT via a POOLED connection is visible from a fresh connection —
        commit-on-clean-exit preserved through the pool."""
        monkeypatch.setenv("AGENTOS_DB_POOL_ENABLED", "true")
        with db_pool.pooled_connection(_TEST_DB) as con:
            con.execute(f"INSERT INTO {_TABLE} (val) VALUES (%s)", ("pooled",))
        assert self._count("pooled") == 1

    def test_fallback_disabled_insert_persists(self, monkeypatch):
        """With pooling DISABLED → direct-connect path; INSERT still persists."""
        monkeypatch.setenv("AGENTOS_DB_POOL_ENABLED", "false")
        with db_pool.pooled_connection(_TEST_DB) as con:
            con.execute(f"INSERT INTO {_TABLE} (val) VALUES (%s)", ("fallback-disabled",))
        assert self._count("fallback-disabled") == 1

    def test_fallback_pool_unavailable_insert_persists(self, monkeypatch):
        """Simulate the pool being unavailable (get_pool → None) → direct connect;
        INSERT still persists."""
        monkeypatch.setenv("AGENTOS_DB_POOL_ENABLED", "true")
        monkeypatch.setattr(db_pool, "get_pool", lambda dsn: None)
        with db_pool.pooled_connection(_TEST_DB) as con:
            con.execute(f"INSERT INTO {_TABLE} (val) VALUES (%s)", ("fallback-unavail",))
        assert self._count("fallback-unavail") == 1

    def test_pooled_rollback_on_error(self, monkeypatch):
        """A caller error rolls the pooled transaction back — nothing persists."""
        monkeypatch.setenv("AGENTOS_DB_POOL_ENABLED", "true")
        with pytest.raises(ValueError):
            with db_pool.pooled_connection(_TEST_DB) as con:
                con.execute(f"INSERT INTO {_TABLE} (val) VALUES (%s)", ("rolled",))
                raise ValueError("abort")
        assert self._count("rolled") == 0


# ── Session safety timeouts (FIX 1) ──────────────────────────────────────────
# The libpq ``options`` string is built in ONE place (``db_pool.session_options``)
# and applied to BOTH connect paths, so these assert the builder AND that a real
# backend actually reports the GUC on each path.

class TestSessionOptionsBuilder:
    def test_default_sets_idle_in_txn_only(self, monkeypatch):
        """Default posture: idle-in-transaction guarded at 60s, statement_timeout
        left DISABLED (long exports/analytics are legitimate here)."""
        monkeypatch.delenv("AGENTOS_DB_IDLE_IN_TXN_TIMEOUT_MS", raising=False)
        monkeypatch.delenv("AGENTOS_DB_STATEMENT_TIMEOUT_MS", raising=False)
        assert db_pool.session_options() == "-c idle_in_transaction_session_timeout=60000"

    def test_statement_timeout_opt_in(self, monkeypatch):
        monkeypatch.setenv("AGENTOS_DB_STATEMENT_TIMEOUT_MS", "30000")
        opts = db_pool.session_options()
        assert "-c statement_timeout=30000" in opts
        assert "-c idle_in_transaction_session_timeout=60000" in opts

    def test_zero_disables_each_flag(self, monkeypatch):
        """``0`` must OMIT the flag (not emit ``=0``), so a role/server-level
        default an operator set deliberately is inherited rather than overridden."""
        monkeypatch.setenv("AGENTOS_DB_IDLE_IN_TXN_TIMEOUT_MS", "0")
        monkeypatch.setenv("AGENTOS_DB_STATEMENT_TIMEOUT_MS", "0")
        assert db_pool.session_options() == ""

    def test_junk_falls_back_to_default(self, monkeypatch):
        monkeypatch.setenv("AGENTOS_DB_IDLE_IN_TXN_TIMEOUT_MS", "not-a-number")
        monkeypatch.setenv("AGENTOS_DB_STATEMENT_TIMEOUT_MS", "-5")
        assert db_pool.session_options() == "-c idle_in_transaction_session_timeout=60000"

    def test_connect_kwargs_omits_options_when_all_disabled(self, monkeypatch):
        monkeypatch.setenv("AGENTOS_DB_IDLE_IN_TXN_TIMEOUT_MS", "0")
        monkeypatch.setenv("AGENTOS_DB_STATEMENT_TIMEOUT_MS", "0")
        assert "options" not in db_pool._connect_kwargs()

    def test_connect_kwargs_carries_identity_and_options(self, monkeypatch):
        monkeypatch.delenv("AGENTOS_DB_IDLE_IN_TXN_TIMEOUT_MS", raising=False)
        kwargs = db_pool._connect_kwargs()
        assert kwargs["application_name"] == db_pool.APPLICATION_NAME
        assert kwargs["options"] == "-c idle_in_transaction_session_timeout=60000"
        assert "row_factory" in kwargs


_PG_URL = os.environ.get("AGENTOS_DB_URL", "")
_live_pg = pytest.mark.skipif(
    not _PG_URL.startswith(("postgresql://", "postgres://")),
    reason="AGENTOS_DB_URL is not a Postgres DSN — skipping live timeout tests",
)


@_live_pg
class TestSessionTimeoutsLive:
    """A REAL backend must report the GUCs — on the pooled path AND the fallback."""

    @staticmethod
    def _show(con, guc):
        with con.cursor() as cur:
            cur.execute(f"SHOW {guc}")
            row = cur.fetchone()
        return list(row.values())[0] if hasattr(row, "values") else row[0]

    def test_pooled_connection_reports_idle_timeout(self, monkeypatch):
        monkeypatch.setenv("AGENTOS_DB_POOL_ENABLED", "true")
        monkeypatch.delenv("AGENTOS_DB_IDLE_IN_TXN_TIMEOUT_MS", raising=False)
        db_pool._pools.clear()  # force a fresh pool built with the current options
        with db_pool.pooled_connection(_PG_URL) as con:
            assert self._show(con, "idle_in_transaction_session_timeout") == "1min"

    def test_direct_fallback_reports_idle_timeout(self, monkeypatch):
        """The fallback is what runs during a PG incident — it must NOT be the one
        path left without the guard."""
        monkeypatch.setenv("AGENTOS_DB_POOL_ENABLED", "false")
        monkeypatch.delenv("AGENTOS_DB_IDLE_IN_TXN_TIMEOUT_MS", raising=False)
        with db_pool.pooled_connection(_PG_URL) as con:
            assert self._show(con, "idle_in_transaction_session_timeout") == "1min"

    def test_statement_timeout_applies_when_enabled(self, monkeypatch):
        monkeypatch.setenv("AGENTOS_DB_POOL_ENABLED", "false")
        monkeypatch.setenv("AGENTOS_DB_STATEMENT_TIMEOUT_MS", "30000")
        with db_pool.pooled_connection(_PG_URL) as con:
            assert self._show(con, "statement_timeout") == "30s"

    def test_zero_leaves_server_default(self, monkeypatch):
        """``0`` omits the flag, so the backend keeps the server/role default rather
        than being forced by us. TD-0319: the default is READ from a raw connection
        (no ``options``) — ``install-data-ha.sh`` sets 60000 on the role, so a literal
        ``"0"`` was only true on a DB without that role setting."""
        import psycopg

        guc = "idle_in_transaction_session_timeout"
        with psycopg.connect(_PG_URL) as raw:
            server_default = self._show(raw, guc)
        monkeypatch.setenv("AGENTOS_DB_POOL_ENABLED", "false")
        monkeypatch.setenv("AGENTOS_DB_IDLE_IN_TXN_TIMEOUT_MS", "0")
        with db_pool.pooled_connection(_PG_URL) as con:
            assert self._show(con, guc) == server_default

    def test_idle_in_transaction_session_is_actually_terminated(self, monkeypatch):
        """The load-bearing one: a session that BEGINs and then sits idle is
        TERMINATED by the server after the timeout (500ms here), instead of holding
        its locks + pinning the oldest xmin forever."""
        import time

        import psycopg

        monkeypatch.setenv("AGENTOS_DB_POOL_ENABLED", "false")
        monkeypatch.setenv("AGENTOS_DB_IDLE_IN_TXN_TIMEOUT_MS", "500")
        # SQLSTATE 25P03 → psycopg maps it to InternalError, NOT OperationalError.
        with pytest.raises(psycopg.errors.IdleInTransactionSessionTimeout):
            with db_pool.pooled_connection(_PG_URL) as con:
                with con.cursor() as cur:
                    cur.execute("SELECT 1")  # opens a transaction
                assert self._show(con, "idle_in_transaction_session_timeout") == "500ms"
                time.sleep(2.0)  # idle IN TRANSACTION past the timeout
                with con.cursor() as cur:
                    cur.execute("SELECT 1")  # server has killed us by now
