"""Partial matcher: split/merged transactions (1:N, N:1)."""
from __future__ import annotations

from typing import Optional

from ..schemas import BankStatementRow, ErpExportRow, MatchResult


class PartialMatcher:
    """Match bank row to multiple ERP candidates (or vice versa).

    Handles split transactions (1 bank → N ERP) and merged
    transactions (N bank → 1 ERP).
    TBD: Finance confirm grouping rules and sum tolerance.
    """

    def match(
        self, bank_row: BankStatementRow, erp_candidates: list[ErpExportRow]
    ) -> Optional[MatchResult]:
        """Find partial (split/merged) match among ERP candidates.

        Returns MatchResult if a group of ERP rows sums to bank amount.
        """
        raise NotImplementedError(
            "TBD: Finance confirm grouping rules for partial/split matching"
        )
