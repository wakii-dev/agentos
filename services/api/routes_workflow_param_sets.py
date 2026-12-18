"""``GET/PUT /workflows/{wf_id}/param-sets/{step_id}`` — the list a map step iterates
(spec ``teach-recorded-workflow-e2e`` R-7 / D-7 / D-15; contract
``get_workflow_param_set`` / ``put_workflow_param_set``).

The rows are DATA (``workflow_param_sets``), edited here, in the activation form or
through the chat form card — never N copied steps. Mounted without a prefix from
``_teach_recorded_routers`` (ingress strips ``/api``).

Access: ``workflow.edit`` (RBAC) on a workflow of the caller's tenant — another
tenant's id is a 404, never a 403 that would confirm it exists. Writing also needs
ownership of the workflow (``load_for_write``, the check every lifecycle verb uses).
Values are validated by the ONE parameter validator against the body recording's
``iterate`` parameters (``422`` CodedFieldError ``param_invalid``). Audit:
``param_set.updated`` (ids and counts only — row values are business data and stay
out of the audit row).
"""
from __future__ import annotations

from typing import Literal, Union

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictFloat, StrictInt, StrictStr

from services.runtime import workflow_param_sets_store as param_sets

from ._lifecycle_permissions import require_lifecycle_permission
from .config_tunables import get_map_max_rows
from .auth import Principal, tenant_of

router = APIRouter(tags=["workflows"])

_Value = Union[StrictStr, StrictInt, StrictFloat, StrictBool]


class ParamSetRowBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    row_key: str | None = Field(None, pattern=r"^wpr_[0-9a-f]{8,32}$")
    label: str = Field(..., min_length=1, max_length=120)
    values: dict[str, _Value]


class ParamSetPutBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    #: Same ceiling as the run-start expansion (``AGENTOS_MAP_MAX_ROWS``, H6).
    rows: list[ParamSetRowBody] = Field(..., min_length=1, max_length=get_map_max_rows())
    login_policy: Literal["fresh", "shared"] = "fresh"


def _store():
    from .app import get_store

    return get_store()


def _map_step(store, p: Principal, wf_id: str, step_id: str, *, write: bool) -> dict:
    """The workflow's map step ``step_id`` — 404 for another tenant's / a missing
    workflow or a step that is not a map; 403 when writing someone else's process."""
    from ._workflows_lifecycle_state import WorkflowNotFound, _load, load_for_write

    try:
        row = (load_for_write(store, tenant_of(p), wf_id, actor_sub=p.username,
                              is_admin=p.is_admin) if write
               else _load(store, tenant_of(p), wf_id, is_admin=p.is_admin, principal=p))
    except WorkflowNotFound:
        raise HTTPException(404, detail=f"Không tìm thấy quy trình {wf_id}") from None
    except PermissionError as exc:
        raise HTTPException(403, detail=str(exc)) from None
    try:
        step = param_sets.map_step_of(row.get("definition"), step_id)
    except param_sets.NotAMapStep as exc:
        raise HTTPException(404, detail=str(exc)) from None
    return {"row": row, "step": step}


@router.get("/workflows/{wf_id}/param-sets/{step_id}")
async def get_workflow_param_set(
        wf_id: str, step_id: str,
        p: Principal = Depends(require_lifecycle_permission("workflow.edit"))) -> dict:
    store = _store()
    found = _map_step(store, p, wf_id, step_id, write=False)
    tenant_id = found["row"]["tenant_id"]
    current = param_sets.get_active(store, tenant_id=tenant_id, workflow_id=wf_id,
                                    step_id=step_id)
    if current is None:
        raise HTTPException(404, detail=f"Bước lặp {step_id!r} chưa có danh sách tham số")
    return {**current, "iterate_params": _iterate_params(store, tenant_id, found["step"])}


def _iterate_params(store, tenant_id: str, step: dict) -> list[dict]:
    """The body recording's ``iterate`` parameters — the typed columns of the list
    (review UI-3). A recording that can no longer be read gives none: the rows still
    show, and a save is refused by the validator by name (never accepted unchecked)."""
    try:
        return list(param_sets.iterate_schema(store, tenant_id=tenant_id, step=step)["params"])
    except param_sets.ParamSetInvalid:
        return []


@router.put("/workflows/{wf_id}/param-sets/{step_id}")
async def put_workflow_param_set(
        wf_id: str, step_id: str, body: ParamSetPutBody,
        p: Principal = Depends(require_lifecycle_permission("workflow.edit"))) -> dict:
    store = _store()
    found = _map_step(store, p, wf_id, step_id, write=True)
    tenant_id = found["row"]["tenant_id"]
    rows = [r.model_dump() for r in body.rows]
    try:
        schema = param_sets.iterate_schema(store, tenant_id=tenant_id, step=found["step"])
        param_sets.validate_rows(schema, rows)
        saved = param_sets.replace_rows(
            store, tenant_id=tenant_id, workflow_id=wf_id, step_id=step_id, rows=rows,
            login_policy=body.login_policy, actor=p.username)
    except param_sets.ParamSetInvalid as exc:
        raise HTTPException(422, detail=exc.errors) from None
    param_set = saved["param_set"]
    store.audit(event_type="param_set.updated", actor=p.username, tenant_id=tenant_id,
                payload={"workflow_id": wf_id, "step_id": step_id,
                         "param_set_id": param_set["param_set_id"],
                         "previous_param_set_id": saved["previous_id"],
                         "rows": len(param_set["rows"]), "login_policy": body.login_policy,
                         "added_row_keys": saved["added"],
                         "removed_row_keys": saved["removed"]})
    return {**param_set, "iterate_params": list(schema["params"])}


__all__ = ["router"]
