"""Marketplace revenue share tests — WS 4.2."""
from decimal import Decimal
from services.runtime.marketplace.revenue_share import calculate_revenue_share, reconcile_period


def test_default_split():
    s = calculate_revenue_share("l1", "2026-01", Decimal("1000"))
    assert s.fpt_share == Decimal("300.00") and s.publisher_share == Decimal("700.00")


def test_custom_split():
    s = calculate_revenue_share("l1", "2026-01", Decimal("1000"), fpt_share_pct=Decimal("20"))
    assert s.fpt_share == Decimal("200.00") and s.publisher_share == Decimal("800.00")


def test_zero():
    s = calculate_revenue_share("l1", "2026-01", Decimal("0"))
    assert s.fpt_share == Decimal("0.00")


def test_rounding():
    s = calculate_revenue_share("l1", "2026-01", Decimal("100.01"))
    assert s.fpt_share + s.publisher_share == Decimal("100.01")


def test_period():
    assert calculate_revenue_share("l1", "2026-03", Decimal("500")).period == "2026-03"


def test_reconcile():
    entries = [{"listing_id": "l1", "period": "2026-01", "amount_charged": "100"}, {"listing_id": "l2", "period": "2026-01", "amount_charged": "200"}, {"listing_id": "l3", "period": "2026-02", "amount_charged": "300"}]
    r = reconcile_period(entries, "2026-01")
    assert len(r) == 2 and sum(x.fpt_share for x in r) == Decimal("90.00")


def test_reconcile_empty():
    assert reconcile_period([], "2026-01") == []
