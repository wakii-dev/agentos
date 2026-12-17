"""``GET /approvals/{approval_id}/files/{file_id}`` — the approver opens a file the card
says approving will attach (spec run-form-inputs-image-preview R-6).

Harness component: **Governance** (the human sees the exact consequence — the image that
will go onto the ticket — before deciding) behind **Security** (default DENY):

* the caller must pass EVERY gate a decider of THIS approval passes
  (``routes_approvals._decidable``: tenant, assigned approver, approver role, separation
  of duties) and hold ``approvals.decide`` — the same rule as deciding it;
* ``file_id`` must be listed on one of the approval's card rows (``preview_files``); the
  ref is the one the platform stored server-side when it built the card, never anything
  built from the request; the read is the send's door (a run of the approval's chain
  wrote it, tenant + bucket + size cap — ``approval_preview.preview_file``);
* unknown approval / unlisted or unreadable file ⇒ 404, with no key or reason in it.

Served with the type read off the stored bytes, ``nosniff`` and ``no-store``; audited
(``approval.file_previewed``, ids only).
"""
from __future__ import annotations

import asyncio

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response

from .auth import Principal, require_permission

router = APIRouter(tags=["approvals"])


@router.get("/approvals/{approval_id}/files/{file_id}")
async def approval_file(approval_id: str, file_id: str,
                        p: Principal = Depends(require_permission("approvals.decide"))
                        ) -> Response:
    from ..runtime.tools.approval_preview import PreviewFileNotFound, preview_file
    from .routes_approvals import _decidable, _get_store
    from .routes_runs_views import _content_disposition

    store = _get_store()
    approval = _decidable(store, approval_id, p)  # 404 unknown · 403 not a decider of it
    try:
        body, filename, ctype = await asyncio.to_thread(preview_file, store, approval, file_id)
    except PreviewFileNotFound as exc:
        raise HTTPException(404, "file not found") from exc
    store.audit(run_id=approval.get("run_id"), actor=p.username,
                event_type="approval.file_previewed",
                payload={"approval_id": approval_id, "file_id": file_id})
    return Response(content=body, media_type=ctype, headers={
        "Content-Disposition": _content_disposition(filename),
        "X-Content-Type-Options": "nosniff", "Cache-Control": "private, no-store"})


# approvals-rejected-block-failed-runs (#2352) R-2/R-4/R-5: "Chạy lỗi" rows + "Cho quét lại",
# mounted through this sub-router because routes_approvals.py sits at its size ceiling.
from .routes_approval_failed_runs import router as _failed_runs_router  # noqa: E402

router.include_router(_failed_runs_router)

# approval-picker-dropdown R-7 / R-11 (#3081): the names of ONE card's codes, same reason.
from .routes_approval_labels import router as _labels_router  # noqa: E402

router.include_router(_labels_router)

# approval-mail-row-reject-note R-9 / R-10 (#3314): the text of ONE mail card's mail, same reason.
from .routes_approval_mail_body import router as _mail_body_router  # noqa: E402

router.include_router(_mail_body_router)

__all__ = ["approval_file", "router"]
