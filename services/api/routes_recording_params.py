"""Engine routes/service for draft-scoped recording parameter configuration."""
from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from services.runtime.recording_params import RecordingParamError, validate_param_config

from .auth import Principal, require_permission
from .routes_recording import _get_store, _vault_tenant

router = APIRouter(prefix="/v1/setup/teams", tags=["recording-params"])


class RecordingParamsBody(BaseModel):
    params: list[dict] = Field(default_factory=list)


def _load_scoped_recording(store, sid: str, rid: str, tenant_id: str):
    with store._conn() as conn:
        return store._fetchone(
            conn,
            "SELECT ar.dynamic_param_config, ar.recorded_steps FROM agent_recordings ar "
            "WHERE ar.id=%s AND ar.tenant_id=%s AND (ar.team_session_id=%s OR EXISTS ("
            "SELECT 1 FROM workflow_session_bindings wsb WHERE wsb.tenant_id=ar.tenant_id "
            "AND wsb.team_session_id=%s AND wsb.recording_id=ar.id AND wsb.scope='draft'))",
            (rid, tenant_id, sid, sid),
        )


def _decoded_config(row) -> list[dict]:
    raw = dict(row).get("dynamic_param_config") if row else []
    if isinstance(raw, str):
        raw = json.loads(raw)
    return validate_param_config(raw or [])


@router.get("/{sid}/recordings/{rid}/params")
async def get_recording_params(
    sid: str,
    rid: str,
    p: Principal = Depends(require_permission("recording.manage")),
) -> dict:
    store = _get_store()
    row = _load_scoped_recording(store, sid, rid, _vault_tenant(p))
    if not row:
        raise HTTPException(404, "recording not found in team session")
    try:
        return {"params": _decoded_config(row)}
    except (RecordingParamError, json.JSONDecodeError) as exc:
        raise HTTPException(500, f"invalid persisted recording parameter config: {exc}") from exc


@router.post("/{sid}/recordings/{rid}/params")
async def set_recording_params(
    sid: str,
    rid: str,
    body: RecordingParamsBody,
    p: Principal = Depends(require_permission("recording.manage")),
) -> dict:
    store = _get_store()
    tenant_id = _vault_tenant(p)
    if not _load_scoped_recording(store, sid, rid, tenant_id):
        raise HTTPException(404, "recording not found in team session")
    try:
        params = validate_param_config(body.params)
    except RecordingParamError as exc:
        raise HTTPException(422, {"error": "INVALID_RECORDING_PARAMS", "message": str(exc)}) from exc
    from services.runtime.ai.spec_inputs import extract_recording_param_keys
    row = _load_scoped_recording(store, sid, rid, tenant_id)
    steps = dict(row).get("recorded_steps") if row else []
    if isinstance(steps, str):
        steps = json.loads(steps)
    known_keys = set(extract_recording_param_keys(steps or []))
    unknown = sorted(item["key"] for item in params if item["key"] not in known_keys)
    if unknown:
        raise HTTPException(
            422,
            {"error": "UNKNOWN_RECORDING_PARAMS",
             "message": f"parameters are not present in recording placeholders: {unknown}"},
        )
    with store._conn() as conn:
        store._exec(
            conn,
            "UPDATE agent_recordings SET dynamic_param_config=%s WHERE id=%s AND tenant_id=%s",
            (store._json(params), rid, tenant_id),
        )
    return {"params": params}


__all__ = ["RecordingParamsBody", "get_recording_params", "set_recording_params"]
