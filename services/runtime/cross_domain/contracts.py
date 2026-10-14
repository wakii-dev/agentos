"""Inter-domain data contracts — typed Pydantic models for cross-domain data exchange.

Each contract is versioned and validated. Domains produce/consume these contracts
to ensure type-safe data flow across domain boundaries.
"""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field


CONTRACT_VERSION = "1.0.0"


class EntityRef(BaseModel):
    """Cross-domain identity reference — resolves entities across domain boundaries."""

    entity_type: Annotated[str, Field(min_length=1, description="Type: customer, merchant, employee, etc.")]
    entity_id: Annotated[str, Field(min_length=1, description="Primary identifier in source domain")]
    source_domain: Annotated[str, Field(min_length=1, description="Domain that owns this entity")]
    tenant_id: Annotated[str, Field(default="", description="Tenant scope for multi-tenant isolation")]
    aliases: Annotated[list[str], Field(default_factory=list, description="Alternative IDs in other domains")]


class TaxRecord(BaseModel):
    """Tax record contract — output from tax_reconciliation domain."""

    contract_version: str = CONTRACT_VERSION
    entity_ref: EntityRef
    tax_period: Annotated[str, Field(min_length=1, description="Tax period (e.g. 2024-Q1)")]
    tax_type: Annotated[str, Field(min_length=1, description="VAT, CIT, PIT, etc.")]
    declared_amount: Decimal
    actual_amount: Decimal
    discrepancy: Decimal = Decimal("0")
    currency: str = "VND"
    status: Literal["matched", "discrepancy", "pending", "error"] = "pending"
    source_invoices: list[str] = Field(default_factory=list)
    recorded_at: datetime | None = None


class BankTransaction(BaseModel):
    """Bank transaction contract — output from bank_reconciliation domain."""

    contract_version: str = CONTRACT_VERSION
    entity_ref: EntityRef
    transaction_id: Annotated[str, Field(min_length=1)]
    transaction_date: date
    amount: Decimal
    currency: str = "VND"
    counterparty: str = ""
    reference: str = ""
    matched: bool = False
    match_confidence: float = 0.0
    bank_code: str = ""


class RevenueLine(BaseModel):
    """Revenue line contract — output from revenue aggregation domains."""

    contract_version: str = CONTRACT_VERSION
    entity_ref: EntityRef
    period: Annotated[str, Field(min_length=1, description="Revenue period")]
    channel: str = ""
    gross_revenue: Decimal = Decimal("0")
    net_revenue: Decimal = Decimal("0")
    cogs: Decimal = Decimal("0")
    margin: Decimal = Decimal("0")
    line_items: int = 0
    currency: str = "VND"


class CrossDomainResult(BaseModel):
    """Aggregated result from a cross-domain step."""

    contract_version: str = CONTRACT_VERSION
    source_domains: list[str] = Field(default_factory=list)
    records: list[dict[str, Any]] = Field(default_factory=list)
    entity_refs_resolved: int = 0
    total_records: int = 0
    errors: list[str] = Field(default_factory=list)
