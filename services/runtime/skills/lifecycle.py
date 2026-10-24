"""Skill lifecycle: publish · deprecate · archive · unarchive · clone.

Implements the state machine of SDD §1.4 exactly once, for every caller:

``tested → published vN``
    gate signature present on THAT version + approver when the scope is
    ``department`` and wider or the delegation level is L3+; the version becomes the
    skill's ``current_version_id`` and every dependent is OFFERED the upgrade.
``published → deprecated``
    reason required, replacement optional-but-recorded; blocks new use.
``deprecated → archived``
    only after the grace window AND with no active reference (a published workflow
    pinning it, or an active schedule of such a workflow) — an admin may force it,
    and the force is audited.
``archived → published``
    admin only, with a reason.

Nothing is hard-deleted here: a published version is evidence for a pinned run.
"""
from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any

from . import SkillApprovalRequired, SkillConflict, SkillNotFound, SkillValidationError
from .dependents import active_schedules_for_skill, propose_skill_upgrade, skill_dependents
from .rows import require_visibility
from .store import (
    get_skill, get_skill_for_write, get_version_row, latest_version_row, read_own,
)

logger = logging.getLogger("agentos.runtime.skills.lifecycle")

#: Scopes whose publish needs an approver (SDD §1.4: personal is self-service).
WIDE_SCOPES = ("department", "tenant", "ho")

#: Scope of a shared LIBRARY definition (factory R-20): publishing at it needs the
#: review of a skill-library maintainer (``skill.library.publish`` → role
#: ``skill.library.maintainer``), on top of the approver rule — a workflow builder
#: never publishes a definition other teams will bind to.
LIBRARY_SCOPE = "ho"

#: Default grace window between deprecate and archive (SDD §1.4 "policy, mặc định
#: 30 ngày"). A policy row may override it later; the constant lives here, in the
#: module that owns the rule, not scattered at call sites.
GRACE_DAYS = 30


def needs_approver(store, *, skill_type: str, target_visibility: str) -> dict:
    """Why (or whether) publishing needs an approver — a deterministic verdict.

    Two independent triggers, both from SDD §1.4:

    * **scope** — sharing beyond ``personal``;
    * **delegation level** — L3+, decided by the ONE canonical helper
      ``workers.delegation_hint.requires_human_approval`` (never a local re-count of
      the level, which is how two answers appear).
    """
    from ..workers.delegation_hint import requires_human_approval
    wide = target_visibility in WIDE_SCOPES
    try:
        high_delegation = bool(requires_human_approval(skill_type))
    except Exception as exc:  # noqa: BLE001 — unknown type ⇒ fail SAFE (needs approval)
        logger.warning("delegation level unknown for skill_type %r (%s) — "
                       "treating as approval-required", skill_type, exc)
        high_delegation = True
    return {
        "required": bool(wide or high_delegation),
        "wide_scope": wide,
        "high_delegation": high_delegation,
        # L3+ also owes the Responsible-AI checklist before merge/activation
        # (rules.md §11). Surfaced so the approver UI can demand it; attaching the
        # artefact itself is governance scope, not T-27.
        "rai_checklist_required": high_delegation,
    }


