"""Long Châu Cash Reconciliation (BRV/BCQ) — Chain configuration.

Reconciles Báo cáo quỹ (Report) vs Bravo bảng kê chứng từ theo TK.
Frequency: 2-3 times/week.
Sources: report.frt.vn/fafFundReport + Bravo
Output: File [Lech_GOM] sheet CL_GOM, File [Lech_Thu] sheet CL_Thu, File [Lech_Chi] sheet CL_Chi

Key logic from docx:
- SCT column creation: if type=trả hàng → SCT trả, if đơn gom → đơn gom, else order_code
- Three separate reconciliation outputs: GOM, Thu, Chi
- Business rules BR-04: Quy tắc lọc dữ liệu nội bộ
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class LongChauCashConfig:
    """Configuration for Long Châu cash (BRV/BCQ) reconciliation chain."""

    chain_id: str = "longchau_cash"
    display_name: str = "Long Châu — Đối soát tiền mặt BRV/BCQ"
    domain: str = "longchau"
    config: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.config:
            raise ValueError(
                "LongChauCashConfig requires config dict. "
                "Pass config from workflow step definition."
            )

    def get_rules(self) -> dict:
        """Return config dict provided at construction time."""
        return self.config

    def transform_report_bcq(self, df: Any) -> Any:
        """Transform Báo cáo quỹ from Report FRT.

        Creates SCT column with rules:
        - type=trả hàng → SCT trả
        - đơn gom → đơn gom code
        - else → order_code

        Raises:
            NotImplementedError: Pending BU confirmation on SCT creation rules.
        """
        raise NotImplementedError(
            "TBD: BU confirm — exact SCT column creation rules "
            "and type detection logic for cash transactions"
        )

    def transform_bravo(self, df: Any) -> Any:
        """Transform Bravo bảng kê chứng từ theo tài khoản.

        Applies BR-04 filter rules for internal data.

        Raises:
            NotImplementedError: Pending BU confirmation on BR-04 filter details.
        """
        raise NotImplementedError(
            "TBD: BU confirm — BR-04 filter rules for Bravo data "
            "and exact TK accounts for cash reconciliation"
        )

    def reconcile_gom(self, df_report: Any, df_bravo: Any) -> Any:
        """Reconcile đơn gom between Report and Bravo.

        Output: File [Lech_GOM] sheet CL_GOM.

        Raises:
            NotImplementedError: Pending BU confirmation on GOM matching logic.
        """
        raise NotImplementedError(
            "TBD: BU confirm — đơn gom matching key and tolerance"
        )

    def reconcile_thu(self, df_report: Any, df_bravo: Any) -> Any:
        """Reconcile thu (income) transactions between Report and Bravo.

        Output: File [Lech_Thu] sheet CL_Thu.

        Raises:
            NotImplementedError: Pending BU confirmation on Thu matching logic.
        """
        raise NotImplementedError(
            "TBD: BU confirm — thu transaction matching key and tolerance"
        )

    def reconcile_chi(self, df_report: Any, df_bravo: Any) -> Any:
        """Reconcile chi (expense) transactions between Report and Bravo.

        Output: File [Lech_Chi] sheet CL_Chi.

        Raises:
            NotImplementedError: Pending BU confirmation on Chi matching logic.
        """
        raise NotImplementedError(
            "TBD: BU confirm — chi transaction matching key and tolerance"
        )
