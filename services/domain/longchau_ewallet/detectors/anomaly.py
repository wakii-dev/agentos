"""Long Châu E-wallet — Anomaly detection.

Detects discrepancies between Báo cáo quỹ (Report) and Bravo TK 1131004001:
- Report có Bravo không có
- Bravo có Report không có
- Chênh lệch số tiền
"""
from __future__ import annotations

from typing import Any


def detect_ewallet_discrepancies(
    df_report: Any,
    df_bravo: Any,
    *,
    tolerance: float | None = None,
) -> dict[str, Any]:
    """Detect discrepancies between Report quỹ and Bravo e-wallet data.

    Args:
        df_report: Transformed Report quỹ DataFrame.
        df_bravo: Transformed Bravo TK 1131004001 DataFrame.
        tolerance: Numeric tolerance for amount matching.

    Returns:
        Dict with keys: 'report_only', 'bravo_only', 'amount_mismatch', 'summary'.

    Raises:
        NotImplementedError: Pending BU confirmation on matching logic.
    """
    raise NotImplementedError(
        "TBD: BU confirm — matching key (Số đơn RSA) "
        "and tolerance thresholds for e-wallet reconciliation"
    )
