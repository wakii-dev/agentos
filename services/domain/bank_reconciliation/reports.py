"""Bank reconciliation report generation."""
from __future__ import annotations

from pathlib import Path

from .schemas import MatchReport


def write_reports(match_report: MatchReport, workspace: str | Path) -> list[str]:
    """Write reconciliation reports to workspace directory.

    Produces 3 report files:
    - matched.xlsx — all matched transaction pairs
    - unmatched_bank.xlsx — bank transactions with no ERP match
    - unmatched_erp.xlsx — ERP entries with no bank match

    Returns list of file paths written.
    """
    raise NotImplementedError(
        "TBD: Finance confirm report format and required columns"
    )
