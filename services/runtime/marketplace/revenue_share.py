"""Marketplace revenue share — WS 4.2. FPT 30% / publisher 70% default."""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

DEFAULT_FPT_SHARE_PCT = Decimal("30")
DEFAULT_PUBLISHER_SHARE_PCT = Decimal("70")


@dataclass
class RevenueShare:
    total: Decimal
    publisher_share: Decimal
    fpt_share: Decimal
    period: str
    listing_id: str


def calculate_revenue_share(
    listing_id: str,
    period: str,
    total_revenue: Decimal,
    fpt_share_pct: Decimal | None = None,
) -> RevenueShare:
    """Calculate revenue split for a listing in a period."""
    fpt_pct = fpt_share_pct if fpt_share_pct is not None else DEFAULT_FPT_SHARE_PCT
    fpt_amount = (total_revenue * fpt_pct / Decimal("100")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    publisher_amount = total_revenue - fpt_amount
    return RevenueShare(total=total_revenue, publisher_share=publisher_amount, fpt_share=fpt_amount, period=period, listing_id=listing_id)


def reconcile_period(
    ledger_entries: list[dict[str, Any]],
    period: str,
    fpt_share_pct: Decimal | None = None,
) -> list[RevenueShare]:
    """Reconcile all listings for a given period."""
    results = []
    for entry in ledger_entries:
        if entry.get("period") != period:
            continue
        total = Decimal(str(entry.get("amount_charged", "0")))
        share = calculate_revenue_share(listing_id=entry.get("listing_id", ""), period=period, total_revenue=total, fpt_share_pct=fpt_share_pct)
        results.append(share)
    return results
