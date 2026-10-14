"""Versioning and edit routes extracted from the recording library."""
from __future__ import annotations

import json
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query

from .auth import Principal, require_permission
from ._recording_shared import RecordingUpdateBody
from ._dev_full_access import effective_recording_tenant
from .routes_recording import _get_store, _legacy_recording_scope

router = APIRouter()

@router.put("/{agent_id}/recordings/{recording_id}")
async def recording_update(
    agent_id: str,
    recording_id: str,
    body: RecordingUpdateBody,
    p: Principal = Depends(require_permission("recording.manage")),
    *, allow_provisional: bool = Depends(_legacy_recording_scope),
) -> dict:
    """Update recording steps and/or session_phase_end (Step Editor save).

    Provisional-aware (Portal v2 wizard): before ``propose`` the fetch agent does
    not exist, so the recording is keyed by ``source_key`` (agent_id NULL). When
    ``allow_provisional`` the owner clause widens to ``(agent_id=%s OR source_key=%s)``
    — same tenant scope, same pattern as the other retrofitted recording handlers."""
    store = _get_store()
    tid = effective_recording_tenant(store, p, recording_id)
    with store._conn() as c:
        if allow_provisional is True:
            row = store._fetchone(c, "SELECT id FROM agent_recordings WHERE id=%s AND (agent_id=%s OR source_key=%s) AND tenant_id=%s", (recording_id, agent_id, agent_id, tid))
        else:
            row = store._fetchone(c, "SELECT id FROM agent_recordings WHERE id=%s AND agent_id=%s AND tenant_id=%s", (recording_id, agent_id, tid))
        if not row:
            raise HTTPException(404, "recording not found")
        updates = []
        params: list = []
        if body.recorded_steps is not None:
            updates.append("recorded_steps=%s")
            params.append(store._json(body.recorded_steps))
        if body.session_phase_end is not None:
            updates.append("session_phase_end=%s")
            params.append(body.session_phase_end)
        if not updates:
            raise HTTPException(400, "nothing to update")
        if allow_provisional is True:
            params.extend([recording_id, agent_id, agent_id, tid])
            store._exec(c, f"UPDATE agent_recordings SET {', '.join(updates)} WHERE id=%s AND (agent_id=%s OR source_key=%s) AND tenant_id=%s", tuple(params))
        else:
            params.extend([recording_id, agent_id, tid])
            store._exec(c, f"UPDATE agent_recordings SET {', '.join(updates)} WHERE id=%s AND agent_id=%s AND tenant_id=%s", tuple(params))
    store.audit(event_type="recording.updated", actor=p.username, payload={"recording_id": recording_id, "agent_id": agent_id})
    return {"ok": True, "recording_id": recording_id}


@router.post("/{agent_id}/recordings/{recording_id}/detect")
async def recording_detect(
    agent_id: str,
    recording_id: str,
    p: Principal = Depends(require_permission("recording.manage")),
    *, allow_provisional: bool = Depends(_legacy_recording_scope),
) -> dict:
    """Re-run smart detection on a recording's steps.

    Provisional-aware (Portal v2 wizard "hỏi ngày động sau khi ghi"): when
    ``allow_provisional`` the owner clause widens to ``(agent_id=%s OR source_key=%s)``
    so the pre-``propose`` recording (agent_id NULL, keyed by ``source_key``) is found.
    Same tenant scope + auth; detection/persist logic unchanged."""
    from ..runtime.smart_detection import detect_phases, suggest_dynamic_params

    store = _get_store()
    tid = effective_recording_tenant(store, p, recording_id)
    with store._conn() as c:
        if allow_provisional is True:
            row = store._fetchone(c, "SELECT recorded_steps FROM agent_recordings WHERE id=%s AND (agent_id=%s OR source_key=%s) AND tenant_id=%s", (recording_id, agent_id, agent_id, tid))
        else:
            row = store._fetchone(c, "SELECT recorded_steps FROM agent_recordings WHERE id=%s AND agent_id=%s AND tenant_id=%s", (recording_id, agent_id, tid))
    if not row:
        raise HTTPException(404, "recording not found")
    steps = dict(row).get("recorded_steps")
    if isinstance(steps, str):
        steps = json.loads(steps)
    tagged = detect_phases(steps)
    suggestions = suggest_dynamic_params(tagged)
    with store._conn() as c:
        if allow_provisional is True:
            store._exec(c, "UPDATE agent_recordings SET recorded_steps=%s WHERE id=%s AND (agent_id=%s OR source_key=%s) AND tenant_id=%s", (store._json(tagged), recording_id, agent_id, agent_id, tid))
        else:
            store._exec(c, "UPDATE agent_recordings SET recorded_steps=%s WHERE id=%s AND agent_id=%s AND tenant_id=%s", (store._json(tagged), recording_id, agent_id, tid))
    return {"steps": tagged, "suggestions": suggestions}


