"""Typed parameter schema of a recording (spec teach-recorded-workflow-e2e R-5 / D-5;
OpenAPI ``get_recording_params`` / ``put_recording_params``) + the legacy draft-scoped
v1 routes the Portal wizard still calls.

Harness component: **Context + Validation** — the ONE validator is
``services/runtime/recording_params.py``; this module only loads the row, maps its
errors onto the ``CodedUnprocessable`` envelope and writes the canonical schema.

Mounted by ``_v2_bootstrap`` (``router``). The step-list routes of the same recording
(``routes_recording_versions.steps_router``) ride on this router, so both "what a
recording does" and "what it is parameterised by" sit under ``/recordings/{id}``.
"""
from __future__ import annotations

import json

from fastapi import APIRouter, Body, Depends, HTTPException
from pydantic import BaseModel, Field

from services.runtime.recording_params import (
    ParamSchemaError,
    RecordingParamError,
    normalize_schema,
    param_schema_hash,
    validate_param_config,
    validate_schema,
)

from .auth import Principal, require_permission
from .routes_recording import _get_store, _vault_tenant
from .routes_recording_versions import load_caller_recording, steps_router

router = APIRouter(tags=["recording-params"])
router.include_router(steps_router)


class RecordingParamsBody(BaseModel):
    params: list[dict] = Field(default_factory=list)


# ── GET/PUT /recordings/{recording_id}/params (typed, schema_version 2) ──────

def _iso(value) -> str | None:
    return value.isoformat() if hasattr(value, "isoformat") else (value or None)


def _view(current: dict, schema: dict) -> dict:
    """``RecordingParamsView`` — closed, exactly the contract fields."""
    return {"recording_id": current["id"], "skill_id": current.get("skill_id"),
            "version": current.get("version"), "param_schema_hash": param_schema_hash(schema),
            "param_schema": schema, "updated_at": _iso(current.get("updated_at"))}


@router.get("/recordings/{recording_id}/params")
async def get_recording_param_schema(
    recording_id: str,
    p: Principal = Depends(require_permission("recording.manage")),
) -> dict:
    """The schema of this version; a legacy v1 config is returned upgraded (not written)."""
    current = load_caller_recording(_get_store(), p, recording_id)
    try:
        schema = normalize_schema(current.get("dynamic_param_config"),
                                  steps=current.get("recorded_steps") or [])
    except RecordingParamError as exc:
        raise HTTPException(500, f"invalid persisted recording parameter config: {exc}") from exc
    return _view(current, schema)


@router.put("/recordings/{recording_id}/params")
async def put_recording_param_schema(
    recording_id: str,
    body: dict = Body(...),
    p: Principal = Depends(require_permission("recording.manage")),
) -> dict:
    """Replace the schema of THIS version — unless the version is frozen (``active``,
    ``recording_lifecycle.IMMUTABLE_STATUSES``): then the edit forks a NEW draft version
    carrying the new schema (``copy_on_write``) and the view names that version, so a
    pinned workflow version and its old runs keep replaying the schema they were proven
    with (R-11, review MAP-3). 422 ``param_invalid`` / ``recording_invalid`` with
    ``key`` + ``reason`` per failure; never repaired. Audited ``recording.params.updated``."""
    from services.runtime.skills.recording_lifecycle import copy_on_write

    store = _get_store()
    current = load_caller_recording(store, p, recording_id)
    tenant_id = current["tenant_id"]
    try:
        schema = validate_schema(body, steps=current.get("recorded_steps") or [])
    except ParamSchemaError as exc:
        raise HTTPException(422, exc.field_errors()) from exc
    forked = copy_on_write(store, recording_id=recording_id, tenant_id=tenant_id,
                           actor=p.username, param_config=schema,
                           effect=current.get("effect"))
    target = forked["recording_id"] if forked.get("copy_on_write") else recording_id
    with store._conn() as conn:
        if not forked.get("copy_on_write"):
            store._exec(
                conn,
                "UPDATE skill_recordings SET dynamic_param_config=%s, updated_at=NOW() "
                "WHERE id=%s AND tenant_id=%s",
                (store._json(schema), recording_id, tenant_id))
        row = store._fetchone(
            conn, "SELECT id, skill_id, version, updated_at FROM skill_recordings "
                  "WHERE id=%s AND tenant_id=%s", (target, tenant_id))
    view = _view(dict(row or {"id": target}), schema)
    store.audit(event_type="recording.params.updated", actor=p.username,
                tenant_id=tenant_id,
                payload={"recording_id": target, "version": view["version"],
                         "parent_recording_id": recording_id if target != recording_id
                         else None, "copy_on_write": target != recording_id,
                         "param_schema_hash": view["param_schema_hash"],
                         "param_count": len(schema["params"])})
    return view


