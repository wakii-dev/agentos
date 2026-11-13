"""Slice 2 backend contract tests — team creation vertical.

Tests each migrated branch produces:
  - application/problem+json content-type
  - registered code, category, HTTP status
  - trace_id present and matching X-Trace-Id header
  - no raw internal strings (no exception message, no DB detail)
  - exact location/context/resolution shape
  - errors[] pointer round-trip for multi-issue codes

Uses a minimal FastAPI test app with only the error boundary registered —
no PostgreSQL required. Domain exceptions are raised directly.
"""
from __future__ import annotations

import json

from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.api.error_handlers import register_error_handlers
from services.api.error_models import ErrorContext, ErrorLocation, ValidationIssue
from services.api.error_registry import ERROR_REGISTRY
from services.api.errors import AppException, spec_validation_problem, workflow_problem


# ── Shared test app factory ──────────────────────────────────────────────────

def _app() -> FastAPI:
    """Minimal app with all migrated Slice 2 error branches as inline routes."""
    app = FastAPI()
    register_error_handlers(app)

    # ── Analyze/upload validation ────────────────────────────────────────────

    @app.get("/analyze/missing-name")
    async def missing_name() -> None:
        raise workflow_problem(
            "VALIDATION_ERROR",
            detail="Tên đội là bắt buộc.",
            detail_en="Team name is required.",
            resolution="Nhập tên quy trình để tiếp tục.",
            resolution_en="Enter a workflow name to continue.",
            scope="workflow_config", phase="recruit",
            phase_label="Phân tích yêu cầu", phase_label_en="Analyze requirement",
            step_name="Nhập thông tin", step_name_en="Enter information",
            step_task="Đặt tên cho quy trình.", step_task_en="Name the workflow.",
            field="name",
            errors=[ValidationIssue(
                code="REQUIRED_FIELD", detail="Tên đội là bắt buộc.", pointer="/name",
                location={"scope": "workflow_config", "phase": "recruit", "field": "name"},
            )],
        )

    @app.get("/analyze/bad-extension")
    async def bad_extension() -> None:
        raise workflow_problem(
            "UNSUPPORTED_FILE_FORMAT",
            detail="File 'report.exe' không thuộc định dạng hỗ trợ.",
            detail_en="File 'report.exe' is not a supported format.",
            resolution="Tải lên file .docx, .pdf, .txt hoặc .md.",
            resolution_en="Upload a file in .docx, .pdf, .txt or .md format.",
            scope="workflow_config", phase="recruit",
            phase_label="Phân tích yêu cầu", phase_label_en="Analyze requirement",
            step_name="Tải lên tài liệu", step_name_en="Upload document",
            step_task="Tải lên file yêu cầu đúng định dạng.",
            step_task_en="Upload a requirement file in an accepted format.",
            field="file",
        )

    @app.get("/analyze/too-large")
    async def too_large() -> None:
        raise workflow_problem(
            "FILE_TOO_LARGE",
            detail="File 'big.pdf' vượt quá giới hạn 10 MB.",
            detail_en="File 'big.pdf' exceeds the 10 MB limit.",
            resolution="Nén hoặc chia nhỏ tài liệu để dưới 10 MB.",
            resolution_en="Compress or split the document to under 10 MB.",
            scope="workflow_config", phase="recruit",
            phase_label="Phân tích yêu cầu", phase_label_en="Analyze requirement",
            step_name="Tải lên tài liệu", step_name_en="Upload document",
            step_task="Tải lên file yêu cầu đúng kích thước.",
            step_task_en="Upload a requirement file within the size limit.",
            field="file",
        )

    @app.get("/analyze/empty-doc")
    async def empty_doc() -> None:
        raise workflow_problem(
            "EMPTY_DOCUMENT",
            detail="Không trích xuất được nội dung từ tài liệu.",
            detail_en="No content could be extracted from the document.",
            resolution="Dùng file có nội dung text thật, không phải file scan.",
            resolution_en="Use a document with actual text content, not a scan.",
            scope="workflow_config", phase="recruit",
            phase_label="Phân tích yêu cầu", phase_label_en="Analyze requirement",
            step_name="Tải lên tài liệu", step_name_en="Upload document",
            step_task="Tải lên file yêu cầu có nội dung đọc được.",
            step_task_en="Upload a requirement file with readable content.",
            field="file",
        )

    @app.get("/analyze/llm-unavailable")
    async def llm_unavailable() -> None:
        raise workflow_problem(
            "LLM_UNAVAILABLE",
            detail="AI chưa được cấu hình hoặc tạm thời không phản hồi.",
            detail_en="The AI service is not configured or temporarily unavailable.",
            resolution="Thử lại sau hoặc liên hệ quản trị viên.",
            resolution_en="Try again later or contact an administrator.",
            scope="analyze", phase="analyze",
            phase_label="Phân tích yêu cầu", phase_label_en="Analyze requirement",
            step_name="Phân tích", step_name_en="Analysis",
            step_task="Phân tích tài liệu yêu cầu bằng AI.",
            step_task_en="Analyze the requirement document using AI.",
        )

    # ── Propose ──────────────────────────────────────────────────────────────

    @app.get("/propose/no-analysis")
    async def propose_no_analysis() -> None:
        raise workflow_problem(
            "WORKFLOW_CONTRACT_INVALID",
            detail="Chưa có kết quả phân tích để đề xuất đội.",
            detail_en="Analysis is required before proposing a team.",
            resolution="Hoàn tất bước Phân tích yêu cầu trước khi đề xuất đội.",
            resolution_en="Complete the Analyze requirement step before proposing the team.",
            scope="team_creation", phase="propose",
            phase_label="Đề xuất đội", phase_label_en="Propose team",
            step_name="Bước 2", step_name_en="Step 2",
            step_task="Tạo đội từ kết quả phân tích.",
            step_task_en="Create a team from the analysis.",
            resource_id="session-1",
        )

    # ── Spec / fetch ─────────────────────────────────────────────────────────

    @app.get("/spec/not-found")
    async def spec_not_found() -> None:
        raise spec_validation_problem(
            {"status": "not_found"},
            session_id="session-1", skill_id="skill-01",
        )

    @app.get("/spec/invalid")
    async def spec_invalid() -> None:
        raise spec_validation_problem(
            {"status": "invalid", "errors": [
                {"path": "/name", "message": "Tên tác nhân là bắt buộc.", "code": "REQUIRED"},
                {"path": "/operations/0/kind", "message": "Loại thao tác không hợp lệ.", "code": "INVALID_VALUE"},
            ]},
            session_id="session-1", skill_id="skill-01",
        )

    @app.get("/spec/fetch-source-invalid")
    async def fetch_source_invalid() -> None:
        raise workflow_problem(
            "VALIDATION_ERROR",
            detail="Nguồn 'unknown' không hợp lệ.",
            detail_en="Source 'unknown' is not valid.",
            resolution="Chọn nguồn dữ liệu hợp lệ từ danh sách.",
            resolution_en="Select a valid data source from the list.",
            scope="skill_spec", phase="spec",
            phase_label="Đặc tả tác nhân", phase_label_en="Skill specification",
            step_name="Bước 3", step_name_en="Step 3",
            step_task="Cấu hình nguồn dữ liệu.", step_task_en="Configure the data source.",
            resource_id="session-1", skill_id="skill-01", operation_id="op-01", field="source",
        )

    # ── Trial ────────────────────────────────────────────────────────────────

    @app.get("/trial/no-team")
    async def trial_no_team() -> None:
        raise workflow_problem(
            "WORKFLOW_CONTRACT_INVALID",
            detail="Chưa có đội để chạy thử.",
            detail_en="A team proposal is required before running a trial.",
            resolution="Hoàn tất bước Đề xuất đội trước khi chạy thử.",
            resolution_en="Complete the Propose team step before running a trial.",
            scope="team_creation", phase="trial",
            phase_label="Chạy thử", phase_label_en="Trial",
            step_name="Bước 4", step_name_en="Step 4",
            step_task="Kiểm tra đội bằng dữ liệu thử.", step_task_en="Check the team with trial data.",
            resource_id="session-1",
        )

    # ── Graph ─────────────────────────────────────────────────────────────────

    @app.get("/graph/invalid")
    async def graph_invalid() -> None:
        issues = [ValidationIssue(
            code="GRAPH_INVALID", detail="Phát hiện vòng lặp trong sơ đồ.", pointer="/graph",
            location={"scope": "team_graph", "phase": "orchestrate",
                      "resource_id": "session-1", "json_pointer": "/graph"},
        )]
        raise workflow_problem(
            "WORKFLOW_CONTRACT_INVALID",
            detail="Sơ đồ quy trình chưa hợp lệ.",
            detail_en="The workflow graph is invalid.",
            resolution="Sửa các ràng buộc sơ đồ được liệt kê rồi lưu lại.",
            resolution_en="Correct every listed graph constraint, then save again.",
            scope="team_graph", phase="orchestrate",
            phase_label="Điều phối", phase_label_en="Orchestrate",
            step_name="Bước 3", step_name_en="Step 3",
            step_task="Sắp xếp các tác nhân và luồng xử lý.",
            step_task_en="Arrange skills and workflow steps.",
            resource_id="session-1", field="graph", errors=issues,
        )

    # ── Activate ─────────────────────────────────────────────────────────────

    @app.get("/activate/missing-fields")
    async def activate_missing_fields() -> None:
        issues = [
            ValidationIssue(code="REQUIRED_FIELD", detail="Tên quy trình là bắt buộc.",
                            pointer="/workflow_name",
                            location={"scope": "team_creation", "phase": "activate", "field": "workflow_name"}),
            ValidationIssue(code="REQUIRED_FIELD", detail="Lịch chạy là bắt buộc.",
                            pointer="/schedule",
                            location={"scope": "team_creation", "phase": "activate", "field": "schedule"}),
        ]
        raise workflow_problem(
            "VALIDATION_ERROR",
            detail="Thông tin kích hoạt chưa đầy đủ.",
            detail_en="Activation information is incomplete.",
            resolution="Điền các trường được liệt kê trước khi kích hoạt.",
            resolution_en="Complete each listed field before activating.",
            scope="team_creation", phase="activate",
            phase_label="Kích hoạt", phase_label_en="Activate",
            step_name="Bước 5", step_name_en="Step 5",
            step_task="Thiết lập và kích hoạt quy trình.",
            step_task_en="Configure and activate the workflow.",
            resource_id="session-1", errors=issues,
        )

    @app.get("/activate/dependency-unavailable")
    async def activate_dependency() -> None:
        raise workflow_problem(
            "DEPENDENCY_UNAVAILABLE",
            detail="Dịch vụ lập lịch tạm thời không phản hồi.",
            detail_en="The scheduling service is temporarily unavailable.",
            resolution="Thử lại sau khi dịch vụ hoạt động trở lại.",
            resolution_en="Try again after the scheduling service recovers.",
            scope="team_creation", phase="activate",
            phase_label="Kích hoạt", phase_label_en="Activate",
            step_name="Bước 5", step_name_en="Step 5",
            step_task="Thiết lập và kích hoạt quy trình.",
            step_task_en="Configure and activate the workflow.",
            resource_id="session-1",
        )

    return app


