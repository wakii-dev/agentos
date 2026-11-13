"""Portal v2 BFF — setup wizard facade, part 1 (``/v2/setup/*``): drafts · uploads ·
recording · schedule.

Tầng D of ``docs/specs/portal_v2/`` (spec ``portal-v2-bff-facade`` §(b)/§(d)). The
"Tạo quy trình" wizard is ONE workflow whose durable state (session/DraftState) is
owned by the engine (teams-wizard-architecture INV-1) — the BFF only exposes the single
``/v2/*`` surface the v2 UI talks to, keeping ``session_id`` across steps. These are
COMPOSE-ONLY passthroughs: each mirrors the corresponding engine wizard sub-path
1:1, calling the existing engine handler and forwarding its result verbatim (the
authoring-surface reshape is FE-driven — tầng E — so no speculative jargon-stripping
here). No new state, no forked wizard logic, no ``services/runtime/*`` change.

Auth: every route declares the SAME dependency as the engine endpoint it wraps
(default-DENY, spec CR-5) and forwards the ``Principal`` / ``Request``.

Build-phase steps (intake / propose / trial / validate / activate) live in
``routes_v2_setup_build`` to keep both files under the route LOC budget.
Routes register WITHOUT ``/api/`` (ingress strips it — rules.md §5.6).
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, Query, Request, UploadFile
from pydantic import BaseModel

from .auth import Principal, current_principal, require_permission
from ._recording_shared import RecordingStartBody, RecordingUpdateBody
from .routes_teams_drafts import DraftMetaBody
from .routes_uploads import UploadPreviewRequest
from .routes_workflows_schedule import ScheduleCreateBody, SchedulePreviewBody, ScheduleUpdateBody
from . import _v2_shapes as shapes

router = APIRouter(prefix="/v2/setup", tags=["portal-v2"])


class V2SetupPatchBody(BaseModel):
    columns: list[dict] | None = None
    # §j: user-owned report delivery choice. Engine validates/sanitizes again at build boundary.
    output_config: dict | None = None
    clear_built: bool = False


# ── Drafts: list / detail / meta / delete (resume the wizard) ────────────────

@router.get("/teach")
async def v2_list_drafts(
    page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=200),
    p: Principal = Depends(require_permission("teams.list")),
) -> dict:
    """Composes ``GET /teach`` — the caller's wizard drafts (resume list)."""
    from .routes_teams_drafts import list_drafts

    return await list_drafts(page=page, page_size=page_size, p=p)


@router.get("/teach/{session_id}")
async def v2_get_draft(session_id: str, p: Principal = Depends(current_principal)) -> dict:
    """Composes ``GET /teach/{sid}`` — full wizard state to rehydrate on resume."""
    from .routes_teams_drafts import get_draft
    from ._teams_helpers import _get_store, _get_tenant_id, _require_session

    response = await get_draft(session_id, p)
    # v2-only durable wizard state.  It is projected only by the v2 facade, so
    # the established v1 response contract and UI remain byte-for-byte unchanged.
    # Same read policy as the ``get_draft`` it composes (admin may VIEW any draft, #1716).
    sess = _require_session(session_id, _get_tenant_id(p), _get_store(), actor=p.username,
                            is_admin=p.is_admin)
    data = response.get("data") if isinstance(response, dict) else None
    if isinstance(data, dict):
        setup = sess.get("v2_setup") or {}
        data["v2_setup"] = setup
        from services.runtime.ai.workflow_presentation import from_setup
        data["presentation"] = from_setup(setup)
        # Show-me door (spec portal-v2-setup-from-data R-8): the form mounts the expected-
        # result upload only when the SAME resolver the engine gates on is ON (fail-safe OFF).
        from .config_flags import intake_from_example_enabled
        # The draft's own tenant (== caller's for a non-admin), as in !173 for workflows.
        data["intake_from_example_enabled"] = intake_from_example_enabled(
            tenant_id=sess.get("tenant_id") or _get_tenant_id(p))
        if isinstance(setup, dict):
            schedule_fields = {k: setup[k] for k in ("scheduleFreq", "scheduleTime") if k in setup}
            if schedule_fields:
                data["form_draft"] = {**(data.get("form_draft") or {}), **schedule_fields}
    return response


