"""Manual matcher: operator-asserted match with reason."""
from __future__ import annotations

from typing import Optional

from ..schemas import BankStatementRow, ErpExportRow, MatchResult


class ManualMatcher:
    """Operator-asserted match — human explicitly pairs bank row with ERP row.

    Requires a reason/justification string from the operator.
    """

    def match(
        self, bank_row: BankStatementRow, erp_candidates: list[ErpExportRow]
    ) -> Optional[MatchResult]:
        """Record a manual match asserted by operator.

        Returns MatchResult with rule_name='manual' and operator reason.
        """
        raise NotImplementedError(
            "TBD: Finance confirm manual match workflow and required fields"
        )
