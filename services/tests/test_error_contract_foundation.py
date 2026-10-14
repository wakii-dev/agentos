from __future__ import annotations

import json
import asyncio
import logging
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from services.api.error_handlers import register_error_handlers
from services.api.error_models import ErrorContext, ErrorLocation, ProblemDetail, ValidationIssue
from services.api.error_registry import ERROR_REGISTRY, build_error_registry
from services.api.errors import AppException, canonical_errors
from services.api import routes_workflows


def _app() -> FastAPI:
    app = FastAPI()
    register_error_handlers(app)

    @app.get("/canonical")
    async def canonical() -> None:
        raise AppException(
            "INVALID_CRON_EXPRESSION",
            detail="Biểu thức lịch chạy không đúng định dạng cron.",
            detail_en="The schedule expression is not a valid cron expression.",
            resolution="Nhập lại lịch theo định dạng gồm 5 phần.",
            resolution_en="Enter a valid five-part cron expression.",
            location=ErrorLocation(scope="workflow_schedule", field="cron_expression"),
            context=ErrorContext(
                phase_label="Cấu hình lịch chạy",
                step_name="Cập nhật lịch chạy",
                step_task="Thiết lập thời điểm quy trình tự động bắt đầu.",
            ),
            context_en=ErrorContext(
                phase_label="Schedule configuration",
                step_name="Update schedule",
                step_task="Set when the workflow starts automatically.",
            ),
        )

    @app.get("/legacy")
    async def legacy() -> None:
        raise HTTPException(422, {"error": "OLD_ERROR", "fields": {"name": "required"}})

    @app.get("/unexpected")
    async def unexpected() -> None:
        raise RuntimeError("database password must never reach the client")

    return app


def test_canonical_error_is_rfc9457_problem_detail() -> None:
    response = TestClient(_app()).get("/canonical", headers={"Accept-Language": "vi"})

    assert response.status_code == 422
    assert response.headers["content-type"].startswith("application/problem+json")
    body = response.json()
    assert body["type"] == "/problems/invalid-cron-expression"
    assert body["code"] == "INVALID_CRON_EXPRESSION"
    assert body["category"] == "validation"
    assert body["location"]["field"] == "cron_expression"
    assert body["context"]["step_task"] == "Thiết lập thời điểm quy trình tự động bắt đầu."
    assert body["resolution"]["detail"] == "Nhập lại lịch theo định dạng gồm 5 phần."
    assert body["trace_id"] == response.headers["x-trace-id"]


def test_canonical_error_log_contains_searchable_trace_without_user_detail(caplog) -> None:
    with caplog.at_level(logging.INFO, logger="services.api.error_handlers"):
        response = TestClient(_app()).get("/canonical")

    trace_id = response.json()["trace_id"]
    records = [record.getMessage() for record in caplog.records]
    assert any(trace_id in message and "INVALID_CRON_EXPRESSION" in message
               for message in records)
    assert all("five-part cron" not in message for message in records)


def test_legacy_http_error_keeps_existing_wire_shape() -> None:
    response = TestClient(_app()).get("/legacy")
    assert response.status_code == 422
    assert response.json() == {"detail": {"error": "OLD_ERROR", "fields": {"name": "required"}}}


def test_canonical_error_localizes_all_message_context_in_english() -> None:
    response = TestClient(_app()).get("/canonical", headers={"Accept-Language": "en-US"})
    body = response.json()
    assert body["title"] == "Invalid cron expression"
    assert body["detail"] == "The schedule expression is not a valid cron expression."
    assert body["context"]["phase_label"] == "Schedule configuration"
    assert body["context"]["step_task"] == "Set when the workflow starts automatically."
    assert body["resolution"]["detail"] == "Enter a valid five-part cron expression."


def test_unexpected_error_is_safe_and_traceable() -> None:
    response = TestClient(_app(), raise_server_exceptions=False).get("/unexpected")
    body = response.json()
    assert response.status_code == 500
    assert body["code"] == "INTERNAL_ERROR"
    assert "password" not in json.dumps(body)
    assert body["trace_id"] == response.headers["x-trace-id"]


def test_registry_contains_every_frozen_seed() -> None:
    contract_path = Path(__file__).parents[2] / "docs/specs/structured-error-contract-v1.json"
    contract = json.loads(contract_path.read_text(encoding="utf-8"))
    for seed in contract["registry_seed"]:
        definition = ERROR_REGISTRY[seed["code"]]
        assert definition.problem_type == seed["type"]
        assert definition.category.value == seed["category"]
        assert definition.status == seed["default_status"]
        assert definition.retryable == seed["retryable"]
        assert definition.title_vi == seed["safe_title_vi"]
        assert definition.title_en == seed["safe_title_en"]
        assert definition.data_classification.value == "user_safe"
        assert definition.safe_detail_policy.value == "caller_classified"


