"""recording_live_store — live record/replay session registry (spec
browser-record-multiuser-isolation, T-2). Postgres-only (the table + the
``make_interval`` GC query are PG); skipped when the test DB is SQLite so the
fast suite is unaffected. The store is never called on the flag-OFF path, so the
default suite needs no table.
"""
from __future__ import annotations

import os
import time

import pytest

_DSN = os.environ.get("AGENTOPS_DB_URL", "")
pg = pytest.mark.skipif(not _DSN.startswith("postgres"), reason="requires Postgres")


@pytest.fixture
def store():
    """A PgStore with ONLY the live table created (via ``__new__`` to bypass the
    full ``migrations.apply`` — a bare/fresh DB cannot migrate in one pass, the
    documented cold-start ordering debt: a phase-3/4 ALTER/index on ``workflows``
    runs before that table exists, so ``Store(_DSN)`` crashes on a fresh DB and
    ORPHANS the migration advisory lock, wedging every later PG test at the 120s
    lock timeout). These tests only exercise ``recording_sessions_live``, so we
    create just that table — mirrors the ``live_store`` + state-loss ``pg_store``
    fixtures."""
    from services.runtime.store import PgStore
    from services.runtime.migrations.recording_sessions_live import apply_postgres
    s = PgStore.__new__(PgStore)
    s.dsn = _DSN
    with s._conn() as con:
        apply_postgres(con)
        # clean slate for the two tenants this test uses
        s._exec(con, "DELETE FROM recording_sessions_live WHERE tenant_id IN ('t_a','t_b')")
    return s


@pg
def test_register_count_get_close(store):
    from services.runtime import recording_live_store as live

    live.register(store, recording_id="rec_1", session_id="sess_1", agent_id="an_x",
                  tenant_id="t_a", owner="alice", kind="record", pool_endpoint="ws://pool:9333")
    live.register(store, recording_id="rec_2", session_id="sess_2", agent_id="an_y",
                  tenant_id="t_a", owner="bob", kind="record")
    live.register(store, recording_id="rec_tr", session_id="sess_3", agent_id="an_z",
                  tenant_id="t_a", owner="alice", kind="test_run")

    # per-tenant + per-kind counting (backs the cap, R-1/R-2)
    assert live.count_active(store, tenant_id="t_a", kind="record") == 2
    assert live.count_active(store, tenant_id="t_a", kind="test_run") == 1
    assert live.count_active(store, tenant_id="t_b", kind="record") == 0

    # tenant-scoped read — no cross-tenant leak (R-5)
    got = live.get(store, "rec_1", tenant_id="t_a")
    assert got and got["pool_endpoint"] == "ws://pool:9333" and got["owner"] == "alice"
    assert live.get(store, "rec_1", tenant_id="t_b") is None  # cross-tenant → None

    live.close(store, "rec_1")
    assert live.get(store, "rec_1", tenant_id="t_a") is None
    assert live.count_active(store, tenant_id="t_a", kind="record") == 1


@pg
def test_set_routing_and_touch(store):
    from services.runtime import recording_live_store as live

    live.register(store, recording_id="rec_r", session_id="s", agent_id="a",
                  tenant_id="t_a", owner="alice")
    live.set_routing(store, "rec_r", pool_endpoint="ws://pool-2:9333", context_ref="ctx-abc")
    got = live.get(store, "rec_r", tenant_id="t_a")
    assert got["pool_endpoint"] == "ws://pool-2:9333" and got["context_ref"] == "ctx-abc"
    live.touch(store, "rec_r")  # must not raise


@pg
def test_gc_idle_reaps_only_stale(store):
    from services.runtime import recording_live_store as live

    live.register(store, recording_id="rec_fresh", session_id="s1", agent_id="a",
                  tenant_id="t_a", owner="alice")
    live.register(store, recording_id="rec_stale", session_id="s2", agent_id="a",
                  tenant_id="t_a", owner="alice")
    # backdate the stale one well past the idle window
    with store._conn() as con:
        store._exec(con,
            "UPDATE recording_sessions_live SET last_seen_at = now() - make_interval(secs => 9999) "
            "WHERE recording_id = 'rec_stale'")

    reaped = live.gc_idle(store, idle_seconds=600)
    ids = {r["recording_id"] for r in reaped}
    assert "rec_stale" in ids and "rec_fresh" not in ids
    # reaped row is marked 'closing' (no longer counted active), fresh stays active
    assert live.count_active(store, tenant_id="t_a", kind="record") == 1
    # second GC pass does NOT re-reap the same (already 'closing') session
    assert "rec_stale" not in {r["recording_id"] for r in live.gc_idle(store, idle_seconds=600)}


