"""Stored templates of a workflow's file inputs (spec ``hr-12-bhxh-decrease-resigned`` R-11 /
R-12, T-16).

  - ``GET  /workflows/{wf_id}/stored-templates`` — one entry per input declared
    ``{"type": "file", "stored": true}``: ``{input_name, label, required, latest, versions}``
    (``latest`` = newest active version or ``null``). Read by the settings page and by the run
    form ("Đang dùng mẫu đã lưu (phiên bản N, ngày …)").
  - ``POST /workflows/{wf_id}/stored-templates/{input_name}`` (multipart ``file``) — store the
    workbook as the NEXT version (older versions kept). Returns the new version's view.
  - ``GET  /workflows/{wf_id}/stored-templates/{input_name}/versions/{version}/download-url``
    — ``{url, filename}``, a presigned link to one saved version (spec
    ``hr-bhxh-worker-consolidation`` R-10; the shape of ``/artifacts/{id}/download-url``), read
    by the preview / download icons of the run form and the settings page.

Query ``role`` (spec ``run-input-sample-file`` AD-3) on all three: ``stored`` (default, the
file runs use) or ``sample`` (the sample file a run form offers for download, on an input
declared ``{"type": "file", "sample": true}``); any other value is a 422. An input not declared
for that role is a 404.

Data + rules live in ``runtime.report_delivery.template_store``; this module is auth + error
mapping (the shape of ``routes_workflow_param_sets``). Mounted without a prefix from
``_teach_recorded_routers`` (ingress strips ``/api``).

Access (default deny): reading needs ``workflow.read`` on a workflow of the caller's tenant;
saving needs ``workflow.edit`` AND ownership of the workflow (``load_for_write``, the check
every lifecycle verb uses). Another tenant's id is a 404, never a 403 that would confirm it
exists. Upload: ``.xlsx`` only, ``Path(name).name``, read bounded at ``TEMPLATE_MAX_BYTES``,
zip-bomb / macro guards of the template writer. Audit ``workflow_template.saved`` (ids, version,
hashes — never cell values); a download link is audited ``workflow_template.downloaded`` once
issued, with the same read access as the list and the key checked inside the tenant scope.
"""
from __future__ import annotations

import asyncio
import logging

from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile

from services.infra.object_key_scope import ObjectKeyScopeError
from services.runtime.report_delivery import template_accept, template_sample, template_store
from services.runtime.report_delivery.template_writer import TEMPLATE_MAX_BYTES

from ._lifecycle_permissions import require_lifecycle_permission
from ._upload_read import read_bounded
from .auth import Principal, tenant_of

logger = logging.getLogger("agentos.api.routes_workflow_templates")
router = APIRouter(tags=["workflows"])

#: ``?role=`` — validated by FastAPI (anything else ⇒ 422 before the handler runs).
Role = Literal["stored", "sample"]
_ROLE_QUERY = Query(template_sample.ROLE_STORED, description="stored | sample")
#: The 404 wording per role ("… không có ô dữ liệu 'x' <suffix>").
_NOT_DECLARED = {template_sample.ROLE_STORED: "dùng mẫu cố định",
                 template_sample.ROLE_SAMPLE: "có file mẫu"}


def _store():
    from .app import get_store

    return get_store()


def _declared_input(row: dict, wf_id: str, input_name: str, role: str) -> dict:
    """The file input's declaration for ``role``; 404 unless the workflow definition declares
    ``input_name`` for that role (``template_sample.declared_for_role``)."""
    decl = template_sample.declared_for_role(row.get("definition"), input_name, role)
    if decl is None:
        raise HTTPException(404, detail=(
            f"Quy trình {wf_id} không có ô dữ liệu '{input_name}' {_NOT_DECLARED[role]}"))
    return decl


