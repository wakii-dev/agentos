"""Bank reconciliation Pydantic schemas."""
from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from pydantic import BaseModel, Field


class BankStatementRow(BaseModel):
    """A single transaction from a bank statement."""

    txn_date: date
    amount: Decimal
    currency: str = "VND"
    reference: str = ""
    description: str = ""
    balance: Optional[Decimal] = None
    txn_id: str = ""


class ErpExportRow(BaseModel):
    """A single entry from the ERP/accounting ledger export."""

    post_date: date
    amount: Decimal
    currency: str = "VND"
    reference: str = ""
    description: str = ""
    voucher_id: str = ""
    account_code: str = ""


class MatchResult(BaseModel):
    """Result of matching a bank row to one or more ERP rows."""

    bank_row: BankStatementRow
    erp_rows: list[ErpExportRow] = Field(default_factory=list)
    rule_name: str
    confidence: float = 1.0
    matched_at: Optional[datetime] = None


class MatchReport(BaseModel):
    """Full reconciliation report output."""

    matched: list[MatchResult] = Field(default_factory=list)
    unmatched_bank: list[BankStatementRow] = Field(default_factory=list)
    unmatched_erp: list[ErpExportRow] = Field(default_factory=list)
    summary: dict = Field(default_factory=dict)
