"""Versioning and edit routes extracted from the recording library.

T-31 closes three carried gaps here (the state machine lives in
``runtime/skills/recording_lifecycle.py``, so every writer inherits them):

* an **active** recording is no longer edited in place — the edit forks a new draft
  version and the active row keeps serving the runs pinned to it;
* **rollback / re-record** now propagate: the owning skill and every workflow that
  pins it receive an upgrade proposal instead of silently diverging;
* every audit row carries the **tenant** (they were written with the default empty
  tenant, which made a tenant-scoped audit read miss them).
"""
from __future__ import annotations

import json
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field

from ..runtime.skills.recording_lifecycle import (
    copy_on_write, next_version, propose_recording_upgrade, snapshot_version,
)
from .auth import Principal, require_permission
from ._recording_shared import RecordingUpdateBody
from ._dev_full_access import effective_recording_tenant
from .routes_recording import _get_store, _legacy_recording_scope

router = APIRouter()


def _steps_refused(exc, *, field: str) -> HTTPException:
    """422 ``recording_invalid`` naming the step — the ONE refusal shape of both step
    save routes (``recording_update`` here, ``put_recording_steps`` below)."""
    return HTTPException(422, [{"loc": ["body", field], "msg": str(exc), "type": exc.reason,
                                "key": exc.key, "reason": exc.field_reason}])


@router.put("/{skill_id}/recordings/{recording_id}")
async def recording_update(
    skill_id: str,
    recording_id: str,
    body: RecordingUpdateBody,
    p: Principal = Depends(require_permission("recording.manage")),
    *, allow_provisional: bool = Depends(_legacy_recording_scope),
) -> dict:
    """Update recording steps and/or session_phase_end (Step Editor save). New steps pass
    ``step_recordings.check_screenshot_steps`` first (only the screenshot rules — this path
    never schema-checked other steps), else 422 ``recording_invalid`` (named).

    **Copy-on-write (T-31).** When the recording is ``active`` the edit does NOT
    touch it: its steps are snapshotted into ``skill_recording_versions``, a new
    ``draft`` version is created with the edited steps, and the response carries
    ``copy_on_write: true`` plus the NEW ``recording_id``. Saving again with the old
    id would otherwise edit a frozen row a pinned run replays — the silent-wrong
    this closes. Callers must follow ``recording_id`` in the response.

    Provisional-aware (Portal v2 wizard): before ``propose`` the fetch skill does
    not exist, so the recording is keyed by ``source_key`` (skill_id NULL). When
    ``allow_provisional`` the owner clause widens to ``(skill_id=%s OR source_key=%s)``
    — same tenant scope, same pattern as the other retrofitted recording handlers.
    A provisional recording has no owning skill, so it is always editable in place.
    """
    store = _get_store()
    tid = effective_recording_tenant(store, p, recording_id)
    if body.recorded_steps is None and body.session_phase_end is None and body.effect is None:
        raise HTTPException(400, "nothing to update")
    with store._conn() as c:
        if allow_provisional is True:
            row = store._fetchone(c, "SELECT id FROM skill_recordings WHERE id=%s AND (skill_id=%s OR source_key=%s) AND tenant_id=%s", (recording_id, skill_id, skill_id, tid))
        else:
            row = store._fetchone(c, "SELECT id FROM skill_recordings WHERE id=%s AND skill_id=%s AND tenant_id=%s", (recording_id, skill_id, tid))
        if not row:
            raise HTTPException(404, "recording not found")
    if body.recorded_steps is not None:
        # Screenshot rules only (spec recording-screenshot-evidence R-1).
        from ..runtime.devices.step_recordings import StepRecordingError, check_screenshot_steps
        try:
            check_screenshot_steps(body.recorded_steps)
        except StepRecordingError as exc:
            raise _steps_refused(exc, field="recorded_steps") from exc
    forked = copy_on_write(
        store, recording_id=recording_id, tenant_id=tid, actor=p.username,
        steps=body.recorded_steps, session_phase_end=body.session_phase_end,
        effect=body.effect)
    if forked.get("copy_on_write"):
        store.audit(event_type="recording.updated", actor=p.username, tenant_id=tid,
                    payload={"recording_id": forked["recording_id"], "skill_id": skill_id,
                             "copy_on_write": True, "parent_recording_id": recording_id,
                             "version": forked["version"]})
        return {"ok": True, "copy_on_write": True,
                "recording_id": forked["recording_id"], "version": forked["version"],
                "parent_recording_id": recording_id, "status": "draft"}
    with store._conn() as c:
        updates = []
        params: list = []
        if body.recorded_steps is not None:
            updates.append("recorded_steps=%s")
            params.append(store._json(body.recorded_steps))
        if body.recorded_steps is not None or body.effect is not None:
            # TD-0674: new steps are re-classified — the body's value, else NULL (write).
            updates.append("effect=%s")
            params.append(body.effect)
        if body.session_phase_end is not None:
            updates.append("session_phase_end=%s")
            params.append(body.session_phase_end)
        if allow_provisional is True:
            params.extend([recording_id, skill_id, skill_id, tid])
            store._exec(c, f"UPDATE skill_recordings SET {', '.join(updates)} WHERE id=%s AND (skill_id=%s OR source_key=%s) AND tenant_id=%s", tuple(params))
        else:
            params.extend([recording_id, skill_id, tid])
            store._exec(c, f"UPDATE skill_recordings SET {', '.join(updates)} WHERE id=%s AND skill_id=%s AND tenant_id=%s", tuple(params))
    store.audit(event_type="recording.updated", actor=p.username, tenant_id=tid,
                payload={"recording_id": recording_id, "skill_id": skill_id,
                         "copy_on_write": False})
    return {"ok": True, "copy_on_write": False, "recording_id": recording_id}


