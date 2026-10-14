"""Date-window matcher: Date ± N days + Amount."""
from __future__ import annotations

from typing import Optional

from ..schemas import BankStatementRow, ErpExportRow, MatchResult


class DateWindowMatcher:
    """Match bank row to ERP candidate by amount with date tolerance.

    TBD: Finance confirm N (number of days for date window).
    """

    def match(
        self, bank_row: BankStatementRow, erp_candidates: list[ErpExportRow]
    ) -> Optional[MatchResult]:
        """Find date-window match among ERP candidates.

        Returns MatchResult if amount matches and date is within ± N days.
        """
        raise NotImplementedError(
            "TBD: Finance confirm N days for date-window matching"
        )
