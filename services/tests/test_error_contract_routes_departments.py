"""Contract tests for routes_departments — verify canonical error shape.

Two layers:
1. Static analysis: verify routes with @canonical_errors do NOT contain raw
   HTTPException raises (the root cause of TD-0045/0046 leaking).
2. Synthetic endpoint tests: replay the domain exceptions that routes_departments
   raises and confirm the error handler produces application/problem+json with
   the correct code, status, and trace_id.

Uses the proven pattern from test_error_contract_slice2..5: minimal FastAPI app
with error_handlers registered, inline routes raising domain exceptions directly.
No PostgreSQL or Keycloak required.
"""
from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from services.api.error_handlers import register_error_handlers
from services.api.errors import workflow_problem


# ── Layer 1: Static analysis — no raw HTTPException in @canonical_errors routes ─

ROUTES_DIR = Path(__file__).resolve().parents[1] / "api"


def _raw_http_exceptions_in_canonical_routes(filepath: Path) -> list[tuple[int, str]]:
    """Parse a route file and return (line, function_name) for any HTTPException
    raise inside a function decorated with @canonical_errors."""
    source = filepath.read_text(encoding="utf-8")
    tree = ast.parse(source, filename=str(filepath))
    findings: list[tuple[int, str]] = []

    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        # Check if this function has @canonical_errors decorator
        has_canonical = any(
            (isinstance(d, ast.Call) and isinstance(d.func, ast.Name)
             and d.func.id == "canonical_errors")
            or (isinstance(d, ast.Name) and d.id == "canonical_errors")
            for d in node.decorator_list
        )
        if not has_canonical:
            continue
        # Walk function body for HTTPException raises
        for child in ast.walk(node):
            if isinstance(child, ast.Raise) and child.exc is not None:
                exc = child.exc
                if isinstance(exc, ast.Call):
                    func = exc.func
                    name = None
                    if isinstance(func, ast.Name):
                        name = func.id
                    elif isinstance(func, ast.Attribute):
                        name = func.attr
                    if name == "HTTPException":
                        findings.append((child.lineno, node.name))
    return findings


def test_routes_departments_no_raw_http_exception():
    """routes_departments.py: functions with @canonical_errors must NOT raise raw HTTPException."""
    filepath = ROUTES_DIR / "routes_departments.py"
    findings = _raw_http_exceptions_in_canonical_routes(filepath)
    assert findings == [], (
        f"Raw HTTPException in @canonical_errors routes: "
        f"{[(f'L{line} in {fn}') for line, fn in findings]}"
    )


def test_routes_admin_users_no_raw_http_exception():
    """routes_admin_users.py: functions with @canonical_errors must NOT raise raw HTTPException."""
    filepath = ROUTES_DIR / "routes_admin_users.py"
    findings = _raw_http_exceptions_in_canonical_routes(filepath)
    assert findings == [], (
        f"Raw HTTPException in @canonical_errors routes: "
        f"{[(f'L{line} in {fn}') for line, fn in findings]}"
    )


def test_routes_workflows_no_raw_http_exception():
    """routes_workflows.py: functions with @canonical_errors must NOT raise raw HTTPException."""
    filepath = ROUTES_DIR / "routes_workflows.py"
    # routes_workflows has many non-decorated routes still; only check decorated ones
    findings = _raw_http_exceptions_in_canonical_routes(filepath)
    assert findings == [], (
        f"Raw HTTPException in @canonical_errors routes: "
        f"{[(f'L{line} in {fn}') for line, fn in findings]}"
    )


def test_routes_workflows_schedule_no_raw_http_exception():
    """routes_workflows_schedule.py: functions with @canonical_errors must NOT raise raw
    HTTPException. The workflows-domain @canonical_errors handlers (create_schedule,
    update_schedule) live in THIS module after the TD-0041 schedule split, so the static
    guard must scan it too — without this the sibling routes_workflows.py check went
    vacuous (0 decorated functions remain there) and the moved handlers would be
    unguarded against raw-HTTPException leaks (TD-0045/0046 regression class)."""
    filepath = ROUTES_DIR / "routes_workflows_schedule.py"
    findings = _raw_http_exceptions_in_canonical_routes(filepath)
    assert findings == [], (
        f"Raw HTTPException in @canonical_errors routes: "
        f"{[(f'L{line} in {fn}') for line, fn in findings]}"
    )


# ── Layer 2: Synthetic endpoint tests — domain exceptions → problem+json ─────


