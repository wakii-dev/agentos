"""Marketplace store Pg-persistence tests (SoT-migration B3).

Proves the Postgres backend (``_PgMarketplaceStore``) actually persists
listings / installs / reviews to the tables created by
``services/runtime/migrations/marketplace.py`` — the bug B3 fixes (the store was
in-memory only, so data was lost on restart).

Runs against a REAL PostgreSQL database (the ``pg_store`` fixture / migrated
marketplace tables): every store op opens a fresh psycopg connection
(``_conn`` → pooled/direct ``psycopg.connect(dsn, dict_row)``) and commits, so
persistence across separate "connections" is the property under test — with
native ``now()`` and ``Json`` JSONB instead of SQLite shims.
"""
from __future__ import annotations

import uuid

import pytest

from services.api import marketplace_store
from services.api.marketplace_store import _PgMarketplaceStore


@pytest.fixture
def market_store(pg_store):
    """Production Postgres ``_PgMarketplaceStore`` pointed at the migrated
    ``pg_store`` DB (``marketplace_listing`` / ``marketplace_install`` /
    ``marketplace_review`` already present from the production migration).
    ``_conn`` resolves to the real DB via ``self._dsn`` (PgConnMixin), so each op
    is a fresh, committed connection — exercising real cross-connection
    persistence, native ``now()``, and ``Json`` JSONB round-trips."""
    return _PgMarketplaceStore(pg_store.dsn)


def _uid(label: str) -> str:
    """Deterministic UUID string for a short test label. The marketplace
    ``id`` / ``listing_id`` columns are real PG ``uuid`` — short strings like
    'l1' aren't valid UUIDs (they only worked on SQLite's lax TEXT typing).
    Production always supplies real UUIDs; this keeps the labels readable while
    satisfying the uuid column. ``_serialize`` normalises the stored UUID back to
    a string, so the returned ``id`` compares equal to ``_uid(label)``."""
    return str(uuid.uuid5(uuid.NAMESPACE_OID, label))


def _listing(lid=None, **kw):
    base = {
        "id": lid or _uid("lst-default"), "publisher_id": "finance.lead", "pack_id": "pack-1",
        "version": "1.0.0", "name": "Tax Worker", "description": "desc",
        "vertical": "finance", "region_code": "vn", "pricing_model": "free",
        "price": 0, "status": "published", "ratings_avg": 0, "ratings_count": 0,
        "install_count": 0, "fpt_verified": False,
        "created_at": "2026-01-01T00:00:00+00:00",
        "updated_at": "2026-01-01T00:00:00+00:00",
    }
    base.update(kw)
    return base


def test_listing_persists(market_store):
    market_store.create_listing(_listing(_uid("l1")))
    got = market_store.get_listing(_uid("l1"))
    assert got is not None
    assert got["name"] == "Tax Worker"
    assert got["status"] == "published"


def test_list_listings_filters(market_store):
    market_store.create_listing(_listing(_uid("l1"), vertical="finance"))
    market_store.create_listing(_listing(_uid("l2"), vertical="hr"))
    market_store.create_listing(_listing(_uid("l3"), status="draft", vertical="finance"))
    pub = market_store.list_listings(vertical="finance")
    assert {r["id"] for r in pub} == {_uid("l1")}  # only published + finance


def test_search_filter(market_store):
    market_store.create_listing(_listing(_uid("l1"), name="Tax Worker"))
    market_store.create_listing(_listing(_uid("l2"), name="HR Worker"))
    assert {r["id"] for r in market_store.list_listings(search="tax")} == {_uid("l1")}


def test_install_persists_and_dedup(market_store):
    market_store.create_listing(_listing(_uid("l1")))
    market_store.create_install({
        "id": _uid("i1"), "tenant_id": "fptshop", "listing_id": _uid("l1"),
        "version": "1.0.0", "installed_at": "2026-01-01T00:00:00+00:00",
        "config_overrides": {"k": "v"}, "auto_update": True,
    })
    got = market_store.get_install("fptshop", _uid("l1"))
    assert got is not None
    assert got["tenant_id"] == "fptshop"
    # cross-tenant isolation: another tenant sees nothing
    assert market_store.get_install("long_chau", _uid("l1")) is None
    assert len(market_store.list_tenant_installs("fptshop")) == 1
    assert len(market_store.list_all_installs()) == 1


def test_increment_install_count(market_store):
    market_store.create_listing(_listing(_uid("l1")))
    market_store.increment_install_count(_uid("l1"))
    market_store.increment_install_count(_uid("l1"))
    assert market_store.get_listing(_uid("l1"))["install_count"] == 2


def test_review_persists_and_updates_ratings(market_store):
    market_store.create_listing(_listing(_uid("l1")))
    market_store.create_review({"id": _uid("r1"), "listing_id": _uid("l1"), "tenant_id": "t1",
                            "rating": 5, "comment": "great", "created_at": ""})
    market_store.create_review({"id": _uid("r2"), "listing_id": _uid("l1"), "tenant_id": "t2",
                            "rating": 3, "comment": "", "created_at": ""})
    assert len(market_store.get_reviews(_uid("l1"))) == 2
    assert market_store.get_review("t1", _uid("l1")) is not None
    market_store.update_ratings(_uid("l1"))
    listing = market_store.get_listing(_uid("l1"))
    assert listing["ratings_avg"] == 4.0
    assert listing["ratings_count"] == 2


def test_set_verified(market_store):
    market_store.create_listing(_listing(_uid("l1")))
    market_store.set_verified(_uid("l1"), True, "admin.platform")
    assert market_store.get_listing(_uid("l1"))["fpt_verified"] in (True, 1)


def test_get_store_selects_pg_backend(monkeypatch):
    monkeypatch.setenv("AGENTOS_DB_URL", "postgresql://x:y@h/db")
    marketplace_store.reset_store()
    try:
        assert isinstance(marketplace_store.get_store(), _PgMarketplaceStore)
    finally:
        marketplace_store.reset_store()


def test_get_store_selects_inmemory_without_pg(monkeypatch):
    monkeypatch.delenv("AGENTOS_DB_URL", raising=False)
    marketplace_store.reset_store()
    try:
        assert isinstance(marketplace_store.get_store(),
                          marketplace_store.MarketplaceStore)
    finally:
        marketplace_store.reset_store()
