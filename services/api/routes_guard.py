"""Content-safety guard admin API (spec ``llm-guardrails`` T-9, R-2/R-10).

Lets a ``guard.admin`` (platform.admin by default) view + edit the guard POLICY
(what topics are blocked, per tenant/surface) and inspect the guard EVENT audit
(what was blocked). The policy is DATA, so an edit takes effect on every replica
immediately via the ``sot_cache`` invalidate in ``update_guard_policy`` — no
redeploy (R-2).

Registered WITHOUT the ``/api`` prefix (ingress rewrite, rules.md §5.6); EVERY route
carries ``require_permission("guard.admin")``.

=========================================  ==========  ==========================
``GET   /guard/policy?surface=``           guard.admin effective policy (+version+source)
``PATCH /guard/policy``                    guard.admin edit (validated, versioned, audited)
``GET   /guard/events?direction=&…``       guard.admin redacted decision audit (keyset page)
``GET   /guard/stats?days=7``              guard.admin counts by category×action×direction
=========================================  ==========  ==========================

Contracts worth stating:

* **tenant comes from the verified identity**, never a body/param — reads + writes
  scope to ``auth.tenant_of(p)`` (the ``chain`` claim). A tenant edit creates a
  ``(tenant, surface)`` override of the platform default (``source`` tells the UI
  which it is looking at).
* **validation is a 422 the screen renders per field** — unknown category, bad
  action, over-long describe each come back as ``{"error":"VALIDATION_ERROR",
  "fields":{<path>: <reason>}}`` (same shape as the KB admin routes).
* **optimistic concurrency** — the editor echoes the override version it loaded
  (``base_version``; 0 when it is still on the inherited default). A mismatch with
  the current override version is a 409, so two admins never silently clobber.
"""
from __future__ import annotations

import logging
from contextlib import contextmanager
from typing import Any, Iterator

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from .auth import Principal, require_permission, tenant_of

logger = logging.getLogger("agentops.api.routes_guard")

router = APIRouter(tags=["guard"])

#: Guard decision vocab (shared with the schema/engine) — bounds the event filters.
_DIRECTIONS = ("input", "output")
_ACTIONS = ("allow", "block", "escalate")
#: Caps for a policy edit (bounded, so an admin edit can't bloat the prompt/row).
_DESCRIBE_MAX = 2000
_ALLOW_EXAMPLE_MAX = 200
_ALLOW_EXAMPLES_MAX_COUNT = 50
_SURFACE_MAX = 120
_SUPPORT_CONTACT_MAX = 200


@contextmanager
def _pooled_conn() -> Iterator[Any]:
    """The repo's single pooled ``dict_row`` door (same as ``_kb_db.kb_connection``):
    commit on clean exit, rollback on error, connection always returned."""
    from .app import get_store

    with get_store()._conn() as conn:  # noqa: SLF001 — the canonical pooled door
        yield conn


def _known_categories() -> frozenset[str]:
    """The canonical policy category names (the keys of the tracked default policy
    fixture) — the single source the PATCH validates ``categories ⊆`` against, so
    the known set never drifts from the seed."""
    from services.runtime.ai.guard.policy_store import load_default_policy_fixture

    return frozenset((load_default_policy_fixture().get("categories") or {}).keys())


# ── Pydantic bodies ───────────────────────────────────────────────────────────
class CategoryRule(BaseModel):
    """One policy group's rule. ``action``/``describe`` are validated in
    :func:`_validate_policy` so every rejection shares the per-field 422 shape
    (a Pydantic ``Field`` constraint would raise FastAPI's different 422 shape)."""

    action: str
    describe: str = ""


class PolicyPatch(BaseModel):
    """A whole-policy edit for ``(tenant, surface)`` (replace semantics — matches
    ``update_guard_policy``). ``base_version`` drives optimistic concurrency."""

    surface: str = Field(default="*", max_length=_SURFACE_MAX)
    base_version: int = Field(..., ge=0)
    categories: dict[str, CategoryRule]
    allow_examples: list[str] = Field(default_factory=list)
    fail_closed: bool = True
    support_contact: str = Field(default="AIX", max_length=_SUPPORT_CONTACT_MAX)


