"""Bank reconciliation core — BankReconciler ABC and ChainConfig."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field

import pandas as pd

from .schemas import MatchReport


@dataclass
class ChainConfig:
    """Configuration for a matcher chain execution order."""

    rules: list[str] = field(default_factory=list)
    """Ordered list of matcher rule names to apply."""


class BankReconciler(ABC):
    """Abstract base class for bank reconciliation.

    Subclasses implement the full reconciliation pipeline.
    The scaffold raises NotImplementedError — implementation pending
    Finance confirmation of matching thresholds.
    """

    @abstractmethod
    def reconcile(self, bank_df: pd.DataFrame, erp_df: pd.DataFrame) -> MatchReport:
        """Run reconciliation across bank and ERP dataframes.

        Args:
            bank_df: Normalized bank statement data.
            erp_df: Normalized ERP ledger data.

        Returns:
            MatchReport with matched, unmatched_bank, unmatched_erp.
        """
        raise NotImplementedError(
            "TBD: Finance confirm matching thresholds before implementation"
        )
