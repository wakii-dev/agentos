"""Admin Users API — Keycloak-backed (spec docs/specs/admin-users-keycloak.html).

Identity lives in Keycloak (there is no DB ``users`` table), so this router talks
to the Keycloak Admin REST API through ``KeycloakAdminClient`` (confidential
service-account ``agentos-admin``). It powers the ``/admin/users`` page: list
users + their app-roles/tenant, create a user, reconcile multi-role mappings, and
enable/disable (soft-delete) a user.

SECURITY (spec R-3/R-6):
  * Every endpoint gates on the admin-class permission ``rbac.admin`` (same as
    ``/admin/roles``) — deny-by-default; non-admin → 403.
  * Only realm roles ∈ ``VALID_ROLES`` are ever read/written — system roles
    (``default-roles-*``, ``offline_access``, ``uma_authorization``) are never touched.
  * Tenant (R-1/TD-0628): create joins exactly one ``/chains/<chain>`` group (sole human
    tenant source; ``_admin_users_chain``), else 409 ``CONFIGURATION_REQUIRED``.
  * Anti-lockout (Q-3): an admin cannot remove ``platform.admin`` from THEMSELVES
    nor disable themselves (compared by username).
  * The admin client failing / its secret missing → 503 (never an ambiguous 500);
    the secret is never logged.
"""
from __future__ import annotations

import logging
import re
import secrets as _secrets

import httpx
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from .auth import VALID_ROLES, Principal, require_permission
from .errors import canonical_errors, workflow_problem
from ._admin_helpers import chain_group_missing_problem, keycloak_create_unavailable_problem
from ._admin_users_chain import ChainGroupMissingError, resolve_chain_group, sync_chain_group
from ._admin_users_roles import apply_app_roles, read_app_roles, resolve_namespaces

logger = logging.getLogger(__name__)

router = APIRouter(tags=["admin-users"])

# Lenient on purpose: the realm's own users use TLD-less internal addresses
# (e.g. finance.lead@local), so require only `local-part@domain` (both non-empty,
# no spaces) rather than a public-style TLD — else we'd reject the very format
# Keycloak already holds.
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+$")
# System realm roles that must NEVER be added/removed by this feature.
_SYSTEM_ROLE_PREFIXES = ("default-roles-",)
_SYSTEM_ROLES = frozenset({"offline_access", "uma_authorization"})


# ── helpers ───────────────────────────────────────────────────────────────────

def _get_admin_client():
    """Resolve the realm-admin client, mapping unavailability → 503 canonical."""
    from services.runtime.keycloak_client import get_keycloak_admin_client
    try:
        return get_keycloak_admin_client()
    except RuntimeError as exc:
        logger.warning("keycloak admin client unavailable: %s", exc)
        raise workflow_problem(
            "KEYCLOAK_UNAVAILABLE",
            detail="Dịch vụ quản lý người dùng (Keycloak) tạm thời không khả dụng.",
            detail_en="The identity management service (Keycloak) is temporarily unavailable.",
            resolution="Thử lại sau. Nếu lỗi tiếp diễn, liên hệ quản trị viên hệ thống.",
            resolution_en="Try again later. If the problem continues, contact a system administrator.",
            scope="admin_users", phase="admin",
            phase_label="Quản lý người dùng", phase_label_en="User management",
            step_name="Kết nối dịch vụ", step_name_en="Service connection",
            step_task="Xác thực và quản lý người dùng qua Keycloak.",
            step_task_en="Authenticate and manage users via Keycloak.",
        )


def _allowed_chains() -> set[str]:
    """The set of valid tenant slugs a user may belong to (excludes the ``frt``
    hub). Sourced from the tenant registry; fail-safe to the closed enum."""
    try:
        from services.runtime.tenant_registry import list_tenants
        slugs = {t["slug"] for t in list_tenants(active_only=False)}
        slugs.discard("frt")
        if slugs:
            return slugs
    except Exception:  # noqa: BLE001 — fail-safe to the known chain enum
        pass
    return {"fptshop", "long_chau"}


def _attr_first(attributes: object, key: str) -> str:
    """First element of a Keycloak multi-valued user attribute, or ''."""
    if not isinstance(attributes, dict):
        return ""
    vals = attributes.get(key)
    if isinstance(vals, list) and vals:
        return str(vals[0])
    if isinstance(vals, str):
        return vals
    return ""


