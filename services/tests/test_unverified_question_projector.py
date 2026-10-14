from __future__ import annotations

import pandas as pd

from services.runtime.unverified_question_projector import (
    from_grounding, from_reconciliation_frame,
)


def test_grounding_question_is_deterministic_masked_and_typed():
    result = {
        "content_kind": "structured_data",
        "fields": [{"name": "company", "label": "Company", "type": "string"}],
        "evidence": {"company": {"status": "unverified", "offered_value": "Secret",
                                  "reason": "source_quote_mismatch"}},
        "validation": {"unverified_fields": ["company"]},
    }
    first = from_grounding(result, "run:step")
    second = from_grounding(result, "run:step")
    assert first == second
    assert first[0].identity == {"field": {"name": "company", "label": "Company",
                                            "type": "string"}}
    assert first[0].masked_display["offered_value"] == {"display": "***", "masked": True}
    assert "Secret" not in first[0].fingerprint


def test_reconciliation_only_projects_unmatched_rows_with_opaque_identity():
    frame = pd.DataFrame([
        {"merchant": "raw-a", "_match": "missing_right"},
        {"merchant": "raw-c", "_match": "missing_left"},
        {"merchant": "raw-b", "_match": "match"},
    ])
    questions = from_reconciliation_frame(frame, "run:step", ["merchant"])
    assert len(questions) == 2
    assert questions[0].kind == "entity_mapping"
    assert questions[0].identity["entity"]["source_entity_id"].startswith("entity_")
    assert "raw-a" not in str(questions[0].identity)
    assert questions[0].masked_display["candidates"]
    assert questions[0].masked_display["candidates"][0]["masked"] is True
