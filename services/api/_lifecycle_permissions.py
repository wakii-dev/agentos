"""The ``workflow.*`` / ``issue.*`` permission catalog (T-28 · T-29).

``services/api/permissions.py`` stays the ONE registry of permission → default
roles. This module only **declares** the lifecycle entries as data, so the registry
can splat them in with a single line (handoff INTEGRATION REQUEST **IR-L1**):

    from ._lifecycle_permissions import lifecycle_permissions
    _PERMISSION_LIST: tuple[Permission, ...] = (
        ...,
        *lifecycle_permissions(Permission, _ALL_ROLES),
    )

The registry is **never mutated at import time** here. A sibling module that did
that (``_workforce_permissions.register_rows()``) turns two hand-pinned RBAC tests
red simply by being imported, because ``app.py`` then sees a different
``PERMISSIONS`` dict than the one the tests assert on. Declaring data and letting
the registry own registration keeps import side-effect free.

Why the defaults look the way they do (SDD ch.1 §1.3)
-----------------------------------------------------
A person composing their OWN process is self-service: "yêu cầu / tạo mới ở phạm vi
cá nhân … không cần duyệt". So the authoring verbs default to "any authenticated
role", exactly like the carried ``teams.list`` / ``recording.manage`` and the
sibling ``workers.read`` / ``skill.create`` entries. The REAL boundary is never
this role tuple — it is **row-level ownership + tenant isolation**, enforced in
:mod:`services.api._workflows_lifecycle` (``resolve_target`` / ``assert_can_write``)
and by the fail-closed ``auth.tenant_of``. Narrowing any of them is a matrix edit
(no redeploy), not a code change.

Three entries are deliberately NOT open:

``workflow.publish_wide``
    the approver half of SDD §1.4 — publishing at ``department`` scope or wider, or
    publishing a workflow whose delegation level is L3+, needs an approver. Named
    here instead of hardcoding an approver tuple at the call site, which is exactly
    the drift the registry exists to prevent.
``workflow.unarchive``
    admin-class with the un-removable admin floor ("archived → un-archive (admin)").
``workflow.transfer_any``
    re-homing SOMEONE ELSE's process ("chuyển chủ khi owner nghỉ việc" — admin).
    An owner handing over their own process only needs ``workflow.transfer``.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

from .auth import Principal, require_permission

logger = logging.getLogger("agentos.api.lifecycle_permissions")

#: Approver group — mirrors the carried ``_REVIEWER_GROUP`` (approver + admin).
APPROVER_ROLES = ("finance.approver", "platform.admin")
#: Admin-only group — mirrors the carried ``_ADMIN_ONLY``.
ADMIN_ONLY = ("platform.admin",)


@dataclass(frozen=True)
class LifecyclePermissionSpec:
    """One declared permission: key, label, and how it resolves by default.

    ``open_to_all`` means "any authenticated principal holding a valid app role"
    (the registry resolves those dynamically to the current role set);
    ``admin_floor`` means ``platform.admin`` can never be removed from it.
    """

    key: str
    label: str
    open_to_all: bool = False
    admin_floor: bool = False
    roles: tuple[str, ...] = ()


LIFECYCLE_PERMISSION_SPECS: tuple[LifecyclePermissionSpec, ...] = (
    # ── Workflow lifecycle (T-28) ────────────────────────────────────────────
    LifecyclePermissionSpec("workflow.read", "Đọc quy trình + lịch sử phiên bản",
                            open_to_all=True),
    LifecyclePermissionSpec("workflow.create", "Tạo quy trình (bản nháp)",
                            open_to_all=True),
    LifecyclePermissionSpec("workflow.edit",
                            "Sửa quy trình mình sở hữu + tạo phiên bản nháp",
                            open_to_all=True),
    LifecyclePermissionSpec("workflow.clone", "Nhân bản quy trình đọc được",
                            open_to_all=True),
    LifecyclePermissionSpec("workflow.publish",
                            "Publish quy trình (phạm vi cá nhân)", open_to_all=True),
    LifecyclePermissionSpec("workflow.publish_wide",
                            "Duyệt publish quy trình ở phạm vi bộ phận/tenant hoặc L≥3",
                            roles=APPROVER_ROLES),
    LifecyclePermissionSpec("workflow.deprecate",
                            "Thu hồi / lưu trữ quy trình mình sở hữu", open_to_all=True),
    LifecyclePermissionSpec("workflow.delete",
                            "Xoá (soft) quy trình mình sở hữu", open_to_all=True),
    LifecyclePermissionSpec("workflow.transfer",
                            "Chuyển chủ sở hữu quy trình mình sở hữu", open_to_all=True),
    LifecyclePermissionSpec("workflow.transfer_any",
                            "Chuyển chủ sở hữu quy trình của người khác (admin)",
                            roles=ADMIN_ONLY, admin_floor=True),
    LifecyclePermissionSpec("workflow.unarchive",
                            "Phục hồi quy trình đã lưu trữ (admin)",
                            roles=ADMIN_ONLY, admin_floor=True),
    # ── Report-an-error (T-29) ───────────────────────────────────────────────
    LifecyclePermissionSpec("issue.report", "Báo sai kết quả / bước / kỹ năng",
                            open_to_all=True),
    LifecyclePermissionSpec("issue.triage",
                            "Phân loại / xử lý / đóng báo sai của đối tượng mình sở hữu",
                            open_to_all=True),
)

LIFECYCLE_PERMISSIONS: dict[str, LifecyclePermissionSpec] = {
    spec.key: spec for spec in LIFECYCLE_PERMISSION_SPECS
}


def lifecycle_permissions(permission_cls, all_roles: tuple[str, ...]) -> tuple:
    """Build the registry entries for ``permissions.py`` (IR-L1).

    ``permission_cls`` is that module's ``Permission`` dataclass and ``all_roles``
    its ``_ALL_ROLES`` snapshot — injected rather than imported so this module stays
    import-safe (no cycle with ``permissions`` → ``auth`` → ``require_permission``).
    """
    return tuple(
        permission_cls(
            spec.key,
            all_roles if spec.open_to_all else spec.roles,
            spec.label,
            admin_floor=spec.admin_floor,
            open_to_all=spec.open_to_all,
        )
        for spec in LIFECYCLE_PERMISSION_SPECS
    )


def default_roles_for(key: str, all_roles: tuple[str, ...]) -> tuple[str, ...]:
    """The role set a key resolves to by default (open-to-all → every valid role)."""
    spec = LIFECYCLE_PERMISSIONS[key]
    return tuple(all_roles) if spec.open_to_all else spec.roles


def require_lifecycle_permission(key: str):
    """FastAPI dependency gating a ``workflow.*`` / ``issue.*`` permission.

    Delegates to the canonical :func:`auth.require_permission`, i.e. the RBAC matrix
    (DB override → code default, fail-safe DENY) through the ONE authorization
    evaluator — every key is registered in ``permissions.PERMISSIONS`` (TD-0453
    removed the pre-registration role-set fallback, a second, dead authorization
    path). An unknown key raises at import, mirroring ``require_permission``'s
    fail-on-boot validation: a typo must crash the API, never silently 403 in prod.
    """
    if key not in LIFECYCLE_PERMISSIONS:
        raise ValueError(
            f"require_lifecycle_permission: unknown permission {key!r}; must be in "
            f"{sorted(LIFECYCLE_PERMISSIONS)}")
    return require_permission(key)


def has_lifecycle_permission(p: Principal, key: str) -> bool:
    """Whether ``p`` holds ``key`` right now — used for the approver / admin checks.

    Goes through the ONE authorization evaluator, so an admin re-mapping
    ``workflow.publish_wide`` takes effect without a redeploy. Never raises for a
    known key: the caller turns a ``False`` into the 403 that explains an approver
    is needed.
    """
    if key not in LIFECYCLE_PERMISSIONS:
        raise ValueError(f"unknown lifecycle permission {key!r}")
    from .authz_evaluator import authorize
    return bool(authorize(p, key).allow)


__all__ = [
    "ADMIN_ONLY",
    "APPROVER_ROLES",
    "LIFECYCLE_PERMISSIONS",
    "LIFECYCLE_PERMISSION_SPECS",
    "LifecyclePermissionSpec",
    "default_roles_for",
    "has_lifecycle_permission",
    "lifecycle_permissions",
    "require_lifecycle_permission",
]
