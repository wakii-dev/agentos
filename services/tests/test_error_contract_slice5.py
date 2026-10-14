"""Slice 5 backend contract tests — administration and integrations vertical.

No PostgreSQL required — domain exceptions raised directly.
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

    @app.get("/admin/users/keycloak-unavailable")
    async def keycloak_unavailable() -> None:
        raise workflow_problem(
            "KEYCLOAK_UNAVAILABLE",
            detail="Dịch vụ quản lý người dùng (Keycloak) tạm thời không khả dụng.",
            detail_en="The identity management service (Keycloak) is temporarily unavailable.",
            resolution="Thử lại sau. Nếu lỗi tiếp diễn, liên hệ quản trị viên hệ thống.",
            resolution_en="Try again later.",
            scope="admin_users", phase="admin",
            phase_label="Quản lý người dùng", phase_label_en="User management",
            step_name="Kết nối dịch vụ", step_name_en="Service connection",
            step_task="Xác thực qua Keycloak.", step_task_en="Authenticate via Keycloak.",
        )

    @app.get("/admin/users/self-lockout")
    async def self_lockout() -> None:
        raise workflow_problem(
            "SELF_LOCKOUT",
            detail="Không thể xóa vai trò platform.admin của chính mình.",
            detail_en="Cannot remove the platform.admin role from yourself.",
            resolution="Nhờ một admin khác thay đổi vai trò của bạn.",
            resolution_en="Ask another admin to change your role.",
            scope="admin_users", phase="admin",
            phase_label="Quản lý người dùng", phase_label_en="User management",
            step_name="Gán vai trò", step_name_en="Assign roles",
            step_task="Cập nhật vai trò người dùng.", step_task_en="Update user roles.",
            resource_id="user-abc",
        )

    @app.get("/admin/users/self-disable")
    async def self_disable() -> None:
        raise workflow_problem(
            "SELF_DISABLE",
            detail="Không thể tự vô hiệu hóa tài khoản của mình.",
            detail_en="Cannot disable your own account.",
            resolution="Nhờ một admin khác vô hiệu hóa tài khoản của bạn.",
            resolution_en="Ask another admin to disable your account.",
            scope="admin_users", phase="admin",
            phase_label="Quản lý người dùng", phase_label_en="User management",
            step_name="Đổi trạng thái", step_name_en="Change status",
            step_task="Vô hiệu hóa tài khoản.", step_task_en="Disable account.",
            resource_id="user-abc",
        )

    @app.get("/admin/users/invalid-role")
    async def invalid_role() -> None:
        raise workflow_problem(
            "INVALID_ROLE",
            detail="Vai trò 'super.admin' không hợp lệ.",
            detail_en="Role 'super.admin' is not valid.",
            resolution="Chọn vai trò từ danh sách hợp lệ.",
            resolution_en="Select from the valid role list.",
            scope="admin_users", phase="admin",
            phase_label="Quản lý người dùng", phase_label_en="User management",
            step_name="Gán vai trò", step_name_en="Assign roles",
            step_task="Chọn vai trò hợp lệ.", step_task_en="Select valid roles.",
            field="roles",
        )

    @app.get("/admin/users/user-exists")
    async def user_exists() -> None:
        raise workflow_problem(
            "USER_EXISTS",
            detail="Tên đăng nhập 'john.doe' đã tồn tại.",
            detail_en="Username 'john.doe' already exists.",
            resolution="Chọn tên đăng nhập khác.",
            resolution_en="Choose a different username.",
            scope="admin_users", phase="admin",
            phase_label="Quản lý người dùng", phase_label_en="User management",
            step_name="Tạo người dùng", step_name_en="Create user",
            step_task="Đặt tên đăng nhập duy nhất.", step_task_en="Set a unique username.",
            field="username",
        )

    @app.get("/admin/tenants/tenant-exists")
    async def tenant_exists() -> None:
        raise workflow_problem(
            "TENANT_EXISTS",
            detail="Tenant với slug 'fptshop' đã tồn tại.",
            detail_en="Tenant with slug 'fptshop' already exists.",
            resolution="Chọn slug khác.",
            resolution_en="Choose a different slug.",
            scope="admin_tenants", phase="admin",
            phase_label="Quản lý tenant", phase_label_en="Tenant management",
            step_name="Tạo tenant", step_name_en="Create tenant",
            step_task="Đặt slug duy nhất.", step_task_en="Set a unique slug.",
            field="slug",
        )

    @app.get("/admin/tenants/tenant-not-found")
    async def tenant_not_found() -> None:
        raise workflow_problem(
            "TENANT_NOT_FOUND",
            detail="Tenant 'unknown-slug' không tìm thấy.",
            detail_en="Tenant 'unknown-slug' was not found.",
            resolution="Kiểm tra lại slug tenant.",
            resolution_en="Check the tenant slug.",
            scope="admin_tenants", phase="admin",
            phase_label="Quản lý tenant", phase_label_en="Tenant management",
            step_name="Cập nhật tenant", step_name_en="Update tenant",
            step_task="Tìm tenant cần cập nhật.", step_task_en="Find the tenant.",
            resource_id="unknown-slug",
        )

    @app.get("/admin/domains/domain-exists")
    async def domain_exists() -> None:
        raise workflow_problem(
            "DOMAIN_EXISTS",
            detail="Domain với slug 'finance' đã tồn tại.",
            detail_en="Domain with slug 'finance' already exists.",
            resolution="Chọn slug khác.",
            resolution_en="Choose a different slug.",
            scope="admin_domains", phase="admin",
            phase_label="Quản lý domain", phase_label_en="Domain management",
            step_name="Tạo domain", step_name_en="Create domain",
            step_task="Đặt slug duy nhất.", step_task_en="Set a unique slug.",
            field="slug",
        )

    @app.get("/admin/rbac/permission-not-found")
    async def permission_not_found() -> None:
        raise workflow_problem(
            "PERMISSION_NOT_FOUND",
            detail="Permission 'unknown.permission' không tìm thấy.",
            detail_en="Permission 'unknown.permission' was not found.",
            resolution="Kiểm tra lại tên permission.",
            resolution_en="Check the permission name.",
            scope="admin_rbac", phase="admin",
            phase_label="Quản lý quyền", phase_label_en="Permission management",
            step_name="Cập nhật permission", step_name_en="Update permission",
            step_task="Tìm permission cần cập nhật.", step_task_en="Find the permission.",
            resource_id="unknown.permission",
        )

    @app.get("/admin/flags/unknown-flag")
    async def unknown_flag() -> None:
        raise workflow_problem(
            "UNKNOWN_FLAG",
            detail="Feature flag 'fake.flag' không tồn tại.",
            detail_en="Feature flag 'fake.flag' does not exist.",
            resolution="Chọn flag từ danh sách hợp lệ.",
            resolution_en="Select a flag from the valid list.",
            scope="admin_flags", phase="admin",
            phase_label="Feature flags", phase_label_en="Feature flags",
            step_name="Đặt flag", step_name_en="Set flag",
            step_task="Chọn flag hợp lệ.", step_task_en="Select a valid flag.",
            field="flag_key",
        )

    @app.get("/admin/analyzer/unknown-mode")
    async def unknown_mode() -> None:
        raise workflow_problem(
            "UNKNOWN_ANALYZER_MODE",
            detail="Chế độ analyzer 'quantum' không hợp lệ.",
            detail_en="Analyzer mode 'quantum' is not valid.",
            resolution="Chọn từ các chế độ có sẵn.",
            resolution_en="Choose from the available modes.",
            scope="admin_flags", phase="admin",
            phase_label="Cấu hình analyzer", phase_label_en="Analyzer configuration",
            step_name="Đặt chế độ", step_name_en="Set mode",
            step_task="Chọn chế độ hợp lệ.", step_task_en="Select a valid mode.",
            field="mode",
        )

    @app.get("/admin/policies/invalid")
    async def policy_invalid() -> None:
        raise workflow_problem(
            "POLICY_INVALID",
            detail="Giá trị policy không hợp lệ: max_approvers must be >= 1.",
            detail_en="Policy values are invalid: max_approvers must be >= 1.",
            resolution="max_approvers >= 1; auto_approve_below >= 0; escalation_threshold >= 0.",
            resolution_en="max_approvers >= 1; auto_approve_below >= 0; escalation_threshold >= 0.",
            scope="admin_policies", phase="admin",
            phase_label="Quản lý policy", phase_label_en="Policy management",
            step_name="Cập nhật policy", step_name_en="Update policy",
            step_task="Nhập giá trị ngưỡng hợp lệ.", step_task_en="Enter valid thresholds.",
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
    assert "resolution" in body
    return body


def _assert_no_internals(body: dict) -> None:
    raw = json.dumps(body)
    for forbidden in ("Traceback", "raise ", "password", "secret", "SELECT "):
        assert forbidden not in raw, f"Internal leaked: {forbidden}"


def test_keycloak_unavailable_is_retryable_503() -> None:
    r = _client.get("/admin/users/keycloak-unavailable")
    body = _assert_canonical(r, code="KEYCLOAK_UNAVAILABLE", status=503)
    assert body["retryable"] is True
    _assert_no_internals(body)


def test_keycloak_unavailable_en() -> None:
    r = _client.get("/admin/users/keycloak-unavailable", headers={"Accept-Language": "en"})
    assert r.json()["title"] == "The identity service is temporarily unavailable"


def test_self_lockout_is_canonical_409() -> None:
    r = _client.get("/admin/users/self-lockout")
    body = _assert_canonical(r, code="SELF_LOCKOUT", status=409)
    assert body["retryable"] is False
    _assert_no_internals(body)


def test_self_disable_is_canonical_409() -> None:
    r = _client.get("/admin/users/self-disable")
    _assert_canonical(r, code="SELF_DISABLE", status=409)


def test_invalid_role_is_canonical_422() -> None:
    r = _client.get("/admin/users/invalid-role")
    body = _assert_canonical(r, code="INVALID_ROLE", status=422)
    assert body["location"]["field"] == "roles"
    _assert_no_internals(body)


def test_user_exists_is_canonical_409() -> None:
    r = _client.get("/admin/users/user-exists")
    body = _assert_canonical(r, code="USER_EXISTS", status=409)
    assert body["location"]["field"] == "username"
    _assert_no_internals(body)


def test_tenant_exists_is_canonical_409() -> None:
    r = _client.get("/admin/tenants/tenant-exists")
    _assert_canonical(r, code="TENANT_EXISTS", status=409)


def test_tenant_not_found_is_canonical_404() -> None:
    r = _client.get("/admin/tenants/tenant-not-found")
    _assert_canonical(r, code="TENANT_NOT_FOUND", status=404)


def test_domain_exists_is_canonical_409() -> None:
    r = _client.get("/admin/domains/domain-exists")
    _assert_canonical(r, code="DOMAIN_EXISTS", status=409)


def test_permission_not_found_is_canonical_404() -> None:
    r = _client.get("/admin/rbac/permission-not-found")
    _assert_canonical(r, code="PERMISSION_NOT_FOUND", status=404)


def test_unknown_flag_is_canonical_400() -> None:
    r = _client.get("/admin/flags/unknown-flag")
    body = _assert_canonical(r, code="UNKNOWN_FLAG", status=400)
    assert body["location"]["field"] == "flag_key"
    _assert_no_internals(body)


def test_unknown_analyzer_mode_is_canonical_400() -> None:
    r = _client.get("/admin/analyzer/unknown-mode")
    body = _assert_canonical(r, code="UNKNOWN_ANALYZER_MODE", status=400)
    assert body["location"]["field"] == "mode"
    _assert_no_internals(body)


def test_policy_invalid_is_canonical_422() -> None:
    r = _client.get("/admin/policies/invalid")
    _assert_canonical(r, code="POLICY_INVALID", status=422)


def test_slice5_registry_codes_all_registered() -> None:
    for code in (
        "KEYCLOAK_UNAVAILABLE", "USER_NOT_FOUND", "USER_EXISTS",
        "INVALID_EMAIL", "INVALID_USERNAME", "INVALID_ROLE", "INVALID_CHAIN",
        "SELF_LOCKOUT", "SELF_DISABLE",
        "TENANT_EXISTS", "TENANT_NOT_FOUND",
        "DOMAIN_EXISTS", "DOMAIN_NOT_FOUND",
        "PERMISSION_NOT_FOUND", "UNKNOWN_FLAG", "UNKNOWN_ANALYZER_MODE",
        "POLICY_INVALID",
    ):
        assert code in ERROR_REGISTRY, f"Missing: {code}"


def test_keycloak_unavailable_retryable_and_others_not() -> None:
    assert ERROR_REGISTRY["KEYCLOAK_UNAVAILABLE"].retryable is True
    for code in ("SELF_LOCKOUT", "SELF_DISABLE", "USER_EXISTS", "TENANT_EXISTS",
                 "INVALID_ROLE", "UNKNOWN_FLAG"):
        assert ERROR_REGISTRY[code].retryable is False, f"{code} should not be retryable"
