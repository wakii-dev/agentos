"""Shared guard + error mapping for the ``/skills`` surface.

One place for the three things every skill route needs, so neither router
re-implements them:

* **the permission gate** — :func:`require_skill_permission`;
* **the caller facts** — :func:`skill_actor` (tenant, subject, admin?), with tenant
  resolved by the fail-closed ``auth.tenant_of``;
* **the error contract** — :func:`skill_errors`, which turns the runtime's typed
  skill exceptions into the HTTP statuses the API contract declares:
  404 ``NotFound`` · 403 ``Forbidden`` · 409 ``Conflict`` · 422 ``UnprocessableEntity``.
"""
from __future__ import annotations

import logging
from contextlib import contextmanager
from typing import Iterator

from ..runtime.skills import (
    SkillApprovalRequired, SkillConflict, SkillNotFound, SkillValidationError,
)
from ._skill_permissions import SKILL_PERMISSIONS
from .auth import Principal, require_permission, tenant_of
from .error_models import ValidationIssue
from .errors import safe_issue_code, workflow_problem

logger = logging.getLogger("agentos.api.skills_access")


def require_skill_permission(key: str):
    """FastAPI dependency gating a ``skill.*`` permission — deny by default.

    Delegates to the canonical ``auth.require_permission``, i.e. the RBAC matrix
    (DB override → code default, fail-safe deny) through the ONE evaluator —
    every ``skill.*`` key is registered in ``permissions.PERMISSIONS`` (TD-0453
    removed the pre-registration fallback, which had become a second, dead
    authorization path). An unknown key raises at import, mirroring
    ``require_permission``'s fail-on-boot validation (a typo must crash the API,
    not silently 403 in prod).
    """
    if key not in SKILL_PERMISSIONS:
        raise ValueError(
            f"require_skill_permission: unknown permission {key!r}; must be in "
            f"{sorted(SKILL_PERMISSIONS)}")
    return require_permission(key)


def has_skill_permission(p: Principal, key: str) -> bool:
    """Whether ``p`` holds ``key`` right now — used for the approver check.

    Goes through the ONE authorization evaluator, so an admin re-mapping
    ``skill.publish_wide`` takes effect without a redeploy. Never raises for a known
    key: the caller turns a False into the 403 that explains an approver is needed.
    """
    if key not in SKILL_PERMISSIONS:
        raise ValueError(f"unknown skill permission {key!r}")
    from .authz_evaluator import authorize
    return bool(authorize(p, key).allow)


def skill_actor(p: Principal) -> tuple[str, str, bool]:
    """``(tenant_id, actor_sub, is_admin)`` for a human principal.

    ``tenant_of`` is fail-closed: a token with no chain claim is a 403, never a
    guess, so a skill can never be written into the wrong tenant.
    """
    return tenant_of(p), p.username, bool(p.is_admin)


#: ``code → (resolution_vi, resolution_en)`` — the detail is the runtime's own
#: message (it names the exact rule that failed), the resolution is the next step.
_SKILL_RESOLUTIONS: dict[str, tuple[str, str]] = {
    "SKILL_NOT_FOUND": (
        "Kiểm tra lại mã kỹ năng hoặc chọn từ danh sách.",
        "Check the skill id or pick one from the list."),
    "PERMISSION_DENIED": (
        "Liên hệ người sở hữu kỹ năng để được cấp quyền.",
        "Ask the skill's owner for access."),
    "SKILL_GATE_CLOSED": (
        "Gửi kỹ năng cho người duyệt có quyền chia sẻ rộng.",
        "Send the skill to an approver who may share it widely."),
    "VALIDATION_ERROR": (
        "Sửa các trường được liệt kê rồi gửi lại.",
        "Correct the listed fields and retry."),
    "SKILL_CONFLICT": (
        "Tải lại kỹ năng để xem trạng thái hiện tại rồi thử lại.",
        "Reload the skill to see its current state, then retry."),
}


def _skill_problem(code: str, message: str, resource: str,
                   errors: list[ValidationIssue] | None = None):
    r_vi, r_en = _SKILL_RESOLUTIONS[code]
    return workflow_problem(
        code, detail=message, detail_en=message,
        resolution=r_vi, resolution_en=r_en,
        scope=resource, phase="skill",
        phase_label="Kỹ năng", phase_label_en="Skills",
        errors=errors)


def _issues(raw: list[dict]) -> list[ValidationIssue]:
    return [
        ValidationIssue(
            code=safe_issue_code(item.get("code")),
            detail=str(item.get("message") or "Giá trị chưa hợp lệ."),
            pointer=str(item.get("path") or "") or None,
        )
        for item in raw
    ]


@contextmanager
def skill_errors(resource: str = "skill") -> Iterator[None]:
    """Map the runtime's typed skill failures onto the canonical error contract.

    Same RFC 9457 problem shape (``workflow_problem`` + ``error_registry``) as
    ``/workflows/*`` and ``/workers/*`` (TD-0444), so one FE error path covers the
    whole wizard: 404 ``SKILL_NOT_FOUND`` · 403 ``PERMISSION_DENIED`` /
    ``SKILL_GATE_CLOSED`` · 422 ``VALIDATION_ERROR`` (structured findings in
    ``errors``) · 409 ``SKILL_CONFLICT``.
    """
    try:
        yield
    except SkillNotFound as exc:
        raise _skill_problem("SKILL_NOT_FOUND", str(exc) or f"{resource} not found",
                             resource) from exc
    except PermissionError as exc:
        raise _skill_problem("PERMISSION_DENIED",
                             str(exc) or f"{resource} is owned by someone else",
                             resource) from exc
    except SkillApprovalRequired as exc:
        raise _skill_problem("SKILL_GATE_CLOSED",
                             str(exc) or "publishing needs an approver", resource) from exc
    except SkillValidationError as exc:
        raise _skill_problem("VALIDATION_ERROR", str(exc) or f"{resource} is invalid",
                             resource, errors=_issues(exc.errors) or None) from exc
    except SkillConflict as exc:
        raise _skill_problem("SKILL_CONFLICT", str(exc) or f"{resource} state conflict",
                             resource) from exc


def get_store():
    """The ONE process store the app owns (same accessor the carried routers use)."""
    from .app import get_store as _app_get_store
    return _app_get_store()


__all__ = [
    "get_store",
    "has_skill_permission",
    "require_skill_permission",
    "skill_actor",
    "skill_errors",
]