def test_registry_and_route_markers_reject_duplicate_or_unknown_codes() -> None:
    definition = ERROR_REGISTRY["VALIDATION_ERROR"]
    try:
        build_error_registry((definition, definition))
    except RuntimeError:
        pass
    else:
        raise AssertionError("duplicate registry code must fail")

    try:
        canonical_errors("NOT_REGISTERED")
    except ValueError:
        pass
    else:
        raise AssertionError("canonical route marker must reject unknown codes")


def test_problem_model_supports_typed_homogeneous_validation_issues() -> None:
    problem = ProblemDetail(
        type="/problems/validation-error", title="Invalid", status=422,
        detail="Two fields are invalid.", instance="/problem-instances/trace-1",
        code="VALIDATION_ERROR", category="validation", retryable=False,
        trace_id="trace-1",
        errors=[ValidationIssue(code="FIELD_REQUIRED", detail="Name is required.",
                                pointer="/name")],
    )
    assert problem.errors and problem.errors[0].pointer == "/name"


def test_schedule_proof_flow_raises_canonical_context(monkeypatch) -> None:
    monkeypatch.setattr(routes_workflows, "_get_store", lambda: object())

    try:
        asyncio.run(routes_workflows.update_schedule(
            "workflow-1",
            routes_workflows.ScheduleUpdateBody(cron_expression="not a cron"),
            p=None,  # type: ignore[arg-type]
        ))
    except AppException as exc:
        assert exc.definition.code == "INVALID_CRON_EXPRESSION"
        assert exc.location.scope == "workflow_schedule"
        assert exc.location.field == "cron_expression"
        assert exc.context.step_name
        assert exc.context.step_task
        assert exc.resolution.detail
    else:
        raise AssertionError("invalid cron must raise AppException")


def test_schedule_create_proof_flow_uses_same_canonical_error(monkeypatch) -> None:
    monkeypatch.setattr(routes_workflows, "_get_store", lambda: object())

    try:
        asyncio.run(routes_workflows.create_schedule(
            "workflow-1",
            routes_workflows.ScheduleCreateBody(cron_expression="not a cron"),
            p=None,  # type: ignore[arg-type]
        ))
    except AppException as exc:
        assert exc.definition.code == "INVALID_CRON_EXPRESSION"
        assert exc.location.resource_id == "workflow-1"
        assert exc.resolution.detail
    else:
        raise AssertionError("invalid cron must raise AppException")


def test_natural_language_schedule_error_has_owning_field_and_resolution() -> None:
    error = routes_workflows._invalid_natural_language_schedule_error("workflow-1")

    assert error.definition.code == "INVALID_SCHEDULE"
    assert error.location.scope == "workflow_schedule"
    assert error.location.resource_id == "workflow-1"
    assert error.location.field == "schedule"
    assert error.context.step_name == "Chỉnh sửa lịch chạy"
    assert "mỗi ngày lúc 8 giờ sáng" in error.resolution.detail


def test_enabling_schedule_fails_loud_when_temporal_create_fails() -> None:
    class FailingClient:
        async def create_schedule(self, schedule_id, schedule):
            raise RuntimeError("temporal unavailable")

    schedule = {
        "id": "schedule-1",
        "timezone": "Asia/Ho_Chi_Minh",
        "default_inputs": {},
        "temporal_schedule_id": None,
    }

    try:
        asyncio.run(routes_workflows._reconcile_temporal_mode_change(
            FailingClient(), "workflow-1", schedule,
            want_enabled=True, new_cron="0 8 * * *",
        ))
    except AppException as exc:
        assert exc.definition.code == "DEPENDENCY_UNAVAILABLE"
        assert exc.location.field == "schedule"
        assert exc.definition.retryable is True
    else:
        raise AssertionError("Temporal create failure must not report schedule success")


def test_proof_routes_declare_their_canonical_contract() -> None:
    assert routes_workflows.create_schedule.__canonical_error_codes__ == {
        "INVALID_CRON_EXPRESSION", "SCHEDULE_CONFLICT", "DEPENDENCY_UNAVAILABLE",
    }
    assert routes_workflows.update_schedule.__canonical_error_codes__ == {
        "INVALID_CRON_EXPRESSION", "INVALID_SCHEDULE", "DEPENDENCY_UNAVAILABLE",
    }