@router.post("/{agent_id}/recordings/{recording_id}/rerecord")
async def recording_rerecord(
    agent_id: str,
    recording_id: str,
    p: Principal = Depends(require_permission("recording.manage")),
) -> dict:
    """Create a new recording linked to parent, with incremented version."""
    store = _get_store()
    tid = effective_recording_tenant(store, p, recording_id)
    with store._conn() as c:
        row = store._fetchone(c, "SELECT id, status FROM agent_recordings WHERE id=%s AND agent_id=%s AND tenant_id=%s", (recording_id, agent_id, tid))
        if not row:
            raise HTTPException(404, "recording not found")
        vrow = store._fetchone(c, "SELECT COALESCE(MAX(version),0) AS mv FROM agent_recordings WHERE agent_id=%s", (agent_id,))
        new_version = (dict(vrow)["mv"] if vrow else 0) + 1
        new_id = f"rec_{uuid4().hex[:12]}"
        store._exec(
            c,
            "INSERT INTO agent_recordings (id, agent_id, tenant_id, version, recorded_steps, recorded_at, recorded_by, status, parent_recording_id) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (new_id, agent_id, tid, new_version, store._json([]), store._now(), p.username, "draft", recording_id),
        )
    store.audit(event_type="recording.rerecord", actor=p.username, payload={"recording_id": new_id, "parent_recording_id": recording_id, "agent_id": agent_id})
    return {"recording_id": new_id, "version": new_version, "parent_recording_id": recording_id}


@router.get("/{agent_id}/recordings/{recording_id}/versions")
async def recording_versions(
    agent_id: str,
    recording_id: str,
    p: Principal = Depends(require_permission("recording.manage")),
) -> list[dict]:
    """List all recording versions for the same agent."""
    store = _get_store()
    tid = effective_recording_tenant(store, p, recording_id)
    with store._conn() as c:
        rows = store._fetchall(
            c,
            "SELECT id, version, status, recorded_at, recorded_by, parent_recording_id "
            "FROM agent_recordings WHERE agent_id=%s AND tenant_id=%s ORDER BY version DESC",
            (agent_id, tid),
        )
    return [dict(r) for r in rows]


@router.post("/{agent_id}/recordings/{recording_id}/rollback")
async def recording_rollback(
    agent_id: str,
    recording_id: str,
    p: Principal = Depends(require_permission("recording.manage")),
) -> dict:
    """Set target recording to active, archive current active."""
    store = _get_store()
    tid = effective_recording_tenant(store, p, recording_id)
    with store._conn() as c:
        row = store._fetchone(c, "SELECT id, status FROM agent_recordings WHERE id=%s AND agent_id=%s AND tenant_id=%s", (recording_id, agent_id, tid))
        if not row:
            raise HTTPException(404, "recording not found")
        store._exec(c, "UPDATE agent_recordings SET status='archived' WHERE agent_id=%s AND tenant_id=%s AND status='active'", (agent_id, tid))
        store._exec(c, "UPDATE agent_recordings SET status='active' WHERE id=%s", (recording_id,))
    store.audit(event_type="recording.rollback", actor=p.username, payload={"recording_id": recording_id, "agent_id": agent_id})
    return {"ok": True, "recording_id": recording_id, "status": "active"}


@router.get("/{agent_id}/recordings/{recording_id}/diff")
async def recording_diff(
    agent_id: str,
    recording_id: str,
    compare_to: str = Query(...),
    p: Principal = Depends(require_permission("recording.manage")),
) -> dict:
    """Step-by-step diff between two recordings."""
    from ..runtime.recording_diff import diff_steps

    store = _get_store()
    tid = effective_recording_tenant(store, p, recording_id)
    with store._conn() as c:
        row_a = store._fetchone(c, "SELECT recorded_steps FROM agent_recordings WHERE id=%s AND agent_id=%s AND tenant_id=%s", (recording_id, agent_id, tid))
        row_b = store._fetchone(c, "SELECT recorded_steps FROM agent_recordings WHERE id=%s AND agent_id=%s AND tenant_id=%s", (compare_to, agent_id, tid))
    if not row_a or not row_b:
        raise HTTPException(404, "one or both recordings not found")
    steps_a = dict(row_a).get("recorded_steps")
    steps_b = dict(row_b).get("recorded_steps")
    if isinstance(steps_a, str):
        steps_a = json.loads(steps_a)
    if isinstance(steps_b, str):
        steps_b = json.loads(steps_b)
    return diff_steps(steps_a or [], steps_b or [])
