"""``/feedback`` — "Báo lỗi & góp ý" phase 1 (spec platform-feedback T-4, GitLab #1809).

Eight operations, exactly as ``contracts/openapi/agentos-core.yaml`` tag ``feedback``
declares them (``get_feedback_settings`` · ``create_feedback`` · ``list_my_feedback``
· ``list_feedback_triage`` · ``get_feedback`` · ``update_feedback`` ·
``create_feedback_reply`` · ``download_feedback_attachment``). No ``/api`` prefix
(the ingress strips it, P3.3).

Gates, in order: the kill switch (router dependency — EVERY route answers
``404 FEEDBACK_DISABLED`` while ``AGENTOS_FEEDBACK_ENABLED`` is off, even before
auth) → the permission (``feedback.submit`` for reporters; ``feedback.triage`` for
humans of the AI team — platform admin by default; a ``kind=service`` principal is
refused on every triage/viewer route in phase 1, AD-5) → ``tenant_of`` fail-closed.
Rules live in ``services/runtime/feedback``; these handlers resolve the caller and
map the typed errors to ``{"detail": {"error": <CODE>, "detail": <text>}}``.
Registered from ``_v2_bootstrap.include_tail_routers`` (AD-2: app.py is at budget).
"""
from __future__ import annotations

import asyncio
import logging
from contextlib import contextmanager
from typing import Iterator

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import RedirectResponse, Response
from pydantic import BaseModel, ConfigDict, Field

from services.runtime import feedback as fb
from services.runtime.feedback import attachments as fb_files
from services.runtime.feedback import store as fb_store

from ._feedback_forms import parse_context, read_files
from .auth import Principal, current_principal, require_permission, tenant_of
from .config_flags_extra import feedback_enabled
from .config_run_limits import (
    get_feedback_attachment_retention_days, get_feedback_closed_retention_days,
)
from .errors import permission_denied

logger = logging.getLogger("agentos.api.routes_feedback")

_STATUS = {fb.FeedbackNotFound: 404, fb.FeedbackValidationError: 422,
           fb.FeedbackConflict: 409, fb.FeedbackTooLarge: 413,
           fb.FeedbackStorageUnavailable: 502}


def _feature_gate() -> None:
    """Kill switch (R-14): off ⇒ the whole surface does not exist (404)."""
    if not feedback_enabled():
        raise HTTPException(404, {"error": "FEEDBACK_DISABLED",
                                  "detail": "Chức năng báo lỗi & góp ý đang tắt"})


router = APIRouter(prefix="/feedback", tags=["feedback"],
                   dependencies=[Depends(_feature_gate)])


def _get_store():
    """The ONE process store the app owns."""
    from .app import get_store
    return get_store()


@contextmanager
def _errors() -> Iterator[None]:
    """Typed feedback failure → its HTTP status + stable code (counted)."""
    try:
        yield
    except fb.FeedbackError as exc:
        status = next((s for cls, s in _STATUS.items() if isinstance(exc, cls)), 422)
        fb.count("agentos_feedback_rejected_total", "Feedback requests refused",
                 reason=exc.code)
        raise HTTPException(status, {"error": exc.code, "detail": str(exc)}) from exc


def _allowed(p: Principal, permission: str) -> bool:
    from .authz_evaluator import authorize
    return authorize(p, permission).allow


def _is_triager(p: Principal) -> bool:
    """A HUMAN with the ``feedback.triage`` permission (admin-class on the matrix).

    A ``kind=service`` principal is never a triager in phase 1, whatever scopes it
    carries (AD-5): every worker pod holds both runtime client secrets, so a
    scope-gated service path is a cross-tenant read for any worker process.
    """
    return not p.is_service and _allowed(p, "feedback.triage")


def require_triage(p: Principal = Depends(current_principal)) -> Principal:
    """AI team: a human with ``feedback.triage``; service principals ⇒ 403."""
    if _is_triager(p):
        return p
    raise permission_denied("feedback.triage")


def require_viewer(p: Principal = Depends(current_principal)) -> fb_store.Viewer:
    """Triage first (any report, tenant optional), else the reporter gate
    (``feedback.submit`` + tenant, own reports only). A service principal is
    neither a reporter nor a triager ⇒ 403 ``feedback.triage``."""
    if p.is_service:
        raise permission_denied("feedback.triage")
    if _is_triager(p):
        return fb_store.Viewer(sub=p.username, tenant_id=p.tenant_id, is_triage=True)
    if not _allowed(p, "feedback.submit"):
        raise permission_denied("feedback.submit")
    return fb_store.Viewer(sub=p.username, tenant_id=tenant_of(p))


def _page(result: tuple[list[dict], str | None, bool]) -> dict:
    items, next_cursor, has_more = result
    return {"items": items, "next_cursor": next_cursor, "has_more": has_more}


class FeedbackTriagePatchBody(BaseModel):
    """Contract ``FeedbackTriagePatch`` — only the keys sent are applied."""

    model_config = ConfigDict(extra="forbid")

    status: str | None = None
    reply: str | None = Field(default=None, max_length=fb.MAX_REPLY)
    ai_category: str | None = Field(default=None, max_length=200)
    ai_summary: str | None = Field(default=None, max_length=4000)
    jira_key: str | None = Field(default=None, max_length=64)