@router.post("/{skill_id}/recordings/{recording_id}/detect")
async def recording_detect(
    skill_id: str,
    recording_id: str,
    p: Principal = Depends(require_permission("recording.manage")),
    *, allow_provisional: bool = Depends(_legacy_recording_scope),
) -> dict:
    """Re-run smart detection on a recording's steps.

    Provisional-aware (Portal v2 wizard "hỏi ngày động sau khi ghi"): when
    ``allow_provisional`` the owner clause widens to ``(skill_id=%s OR source_key=%s)``
    so the pre-``propose`` recording (skill_id NULL, keyed by ``source_key``) is found.
    Same tenant scope + auth; detection/persist logic unchanged."""
    from ..runtime.smart_detection import detect_phases, suggest_dynamic_params

    store = _get_store()
    tid = effective_recording_tenant(store, p, recording_id)
    with store._conn() as c:
        if allow_provisional is True:
            row = store._fetchone(c, "SELECT recorded_steps FROM skill_recordings WHERE id=%s AND (skill_id=%s OR source_key=%s) AND tenant_id=%s", (recording_id, skill_id, skill_id, tid))
        else:
            row = store._fetchone(c, "SELECT recorded_steps FROM skill_recordings WHERE id=%s AND skill_id=%s AND tenant_id=%s", (recording_id, skill_id, tid))
    if not row:
        raise HTTPException(404, "recording not found")
    steps = dict(row).get("recorded_steps")
    if isinstance(steps, str):
        steps = json.loads(steps)
    tagged = detect_phases(steps)
    suggestions = suggest_dynamic_params(tagged)
    with store._conn() as c:
        if allow_provisional is True:
            store._exec(c, "UPDATE skill_recordings SET recorded_steps=%s WHERE id=%s AND (skill_id=%s OR source_key=%s) AND tenant_id=%s", (store._json(tagged), recording_id, skill_id, skill_id, tid))
        else:
            store._exec(c, "UPDATE skill_recordings SET recorded_steps=%s WHERE id=%s AND skill_id=%s AND tenant_id=%s", (store._json(tagged), recording_id, skill_id, tid))
    return {"steps": tagged, "suggestions": suggestions}


@router.post("/{skill_id}/recordings/{recording_id}/rerecord")
async def recording_rerecord(
    skill_id: str,
    recording_id: str,
    p: Principal = Depends(require_permission("recording.manage")),
) -> dict:
    """Create a new recording linked to parent, with incremented version.

    T-31: the parent's steps are snapshotted first (history survives a later
    rollback) and the owning skill + every workflow pinning it are OFFERED the new
    version through ``upgrade_proposals`` — nothing auto-migrates (SDD §1.5).
    """
    store = _get_store()
    tid = effective_recording_tenant(store, p, recording_id)
    with store._conn() as c:
        row = store._fetchone(c, "SELECT id, status, version FROM skill_recordings WHERE id=%s AND skill_id=%s AND tenant_id=%s", (recording_id, skill_id, tid))
        if not row:
            raise HTTPException(404, "recording not found")
    parent_version = dict(row).get("version")
    snapshot_version(store, recording_id=recording_id, tenant_id=tid, actor=p.username)
    new_version = next_version(store, skill_id=skill_id, tenant_id=tid)
    new_id = f"rec_{uuid4().hex[:12]}"
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO skill_recordings (id, skill_id, tenant_id, version, recorded_steps, recorded_at, recorded_by, status, parent_recording_id) "
            "VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (new_id, skill_id, tid, new_version, store._json([]), store._now(), p.username, "draft", recording_id),
        )
    store.audit(event_type="recording.rerecord", actor=p.username, tenant_id=tid,
                payload={"recording_id": new_id, "parent_recording_id": recording_id,
                         "skill_id": skill_id, "version": new_version})
    proposals = propose_recording_upgrade(
        store, tenant_id=tid, skill_id=skill_id, recording_id=new_id,
        from_version=parent_version, to_version=new_version, actor=p.username)
    return {"recording_id": new_id, "version": new_version,
            "parent_recording_id": recording_id,
            "upgrade_proposals": proposals, "dependents_notified": len(proposals)}


