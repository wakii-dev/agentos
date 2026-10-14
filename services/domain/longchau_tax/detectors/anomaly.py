"""Long Châu Tax — Anomaly detection.

Detects discrepancies between Report (BCBH) and CQT (Thuế):
- Thuế có BCBH không có: HD xuất tay hoặc BCBH thiếu
- BCBH có Thuế không có: HD có lỗi cần kiểm tra
"""
from __future__ import annotations

from typing import Any


def detect_tax_discrepancies(
    df_report: Any,
    df_cqt: Any,
    *,
    tolerance: float | None = None,
) -> dict[str, Any]:
    """Detect discrepancies between Report and CQT datasets.

    Args:
        df_report: Transformed Report FRT DataFrame.
        df_cqt: Transformed CQT DataFrame.
        tolerance: Numeric tolerance for amount matching.

    Returns:
        Dict with keys: 'cqt_only', 'report_only', 'amount_mismatch', 'summary'.

    Raises:
        NotImplementedError: Pending BU confirmation on matching keys and thresholds.
    """
    raise NotImplementedError(
        "TBD: BU confirm — matching key columns (Số HD + Ký hiệu HD?) "
        "and tolerance thresholds for amount comparison"
    )
