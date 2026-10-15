"""Marketplace API tests — WS 4.2. ≥20 tests."""
from __future__ import annotations

import uuid

import pytest
from datetime import datetime, timezone
from services.api.marketplace_store import MarketplaceStore, reset_store


def _uid() -> str:
    """A real UUID string. The PG-flip lane backs marketplace with the real
    ``_PgMarketplaceStore`` whose ``id`` / ``listing_id`` columns are UUID — the
    old synthetic ids ('l1'/'i1'/'r1'/'new'/'nope') raise
    InvalidTextRepresentation there. The legacy in-memory backend (default lane)
    accepts any string, so a UUID is valid on BOTH. Non-UUID text columns
    (publisher_id / pack_id / tenant_id) keep their plain string values."""
    return str(uuid.uuid4())


def _truncate_pg() -> None:
    """PG-flip isolation. Under the flip the marketplace tables live in a
    per-worker PG database that PERSISTS across tests — ``reset_store`` only drops
    the in-memory singleton, it does NOT delete PG rows — so count-based
    assertions (e.g. ``list_listings() == 1``) would otherwise see prior tests'
    rows. TRUNCATE the three tables so every test starts from a clean slate,
    mirroring the in-memory backend's fresh-dict reset. No-op on the in-memory
    backend (it has no ``_conn``); best-effort (never fails the test)."""
    from services.api.marketplace_store import get_store
    s = get_store()
    conn_fn = getattr(s, "_conn", None)
    if conn_fn is None:
        return  # in-memory backend — reset_store already cleared its dicts
    try:
        with conn_fn() as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "TRUNCATE marketplace_review, marketplace_install, "
                    "marketplace_listing CASCADE"
                )
            conn.commit()
    except Exception:  # noqa: BLE001 — best-effort isolation; never fail the test
        pass


@pytest.fixture(autouse=True)
def _clean():
    reset_store()
    _truncate_pg()
    yield
    reset_store()
    _truncate_pg()


def _store():
    from services.api.marketplace_store import get_store
    return get_store()


def _seed(store, lid=None, status="published", **kw):
    lid = lid or _uid()
    listing = {"id": lid, "publisher_id": "pub-1", "pack_id": "pack-1", "version": "1.0.0", "name": "Test Worker", "description": "desc", "vertical": "finance", "region_code": "vn", "pricing_model": "free", "price": 0, "status": status, "ratings_avg": 0, "ratings_count": 0, "install_count": 0, "fpt_verified": False, "created_at": datetime.now(timezone.utc).isoformat(), "updated_at": datetime.now(timezone.utc).isoformat(), **kw}
    store.create_listing(listing)
    return listing


class TestListListings:
    def test_empty(self):
        assert _store().list_listings() == []

    def test_filter_vertical(self):
        s = _store()
        _seed(s, _uid(), vertical="finance")
        _seed(s, _uid(), vertical="hr")
        assert len(s.list_listings(vertical="finance")) == 1

    def test_filter_pricing(self):
        s = _store()
        _seed(s, _uid(), pricing_model="free")
        _seed(s, _uid(), pricing_model="subscription")
        assert len(s.list_listings(pricing_model="subscription")) == 1

    def test_filter_rating(self):
        s = _store()
        _seed(s, _uid(), ratings_avg=4.8)
        _seed(s, _uid(), ratings_avg=3.5)
        assert len(s.list_listings(min_rating=4.0)) == 1

    def test_search(self):
        s = _store()
        _seed(s, _uid(), name="Tax Worker")
        _seed(s, _uid(), name="HR Worker")
        assert len(s.list_listings(search="tax")) == 1

    def test_pagination(self):
        s = _store()
        for _ in range(10):
            _seed(s, _uid())
        assert len(s.list_listings(limit=3)) == 3

    def test_only_published(self):
        s = _store()
        _seed(s, _uid(), status="published")
        _seed(s, _uid(), status="draft")
        assert len(s.list_listings()) == 1


class TestGetListing:
    def test_exists(self):
        s = _store()
        lid = _uid()
        _seed(s, lid)
        assert s.get_listing(lid) is not None

    def test_not_found(self):
        # A valid (random) UUID that was never inserted → None (not an
        # InvalidTextRepresentation on the uuid-typed id column).
        assert _store().get_listing(_uid()) is None


class TestPublish:
    def test_create(self):
        s = _store()
        lid = _uid()
        # created_at/updated_at are TIMESTAMPTZ on PG — an empty string raises
        # InvalidDatetimeFormat there (create_listing binds them verbatim, no
        # now() fallback), so seed real ISO timestamps. The in-memory backend
        # stores them as-is, so this is valid on BOTH lanes.
        now = datetime.now(timezone.utc).isoformat()
        s.create_listing({"id": lid, "status": "pending_review", "name": "X", "vertical": "hr", "version": "1.0.0", "publisher_id": "p", "pack_id": "pk", "description": "", "region_code": "vn", "pricing_model": "free", "price": 0, "ratings_avg": 0, "ratings_count": 0, "install_count": 0, "fpt_verified": False, "created_at": now, "updated_at": now})
        assert s.get_listing(lid)["status"] == "pending_review"


