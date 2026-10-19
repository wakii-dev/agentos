"""Marketplace discovery tests — WS 4.2."""
from datetime import datetime, timedelta, timezone
from services.runtime.marketplace.discovery import get_featured, get_top_rated, get_trending


def _l(lid="l1", verified=False, rating=0.0, reviews=0, status="published"):
    return {"id": lid, "fpt_verified": verified, "ratings_avg": rating, "ratings_count": reviews, "status": status, "name": f"Worker {lid}"}


def test_featured_verified():
    assert len(get_featured([_l("l1", verified=True), _l("l2")])) == 1


def test_featured_excludes_draft():
    assert len(get_featured([_l("l1", verified=True, status="draft")])) == 0


def test_top_rated_threshold():
    assert len(get_top_rated([_l("l1", rating=4.8, reviews=10), _l("l2", rating=4.2, reviews=10)])) == 1


def test_top_rated_min_reviews():
    assert len(get_top_rated([_l("l1", rating=4.9, reviews=3)])) == 0


def test_top_rated_sorted():
    r = get_top_rated([_l("l1", rating=4.6, reviews=5), _l("l2", rating=4.9, reviews=5)])
    assert r[0]["id"] == "l2"


def test_trending_recent():
    now = datetime.now(timezone.utc)
    r = get_trending([_l("l1")], [{"listing_id": "l1", "installed_at": now.isoformat()}])
    assert len(r) == 1 and r[0]["recent_installs"] == 1


def test_trending_old_excluded():
    old = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
    assert get_trending([_l("l1")], [{"listing_id": "l1", "installed_at": old}]) == []


def test_trending_empty():
    assert get_trending([_l("l1")], []) == []
