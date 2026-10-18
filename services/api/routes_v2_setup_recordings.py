"""Portal v2 compose-only facade for draft-scoped recording data."""
from __future__ import annotations

from fastapi import APIRouter, Depends

from .auth import Principal, require_permission
from .routes_recording_params import RecordingParamsBody

router = APIRouter(prefix="/v2/setup", tags=["portal-v2"])


@router.post("/teach/{session_id}/recordings/{recording_id}/columns")
async def v2_recording_columns(
    session_id: str,
    recording_id: str,
    source_key: str = "",
    p: Principal = Depends(require_permission("recording.manage")),
) -> dict:
    """Compose the engine artifact sampler and apply the v2 envelope.

    Portal-as-sample: when ``source_key`` is given (the wizard's portal slot), also
    MATERIALIZE the fetched file into the same durable slot shape an upload uses —
    ``sample_columns[source_key]`` (formula-building) + ``upload_bindings[source_key]``
    (full-data validation) — so a portal source needs no separate uploaded sample and
    the downstream readers are unforked (spec §portal-as-sample)."""
    from .routes_recording_columns import recording_columns

    result = await recording_columns(session_id, recording_id, p)
    files = result.get("files", [])

    if source_key.strip():
        import asyncio

        from ._recording_columns import recording_download_refs
        from ._teams_helpers import _get_store, _get_tenant_id, _require_session
        from ._v2_portal_sample import portal_slot_patch
        from .routes_recording import _get_store as _get_runtime_store

        tenant_id = _get_tenant_id(p)
        store = _get_store()
        sess = _require_session(session_id, tenant_id, store, actor=p.username)
        refs = await asyncio.to_thread(
            recording_download_refs, _get_runtime_store(),
            tenant_id=tenant_id, session_id=session_id, recording_id=recording_id,
        )
        patch = portal_slot_patch(sess, source_key=source_key.strip(), files=files, download_refs=refs)
        if patch:
            store.update(session_id, **patch)

    return {"ok": True, "data": {"files": files}}


@router.get("/teach/{session_id}/recordings/{recording_id}/params")
async def v2_get_recording_params(
    session_id: str,
    recording_id: str,
    p: Principal = Depends(require_permission("recording.manage")),
) -> dict:
    """Compose the engine parameter reader and apply the v2 envelope."""
    from .routes_recording_params import get_recording_params

    result = await get_recording_params(session_id, recording_id, p)
    return {"ok": True, "data": {"params": result.get("params", [])}}


@router.post("/teach/{session_id}/recordings/{recording_id}/params")
async def v2_set_recording_params(
    session_id: str,
    recording_id: str,
    body: RecordingParamsBody,
    p: Principal = Depends(require_permission("recording.manage")),
) -> dict:
    """Compose the engine parameter writer and apply the v2 envelope."""
    from .routes_recording_params import set_recording_params

    result = await set_recording_params(session_id, recording_id, body, p)
    return {"ok": True, "data": {"params": result.get("params", [])}}


__all__ = ["router"]
