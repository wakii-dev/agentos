from __future__ import annotations

import pandas as pd
import pytest

from services.runtime.resolution_corrections import (
    InvalidCorrection, apply_step_corrections,
)
from services.runtime.unverified_question_projector import from_reconciliation_frame


def test_field_confirmation_replaces_null_and_removes_unverified_evidence():
    original = {"content_kind": "structured_data", "data": {"company": None},
                "evidence": {"company": {"status": "unverified", "offered_value": "secret"}},
                "validation": {"outcome": "partial", "unverified_fields": ["company"]}}
    result = apply_step_corrections(
        step_id="extract", outputs=original, op_outputs={}, operations=[],
        corrections=[{"step_id": "extract", "kind": "field_verification",
                      "identity": {"field": {"name": "company"}},
                      "action": "provide_value", "payload": {"value": "corrected"}}],
    )
    assert original["data"]["company"] is None
    assert result.outputs["data"]["company"] == "corrected"
    assert result.outputs["evidence"]["company"] == {
        "status": "human_confirmed", "source_span": None,
    }
    assert result.outputs["validation"] == {"outcome": "pass", "unverified_fields": []}


def test_mark_unknown_is_typed_terminal_value_and_defer_is_noop():
    original = {"content_kind": "structured_data", "data": {"x": None},
                "evidence": {"x": {"status": "unverified"}},
                "validation": {"outcome": "partial", "unverified_fields": ["x"]}}
    unknown = apply_step_corrections(
        step_id="s", outputs=original, op_outputs={}, operations=[],
        corrections=[{"step_id": "s", "kind": "field_verification",
                      "identity": {"field": {"name": "x"}},
                      "action": "mark_unknown", "payload": {}}],
    )
    assert unknown.outputs["evidence"]["x"]["status"] == "human_unknown"
    deferred = apply_step_corrections(
        step_id="s", outputs=original, op_outputs={}, operations=[],
        corrections=[{"step_id": "s", "kind": "field_verification",
                      "identity": {}, "action": "defer", "payload": {}}],
    )
    assert deferred.outputs == original


def test_entity_map_combines_complementary_rows_before_projection():
    frame = pd.DataFrame([
        {"key": "LEFT", "amount_left": 10, "amount_right": None, "_match": "missing_right"},
        {"key": "RIGHT", "amount_left": None, "amount_right": 10, "_match": "missing_left"},
    ])
    questions = from_reconciliation_frame(frame, "rev", ["key"])
    source_id = questions[0].identity["entity"]["source_entity_id"]
    target_id = questions[1].identity["entity"]["source_entity_id"]
    corrected = apply_step_corrections(
        step_id="reconcile", outputs={}, op_outputs={"op": frame},
        operations=[{"id": "op", "kind": "reconcile", "params": {"key": ["key"]}}],
        corrections=[{"step_id": "reconcile", "kind": "entity_mapping",
                      "identity": {"entity": {"source_entity_id": source_id}},
                      "action": "map", "payload": {"target_entity_id": target_id}}],
    )
    mapped = corrected.op_outputs["op"]
    assert len(mapped) == 1
    assert mapped.iloc[0]["_match"] == "match"
    assert mapped.iloc[0]["amount_left"] == mapped.iloc[0]["amount_right"] == 10


def test_invalid_or_unresolvable_correction_fails_closed():
    with pytest.raises(InvalidCorrection):
        apply_step_corrections(
            step_id="s", outputs={}, op_outputs={}, operations=[],
            corrections=[{"step_id": "s", "kind": "field_verification",
                          "identity": {}, "action": "provide_value", "payload": {}}],
        )
