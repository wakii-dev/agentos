"""Slice 4 backend contract tests — authoring/catalog vertical.

Tests each migrated branch produces RFC 9457-compatible canonical errors.
No PostgreSQL required — domain exceptions raised directly.
"""
from __future__ import annotations

import json

from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.api.error_handlers import register_error_handlers
from services.api.error_registry import ERROR_REGISTRY
from services.api.errors import workflow_problem
from services.api.error_models import ValidationIssue


def _app() -> FastAPI:
    app = FastAPI()
    register_error_handlers(app)

    # ── Worker catalog ────────────────────────────────────────────────────

    @app.get("/workers/not-found")
    async def worker_not_found() -> None:
        raise workflow_problem(
            "WORKER_NOT_FOUND",
            detail="Worker 'worker-xyz' không tìm thấy.",
            detail_en="Worker 'worker-xyz' was not found.",
            resolution="Kiểm tra lại ID worker.",
            resolution_en="Check the worker ID.",
            scope="worker_catalog", phase="catalog",
            phase_label="Catalog worker", phase_label_en="Worker catalog",
            step_name="Xem worker", step_name_en="View worker",
            step_task="Tìm worker trong catalog.", step_task_en="Find worker in catalog.",
            resource_id="worker-xyz",
        )

    @app.get("/workers/name-invalid")
    async def worker_name_invalid() -> None:
        raise workflow_problem(
            "WORKER_NAME_INVALID",
            detail="Tên worker phải bắt đầu bằng 'An '.",
            detail_en="Worker display name must start with 'An '.",
            resolution="Đặt tên theo định dạng 'An <tên>'.",
            resolution_en="Name the worker using 'An <name>'.",
            scope="worker_catalog", phase="catalog",
            phase_label="Catalog worker", phase_label_en="Worker catalog",
            step_name="Tạo worker", step_name_en="Create worker",
            step_task="Đặt tên hợp lệ.", step_task_en="Set a valid name.",
            field="display_name",
        )

    @app.get("/workers/duplicate")
    async def worker_duplicate() -> None:
        raise workflow_problem(
            "WORKER_DUPLICATE",
            detail="Worker 'An Test' đã tồn tại.",
            detail_en="An worker named 'An Test' already exists.",
            resolution="Chọn tên khác cho worker.",
            resolution_en="Choose a different name.",
            scope="worker_catalog", phase="catalog",
            phase_label="Catalog worker", phase_label_en="Worker catalog",
            step_name="Tạo worker", step_name_en="Create worker",
            step_task="Đặt tên duy nhất.", step_task_en="Set a unique name.",
            field="display_name",
        )

    @app.get("/workers/config-invalid")
    async def worker_config_invalid() -> None:
        raise workflow_problem(
            "WORKER_CONFIG_INVALID",
            detail="Cấu hình worker không hợp lệ: missing required field 'url'.",
            detail_en="Worker configuration is invalid: missing required field 'url'.",
            resolution="Kiểm tra lại cấu hình theo schema.",
            resolution_en="Review the configuration against the schema.",
            scope="worker_catalog", phase="catalog",
            phase_label="Catalog worker", phase_label_en="Worker catalog",
            step_name="Tạo worker", step_name_en="Create worker",
            step_task="Nhập cấu hình hợp lệ.", step_task_en="Enter a valid configuration.",
            resource_id="worker-123", field="config",
        )

    # ── Builder drafts ────────────────────────────────────────────────────

    @app.get("/drafts/not-found")
    async def draft_not_found() -> None:
        raise workflow_problem(
            "DRAFT_NOT_FOUND",
            detail="Bản thảo 'draft-xyz' không tìm thấy.",
            detail_en="Draft 'draft-xyz' was not found.",
            resolution="Kiểm tra lại ID bản thảo.",
            resolution_en="Check the draft ID.",
            scope="builder_draft", phase="build",
            phase_label="Thiết kế quy trình", phase_label_en="Workflow design",
            step_name="Tìm bản thảo", step_name_en="Find draft",
            step_task="Xác minh ID bản thảo.", step_task_en="Verify the draft ID.",
            resource_id="draft-xyz",
        )

    @app.get("/drafts/already-published")
    async def draft_already_published() -> None:
        raise workflow_problem(
            "DRAFT_ALREADY_PUBLISHED",
            detail="Bản thảo này đã được xuất bản.",
            detail_en="This draft has already been published.",
            resolution="Tạo bản thảo mới để thay đổi.",
            resolution_en="Create a new draft to make changes.",
            scope="builder_draft", phase="build",
            phase_label="Thiết kế quy trình", phase_label_en="Workflow design",
            step_name="Xuất bản", step_name_en="Publish",
            step_task="Kiểm tra trạng thái.", step_task_en="Check status.",
            resource_id="draft-123",
        )

    @app.get("/drafts/dsl-invalid")
    async def draft_dsl_invalid() -> None:
        issues = [ValidationIssue(
            code="DRAFT_DSL_INVALID",
            detail="Node 'step-1' không kết nối với bất kỳ node nào.",
            pointer="/nodes/0",
            location={"scope": "builder_draft", "phase": "build"},
        )]
        raise workflow_problem(
            "DRAFT_DSL_INVALID",
            detail="Định nghĩa quy trình chưa hợp lệ.",
            detail_en="The workflow definition is invalid.",
            resolution="Kiểm tra cấu trúc node/edge.",
            resolution_en="Review the node/edge structure.",
            scope="builder_draft", phase="build",
            phase_label="Thiết kế quy trình", phase_label_en="Workflow design",
            step_name="Kiểm tra định nghĩa", step_name_en="Validate definition",
            step_task="Xác minh cấu trúc hợp lệ.", step_task_en="Verify the structure.",
            errors=issues,
        )

    # ── Proposals ────────────────────────────────────────────────────────

    @app.get("/proposals/not-found")
    async def proposal_not_found() -> None:
        raise workflow_problem(
            "PROPOSAL_NOT_FOUND",
            detail="Đề xuất không tìm thấy.",
            detail_en="Proposal not found.",
            resolution="Kiểm tra lại ID đề xuất.",
            resolution_en="Check the proposal ID.",
            scope="worker_proposal", phase="proposal",
            phase_label="Quản lý đề xuất", phase_label_en="Proposal management",
            step_name="Tìm đề xuất", step_name_en="Find proposal",
            step_task="Xác minh ID đề xuất.", step_task_en="Verify the proposal ID.",
            resource_id="proposal-xyz",
        )

    @app.get("/proposals/invalid")
    async def proposal_invalid() -> None:
        raise workflow_problem(
            "PROPOSAL_INVALID",
            detail="ID đề xuất 'action' đã tồn tại trong registry.",
            detail_en="Proposal ID 'action' already exists in the registry.",
            resolution="Chọn ID đề xuất duy nhất.",
            resolution_en="Choose a unique proposal ID.",
            scope="worker_proposal", phase="proposal",
            phase_label="Đề xuất loại worker", phase_label_en="Propose worker type",
            step_name="Nhập thông tin", step_name_en="Enter details",
            step_task="Chọn ID duy nhất.", step_task_en="Choose a unique ID.",
            field="proposed_id",
        )

    @app.get("/proposals/not-pending")
    async def proposal_not_pending() -> None:
        raise workflow_problem(
            "PROPOSAL_NOT_PENDING",
            detail="Đề xuất đã được duyệt, không thể chỉnh sửa.",
            detail_en="The proposal has been approved and cannot be modified.",
            resolution="Chỉ có thể chỉnh sửa đề xuất đang chờ duyệt.",
            resolution_en="Only pending proposals can be edited.",
            scope="worker_proposal", phase="proposal",
            phase_label="Chỉnh sửa đề xuất", phase_label_en="Edit proposal",
            step_name="Kiểm tra trạng thái", step_name_en="Status check",
            step_task="Xác minh đề xuất đang chờ duyệt.", step_task_en="Verify pending.",
            resource_id="proposal-123",
        )

    @app.get("/proposals/not-owner")
    async def proposal_not_owner() -> None:
        raise workflow_problem(
            "PROPOSAL_NOT_OWNER",
            detail="Chỉ chủ sở hữu đề xuất mới có thể thực hiện thao tác này.",
            detail_en="Only the proposal owner can perform this action.",
            resolution="Liên hệ người đề xuất.",
            resolution_en="Contact the proposer.",
            scope="worker_proposal", phase="proposal",
            phase_label="Quản lý đề xuất", phase_label_en="Proposal management",
            step_name="Kiểm tra quyền", step_name_en="Owner check",
            step_task="Xác minh quyền sở hữu.", step_task_en="Verify ownership.",
        )

    return app


