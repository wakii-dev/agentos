"""Long Châu E-wallet Reconciliation — Chain configuration.

Reconciles Báo cáo quỹ (Report FRT) vs Bravo (Bảng kê chứng từ TK 1131004001).
Sources: report.frt.vn/fafFundReport + Bravo TK 1131004001
Output: File [ket_qua_doi_chieu_Vi] (.xlsx)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class LongChauEwalletConfig:
    """Configuration for Long Châu e-wallet reconciliation chain."""

    chain_id: str = "longchau_ewallet"
    display_name: str = "Long Châu — Đối soát ví điện tử"
    domain: str = "longchau"
    config: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.config:
            raise ValueError(
                "LongChauEwalletConfig requires config dict. "
                "Pass config from workflow step definition."
            )

    def get_rules(self) -> dict:
        """Return config dict provided at construction time."""
        return self.config

    def transform_report_quy(self, df: Any) -> Any:
        """Transform Báo cáo quỹ from Report FRT.

        Filters:
        - Loại giao dịch: Thu only (exclude Zalopay auto-debit)
        - Phương thức thanh toán: 'Ví điện tử'
        - Phương thức 'Chuyển khoản' + Ngân hàng 'Acc Zalopay' → treat as e-wallet

        Columns needed: Ngày, Số đơn bán hàng RSA, Số tiền, Phương thức thanh toán.

        Raises:
            NotImplementedError: Pending BU confirmation on filter logic details.
        """
        raise NotImplementedError(
            "TBD: BU confirm — exact filter rules for Báo cáo quỹ "
            "(Zalopay auto-debit exclusion logic, 'Chuyển khoản' + 'Acc Zalopay' mapping)"
        )

    def transform_bravo(self, df: Any) -> Any:
        """Transform Bravo bảng kê chứng từ TK 1131004001.

        Filters: Remove rows without RSA order number (manual entries).
        Columns needed: Ngày, Số chứng từ RSA, Số tiền Nợ.

        Raises:
            NotImplementedError: Pending BU confirmation on Bravo column names.
        """
        raise NotImplementedError(
            "TBD: BU confirm — Bravo export column names for TK 1131004001 "
            "and exact filter for removing manual entries"
        )

    def reconcile(self, df_report: Any, df_bravo: Any) -> Any:
        """Reconcile Report quỹ vs Bravo by RSA order number.

        Raises:
            NotImplementedError: Pending BU confirmation on matching logic.
        """
        raise NotImplementedError(
            "TBD: BU confirm — matching key (Số đơn RSA vs Số chứng từ RSA) "
            "and tolerance for amount comparison"
        )
