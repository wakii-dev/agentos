"""Reference-only matcher: matching reference, allow date drift."""
from __future__ import annotations

from typing import Optional

from ..schemas import BankStatementRow, ErpExportRow, MatchResult


class ReferenceMatcher:
    """Match bank row to ERP candidate by reference number only.

    Allows date drift within a configurable window.
    TBD: Finance confirm allowed drift days.
    """

    def match(
        self, bank_row: BankStatementRow, erp_candidates: list[ErpExportRow]
    ) -> Optional[MatchResult]:
        """Find reference-only match among ERP candidates.

        Returns MatchResult if reference matches within allowed date drift.
        """
        raise NotImplementedError(
            "TBD: Finance confirm allowed date drift days for reference-only matching"
        )
