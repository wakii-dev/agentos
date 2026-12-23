"""tenant_config caching tests (Phase-3a cache hardening, option a).

``tenant_config_store.get_value`` now reads through the unified ``sot_cache`` under
the ``tenant_config`` namespace with a TENANT-SCOPED key, and ``set_value`` already
invalidates that namespace — making the previously-dangling invalidate LIVE and
removing the per-call Postgres hit on the flag-read hot path.

These tests prove:
  1. get_value is cached — a second read does NOT re-hit the DB (within TTL);
  2. set_value invalidates — the next get_value reflects the write IMMEDIATELY;
  3. the cache key is tenant-scoped — no cross-tenant collision;
  4. fail-safe — a DB error in the loader still degrades to a (None) read, no raise;
  5. unset (None) is cached too — repeated reads of an unset key don't re-hit the DB.

A tiny SQLite-backed store stub provides the ``tenant_config`` read/write surface
(``_conn`` / ``_fetchone`` / ``_exec``). Redis is left unavailable so reads use the
in-proc L1 path. The autouse ``_clear_sot_cache`` conftest fixture gives each test a
cold L1; we also force the gateway to None here so no real Redis is consulted.
"""
from __future__ import annotations

from contextlib import contextmanager

import pytest

from services.runtime import sot_cache
from services.runtime.tenant_config_store import get_value, set_value


class _CountingStore:
    """tenant_config store stub that COUNTS DB reads, to prove caching.

    Backed by a REAL psycopg connection on the migrated ``pg_store`` DB, so
    ``get_value``/``set_value`` run their production Postgres SQL (parameterised
    ``SELECT``, ``ON CONFLICT (tenant_id, key) DO UPDATE … EXCLUDED``)."""

    dialect = "postgres"

    def __init__(self, conn):
        self._conn_obj = conn
        self.read_count = 0

    @contextmanager
    def _conn(self):
        # Mirror PgStore._conn: commit on clean exit, rollback on error. The SAME
        # long-lived connection is reused across calls (read-your-writes), like the
        # former single shared sqlite connection the PgLikeConn double wrapped.
        c = self._conn_obj
        try:
            yield c
            c.commit()
        except Exception:
            c.rollback()
            raise

    def _fetchone(self, con, sql, params=()):
        self.read_count += 1
        with con.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchone()

    def _exec(self, con, sql, params=()):
        with con.cursor() as cur:
            cur.execute(sql, params)
            return cur


@pytest.fixture
def store(monkeypatch, pg_conn):
    # No Redis → every read uses the in-proc L1 path the cache guards.
    monkeypatch.setattr("services.runtime.cache.get_redis_client", lambda url=None: None)
    sot_cache.clear_all()
    yield _CountingStore(pg_conn)
    sot_cache.clear_all()


def _seed(store, tenant_id, key, value):
    with store._conn_obj.cursor() as cur:
        cur.execute(
            "INSERT INTO tenant_config (tenant_id, key, value) VALUES (%s,%s,%s)",
            (tenant_id, key, value),
        )
    store._conn_obj.commit()


# ── 1. get_value is cached ───────────────────────────────────────────────────

def test_get_value_caches_db_read(store):
    _seed(store, "fptshop", "ff.x", "true")
    assert get_value(store, "fptshop", "ff.x") == "true"
    assert store.read_count == 1
    # Second read → L1 hit → no extra DB read.
    assert get_value(store, "fptshop", "ff.x") == "true"
    assert store.read_count == 1


def test_unset_value_is_cached(store):
    # No row exists → returns None, cached so repeats don't re-hit the DB.
    assert get_value(store, "fptshop", "missing") is None
    assert store.read_count == 1
    assert get_value(store, "fptshop", "missing") is None
    assert store.read_count == 1


# ── 2. set_value invalidates → next read is immediate ────────────────────────

def test_set_value_invalidates_cache(store):
    _seed(store, "fptshop", "ff.x", "false")
    assert get_value(store, "fptshop", "ff.x") == "false"
    # Write a new value via the real set_value (which invalidates tenant_config).
    set_value(store, "fptshop", "ff.x", "true")
    # The very next read reflects the change — no TTL wait.
    assert get_value(store, "fptshop", "ff.x") == "true"


def test_set_value_invalidates_previously_unset_key(store):
    # Read an unset key (caches None), then set it; the next read must see it.
    assert get_value(store, "fptshop", "ff.new") is None
    set_value(store, "fptshop", "ff.new", "true")
    assert get_value(store, "fptshop", "ff.new") == "true"


def test_rate_limit_key_also_invalidates_tenant_config(store):
    """A rate_limit.* write must bust BOTH rate_limit AND tenant_config (the latter
    because get_value caches every key under tenant_config)."""
    assert get_value(store, "fptshop", "rate_limit.runs") is None  # caches None
    set_value(store, "fptshop", "rate_limit.runs", "500")
    # tenant_config slice was busted → the read reflects the write.
    assert get_value(store, "fptshop", "rate_limit.runs") == "500"


# ── 3. tenant-scoped key (no cross-tenant collision) ─────────────────────────

def test_cache_key_is_tenant_scoped(store):
    _seed(store, "fptshop", "ff.x", "fpt_val")
    _seed(store, "long_chau", "ff.x", "lc_val")
    assert get_value(store, "fptshop", "ff.x") == "fpt_val"
    assert get_value(store, "long_chau", "ff.x") == "lc_val"
    # Re-read both — each tenant keeps its own cached value (no collision).
    assert get_value(store, "fptshop", "ff.x") == "fpt_val"
    assert get_value(store, "long_chau", "ff.x") == "lc_val"


def test_set_one_tenant_does_not_evict_other_tenant_value(store):
    _seed(store, "fptshop", "ff.x", "fpt1")
    _seed(store, "long_chau", "ff.x", "lc1")
    assert get_value(store, "fptshop", "ff.x") == "fpt1"
    assert get_value(store, "long_chau", "ff.x") == "lc1"
    base_reads = store.read_count
    # Writing fptshop busts the whole tenant_config namespace (version bump), so
    # BOTH tenants reload on next read — correctness preserved (never stale), and
    # crucially long_chau still resolves to ITS value, never fptshop's.
    set_value(store, "fptshop", "ff.x", "fpt2")
    assert get_value(store, "fptshop", "ff.x") == "fpt2"
    assert get_value(store, "long_chau", "ff.x") == "lc1"  # NOT fpt2 — tenant-scoped
    assert store.read_count > base_reads  # they did reload (namespace bump)


# ── 4. fail-safe: loader DB error degrades, no raise ─────────────────────────

def test_missing_table_degrades_to_none(store):
    # Drop the table → the loader's _read_value swallows the DB error → None.
    with store._conn_obj.cursor() as cur:
        cur.execute("DROP TABLE tenant_config")
    store._conn_obj.commit()
    assert get_value(store, "fptshop", "ff.x") is None  # no exception