def _app() -> FastAPI:
    """Minimal app exercising the DEPARTMENT error codes from the registry."""
    app = FastAPI()
    register_error_handlers(app)

    @app.post("/test/departments/conflict")
    async def dept_conflict():
        raise workflow_problem(
            "DEPARTMENT_EXISTS",
            detail="slug 'finance' đã tồn tại",
            detail_en="slug 'finance' already exists",
            resolution="Chọn mã đơn vị khác",
            resolution_en="Choose a different department slug",
            scope="departments", phase="admin",
            phase_label="Quản lý đơn vị", phase_label_en="Department management",
            step_name="Tạo đơn vị", step_name_en="Create department",
            step_task="Tạo đơn vị mới", step_task_en="Create a new department",
        )

    @app.post("/test/departments/not-found")
    async def dept_not_found():
        raise workflow_problem(
            "DEPARTMENT_NOT_FOUND",
            detail="Không tìm thấy đơn vị xyz",
            detail_en="Department xyz not found",
            resolution="Kiểm tra lại mã đơn vị",
            resolution_en="Check the department slug",
            scope="departments", phase="admin",
            phase_label="Quản lý đơn vị", phase_label_en="Department management",
            step_name="Cập nhật đơn vị", step_name_en="Update department",
            step_task="Cập nhật thông tin đơn vị", step_task_en="Update department info",
        )

    @app.post("/test/departments/validation")
    async def dept_validation():
        raise workflow_problem(
            "VALIDATION_ERROR",
            detail="slug chứa ký tự không hợp lệ",
            detail_en="slug contains invalid characters",
            resolution="Chỉ dùng chữ cái, số và dấu gạch ngang",
            resolution_en="Use only letters, numbers and hyphens",
            scope="departments", phase="admin",
            phase_label="Quản lý đơn vị", phase_label_en="Department management",
            step_name="Tạo đơn vị", step_name_en="Create department",
            step_task="Nhập mã đơn vị hợp lệ", step_task_en="Enter a valid slug",
            field="slug",
        )

    return app


_client = TestClient(_app())


class TestDepartmentExistsCanonical:
    """DEPARTMENT_EXISTS → 409, application/problem+json, correct shape."""

    def test_status_409(self):
        r = _client.post("/test/departments/conflict")
        assert r.status_code == 409

    def test_content_type_problem_json(self):
        r = _client.post("/test/departments/conflict")
        assert r.headers["content-type"] == "application/problem+json"

    def test_body_has_code(self):
        r = _client.post("/test/departments/conflict")
        body = r.json()
        assert body["code"] == "DEPARTMENT_EXISTS"

    def test_body_has_type_uri(self):
        r = _client.post("/test/departments/conflict")
        body = r.json()
        assert body["type"] == "/problems/department-exists"

    def test_body_has_trace_id(self):
        r = _client.post("/test/departments/conflict")
        body = r.json()
        assert "trace_id" in body
        assert body["trace_id"]  # non-empty

    def test_trace_id_matches_header(self):
        r = _client.post("/test/departments/conflict")
        body = r.json()
        assert body["trace_id"] == r.headers.get("x-trace-id")

    def test_no_internal_leak(self):
        r = _client.post("/test/departments/conflict")
        raw = r.text
        assert "Traceback" not in raw
        assert "psycopg" not in raw


class TestDepartmentNotFoundCanonical:
    """DEPARTMENT_NOT_FOUND → 404, application/problem+json."""

    def test_status_404(self):
        r = _client.post("/test/departments/not-found")
        assert r.status_code == 404

    def test_content_type(self):
        r = _client.post("/test/departments/not-found")
        assert r.headers["content-type"] == "application/problem+json"

    def test_code(self):
        r = _client.post("/test/departments/not-found")
        assert r.json()["code"] == "DEPARTMENT_NOT_FOUND"

    def test_type_uri(self):
        r = _client.post("/test/departments/not-found")
        assert r.json()["type"] == "/problems/department-not-found"

    def test_trace_id(self):
        r = _client.post("/test/departments/not-found")
        body = r.json()
        assert body.get("trace_id")
        assert body["trace_id"] == r.headers.get("x-trace-id")


class TestDepartmentValidationCanonical:
    """VALIDATION_ERROR for department → 422, field pointer."""

    def test_status_422(self):
        r = _client.post("/test/departments/validation")
        assert r.status_code == 422

    def test_code(self):
        r = _client.post("/test/departments/validation")
        assert r.json()["code"] == "VALIDATION_ERROR"

    def test_has_detail(self):
        r = _client.post("/test/departments/validation")
        body = r.json()
        assert "slug" in body.get("detail", "")
