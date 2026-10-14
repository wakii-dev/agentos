"""Long Châu COD GSM — Anomaly detection.

Detects discrepancies between GSM partner COD report and Bravo TK 1131003:
- Hóa đơn lủng (thiếu số) — gap detection
- Chênh lệch COD amount vs Bravo PS
- RSA codes in Bravo not found in GSM report
"""
from __future__ import annotations

from typing import Any


def detect_cod_gsm_discrepancies(
    df_gsm: Any,
    df_bravo: Any,
    *,
    tolerance: float | None = None,
) -> dict[str, Any]:
    """Detect discrepancies between GSM COD and Bravo 113.

    Args:
        df_gsm: Transformed GSM partner DataFrame.
        df_bravo: Transformed Bravo TK 1131003 DataFrame.
        tolerance: Numeric tolerance for amount matching.

    Returns:
        Dict with keys: 'gsm_only', 'bravo_only', 'amount_mismatch',
        'missing_sequence', 'summary'.

    Raises:
        NotImplementedError: Pending BU confirmation on gap detection logic.
    """
    raise NotImplementedError(
        "TBD: BU confirm — gap detection logic for 'hóa đơn lủng' "
        "and matching key (RSA code) across payment rounds"
    )
