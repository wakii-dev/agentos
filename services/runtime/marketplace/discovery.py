"""Marketplace discovery — WS 4.2. Featured, top-rated, trending."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any


def get_featured(listings: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return manually curated FPT-featured listings."""
    return [item for item in listings if item.get("fpt_verified") and item.get("status") == "published"]


def get_top_rated(listings: list[dict[str, Any]], min_rating: float = 4.5, min_reviews: int = 5) -> list[dict[str, Any]]:
    """Return top-rated listings."""
    return sorted(
        [item for item in listings if item.get("ratings_avg", 0) >= min_rating and item.get("ratings_count", 0) >= min_reviews and item.get("status") == "published"],
        key=lambda x: x.get("ratings_avg", 0),
        reverse=True,
    )


def get_trending(listings: list[dict[str, Any]], installs: list[dict[str, Any]], days: int = 7) -> list[dict[str, Any]]:
    """Return trending listings by install rate in last N days."""
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    recent_counts: dict[str, int] = {}
    for inst in installs:
        installed_at = inst.get("installed_at")
        if isinstance(installed_at, str):
            installed_at = datetime.fromisoformat(installed_at)
        if installed_at and installed_at >= cutoff:
            lid = inst.get("listing_id", "")
            recent_counts[lid] = recent_counts.get(lid, 0) + 1

    listing_map = {item["id"]: item for item in listings if item.get("status") == "published"}
    trending = []
    for lid, count in sorted(recent_counts.items(), key=lambda x: x[1], reverse=True):
        if lid in listing_map:
            entry = dict(listing_map[lid])
            entry["recent_installs"] = count
            trending.append(entry)
    return trending
