"""Stored templates of a workflow's file inputs (spec ``hr-12-bhxh-decrease-resigned`` R-11 /
R-12, T-16).

  - ``GET  /workflows/{wf_id}/stored-templates`` — one entry per input declared
    ``{"type": "file", "stored": true}``: ``{input_name, label, required, latest, versions}``
    (``latest`` = newest active version or ``null``). Read by the settings page and by the run
    form ("Đang dùng mẫu đã lưu (phiên bản N, ngày …)").
  - ``POST /workflows/{wf_id}/stored-templates/{input_name}`` (multipart ``file``) — store the
    workbook as the NEXT version (older versions kept). Returns the new version's view.

Data + rules live in ``runtime.report_delivery.template_store``; this module is auth + error
mapping (the shape of ``routes_workflow_param_sets``). Mounted without a prefix from
``_teach_recorded_routers`` (ingress strips ``/api``).

Access (default deny): reading needs ``workflow.read`` on a workflow of the caller's tenant;
saving needs ``workflow.edit`` AND ownership of the workflow (``load_for_write``, the check
every lifecycle verb uses). Another tenant's id is a 404, never a 403 that would confirm it
exists. Upload: ``.xlsx`` only, ``Path(name).name``, read bounded at ``TEMPLATE_MAX_BYTES``,
zip-bomb / macro guards of the template writer. Audit ``workflow_template.saved`` (ids, version,
hashes — never cell values).
"""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile

from services.runtime.report_delivery import template_store
from services.runtime.report_delivery.template_writer import TEMPLATE_MAX_BYTES

from ._lifecycle_permissions import require_lifecycle_permission
from ._upload_read import read_bounded
from .auth import Principal, tenant_of

router = APIRouter(tags=["workflows"])


def _store():
    from .app import get_store

    return get_store()


def _workflow(store, p: Principal, wf_id: str, *, write: bool) -> dict:
    """The workflow row — 404 for a missing / another tenant's workflow, 403 when writing
    someone else's process."""
    from ._workflows_lifecycle_state import WorkflowNotFound, _load, load_for_write

    try:
        return (load_for_write(store, tenant_of(p), wf_id, actor_sub=p.username,
                               is_admin=p.is_admin) if write
                else _load(store, tenant_of(p), wf_id, is_admin=p.is_admin))
    except WorkflowNotFound:
        raise HTTPException(404, detail=f"Không tìm thấy quy trình {wf_id}") from None
    except PermissionError as exc:
        raise HTTPException(403, detail=str(exc)) from None


@router.get("/workflows/{wf_id}/stored-templates")
async def list_stored_templates(
        wf_id: str,
        p: Principal = Depends(require_lifecycle_permission("workflow.read"))) -> dict:
    store = _store()
    row = _workflow(store, p, wf_id, write=False)
    inputs = await asyncio.to_thread(
        template_store.summaries, store, tenant_id=row["tenant_id"], workflow_id=wf_id,
        definition=row.get("definition"))
    return {"workflow_id": wf_id, "inputs": inputs}


@router.post("/workflows/{wf_id}/stored-templates/{input_name}")
async def save_stored_template(
        wf_id: str, input_name: str, file: UploadFile = File(...),
        p: Principal = Depends(require_lifecycle_permission("workflow.edit"))) -> dict:
    store = _store()
    row = _workflow(store, p, wf_id, write=True)
    names = {str(d["name"]) for d in template_store.stored_inputs(row.get("definition"))}
    if input_name not in names:
        raise HTTPException(404, detail=(
            f"Quy trình {wf_id} không có ô dữ liệu '{input_name}' dùng mẫu cố định"))
    try:
        filename = template_store.safe_filename(file.filename)  # sanitized: Path(name).name
    except template_store.StoredTemplateError as exc:
        raise HTTPException(422, detail=f"Chưa lưu: {exc}.") from None
    content = await read_bounded(file, TEMPLATE_MAX_BYTES)
    try:
        return await asyncio.to_thread(
            template_store.save_version, store, tenant_id=row["tenant_id"], workflow_id=wf_id,
            input_name=input_name, filename=filename, content=content, actor=p.username)
    except template_store.StoredTemplateStorageError as exc:
        raise HTTPException(503, detail=f"Chưa lưu: {exc}. Hãy thử lại sau.") from None
    except ValueError as exc:  # StoredTemplateError + the writer's zip / xlsx refusals
        raise HTTPException(422, detail=f"Chưa lưu: {exc}.") from None


__all__ = ["router"]
