"""``GET /approvals/{approval_id}/mail-body`` - the text of the mail a mail-approval card asks
the approver to send (spec approval-mail-row-reject-note R-9 / R-10, #3314).

Harness component: **Governance** (the approver reads what they are about to send) behind
**Security** (default DENY): the caller must pass EVERY gate a decider of THIS approval passes
(``routes_approvals._decidable``) and hold ``approvals.decide`` - the same rule as
``GET /approvals/{id}/files/{file_id}``. The source is ``mail.body_ref`` of the card's own run
(``approval_mail_body.read_mail_body``), never anything from the request.

Answer ``{"html": "<text>"}`` as JSON (never ``text/html``, so opening the URL cannot run a
script in the mail), ``private, no-store`` + ``nosniff``. Any approval that is not a mail card
or whose body cannot be read ⇒ one plain 404 (no key, no reason). Audited
(``approval.mail_body_viewed``, the approval id only).
"""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse

from .auth import Principal, require_permission

router = APIRouter(tags=["approvals"])


@router.get("/approvals/{approval_id}/mail-body")
async def approval_mail_body(approval_id: str,
                             p: Principal = Depends(require_permission("approvals.decide"))
                             ) -> JSONResponse:
    from ..runtime.approval_mail_body import MailBodyUnavailable, read_mail_body
    from .routes_approvals import _decidable, _get_store

    store = _get_store()
    approval = await asyncio.to_thread(_decidable, store, approval_id, p)  # 404 / 403 / 409
    if approval.get("status") != "pending":  # OQ-5: readable only while it waits for a decision
        raise HTTPException(409, "approval is not pending")
    try:
        html = await asyncio.to_thread(read_mail_body, store, approval)
    except MailBodyUnavailable as exc:
        raise HTTPException(404, "mail body not found") from exc
    await asyncio.to_thread(
        store.audit, run_id=approval.get("run_id"), actor=p.username,
        event_type="approval.mail_body_viewed", payload={"approval_id": approval_id})
    return JSONResponse({"html": html}, headers={
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


__all__ = ["approval_mail_body", "router"]
