"""Rate-limiter per-tenant override tests (SoT-migration B4).

Proves the limiter resolves its (rate, burst) from the ``tenant_config`` table
via ``tenant_config_store.get_value`` — the bug B4 fixes (the middleware
advertised per-tenant overrides but only ever used the hardcoded consts).

Redis is left unavailable (RateLimiter(redis_url="") → no client), so
``check()`` returns ``remaining == rate`` — letting us assert the *resolved*
rate without standing up Redis. A tiny SQLite-backed store stub provides the
``tenant_config`` read surface (``_conn`` / ``_fetchone``).
"""
from __future__ import annotations

from contextlib import contextmanager

import pytest

from services.api.middleware.rate_limiter import (DEFAULT_BURST,
                                                  DEFAULT_RATE_LIMIT,
                                                  RateLimiter, _parse_limit)


class _ConfigStoreStub:
    """Minimal store exposing the surface ``tenant_config_store.get_value`` needs,
    backed by a REAL psycopg connection on the migrated ``pg_store`` DB so the
    resolver runs its production Postgres SELECT."""

    dialect = "postgres"

    def __init__(self, conn):
        self._conn_obj = conn

    @contextmanager
    def _conn(self):
        # Mirror PgStore._conn: commit on clean exit, rollback on error; reuse the
        # SAME long-lived connection (read-your-writes), like the former shared
        # sqlite connection the PgLikeConn double wrapped.
        c = self._conn_obj
        try:
            yield c
            c.commit()
        except Exception:
            c.rollback()
            raise

    def _fetchone(self, con, sql, params=()):
        with con.cursor() as cur:
            cur.execute(sql, params)
            return cur.fetchone()


@pytest.fixture
def store(pg_conn):
    return _ConfigStoreStub(pg_conn)


def _set(store, tenant_id, key, value):
    with store._conn_obj.cursor() as cur:
        cur.execute(
            "INSERT INTO tenant_config (tenant_id, key, value) VALUES (%s,%s,%s)",
            (tenant_id, key, value),
        )
    store._conn_obj.commit()


def _limiter_with_store(store):
    lim = RateLimiter(redis_url="")  # no Redis → check() reports resolved rate
    lim._config_store = store
    lim._config_store_resolved = True
    return lim


def test_default_when_no_override(store):
    lim = _limiter_with_store(store)
    res = lim.check(tenant_id="fptshop", endpoint="runs")
    assert res.remaining == DEFAULT_RATE_LIMIT


def test_endpoint_group_override(store):
    _set(store, "fptshop", "rate_limit.runs", "500")
    lim = _limiter_with_store(store)
    res = lim.check(tenant_id="fptshop", endpoint="runs")
    assert res.remaining == 500


def test_override_with_burst(store):
    _set(store, "fptshop", "rate_limit.runs", "500,75")
    lim = _limiter_with_store(store)
    res = lim.check(tenant_id="fptshop", endpoint="runs")
    assert res.remaining == 500  # remaining reports rate; burst applied to ceiling


def test_default_key_fallback(store):
    # No per-endpoint key, but a tenant-wide rate_limit.default exists.
    _set(store, "fptshop", "rate_limit.default", "300")
    lim = _limiter_with_store(store)
    res = lim.check(tenant_id="fptshop", endpoint="anything")
    assert res.remaining == 300


def test_endpoint_key_wins_over_default(store):
    _set(store, "fptshop", "rate_limit.default", "300")
    _set(store, "fptshop", "rate_limit.runs", "900")
    lim = _limiter_with_store(store)
    assert lim.check(tenant_id="fptshop", endpoint="runs").remaining == 900
    assert lim.check(tenant_id="fptshop", endpoint="other").remaining == 300


def test_other_tenant_unaffected(store):
    _set(store, "fptshop", "rate_limit.runs", "500")
    lim = _limiter_with_store(store)
    assert lim.check(tenant_id="long_chau", endpoint="runs").remaining == DEFAULT_RATE_LIMIT


def test_explicit_override_beats_config(store):
    _set(store, "fptshop", "rate_limit.runs", "500")
    lim = _limiter_with_store(store)
    # Explicit rate/burst args bypass tenant_config resolution.
    res = lim.check(tenant_id="fptshop", endpoint="runs", rate=10, burst=2)
    assert res.remaining == 10


def test_config_read_error_falls_back_to_default(store):
    # Drop the table → get_value swallows the DB error → const default.
    with store._conn_obj.cursor() as cur:
        cur.execute("DROP TABLE tenant_config")
    store._conn_obj.commit()
    lim = _limiter_with_store(store)
    res = lim.check(tenant_id="fptshop", endpoint="runs")
    assert res.remaining == DEFAULT_RATE_LIMIT


def test_cache_avoids_repeated_reads(store):
    _set(store, "fptshop", "rate_limit.runs", "500")
    lim = _limiter_with_store(store)
    assert lim.check(tenant_id="fptshop", endpoint="runs").remaining == 500
    # Mutate the underlying config; within TTL the cached value still applies.
    with store._conn_obj.cursor() as cur:
        cur.execute(
            "UPDATE tenant_config SET value='999' WHERE tenant_id='fptshop' AND key='rate_limit.runs'"
        )
    store._conn_obj.commit()
    assert lim.check(tenant_id="fptshop", endpoint="runs").remaining == 500  # cached


def test_no_store_falls_back_to_default():
    lim = RateLimiter(redis_url="")
    lim._config_store = None
    lim._config_store_resolved = True
    assert lim.check(tenant_id="fptshop", endpoint="runs").remaining == DEFAULT_RATE_LIMIT


class TestParseLimit:
    def test_none(self):
        assert _parse_limit(None) is None

    def test_empty(self):
        assert _parse_limit("") is None

    def test_rate_only(self):
        assert _parse_limit("250") == (250, DEFAULT_BURST)

    def test_rate_and_burst(self):
        assert _parse_limit("250,40") == (250, 40)

    def test_malformed(self):
        assert _parse_limit("abc") is None

    def test_negative(self):
        assert _parse_limit("-5") is None