def publish_skill(store, tenant_id: str, skill_id: str, *, version: str, actor_sub: str,
                  visibility: str | None = None, is_admin: bool = False,
                  is_approver: bool = False, is_library_maintainer: bool = False) -> dict:
    """Publish ``version`` at ``visibility`` (default: the skill's current scope).

    Order of checks is deliberate: archived → gate → approver → transition. A person
    who edited after a green trial must hear "re-run the trial", not the useless
    "cannot publish from state 'draft'" (the gate is the actionable fact).
    """
    row = get_skill_for_write(store, tenant_id, skill_id, actor_sub=actor_sub,
                              is_admin=is_admin)
    if row["status"] == "archived":
        raise SkillConflict("unarchive the skill before publishing it")
    if row["status"] == "deprecated":
        raise SkillConflict(
            "a deprecated skill cannot be published — clone it or point at its replacement")
    target_visibility = require_visibility(visibility or row["visibility"])
    version_row = get_version_row(store, tenant_id, skill_id, version)
    if not version_row.get("gate_signature"):
        raise SkillConflict(
            f"version {version} has no passed trial — run the trial and record its "
            "gate signature (POST /skills/{skill_id}/tested) before publishing")

    if target_visibility == LIBRARY_SCOPE and not is_library_maintainer:
        raise SkillConflict(
            "a shared library definition is published only after a skill-library "
            "maintainer review (skill.library.publish)")
    approval = needs_approver(store, skill_type=row["skill_type"],
                              target_visibility=target_visibility)
    if approval["required"] and not (is_approver or is_admin):
        raise SkillApprovalRequired(
            "publishing at scope '%s'%s needs an approver" % (
                target_visibility,
                " (delegation level L3+)" if approval["high_delegation"] else ""))

    previous = row.get("current_version")
    now = store._now()
    with store._conn() as c:
        store._exec(
            c,
            "UPDATE skills SET status='published', current_version_id=%s, "
            "visibility=%s, updated_at=%s WHERE id=%s AND tenant_id=%s",
            (version_row["id"], target_visibility, now, skill_id, tenant_id))
    store.audit(event_type="skill.published", actor=actor_sub, tenant_id=tenant_id,
                payload={"skill_id": skill_id, "version": version,
                         "version_id": version_row["id"],
                         "visibility": target_visibility,
                         "previous_version": previous,
                         "approval": approval,
                         "library_review": target_visibility == LIBRARY_SCOPE})
    proposals: list[dict] = []
    if previous and previous != version:
        proposals = propose_skill_upgrade(
            store, tenant_id, skill_id, from_version=previous, to_version=version,
            actor_sub=actor_sub)
    return {
        "status": "published",
        "skill_id": skill_id,
        "version": version,
        "visibility": target_visibility,
        "approval": approval,
        "upgrade_proposals": proposals,
    }


def deprecate_skill(store, tenant_id: str, skill_id: str, *, reason: str, actor_sub: str,
                    replaced_by: str | None = None, is_admin: bool = False) -> dict:
    """Mark the skill deprecated: no new use, consumers pointed at a replacement.

    ``reason`` is mandatory (SDD §1.4) — a deprecation nobody can explain is how a
    catalog rots. ``replaced_by`` must be a readable skill of the same tenant when
    given, so the pointer can never dangle across tenants.
    """
    row = get_skill_for_write(store, tenant_id, skill_id, actor_sub=actor_sub,
                              is_admin=is_admin)
    clean_reason = (reason or "").strip()
    if not clean_reason:
        raise SkillValidationError("reason must not be empty")
    if row["status"] in ("draft", "tested"):
        raise SkillConflict(
            "an unpublished skill is deleted, not deprecated "
            "(DELETE /skills/{skill_id})")
    if row["status"] == "archived":
        raise SkillConflict("an archived skill is already out of the catalog")
    if replaced_by:
        if replaced_by == skill_id:
            raise SkillValidationError("replaced_by must not be the skill itself")
        try:
            get_skill(store, tenant_id, replaced_by, actor_sub=actor_sub, is_admin=True)
        except SkillNotFound as exc:
            raise SkillValidationError(
                f"unknown replaced_by {replaced_by!r}") from exc
    now = store._now()
    with store._conn() as c:
        store._exec(c, "UPDATE skills SET status='deprecated', replaced_by=%s, "
                       "updated_at=%s WHERE id=%s AND tenant_id=%s",
                    (replaced_by, now, skill_id, tenant_id))
    store.audit(event_type="skill.deprecated", actor=actor_sub, tenant_id=tenant_id,
                payload={"skill_id": skill_id, "reason": clean_reason,
                         "replaced_by": replaced_by,
                         "grace_days": GRACE_DAYS})
    proposals = _propose_replacement(store, tenant_id, skill_id, replaced_by,
                                     actor_sub) if replaced_by else []
    return {"status": "deprecated", "skill_id": skill_id,
            "version": row.get("current_version"), "replaced_by": replaced_by,
            "grace_until": _grace_until(store, tenant_id, skill_id),
            "upgrade_proposals": proposals}