_client = TestClient(_app())


def _assert_canonical(response, *, code: str, status: int) -> dict:
    assert response.status_code == status, f"Expected {status}, got {response.status_code}"
    assert response.headers["content-type"].startswith("application/problem+json")
    body = response.json()
    assert body["code"] == code
    assert body["type"] == f"/problems/{ERROR_REGISTRY[code].slug}"
    assert body["status"] == status
    assert body["retryable"] == ERROR_REGISTRY[code].retryable
    assert "trace_id" in body and body["trace_id"]
    assert body["trace_id"] == response.headers.get("x-trace-id")
    assert "resolution" in body and body["resolution"]["detail"]
    return body


def _assert_no_internals(body: dict) -> None:
    raw = json.dumps(body)
    for forbidden in ("Traceback", "raise ", "Exception at", "SELECT "):
        assert forbidden not in raw, f"Internal leaked: {forbidden}"


# ── Worker tests ───────────────────────────────────────────────────────────────

def test_worker_not_found_canonical_404() -> None:
    r = _client.get("/workers/not-found")
    body = _assert_canonical(r, code="WORKER_NOT_FOUND", status=404)
    assert body["location"]["scope"] == "worker_catalog"
    assert body["location"]["resource_id"] == "worker-xyz"
    _assert_no_internals(body)


