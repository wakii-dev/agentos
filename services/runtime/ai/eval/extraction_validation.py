"""Deterministic Phase-C validation for structured field extraction."""
from __future__ import annotations

from collections import Counter
from typing import Any, Mapping, Sequence

from services.runtime.ai.extraction_contract import (
    CODE_TYPE,
    ENUM_TYPE,
    EXTRACTION_DEMOTED,
    EXTRACTION_SPAN_RECOVERED,
    matches_pattern,
    validate_raw_result,
)

from .grounding import cross_check_span, ground_value_in_source, normalize_code, verify_span


#: Field confidence is DETERMINISTIC (factory S2a, spec digital-worker-factory R-8): a value
#: verified against its verbatim quote scores 1.0, an empty or unverified field 0.0. The
#: model's self-reported confidence is never read (rules §0: reliability from the harness).
VERIFIED_CONFIDENCE = 1.0
ROUTE_HUMAN, ROUTE_AUTO = "human", "auto"
#: ``evidence[name]["source"]`` of an EMPTY code filled by :func:`promoted_code` (R-5b): a
#: tile read of the image, or a candidate found in the OCR text. A model read has no source.
BAND_READ = "band_read"
OCR_TEXT = "ocr_text"
#: Reason of a code read on an image that no second source confirms (ocr-core-quality R-5).
CODE_CROSSCHECK = "code_crosscheck"
#: Reason of a value whose shape breaks its field's ``pattern`` (ocr-core-quality R-11).
SHAPE = "shape"
#: Machine reasons decided here: the read value is not grounded in a quote, so the human
#: gets ``offered_value`` (+ ``read_value``) and the quote recovery below never applies —
#: a wrong-shaped value printed verbatim in the source is still the wrong field (R-11).
_SOURCE_REASONS = frozenset({"enum", "cross_check", CODE_CROSSCHECK, SHAPE})


def promoted_code(field: dict[str, Any], reads: Sequence[str], candidates: Sequence[str],
                  cross_text: str | None = None) -> str | None:
    """R-5 extension: the value of a ``code`` field the WHOLE-image read left EMPTY, or
    ``None``. A re-read becomes the value only when it equals, after ``normalize_code``, a
    candidate (c) that matches the field's OWN ``pattern`` — two sources agree on the
    number AND the field's shape says the number belongs to this field. The re-reads are
    the tile reads (b) and, for an EMPTY field only (B 2026-12-09), the OCR text of the
    image: a candidate of the field's shape found in ``cross_text`` as a whole token
    (:func:`cross_check_span`, the same code match as every quote) counts as one read. No
    ``pattern`` ⇒ never promoted (two sources agreeing on a number do not say which field
    it is); reads agreeing with two different candidates ⇒ ambiguous, never."""
    if field.get("type") != CODE_TYPE or field.get("pattern") is None:
        return None
    shaped = [c for c in candidates if isinstance(c, str) and matches_pattern(field, c)]
    allowed = {normalize_code(c) for c in shaped}
    text_reads = [c for c in shaped if cross_check_span(cross_text, c, CODE_TYPE) is not None]
    hits = [r for r in (*reads, *text_reads)
            if isinstance(r, str) and normalize_code(r) in allowed]
    if len({normalize_code(r) for r in hits}) != 1:
        return None
    return hits[0]