@router.get("/{skill_id}/recordings/{recording_id}/versions")
async def recording_versions(
    skill_id: str,
    recording_id: str,
    p: Principal = Depends(require_permission("recording.manage")),
) -> list[dict]:
    """List all recording versions for the same skill."""
    store = _get_store()
    tid = effective_recording_tenant(store, p, recording_id)
    with store._conn() as c:
        rows = store._fetchall(
            c,
            "SELECT id, version, status, recorded_at, recorded_by, parent_recording_id "
            "FROM skill_recordings WHERE skill_id=%s AND tenant_id=%s ORDER BY version DESC",
            (skill_id, tid),
        )
    return [dict(r) for r in rows]


@router.post("/{skill_id}/recordings/{recording_id}/rollback")
async def recording_rollback(
    skill_id: str,
    recording_id: str,
    p: Principal = Depends(require_permission("recording.manage")),
) -> dict:
    """Set target recording to active, archive current active.

    T-31: a rollback CHANGES what every dependent replays, so the owning skill and
    the workflows pinning it are offered the move through ``upgrade_proposals``
    (the carried gap was "rollback không lan" — the rollback stayed invisible to
    everyone downstream).
    """
    store = _get_store()
    tid = effective_recording_tenant(store, p, recording_id)
    with store._conn() as c:
        row = store._fetchone(c, "SELECT id, status, version FROM skill_recordings WHERE id=%s AND skill_id=%s AND tenant_id=%s", (recording_id, skill_id, tid))
        if not row:
            raise HTTPException(404, "recording not found")
        previous = store._fetchone(c, "SELECT version FROM skill_recordings WHERE skill_id=%s AND tenant_id=%s AND status='active'", (skill_id, tid))
        store._exec(c, "UPDATE skill_recordings SET status='archived' WHERE skill_id=%s AND tenant_id=%s AND status='active'", (skill_id, tid))
        store._exec(c, "UPDATE skill_recordings SET status='active' WHERE id=%s AND tenant_id=%s", (recording_id, tid))
    target_version = dict(row).get("version")
    from_version = dict(previous).get("version") if previous else target_version
    store.audit(event_type="recording.rollback", actor=p.username, tenant_id=tid,
                payload={"recording_id": recording_id, "skill_id": skill_id,
                         "version": target_version, "from_version": from_version})
    proposals = propose_recording_upgrade(
        store, tenant_id=tid, skill_id=skill_id, recording_id=recording_id,
        from_version=from_version, to_version=target_version, actor=p.username)
    return {"ok": True, "recording_id": recording_id, "status": "active",
            "version": target_version, "upgrade_proposals": proposals,
            "dependents_notified": len(proposals)}


@router.get("/{skill_id}/recordings/{recording_id}/diff")
async def recording_diff(
    skill_id: str,
    recording_id: str,
    compare_to: str = Query(...),
    p: Principal = Depends(require_permission("recording.manage")),
) -> dict:
    """Step-by-step diff between two recordings."""
    from ..runtime.recording_diff import diff_steps

    store = _get_store()
    tid = effective_recording_tenant(store, p, recording_id)
    with store._conn() as c:
        row_a = store._fetchone(c, "SELECT recorded_steps FROM skill_recordings WHERE id=%s AND skill_id=%s AND tenant_id=%s", (recording_id, skill_id, tid))
        row_b = store._fetchone(c, "SELECT recorded_steps FROM skill_recordings WHERE id=%s AND skill_id=%s AND tenant_id=%s", (compare_to, skill_id, tid))
    if not row_a or not row_b:
        raise HTTPException(404, "one or both recordings not found")
    steps_a = dict(row_a).get("recorded_steps")
    steps_b = dict(row_b).get("recorded_steps")
    if isinstance(steps_a, str):
        steps_a = json.loads(steps_a)
    if isinstance(steps_b, str):
        steps_b = json.loads(steps_b)
    return diff_steps(steps_a or [], steps_b or [])


