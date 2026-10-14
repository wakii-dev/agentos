"""Long Châu Tax Reconciliation — Chain configuration.

Reconciles CQT (tax authority) e-invoices vs internal sales report (Report FRT).
Sources: report.frt.vn + hoadondientu.gdt.gov.vn
Output: Discrepancy report between BCBH and Thuế.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class LongChauTaxConfig:
    """Configuration for Long Châu tax reconciliation chain."""

    chain_id: str = "longchau_tax"
    display_name: str = "Long Châu — Đối soát thuế"
    domain: str = "longchau"
    config: dict = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.config:
            raise ValueError(
                "LongChauTaxConfig requires config dict. "
                "Pass config from workflow step definition."
            )

    def get_rules(self) -> dict:
        """Return config dict provided at construction time."""
        return self.config

    def transform_report(self, df: Any) -> Any:
        """Transform Report FRT sales data.

        Extracts: Ngày, Số hóa đơn, Ký hiệu hóa đơn, Số tiền trước VAT, Tiền VAT.
        Groups by: Ngày, Ký hiệu hóa đơn, Số hóa đơn → sum(Tiền trước VAT, Tiền VAT).

        Raises:
            NotImplementedError: Pending BU confirmation on exact column names and filter rules.
        """
        raise NotImplementedError(
            "TBD: BU confirm — exact column names for Report FRT export "
            "(Ngày, Số hóa đơn, Ký hiệu hóa đơn, Số tiền trước VAT, Tiền VAT)"
        )

    def transform_cqt(self, df: Any) -> Any:
        """Transform CQT tax authority data (Bảng kê bán ra Thuế).

        Source: hoadondientu.gdt.gov.vn — DANH SÁCH HÓA ĐƠN export.

        Raises:
            NotImplementedError: Pending BU confirmation on CQT column mapping.
        """
        raise NotImplementedError(
            "TBD: BU confirm — CQT export column mapping for Long Châu "
            "(differs from FPTShop CQT format?)"
        )

    def reconcile(self, df_report: Any, df_cqt: Any) -> Any:
        """Reconcile Report vs CQT via pivot + compare.

        Logic per docx: Group by (Ngày, Ký hiệu HD, Số HD) → compare totals.
        Flag: Thuế có BCBH không có, BCBH có Thuế không có.

        Raises:
            NotImplementedError: Pending BU confirmation on tolerance thresholds.
        """
        raise NotImplementedError(
            "TBD: BU confirm — tolerance thresholds for matching "
            "and exact pivot grouping columns"
        )