def _field_error(fields: dict[str, str]) -> HTTPException:
    """A 422 the admin screen renders beside the offending field (KB admin shape)."""
    return HTTPException(422, {"error": "VALIDATION_ERROR", "fields": fields})


def _validate_policy(body: PolicyPatch) -> dict[str, str]:
    """Business validation of a policy edit → ``{field_path: reason}`` (empty = OK).

    Enforces: category keys ⊆ the known set, action ∈ the vocab, describe length
    cap, and bounded allow-examples. Returns per-field messages so the route raises
    ONE consolidated 422 the UI can map to inputs."""
    errors: dict[str, str] = {}
    known = _known_categories()
    if not body.categories:
        errors["categories"] = "phải khai ít nhất một nhóm nội dung."
    for name, rule in body.categories.items():
        if name not in known:
            errors[f"categories.{name}"] = (
                f"nhóm không hợp lệ (chỉ nhận: {', '.join(sorted(known))}).")
            continue
        if rule.action not in _ACTIONS:
            errors[f"categories.{name}.action"] = (
                f"hành động chỉ nhận {list(_ACTIONS)}.")
        if len(rule.describe or "") > _DESCRIBE_MAX:
            errors[f"categories.{name}.describe"] = (
                f"mô tả tối đa {_DESCRIBE_MAX} ký tự.")
    if len(body.allow_examples) > _ALLOW_EXAMPLES_MAX_COUNT:
        errors["allow_examples"] = f"tối đa {_ALLOW_EXAMPLES_MAX_COUNT} ví dụ."
    for i, ex in enumerate(body.allow_examples):
        if not isinstance(ex, str) or len(ex) > _ALLOW_EXAMPLE_MAX:
            errors[f"allow_examples.{i}"] = (
                f"mỗi ví dụ là chuỗi tối đa {_ALLOW_EXAMPLE_MAX} ký tự.")
    return errors


# ── Policy resolution helpers ──────────────────────────────────────────────────
def _resolved_source(policy: dict[str, Any], tenant_id: str) -> str:
    """``'tenant'`` when the resolved policy is this tenant's own override, else
    ``'default'`` (the platform default row or the fixture fallback)."""
    return "tenant" if policy.get("tenant_id") == tenant_id else "default"


def _shape_policy(policy: dict[str, Any], tenant_id: str) -> dict[str, Any]:
    """The GET response: the resolved policy + where it came from + the full known
    category set (so the editor can render a group an override dropped)."""
    return {
        "surface": policy.get("surface") or "*",
        "tenant_id": policy.get("tenant_id"),
        "version": int(policy.get("version", 0) or 0),
        "source": _resolved_source(policy, tenant_id),
        "categories": policy.get("categories") or {},
        "allow_examples": policy.get("allow_examples") or [],
        "fail_closed": bool(policy.get("fail_closed", True)),
        "support_contact": policy.get("support_contact") or "AIX",
        "known_categories": sorted(_known_categories()),
    }


def _override_version(conn: Any, tenant_id: str, surface: str) -> int:
    """The current ``(tenant, surface)`` OVERRIDE version, or 0 when none exists yet
    (the tenant is still on the inherited platform default) — the value the
    optimistic ``base_version`` is compared against."""
    with conn.cursor() as cur:
        cur.execute(
            "SELECT version FROM guard_policy "
            "WHERE tenant_id = %s AND surface = %s AND status = 'active'",
            (tenant_id, surface),
        )
        row = cur.fetchone()
    return int(row["version"]) if row else 0


# ── Routes ──────────────────────────────────────────────────────────────────
@router.get("/guard/policy")
async def get_policy(
    surface: str = Query(default="*", max_length=_SURFACE_MAX),
    p: Principal = Depends(require_permission("guard.admin")),
) -> dict:
    """The effective guard policy for the caller's tenant + ``surface`` (tenant
    override > platform default > fixture), with its version + source."""
    from services.runtime.ai.guard.policy_store import get_guard_policy

    tenant_id = tenant_of(p)
    with _pooled_conn() as conn:
        policy = get_guard_policy(conn, tenant_id, surface or "*")
    return _shape_policy(policy, tenant_id)


