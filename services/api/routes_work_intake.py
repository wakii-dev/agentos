"""``/work-intake`` — "Đăng ký Oshin số", the submitter's doors (spec work-intake T-20).

Exactly the operations of ``contracts/openapi/agentos-core.yaml`` tag ``work-intake`` that
belong to the person registering a job (settings · create · mine · detail · story · files ·
ask · answers · Phiếu 6 RÕ · duplicate check / answer · submit · withdraw). The team's
doors (manage list, export, PATCH, reply) live in :mod:`.routes_work_intake_manage`, the
teach bridge in :mod:`.routes_work_intake_bridge` (400-LOC budget); both reuse the gates
below. No ``/api`` prefix (the ingress strips it, P3.3).

Gates, in order: the kill switch (router dependency — EVERY route answers
``404 WORK_INTAKE_DISABLED`` while ``AGENTOS_WORK_INTAKE_ENABLED`` is off, even before
auth) → the permission (``work_intake.submit`` for people; ``work_intake.manage`` /
``work_intake.view_all`` for the team) — a ``kind=service`` principal is refused on EVERY
route (403), and ``store.Viewer`` drops manage / view_all for it too → the ONE read rule
``work_intake.store._load`` (anyone outside it: ``404 WORK_INTAKE_NOT_FOUND``; a ``manage``
lead reads its own domains' tickets only, D44). Handlers resolve the caller and map the typed
errors to ``{"detail": {"error": <CODE>, "detail": <text>, …extra}}``. Registered by
``_v2_bootstrap`` after the manage router (``/manage``, ``/export`` first).
"""
from __future__ import annotations

import asyncio
import logging
from contextlib import contextmanager
from typing import Any, Iterator, Mapping

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import RedirectResponse, Response
from pydantic import BaseModel, ConfigDict

import services.runtime.work_intake as wi
from services.runtime.work_intake import attachments as wi_files
from services.runtime.work_intake import lifecycle as wi_life
from services.runtime.work_intake import listing as wi_listing
from services.runtime.work_intake import six_ro as wi_six_ro
from services.runtime.work_intake import store as wi_store
from services.runtime.work_intake import story_schema as wi_story_schema
from services.runtime.object_attachments.files import content_disposition

from ._teams_rate_limit import check_tenant_limit
from ._upload_read import read_bounded
from .auth import Principal, current_principal, tenant_of
from .config_flags_extra import work_intake_enabled
from .config_run_limits import work_intake_teach_bridge_enabled
from .errors import permission_denied
from .work_intake_scope import domains_of as _dom

logger = logging.getLogger("agentos.api.routes_work_intake")

#: Typed failure → HTTP status (most specific class first; subclasses inherit the status).
_STATUS: tuple[tuple[type[wi.WorkIntakeError], int], ...] = (
    (wi.WorkIntakeNotFound, 404), (wi.WorkIntakeValidationError, 422),
    (wi.WorkIntakeTooLarge, 413), (wi.WorkIntakeConflict, 409),
    (wi.WorkIntakeStorageUnavailable, 502), (wi.WorkIntakeRedactionFailed, 503),
    (wi.WorkIntakeRateLimited, 429),
)
#: ``POST /duplicate-check`` budget per person (spec §API; the checks inside /ask and
#: /submit are never limited — a gate must not block on a quota).
DUP_CHECK_LIMIT, DUP_CHECK_WINDOW_S = 30, 3600


def _feature_gate() -> None:
    """Kill switch: off ⇒ the whole surface does not exist (404)."""
    if not work_intake_enabled():
        raise HTTPException(404, {"error": "WORK_INTAKE_DISABLED",
                                  "detail": "Chức năng Đăng ký Oshin số đang tắt"})


router = APIRouter(prefix="/work-intake", tags=["work-intake"],
                   dependencies=[Depends(_feature_gate)])


def _get_store():
    """The ONE process store the app owns."""
    from .app import get_store
    return get_store()


@contextmanager
def _errors() -> Iterator[None]:
    """Typed work-intake failure → its HTTP status + stable code (+ its detail mapping)."""
    try:
        yield
    except wi.WorkIntakeError as exc:
        status = next((s for cls, s in _STATUS if isinstance(exc, cls)), 422)
        extra = dict(exc.detail) if isinstance(exc.detail, Mapping) else {}
        raise HTTPException(status, {**extra, "error": exc.code, "detail": str(exc)}) from exc


# ── who is asking ──────────────────────────────────────────────────────────────

def _allowed(p: Principal, permission: str) -> bool:
    from .authz_evaluator import authorize
    return authorize(p, permission).allow


