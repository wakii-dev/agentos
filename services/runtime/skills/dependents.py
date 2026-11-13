"""Who depends on a skill, and the "a dependency moved on" proposal.

Two facts the lifecycle needs and nothing else owns:

* **dependents** — which published workflow versions pin this skill, read from
  ``workflow_versions.skill_refs`` (``[{skill_id, version}]``), the same column the
  version-pin task (T-26) writes. One query, no cached counter to drift.
* **upgrade proposals** — when a dependency gains a new version (a skill publishes
  vN+1, a recording is rolled back or re-recorded), the dependent's owner is
  OFFERED the move; nothing auto-upgrades (SDD §1.5: "kỹ năng mới vN+1 ⇒ owner quy
  trình nhận đề nghị nâng cấp (diff + trial lại), không tự đổi").

``propose_upgrades`` is deliberately generic over ``dep_kind``: the skill path and
the recording path (T-31 "rollback ⇒ upgrade_proposals") use the SAME function, so
"a dependency moved" is implemented once (rules.md §0 invariant 3).
"""
from __future__ import annotations

import logging
from typing import Any, Iterable
from uuid import uuid4

logger = logging.getLogger("agentos.runtime.skills.dependents")

#: ``upgrade_proposals.target_kind`` vocabulary (migrations/_status_vocab.py).
TARGET_KINDS = ("workflow", "skill")

#: ``dep_kind`` is free text in the schema; these are the values v3 writes.
DEP_KINDS = ("skill", "recording", "pack_table")  # pack_table: S1e TD-1976 Portal edit

_DEPENDENTS_SQL = """
SELECT wv.workflow_id, wv.id AS workflow_version_id, wv.version AS workflow_version,
       w.name AS workflow_name, w.status AS workflow_status, w.owner_sub,
       ref->>'version' AS pinned_version
  FROM workflow_versions wv
  JOIN workflows w ON w.id = wv.workflow_id
  CROSS JOIN LATERAL jsonb_array_elements(
      CASE WHEN jsonb_typeof(wv.skill_refs) = 'array' THEN wv.skill_refs
           ELSE '[]'::jsonb END) AS ref
 WHERE wv.tenant_id = %s AND ref->>'skill_id' = %s
   AND wv.skill_refs @> jsonb_build_array(jsonb_build_object('skill_id', %s::text))
"""


def skill_dependents(store, tenant_id: str, skill_id: str, *,
                     active_only: bool = False) -> list[dict]:
    """Workflow versions that pin ``skill_id``.

    ``active_only=True`` keeps only workflows that can still start NEW runs
    (``status='published'``) — the set that must be empty before an archive (SDD
    §1.4 "archive bị chặn khi còn tham chiếu active").

    The ``CASE WHEN jsonb_typeof(...)`` guard matters: ``jsonb_array_elements`` RAISES
    on a non-array, which would turn one malformed ``skill_refs`` row into a 500 for
    every dependents read in the tenant.
    """
    sql = _DEPENDENTS_SQL
    # skill_id twice: the ``@>`` probe (served by idx_workflow_versions_skill_refs,
    # TD-0455) narrows the rows; the per-element match then yields the exact ref.
    params: list[Any] = [tenant_id, skill_id, skill_id]
    if active_only:
        sql += " AND w.status = 'published'"
    sql += " ORDER BY w.name, wv.version"
    with store._conn() as c:
        rows = store._fetchall(c, sql, tuple(params))
    return [dict(r) for r in rows]


def active_schedules_for_skill(store, tenant_id: str, skill_id: str) -> list[dict]:
    """Active schedules whose workflow pins ``skill_id`` — the second half of the
    archive block ("không còn lịch ... active tham chiếu")."""
    sql = f"""
    SELECT DISTINCT sch.id AS schedule_id, sch.workflow_id, sch.cron, sch.pin_policy
      FROM workflow_schedules sch
      JOIN ({_DEPENDENTS_SQL}) dep ON dep.workflow_id = sch.workflow_id
     WHERE sch.tenant_id = %s AND sch.status = 'active'
    """
    with store._conn() as c:
        rows = store._fetchall(c, sql, (tenant_id, skill_id, skill_id, tenant_id))
    return [dict(r) for r in rows]