#: Audit event of a per-VERSION deprecation (S1e TD-1975). The skill row keeps its status:
#: its current version stays in use; only NEW pins of the deprecated version are refused.
VERSION_DEPRECATED_EVENT = "skill.version_deprecated"

DEPRECATED_VERSIONS_SQL = (
    "SELECT DISTINCT payload_json->>'version' AS version FROM audit_events "
    "WHERE event_type=%s AND tenant_id=%s AND payload_json->>'skill_id'=%s")


#: Workflows whose CURRENT version pins ``skill_id@version`` (any non-archived status: a
#: tested workflow would publish the pin later). Older versions of a workflow do not run.
CURRENT_PINS_SQL = """
SELECT DISTINCT w.id FROM workflows w
  JOIN workflow_versions wv ON wv.id = w.current_version_id
  CROSS JOIN LATERAL jsonb_array_elements(
      CASE WHEN jsonb_typeof(wv.skill_refs) = 'array' THEN wv.skill_refs
           ELSE '[]'::jsonb END) AS ref
 WHERE w.tenant_id = %s AND w.status <> 'archived'
   AND ref->>'skill_id' = %s AND ref->>'version' = %s
"""


def deprecated_versions(store, conn, tenant_id: str, skill_id: str) -> set[str]:
    """Versions of ``skill_id`` deprecated by :func:`deprecate_version` — read from the
    AUDIT LOG like :func:`deprecated_at` (the decision record; no second column)."""
    rows = store._fetchall(conn, DEPRECATED_VERSIONS_SQL,
                           (VERSION_DEPRECATED_EVENT, tenant_id, skill_id))
    return {str(dict(r)["version"]) for r in rows}


def deprecate_version(store, tenant_id: str, skill_id: str, *, version: str, reason: str,
                      actor_sub: str, is_admin: bool = False) -> dict:
    """Deprecate ONE published, superseded version (no new pin of it; running pins stay).

    Refused (``SkillConflict``) for the CURRENT version (deprecate the skill instead) and
    while a published workflow still pins the version — the pins are verified here, from
    ``workflow_versions.skill_refs``, never assumed. Idempotent: a second call returns the
    same result without a second audit row.
    """
    row = get_skill_for_write(store, tenant_id, skill_id, actor_sub=actor_sub,
                              is_admin=is_admin)
    clean_reason = (reason or "").strip()
    if not clean_reason:
        raise SkillValidationError("reason must not be empty")
    version_row = get_version_row(store, tenant_id, skill_id, version)
    if not version_row.get("gate_signature"):
        raise SkillConflict(f"version {version} was never published — delete the draft")
    current = row.get("current_version")
    if version == current:
        raise SkillConflict(
            f"{version} is the current version — deprecate the skill (deprecate_skill) "
            "or publish its replacement first")
    with store._conn() as c:
        pins = sorted(str(dict(r)["id"]) for r in store._fetchall(
            c, CURRENT_PINS_SQL, (tenant_id, skill_id, version)))
        already = version in deprecated_versions(store, c, tenant_id, skill_id)
    if pins:
        raise SkillConflict(f"{skill_id}@{version} is still pinned by workflow(s) {pins} "
                            f"— move them to {current} first")
    if not already:
        store.audit(event_type=VERSION_DEPRECATED_EVENT, actor=actor_sub,
                    tenant_id=tenant_id,
                    payload={"skill_id": skill_id, "version": version,
                             "reason": clean_reason, "replaced_by_version": current})
    return {"status": "deprecated", "skill_id": skill_id, "version": version,
            "replaced_by_version": current, "already": already}


