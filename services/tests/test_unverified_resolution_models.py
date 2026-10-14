import pytest
from pydantic import ValidationError

from services.api.unverified_resolution_models import AnswersRequest
from services.api.routes_runs import RunExecutionOptions


def test_run_opt_in_is_default_off_and_explicit():
    assert RunExecutionOptions().unverified_resolution is False
    enabled = RunExecutionOptions(
        reconciliation_projection=True, unverified_resolution=True
    )
    assert enabled.model_dump() == {
        "reconciliation_projection": True, "unverified_resolution": True,
    }


def test_answer_union_requires_typed_action_payload():
    request = AnswersRequest.model_validate({
        "idempotency_key": "opaque-key-123",
        "answers": [{
            "question_id": "q1", "question_version": 2,
            "action": "map", "target_entity_id": "entity-7",
        }],
    })
    assert request.answers[0].action == "map"


def test_unknown_action_is_rejected():
    with pytest.raises(ValidationError):
        AnswersRequest.model_validate({
            "idempotency_key": "opaque-key-123",
            "answers": [{"question_id": "q1", "question_version": 1,
                         "action": "free_text", "value": "do anything"}],
        })


def test_action_specific_required_field_is_rejected_atomically():
    with pytest.raises(ValidationError):
        AnswersRequest.model_validate({
            "idempotency_key": "opaque-key-123",
            "answers": [{"question_id": "q1", "question_version": 1, "action": "map"}],
        })


def test_duplicate_question_is_rejected():
    with pytest.raises(ValidationError, match="each question_id at most once"):
        AnswersRequest.model_validate({
            "idempotency_key": "opaque-key-123",
            "answers": [
                {"question_id": "q1", "question_version": 1, "action": "defer"},
                {"question_id": "q1", "question_version": 1, "action": "mark_unknown"},
            ],
        })
