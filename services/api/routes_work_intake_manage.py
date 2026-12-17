"""``/work-intake`` — the team's doors (spec work-intake T-20): the manage queue
(``list_work_intakes_manage``), the export (``export_work_intakes``), the team action
(``update_work_intake`` = PATCH) and the reply (``create_work_intake_reply``: the team, or
the owner while ``need_info``).

Own file for the 400-LOC budget, registered by ``_v2_bootstrap`` BEFORE the submitter
router: ``/work-intake/{intake_id}`` would otherwise capture ``/manage`` and ``/export``.
Same kill switch, same error mapping and the same caller gates as
:mod:`.routes_work_intake` (imported, not copied): the queue admits a HUMAN with
``work_intake.manage`` or ``work_intake.view_all`` (read-only); export and PATCH need
``work_intake.manage`` (view_all and service principals ⇒ 403). The queue and the export
share the ONE filter rule (``listing.filters``), so the file the team downloads matches
the queue it filtered; over ``export.MAX_ROWS`` the export fails LOUD (422 with ``total``
and ``max_rows``) — never a truncated file. Every export is audited
``work_intake.exported``. Also the submitter's seed examples (``list_work_intake_examples``,
AD-17): the ONE seed via ``examples.list_examples``, gate ``require_submit``.
"""
from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict

import services.runtime.work_intake as wi
from services.runtime.report_delivery.tabular_export import BUSINESS_TZ
from services.runtime.work_intake import examples as wi_examples
from services.runtime.work_intake import export as wi_export
from services.runtime.work_intake import lifecycle as wi_life
from services.runtime.work_intake import listing as wi_listing
from services.runtime.work_intake import store as wi_store

from .config_integrations import get_portal_public_url
from .errors import permission_denied
from .routes_work_intake import (
    _errors, _feature_gate, _get_store, _page, require_manage, require_manage_reader,
    require_reader, require_submit,
)

router = APIRouter(prefix="/work-intake", tags=["work-intake"],
                   dependencies=[Depends(_feature_gate)])


class WorkIntakePatchBody(BaseModel):
    """Contract ``WorkIntakePatch`` — only the keys sent are applied (``null`` clears)."""

    model_config = ConfigDict(extra="forbid")

    status: str | None = None
    lane: str | None = None
    reply: str | None = None
    assignee_sub: str | None = None
    teacher_sub: str | None = None
    pic_sub: str | None = None
    duplicate_of: str | None = None
    workflow_id: str | None = None


#: Contract ``WorkIntakeWorkplaceMode`` — rendered from the ONE server vocabulary (pinned
#: equal to the contract enum by ``test_work_intake_contract.py``); unknown ⇒ 422.
WorkplaceMode = Enum("WorkplaceMode", {m: m for m in wi.WORKPLACE_MODES}, type=str)


@router.get("/examples")
def list_work_intake_examples(mode: WorkplaceMode = Query(...),
                              _v: wi_store.Viewer = Depends(require_submit)) -> dict:
    """The seed examples of one workplace mode, verbatim (``WorkIntakeExamples``)."""
    with _errors():
        return wi_examples.list_examples(mode.value)


def _filters(status: str | None, lane: str | None, tenant_id: str | None,
             workplace_mode: str | None, workplace_chain: str | None, assignee: str | None,
             dup: str | None, q: str | None) -> dict[str, Any]:
    return {"status": status, "lane": lane, "tenant_id": tenant_id or None,
            "workplace_mode": workplace_mode, "workplace_chain": workplace_chain,
            "assignee": assignee or None, "dup": dup, "q": q}


