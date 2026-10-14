"""Typed, deterministic ER-3 correction overlays at producer output boundaries."""
from __future__ import annotations

import copy
import hashlib
import json
from dataclasses import dataclass
from typing import Any, Mapping, Sequence


class InvalidCorrection(ValueError):
    pass


@dataclass(frozen=True)
class CorrectedStepResult:
    outputs: dict[str, Any]
    op_outputs: dict[str, Any]


def apply_step_corrections(
    *, step_id: str, outputs: Mapping[str, Any], op_outputs: Mapping[str, Any],
    operations: Sequence[Mapping[str, Any]], corrections: Sequence[Mapping[str, Any]],
) -> CorrectedStepResult:
    public = copy.deepcopy(dict(outputs))
    live_ops = dict(op_outputs)
    scoped = [item for item in corrections if item.get("step_id") == step_id]
    for correction in scoped:
        kind = correction.get("kind")
        action = correction.get("action")
        if kind == "field_verification":
            _apply_field(public, correction, action)
        elif kind == "entity_mapping":
            _apply_entity(live_ops, operations, correction, action)
        else:
            raise InvalidCorrection("unknown correction kind")
    return CorrectedStepResult(public, live_ops)


def _apply_field(outputs: dict[str, Any], correction: Mapping[str, Any], action: Any) -> None:
    if action == "defer":
        return
    if action not in {"accept_offered", "provide_value", "mark_unknown"}:
        raise InvalidCorrection("invalid field correction action")
    identity = correction.get("identity")
    field = identity.get("field") if isinstance(identity, Mapping) else None
    name = field.get("name") if isinstance(field, Mapping) else None
    if not isinstance(name, str) or not name:
        raise InvalidCorrection("field correction identity is invalid")
    payload = correction.get("payload")
    if not isinstance(payload, Mapping):
        raise InvalidCorrection("field correction payload is invalid")
    if action in {"accept_offered", "provide_value"} and "value" not in payload:
        raise InvalidCorrection("field correction value is missing")
    value = None if action == "mark_unknown" else payload["value"]
    matches = list(_structured_results(outputs, name))
    if not matches:
        raise InvalidCorrection("field correction target is absent from producer output")
    for result in matches:
        result["data"][name] = value
        result["evidence"][name] = {
            "status": "human_unknown" if action == "mark_unknown" else "human_confirmed",
            "source_span": None,
        }
        validation = result.get("validation")
        if isinstance(validation, dict):
            pending = [item for item in validation.get("unverified_fields", []) if item != name]
            validation["unverified_fields"] = pending
            validation["outcome"] = "partial" if pending else "pass"


def _structured_results(value: Any, field_name: str):
    if isinstance(value, dict):
        if (value.get("content_kind") == "structured_data"
                and isinstance(value.get("data"), dict)
                and isinstance(value.get("evidence"), dict)
                and field_name in value["data"]):
            yield value
        for child in value.values():
            yield from _structured_results(child, field_name)
    elif isinstance(value, list):
        for child in value:
            yield from _structured_results(child, field_name)


def _apply_entity(op_outputs, operations, correction, action) -> None:
    if action in {"keep_separate", "defer"}:
        return
    if action != "map":
        raise InvalidCorrection("invalid entity correction action")
    identity = correction.get("identity")
    entity = identity.get("entity") if isinstance(identity, Mapping) else None
    source_id = entity.get("source_entity_id") if isinstance(entity, Mapping) else None
    payload = correction.get("payload")
    target_id = payload.get("target_entity_id") if isinstance(payload, Mapping) else None
    if not all(isinstance(value, str) and value for value in (source_id, target_id)):
        raise InvalidCorrection("entity mapping identity is invalid")
    matches = 0
    for operation in operations:
        if operation.get("kind") != "reconcile":
            continue
        frame = op_outputs.get(str(operation.get("id") or ""))
        if not hasattr(frame, "iterrows") or "_match" not in frame.columns:
            continue
        key_fields = list((operation.get("params") or {}).get("key") or [])
        indexed = {_entity_id({key: row.get(key) for key in key_fields}): index
                   for index, row in frame.iterrows()}
        if source_id not in indexed or target_id not in indexed:
            continue
        source_index, target_index = indexed[source_id], indexed[target_id]
        source_status = str(frame.at[source_index, "_match"])
        target_status = str(frame.at[target_index, "_match"])
        if {source_status, target_status} != {"missing_left", "missing_right"}:
            raise InvalidCorrection("entity mapping must join complementary unmatched rows")
        for column in frame.columns:
            source_value = frame.at[source_index, column]
            target_value = frame.at[target_index, column]
            if _missing(source_value) and not _missing(target_value):
                frame.at[source_index, column] = target_value
        frame.at[source_index, "_match"] = "match"
        op_outputs[str(operation.get("id") or "")] = frame.drop(index=target_index)
        matches += 1
    if matches != 1:
        raise InvalidCorrection("entity mapping target is absent or ambiguous")


def _entity_id(raw_key: Mapping[str, Any]) -> str:
    encoded = json.dumps(raw_key, sort_keys=True, separators=(",", ":"), default=str).encode()
    return f"entity_{hashlib.sha256(encoded).hexdigest()[:24]}"


def _missing(value: Any) -> bool:
    try:
        import pandas as pd
        return bool(pd.isna(value))
    except (TypeError, ValueError):
        return value is None


__all__ = ["CorrectedStepResult", "InvalidCorrection", "apply_step_corrections"]