def _to_contract(user: dict, roles: list[str]) -> dict:
    """Map a Keycloak UserRep (+ its resolved app-roles) → the FE contract shape."""
    first = user.get("firstName") or ""
    last = user.get("lastName") or ""
    name = (user.get("name") or f"{first} {last}").strip()
    attrs = user.get("attributes")
    return {
        "id": user.get("id", ""),
        "username": user.get("username", ""),
        "name": name,
        "email": user.get("email", ""),
        "department": _attr_first(attrs, "department"),
        "chain": _attr_first(attrs, "chain"),
        "roles": roles,
        "enabled": bool(user.get("enabled", False)),
    }


def _validate_roles(roles: list[str]) -> None:
    """422 unless every requested role ∈ VALID_ROLES (and not a system role)."""
    bad = [r for r in roles
           if r not in VALID_ROLES
           or r in _SYSTEM_ROLES
           or any(r.startswith(p) for p in _SYSTEM_ROLE_PREFIXES)]
    if bad:
        raise workflow_problem(
            "INVALID_ROLE",
            detail=f"Các vai trò sau không hợp lệ: {sorted(set(bad))}.",
            detail_en=f"The following roles are not valid: {sorted(set(bad))}.",
            resolution="Chọn vai trò từ danh sách hợp lệ của hệ thống.",
            resolution_en="Select roles from the system's valid role list.",
            scope="admin_users", phase="admin",
            phase_label="Quản lý người dùng", phase_label_en="User management",
            step_name="Gán vai trò", step_name_en="Assign roles",
            step_task="Chọn vai trò hợp lệ cho người dùng.",
            step_task_en="Select valid roles for the user.",
            field="roles",
        )

# ── request bodies ────────────────────────────────────────────────────────────

class CreateUserBody(BaseModel):
    username: str
    email: str
    name: str | None = None
    chain: str
    roles: list[str] = []
    temporary_password: str | None = None


class SetUserRolesBody(BaseModel):
    roles: list[str]


class SetUserEnabledBody(BaseModel):
    enabled: bool


# ── endpoints ─────────────────────────────────────────────────────────────────

@router.get("/admin/users")
@canonical_errors("KEYCLOAK_UNAVAILABLE")
async def list_users(
    search: str | None = None, first: int = 0, max: int = 200,
    p: Principal = Depends(require_permission("rbac.admin")),
) -> list[dict]:
    """List realm users (bare JSON array). ``platform.admin`` is a super-admin →
    sees ALL tenants' users (Q-1; no tenant filter). Each item carries the user's
    app-roles (∩ VALID_ROLES) + chain/department from KC attributes."""
    client = _get_admin_client()
    try:
        users = client.list_users(first=first, max=max, search=search)
        ns = resolve_namespaces(client)
        out = []
        for u in users:
            uid = u.get("id")
            roles = read_app_roles(client, uid, ns) if uid else []
            out.append(_to_contract(u, roles))
        return out
    except (RuntimeError, httpx.HTTPError) as exc:
        logger.warning("keycloak admin list_users failed: %s", exc)
        raise workflow_problem(
            "KEYCLOAK_UNAVAILABLE",
            detail="Dịch vụ quản lý người dùng không phản hồi khi tải danh sách người dùng.",
            detail_en="The identity service did not respond while listing users.",
            resolution="Vui lòng thử lại sau ít phút. Nếu lỗi tiếp diễn, liên hệ quản trị hệ thống.",
            resolution_en="Please try again shortly. If the problem persists, contact a system administrator.",
            scope="admin_users", phase="admin",
            phase_label="Quản trị người dùng", phase_label_en="User administration",
            step_name="Tải danh sách", step_name_en="Load list",
            step_task="Lấy danh sách người dùng từ dịch vụ định danh.",
            step_task_en="Fetch the user list from the identity service.",
        ) from exc


@router.post("/admin/users", status_code=201)
@canonical_errors("INVALID_USERNAME", "INVALID_EMAIL", "INVALID_CHAIN", "INVALID_ROLE",
                  "USER_EXISTS", "CONFIGURATION_REQUIRED", "KEYCLOAK_UNAVAILABLE")