def code_verdict(value: str, reads: Sequence[str], candidates: Sequence[str]
                 ) -> tuple[bool, str | None]:
    """``(verified, read_value)`` of a code read on an image (R-5): verified when the
    whole-image read (a) equals, after ``normalize_code``, a tile re-read (b) or a
    deterministic candidate (c). Otherwise ``read_value`` is the other source's value —
    the most frequent tile read that differs from (a) — or ``None`` (nothing else read)."""
    mine = normalize_code(value)
    if mine and (mine in {normalize_code(r) for r in reads}
                 or mine in {normalize_code(c) for c in candidates}):
        return True, None
    others = Counter(r for r in reads if normalize_code(r) and normalize_code(r) != mine)
    return False, (others.most_common(1)[0][0] if others else None)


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
    fields: list[dict[str, Any]],
    review: dict[str, Any] | None = None,
    *,
    cross_text: str | None = None,
    image_input: bool = False,
    code_reads: Mapping[str, Sequence[str]] | None = None,
    code_candidates: Sequence[str] = (),
) -> dict[str, Any]:
    """Validate, ground and assemble one canonical extraction result.

    ``source_text`` and ``result`` must still be model-visible (redacted).
    Offsets are not accepted from the model; the extract operation derives
    best-effort display provenance after restoration. With ``review`` (the op's
    optional param) the result also carries per-field ``confidence`` and the
    ``review`` routing (:func:`review_fields`).

    Spec document-image-read: an ``enum`` field is verified by membership in its
    ``options`` (R-2); a ``cross_check`` field only when :func:`cross_check_span` finds
    its value in ``cross_text``, an independent read of the same document (R-3) — a
    mismatch keeps the value read in ``evidence.read_value`` for a person, reason
    ``cross_check``. ``image_input``: the values were read on an image, so
    ``source_text`` is the independent text (``cross_text`` or empty) for every other
    field.

    Spec ocr-core-quality R-5 (replaces R-3 for a ``code`` on an image): a ``code`` field
    read on an image is verified only by :func:`code_verdict` — ``code_reads`` (source (b),
    ``{name: [tile reads]}``) or ``code_candidates`` (source (c)); ``cross_text`` (OCR of the
    same model) only places the display quote. A mismatch is unverified, reason
    ``code_crosscheck``, with ``offered_value`` and ``read_value`` (the other source). A
    ``code`` field the whole-image read left empty takes a tile read, or a candidate found
    in ``cross_text``, only through :func:`promoted_code`.

    R-11: a field with a ``pattern`` whose value does not match it is unverified, reason
    ``shape`` (value null, ``offered_value`` kept, no ``read_value``), before any other
    verdict — text or image input alike.
    """
    validated = validate_raw_result(result, fields, source_text=source_text,
                                    image_input=image_input)
    data = validated["data"]
    raw_evidence = validated["evidence"]
    output_data: dict[str, Any] = {}
    output_evidence: dict[str, dict[str, Any]] = {}
    unverified_fields: list[str] = []

    for field in fields:
        name = field["name"]
        value = data[name]
        source_span = raw_evidence[name]["source_span"]
        recovered_from = None  # how an EMPTY code was filled (R-5b), kept as provenance
        if value is None and image_input:
            band_reads = (code_reads or {}).get(name, ())
            value = promoted_code(field, band_reads, code_candidates, cross_text)
            if value is not None:  # verified below by the one code verdict (a read == (c))
                by_band = normalize_code(value) in {normalize_code(r) for r in band_reads
                                                    if isinstance(r, str)}
                recovered_from = BAND_READ if by_band else OCR_TEXT
                EXTRACTION_SPAN_RECOVERED.labels(f"code_{recovered_from}").inc()
        if value is None:
            output_data[name] = None
            output_evidence[name] = {"status": "empty", "source_span": None}
            continue

        read_value = value
        if not matches_pattern(field, value):
            # R-11, before every other verdict: a value of the wrong shape is not this
            # field's value, whichever source would confirm the characters.
            verdict, source_span = {"status": "unverified", "reason": SHAPE}, None
            EXTRACTION_DEMOTED.labels(SHAPE).inc()
        elif image_input and field["type"] == CODE_TYPE:
            verified, read_value = code_verdict(value, (code_reads or {}).get(name, ()),
                                                code_candidates)
            source_span = cross_check_span(cross_text, value, CODE_TYPE) if verified else None
            verdict = ({"status": "verified", "reason": ""} if verified
                       else {"status": "unverified", "reason": CODE_CROSSCHECK})
        elif field["type"] == ENUM_TYPE:
            verdict = ({"status": "verified", "reason": ""} if value in field["options"]
                       else {"status": "unverified", "reason": "enum"})
            source_span = None  # a label is proved by its options, never by a quote
        elif field.get("cross_check"):
            source_span = cross_check_span(cross_text, value, field["type"])
            verdict = ({"status": "verified", "reason": ""} if source_span is not None
                       else {"status": "unverified", "reason": "cross_check"})
        else:
            verdict = verify_span(source_text, value, source_span, field["type"])
        if verdict["status"] != "verified" and verdict["reason"] not in _SOURCE_REASONS:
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
            if recovered_from is not None:
                output_evidence[name]["source"] = recovered_from
            continue

        output_data[name] = None
        offered = raw_evidence[name]["source_span"]
        output_evidence[name] = {
            "status": "unverified",
            "source_span": None,
            "offered_value": value,
            "offered_quote": offered.get("quote") if isinstance(offered, dict) else None,
            "reason": verdict["reason"],
        }
        if verdict["reason"] in ("cross_check", CODE_CROSSCHECK):
            output_evidence[name]["read_value"] = read_value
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


__all__ = ["BAND_READ", "CODE_CROSSCHECK", "OCR_TEXT", "ROUTE_AUTO", "ROUTE_HUMAN", "SHAPE",
           "VERIFIED_CONFIDENCE", "code_verdict", "promoted_code", "review_fields",
           "validate_extraction_result"]
