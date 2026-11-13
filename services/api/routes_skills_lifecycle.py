"""``/skills/{skill_id}/…`` lifecycle verbs (T-27).

``publish`` and ``deprecate`` follow ``contracts/openapi/agentos-core.yaml``
(request bodies ``SkillPublish`` / ``SkillDeprecate``, response
``SkillLifecycleAck``) exactly. The remaining verbs are the ones SDD §1.10 lists
for the skill surface but the OpenAPI document does not carry yet — ``tested``,
``archive``, ``unarchive``, ``clone``, ``dependents`` — and are recorded as contract
INTEGRATION REQUESTS in the handoff (IR-S1) rather than guessed into the document
from here.

The state machine itself lives in ``runtime/skills/lifecycle.py``; these handlers
only resolve the caller (tenant / owner / approver / admin) and map errors.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field

from ..runtime.skills import dependents as skill_dependents_mod
from ..runtime.skills import lifecycle, store as skills_store
from ._skills_access import (
    get_store, has_skill_permission, require_skill_permission, skill_actor,
    skill_errors,
)
from .auth import Principal

logger = logging.getLogger("agentos.api.routes_skills_lifecycle")

router = APIRouter(tags=["skills"])


class SkillTestedBody(BaseModel):
    """Record a PASSED trial for one version and open the publish gate.

    ``gate_signature`` is the hash of the op-chain the trial ran — produced by
    ``runtime.skills.versioning.gate_signature`` and RE-COMPUTED server-side, so a
    green verdict from a different chain cannot unlock publish.
    """

    model_config = ConfigDict(extra="forbid")

    version: str = Field(min_length=1)
    gate_signature: str = Field(min_length=1)


class SkillPublishBody(BaseModel):
    """Contract ``SkillPublish``."""

    model_config = ConfigDict(extra="forbid")

    version: str = Field(min_length=1)
    visibility: str | None = None


class SkillDeprecateBody(BaseModel):
    """Contract ``SkillDeprecate``."""

    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=1)
    replaced_by: str | None = None


class SkillArchiveBody(BaseModel):
    """Archive a deprecated skill; ``force`` is admin-only and audited."""

    model_config = ConfigDict(extra="forbid")

    reason: str = ""
    force: bool = False


class SkillUnarchiveBody(BaseModel):
    """Un-archive (admin, with a reason — SDD §1.4)."""

    model_config = ConfigDict(extra="forbid")

    reason: str = Field(min_length=1)


class SkillCloneBody(BaseModel):
    """Fork a readable skill into a personal draft owned by the caller."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1)
    visibility: str = "personal"


def _ack(result: dict) -> dict:
    """Trim a lifecycle result to the contract's ``SkillLifecycleAck``.

    The richer facts (approval verdict, upgrade proposals created) are NOT smuggled
    into this payload — the contract declares ``additionalProperties: false``. They
    are in the audit trail, and the offers are readable through the upgrade-proposal
    surface, so there is exactly one source for each.
    """
    return {"status": result["status"], "skill_id": result["skill_id"],
            "version": result.get("version")}


@router.post("/skills/{skill_id}/tested")
async def mark_skill_tested(
    skill_id: str,
    body: SkillTestedBody,
    p: Principal = Depends(require_skill_permission("skill.edit")),
) -> dict:
    """``draft → tested``: a passed trial, verified, opens the publish gate.

    Without this seam the gate could never open and nothing would ever be
    publishable — it is where the trial / dry-run (T-26) reports its verdict into
    the lifecycle.
    """
    tenant_id, actor_sub, is_admin = skill_actor(p)
    store = get_store()
    with skill_errors():
        return skills_store.mark_tested(
            store, tenant_id, skill_id, version=body.version,
            signature=body.gate_signature, actor_sub=actor_sub, is_admin=is_admin)


@router.post("/skills/{skill_id}/publish")
async def publish_skill(
    skill_id: str,
    body: SkillPublishBody,
    p: Principal = Depends(require_skill_permission("skill.publish")),
) -> dict:
    """Publish a tested version at the requested scope (contract ack).

    Personal scope is self-service; ``department`` and wider — or an L3+ delegation
    level — needs an approver, resolved through the RBAC matrix
    (``skill.publish_wide``) rather than a role tuple hardcoded here.
    """
    tenant_id, actor_sub, is_admin = skill_actor(p)
    store = get_store()
    is_approver = has_skill_permission(p, "skill.publish_wide")
    with skill_errors():
        result = lifecycle.publish_skill(
            store, tenant_id, skill_id, version=body.version, actor_sub=actor_sub,
            visibility=body.visibility, is_admin=is_admin, is_approver=is_approver,
            is_library_maintainer=has_skill_permission(p, "skill.library.publish"))
    return _ack(result)


