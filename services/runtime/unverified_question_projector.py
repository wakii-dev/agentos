"""Deterministic, data-agnostic ER-3 question projection."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any, Mapping


@dataclass(frozen=True)
class ProjectedQuestion:
    question_id: str
    fingerprint: str
    kind: str
    identity: Mapping[str, Any]
    masked_display: Mapping[str, Any]
    offered_payload: Mapping[str, Any] | None
    reason_code: str
    allowed_actions: tuple[str, ...]


def _hash(value: Any) -> str:
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), default=str).encode()
    return hashlib.sha256(encoded).hexdigest()


def _question(kind: str, source_revision: str, identity: Mapping[str, Any], **kwargs: Any):
    fingerprint = _hash({"source_revision": source_revision, "kind": kind,
                         "identity": identity})
    return ProjectedQuestion(f"q_{fingerprint[:24]}", fingerprint, kind, identity, **kwargs)


def from_grounding(result: Mapping[str, Any], source_revision: str) -> list[ProjectedQuestion]:
    fields = {item.get("name"): item for item in result.get("fields", [])
              if isinstance(item, dict) and item.get("name")}
    evidence = result.get("evidence") if isinstance(result.get("evidence"), dict) else {}
    questions = []
    for name in sorted(result.get("validation", {}).get("unverified_fields", [])):
        item = evidence.get(name) if isinstance(evidence.get(name), dict) else {}
        field = fields.get(name, {"name": name, "label": name, "type": "string"})
        questions.append(_question(
            "field_verification", source_revision, {"field": {
                "name": name, "label": field.get("label", name),
                "type": field.get("type", "string")}},
            masked_display={"offered_value": {"display": "***", "masked": True}},
            offered_payload={"value": item.get("offered_value")},
            reason_code=_grounding_reason_code(item.get("reason")),
            allowed_actions=("accept_offered", "provide_value", "mark_unknown", "defer"),
        ))
    return questions


def _grounding_reason_code(reason: Any) -> str:
    """Collapse diagnostic prose to a bounded, non-PII public vocabulary."""
    text = str(reason or "").casefold()
    if "không hợp lệ" in text:
        return "invalid_source_quote"
    if "không tồn tại" in text:
        return "quote_not_in_source"
    if "không tương ứng" in text or "mismatch" in text:
        return "source_quote_mismatch"
    return "unverified"


def from_reconciliation_frame(frame: Any, source_revision: str,
                              key_fields: list[str]) -> list[ProjectedQuestion]:
    if not hasattr(frame, "iterrows") or "_match" not in frame.columns:
        return []
    questions = []
    unmatched = frame[frame["_match"].isin(("missing_left", "missing_right"))]
    entities = []
    for _, candidate_row in unmatched.iterrows():
        candidate_key = {key: candidate_row.get(key) for key in key_fields}
        entities.append({
            "entity_id": f"entity_{_hash(candidate_key)[:24]}",
            "status": str(candidate_row.get("_match")),
        })
    for _, row in unmatched.iterrows():
        raw_key = {key: row.get(key) for key in key_fields}
        source_entity_id = f"entity_{_hash(raw_key)[:24]}"
        source_status = str(row.get("_match"))
        candidates = [
            {"entity_id": item["entity_id"], "display": "***", "masked": True}
            for item in entities if item["status"] != source_status
        ]
        identity = {"entity": {"source_entity_id": source_entity_id,
                               "candidates": [item["entity_id"] for item in candidates]}}
        questions.append(_question(
            "entity_mapping", source_revision, identity,
            masked_display={"entity": {"display": "***", "masked": True},
                            "candidates": candidates},
            offered_payload={"source_key": raw_key},
            reason_code=str(row.get("_match")),
            allowed_actions=("map", "keep_separate", "defer"),
        ))
    return questions


__all__ = ["ProjectedQuestion", "from_grounding", "from_reconciliation_frame"]