async def create_user(
    body: CreateUserBody,
    p: Principal = Depends(require_permission("rbac.admin")),
) -> dict:
    """Create a Keycloak user (enabled), set a (temporary) password, assign the
    requested app-roles. 422 on a bad role / chain / email; 409 on a duplicate."""
    username = (body.username or "").strip()
    if not username:
        raise workflow_problem(
            "INVALID_USERNAME",
            detail="Tên đăng nhập là bắt buộc.",
            detail_en="Username is required.",
            resolution="Nhập tên đăng nhập cho người dùng mới.",
            resolution_en="Enter a username for the new user.",
            scope="admin_users", phase="admin",
            phase_label="Quản lý người dùng", phase_label_en="User management",
            step_name="Tạo người dùng", step_name_en="Create user",
            step_task="Điền đầy đủ thông tin người dùng.",
            step_task_en="Fill in all user details.",
            field="username",
        )
    email = (body.email or "").strip()
    if not email or not _EMAIL_RE.match(email):
        raise workflow_problem(
            "INVALID_EMAIL",
            detail="Địa chỉ email không hợp lệ hoặc bị bỏ trống.",
            detail_en="The email address is invalid or empty.",
            resolution="Nhập địa chỉ email hợp lệ (ví dụ: user@company.com).",
            resolution_en="Enter a valid email address (e.g. user@company.com).",
            scope="admin_users", phase="admin",
            phase_label="Quản lý người dùng", phase_label_en="User management",
            step_name="Tạo người dùng", step_name_en="Create user",
            step_task="Nhập email hợp lệ.",
            step_task_en="Enter a valid email.",
            field="email",
        )
    if body.chain not in _allowed_chains():
        raise workflow_problem(
            "INVALID_CHAIN",
            detail=f"Tenant '{body.chain}' không hợp lệ. Chọn một trong: {sorted(_allowed_chains())}.",
            detail_en=f"Tenant '{body.chain}' is not valid. Choose one of: {sorted(_allowed_chains())}.",
            resolution="Chọn tenant hợp lệ từ danh sách.",
            resolution_en="Select a valid tenant from the list.",
            scope="admin_users", phase="admin",
            phase_label="Quản lý người dùng", phase_label_en="User management",
            step_name="Tạo người dùng", step_name_en="Create user",
            step_task="Chọn tenant hợp lệ.",
            step_task_en="Select a valid tenant.",
            field="chain",
        )
    _validate_roles(body.roles)

    client = _get_admin_client()
    attributes: dict[str, list[str]] = {"chain": [body.chain]}
    name = (body.name or "").strip()
    first_name = name.split(" ", 1)[0] if name else ""
    last_name = name.split(" ", 1)[1] if name and " " in name else ""
    payload = {
        "username": username, "email": email, "enabled": True,
        "firstName": first_name, "lastName": last_name, "attributes": attributes,
    }
    password = body.temporary_password or _secrets.token_urlsafe(12)
    from services.runtime.keycloak_client import KeycloakConflictError
    try:
        chain_group = resolve_chain_group(client, body.chain)
    except ChainGroupMissingError as exc:
        raise chain_group_missing_problem(body.chain) from exc
    except (RuntimeError, httpx.HTTPError) as exc:
        logger.warning("keycloak admin chain-group lookup failed: %s", exc)
        raise keycloak_create_unavailable_problem() from exc
    try:
        uid = client.create_user(payload)
    except KeycloakConflictError:
        raise workflow_problem(
            "USER_EXISTS",
            detail=f"Tên đăng nhập '{username}' đã tồn tại.",
            detail_en=f"Username '{username}' already exists.",
            resolution="Chọn tên đăng nhập khác hoặc liên hệ quản trị viên.",
            resolution_en="Choose a different username or contact an administrator.",
            scope="admin_users", phase="admin",
            phase_label="Quản lý người dùng", phase_label_en="User management",
            step_name="Tạo người dùng", step_name_en="Create user",
            step_task="Đặt tên đăng nhập duy nhất.",
            step_task_en="Set a unique username.",
            field="username",
        )
    except (RuntimeError, httpx.HTTPError) as exc:
        logger.warning("keycloak admin create_user failed: %s", exc)
        raise keycloak_create_unavailable_problem() from exc

    try:
        client.set_user_password(uid, password, temporary=True)
        sync_chain_group(client, uid, body.chain, chain_group)
        if body.roles:
            apply_app_roles(client, uid, body.roles, resolve_namespaces(client))
    except (RuntimeError, httpx.HTTPError) as exc:
        logger.warning("keycloak admin create_user post-step failed (%s); rolling back orphaned user", exc)
        try:
            client.delete_user(uid)
        except (RuntimeError, httpx.HTTPError) as cleanup_exc:
            logger.warning("rollback delete of orphaned user failed: %s", cleanup_exc)
        raise workflow_problem(
            "KEYCLOAK_UNAVAILABLE",
            detail="Không thể hoàn tất tạo người dùng do dịch vụ không phản hồi.",
            detail_en="Could not complete user creation because the identity service did not respond.",
            resolution="Thử lại sau. Nếu lỗi tiếp diễn, liên hệ quản trị viên hệ thống.",
            resolution_en="Try again later. If the problem continues, contact a system administrator.",
            scope="admin_users", phase="admin",
            phase_label="Quản lý người dùng", phase_label_en="User management",
            step_name="Tạo người dùng", step_name_en="Create user",
            step_task="Hoàn tất thiết lập tài khoản.",
            step_task_en="Complete account setup.",
        )
    return {"id": uid}