def test_worker_name_invalid_canonical_400() -> None:
    r = _client.get("/workers/name-invalid")
    body = _assert_canonical(r, code="WORKER_NAME_INVALID", status=400)
    assert body["location"]["field"] == "display_name"
    _assert_no_internals(body)


def test_worker_duplicate_canonical_409() -> None:
    r = _client.get("/workers/duplicate")
    body = _assert_canonical(r, code="WORKER_DUPLICATE", status=409)
    assert body["retryable"] is False
    _assert_no_internals(body)


def test_worker_config_invalid_canonical_400() -> None:
    r = _client.get("/workers/config-invalid")
    body = _assert_canonical(r, code="WORKER_CONFIG_INVALID", status=400)
    assert "url" in body["detail"] or "url" in body.get("detail", "")
    _assert_no_internals(body)


# ── Draft tests ───────────────────────────────────────────────────────────────

def test_draft_not_found_canonical_404() -> None:
    r = _client.get("/drafts/not-found")
    body = _assert_canonical(r, code="DRAFT_NOT_FOUND", status=404)
    assert body["location"]["scope"] == "builder_draft"
    _assert_no_internals(body)


def test_draft_already_published_canonical_409() -> None:
    r = _client.get("/drafts/already-published")
    body = _assert_canonical(r, code="DRAFT_ALREADY_PUBLISHED", status=409)
    assert body["retryable"] is False
    _assert_no_internals(body)


def test_draft_dsl_invalid_with_errors_list() -> None:
    r = _client.get("/drafts/dsl-invalid")
    body = _assert_canonical(r, code="DRAFT_DSL_INVALID", status=422)
    assert body["errors"] and body["errors"][0]["pointer"] == "/nodes/0"
    _assert_no_internals(body)


# ── Proposal tests ────────────────────────────────────────────────────────────

def test_proposal_not_found_canonical_404() -> None:
    r = _client.get("/proposals/not-found")
    body = _assert_canonical(r, code="PROPOSAL_NOT_FOUND", status=404)
    _assert_no_internals(body)


def test_proposal_invalid_canonical_409() -> None:
    r = _client.get("/proposals/invalid")
    body = _assert_canonical(r, code="PROPOSAL_INVALID", status=409)
    assert body["location"]["field"] == "proposed_id"
    _assert_no_internals(body)


def test_proposal_not_pending_canonical_409() -> None:
    r = _client.get("/proposals/not-pending")
    body = _assert_canonical(r, code="PROPOSAL_NOT_PENDING", status=409)
    _assert_no_internals(body)


def test_proposal_not_owner_canonical_403() -> None:
    r = _client.get("/proposals/not-owner")
    body = _assert_canonical(r, code="PROPOSAL_NOT_OWNER", status=403)
    assert body["retryable"] is False
    _assert_no_internals(body)


# ── Registry integrity ────────────────────────────────────────────────────────

def test_slice4_registry_codes_all_registered() -> None:
    for code in (
        "WORKER_NOT_FOUND", "WORKER_NAME_INVALID", "WORKER_SKILL_TYPE_UNKNOWN",
        "WORKER_CONFIG_INVALID", "WORKER_DUPLICATE",
        "DRAFT_NOT_FOUND", "DRAFT_ALREADY_PUBLISHED", "DRAFT_DSL_INVALID",
        "PROPOSAL_NOT_FOUND", "PROPOSAL_INVALID", "PROPOSAL_NOT_PENDING",
        "PROPOSAL_NOT_OWNER", "WORKFLOW_NOT_FOUND", "WORKFLOW_DUPLICATE",
    ):
        assert code in ERROR_REGISTRY, f"Missing: {code}"


def test_slice4_worker_not_found_en_locale() -> None:
    r = _client.get("/workers/not-found", headers={"Accept-Language": "en"})
    body = r.json()
    assert body["title"] == "Worker not found"