@router.patch("/teach/{session_id}")
async def v2_patch_draft(
    session_id: str, body: DraftMetaBody, p: Principal = Depends(current_principal)
) -> dict:
    """Composes ``PATCH /teach/{sid}`` — update name / current phase."""
    from .routes_teams_drafts import patch_draft_meta

    schedule_fields = {k: body.form_draft[k] for k in ("scheduleFreq", "scheduleTime")
                       if body.form_draft is not None and k in body.form_draft}
    engine_body = body.model_copy(update={"form_draft": {
        k: v for k, v in body.form_draft.items() if k not in schedule_fields
    }}) if schedule_fields else body
    response = await patch_draft_meta(session_id, engine_body, p)
    if schedule_fields:
        from ._teams_helpers import _get_store, _get_tenant_id, _require_session

        store = _get_store()
        sess = _require_session(session_id, _get_tenant_id(p), store, actor=p.username)
        setup = {**(sess.get("v2_setup") or {}), **schedule_fields}
        # D-13: this second write bumps draft_version again — hand back the CURRENT one,
        # or the client's next PATCH carries a stale version and is refused 409.
        response["data"]["draft_version"] = store.update(session_id, v2_setup=setup)
    return response


@router.patch("/teach/{session_id}/setup-state")
async def v2_patch_setup_state(
    session_id: str, body: V2SetupPatchBody,
    p: Principal = Depends(current_principal),
) -> dict:
    """Persist v2-only step-3 edits without widening the v1 draft contract."""
    from ._teams_helpers import _get_store, _get_tenant_id, _require_session

    store = _get_store()
    sess = _require_session(session_id, _get_tenant_id(p), store, actor=p.username)
    state = dict(sess.get("v2_setup") or {})
    state["step"] = 3
    if body.columns is not None:
        state["columns"] = body.columns
    if body.output_config is not None:
        state["output_config"] = body.output_config
    if body.clear_built:
        from ._v2_setup_persist import invalidate_stale_full_validation

        state.pop("built", None)
        # "Sửa lại cách tính" resets the built team → a prior full-validation is stale.
        invalidate_stale_full_validation(state)
    store.update(session_id, v2_setup=state)
    return {"ok": True, "data": {"session_id": session_id, "v2_setup": state}}


@router.delete("/teach/{session_id}")
async def v2_delete_draft(session_id: str, p: Principal = Depends(current_principal)) -> dict:
    """Composes ``DELETE /teach/{sid}`` — discard a wizard draft."""
    from .routes_teams_draft_delete import delete_draft

    return await delete_draft(session_id, p)


# ── B1: uploads (input/output samples) ───────────────────────────────────────

@router.post("/uploads")
async def v2_upload(
    file: UploadFile = File(...),
    session_id: str | None = Form(default=None),
    input_name: str | None = Form(default=None),
    content_kind: str | None = Form(default=None),
    p: Principal = Depends(require_permission("uploads.create")),
) -> dict:
    """Composes ``POST /uploads`` — persist an uploaded sample + optional session bind."""
    from .routes_uploads import upload

    result = await upload(
        file=file, session_id=session_id, input_name=input_name,
        content_kind=content_kind, conversation_id=None, p=p,
    )
    if session_id:
        from ._teams_helpers import _get_store, _get_tenant_id
        from ._v2_full_validate_state import invalidate_for_upload

        invalidate_for_upload(_get_store(), session_id, _get_tenant_id(p))
    if result.get("key"):
        from ._v2_upload_access import register_upload

        register_upload(result["key"], p)
    return result


@router.post("/uploads/preview")
async def v2_upload_preview(
    req: UploadPreviewRequest,
    p: Principal = Depends(require_permission("uploads.preview")),
) -> dict:
    """Composes ``POST /uploads/preview`` — column preview of uploaded samples."""
    from .routes_uploads import preview_uploads

    return await preview_uploads(req, p)


# ── B1: dạy portal (browser recording lifecycle) ─────────────────────────────

@router.post("/skills/{skill_id}/recordings/start")
async def v2_recording_start(
    skill_id: str,
    body: RecordingStartBody,
    p: Principal = Depends(require_permission("recording.manage")),
) -> dict:
    """Composes ``POST /skills/{aid}/recordings/start``. Reshapes the returned live-view
    ``ws_url`` to its ``/v2`` facade path (spec R-4: the v2 UI never sees ``/v1``; §(f))."""
    from .routes_recording import recording_start

    resp = await recording_start(skill_id, body, p, allow_provisional=True)
    shaped = shapes.recording_start(resp)
    return {"ok": True, "data": {
        "recording_id": shaped.get("recording_id"),
        "source_key": shaped.get("source_key") or skill_id,
        "ws_url": shaped.get("ws_url"),
    }}