@router.post("/skills/{skill_id}/deprecate")
async def deprecate_skill(
    skill_id: str,
    body: SkillDeprecateBody,
    p: Principal = Depends(require_skill_permission("skill.deprecate")),
) -> dict:
    """Deprecate a published skill and point consumers at its replacement."""
    tenant_id, actor_sub, is_admin = skill_actor(p)
    store = get_store()
    with skill_errors():
        result = lifecycle.deprecate_skill(
            store, tenant_id, skill_id, reason=body.reason, actor_sub=actor_sub,
            replaced_by=body.replaced_by, is_admin=is_admin)
    return _ack(result)


@router.post("/skills/{skill_id}/archive")
async def archive_skill(
    skill_id: str,
    body: SkillArchiveBody,
    p: Principal = Depends(require_skill_permission("skill.deprecate")),
) -> dict:
    """Hide a deprecated skill from the catalog (soft; evidence is kept).

    Blocked while a published workflow version or an active schedule still pins it,
    and until the grace window has run out. An admin may ``force`` past both; the
    force is audited.
    """
    tenant_id, actor_sub, is_admin = skill_actor(p)
    store = get_store()
    with skill_errors():
        result = lifecycle.archive_skill(
            store, tenant_id, skill_id, actor_sub=actor_sub, reason=body.reason,
            force=body.force, is_admin=is_admin)
    return _ack(result)


@router.post("/skills/{skill_id}/unarchive")
async def unarchive_skill(
    skill_id: str,
    body: SkillUnarchiveBody,
    p: Principal = Depends(require_skill_permission("skill.unarchive")),
) -> dict:
    """Bring an archived skill back into the catalog (admin + reason)."""
    tenant_id, actor_sub, is_admin = skill_actor(p)
    store = get_store()
    with skill_errors():
        result = lifecycle.unarchive_skill(
            store, tenant_id, skill_id, actor_sub=actor_sub, reason=body.reason,
            is_admin=is_admin)
    return _ack(result)


@router.post("/skills/{skill_id}/clone", status_code=201)
async def clone_skill(
    skill_id: str,
    body: SkillCloneBody,
    p: Principal = Depends(require_skill_permission("skill.clone")),
) -> dict:
    """Fork a readable skill into a personal draft (contract ``Skill``).

    Lineage (``based_on`` + ``forked_from_version``) is recorded on the copy and the
    source is untouched. The copy starts as an untested draft: a fork has not been
    trialled in its new context.
    """
    tenant_id, actor_sub, is_admin = skill_actor(p)
    store = get_store()
    with skill_errors():
        return lifecycle.clone_skill(
            store, tenant_id, skill_id, actor_sub=actor_sub, name=body.name,
            visibility=body.visibility, is_admin=is_admin)


@router.get("/skills/{skill_id}/dependents")
async def list_skill_dependents(
    skill_id: str,
    active_only: bool = Query(default=False),
    p: Principal = Depends(require_skill_permission("skill.read")),
) -> dict:
    """Who depends on this skill, plus the open upgrade offers.

    Read from ``workflow_versions.skill_refs`` — the column the version-pin task
    writes — so there is no second, drifting counter. ``active_only=true`` is the
    set that blocks an archive.
    """
    tenant_id, actor_sub, is_admin = skill_actor(p)
    store = get_store()
    with skill_errors():
        skills_store.get_skill(store, tenant_id, skill_id, actor_sub=actor_sub,
                               is_admin=is_admin)
        rows = skill_dependents_mod.skill_dependents(
            store, tenant_id, skill_id, active_only=active_only)
        schedules = skill_dependents_mod.active_schedules_for_skill(
            store, tenant_id, skill_id)
        proposals = skill_dependents_mod.open_proposals(
            store, tenant_id, dep_kind="skill", dep_id=skill_id)
    return {
        "dependents": rows,
        "count": len(rows),
        "active_schedules": schedules,
        "open_proposals": proposals,
    }


__all__ = ["router"]
