"""Marketplace billing tests — WS 4.2."""
import pytest
from decimal import Decimal
from services.runtime.marketplace.billing import StripeMockAdapter, FPTPayMockAdapter, DirectInvoiceAdapter, get_billing_adapter


def test_stripe_success():
    r = StripeMockAdapter().charge("t1", Decimal("100"), "USD")
    assert r.success and r.provider == "stripe" and r.transaction_id.startswith("stripe_mock_")


def test_stripe_unique_ids():
    a = StripeMockAdapter()
    assert a.charge("t1", Decimal("1"), "USD").transaction_id != a.charge("t1", Decimal("1"), "USD").transaction_id


def test_fptpay_success():
    r = FPTPayMockAdapter().charge("t1", Decimal("500000"), "VND")
    assert r.success and r.provider == "fpt_pay"


def test_fptpay_currency():
    assert FPTPayMockAdapter().charge("t1", Decimal("1"), "VND").currency == "VND"


def test_invoice_success():
    r = DirectInvoiceAdapter().charge("t1", Decimal("250"), "USD")
    assert r.success and r.provider == "direct_invoice"


def test_invoice_always_succeeds():
    a = DirectInvoiceAdapter()
    for amt in [Decimal("0"), Decimal("999999")]:
        assert a.charge("t", amt, "USD").success


def test_all_providers():
    for name in ("stripe", "fpt_pay", "direct_invoice"):
        assert get_billing_adapter(name) is not None


def test_unknown_raises():
    with pytest.raises(ValueError):
        get_billing_adapter("paypal")
