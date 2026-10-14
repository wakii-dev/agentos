"""Marketplace billing adapters — WS 4.2. Mocked providers [DEFERRED-INFRA]."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol


@dataclass
class ChargeResult:
    success: bool
    transaction_id: str
    amount: Decimal
    currency: str
    provider: str
    error: str = ""


class BillingAdapter(Protocol):
    def charge(self, tenant_id: str, amount: Decimal, currency: str) -> ChargeResult: ...


class StripeMockAdapter:
    def charge(self, tenant_id: str, amount: Decimal, currency: str) -> ChargeResult:
        return ChargeResult(success=True, transaction_id=f"stripe_mock_{uuid.uuid4().hex[:12]}", amount=amount, currency=currency, provider="stripe")


class FPTPayMockAdapter:
    def charge(self, tenant_id: str, amount: Decimal, currency: str) -> ChargeResult:
        return ChargeResult(success=True, transaction_id=f"fptpay_mock_{uuid.uuid4().hex[:12]}", amount=amount, currency=currency, provider="fpt_pay")


class DirectInvoiceAdapter:
    def charge(self, tenant_id: str, amount: Decimal, currency: str) -> ChargeResult:
        return ChargeResult(success=True, transaction_id=f"invoice_{uuid.uuid4().hex[:12]}", amount=amount, currency=currency, provider="direct_invoice")


BILLING_ADAPTERS: dict[str, BillingAdapter] = {
    "stripe": StripeMockAdapter(),
    "fpt_pay": FPTPayMockAdapter(),
    "direct_invoice": DirectInvoiceAdapter(),
}


def get_billing_adapter(provider: str) -> BillingAdapter:
    if provider not in BILLING_ADAPTERS:
        raise ValueError(f"Unknown billing provider: {provider}")
    return BILLING_ADAPTERS[provider]