@router.post("/skills/{skill_id}/recordings/{recording_id}/stop")
async def v2_recording_stop(
    skill_id: str,
    recording_id: str,
    request: Request,
    p: Principal = Depends(require_permission("recording.manage")),
) -> dict:
    """Composes ``POST /skills/{aid}/recordings/{rid}/stop`` (Request forwarded for
    owner-pod control routing)."""
    from .routes_recording import recording_stop

    result = await recording_stop(
        skill_id, recording_id, request, p, allow_provisional=True
    )
    return {"ok": True, "data": result}


@router.post("/skills/{skill_id}/recordings/{recording_id}/discard")
async def v2_recording_discard(
    skill_id: str,
    recording_id: str,
    request: Request,
    p: Principal = Depends(require_permission("recording.manage")),
) -> dict:
    """Composes ``POST /skills/{aid}/recordings/{rid}/discard`` (Request forwarded)."""
    from .routes_recording import recording_discard

    result = await recording_discard(
        skill_id, recording_id, request, p, allow_provisional=True
    )
    return {"ok": True, "data": result}


# ── B1: dạy portal — "hỏi ngày động sau khi ghi" (detect + save templatized) ──
# {key} = provisional source_key (skill_id NULL trước khi propose). allow_provisional=True
# widens the engine owner clause to (skill_id OR source_key); tenant scope + auth unchanged.

@router.post("/skills/{skill_id}/recordings/{recording_id}/detect")
async def v2_recording_detect(
    skill_id: str,
    recording_id: str,
    p: Principal = Depends(require_permission("recording.manage")),
) -> dict:
    """Composes ``POST /skills/{aid}/recordings/{rid}/detect`` — smart-detection over a
    provisional recording's steps: tags date fields and returns ``suggestions`` binding each
    to a ``{{runtime.X}}`` param (persists the tagged steps)."""
    from .routes_recording_versions import recording_detect

    result = await recording_detect(skill_id, recording_id, p, allow_provisional=True)
    return {"ok": True, "data": {
        "steps": result.get("steps", []),
        "suggestions": result.get("suggestions", []),
    }}


@router.put("/skills/{skill_id}/recordings/{recording_id}")
async def v2_recording_update(
    skill_id: str,
    recording_id: str,
    body: RecordingUpdateBody,
    p: Principal = Depends(require_permission("recording.manage")),
) -> dict:
    """Composes ``PUT /skills/{aid}/recordings/{rid}`` — save the templatized steps
    (``recorded_steps`` / ``session_phase_end``) of a provisional recording."""
    from .routes_recording_versions import recording_update

    result = await recording_update(skill_id, recording_id, body, p, allow_provisional=True)
    return {"ok": True, "data": result}


# ── B4/B5: schedule ──────────────────────────────────────────────────────────

@router.post("/workflows/{wf_id}/schedule")
async def v2_create_schedule(
    wf_id: str,
    body: ScheduleCreateBody,
    p: Principal = Depends(require_permission("workflows.manage")),
) -> dict:
    """Composes ``POST /workflows/{id}/schedule`` — set the run schedule."""
    from .routes_workflows_schedule import create_schedule

    return await create_schedule(wf_id, body, p)


@router.put("/workflows/{wf_id}/schedule")
async def v2_update_schedule(
    wf_id: str,
    body: ScheduleUpdateBody,
    p: Principal = Depends(require_permission("workflows.manage")),
) -> dict:
    """Composes ``PUT /workflows/{id}/schedule`` — update the current run schedule."""
    from .routes_workflows_schedule import update_schedule
    from ._v2_schedule import with_v2_monthly_schedule

    return await update_schedule(wf_id, with_v2_monthly_schedule(body), p)


@router.post("/workflows/{wf_id}/schedule/preview-dates")
async def v2_preview_schedule_dates(
    wf_id: str,
    body: SchedulePreviewBody,
    p: Principal = Depends(current_principal),
) -> dict:
    """Composes ``POST /workflows/{id}/schedule/preview-dates`` — next-run preview."""
    from .routes_workflows_schedule import preview_schedule_dates

    return await preview_schedule_dates(wf_id, body, p)


@router.post("/schedule/preview-dates")
async def v2_preview_schedule_dates_draft(
    body: SchedulePreviewBody,
    p: Principal = Depends(current_principal),
) -> dict:
    """Workflow-less preview for the teach activation panel (no workflow exists yet):
    the next ``count`` firings of the chosen schedule and what each resolves the
    relative-date inputs to. Same body, same response, same ONE computation as the
    per-workflow preview (``_schedule_preview.preview_schedule``)."""
    from ._schedule_preview import preview_schedule

    return preview_schedule(body)