def _propose_replacement(store, tenant_id: str, skill_id: str, replaced_by: str,
                         actor_sub: str) -> list[dict]:
    """Deprecate ⇒ one upgrade proposal per workflow that uses the skill (R-20).

    Old usages keep running (pins are immutable); the owner is OFFERED the move to
    ``<replaced_by>@<its current version>``. Grouped by the pinned version so each
    proposal states the truthful ``from_version``.
    """
    from .dependents import propose_upgrades

    with store._conn() as c:
        cur = store._fetchone(
            c, "SELECT v.version FROM skills s JOIN skill_versions v "
               "ON v.id = s.current_version_id WHERE s.id=%s AND s.tenant_id=%s",
            (replaced_by, tenant_id))
    to_version = f"{replaced_by}@{cur['version'] if cur else 'unpublished'}"
    by_pin: dict[str, set[str]] = {}
    for dep in skill_dependents(store, tenant_id, skill_id):
        by_pin.setdefault(str(dep.get("pinned_version") or ""), set()).add(dep["workflow_id"])
    proposals: list[dict] = []
    for pinned, workflows in sorted(by_pin.items()):
        proposals += propose_upgrades(
            store, tenant_id, dep_kind="skill", dep_id=skill_id, from_version=pinned,
            to_version=to_version, targets=[("workflow", w) for w in sorted(workflows)],
            actor_sub=actor_sub)
    return proposals


def deprecated_at(store, tenant_id: str, skill_id: str) -> Any:
    """When the skill was last deprecated, read from the AUDIT LOG.

    The audit row is the durable record of *when the decision was made*;
    ``skills.updated_at`` is not (any later metadata edit moves it, which would
    silently extend or shorten the grace window). No new column, no second
    timestamp to keep in sync.
    """
    with store._conn() as c:
        row = store._fetchone(
            c,
            "SELECT MAX(created_at) AS at FROM audit_events "
            "WHERE event_type='skill.deprecated' AND tenant_id=%s "
            "AND payload_json->>'skill_id'=%s",
            (tenant_id, skill_id))
    return dict(row).get("at") if row else None


def _grace_deadline(store, tenant_id: str, skill_id: str) -> Any:
    """End of the grace window as an AWARE ``datetime`` (``None`` when never
    deprecated). Kept as a datetime on purpose: comparing ISO STRINGS whose UTC
    offsets differ (PG returns +00, the app clock is +07) orders them wrongly, which
    would let an archive through mid-grace."""
    at = deprecated_at(store, tenant_id, skill_id)
    return None if at is None else at + timedelta(days=GRACE_DAYS)


def _grace_until(store, tenant_id: str, skill_id: str) -> str | None:
    deadline = _grace_deadline(store, tenant_id, skill_id)
    return None if deadline is None else deadline.isoformat()


def archive_skill(store, tenant_id: str, skill_id: str, *, actor_sub: str,
                  reason: str = "", force: bool = False,
                  is_admin: bool = False) -> dict:
    """Hide a deprecated skill from the catalog (soft — rows and evidence stay).

    Blocked while anything active still references it: a published workflow version
    pinning it, or an active schedule of such a workflow. A platform admin may
    ``force`` past the block; the force is recorded in the audit payload, because
    "an admin overrode the safety check" is exactly what an auditor needs to see.
    """
    row = get_skill_for_write(store, tenant_id, skill_id, actor_sub=actor_sub,
                              is_admin=is_admin)
    if row["status"] == "archived":
        return {"status": "archived", "skill_id": skill_id,
                "version": row.get("current_version")}
    if row["status"] != "deprecated":
        raise SkillConflict("deprecate the skill before archiving it")
    blockers = {
        "workflows": skill_dependents(store, tenant_id, skill_id, active_only=True),
        "schedules": active_schedules_for_skill(store, tenant_id, skill_id),
    }
    blocked = bool(blockers["workflows"] or blockers["schedules"])
    if blocked and not (force and is_admin):
        raise SkillConflict(
            "still referenced by %d published workflow version(s) and %d active "
            "schedule(s) — migrate them first"
            % (len(blockers["workflows"]), len(blockers["schedules"])))
    grace_deadline = _grace_deadline(store, tenant_id, skill_id)
    if grace_deadline is not None and grace_deadline > store._now() \
            and not (force and is_admin):
        raise SkillConflict(
            f"grace window runs until {grace_deadline.isoformat()} — archive after "
            "it, or ask an admin to force")
    now = store._now()
    with store._conn() as c:
        store._exec(c, "UPDATE skills SET status='archived', updated_at=%s "
                       "WHERE id=%s AND tenant_id=%s", (now, skill_id, tenant_id))
    store.audit(event_type="skill.archived", actor=actor_sub, tenant_id=tenant_id,
                payload={"skill_id": skill_id, "reason": (reason or "").strip(),
                         "forced": bool(blocked and force and is_admin),
                         "blocked_workflows": len(blockers["workflows"]),
                         "blocked_schedules": len(blockers["schedules"])})
    return {"status": "archived", "skill_id": skill_id,
            "version": row.get("current_version")}