def viewer_of(p: Principal) -> wi_store.Viewer:
    """The caller as the store's ``Viewer`` (RBAC matrix + the domains it leads, D44)."""
    manage = _allowed(p, "work_intake.manage")
    return wi_store.Viewer(sub=p.username, tenant_id=p.tenant_id, manage=manage,
                           view_all=_allowed(p, "work_intake.view_all"), service=p.is_service,
                           lead_domains=_dom(p, skill_type="lead") if manage else frozenset())


def _human(p: Principal, permission: str) -> None:
    """A service principal is refused on every work-intake route (AD-5 pattern)."""
    if p.is_service:
        raise permission_denied(permission)


def require_submit(p: Principal = Depends(current_principal)) -> wi_store.Viewer:
    """A person with ``work_intake.submit`` (the owner doors check ownership)."""
    _human(p, "work_intake.submit")
    if not _allowed(p, "work_intake.submit"):
        raise permission_denied("work_intake.submit")
    return viewer_of(p)


def require_reader(p: Principal = Depends(current_principal)) -> wi_store.Viewer:
    """Anyone the read rule may admit: ``submit`` (owner, teacher, PIC) or the team."""
    _human(p, "work_intake.submit")
    viewer = viewer_of(p)
    if not (viewer.manage or viewer.view_all or _allowed(p, "work_intake.submit")):
        raise permission_denied("work_intake.submit")
    return viewer


def require_manage(p: Principal = Depends(current_principal)) -> wi_store.Viewer:
    """The team's write doors: a HUMAN with ``work_intake.manage``."""
    _human(p, "work_intake.manage")
    viewer = viewer_of(p)
    if not viewer.manage:
        raise permission_denied("work_intake.manage")
    return viewer


def require_manage_reader(p: Principal = Depends(current_principal)) -> wi_store.Viewer:
    """The manage screen: a HUMAN with ``work_intake.manage`` or ``work_intake.view_all``."""
    _human(p, "work_intake.manage")
    viewer = viewer_of(p)
    if not (viewer.manage or viewer.view_all):
        raise permission_denied("work_intake.manage")
    return viewer


def _page(result: tuple[list[dict], str | None, bool]) -> dict:
    items, next_cursor, has_more = result
    return {"items": items, "next_cursor": next_cursor, "has_more": has_more}


# ── bodies (contract schemas, additionalProperties: false) ─────────────────────

class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class WorkIntakeCreateBody(_Body):
    title: str
    workplace_mode: str
    workplace_chain: str | None = None


class WorkIntakeStoryPutBody(_Body):
    story: dict[str, Any]
    title: str | None = None
    workplace_mode: str | None = None
    workplace_chain: str | None = None
    expected_revision: int


class WorkIntakeRevisionBody(_Body):
    expected_revision: int


class WorkIntakeAnswersPutBody(_Body):
    answers: list[dict[str, Any]]
    missing_file_notes: dict[str, Any] | None = None
    expected_revision: int


class WorkIntakeSixClearPutBody(_Body):
    overrides: dict[str, str | None]
    expected_revision: int


class WorkIntakeDuplicateAckBody(_Body):
    check_id: str
    choice: str
    target_ref: str | None = None
    note: str | None = None


class WorkIntakeWithdrawBody(_Body):
    reason: str | None = None


class EmptyBody(_Body):
    """``POST /duplicate-check`` takes ``{}``."""


# ── read ───────────────────────────────────────────────────────────────────────
@router.get("/settings")
def get_work_intake_settings(_v: wi_store.Viewer = Depends(require_submit)) -> dict:
    """Contract ``WorkIntakeSettings`` — the ONE place the Portal reads caps, vocabularies,
    the 6 RÕ field table, the duplicate thresholds and the transition table (modes: tenant's)."""
    from . import config_run_limits as lim
    from .config_tunables import get_work_intake_dup_tau_strong, get_work_intake_dup_tau_warn

    return {"enabled": True, "teach_bridge_enabled": work_intake_teach_bridge_enabled(),
            "limits": {"max_file_bytes": lim.get_work_intake_max_file_bytes(),
                       "max_ticket_bytes": lim.get_work_intake_max_ticket_bytes(),
                       "max_files": lim.get_work_intake_max_files(),
                       "max_files_per_step": lim.get_work_intake_max_files_per_step()},
            "retention_days": lim.get_work_intake_attachment_retention_days(),
            "allowed_types": wi.allowed_types(),
            **wi_listing.workplace_settings(_get_store(), _v.tenant_id),
            "where_vocab": list(wi_story_schema.WHERE),
            "lanes": list(wi.LANES), "approve_lanes": list(wi.APPROVE_LANES),
            "six_ro_fields": wi_six_ro.field_specs(),
            "duplicate": {"tau_warn": get_work_intake_dup_tau_warn(),
                          "tau_strong": get_work_intake_dup_tau_strong()},
            "transitions": {k: list(v) for k, v in wi.TRANSITIONS.items()}}


