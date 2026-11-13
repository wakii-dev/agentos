"""``/skills`` — catalog CRUD and immutable version capture (T-27).

Paths, parameters and response shapes follow ``contracts/openapi/agentos-core.yaml``
(``/skills``, ``/skills/{skill_id}``, ``/skills/{skill_id}/versions``) EXACTLY: the
contract is the source of truth, so nothing extra is bolted onto those payloads —
a derived fact a screen needs (is the publish gate open? are there unpublished
changes?) is computable from the versions list, which already carries
``gate_signature`` per version plus the skill's ``current_version_id``.

No ``/api`` prefix on the decorators: the ingress strips it (rules.md §5.6).
Lifecycle verbs (publish / deprecate / …) live in ``routes_skills_lifecycle.py``.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict, Field

from ..runtime.skills import store as skills_store
from ..runtime.skills.rows import serialize
from ._skills_access import (
    get_store, require_skill_permission, skill_actor, skill_errors,
)
from .auth import Principal

logger = logging.getLogger("agentos.api.routes_skills")

router = APIRouter(tags=["skills"])


# ── Bodies (mirror the contract: additionalProperties: false) ────────────────

class SkillCreateBody(BaseModel):
    """Contract ``SkillCreate``."""

    model_config = ConfigDict(extra="forbid")

    skill_type: str = Field(min_length=1)
    name: str = Field(min_length=1)
    description: str = ""
    org_unit_id: str | None = None
    visibility: str = "personal"
    based_on: str | None = None


class SkillPatchBody(BaseModel):
    """Contract ``SkillPatch`` — every field optional."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1)
    description: str | None = None
    org_unit_id: str | None = None
    visibility: str | None = None


class SkillVersionCreateBody(BaseModel):
    """Contract ``SkillVersionCreate``.

    ``bump`` is an ADDITIVE optional field (the contract allows the owner to raise
    the semver at publish time; letting them declare it at capture keeps the number
    on the artefact that changed). Absent → inferred from the diff.
    """

    model_config = ConfigDict(extra="forbid")

    spec: dict
    changelog: str = ""
    bump: str | None = None


# ── Catalog ──────────────────────────────────────────────────────────────────

@router.get("/skills")
async def list_skills(
    skill_type: str | None = Query(default=None),
    visibility: str | None = Query(default=None),
    status: str | None = Query(default=None),
    q: str | None = Query(default=None, max_length=256),
    cursor: str | None = Query(default=None),
    limit: int = Query(default=skills_store.DEFAULT_LIMIT, ge=1, le=200),
    p: Principal = Depends(require_skill_permission("skill.read")),
) -> dict:
    """A page of the skills visible to the caller (contract ``SkillPage``).

    This is also the WIZARD PICKER source (SDD §1.10 "picker wizard đọc từ đây"):
    the picker asks for ``status=published``, which is exactly the set another
    workflow may bind to — no separate endpoint, no second definition of "usable".
    """
    tenant_id, actor_sub, is_admin = skill_actor(p)
    store = get_store()
    with skill_errors():
        return skills_store.list_skills(
            store, tenant_id, actor_sub=actor_sub, is_admin=is_admin,
            skill_type=skill_type, visibility=visibility, status=status, q=q,
            cursor=cursor, limit=limit)


@router.post("/skills", status_code=201)
async def create_skill(
    body: SkillCreateBody,
    p: Principal = Depends(require_skill_permission("skill.create")),
) -> dict:
    """Create a draft skill owned by the caller (contract ``Skill``).

    ``based_on`` records lineage only; copying a spec is what ``/clone`` does, so a
    hand-written ``based_on`` cannot smuggle in another skill's definition.
    """
    tenant_id, actor_sub, _ = skill_actor(p)
    store = get_store()
    with skill_errors():
        return skills_store.create_skill(
            store, tenant_id, skill_type=body.skill_type, name=body.name,
            actor_sub=actor_sub, description=body.description,
            org_unit_id=body.org_unit_id, visibility=body.visibility,
            based_on=body.based_on)


