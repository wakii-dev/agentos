"""Slice 3 backend contract tests — runtime operations vertical.

Tests each migrated branch in runs/schedule routes produces:
  - application/problem+json content-type
  - registered code, category, HTTP status
  - trace_id present and matching X-Trace-Id header
  - no raw internal strings (no exception message, no stack trace)
  - exact location/context/resolution shape

Uses minimal FastAPI test app with only the error boundary registered —
no PostgreSQL required. Domain exceptions are raised directly.
"""
from __future__ import annotations

import json

from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.api.error_handlers import register_error_handlers
from services.api.error_registry import ERROR_REGISTRY
from services.api.errors import workflow_problem


def _app() -> FastAPI:
    app = FastAPI()
    register_error_handlers(app)

    # ── Run start errors ─────────────────────────────────────────────────

    @app.get("/runs/not-runnable")
    async def run_not_runnable() -> None:
        raise workflow_problem(
            "RUN_NOT_RUNNABLE",
            detail="Quy trình này không có bước thực thi — hãy tạo lại đội.",
            detail_en="This workflow has no executable steps — recreate the team.",
            resolution="Mở lại quy trình trong Tạo đội và kích hoạt lại.",
            resolution_en="Reopen the workflow in Team creation and activate again.",
            scope="run", phase="start",
            phase_label="Khởi chạy", phase_label_en="Run start",
            step_name="Kiểm tra quy trình", step_name_en="Workflow check",
            step_task="Xác minh quy trình có bước chạy được.",
            step_task_en="Verify the workflow has executable steps.",
            resource_id="wf-123",
        )

    @app.get("/runs/invalid-date-range")
    async def invalid_date_range() -> None:
        raise workflow_problem(
            "INVALID_DATE_RANGE",
            detail="Ngày bắt đầu 2026-12-01 lớn hơn ngày kết thúc 2026-11-01.",
            detail_en="Start date 2026-12-01 is after end date 2026-11-01.",
            resolution="Ngày bắt đầu phải trước hoặc bằng ngày kết thúc.",
            resolution_en="The start date must be before or equal to the end date.",
            scope="run", phase="start",
            phase_label="Khởi chạy", phase_label_en="Run start",
            step_name="Kiểm tra tham số", step_name_en="Parameter check",
            step_task="Xác minh khoảng thời gian hợp lệ.",
            step_task_en="Verify the date range is valid.",
            resource_id="wf-123",
        )

    @app.get("/runs/session-expired")
    async def session_expired() -> None:
        raise workflow_problem(
            "SESSION_EXPIRED",
            detail="Phiên đăng nhập đã hết hạn: sess_abc123.",
            detail_en="The following login sessions have expired: sess_abc123.",
            resolution="Mở trang Phiên đăng nhập, đăng nhập lại, rồi thử chạy lại.",
            resolution_en="Open the Sessions page, log in again, then retry the run.",
            scope="run", phase="start",
            phase_label="Khởi chạy", phase_label_en="Run start",
            step_name="Kiểm tra phiên", step_name_en="Session check",
            step_task="Xác minh phiên đăng nhập cổng còn hiệu lực.",
            step_task_en="Verify the portal login session is still valid.",
            resource_id="wf-123",
        )

    @app.get("/runs/session-required")
    async def session_required() -> None:
        raise workflow_problem(
            "SESSION_REQUIRED",
            detail="Một hoặc nhiều phiên đăng nhập cần thiết chưa sẵn sàng.",
            detail_en="One or more required login sessions are not available.",
            resolution="Đăng nhập vào các cổng được liệt kê, rồi thử chạy lại.",
            resolution_en="Log in to the listed portals, then retry the run.",
            scope="run", phase="start",
            phase_label="Khởi chạy", phase_label_en="Run start",
            step_name="Kiểm tra phiên", step_name_en="Session check",
            step_task="Xác minh phiên đăng nhập cổng đã sẵn sàng.",
            step_task_en="Verify the portal login sessions are ready.",
            resource_id="wf-123",
        )

    @app.get("/runs/cancel-invalid-state")
    async def cancel_invalid_state() -> None:
        raise workflow_problem(
            "CANCEL_INVALID_STATE",
            detail="Không thể hủy lượt chạy đang ở trạng thái 'succeeded'.",
            detail_en="Cannot cancel a run in status 'succeeded'.",
            resolution="Chỉ có thể hủy lượt chạy đang chạy hoặc đang chờ phê duyệt.",
            resolution_en="Only 'running' or 'awaiting_approval' runs can be cancelled.",
            scope="run", phase="cancel",
            phase_label="Hủy lượt chạy", phase_label_en="Cancel run",
            step_name="Kiểm tra trạng thái", step_name_en="Status check",
            step_task="Xác minh lượt chạy có thể hủy.",
            step_task_en="Verify the run can be cancelled.",
            resource_id="run-456",
        )

    @app.get("/runs/temporal-unavailable")
    async def temporal_unavailable() -> None:
        raise workflow_problem(
            "DEPENDENCY_UNAVAILABLE",
            detail="Dịch vụ thực thi durable (Temporal) không khả dụng.",
            detail_en="The durable execution engine (Temporal) is unavailable.",
            resolution="Thử lại sau. Nếu lỗi tiếp diễn, liên hệ quản trị viên.",
            resolution_en="Try again later. If the problem continues, contact an administrator.",
            scope="run", phase="start",
            phase_label="Khởi chạy", phase_label_en="Run start",
            step_name="Kết nối Temporal", step_name_en="Temporal connection",
            step_task="Khởi chạy workflow durable.",
            step_task_en="Start the durable workflow.",
            resource_id="wf-123",
        )

    # ── Schedule errors ──────────────────────────────────────────────────

    @app.get("/schedule/conflict")
    async def schedule_conflict() -> None:
        raise workflow_problem(
            "SCHEDULE_CONFLICT",
            detail="Quy trình này đã có lịch chạy đang hoạt động.",
            detail_en="This workflow already has an active schedule.",
            resolution="Vô hiệu hóa hoặc xóa lịch chạy hiện tại trước khi tạo lịch mới.",
            resolution_en="Disable or delete the current schedule before creating a new one.",
            scope="workflow_schedule", phase="schedule_config",
            phase_label="Cấu hình lịch chạy", phase_label_en="Schedule configuration",
            step_name="Tạo lịch chạy", step_name_en="Create schedule",
            step_task="Thiết lập thời điểm quy trình tự động bắt đầu.",
            step_task_en="Set when the workflow starts automatically.",
            resource_id="wf-789",
        )

    @app.get("/schedule/invalid-timezone")
    async def invalid_timezone() -> None:
        raise workflow_problem(
            "INVALID_TIMEZONE",
            detail="Múi giờ 'Mars/Olympus' không hợp lệ.",
            detail_en="The timezone 'Mars/Olympus' is not valid.",
            resolution="Nhập tên múi giờ hợp lệ, ví dụ: Asia/Ho_Chi_Minh, UTC.",
            resolution_en="Enter a valid timezone name, for example: Asia/Ho_Chi_Minh, UTC.",
            scope="workflow_schedule", phase="schedule_config",
            phase_label="Cấu hình lịch chạy", phase_label_en="Schedule configuration",
            step_name="Xem trước lịch chạy", step_name_en="Preview schedule",
            step_task="Xác minh múi giờ hợp lệ.",
            step_task_en="Verify the timezone is valid.",
            resource_id="wf-789", field="timezone",
        )

    return app