@router.post("", status_code=201)
def create_work_intake(body: WorkIntakeCreateBody,
                       viewer: wi_store.Viewer = Depends(require_submit),
                       p: Principal = Depends(current_principal)) -> dict:
    """Start a draft (no code yet) → ``WorkIntake``. No tenant ⇒ ``403 NO_TENANT``."""
    tenant_of(p)
    with _errors():
        return wi_store.create(_get_store(), viewer, submitter_domains=_dom(p), **body.model_dump())


@router.get("/mine")
def list_my_work_intakes(
    status: str | None = Query(None),
    cursor: str | None = Query(None, description="Opaque cursor from next_cursor."),
    limit: int = Query(wi_listing.DEFAULT_LIMIT, ge=1, le=wi_listing.MAX_LIMIT),
    viewer: wi_store.Viewer = Depends(require_submit),
    p: Principal = Depends(current_principal),
) -> dict:
    """The caller's own tickets (drafts included), most recently updated first."""
    tenant_id = tenant_of(p)
    with _errors():
        return _page(wi_listing.list_mine(_get_store(), tenant_id, viewer.sub, status=status,
                                          cursor=cursor, limit=limit))


@router.get("/{intake_id}")
def get_work_intake(intake_id: str, viewer: wi_store.Viewer = Depends(require_reader)) -> dict:
    """One ticket (``WorkIntakeDetail``); outside the read rule ⇒ 404."""
    with _errors():
        return wi_store.detail(_get_store(), intake_id, viewer)


# ── owner: story, files, questions, Phiếu 6 RÕ ─────────────────────────────────

@router.put("/{intake_id}/story")
def put_work_intake_story(intake_id: str, body: WorkIntakeStoryPutBody,
                          viewer: wi_store.Viewer = Depends(require_submit)) -> dict:
    """Draft autosave (D4) → ``WorkIntake`` with the new ``revision``."""
    with _errors():
        return wi_store.save_story(_get_store(), viewer, intake_id, **body.model_dump())


@router.post("/{intake_id}/attachments", status_code=201)
async def upload_work_intake_attachments(
    intake_id: str,
    role: str = Form(...),
    step_key: str | None = Form(default=None),
    source_link: str | None = Form(default=None),
    files: list[UploadFile] | None = File(default=None),
    viewer: wi_store.Viewer = Depends(require_submit),
) -> dict:
    """Sample files of one step → ``{attachments, revision}`` (D34). The multipart parts
    are bounded by the same caps the store enforces (413 before anything is stored)."""
    from . import config_run_limits as lim

    with _errors():
        incoming = await wi.AREA.read_parts(
            files, read=read_bounded, max_files=lim.get_work_intake_max_files(),
            max_total=lim.get_work_intake_max_ticket_bytes(),
            max_file=lim.get_work_intake_max_file_bytes())
        return await asyncio.to_thread(
            wi_files.add_attachments, _get_store(), viewer, intake_id, incoming,
            role=role, step_key=step_key, source_link=source_link)


@router.get("/{intake_id}/attachments/{attachment_id}")
def download_work_intake_attachment(intake_id: str, attachment_id: str,
                                    viewer: wi_store.Viewer = Depends(require_reader)
                                    ) -> Response:
    """307 to a presigned URL (300 s) that downloads; when presigning is unavailable,
    stream with ``nosniff`` + ``attachment``."""
    with _errors():
        row = wi_store.attachment_row(_get_store(), intake_id, attachment_id, viewer)
        try:
            return RedirectResponse(wi.AREA.presigned_url(row), status_code=307)
        except wi.WorkIntakeError:
            raise
        except Exception as exc:  # noqa: BLE001 — presign is local; fall back to a stream
            logger.warning("work-intake attachment presign failed, streaming: %s", exc)
        body = wi.AREA.read_object(row)
    return Response(content=body, media_type=row["content_type"], headers={
        "Content-Disposition": content_disposition(row["file_name"]),
        "X-Content-Type-Options": "nosniff"})


@router.delete("/{intake_id}/attachments/{attachment_id}")
def delete_work_intake_attachment(intake_id: str, attachment_id: str,
                                  viewer: wi_store.Viewer = Depends(require_submit)) -> dict:
    """The file row becomes ``removed`` → ``{revision}`` (D34)."""
    with _errors():
        return wi_files.remove_attachment(_get_store(), viewer, intake_id, attachment_id)


