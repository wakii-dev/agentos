"""The ``workers.*`` permission catalog (T-2) — declared here, registered in ONE place.

``services/api/permissions.py`` stays the single registry of permission → default
roles; this module only **declares** the roster entries as data so the registry can
splat them in with one line (the same shape as its siblings
:mod:`services.api._skill_permissions` / :mod:`services.api._lifecycle_permissions`):

    from ._workforce_permissions import workforce_permissions
    _PERMISSION_LIST: tuple[Permission, ...] = (
        ...,
        *workforce_permissions(Permission, _ALL_ROLES),
    )

**The registry is never mutated at import time here.** The first version of this
module spliced the rows into ``permissions.PERMISSIONS`` from a module-level
``register_rows()`` call, which turned two hand-pinned RBAC tests red merely by
being imported (``routes_workers`` / ``routes_org_chart`` import it, ``app.py``
imports those) — and, worse, made two callers see a different ``PERMISSIONS``
dict depending on import order. Declaring data and letting the registry own
registration removes that whole failure class (handoff workforce-be IR-W1 +
lifecycle §7).

Why three keys and not one per endpoint:

* ``workers.read``  — list / read / org-chart. Open to any authenticated role:
  seeing the digital employees of your own department is not a finance
  capability, and the row-level visibility predicate
  (``runtime/workers/roster_store._scope_sql``) is the real boundary. Same posture
  as ``teams.list`` / ``uploads.create``.
* ``workers.write`` — create / patch / transfer / archive. Open to any
  authenticated role because creating your OWN ``personal`` digital employee is
  self-service; OWNERSHIP (owner / manager / admin, checked in the handler) is
  the actual control.
* ``workers.publish`` — create or re-scope a worker whose visibility is
  ``department`` / ``tenant`` / ``ho``. The contract requires "the matching
  publish permission" for those, so sharing beyond yourself is the narrow gate
  (tax lead + admin by default, still overridable per tenant via the matrix).

The error-code rows below stay an interim splice: ``error_registry.py`` is still
a shared hot spot this wave reserves for a later integration pass, and that
splice is purely ADDITIVE to a different registry (it never changed what
``PERMISSIONS`` contains, so it was not part of the failure class above).
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

logger = logging.getLogger("agentos.api.workforce_permissions")

#: Default roles for the NON-open-to-all row (narrow gate; matrix-overridable).
PUBLISH_DEFAULT_ROLES: tuple[str, ...] = ("finance.tax_lead", "platform.admin")


@dataclass(frozen=True)
class WorkforcePermissionSpec:
    """One declared permission: key, label, and how it resolves by default.

    ``open_to_all`` means "any authenticated principal holding a valid app role"
    (the registry resolves those dynamically to the current role set).
    """

    key: str
    label: str
    open_to_all: bool = False
    roles: tuple[str, ...] = ()


WORKFORCE_PERMISSION_SPECS: tuple[WorkforcePermissionSpec, ...] = (
    WorkforcePermissionSpec("workers.read", "Xem nhân viên số và sơ đồ tổ chức",
                            open_to_all=True),
    WorkforcePermissionSpec("workers.write",
                            "Tạo/sửa/chuyển/lưu trữ nhân viên số mình sở hữu",
                            open_to_all=True),
    WorkforcePermissionSpec("workers.publish",
                            "Chia sẻ nhân viên số cho bộ phận/tenant/hội sở",
                            roles=PUBLISH_DEFAULT_ROLES),
)

WORKFORCE_PERMISSIONS: dict[str, WorkforcePermissionSpec] = {
    spec.key: spec for spec in WORKFORCE_PERMISSION_SPECS
}

#: Keys the workforce routes gate on — the contract test asserts every
#: ``require_permission`` literal in those routers appears here.
WORKFORCE_PERMISSION_KEYS: tuple[str, ...] = tuple(WORKFORCE_PERMISSIONS)


def workforce_permissions(permission_cls, all_roles: tuple[str, ...]) -> tuple:
    """Build the registry entries for ``permissions.py`` (IR-W1).

    ``permission_cls`` is that module's ``Permission`` dataclass and ``all_roles``
    its ``_ALL_ROLES`` snapshot — injected rather than imported so this module stays
    import-safe (no cycle with ``permissions`` → ``auth`` → ``require_permission``).
    """
    return tuple(
        permission_cls(
            spec.key,
            all_roles if spec.open_to_all else spec.roles,
            spec.label,
            open_to_all=spec.open_to_all,
        )
        for spec in WORKFORCE_PERMISSION_SPECS
    )


def default_roles_for(key: str, all_roles: tuple[str, ...]) -> tuple[str, ...]:
    """The role set a key resolves to by default (open-to-all → every valid role)."""
    spec = WORKFORCE_PERMISSIONS[key]
    return tuple(all_roles) if spec.open_to_all else spec.roles


# ── Error codes ──────────────────────────────────────────────────────────────
# Interim splice (see the module docstring): ``errors.canonical_errors`` /
# ``workflow_problem`` resolve a code through ``error_registry.ERROR_REGISTRY`` at
# decorator-construction time, and ``error_registry.py`` is a shared hot spot this
# wave reserves for a later pass. The roster surface needs three codes the catalog
# does not carry yet — the carried v2 worker codes (``WORKER_NAME_INVALID`` /
# ``WORKER_CONFIG_INVALID``, both 400 and both about the retired v2 fields) do not
# express "a contract field is invalid" (422) or "you are not the owner" (403).
#
#: ``(code, slug, category, status, title_vi, title_en)``
WORKFORCE_ERROR_ROWS: tuple[tuple[str, str, str, int, str, str], ...] = (
    ("WORKER_INVALID", "worker-invalid", "validation", 422,
     "Thông tin nhân viên số chưa hợp lệ", "The worker details are invalid"),
    ("WORKER_FORBIDDEN", "worker-forbidden", "permission", 403,
     "Không có quyền sửa nhân viên số này", "You may not change this worker"),
    ("WORKER_PUBLISH_FORBIDDEN", "worker-publish-forbidden", "permission", 403,
     "Không có quyền chia sẻ nhân viên số", "You may not share this worker"),
)


def register_error_codes() -> list[str]:
    """Splice any MISSING workforce error code into the live error registry.

    Idempotent, additive-only (a code already in ``_DEFINITIONS`` wins) and
    validated by ``ErrorDefinition`` itself. Returns the codes it added.
    """
    from .error_models import ErrorCategory
    from . import error_registry as reg

    added: list[str] = []
    for code, slug, category, status, title_vi, title_en in WORKFORCE_ERROR_ROWS:
        if code in reg.ERROR_REGISTRY:
            continue
        reg.ERROR_REGISTRY[code] = reg.ErrorDefinition(
            code, slug, ErrorCategory(category), status, False, title_vi, title_en)
        added.append(code)
    if added:
        logger.info(
            "Registered %d interim workforce error code(s): %s — move them into "
            "error_registry._DEFINITIONS and delete this splice (INTEGRATION REQUEST)",
            len(added), ", ".join(added))
    return added


# Registered at import: ``routes_workers`` / ``routes_org_chart`` import this module
# above their first ``canonical_errors`` decorator, which is evaluated at module
# import — so the error codes must exist by then. (The PERMISSION rows are NOT
# registered here; ``permissions.py`` owns that — see the module docstring.)
register_error_codes()


__all__ = [
    "PUBLISH_DEFAULT_ROLES", "WORKFORCE_ERROR_ROWS", "WORKFORCE_PERMISSIONS",
    "WORKFORCE_PERMISSION_KEYS", "WORKFORCE_PERMISSION_SPECS",
    "WorkforcePermissionSpec", "default_roles_for", "register_error_codes",
    "workforce_permissions",
]
