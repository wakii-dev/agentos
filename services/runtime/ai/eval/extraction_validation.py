"""Deterministic Phase-C validation for structured field extraction."""
from __future__ import annotations

from typing import Any

from services.runtime.ai.extraction_contract import validate_raw_result

from .grounding import verify_span


def validate_extraction_result(
    source_text: str,
    result: Any,
    fields: list[dict[str, str]],
) -> dict[str, Any]:
    """Validate, ground and assemble one canonical extraction result.

    ``source_text`` and ``result`` must still be model-visible (redacted).
    Offsets are not accepted from the model; the extract operation derives
    best-effort display provenance after restoration.
    """
    validated = validate_raw_result(result, fields)
    data = validated["data"]
    raw_evidence = validated["evidence"]
    output_data: dict[str, Any] = {}
    output_evidence: dict[str, dict[str, Any]] = {}
    unverified_fields: list[str] = []

    for field in fields:
        name = field["name"]
        value = data[name]
        source_span = raw_evidence[name]["source_span"]
        if value is None:
            output_data[name] = None
            output_evidence[name] = {"status": "empty", "source_span": None}
            continue

        verdict = verify_span(source_text, value, source_span, field["type"])
        if verdict["status"] == "verified":
            output_data[name] = value
            output_evidence[name] = {
                "status": "verified",
                "source_span": source_span,
            }
            continue

        output_data[name] = None
        output_evidence[name] = {
            "status": "unverified",
            "source_span": None,
            "offered_value": value,
            "offered_quote": source_span["quote"],
            "reason": verdict["reason"],
        }
        unverified_fields.append(name)

    return {
        "content_kind": "structured_data",
        # Phase D must not reach back into an extractor skill's config.  Carry the
        # ordered, user-authored display contract across the Phase-C boundary.
        # ``label`` is OPTIONAL in params_extract (operation_kinds.schema.json): a
        # schema-valid field without one displays under its canonical ``name``.
        "fields": [
            {"name": field["name"], "label": field.get("label") or field["name"],
             "type": field["type"]}
            for field in fields
        ],
        "data": output_data,
        "evidence": output_evidence,
        "validation": {
            "outcome": "partial" if unverified_fields else "pass",
            "unverified_fields": unverified_fields,
        },
    }


__all__ = ["validate_extraction_result"]