# ── Step list keyed by recording id (spec teach-recorded-workflow-e2e R-3 / R-4 / D-4) ──
# ONE editor, two hosts (Studio + the teach card): both read and save through here, for a
# skill's recording and for a provisional teach recording (skill_id NULL) alike. The
# step list is data of the ``skill_recordings`` row a ``fetch`` op points at — never the
# op-chain (``operations[]``; ADR-0091, rules §3.5).

steps_router = APIRouter(tags=["recordings"])


class StepListBody(BaseModel):
    """The edited list: kept steps, in their new order, each with its ORIGINAL ``seq``."""

    model_config = ConfigDict(extra="forbid")

    steps: list[dict] = Field(min_length=1, max_length=1000)


def load_caller_recording(store, p: Principal, recording_id: str) -> dict:
    """The recording row if the caller may edit it, else 404 (no existence oracle).

    ``recording.manage`` (route dependency) + the caller's tenant; a provisional teach
    recording (``skill_id`` NULL) additionally belongs to its teach session's owner — the
    ONE owner rule with attaching and test-replaying it
    (``_device_recording_access.require_recording``, review PE R-4): an orphaned
    provisional recording stays its recorder's."""
    from ._device_recording_access import require_recording

    tid = effective_recording_tenant(store, p, recording_id)
    with store._conn() as c:
        require_recording(store, c, tenant_id=tid, recording_id=recording_id,
                          actor=p.username)
        row = store._fetchone(
            c, "SELECT * FROM skill_recordings WHERE id=%s AND tenant_id=%s",
            (recording_id, tid))
        if not row:
            raise HTTPException(404, "recording not found")
        current = dict(row)
    for col in ("recorded_steps", "dynamic_param_config"):
        if isinstance(current.get(col), str):
            current[col] = json.loads(current[col])
    return current


def _bound_seqs(config) -> set[int]:
    from ..runtime.recording_params import RecordingParamError, normalize_schema

    try:
        params = normalize_schema(config)["params"] if isinstance(config, dict) else []
    except RecordingParamError:
        return set()
    return {ref["step_seq"] for p in params for ref in (p.get("bind"), p.get("check"))
            if isinstance(ref, dict) and isinstance(ref.get("step_seq"), int)}


@steps_router.get("/recordings/{recording_id}/steps")
async def get_recording_steps(
    recording_id: str,
    p: Principal = Depends(require_permission("recording.manage")),
) -> dict:
    """The step list with the R-13 submit point, the read/write class and the
    deterministic noise hints (``devices/step_noise.py`` — suggestions, never applied)."""
    from ..runtime.devices.step_noise import suggest_noise
    from ..runtime.devices.step_recordings import recording_effect_of, submit_point

    current = load_caller_recording(_get_store(), p, recording_id)
    steps = [s for s in (current.get("recorded_steps") or []) if isinstance(s, dict)]
    effect = recording_effect_of(current.get("effect"), steps)
    return {"recording_id": recording_id, "skill_id": current.get("skill_id"),
            "version": current.get("version"), "status": current.get("status"),
            "steps": steps, "session_phase_end": current.get("session_phase_end"),
            "submit_seq": None if effect == "read" else submit_point(steps, recording_id),
            "effect": effect,
            "suggestions": suggest_noise(
                steps, bound_seqs=_bound_seqs(current.get("dynamic_param_config")))}


@steps_router.put("/recordings/{recording_id}/steps")
async def put_recording_steps(
    recording_id: str,
    body: StepListBody,
    p: Principal = Depends(require_permission("recording.manage")),
) -> dict:
    """Save the edited list as a NEW version (``recording_lifecycle.save_step_list``).
    422 ``recording_invalid`` (named) when a kept step is unknown, the submit step was
    deleted, a parameter's bound step was deleted, or a write lost its submit point."""
    from ..runtime.devices.step_recordings import StepRecordingError, prepare_step_list
    from ..runtime.skills.recording_lifecycle import save_step_list

    store = _get_store()
    current = load_caller_recording(store, p, recording_id)
    try:
        prepared = prepare_step_list(
            current.get("recorded_steps") or [], body.steps,
            config=current.get("dynamic_param_config"), recording_id=recording_id,
            old_effect=current.get("effect"))
    except StepRecordingError as exc:
        raise _steps_refused(exc, field="steps") from exc
    return save_step_list(store, current=current, prepared=prepared, actor=p.username)
