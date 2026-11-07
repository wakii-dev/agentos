"""Deterministic Phase-C validation for structured field extraction."""
from __future__ import annotations

from typing import Any

from services.runtime.ai.extraction_contract import validate_raw_result

from .grounding import ground_value_in_source, verify_span


#: Field confidence is DETERMINISTIC (factory S2a, spec digital-worker-factory R-8): a value
#: verified against its verbatim quote scores 1.0, an empty or unverified field 0.0. The
#: model's self-reported confidence is never read (rules §0: reliability from the harness).
VERIFIED_CONFIDENCE = 1.0
ROUTE_HUMAN, ROUTE_AUTO = "human", "auto"


def review_fields(evidence: dict[str, dict[str, Any]], review: dict[str, Any]) -> dict:
    """``{confidence, review}`` of a validated extraction under the op's ``review`` param:
    a ``required`` field below ``min_confidence`` routes the document to a person. A
    required name that is not an extracted field fails loud (a typo would silently
    never route)."""
    from services.runtime.operations.base import OperationError

    threshold = float(review["min_confidence"])
    required = [str(name) for name in review["required"]]
    unknown = [name for name in required if name not in evidence]
    if unknown:
        raise OperationError(f"review.required {unknown} không phải trường trích xuất",
                             kind="extract")
    confidence = {name: VERIFIED_CONFIDENCE if ev.get("status") == "verified" else 0.0
                  for name, ev in evidence.items()}
    below = [name for name in required if confidence[name] < threshold]
    return {"confidence": confidence,
            "review": {"min_confidence": threshold, "required": required, "below": below,
                       "route": ROUTE_HUMAN if below else ROUTE_AUTO}}


def validate_extraction_result(
    source_text: str,
    result: Any,
    fields: list[dict[str, str]],
    review: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Validate, ground and assemble one canonical extraction result.

    ``source_text`` and ``result`` must still be model-visible (redacted).
    Offsets are not accepted from the model; the extract operation derives
    best-effort display provenance after restoration. With ``review`` (the op's
    optional param) the result also carries per-field ``confidence`` and the
    ``review`` routing (:func:`review_fields`).
    """
    validated = validate_raw_result(result, fields, source_text=source_text)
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
        if verdict["status"] != "verified":
            # R-6: the model's quote failed, but the value may be in the source verbatim;
            # ground it there (never trust the quote). Absent value ⇒ stays unverified.
            recovered = ground_value_in_source(source_text, value, field["type"])
            if recovered is not None:
                source_span, verdict = recovered, {"status": "verified", "reason": ""}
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

    out = {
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
    if review:
        out.update(review_fields(output_evidence, review))
    return out


__all__ = ["ROUTE_AUTO", "ROUTE_HUMAN", "VERIFIED_CONFIDENCE", "review_fields",
           "validate_extraction_result"]