@router.get("/skills/{skill_id}")
async def get_skill(
    skill_id: str,
    p: Principal = Depends(require_skill_permission("skill.read")),
) -> dict:
    """One skill (contract ``Skill``). Outside the caller's read scope → 404."""
    tenant_id, actor_sub, is_admin = skill_actor(p)
    store = get_store()
    with skill_errors():
        row = skills_store.get_skill(store, tenant_id, skill_id, actor_sub=actor_sub,
                                     is_admin=is_admin)
    return serialize(row)


@router.patch("/skills/{skill_id}")
async def update_skill(
    skill_id: str,
    body: SkillPatchBody,
    p: Principal = Depends(require_skill_permission("skill.edit")),
) -> dict:
    """Patch a skill's metadata (contract ``Skill``).

    Owner or admin only. The spec is not patchable: a behaviour change is a new
    version, which is what keeps a pinned run reproducible.
    """
    tenant_id, actor_sub, is_admin = skill_actor(p)
    store = get_store()
    fields = body.model_dump(exclude_unset=True)
    with skill_errors():
        return skills_store.update_skill(
            store, tenant_id, skill_id, actor_sub=actor_sub, is_admin=is_admin,
            **fields)


@router.delete("/skills/{skill_id}")
async def delete_skill(
    skill_id: str,
    p: Principal = Depends(require_skill_permission("skill.delete")),
) -> dict:
    """Hard-delete a never-published draft; anything published is a 409.

    Not in the OpenAPI document yet — the "D" of the CRUD this task owns, and the
    SDD §1.4 rule "draft personal: hard delete; đã publish: chỉ soft (archived)".
    Recorded as a contract INTEGRATION REQUEST (IR-S1).
    """
    tenant_id, actor_sub, is_admin = skill_actor(p)
    store = get_store()
    with skill_errors():
        return skills_store.delete_draft(store, tenant_id, skill_id,
                                         actor_sub=actor_sub, is_admin=is_admin)


# ── Versions ─────────────────────────────────────────────────────────────────

@router.get("/skills/{skill_id}/versions")
async def list_skill_versions(
    skill_id: str,
    p: Principal = Depends(require_skill_permission("skill.read")),
) -> list[dict]:
    """Immutable versions, newest first by semver (contract ``SkillVersion[]``).

    ``gate_signature`` per version + the skill's ``current_version_id`` is what a
    screen uses to decide "publish is available" / "there are unpublished changes" —
    derived by the consumer rather than duplicated as flags on the skill row.
    """
    tenant_id, actor_sub, is_admin = skill_actor(p)
    store = get_store()
    with skill_errors():
        return skills_store.list_versions(store, tenant_id, skill_id,
                                          actor_sub=actor_sub, is_admin=is_admin)


@router.post("/skills/{skill_id}/versions", status_code=201)
async def create_skill_version(
    skill_id: str,
    body: SkillVersionCreateBody,
    p: Principal = Depends(require_skill_permission("skill.edit")),
) -> dict:
    """Capture the current spec as the next version (contract ``SkillVersion``).

    Validated server-side by the one canonical skill-spec validator. Idempotent by
    CONTENT: re-posting an identical spec returns the existing version instead of
    minting a duplicate, so a retried save cannot inflate the version number. The
    status stays the contract's 201 either way — the contract declares no 200 for
    this operation, and an undeclared status is a contract break, not a nicety.
    """
    tenant_id, actor_sub, is_admin = skill_actor(p)
    store = get_store()
    with skill_errors():
        return skills_store.create_version(
            store, tenant_id, skill_id, spec=body.spec, actor_sub=actor_sub,
            changelog=body.changelog, bump=body.bump, is_admin=is_admin)


__all__ = ["router"]