@pg
def test_get_with_freshness_flags_stale_vs_fresh(store):
    """P2-C over-delete guard: get_with_freshness must report stale=False for a
    recently-touched row (live on another replica → caller must NOT delete it) and
    stale=True only once the heartbeat is older than the idle window (genuinely
    lost → caller may reap it). Staleness is computed against PG's own now(), so a
    just-registered row is always fresh regardless of api/PG clock skew."""
    from services.runtime import recording_live_store as live

    live.register(store, recording_id="rec_fresh", session_id="s1", agent_id="a",
                  tenant_id="t_a", owner="alice")
    live.register(store, recording_id="rec_old", session_id="s2", agent_id="a",
                  tenant_id="t_a", owner="alice")
    # Backdate the second past the idle window.
    with store._conn() as con:
        store._exec(con,
            "UPDATE recording_sessions_live SET last_seen_at = now() - make_interval(secs => 9999) "
            "WHERE recording_id = 'rec_old'")

    fresh = live.get_with_freshness(store, "rec_fresh", tenant_id="t_a", idle_seconds=600)
    assert fresh is not None and fresh["stale"] is False
    # carries the same projection as get() (so the caller still has owner/agent_id/etc)
    assert fresh["owner"] == "alice" and fresh["agent_id"] == "a"

    old = live.get_with_freshness(store, "rec_old", tenant_id="t_a", idle_seconds=600)
    assert old is not None and old["stale"] is True

    # tenant-scoped exactly like get() — a cross-tenant id reads back None (no leak),
    # and a touch() flips a stale row back to fresh (heartbeat resets the window).
    assert live.get_with_freshness(store, "rec_old", tenant_id="t_b", idle_seconds=600) is None
    live.touch(store, "rec_old")
    refreshed = live.get_with_freshness(store, "rec_old", tenant_id="t_a", idle_seconds=600)
    assert refreshed is not None and refreshed["stale"] is False


@pytest.fixture
def live_store():
    """A PgStore with ONLY the live table created (via ``__new__`` to bypass the
    full ``migrations.apply`` — a bare/fresh DB can't migrate in one pass; that
    cold-start ordering debt is out of scope here). The orphan sweep only needs
    ``recording_sessions_live``, so this keeps the R-2 test independent of the
    rest of the schema."""
    from services.runtime.store import PgStore
    from services.runtime.migrations.recording_sessions_live import apply_postgres
    s = PgStore.__new__(PgStore)
    s.dsn = _DSN
    with s._conn() as con:
        apply_postgres(con)
        s._exec(con, "DELETE FROM recording_sessions_live WHERE tenant_id IN ('t_a','t_b')")
    return s


@pg
def test_sweep_orphan_closing_removes_only_stale_closing(live_store):
    """R-2 orphan sweep (spec browser-pool-preprod-enable §D-2): a row stuck in
    'closing' (gc_idle marked it, then the reaper/pod died before close()) is
    invisible to gc_idle forever. sweep_orphan_closing must DELETE long-'closing'
    rows so the registry self-heals — but never touch fresh 'closing' (a slow but
    alive teardown) nor 'active' rows."""
    from services.runtime import recording_live_store as live
    store = live_store

    # An ACTIVE session (must never be swept).
    live.register(store, recording_id="rec_active", session_id="s0", agent_id="a",
                  tenant_id="t_a", owner="alice")
    # gc_idle flips a stale-active session to 'closing'; we leave it 'closing'
    # (simulating a reaper that crashed before close()) and backdate last_seen_at.
    live.register(store, recording_id="rec_stuck", session_id="s1", agent_id="a",
                  tenant_id="t_a", owner="alice")
    # A FRESH 'closing' (a teardown still in progress) — sweep must spare it.
    live.register(store, recording_id="rec_closing_fresh", session_id="s2", agent_id="a",
                  tenant_id="t_a", owner="alice")
    with store._conn() as con:
        store._exec(con,
            "UPDATE recording_sessions_live SET status='closing', "
            "last_seen_at = now() - make_interval(secs => 9999) WHERE recording_id='rec_stuck'")
        store._exec(con,
            "UPDATE recording_sessions_live SET status='closing' WHERE recording_id='rec_closing_fresh'")

    swept = live.sweep_orphan_closing(store, stale_seconds=300)
    swept_ids = {r["recording_id"] for r in swept}
    assert swept_ids == {"rec_stuck"}, swept_ids
    # Stuck orphan is GONE; active + fresh-closing remain.
    with store._conn() as con:
        remaining = {
            r["recording_id"]
            for r in store._fetchall(con,
                "SELECT recording_id FROM recording_sessions_live WHERE tenant_id='t_a'")
        }
    assert remaining == {"rec_active", "rec_closing_fresh"}, remaining
    # Idempotent: a second sweep finds nothing now.
    assert live.sweep_orphan_closing(store, stale_seconds=300) == []