def open_proposals(store, tenant_id: str, *, target_kind: str | None = None,
                   target_id: str | None = None, dep_kind: str | None = None,
                   dep_id: str | None = None) -> list[dict]:
    """Open upgrade proposals, filtered by target and/or dependency."""
    clauses = ["tenant_id = %s", "status = 'open'"]
    params: list[Any] = [tenant_id]
    for column, value in (("target_kind", target_kind), ("target_id", target_id),
                          ("dep_kind", dep_kind), ("dep_id", dep_id)):
        if value:
            clauses.append(f"{column} = %s")
            params.append(value)
    with store._conn() as c:
        rows = store._fetchall(
            c, "SELECT * FROM upgrade_proposals WHERE " + " AND ".join(clauses)
               + " ORDER BY created_at DESC", tuple(params))
    out: list[dict] = []
    for row in rows:
        data = dict(row)
        created = data.get("created_at")
        data["created_at"] = created.isoformat() if hasattr(created, "isoformat") else created
        out.append(data)
    return out


def propose_upgrades(store, tenant_id: str, *, dep_kind: str, dep_id: str,
                     from_version: str, to_version: str,
                     targets: Iterable[tuple[str, str]], actor_sub: str = "") -> list[dict]:
    """Offer every target the move ``dep_id: from_version → to_version``.

    ``targets`` is an iterable of ``(target_kind, target_id)``. Idempotent: an OPEN
    proposal for the same (target, dependency, to_version) is not duplicated, so
    publishing twice or two replicas racing leaves one offer — the inbox stays
    readable instead of growing a row per retry.

    Returns the proposals that exist for this move (created or already open).
    """
    if dep_kind not in DEP_KINDS:
        raise ValueError(f"invalid dep_kind {dep_kind!r}: expected one of {DEP_KINDS}")
    created: list[dict] = []
    for target_kind, target_id in targets:
        if target_kind not in TARGET_KINDS:
            raise ValueError(
                f"invalid target_kind {target_kind!r}: expected one of {TARGET_KINDS}")
        if not target_id:
            continue
        with store._conn() as c:
            existing = store._fetchone(
                c,
                "SELECT * FROM upgrade_proposals WHERE tenant_id=%s AND target_kind=%s "
                "AND target_id=%s AND dep_kind=%s AND dep_id=%s AND to_version=%s "
                "AND status='open'",
                (tenant_id, target_kind, target_id, dep_kind, dep_id, to_version),
            )
            if existing:
                created.append(dict(existing))
                continue
            proposal_id = f"upg_{uuid4().hex[:12]}"
            store._exec(
                c,
                "INSERT INTO upgrade_proposals (id, tenant_id, target_kind, target_id, "
                "dep_kind, dep_id, from_version, to_version, status) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,'open')",
                (proposal_id, tenant_id, target_kind, target_id, dep_kind, dep_id,
                 str(from_version), str(to_version)),
            )
            row = store._fetchone(
                c, "SELECT * FROM upgrade_proposals WHERE id=%s", (proposal_id,))
        created.append(dict(row) if row else {"id": proposal_id})
        store.audit(event_type="upgrade_proposal.created", actor=actor_sub,
                    tenant_id=tenant_id,
                    payload={"proposal_id": proposal_id, "target_kind": target_kind,
                             "target_id": target_id, "dep_kind": dep_kind,
                             "dep_id": dep_id, "from_version": str(from_version),
                             "to_version": str(to_version)})
    for item in created:
        stamp = item.get("created_at")
        if hasattr(stamp, "isoformat"):
            item["created_at"] = stamp.isoformat()
    return created


def propose_skill_upgrade(store, tenant_id: str, skill_id: str, *, from_version: str,
                          to_version: str, actor_sub: str = "") -> list[dict]:
    """Offer every workflow that pins an OLDER version of this skill the new one.

    A dependent already pinned to ``to_version`` is skipped (nothing moved for it).
    """
    targets = {
        dep["workflow_id"]
        for dep in skill_dependents(store, tenant_id, skill_id)
        if dep.get("pinned_version") != to_version
    }
    return propose_upgrades(
        store, tenant_id, dep_kind="skill", dep_id=skill_id,
        from_version=from_version, to_version=to_version,
        targets=[("workflow", wf_id) for wf_id in sorted(targets)], actor_sub=actor_sub)


__all__ = [
    "DEP_KINDS",
    "TARGET_KINDS",
    "active_schedules_for_skill",
    "open_proposals",
    "propose_skill_upgrade",
    "propose_upgrades",
    "skill_dependents",
]