@router.patch("/guard/policy")
async def patch_policy(
    body: PolicyPatch, p: Principal = Depends(require_permission("guard.admin")),
) -> dict:
    """Edit the policy for the caller's tenant + surface. Validates per field (422),
    enforces optimistic concurrency (409), writes via ``update_guard_policy`` (bumps
    version + invalidates the cache) and audits who."""
    from services.runtime.ai.guard.policy_store import update_guard_policy

    errors = _validate_policy(body)
    if errors:
        raise _field_error(errors)

    tenant_id = tenant_of(p)
    surface = body.surface or "*"
    with _pooled_conn() as conn:
        current = _override_version(conn, tenant_id, surface)
        if body.base_version != current:
            raise HTTPException(409, {
                "error": "VERSION_CONFLICT",
                "detail": "Chính sách đã được người khác cập nhật — tải lại rồi sửa lại.",
                "current_version": current,
            })
        categories = {name: {"action": rule.action, "describe": rule.describe or ""}
                      for name, rule in body.categories.items()}
        policy = update_guard_policy(
            conn, tenant_id=tenant_id, surface=surface, categories=categories,
            allow_examples=[str(e) for e in body.allow_examples],
            fail_closed=bool(body.fail_closed),
            support_contact=(body.support_contact or "AIX").strip() or "AIX",
            updated_by=p.username,
        )
    _audit_policy_edit(p.username, tenant_id, surface, int(policy.get("version", 0) or 0))
    logger.info("guard policy edited tenant=%s surface=%s version=%s by=%s",
                tenant_id, surface, policy.get("version"), p.username)
    return _shape_policy(policy, tenant_id)


def _audit_policy_edit(actor: str, tenant_id: str, surface: str, version: int) -> None:
    """Best-effort audit of WHO changed the content-safety policy (same door as the
    RBAC admin edits). Never breaks the write — the ``updated_by`` column already
    carries the actor on the row itself."""
    try:
        from .app import get_store

        get_store().audit(
            event_type="admin.guard.policy_set", actor=actor,
            payload={"tenant_id": tenant_id, "surface": surface, "version": version},
        )
    except Exception:  # noqa: BLE001 — audit is best-effort; the row records updated_by
        logger.debug("guard: policy-edit audit best-effort failed", exc_info=True)


@router.get("/guard/events")
async def list_events(
    direction: str | None = Query(default=None),
    category: str | None = Query(default=None),
    action: str | None = Query(default=None),
    days: int = Query(default=7, ge=1, le=365),
    limit: int = Query(default=50, ge=1, le=200),
    cursor: str | None = Query(default=None),
    p: Principal = Depends(require_permission("guard.admin")),
) -> dict:
    """Tenant-scoped guard decisions (newest first), REDACTED text only, keyset
    paginated. Invalid ``direction``/``action``/``category`` → 422 per field."""
    from services.runtime.ai.guard.event_query import list_guard_events

    errors: dict[str, str] = {}
    if direction and direction not in _DIRECTIONS:
        errors["direction"] = f"chỉ nhận {list(_DIRECTIONS)}."
    if action and action not in _ACTIONS:
        errors["action"] = f"chỉ nhận {list(_ACTIONS)}."
    if category and category not in _known_categories() and category != "none":
        errors["category"] = "nhóm không hợp lệ."
    if errors:
        raise _field_error(errors)

    tenant_id = tenant_of(p)
    with _pooled_conn() as conn:
        return list_guard_events(
            conn, tenant_id=tenant_id, direction=direction, category=category,
            action=action, days=days, limit=limit, cursor=cursor)


@router.get("/guard/stats")
async def get_stats(
    days: int = Query(default=7, ge=1, le=365),
    p: Principal = Depends(require_permission("guard.admin")),
) -> dict:
    """Counts by ``category × action × direction`` over the window (stats cards)."""
    from services.runtime.ai.guard.event_query import guard_stats

    tenant_id = tenant_of(p)
    with _pooled_conn() as conn:
        return guard_stats(conn, tenant_id=tenant_id, days=days)


__all__ = ["router"]
