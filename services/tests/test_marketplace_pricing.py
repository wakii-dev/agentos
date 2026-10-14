"""Marketplace pricing tests — WS 4.2."""
import pytest
from decimal import Decimal
from services.runtime.marketplace.pricing import FreePricing, OneTimePricing, SubscriptionPricing, UsagePricing, RevenueSharePricing, get_pricing_model


def test_free():
    assert FreePricing().calculate_charge({}, "2026-01", {}) == Decimal("0")


def test_one_time_first():
    assert OneTimePricing().calculate_charge({"price": "99.99"}, "2026-01", {}) == Decimal("99.99")


def test_one_time_charged():
    assert OneTimePricing().calculate_charge({"price": "99.99", "charged": True}, "2026-02", {}) == Decimal("0")


def test_subscription():
    assert SubscriptionPricing().calculate_charge({"price": "49"}, "2026-01", {}) == Decimal("49")


def test_usage():
    assert UsagePricing().calculate_charge({"price": "0.10"}, "2026-01", {"units": "1000"}) == Decimal("100.00")


def test_usage_zero():
    assert UsagePricing().calculate_charge({"price": "0.10"}, "2026-01", {"units": "0"}) == Decimal("0")


def test_revenue_share():
    assert RevenueSharePricing().calculate_charge({"price": "10"}, "2026-01", {"revenue": "5000"}) == Decimal("500")


def test_revenue_share_zero():
    assert RevenueSharePricing().calculate_charge({"price": "10"}, "2026-01", {"revenue": "0"}) == Decimal("0")


def test_all_models_exist():
    for name in ("free", "one_time", "subscription", "usage", "revenue_share"):
        assert get_pricing_model(name) is not None


def test_unknown_raises():
    with pytest.raises(ValueError):
        get_pricing_model("unknown")
