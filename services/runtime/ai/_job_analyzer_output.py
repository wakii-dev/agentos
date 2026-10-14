"""Deterministic normalization at the requirement analyzer output boundary."""

from __future__ import annotations

from typing import Any

from .spec_inputs import _is_generated_source


_EMPTY_ARRAY_FIELDS = (
    "human_gates", "decision_points", "data_sources", "business_rules",
    "clarification_needed", "detailed_operations",
)


def normalize_analysis_output(analysis: dict[str, Any]) -> tuple[dict[str, Any], int]:
    """Drop output-only delivery metadata from inputs without guessing output intent.

    Only an unambiguously external input authorizes removing output-only
    metadata. A missing/invalid role or downstream generated-source marker may
    describe an output, so leave it for validation.
    """
    normalized = {**analysis}
    for key in _EMPTY_ARRAY_FIELDS:
        normalized.setdefault(key, [])

    sources = normalized.get("data_sources")
    if not isinstance(sources, list):
        return normalized, 0

    dropped = 0
    normalized_sources = []
    for source in sources:
        if (
            isinstance(source, dict)
            and source.get("role") == "input"
            and not _is_generated_source(source)
            and "channel" in source
        ):
            normalized_sources.append({key: value for key, value in source.items() if key != "channel"})
            dropped += 1
        else:
            normalized_sources.append(source)
    normalized["data_sources"] = normalized_sources
    return normalized, dropped
