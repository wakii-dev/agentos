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

from fastapi import Depends, HTTPException

from ..runtime.skills import (
    SkillApprovalRequired, SkillConflict, SkillNotFound, SkillValidationError,
)
from ._skill_permissions import SKILL_PERMISSIONS, default_roles_for
from .auth import VALID_ROLES, Principal, current_principal, require_permission, tenant_of

logger = logging.getLogger("agentos.api.skills_access")


def _registry_has(key: str) -> bool:
    """Whether ``permissions.PERMISSIONS`` already carries this key.

    Resolved ONCE per key at import time (the registry is a static module-level
    dict), so the answer cannot change between requests and no import order can
    make two callers disagree.
    """
    from .permissions import PERMISSIONS
    return key in PERMISSIONS


def require_skill_permission(key: str):
    """FastAPI dependency gating a ``skill.*`` permission — deny by default.

    Once ``permissions.py`` carries the entries (INTEGRATION REQUEST IR-S2) this
    delegates to the canonical ``auth.require_permission``, i.e. the RBAC matrix
    (DB override → code default, fail-safe deny) and the single evaluator.

    Until then it enforces EXACTLY that evaluator's code-default fallback — the role
    set declared in ``_skill_permissions`` — so the surface is never ungated while
    the registry line is pending, and the behaviour does not change when it lands.
    An unknown key raises at import, mirroring ``require_permission``'s
    fail-on-boot validation (a typo must crash the API, not silently 403 in prod).
    """
    if key not in SKILL_PERMISSIONS:
        raise ValueError(
            f"require_skill_permission: unknown permission {key!r}; must be in "
            f"{sorted(SKILL_PERMISSIONS)}")
    if _registry_has(key):
        return require_permission(key)

    allowed = default_roles_for(key, tuple(sorted(VALID_ROLES)))

    def dep(p: Principal = Depends(current_principal)) -> Principal:
        if not p.has_any(list(allowed)):
            raise HTTPException(
                403, f"requires one of roles for {key!r}: {list(allowed)}")
        return p

    return dep


def has_skill_permission(p: Principal, key: str) -> bool:
    """Whether ``p`` holds ``key`` right now — used for the approver check.

    Goes through the ONE authorization evaluator when the key is registered, so an
    admin re-mapping ``skill.publish_wide`` takes effect without a redeploy; falls
    back to the declared default role set otherwise. Never raises: the caller turns
    a False into the 403 that explains an approver is needed.
    """
    if key not in SKILL_PERMISSIONS:
        raise ValueError(f"unknown skill permission {key!r}")
    if _registry_has(key):
        from .authz_evaluator import authorize
        return bool(authorize(p, key).allow)
    return p.has_any(list(default_roles_for(key, tuple(sorted(VALID_ROLES)))))


def skill_actor(p: Principal) -> tuple[str, str, bool]:
    """``(tenant_id, actor_sub, is_admin)`` for a human principal.

    ``tenant_of`` is fail-closed: a token with no chain claim is a 403, never a
    guess, so a skill can never be written into the wrong tenant.
    """
    return tenant_of(p), p.username, bool(p.is_admin)


@contextmanager
def skill_errors(resource: str = "skill") -> Iterator[None]:
    """Map the runtime's typed skill failures onto the API error contract.

    The envelope is the platform's existing ``{"detail": ...}`` (api-contract §4) —
    deliberately NOT a new shape. The skill codes are not in
    ``api/error_registry.py`` yet (that file belongs to the error-contract owner);
    adding them is recorded as technical debt in the handoff rather than forked
    here into a second registry.
    """
    try:
        yield
    except SkillNotFound as exc:
        raise HTTPException(404, str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(403, str(exc) or f"{resource} is owned by someone else") from exc
    except SkillApprovalRequired as exc:
        raise HTTPException(403, str(exc)) from exc
    except SkillValidationError as exc:
        detail: object = str(exc)
        if exc.errors:
            detail = {"message": str(exc), "errors": exc.errors}
        raise HTTPException(422, detail) from exc
    except SkillConflict as exc:
        raise HTTPException(409, str(exc)) from exc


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
