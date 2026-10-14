"""Long Châu Cash — Anomaly detection.

Detects discrepancies between BCQ Report and Bravo for cash transactions:
- Chênh lệch đơn gom (GOM)
- Chênh lệch thu (Thu)
- Chênh lệch chi (Chi)
- Missing transactions in either source
"""
from __future__ import annotations

from typing import Any


def detect_cash_discrepancies(
    df_report: Any,
    df_bravo: Any,
    *,
    category: str = "all",
    tolerance: float | None = None,
) -> dict[str, Any]:
    """Detect discrepancies between BCQ Report and Bravo for cash.

    Args:
        df_report: Transformed BCQ Report DataFrame.
        df_bravo: Transformed Bravo DataFrame.
        category: One of 'gom', 'thu', 'chi', or 'all'.
        tolerance: Numeric tolerance for amount matching.

    Returns:
        Dict with keys per category: 'report_only', 'bravo_only',
        'amount_mismatch', 'summary'.

    Raises:
        NotImplementedError: Pending BU confirmation on detection rules.
    """
    raise NotImplementedError(
        "TBD: BU confirm — cash discrepancy detection rules "
        "per category (gom/thu/chi) and chênh lệch conditions from docx table"
    )