@router.put("/admin/users/{user_id}/roles")
@canonical_errors("INVALID_ROLE", "SELF_LOCKOUT", "KEYCLOAK_UNAVAILABLE")
async def set_user_roles(
    user_id: str, body: SetUserRolesBody,
    p: Principal = Depends(require_permission("rbac.admin")),
) -> dict:
    """Reconcile a user's app-role set to ``body.roles`` (desired)."""
    desired = sorted(set(body.roles))
    _validate_roles(desired)

    client = _get_admin_client()
    try:
        target = client.get_user(user_id)
        ns = resolve_namespaces(client)
        current_app = set(read_app_roles(client, user_id, ns))
        desired_set = set(desired)

        if (target.get("username") == p.username
                and "platform.admin" in current_app
                and "platform.admin" not in desired_set):
            raise workflow_problem(
                "SELF_LOCKOUT",
                detail="Không thể xóa vai trò platform.admin của chính mình.",
                detail_en="Cannot remove the platform.admin role from yourself.",
                resolution="Nhờ một admin khác thay đổi vai trò của bạn nếu cần.",
                resolution_en="Ask another admin to change your role if needed.",
                scope="admin_users", phase="admin",
                phase_label="Quản lý người dùng", phase_label_en="User management",
                step_name="Gán vai trò", step_name_en="Assign roles",
                step_task="Cập nhật vai trò người dùng.",
                step_task_en="Update user roles.",
                resource_id=user_id,
            )

        apply_app_roles(client, user_id, desired, ns)
        return {"ok": True}
    except (RuntimeError, httpx.HTTPError) as exc:
        logger.warning("keycloak admin set_user_roles failed: %s", exc)
        raise workflow_problem(
            "KEYCLOAK_UNAVAILABLE",
            detail="Dịch vụ quản lý người dùng không phản hồi khi cập nhật vai trò.",
            detail_en="The identity service did not respond while updating roles.",
            resolution="Thử lại sau.",
            resolution_en="Try again later.",
            scope="admin_users", phase="admin",
            phase_label="Quản lý người dùng", phase_label_en="User management",
            step_name="Gán vai trò", step_name_en="Assign roles",
            step_task="Cập nhật vai trò người dùng.",
            step_task_en="Update user roles.",
            resource_id=user_id,
        )


@router.put("/admin/users/{user_id}/enabled")
@canonical_errors("SELF_DISABLE", "KEYCLOAK_UNAVAILABLE")
async def set_user_enabled(
    user_id: str, body: SetUserEnabledBody,
    p: Principal = Depends(require_permission("rbac.admin")),
) -> dict:
    """Enable/disable (soft-delete) a user. Anti-lockout: an admin cannot disable themselves."""
    client = _get_admin_client()
    try:
        target = client.get_user(user_id)
        if target.get("username") == p.username and not body.enabled:
            raise workflow_problem(
                "SELF_DISABLE",
                detail="Không thể tự vô hiệu hóa tài khoản của mình.",
                detail_en="Cannot disable your own account.",
                resolution="Nhờ một admin khác vô hiệu hóa tài khoản của bạn nếu cần.",
                resolution_en="Ask another admin to disable your account if needed.",
                scope="admin_users", phase="admin",
                phase_label="Quản lý người dùng", phase_label_en="User management",
                step_name="Đổi trạng thái", step_name_en="Change status",
                step_task="Vô hiệu hóa tài khoản người dùng.",
                step_task_en="Disable a user account.",
                resource_id=user_id,
            )
        client.set_user_enabled(user_id, body.enabled)
        return {"ok": True}
    except (RuntimeError, httpx.HTTPError) as exc:
        logger.warning("keycloak admin set_user_enabled failed: %s", exc)
        raise workflow_problem(
            "KEYCLOAK_UNAVAILABLE",
            detail="Dịch vụ quản lý người dùng không phản hồi khi đổi trạng thái.",
            detail_en="The identity service did not respond while changing status.",
            resolution="Thử lại sau.",
            resolution_en="Try again later.",
            scope="admin_users", phase="admin",
            phase_label="Quản lý người dùng", phase_label_en="User management",
            step_name="Đổi trạng thái", step_name_en="Change status",
            step_task="Cập nhật trạng thái tài khoản.",
            step_task_en="Update account status.",
            resource_id=user_id,
        )
