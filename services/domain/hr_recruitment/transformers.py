"""HR Recruitment — Data transformers.

Normalizes candidate data from various ATS formats.
"""
from __future__ import annotations

from typing import Any


def normalize_candidates(
    raw_records: list[dict[str, Any]],
    *,
    column_map: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Normalize raw candidate records to canonical schema.

    Canonical keys: candidate_id, name, email, skills, experience_years,
    salary_expectation, education, applied_position.
    """
    cmap = column_map or {}
    result = []
    for raw in raw_records:
        rec = {}
        for key in (
            "candidate_id", "name", "email", "skills", "experience_years",
            "salary_expectation", "education", "applied_position",
        ):
            source_key = cmap.get(key, key)
            if source_key in raw:
                rec[key] = raw[source_key]
        # Ensure skills is a list
        if isinstance(rec.get("skills"), str):
            rec["skills"] = [s.strip() for s in rec["skills"].split(",")]
        result.append(rec)
    return result