# ── legacy v1: /setup/teach/{sid}/recordings/{rid}/params (Portal wizard) ─────

def _load_scoped_recording(store, sid: str, rid: str, tenant_id: str):
    with store._conn() as conn:
        return store._fetchone(
            conn,
            "SELECT ar.dynamic_param_config, ar.recorded_steps, ar.status, ar.skill_id "
            "FROM skill_recordings ar "
            "WHERE ar.id=%s AND ar.tenant_id=%s AND (ar.team_session_id=%s OR EXISTS ("
            "SELECT 1 FROM workflow_session_bindings wsb WHERE wsb.tenant_id=ar.tenant_id "
            "AND wsb.team_session_id=%s AND wsb.recording_id=ar.id AND wsb.scope='draft'))",
            (rid, tenant_id, sid, sid),
        )


def _v1_view(schema: dict) -> list[dict]:
    """A v2 schema seen through the v1 contract (``{key, mode, value?, relative?}``), so
    the legacy wizard keeps reading a recording whose schema was typed since."""
    out: list[dict] = []
    for param in schema["params"]:
        mode, default = param["mode"], param.get("default")
        if mode == "fixed":
            out.append({"key": param["key"], "mode": "fixed", "value": str(default)})
        elif mode == "relative" and isinstance(default, dict):
            out.append({"key": param["key"], "mode": "relative",
                        "relative": default.get("relative")})
        else:
            out.append({"key": param["key"], "mode": "runtime"})
    return out


def _decoded_config(row) -> list[dict]:
    raw = dict(row).get("dynamic_param_config") if row else []
    if isinstance(raw, str):
        raw = json.loads(raw)
    if isinstance(raw, dict):
        return _v1_view(normalize_schema(raw))
    return validate_param_config(raw or [])


@router.get("/setup/teach/{sid}/recordings/{rid}/params")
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


@router.post("/setup/teach/{sid}/recordings/{rid}/params")
async def set_recording_params(
    sid: str,
    rid: str,
    body: RecordingParamsBody,
    p: Principal = Depends(require_permission("recording.manage")),
) -> dict:
    """Legacy v1 write. Never a second path around the typed schema (review MAP-4): on
    a recording whose stored config is a v2 schema the v1 items are merged ADDITIVELY
    (``recording_params.merge_v1_params`` — iterate params, types, binds, checks and
    expectations are kept) and the v2 schema is written; a frozen (``active``)
    recording is refused ``409 RECORDING_FROZEN`` (its schema changes only through
    ``PUT /recordings/{id}/params``, which forks a version). Answers the v1 view."""
    from services.runtime.ai.spec_inputs import extract_recording_param_keys
    from services.runtime.recording_params import merge_v1_params
    from services.runtime.skills.recording_lifecycle import IMMUTABLE_STATUSES

    store = _get_store()
    tenant_id = _vault_tenant(p)
    row = _load_scoped_recording(store, sid, rid, tenant_id)
    if not row:
        raise HTTPException(404, "recording not found in team session")
    current = dict(row)
    if current.get("status") in IMMUTABLE_STATUSES and current.get("skill_id"):
        raise HTTPException(409, {
            "error": "RECORDING_FROZEN",
            "message": "recording is active; change its parameters with "
                       f"PUT /recordings/{rid}/params (a new version is created)"})
    try:
        params = validate_param_config(body.params)
    except RecordingParamError as exc:
        raise HTTPException(422, {"error": "INVALID_RECORDING_PARAMS", "message": str(exc)}) from exc
    steps = current.get("recorded_steps") or []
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
    stored = current.get("dynamic_param_config")
    if isinstance(stored, str):
        stored = json.loads(stored)
    written: dict | list = params
    if isinstance(stored, dict):  # typed v2 schema: merge, never downgrade
        try:
            written = merge_v1_params(stored, params, steps=steps)
        except RecordingParamError as exc:
            raise HTTPException(422, {"error": "INVALID_RECORDING_PARAMS",
                                      "message": str(exc)}) from exc
    with store._conn() as conn:
        store._exec(
            conn,
            "UPDATE skill_recordings SET dynamic_param_config=%s WHERE id=%s AND tenant_id=%s",
            (store._json(written), rid, tenant_id),
        )
    return {"params": _v1_view(written) if isinstance(written, dict) else params}


__all__ = [
    "RecordingParamsBody", "get_recording_param_schema", "get_recording_params",
    "put_recording_param_schema", "router", "set_recording_params",
]