_client = TestClient(_app())


# ── Helpers ──────────────────────────────────────────────────────────────────

def _assert_canonical(response, *, code: str, status: int, has_location: bool = True) -> dict:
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
    if has_location:
        assert "location" in body and body["location"]["scope"]
    return body


def _assert_no_internals(body: dict) -> None:
    raw = json.dumps(body)
    for forbidden in ("Traceback", "raise ", "Exception", "password", "sql", "SELECT "):
        assert forbidden.lower() not in raw.lower(), f"Internal detail leaked: {forbidden}"


# ── Analyze/upload tests ──────────────────────────────────────────────────────

def test_missing_name_is_canonical_validation_error() -> None:
    r = _client.get("/analyze/missing-name")
    body = _assert_canonical(r, code="VALIDATION_ERROR", status=422)
    assert body["location"]["field"] == "name"
    assert body["location"]["phase"] == "recruit"
    assert body["errors"][0]["pointer"] == "/name"
    assert body["errors"][0]["code"] == "REQUIRED_FIELD"
    _assert_no_internals(body)


def test_bad_extension_is_canonical_unsupported_format() -> None:
    r = _client.get("/analyze/bad-extension")
    body = _assert_canonical(r, code="UNSUPPORTED_FILE_FORMAT", status=400)
    assert body["location"]["field"] == "file"
    assert "exe" in body["detail"]
    _assert_no_internals(body)