def _workflow(store, p: Principal, wf_id: str, *, write: bool) -> dict:
    """The workflow row — 404 for a missing / another tenant's workflow, 403 when writing
    someone else's process."""
    from ._workflows_lifecycle_state import WorkflowNotFound, _load, load_for_write

    try:
        return (load_for_write(store, tenant_of(p), wf_id, actor_sub=p.username,
                               is_admin=p.is_admin) if write
                else _load(store, tenant_of(p), wf_id, is_admin=p.is_admin, principal=p))
    except WorkflowNotFound:
        raise HTTPException(404, detail=f"Không tìm thấy quy trình {wf_id}") from None
    except PermissionError as exc:
        raise HTTPException(403, detail=str(exc)) from None


@router.get("/workflows/{wf_id}/stored-templates")
async def list_stored_templates(
        wf_id: str, role: Role = _ROLE_QUERY,
        p: Principal = Depends(require_lifecycle_permission("workflow.read"))) -> dict:
    store = _store()
    row = _workflow(store, p, wf_id, write=False)
    inputs = await asyncio.to_thread(
        template_store.summaries, store, tenant_id=row["tenant_id"], workflow_id=wf_id,
        definition=row.get("definition"), role=role)
    return {"workflow_id": wf_id, "role": role, "inputs": inputs}


@router.post("/workflows/{wf_id}/stored-templates/{input_name}")
async def save_stored_template(
        wf_id: str, input_name: str, file: UploadFile = File(...), role: Role = _ROLE_QUERY,
        p: Principal = Depends(require_lifecycle_permission("workflow.edit"))) -> dict:
    store = _store()
    row = _workflow(store, p, wf_id, write=True)
    decl = _declared_input(row, wf_id, input_name, role)
    try:  # sanitized: Path(name).name; then the type the input is declared for
        filename = template_accept.check_accepted(
            template_store.safe_filename(file.filename), decl.get("accept"))
    except template_store.StoredTemplateError as exc:
        raise HTTPException(422, detail=f"Chưa lưu: {exc}.") from None
    content = await read_bounded(file, TEMPLATE_MAX_BYTES)
    try:
        return await asyncio.to_thread(
            template_store.save_version, store, tenant_id=row["tenant_id"], workflow_id=wf_id,
            input_name=input_name, filename=filename, content=content, actor=p.username,
            role=role)
    except template_store.StoredTemplateStorageError as exc:
        raise HTTPException(503, detail=f"Chưa lưu: {exc}. Hãy thử lại sau.") from None
    except ValueError as exc:  # StoredTemplateError + the writer's zip / xlsx refusals
        raise HTTPException(422, detail=f"Chưa lưu: {exc}.") from None


@router.get("/workflows/{wf_id}/stored-templates/{input_name}/versions/{version}/download-url")
async def stored_template_download_url(
        wf_id: str, input_name: str, version: int, role: Role = _ROLE_QUERY,
        p: Principal = Depends(require_lifecycle_permission("workflow.read"))) -> dict:
    from .routes_runs_views import _content_disposition  # the artifact download's RFC 5987 form

    store = _store()
    row = _workflow(store, p, wf_id, write=False)
    _declared_input(row, wf_id, input_name, role)
    saved = await asyncio.to_thread(
        template_store.get_version, store, tenant_id=row["tenant_id"], workflow_id=wf_id,
        input_name=input_name, version=version, role=role)
    if saved is None:
        raise HTTPException(404, detail=(
            f"Không tìm thấy phiên bản {version} của mẫu '{input_name}'"))
    try:
        return await asyncio.to_thread(
            template_store.download_link, store, saved, actor=p.username,
            disposition=_content_disposition(saved["filename"]))
    except ObjectKeyScopeError as exc:
        logger.warning("stored template %s refused: %s", saved["template_id"], exc)
        raise HTTPException(403, detail="Tệp mẫu nằm ngoài phạm vi dữ liệu của đơn vị.") from None
    except template_store.StoredTemplateStorageError as exc:
        logger.warning("stored template download-url failed: %s (%r)", exc, exc.__cause__)
        raise HTTPException(503, detail=(
            f"Chưa tạo được link tải: {exc}. Hãy thử lại sau.")) from None


__all__ = ["router"]