def unarchive_skill(store, tenant_id: str, skill_id: str, *, actor_sub: str,
                    reason: str, is_admin: bool = False) -> dict:
    """Bring an archived skill back (admin only, with a reason — SDD §1.4).

    It returns to ``published`` when it still has a current version, else to
    ``draft``: a skill with nothing published must not re-enter the catalog as if it
    had been proven.
    """
    if not is_admin:
        raise PermissionError("un-archiving a skill is a platform-admin action")
    clean_reason = (reason or "").strip()
    if not clean_reason:
        raise SkillValidationError("reason must not be empty")
    row = get_skill(store, tenant_id, skill_id, actor_sub=actor_sub, is_admin=True)
    if row["status"] != "archived":
        raise SkillConflict(f"skill is {row['status']}, not archived")
    target = "published" if row.get("current_version_id") else "draft"
    now = store._now()
    with store._conn() as c:
        store._exec(c, "UPDATE skills SET status=%s, updated_at=%s "
                       "WHERE id=%s AND tenant_id=%s", (target, now, skill_id, tenant_id))
    store.audit(event_type="skill.unarchived", actor=actor_sub, tenant_id=tenant_id,
                payload={"skill_id": skill_id, "reason": clean_reason,
                         "status": target})
    return {"status": target, "skill_id": skill_id,
            "version": row.get("current_version")}


def clone_skill(store, tenant_id: str, skill_id: str, *, actor_sub: str,
                name: str | None = None, visibility: str = "personal",
                is_admin: bool = False) -> dict:
    """Fork a readable skill into a new DRAFT owned by the caller.

    Lineage is recorded on the copy (``based_on`` + ``forked_from_version``) and the
    source is untouched (SDD UC-10 "clone không ảnh hưởng gốc"). The copy starts as
    a draft with the source's newest spec captured as its ``1.0.0``: a fork has not
    been trialled in its new context, so it must pass its own gate.
    """
    from .store import create_skill, create_version
    source = get_skill(store, tenant_id, skill_id, actor_sub=actor_sub,
                       is_admin=is_admin)
    if require_visibility(visibility) != "personal":
        # A fork has no trial of its own yet; sharing it is a publish decision.
        raise SkillConflict(
            "clone into a personal draft, then publish it to share — "
            "a fork has no trial of its own yet")
    source_version = latest_version_row(store, tenant_id, skill_id)
    clone = create_skill(
        store, tenant_id, skill_type=source["skill_type"],
        name=(name or f"{source['name']} (bản sao)"), actor_sub=actor_sub,
        description=source.get("description") or "", org_unit_id=None,
        visibility="personal", based_on=skill_id,
        forked_from_version=(source_version or {}).get("version"))
    if source_version and isinstance(source_version.get("spec_json"), dict):
        spec = dict(source_version["spec_json"])
        create_version(store, tenant_id, clone["skill_id"], spec=spec,
                       actor_sub=actor_sub,
                       changelog=f"clone of {skill_id}@{source_version['version']}")
    store.audit(event_type="skill.cloned", actor=actor_sub, tenant_id=tenant_id,
                payload={"skill_id": clone["skill_id"], "based_on": skill_id,
                         "forked_from_version": (source_version or {}).get("version")})
    return read_own(store, tenant_id, clone["skill_id"])


__all__ = [
    "GRACE_DAYS",
    "LIBRARY_SCOPE",
    "WIDE_SCOPES",
    "archive_skill",
    "clone_skill",
    "deprecate_skill",
    "deprecate_version",
    "deprecated_at",
    "deprecated_versions",
    "needs_approver",
    "publish_skill",
    "unarchive_skill",
]