@router.post("/{intake_id}/ask")
def ask_work_intake(intake_id: str, body: WorkIntakeRevisionBody,
                    viewer: wi_store.Viewer = Depends(require_submit)) -> dict:
    """"Gửi cho Oshin số" → ``{intake, askback, duplicate_check}`` (AD-22)."""
    with _errors():
        return wi_life.ask(_get_store(), viewer, intake_id,
                           expected_revision=body.expected_revision)


@router.put("/{intake_id}/answers")
def put_work_intake_answers(intake_id: str, body: WorkIntakeAnswersPutBody,
                            viewer: wi_store.Viewer = Depends(require_submit)) -> dict:
    """The answers (+ missing-file notes, D6) → ``WorkIntake``."""
    with _errors():
        return wi_store.save_answers(_get_store(), viewer, intake_id, answers=body.answers,
                                     expected_revision=body.expected_revision,
                                     missing_file_notes=body.missing_file_notes)


@router.put("/{intake_id}/six-clear")
def put_work_intake_six_clear(intake_id: str, body: WorkIntakeSixClearPutBody,
                              viewer: wi_store.Viewer = Depends(require_submit)) -> dict:
    """Hand edits of Phiếu 6 RÕ → ``{six_ro, revision}`` (D5)."""
    with _errors():
        return wi_store.save_six_clear(_get_store(), viewer, intake_id,
                                       overrides=body.overrides,
                                       expected_revision=body.expected_revision)


# ── owner: duplicate card, submit, withdraw ────────────────────────────────────

@router.post("/{intake_id}/duplicate-check")
def check_work_intake_duplicates(intake_id: str, _body: EmptyBody | None = None,
                                 viewer: wi_store.Viewer = Depends(require_submit),
                                 p: Principal = Depends(current_principal)) -> dict:
    """On-demand re-check → ``DuplicateCheck``; 30 per person per hour ⇒ 429."""
    tenant_id = tenant_of(p)
    with _errors():
        if not check_tenant_limit(tenant_id, f"work_intake_dup:{viewer.sub}",
                                  DUP_CHECK_LIMIT, DUP_CHECK_WINDOW_S):
            raise wi.WorkIntakeRateLimited(
                f"đã kiểm trùng {DUP_CHECK_LIMIT} lần trong một giờ — thử lại sau")
        return wi_life.duplicate_check(_get_store(), viewer, intake_id)


@router.post("/{intake_id}/duplicate-ack")
def ack_work_intake_duplicates(intake_id: str, body: WorkIntakeDuplicateAckBody,
                               viewer: wi_store.Viewer = Depends(require_submit)) -> dict:
    """The duplicate card answer (AD-29) → ``WorkIntake``."""
    with _errors():
        return wi_life.duplicate_ack(_get_store(), viewer, intake_id, check_id=body.check_id,
                                     choice=body.choice, target_ref=body.target_ref,
                                     note=body.note)


@router.post("/{intake_id}/submit")
def submit_work_intake(intake_id: str, body: WorkIntakeRevisionBody,
                       viewer: wi_store.Viewer = Depends(require_submit)) -> dict:
    """"Tôi xác nhận phiếu 6 RÕ" → ``WorkIntake`` with its ``OS-xxxx`` code."""
    with _errors():
        return wi_life.submit(_get_store(), viewer, intake_id,
                              expected_revision=body.expected_revision)


@router.post("/{intake_id}/withdraw")
def withdraw_work_intake(intake_id: str, body: WorkIntakeWithdrawBody | None = None,
                         viewer: wi_store.Viewer = Depends(require_submit)) -> dict:
    """The owner withdraws → ``WorkIntake``."""
    with _errors():
        return wi_life.withdraw(_get_store(), viewer, intake_id,
                                reason=body.reason if body else None)


__all__ = [
    "DUP_CHECK_LIMIT", "DUP_CHECK_WINDOW_S", "ask_work_intake", "check_work_intake_duplicates",
    "ack_work_intake_duplicates", "create_work_intake",
    "delete_work_intake_attachment", "download_work_intake_attachment", "get_work_intake",
    "get_work_intake_settings", "list_my_work_intakes", "put_work_intake_answers",
    "put_work_intake_six_clear", "put_work_intake_story", "require_manage",
    "require_manage_reader", "require_reader", "require_submit", "router",
    "submit_work_intake", "upload_work_intake_attachments", "viewer_of",
    "withdraw_work_intake",
]
