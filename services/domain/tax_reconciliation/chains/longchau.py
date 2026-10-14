"""LongChau chain config for Tax Reconciliation.
Auto-registers into ChainRegistry on import.

Ported from frtai-af/src/frtai_af/workflows/tax_reconciliation/chains/longchau.py.

Long Chau has 2 segments:
  - pharmacy (nha thuoc) — also fallback for 'default'
  - vaccine (vaccine center)
"""
from __future__ import annotations

import json
from pathlib import Path

from services.api.config import get_cqt_base_url, get_longchau_bi_url

from ..core import ChainConfig, ChainRegistry

_RULES_DIR = Path(__file__).parent / "longchau_rules"

# Long Chau brand palettes
THEME_LONGCHAU_PHARMACY = {
    "name": "longchau-pharmacy",
    "primary": "00A651",
    "on_primary": "FFFFFF",
    "title": "00471B",
    "diff_highlight": "D9F2D9",
}

THEME_LONGCHAU_VACCINE = {
    "name": "longchau-vaccine",
    "primary": "00B0F0",
    "on_primary": "FFFFFF",
    "title": "003E5C",
    "diff_highlight": "D6EEFF",
}

THEME_LONGCHAU_LAB = {
    "name": "longchau-lab",
    "primary": "7030A0",
    "on_primary": "FFFFFF",
    "title": "3B1561",
    "diff_highlight": "EADCF5",
}

INVOICE_TYPES_FOR_RESUBMIT = [
    "Hóa đơn giá trị gia tăng",
    "HĐ GTGT kiêm tờ khai hoàn thuế",
    "Hóa đơn GTGT MTT",
]

_SEGMENT_FILES = {
    "pharmacy": "pharmacy.json",
    "vaccine": "vaccine.json",
}


class LongChauChain(ChainConfig):
    chain_id = "longchau"
    display_name = "Long Châu"

    bi_url = get_longchau_bi_url()
    tax_portal_url = get_cqt_base_url(default="https://hoadondientu.gdt.gov.vn/")

    def get_rules(self, workflow: str, segment: str = "default") -> dict:
        """Return rules JSON for workflow + segment.

        'default' segment falls back to 'pharmacy' (core LC business).
        """
        if workflow != "tax_reconciliation":
            raise ValueError(
                f"Long Chau does not support workflow '{workflow}'. "
                f"Supported: ['tax_reconciliation']"
            )
        seg = "pharmacy" if segment == "default" else segment
        if seg not in _SEGMENT_FILES:
            raise ValueError(
                f"Long Chau does not support segment '{segment}' for '{workflow}'. "
                f"Supported: {list(_SEGMENT_FILES.keys())} (or 'default' -> pharmacy)"
            )
        return json.loads((_RULES_DIR / _SEGMENT_FILES[seg]).read_text(encoding="utf-8"))

    def get_theme(self, workflow: str = "", segment: str = "default") -> dict:
        seg = "pharmacy" if segment == "default" else segment
        themes = {
            "pharmacy": THEME_LONGCHAU_PHARMACY,
            "vaccine": THEME_LONGCHAU_VACCINE,
            "lab": THEME_LONGCHAU_LAB,
        }
        return themes.get(seg, THEME_LONGCHAU_PHARMACY)


# Auto-register on import
ChainRegistry.register(LongChauChain())