_client = TestClient(_app())


# ── Helpers ──────────────────────────────────────────────────────────────────

def _assert_canonical(response, *, code: str, status: int) -> dict:
    assert response.status_code == status, f"Expected {status}, got {response.status_code}"
    assert response.headers["content-type"].startswith("application/problem+json")
    body = response.json()
    assert body["code"] == code
    assert body["type"] == f"/problems/{ERROR_REGISTRY[code].slug}"
    assert body["category"] == ERROR_REGISTRY[code].category.value
    assert body["status"] == status
    assert body["retryable"] == ERROR_REGISTRY[code].retryable
    assert "trace_id" in body and body["trace_id"]
    assert body["trace_id"] == response.headers.get("x-trace-id")
    assert "resolution" in body and body["resolution"]["detail"]
    assert "location" in body and body["location"]["scope"]
    assert "context" in body and body["context"]["phase_label"]
    return body


def _assert_no_internals(body: dict) -> None:
    raw = json.dumps(body)
    for forbidden in ("Traceback", "raise ", "Exception at", "password", "SELECT "):
        assert forbidden not in raw, f"Internal detail leaked: {forbidden}"


# ── Run start tests ───────────────────────────────────────────────────────────

def test_run_not_runnable_is_canonical_422() -> None:
    r = _client.get("/runs/not-runnable")
    body = _assert_canonical(r, code="RUN_NOT_RUNNABLE", status=422)
    assert body["location"]["phase"] == "start"
    assert body["retryable"] is False
    _assert_no_internals(body)