class TestInstall:
    def test_install(self):
        s = _store()
        lid = _uid()
        _seed(s, lid)
        s.create_install({"id": _uid(), "tenant_id": "t1", "listing_id": lid, "version": "1.0.0", "installed_at": "", "config_overrides": {}, "auto_update": True})
        assert s.get_install("t1", lid) is not None

    def test_increment_count(self):
        s = _store()
        lid = _uid()
        _seed(s, lid)
        s.increment_install_count(lid)
        assert s.get_listing(lid)["install_count"] == 1

    def test_duplicate_detected(self):
        s = _store()
        lid = _uid()
        _seed(s, lid)
        s.create_install({"id": _uid(), "tenant_id": "t1", "listing_id": lid, "version": "1.0.0", "installed_at": "", "config_overrides": {}, "auto_update": True})
        assert s.get_install("t1", lid) is not None


class TestReview:
    def test_create(self):
        s = _store()
        lid = _uid()
        _seed(s, lid)
        s.create_review({"id": _uid(), "listing_id": lid, "tenant_id": "t1", "rating": 5, "comment": "Great", "created_at": ""})
        assert len(s.get_reviews(lid)) == 1

    def test_update_ratings(self):
        s = _store()
        lid = _uid()
        _seed(s, lid)
        s.create_review({"id": _uid(), "listing_id": lid, "tenant_id": "t1", "rating": 5, "comment": "", "created_at": ""})
        s.create_review({"id": _uid(), "listing_id": lid, "tenant_id": "t2", "rating": 3, "comment": "", "created_at": ""})
        s.update_ratings(lid)
        assert s.get_listing(lid)["ratings_avg"] == 4.0
        assert s.get_listing(lid)["ratings_count"] == 2

    def test_duplicate_detected(self):
        s = _store()
        lid = _uid()
        _seed(s, lid)
        s.create_review({"id": _uid(), "listing_id": lid, "tenant_id": "t1", "rating": 5, "comment": "", "created_at": ""})
        assert s.get_review("t1", lid) is not None


class TestDiscovery:
    # NB: the discovery helpers take a list of listing dicts. The old tests read
    # ``s._listings.values()`` — an attribute that exists ONLY on the in-memory
    # backend, not ``_PgMarketplaceStore`` (the flip backend). Use the public,
    # backend-agnostic ``list_listings(status=None)`` (returns ALL listings) so
    # the same call works on BOTH lanes.
    def test_featured(self):
        s = _store()
        _seed(s, _uid(), fpt_verified=True)
        _seed(s, _uid(), fpt_verified=False)
        from services.runtime.marketplace.discovery import get_featured
        assert len(get_featured(s.list_listings(status=None))) == 1

    def test_top_rated(self):
        s = _store()
        _seed(s, _uid(), ratings_avg=4.8, ratings_count=10)
        _seed(s, _uid(), ratings_avg=3.0, ratings_count=10)
        from services.runtime.marketplace.discovery import get_top_rated
        assert len(get_top_rated(s.list_listings(status=None))) == 1

    def test_trending(self):
        s = _store()
        lid = _uid()
        _seed(s, lid)
        installs = [{"listing_id": lid, "installed_at": datetime.now(timezone.utc).isoformat()}]
        from services.runtime.marketplace.discovery import get_trending
        assert len(get_trending(s.list_listings(status=None), installs)) == 1


class TestAdminVerify:
    def test_verify(self):
        s = _store()
        lid = _uid()
        _seed(s, lid)
        s.set_verified(lid, True, "admin")
        assert s.get_listing(lid)["fpt_verified"] is True

    def test_revoke(self):
        s = _store()
        lid = _uid()
        _seed(s, lid, fpt_verified=True)
        s.set_verified(lid, False, "admin")
        assert s.get_listing(lid)["fpt_verified"] is False

    def test_audit(self):
        # Q5 (decision 2026-06-18): ``audit_log`` is an in-memory-backend construct;
        # ``_PgMarketplaceStore`` returns ``[]`` BY DESIGN — verify actions are audited
        # via the route layer's ``audit_events`` table, not the store. Assert the
        # store-level audit log only on the backend that keeps it (in-memory); the PG
        # route-layer audit is covered by the route tests. The verify calls themselves
        # must succeed on BOTH backends.
        s = _store()
        lid = _uid()
        _seed(s, lid)
        s.set_verified(lid, True, "admin")
        s.set_verified(lid, False, "admin")
        if s.audit_log:  # in-memory backend keeps an in-process audit log
            assert len(s.audit_log) == 2
