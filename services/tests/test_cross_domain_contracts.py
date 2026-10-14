"""Tests for cross-domain inter-domain data contracts."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

import pytest
from pydantic import ValidationError

from services.runtime.cross_domain.contracts import (
    BankTransaction,
    CrossDomainResult,
    EntityRef,
    RevenueLine,
    TaxRecord,
)


class TestEntityRef:
    def test_valid_entity_ref(self) -> None:
        ref = EntityRef(
            entity_type="customer",
            entity_id="CUST-001",
            source_domain="tax_reconciliation",
            tenant_id="tenant_a",
            aliases=["C001", "CUST001"],
        )
        assert ref.entity_type == "customer"
        assert ref.entity_id == "CUST-001"
        assert len(ref.aliases) == 2

    def test_entity_ref_requires_type(self) -> None:
        with pytest.raises(ValidationError):
            EntityRef(entity_type="", entity_id="X", source_domain="d")

    def test_entity_ref_requires_id(self) -> None:
        with pytest.raises(ValidationError):
            EntityRef(entity_type="customer", entity_id="", source_domain="d")

    def test_entity_ref_requires_source_domain(self) -> None:
        with pytest.raises(ValidationError):
            EntityRef(entity_type="customer", entity_id="X", source_domain="")


class TestTaxRecord:
    def test_valid_tax_record(self) -> None:
        ref = EntityRef(entity_type="merchant", entity_id="M1", source_domain="tax")
        rec = TaxRecord(
            entity_ref=ref,
            tax_period="2024-Q1",
            tax_type="VAT",
            declared_amount=Decimal("1000000"),
            actual_amount=Decimal("950000"),
            discrepancy=Decimal("50000"),
        )
        assert rec.status == "pending"
        assert rec.currency == "VND"
        assert rec.discrepancy == Decimal("50000")

    def test_tax_record_requires_period(self) -> None:
        ref = EntityRef(entity_type="merchant", entity_id="M1", source_domain="tax")
        with pytest.raises(ValidationError):
            TaxRecord(
                entity_ref=ref,
                tax_period="",
                tax_type="VAT",
                declared_amount=Decimal("0"),
                actual_amount=Decimal("0"),
            )


class TestBankTransaction:
    def test_valid_bank_transaction(self) -> None:
        ref = EntityRef(entity_type="merchant", entity_id="M1", source_domain="bank")
        txn = BankTransaction(
            entity_ref=ref,
            transaction_id="TXN-001",
            transaction_date=date(2024, 3, 15),
            amount=Decimal("5000000"),
        )
        assert txn.matched is False
        assert txn.currency == "VND"

    def test_bank_transaction_requires_id(self) -> None:
        ref = EntityRef(entity_type="merchant", entity_id="M1", source_domain="bank")
        with pytest.raises(ValidationError):
            BankTransaction(
                entity_ref=ref,
                transaction_id="",
                transaction_date=date(2024, 1, 1),
                amount=Decimal("0"),
            )


class TestRevenueLine:
    def test_valid_revenue_line(self) -> None:
        ref = EntityRef(entity_type="merchant", entity_id="M1", source_domain="revenue")
        line = RevenueLine(
            entity_ref=ref,
            period="2024-03",
            channel="retail",
            gross_revenue=Decimal("10000000"),
            net_revenue=Decimal("8500000"),
        )
        assert line.currency == "VND"
        assert line.channel == "retail"

    def test_revenue_line_requires_period(self) -> None:
        ref = EntityRef(entity_type="merchant", entity_id="M1", source_domain="revenue")
        with pytest.raises(ValidationError):
            RevenueLine(entity_ref=ref, period="")


class TestCrossDomainResult:
    def test_empty_result(self) -> None:
        result = CrossDomainResult()
        assert result.total_records == 0
        assert result.source_domains == []

    def test_result_with_records(self) -> None:
        result = CrossDomainResult(
            source_domains=["tax", "bank"],
            records=[{"a": 1}, {"b": 2}],
            total_records=2,
            entity_refs_resolved=1,
        )
        assert result.total_records == 2
        assert len(result.source_domains) == 2
