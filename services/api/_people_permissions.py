"""The ``people.*`` permission catalog (spec cross-tenant-staff R-1, D-1) — declared here,
registered in ONE place (``services/api/permissions.py`` splats it, the same shape as
:mod:`services.api._workforce_permissions`; the registry is never mutated at import).

``people.cross_tenant.manage`` = "Nhân sự của phòng": a lead of the person's HOME tenant
grants / revokes "làm việc ở đơn vị khác". Default roles = the domain lead roles of
``auth.VALID_ROLES`` (not ``kb.lead`` — a KB review level, B 2026-11-13 OQ-3) +
``platform.admin``; overridable through the RBAC matrix like every permission. Not
admin-floor (it is a department capability, not platform governance).

:data:`LEAD_ROLES` is ALSO the source of a lead's departments (spec D-10 / AD-6:
``ams.lead`` → department ``ams``, ``finance.tax_lead`` → ``finance``) —
``runtime.workers.cross_tenant_staff.dept_keys`` reads it, so the roles that may manage
and the roles that define a department are one list.
"""
from __future__ import annotations

PERMISSION_CROSS_TENANT_MANAGE = "people.cross_tenant.manage"

#: The domain lead roles (each ∈ ``auth.VALID_ROLES``; asserted by the registry at boot).
LEAD_ROLES: tuple[str, ...] = (
    "finance.tax_lead", "hr.lead", "legal.lead", "ecommerce.lead", "marketing.lead",
    "ams.lead",
)
#: Default role set of ``people.cross_tenant.manage``.
CROSS_TENANT_MANAGE_ROLES: tuple[str, ...] = (*LEAD_ROLES, "platform.admin")


def people_permissions(permission_cls) -> tuple:
    """The registry entries for ``permissions.py`` (``permission_cls`` injected to stay
    import-safe — no cycle with ``permissions`` → ``auth``)."""
    return (
        permission_cls(PERMISSION_CROSS_TENANT_MANAGE, CROSS_TENANT_MANAGE_ROLES,
                       "Cấp/gỡ quyền làm việc ở đơn vị khác cho nhân sự của phòng"),
    )


__all__ = ["CROSS_TENANT_MANAGE_ROLES", "LEAD_ROLES", "PERMISSION_CROSS_TENANT_MANAGE",
           "people_permissions"]
