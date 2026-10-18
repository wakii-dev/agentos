"""Skill reuse — list previously-built skills for the teams/new "Dùng kỹ năng có sẵn" picker.

GENERIC (no per-use-case logic, per architecture-conformance §1): scans the caller's
ACTIVATED workflows (``workflows.definition_json.steps[].config.skill_spec``), extracts
each built skill's executable spec + its taught recording_id, and returns candidates the
FE dropdown can offer — filterable by skill_type so a fetch card only sees fetch skills.

Reuse APPLIES via the existing whole-spec edit path (``PATCH /teach/{session_id}/skills/
{skill_id}/spec``): the FE feeds a candidate's ``skill_spec`` into ``updateSkillSpec`` which
replaces the target slot's operations (keeping the target skill_id / node id) and
invalidates the persisted trial verdict. The recording travels inside the fetch op's
``params.recording_id`` and is resolved at replay time by recording_id + tenant
(``session_preflight`` recording-first resolution) — so a same-tenant reuse needs NO
recording clone or extra binding row.

Scope (which workflows are reusable) is env-config'd — see ``services.api.config``
(``skill_reuse_scope``: global | tenant | user; default tenant).
"""
from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger("agentos.runtime.ai.skill_reuse")

VALID_SCOPES = ("platform", "tenant", "user")

# Cap the candidate list so a large tenant history can't produce an unbounded dropdown.
_MAX_CANDIDATES = 50


def resolve_scope(raw: str | None) -> str:
    """Normalise the configured scope to one of VALID_SCOPES, fail-safe to 'tenant'.

    'tenant' is the safest default — it matches the hard multi-tenant isolation the
    /workflows list already enforces, so an unset/typo'd value never leaks another
    tenant's skills.
    """
    val = (raw or "").strip().lower()
    return val if val in VALID_SCOPES else "tenant"


def _extract_recording_id(operations: list[dict[str, Any]] | None) -> str | None:
    """The taught recording_id baked into this skill's first recording-backed fetch op.

    Returns None when the skill has no recording fetch op, or when the recording is
    still the not-yet-taught ``rec_pending_*`` placeholder (a pending sentinel is not a
    real recording, so it must never be surfaced as "đã dạy").
    """
    for op in operations or []:
        if not isinstance(op, dict) or op.get("kind") != "fetch":
            continue
        params = op.get("params") or {}
        if params.get("source") != "recording":
            continue
        rid = params.get("recording_id")
        if isinstance(rid, str) and rid.startswith("rec_") and not rid.startswith("rec_pending_"):
            return rid
    return None


def _candidate_from_step(step: dict[str, Any], workflow: dict[str, Any]) -> dict[str, Any] | None:
    """Build one reuse candidate from a workflow step's embedded skill_spec.

    Returns None when the step carries no usable skill_spec with operations — a
    workflow with a corrupt/spec-less step is skipped, never surfaced (EH-2).
    """
    config = step.get("config") or {}
    spec = config.get("skill_spec")
    if not isinstance(spec, dict):
        return None
    operations = spec.get("operations")
    if not isinstance(operations, list) or not operations:
        return None
    skill_id = spec.get("skill_id") or step.get("id")
    if not skill_id:
        return None
    skill_type = spec.get("skill_type") or ""
    recording_id = _extract_recording_id(operations)
    return {
        "reuse_id": f"{workflow.get('id')}::{skill_id}",
        "display_name": spec.get("name") or step.get("title") or str(skill_id),
        "skill_type": skill_type,
        "mission": (spec.get("mission") or "").strip(),
        "source_workflow": {"id": workflow.get("id"), "name": workflow.get("name") or ""},
        "op_count": len(operations),
        "has_recording": recording_id is not None,
        "recording_id": recording_id,
        "skill_spec": spec,
    }


def list_reusable_skills(
    store: Any,
    *,
    skill_type: str,
    scope: str,
    tenant_id: str,
    username: str,
    query: str | None = None,
) -> list[dict[str, Any]]:
    """Return reuse candidates matching ``skill_type`` from activated workflows.

    ``scope`` (already resolved) bounds the workflow set:
      - platform: every tenant's activated workflows.
      - tenant:   only ``tenant_id``'s workflows (hard isolation).
      - user:     only workflows ``username`` created.

    ``query`` (optional) is a case-insensitive substring filter over the candidate's
    display name / mission / source-workflow name. The result is deduped by
    ``reuse_id`` and capped at _MAX_CANDIDATES.
    """
    # enum_values.workflows.status: v2 'active' → v3 'published' (an ACTIVATED flow).
    where = ["status = 'published'"]
    params: list[Any] = []
    if scope == "tenant":
        where.append("tenant_id = ?")
        params.append(tenant_id)
    elif scope == "user":
        where.append("created_by = ?")
        params.append(username)
    # scope == 'platform' → no ownership predicate (deployment opted into cross-tenant reuse).

    sql = (
        "SELECT id, name, definition_json, tenant_id, created_by "
        "FROM workflows WHERE " + " AND ".join(where) + " ORDER BY updated_at DESC"
    )
    try:
        with store._conn() as c:
            rows = store._fetchall(c, sql, tuple(params))
    except Exception:
        logger.exception(
            "list_reusable_skills query failed (scope=%s tenant=%s)", scope, tenant_id
        )
        return []

    q = (query or "").strip().lower()
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for r in rows:
        wf = store._row(r, json_cols=["definition_json"]) or {}
        definition = wf.get("definition_json") or {}
        steps = definition.get("steps") if isinstance(definition, dict) else None
        for step in steps or []:
            if not isinstance(step, dict):
                continue
            cand = _candidate_from_step(step, wf)
            if cand is None:
                continue
            if skill_type and cand["skill_type"] != skill_type:
                continue
            if cand["reuse_id"] in seen:
                continue
            if q and q not in (
                f"{cand['display_name']} {cand['mission']} {cand['source_workflow']['name']}".lower()
            ):
                continue
            seen.add(cand["reuse_id"])
            out.append(cand)
            if len(out) >= _MAX_CANDIDATES:
                return out
    return out


__all__ = ["VALID_SCOPES", "resolve_scope", "list_reusable_skills"]