@router.get("/settings")
def get_feedback_settings(
    p: Principal = Depends(require_permission("feedback.submit")),
) -> dict:
    """Contract ``FeedbackSettings`` — the widget shows only when this is a 200."""
    return {"enabled": True, "limits": {
        "max_files": fb.MAX_FILES, "max_total_bytes": fb.MAX_TOTAL_BYTES,
        "max_description": fb.MAX_DESCRIPTION, "max_reply": fb.MAX_REPLY,
        "max_recording_seconds": fb.MAX_RECORDING_SECONDS,
        "allowed_types": [*fb.ALLOWED_TYPES, ".log"],
        "attachment_retention_days": get_feedback_attachment_retention_days(),
        "closed_retention_days": get_feedback_closed_retention_days()}}


@router.post("", status_code=201)
async def create_feedback(
    category: str = Form(...),
    severity: str = Form(...),
    description: str = Form(...),
    context: str | None = Form(default=None),
    files: list[UploadFile] | None = File(default=None),
    p: Principal = Depends(require_permission("feedback.submit")),
) -> dict:
    """Submit one report (multipart ``FeedbackCreateForm``) → ``Feedback`` with its code."""
    tenant_id = tenant_of(p)  # fail-closed: no tenant ⇒ 403, nothing stored
    with _errors():
        ctx = parse_context(context)
        incoming = await read_files(files)
        return await asyncio.to_thread(
            fb_store.create, _get_store(), tenant_id, reporter_sub=p.username,
            category=category, severity=severity, description=description,
            context=ctx, files=incoming)


@router.get("/mine")
def list_my_feedback(
    cursor: str | None = Query(None, description="Opaque cursor from next_cursor."),
    limit: int = Query(50, ge=1, le=200),
    p: Principal = Depends(require_permission("feedback.submit")),
) -> dict:
    """The caller's own reports, newest first (``FeedbackPage``)."""
    tenant_id = tenant_of(p)
    with _errors():
        return _page(fb_store.list_mine(_get_store(), tenant_id, p.username,
                                        cursor=cursor, limit=limit))


@router.get("/triage")
def list_feedback_triage(
    status: str | None = Query(None),
    category: str | None = Query(None),
    tenant_id: str | None = Query(None),
    cursor: str | None = Query(None, description="Opaque cursor from next_cursor."),
    limit: int = Query(50, ge=1, le=200),
    p: Principal = Depends(require_triage),
) -> dict:
    """Every tenant's reports for the AI team (``FeedbackPage``)."""
    with _errors():
        return _page(fb_store.list_triage(_get_store(), status=status, category=category,
                                          tenant_id=tenant_id, cursor=cursor, limit=limit))


@router.get("/{feedback_id}")
def get_feedback(feedback_id: str, viewer: fb_store.Viewer = Depends(require_viewer)) -> dict:
    """One report + timeline + attachments (``FeedbackDetail``); not yours ⇒ 404."""
    with _errors():
        return fb_store.detail(_get_store(), feedback_id, viewer)


@router.patch("/{feedback_id}")
def update_feedback(
    feedback_id: str, body: FeedbackTriagePatchBody,
    p: Principal = Depends(require_triage),
) -> dict:
    """Triage: status move (AD-5), public reply, phase-2 placeholders (``Feedback``)."""
    changes = body.model_dump(include=body.model_fields_set)
    with _errors():
        return fb_store.patch(_get_store(), feedback_id, actor_sub=p.username,
                              changes=changes)


@router.post("/{feedback_id}/replies", status_code=201)
async def create_feedback_reply(
    feedback_id: str,
    body: str = Form(...),
    files: list[UploadFile] | None = File(default=None),
    viewer: fb_store.Viewer = Depends(require_viewer),
) -> dict:
    """A reply (+ files) on a report (``FeedbackReplyForm`` → ``FeedbackEvent``)."""
    with _errors():
        incoming = await read_files(files)
        return await asyncio.to_thread(fb_store.add_reply, _get_store(), feedback_id,
                                       viewer, body=body, files=incoming)


@router.get("/{feedback_id}/attachments/{attachment_id}")
def download_feedback_attachment(
    feedback_id: str, attachment_id: str,
    viewer: fb_store.Viewer = Depends(require_viewer),
) -> Response:
    """302 to a short-lived presigned URL that downloads (never renders); when
    presigning is unavailable, stream with ``nosniff`` + ``attachment``."""
    with _errors():
        row = fb_store.attachment_row(_get_store(), feedback_id, attachment_id, viewer)
        try:
            return RedirectResponse(fb_files.presigned_url(row), status_code=302)
        except fb.FeedbackError:
            raise
        except Exception as exc:  # noqa: BLE001 — presign is local; fall back to a stream
            logger.warning("feedback attachment presign failed, streaming: %s", exc)
        body = fb_files.read_object(row)
    return Response(content=body, media_type=row["content_type"], headers={
        "Content-Disposition": fb_files.content_disposition(row["file_name"]),
        "X-Content-Type-Options": "nosniff"})


__all__ = [
    "FeedbackTriagePatchBody", "create_feedback", "create_feedback_reply",
    "download_feedback_attachment", "get_feedback", "get_feedback_settings",
    "list_feedback_triage", "list_my_feedback", "require_triage", "require_viewer",
    "router", "update_feedback",
]
