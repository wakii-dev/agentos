"""Exact matcher: Date + Amount + Reference Number."""
from __future__ import annotations

from typing import Optional

from ..schemas import BankStatementRow, ErpExportRow, MatchResult


class ExactMatcher:
    """Match bank row to ERP candidate by exact date, amount, and reference.

    No tolerance — all three fields must match exactly.
    """

    def match(
        self, bank_row: BankStatementRow, erp_candidates: list[ErpExportRow]
    ) -> Optional[MatchResult]:
        """Find exact match among ERP candidates.

        Returns MatchResult if found, None otherwise.
        """
        raise NotImplementedError(
            "TBD: Finance confirm exact matching implementation"
        )
