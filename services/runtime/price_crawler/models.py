"""Price-intelligence value objects (W5 T-5.1).

The SHARED CONTRACT for the whole price-intelligence wave: a competitor price
record has EXACTLY these columns — ``{sku, competitor, price, currency, url,
fetched_at}``. Both the MOCK adapter and the live HTTP crawler produce records of
this shape, and the ``fetch_competitor_prices`` activity emits rows with these
keys so the downstream comparator persona (An So Giá) can reconcile our prices
against them. Keep the field NAMES exact — they are a cross-lane contract.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from services.time_utils import utc_now_iso as _utc_now_iso

# The canonical column order for a price record (cross-lane contract). The
# comparator persona + any persisted price table key on these names.
PRICE_RECORD_COLUMNS: tuple[str, ...] = (
    "sku",
    "competitor",
    "price",
    "currency",
    "url",
    "fetched_at",
)


@dataclass(frozen=True)
class PriceRecord:
    """One competitor price observation.

    ``price`` is a float in ``currency`` (ISO-4217, e.g. ``"VND"``). ``fetched_at``
    is an ISO-8601 UTC timestamp string (so the record is trivially JSON-safe for
    the Temporal activity result + the run-detail UI). ``competitor`` is the
    competitor's display name / host (e.g. ``"tiki"``); ``url`` is the source page.
    """

    sku: str
    competitor: str
    price: float
    currency: str = "VND"
    url: str = ""
    fetched_at: str = field(default_factory=_utc_now_iso)

    def to_dict(self) -> dict[str, Any]:
        """Serialise to the contract column dict (stable key order)."""
        return {
            "sku": self.sku,
            "competitor": self.competitor,
            "price": self.price,
            "currency": self.currency,
            "url": self.url,
            "fetched_at": self.fetched_at,
        }


@dataclass(frozen=True)
class PriceTarget:
    """A single thing to fetch a price for: a SKU on a competitor's page.

    ``url`` is the page to crawl; ``competitor`` defaults to the URL's host when
    omitted. ``sku`` is OUR SKU identifier so the downstream comparator can join
    the competitor price to our catalogue row.
    """

    sku: str
    url: str
    competitor: str = ""

    @staticmethod
    def from_obj(obj: Any) -> "PriceTarget":
        """Coerce a loosely-typed target (dict from a spec / API) into a PriceTarget.

        Accepts ``{"sku": ..., "url": ..., "competitor": ...}``. Missing competitor
        is left blank (the connector fills it from the URL host)."""
        if isinstance(obj, PriceTarget):
            return obj
        if isinstance(obj, dict):
            return PriceTarget(
                sku=str(obj.get("sku") or obj.get("product_id") or "").strip(),
                url=str(obj.get("url") or "").strip(),
                competitor=str(obj.get("competitor") or "").strip(),
            )
        raise TypeError(f"cannot coerce {type(obj).__name__} to PriceTarget")
