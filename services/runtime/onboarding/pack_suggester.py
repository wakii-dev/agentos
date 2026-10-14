"""Pack suggester — suggests vertical and marketplace packs from DataProfile.

Uses keyword matching + entity hints to suggest vertical, then returns
top-K candidate marketplace packs or "create new" recommendation.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger("agentops.onboarding.pack_suggester")

# Vertical keyword mapping
VERTICAL_KEYWORDS: dict[str, list[str]] = {
    "finance": [
        "invoice", "tax", "reconciliation", "payment", "accounting",
        "hoa_don", "thue", "doi_soat", "thanh_toan", "ke_toan",
        "revenue", "expense", "ledger", "debit", "credit",
    ],
    "hr": [
        "employee", "salary", "payroll", "recruitment", "leave",
        "nhan_vien", "luong", "tuyen_dung", "nghi_phep",
        "performance", "attendance", "contract", "benefit",
    ],
    "retail": [
        "product", "order", "inventory", "customer", "sale",
        "san_pham", "don_hang", "ton_kho", "khach_hang", "ban_hang",
        "sku", "warehouse", "promotion", "discount",
    ],
    "manufacturing": [
        "production", "material", "quality", "machine", "batch",
        "san_xuat", "nguyen_lieu", "chat_luong", "may_moc",
        "bom", "routing", "yield", "defect",
    ],
    "cskh": [
        "ticket", "complaint", "support", "feedback", "sla",
        "khieu_nai", "ho_tro", "phan_hoi", "chat", "response_time",
        "escalation", "resolution", "satisfaction",
    ],
}

# Known marketplace packs (simulated registry)
KNOWN_PACKS: list[dict[str, Any]] = [
    {"id": "finance.tax_reconciliation", "name": "Tax Reconciliation", "vertical": "finance", "score": 0.0},
    {"id": "finance.invoice_processing", "name": "Invoice Processing", "vertical": "finance", "score": 0.0},
    {"id": "finance.expense_management", "name": "Expense Management", "vertical": "finance", "score": 0.0},
    {"id": "hr.payroll_processing", "name": "Payroll Processing", "vertical": "hr", "score": 0.0},
    {"id": "hr.recruitment_pipeline", "name": "Recruitment Pipeline", "vertical": "hr", "score": 0.0},
    {"id": "hr.leave_management", "name": "Leave Management", "vertical": "hr", "score": 0.0},
    {"id": "retail.order_fulfillment", "name": "Order Fulfillment", "vertical": "retail", "score": 0.0},
    {"id": "retail.inventory_sync", "name": "Inventory Sync", "vertical": "retail", "score": 0.0},
    {"id": "manufacturing.quality_control", "name": "Quality Control", "vertical": "manufacturing", "score": 0.0},
    {"id": "cskh.ticket_routing", "name": "Ticket Routing", "vertical": "cskh", "score": 0.0},
]


@dataclass
class PackSuggestion:
    vertical: str
    confidence: float
    suggested_packs: list[dict[str, Any]] = field(default_factory=list)
    create_new: bool = False
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "vertical": self.vertical,
            "confidence": self.confidence,
            "suggested_packs": self.suggested_packs,
            "create_new": self.create_new,
            "reason": self.reason,
        }


def _score_vertical(columns: list[dict], entity_hints: list[str], intent: str) -> dict[str, float]:
    """Score each vertical based on column names, entity hints, and business intent."""
    scores: dict[str, float] = {v: 0.0 for v in VERTICAL_KEYWORDS}
    text = " ".join(
        [c.get("name", "").lower() for c in columns]
        + entity_hints
        + [intent.lower()]
    )
    for vertical, keywords in VERTICAL_KEYWORDS.items():
        for kw in keywords:
            if kw in text:
                scores[vertical] += 1.0
    return scores


def suggest_pack(
    profile_dict: dict[str, Any],
    intent: str = "",
    top_k: int = 3,
) -> PackSuggestion:
    """Suggest vertical and marketplace packs from DataProfile + intent.

    Args:
        profile_dict: DataProfile.to_dict() output
        intent: Business intent text from user
        top_k: Number of pack suggestions to return

    Returns:
        PackSuggestion with vertical, confidence, and pack list
    """
    columns = profile_dict.get("columns", [])
    entity_hints = profile_dict.get("entity_hints", [])

    scores = _score_vertical(columns, entity_hints, intent)
    best_vertical = max(scores, key=scores.get)  # type: ignore[arg-type]
    best_score = scores[best_vertical]
    total = sum(scores.values()) or 1.0
    confidence = best_score / total if best_score > 0 else 0.0

    # Filter packs by vertical
    matching_packs = [p.copy() for p in KNOWN_PACKS if p["vertical"] == best_vertical]

    # Score packs by keyword overlap with columns + intent
    text = " ".join([c.get("name", "").lower() for c in columns] + [intent.lower()])
    for pack in matching_packs:
        pack_words = pack["name"].lower().split()
        pack["score"] = sum(1 for w in pack_words if w in text)

    matching_packs.sort(key=lambda p: p["score"], reverse=True)
    top_packs = matching_packs[:top_k]

    # If no good match or confidence too low, recommend creating new
    create_new = confidence < 0.3 or not top_packs or all(p["score"] == 0 for p in top_packs)

    reason = (
        f"Detected vertical '{best_vertical}' with confidence {confidence:.0%}. "
        + (f"Top {len(top_packs)} matching packs found." if not create_new
           else "No strong pack match — recommend creating a custom domain pack.")
    )

    return PackSuggestion(
        vertical=best_vertical if confidence > 0 else "unknown",
        confidence=round(confidence, 3),
        suggested_packs=top_packs,
        create_new=create_new,
        reason=reason,
    )
