"""HR Performance — Data transformers.

Normalizes performance review data from various HRIS formats.
"""
from __future__ import annotations

from typing import Any


def normalize_reviews(
    raw_records: list[dict[str, Any]],
    *,
    column_map: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Normalize raw performance review records to canonical schema.

    Canonical keys: employee_id, employee_name, manager_id, department,
    self_rating, manager_rating, goals_count, peer_review_count, period.
    """
    cmap = column_map or {}
    result = []
    for raw in raw_records:
        rec = {}
        for key in (
            "employee_id", "employee_name", "manager_id", "department",
            "self_rating", "manager_rating", "goals_count",
            "peer_review_count", "period",
        ):
            source_key = cmap.get(key, key)
            if source_key in raw:
                rec[key] = raw[source_key]
        result.append(rec)
    return result
