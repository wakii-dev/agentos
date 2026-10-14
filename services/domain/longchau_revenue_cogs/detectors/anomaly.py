"""Long Châu Revenue/COGS — Anomaly detection.

Detects discrepancies between Report bán hàng and Bravo TK 511/632:
- Report có Bravo không có
- Bravo có Report không có
- Chênh lệch doanh thu (TK 511)
- Chênh lệch giá vốn (TK 632)
"""
from __future__ import annotations

from typing import Any


def detect_revenue_cogs_discrepancies(
    df_report: Any,
    df_bravo: Any,
    *,
    tolerance: float | None = None,
) -> dict[str, Any]:
    """Detect discrepancies between Report sales and Bravo 511/632.

    Args:
        df_report: Transformed Report bán hàng DataFrame.
        df_bravo: Transformed Bravo TK 511/632 DataFrame.
        tolerance: Numeric tolerance for amount matching.

    Returns:
        Dict with keys: 'report_only', 'bravo_only', 'revenue_mismatch',
        'cogs_mismatch', 'summary'.

    Raises:
        NotImplementedError: Pending BU confirmation on matching logic.
    """
    raise NotImplementedError(
        "TBD: BU confirm — matching key (Order_Code vs DocNoRSA) "
        "and separate tolerance for revenue vs COGS"
    )