@router.get("/manage")
def list_work_intakes_manage(
    status: str | None = Query(None),
    lane: str | None = Query(None),
    tenant_id: str | None = Query(None),
    workplace_mode: str | None = Query(None),
    workplace_chain: str | None = Query(None),
    assignee: str | None = Query(None),
    dup: str | None = Query(None),
    q: str | None = Query(None),
    cursor: str | None = Query(None, description="Opaque cursor from next_cursor."),
    limit: int = Query(wi_listing.DEFAULT_LIMIT, ge=1, le=wi_listing.MAX_LIMIT),
    viewer: wi_store.Viewer = Depends(require_manage_reader),
) -> dict:
    """The submitted tickets the viewer's team scope reaches (``view_all``: every tenant's),
    newest submit first (``WorkIntakePage``)."""
    with _errors():
        return _page(wi_listing.list_manage(
            _get_store(), viewer=viewer, cursor=cursor, limit=limit,
            **_filters(status, lane, tenant_id, workplace_mode, workplace_chain, assignee, dup, q)))


@router.get("/export")
def export_work_intakes(
    format: str = Query("xlsx", description="xlsx | csv | json"),  # noqa: A002 — contract name
    status: str | None = Query(None),
    lane: str | None = Query(None),
    tenant_id: str | None = Query(None),
    workplace_mode: str | None = Query(None),
    workplace_chain: str | None = Query(None),
    assignee: str | None = Query(None),
    dup: str | None = Query(None),
    q: str | None = Query(None),
    viewer: wi_store.Viewer = Depends(require_manage),
) -> Response:
    """The filtered tickets as ``xlsx`` / ``csv`` / ``json`` (``export.render``)."""
    filters = _filters(status, lane, tenant_id, workplace_mode, workplace_chain, assignee, dup, q)
    store = _get_store()
    with _errors():
        if format not in wi_export.FORMATS:
            raise wi.WorkIntakeValidationError(
                f"format không hợp lệ: {format!r} (cho phép: {wi_export.FORMATS})")
        rows, files = wi_export.collect(store, base_url=get_portal_public_url(), viewer=viewer,
                                         **filters)
        body = wi_export.render(rows, files, format)
    store.audit(event_type="work_intake.exported", actor=viewer.sub,
                tenant_id=filters["tenant_id"] or "",
                payload={"format": format, "filters": filters, "row_count": len(rows)})
    filename = f"work-intake-{datetime.now(BUSINESS_TZ):%Y%m%d}.{format}"
    return Response(content=body, media_type=wi_export.MEDIA_TYPES[format], headers={
        "Content-Disposition": f'attachment; filename="{filename}"',
        "Cache-Control": "no-store"})


@router.patch("/{intake_id}")
def update_work_intake(intake_id: str, body: WorkIntakePatchBody,
                       viewer: wi_store.Viewer = Depends(require_manage)) -> dict:
    """Team action: status move, lane, reply, accounts, live link → ``WorkIntake``."""
    changes = body.model_dump(include=body.model_fields_set)
    with _errors():
        return wi_life.patch(_get_store(), viewer, intake_id, changes)


class WorkIntakeReplyBody(BaseModel):
    """Contract ``WorkIntakeReplyPost``."""

    model_config = ConfigDict(extra="forbid")

    body: str


@router.post("/{intake_id}/replies", status_code=201)
def create_work_intake_reply(intake_id: str, body: WorkIntakeReplyBody,
                             viewer: wi_store.Viewer = Depends(require_reader)) -> dict:
    """A message (never a move, D29) → ``{event, revision}``: the team, or the owner while
    ``need_info``. Who may reply is the store's rule (``lifecycle.reply``); a caller who may
    READ the ticket but not reply (PIC, teacher, view_all alone) is 403 — the ticket's
    existence is no secret to them — anyone else keeps the store's 404."""
    store = _get_store()
    with _errors():
        try:
            return wi_life.reply(store, viewer, intake_id, body=body.body)
        except wi.WorkIntakeNotFound:
            wi_store._load(store, intake_id, viewer)  # not readable ⇒ the same 404
            raise permission_denied("work_intake.manage") from None


__all__ = ["WorkIntakePatchBody", "WorkIntakeReplyBody", "WorkplaceMode",
           "create_work_intake_reply", "export_work_intakes", "list_work_intake_examples",
           "list_work_intakes_manage", "router", "update_work_intake"]