def test_file_too_large_is_canonical_413() -> None:
    r = _client.get("/analyze/too-large")
    body = _assert_canonical(r, code="FILE_TOO_LARGE", status=413)
    assert body["location"]["field"] == "file"
    assert "10 MB" in body["detail"] or "10" in body["detail"]
    _assert_no_internals(body)


def test_empty_document_is_canonical_422() -> None:
    r = _client.get("/analyze/empty-doc")
    body = _assert_canonical(r, code="EMPTY_DOCUMENT", status=422)
    assert body["location"]["field"] == "file"
    _assert_no_internals(body)


def test_llm_unavailable_is_canonical_503_retryable() -> None:
    r = _client.get("/analyze/llm-unavailable")
    body = _assert_canonical(r, code="LLM_UNAVAILABLE", status=503)
    assert body["retryable"] is True
    assert "resolution" in body
    _assert_no_internals(body)


def test_llm_unavailable_en_locale() -> None:
    r = _client.get("/analyze/llm-unavailable", headers={"Accept-Language": "en"})
    body = r.json()
    assert body["title"] == "The AI service is temporarily unavailable"


# ── Propose tests ─────────────────────────────────────────────────────────────

def test_propose_no_analysis_is_canonical_workflow_contract() -> None:
    r = _client.get("/propose/no-analysis")
    body = _assert_canonical(r, code="WORKFLOW_CONTRACT_INVALID", status=422)
    assert body["location"]["phase"] == "propose"
    assert body["context"]["phase_label"] == "Đề xuất đội"
    _assert_no_internals(body)


