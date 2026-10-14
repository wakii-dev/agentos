"""Fuzzy matcher: Date + Amount + fuzzy Description similarity."""
from __future__ import annotations

from typing import Optional

from ..schemas import BankStatementRow, ErpExportRow, MatchResult


class FuzzyMatcher:
    """Match bank row to ERP candidate by date, amount, and fuzzy description.

    TBD: Finance confirm fuzzy similarity threshold (e.g. 0.8).
    """

    def match(
        self, bank_row: BankStatementRow, erp_candidates: list[ErpExportRow]
    ) -> Optional[MatchResult]:
        """Find fuzzy match among ERP candidates.

        Returns MatchResult if description similarity exceeds threshold.
        """
        raise NotImplementedError(
            "TBD: Finance confirm fuzzy description similarity threshold"
        )