def test_invalid_date_range_is_canonical_422() -> None:
    r = _client.get("/runs/invalid-date-range")
    body = _assert_canonical(r, code="INVALID_DATE_RANGE", status=422)
    assert body["location"]["phase"] == "start"
    assert body["location"]["scope"] == "run"
    _assert_no_internals(body)


def test_session_expired_is_canonical_409() -> None:
    r = _client.get("/runs/session-expired")
    body = _assert_canonical(r, code="SESSION_EXPIRED", status=409)
    assert body["location"]["phase"] == "start"
    assert body["retryable"] is False
    assert "Phiên" in body["detail"] or "sess" in body["detail"]
    _assert_no_internals(body)


def test_session_expired_en_locale() -> None:
    r = _client.get("/runs/session-expired", headers={"Accept-Language": "en"})
    body = r.json()
    assert body["title"] == "The login session has expired"


def test_session_required_is_canonical_409() -> None:
    r = _client.get("/runs/session-required")
    body = _assert_canonical(r, code="SESSION_REQUIRED", status=409)
    assert body["location"]["phase"] == "start"
    _assert_no_internals(body)


def test_cancel_invalid_state_is_canonical_409() -> None:
    r = _client.get("/runs/cancel-invalid-state")
    body = _assert_canonical(r, code="CANCEL_INVALID_STATE", status=409)
    assert body["location"]["phase"] == "cancel"
    assert body["retryable"] is False
    _assert_no_internals(body)


def test_temporal_unavailable_run_is_retryable_503() -> None:
    r = _client.get("/runs/temporal-unavailable")
    body = _assert_canonical(r, code="DEPENDENCY_UNAVAILABLE", status=503)
    assert body["retryable"] is True
    _assert_no_internals(body)


# ── Schedule tests ────────────────────────────────────────────────────────────

def test_schedule_conflict_is_canonical_409() -> None:
    r = _client.get("/schedule/conflict")
    body = _assert_canonical(r, code="SCHEDULE_CONFLICT", status=409)
    assert body["location"]["scope"] == "workflow_schedule"
    assert body["retryable"] is False
    _assert_no_internals(body)


def test_invalid_timezone_is_canonical_422() -> None:
    r = _client.get("/schedule/invalid-timezone")
    body = _assert_canonical(r, code="INVALID_TIMEZONE", status=422)
    assert body["location"]["field"] == "timezone"
    assert "Mars" in body["detail"] or "Olympus" in body["detail"]
    _assert_no_internals(body)


# ── Registry integrity ────────────────────────────────────────────────────────

def test_slice3_registry_codes_all_registered() -> None:
    for code in (
        "SESSION_EXPIRED", "SESSION_REQUIRED", "RUN_NOT_RUNNABLE",
        "INVALID_DATE_RANGE", "CANCEL_INVALID_STATE", "INVALID_TIMEZONE",
        "SCHEDULE_CONFLICT",
    ):
        assert code in ERROR_REGISTRY, f"Missing registry entry: {code}"


def test_slice3_new_codes_have_correct_statuses() -> None:
    assert ERROR_REGISTRY["SESSION_EXPIRED"].status == 409
    assert ERROR_REGISTRY["SESSION_REQUIRED"].status == 409
    assert ERROR_REGISTRY["RUN_NOT_RUNNABLE"].status == 422
    assert ERROR_REGISTRY["INVALID_DATE_RANGE"].status == 422
    assert ERROR_REGISTRY["CANCEL_INVALID_STATE"].status == 409
    assert ERROR_REGISTRY["INVALID_TIMEZONE"].status == 422
    assert ERROR_REGISTRY["SCHEDULE_CONFLICT"].status == 409
    # None of these are retryable (user-correctable)
    for code in ("SESSION_EXPIRED", "SESSION_REQUIRED", "RUN_NOT_RUNNABLE",
                 "INVALID_DATE_RANGE", "CANCEL_INVALID_STATE",
                 "INVALID_TIMEZONE", "SCHEDULE_CONFLICT"):
        assert ERROR_REGISTRY[code].retryable is False, f"{code} should not be retryable"
