"""Long Châu COD GSM Reconciliation — Chain configuration.

Reconciles GSM partner COD report (via email) vs Bravo TK 1131003001.
Sources: Email from v.phuongttm33@greensm.com + Bravo TK 1131003001
Output: File [1131003_GSM_0105] (.xlsx), File [chenhlech_ddmmyyyy.xlsx]

Key logic from docx:
- GSM sends daily ZIP via email → extract sheet 'Long Châu'
- Map: Số vận đơn (A), Số đơn hàng OMS (B), GSM tiền (J), Tình trạng (M)
- Bravo: TK 1131003001, filter 'Chỉ lấy chứng từ còn số dư'
- VLOOKUP matching by RSA code across payment rounds (GNL1, GNL2, ...)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class LongChauCODGSMConfig:
    """Configuration for Long Châu COD GSM reconciliation chain."""

    chain_id: str = "longchau_cod_gsm"
    display_name: str = "Long Châu — Đối soát COD Xanh SM"
    domain: str = "longchau"
    config: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.config:
            raise ValueError(
                "LongChauCODGSMConfig requires config dict. "
                "Pass config from workflow step definition."
            )

    def get_rules(self) -> dict:
        """Return config dict provided at construction time."""
        return self.config

    def transform_gsm_email(self, df: Any) -> Any:
        """Transform GSM partner report from email attachment.

        Source: ZIP file from v.phuongttm33@greensm.com
        Sheet: 'Long Châu'
        Columns: Số vận đơn (A), Số đơn hàng OMS/RSA (B), GSM tiền COD (J), Tình trạng (M)

        Raises:
            NotImplementedError: Pending BU confirmation on email extraction logic.
        """
        raise NotImplementedError(
            "TBD: BU confirm — GSM email attachment format, "
            "sheet name 'Long Châu' exact match, column positions"
        )

    def transform_bravo_113(self, df: Any) -> Any:
        """Transform Bravo báo cáo chi tiết tiền đang chuyển TK 1131003001.

        Processing steps from docx:
        - Remove first 6 header rows
        - Remove columns Z-AF
        - Create PS column (R) = Dư cuối Nợ - Dư cuối Có
        - Create GSM THANH TOÁN column (AB) via VLOOKUP
        - Create C/L column (AC) = GSM THANH TOÁN - PS
        - Create GN column (AD) for payment round marking
        - Create Note column (AE) for unmatched RSA codes

        Raises:
            NotImplementedError: Pending BU confirmation on Bravo column positions.
        """
        raise NotImplementedError(
            "TBD: BU confirm — Bravo TK 1131003001 exact column layout "
            "and VLOOKUP logic for multi-round payment matching (GNL1, GNL2...)"
        )

    def reconcile(self, df_gsm: Any, df_bravo: Any) -> Any:
        """Reconcile GSM COD vs Bravo 113 by RSA code.

        Raises:
            NotImplementedError: Pending BU confirmation on multi-round matching.
        """
        raise NotImplementedError(
            "TBD: BU confirm — multi-round payment matching logic "
            "(GNL1, GNL2, ...) and chênh lệch threshold"
        )