# ── Spec tests ────────────────────────────────────────────────────────────────

def test_spec_not_found_uses_shared_adapter() -> None:
    r = _client.get("/spec/not-found")
    body = _assert_canonical(r, code="SPEC_NOT_FOUND", status=404)
    assert body["location"]["skill_id"] == "skill-01"
    assert body["location"]["phase"] == "spec"
    _assert_no_internals(body)


def test_spec_invalid_includes_pointer_round_trip() -> None:
    r = _client.get("/spec/invalid")
    body = _assert_canonical(r, code="VALIDATION_ERROR", status=422)
    assert body["location"]["skill_id"] == "skill-01"
    errors = body["errors"]
    assert len(errors) == 2
    pointers = {e["pointer"] for e in errors}
    assert "/name" in pointers
    assert "/operations/0/kind" in pointers
    # Each issue carries safe detail text — no raw Python exception strings.
    for issue in errors:
        assert issue["detail"]
    _assert_no_internals(body)


def test_fetch_source_invalid_is_canonical_validation_error() -> None:
    r = _client.get("/spec/fetch-source-invalid")
    body = _assert_canonical(r, code="VALIDATION_ERROR", status=422)
    assert body["location"]["field"] == "source"
    assert body["location"]["operation_id"] == "op-01"
    _assert_no_internals(body)


# ── Trial tests ───────────────────────────────────────────────────────────────

def test_trial_no_team_is_canonical_workflow_contract() -> None:
    r = _client.get("/trial/no-team")
    body = _assert_canonical(r, code="WORKFLOW_CONTRACT_INVALID", status=422)
    assert body["location"]["phase"] == "trial"
    assert body["context"]["step_task"]
    _assert_no_internals(body)


# ── Graph tests ───────────────────────────────────────────────────────────────

def test_graph_invalid_includes_errors_list() -> None:
    r = _client.get("/graph/invalid")
    body = _assert_canonical(r, code="WORKFLOW_CONTRACT_INVALID", status=422)
    assert body["location"]["scope"] == "team_graph"
    assert body["errors"]
    assert body["errors"][0]["code"] == "GRAPH_INVALID"
    assert body["errors"][0]["pointer"] == "/graph"
    _assert_no_internals(body)


# ── Activate tests ────────────────────────────────────────────────────────────

def test_activate_missing_fields_has_errors_with_pointers() -> None:
    r = _client.get("/activate/missing-fields")
    body = _assert_canonical(r, code="VALIDATION_ERROR", status=422)
    pointers = {e["pointer"] for e in body["errors"]}
    assert "/workflow_name" in pointers
    assert "/schedule" in pointers
    assert all(e["detail"] for e in body["errors"])
    _assert_no_internals(body)


def test_activate_dependency_unavailable_is_retryable_503() -> None:
    r = _client.get("/activate/dependency-unavailable")
    body = _assert_canonical(r, code="DEPENDENCY_UNAVAILABLE", status=503)
    assert body["retryable"] is True
    _assert_no_internals(body)


# ── Registry integrity ────────────────────────────────────────────────────────

def test_slice2_registry_codes_all_registered() -> None:
    """Every code introduced in Slice 2 must be in the registry."""
    for code in (
        "UNSUPPORTED_FILE_FORMAT", "FILE_TOO_LARGE", "EMPTY_DOCUMENT", "LLM_UNAVAILABLE",
        "WORKFLOW_CONTRACT_INVALID", "VALIDATION_ERROR", "DEPENDENCY_UNAVAILABLE",
    ):
        assert code in ERROR_REGISTRY, f"Missing registry entry: {code}"


def test_spec_validation_problem_shared_adapter_smoke() -> None:
    """spec_validation_problem factory produces AppException without error."""
    exc = spec_validation_problem(
        {"status": "not_found"}, session_id="s1", skill_id="a1",
    )
    assert exc.definition.code == "SPEC_NOT_FOUND"
    assert exc.location.skill_id == "a1"

    exc2 = spec_validation_problem(
        {"status": "invalid", "errors": [{"path": "/name", "message": "Required."}]},
        session_id="s1", skill_id="a1",
    )
    assert exc2.definition.code == "VALIDATION_ERROR"
    assert exc2.errors and exc2.errors[0].pointer == "/name"
