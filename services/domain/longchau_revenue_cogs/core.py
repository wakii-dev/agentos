"""Long Châu Revenue/COGS Reconciliation — Chain configuration.

Reconciles Báo cáo bán hàng (Report FRT) vs Bravo (TK 511 + TK 632).
Sources: report.frt.vn/saleTransactionReport + Bravo TK 511, 632
Output: File [ket_qua_doi_chieu_Exel] (.xlsx)

Key logic from docx:
- Order_Code column: if type=trả hàng → SCT trả, if đơn gom → đơn gom, else order_code
- Revenue: Long Châu → TK 511; vaccine/xn 8-digit → TK 3387; 10-digit → TK 511
- COGS: → TK 632
- Bravo filter: is_data_pos = 1, UType1 for categorization
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class LongChauRevenueCOGSConfig:
    """Configuration for Long Châu revenue/COGS reconciliation chain."""

    chain_id: str = "longchau_revenue_cogs"
    display_name: str = "Long Châu — Đối soát doanh thu giá vốn"
    domain: str = "longchau"
    config: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.config:
            raise ValueError(
                "LongChauRevenueCOGSConfig requires config dict. "
                "Pass config from workflow step definition."
            )

    def get_rules(self) -> dict:
        """Return config dict provided at construction time."""
        return self.config

    def transform_report_sales(self, df: Any) -> Any:
        """Transform Báo cáo bán hàng from Report FRT.

        Creates unified Order_Code column:
        - type=trả hàng → Số chứng từ trả hàng RSA
        - đơn gom → Số DH Gom
        - else → Số đơn bán hàng RSA

        Group by: Order_Code, Ngày → sum(Thành Tiền Trước VAT, Tổng Giá Vốn Trước VAT)

        Raises:
            NotImplementedError: Pending BU confirmation on type detection logic.
        """
        raise NotImplementedError(
            "TBD: BU confirm — exact logic for detecting đơn gom vs trả hàng vs bán thường, "
            "and column names in Report export"
        )

    def transform_bravo_511_632(self, df: Any) -> Any:
        """Transform Bravo bảng kê chứng từ TK 511 + 632.

        Filters: is_data_pos = 1
        UType1=1 → đơn gom (CreditAmount)
        UType1=2 → đơn bán không gom (CreditAmount)
        UType1=0 → đơn trả hàng (DebitAmount)

        Columns: Ngày, DocNoRSA, CreditAmount, DebitAmount

        Raises:
            NotImplementedError: Pending BU confirmation on Bravo column mapping.
        """
        raise NotImplementedError(
            "TBD: BU confirm — Bravo TK 511/632 column names "
            "(DocNoRSA, CreditAmount, DebitAmount, UType1, is_data_pos)"
        )

    def reconcile(self, df_report: Any, df_bravo: Any) -> Any:
        """Reconcile Report sales vs Bravo 511/632.

        Raises:
            NotImplementedError: Pending BU confirmation on matching and tolerance.
        """
        raise NotImplementedError(
            "TBD: BU confirm — matching key (Order_Code vs DocNoRSA) "
            "and tolerance for revenue/COGS comparison"
        )
