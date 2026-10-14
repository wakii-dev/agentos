"""FPTShop chain config for Tax Reconciliation.
Auto-registers into ChainRegistry on import.

Ported from frtai-af/src/frtai_af/workflows/tax_reconciliation/chains/fptshop.py.
"""
from __future__ import annotations

from services.api.config import get_cqt_base_url, get_fptshop_bi_url

from ..core import ChainConfig, ChainRegistry

# FPTShop brand palette — red primary
THEME_FPTSHOP = {
    "name": "fptshop",
    "primary": "E30613",
    "on_primary": "FFFFFF",
    "title": "000000",
    "diff_highlight": "FFD7D7",
}

INVOICE_TYPES_FOR_RESUBMIT = [
    "Hóa đơn giá trị gia tăng",
    "HĐ GTGT kiêm tờ khai hoàn thuế",
    "Hóa đơn GTGT MTT",
]

# Rules previously in rules.json — now inline as platform defaults.
# User config in template step overrides these at runtime.
_FPTSHOP_RULES = {
    "DS_KyHieuHD": {
        "integrated_suffixes": ["MDA", "MDB", "MHA", "MHB", "MSA", "MSB", "TDA", "TDD", "THA", "THH", "TSA", "TSS"],
        "portal_suffixes": ["MDC", "MHC", "MSC", "TDC", "THC", "TSC"],
    },
    "tolerance": {"CL_DT": 100, "CL_VAT": 100, "CL_TT": 100},
    "bi_filters": [
        {"column": "TenSP", "contains_all": ["vật phẩm", "cục nóng"], "action": "exclude"},
    ],
}


class FptShopChain(ChainConfig):
    chain_id = "fptshop"
    display_name = "FPTShop"

    bi_url = get_fptshop_bi_url()
    tax_portal_url = get_cqt_base_url(default="https://hoadondientu.gdt.gov.vn/")

    def get_rules(self, workflow: str, segment: str = "default") -> dict:
        """Return rules for workflow + segment. Inline — no file dependency."""
        if workflow == "tax_reconciliation":
            return _FPTSHOP_RULES
        raise ValueError(
            f"FPTShop does not support workflow '{workflow}'. "
            f"Supported: ['tax_reconciliation']"
        )

    def get_theme(self, workflow: str = "", segment: str = "default") -> dict:
        return THEME_FPTSHOP


# Auto-register on import
ChainRegistry.register(FptShopChain())
