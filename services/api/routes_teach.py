"""Dạy việc — ``/teach/*`` (spec ``docs/specs/v3-teach-byot.html``, O-1 · O-7).

Vì sao có file này: trong mô hình v3 (ADR-0058) **một quy trình phải có một nhân
viên số chủ** (``workflows.worker_id``) — đó là cái mà quyền chạy (O-3), duyệt
theo người được giao (O-4) và danh sách quy trình đọc. Cửa kích hoạt cũ (đường
``activate`` dưới tiền tố ``teams`` trước đây) **không** nhận ``worker_id``, nên
mọi quy trình mới sinh ra vô chủ và O-3/O-4 không có gì để chặn. T-12 (O-7) đã
**bỏ hẳn** cửa đó — không alias, vì chưa go-live (rules §13.1) — nên nay chỉ còn
**MỘT** cửa kích hoạt, chính là cửa bắt buộc có chủ dưới đây.

Đây **không phải đường thứ hai** (rules §13.1.3): route này *gọi lại* hàm
``routes_teams_activate.activate`` — một hiện thực duy nhất cho mọi cổng gate
(publish gate, contract validator, lịch chạy, audit), nay là một hàm **không còn
route riêng** — rồi gắn chủ cho quy trình vừa tạo trong CÙNG request. Không chép
logic, không bỏ gate nào.

Thứ tự là cố ý: **xác thực nhân viên số TRƯỚC khi kích hoạt**. Nếu kiểm sau, một
``worker_id`` sai sẽ để lại một quy trình đã published nhưng vô chủ — đúng loại
"silent-wrong" mà §0 cấm. Và nếu lệnh gắn chủ lỗi, quy trình bị **đưa về
``draft``** rồi mới raise, để không có bản published vô chủ nào sống sót.

Endpoint:

* ``POST /teach/{session_id}/activate`` — body = ``ActivateBody`` (khuôn kích
  hoạt dùng chung) **cộng ``worker_id`` bắt buộc** → ``{ok, data}`` (y nguyên
  payload kích hoạt, thêm ``worker_id``, ``param_sets`` {bước lặp: mã danh sách},
  ``notify_extras`` số người nhận thêm — B-4, ``_teach_activation_extras``).
"""
from __future__ import annotations

import asyncio
import logging

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field

from ._kb_db import kb_connection
from .auth import Principal, current_principal
from .error_models import ValidationIssue
from .errors import canonical_errors, workflow_problem
from . import _teach_activation_extras as extras
from ._teams_helpers import _get_store as _teams_store
from ._teams_helpers import _get_tenant_id, _record_audit, _require_session
from ._teams_contract import lesson_exam_required
from ._workflow_owner import (
    TEACH_SURFACE,
    assert_worker_assignable,
    bind_workflow_owner,
    require_worker_id,
)
from .routes_notify_recipients import RecipientDomainNotAllowed, RecipientsPermissionDenied
from .routes_teams_activate import ActivateBody, activate as _activate_team

logger = logging.getLogger("agentos.api.routes_teach")

router = APIRouter(prefix="/teach", tags=["teach"])


class TeachActivateBody(ActivateBody):
    """``ActivateBody`` + chủ sở hữu bắt buộc.

    ``min_length=1`` ở tầng schema để một chuỗi rỗng bị 422 TRƯỚC khi chạm DB
    (fail-loud ngay ở biên); khoảng trắng được xử ở route.
    """

    worker_id: str = Field(..., min_length=1, max_length=64)
    # Review UI-5 (spec D-13): the draft version the person activates from. A write from
    # the other door in between ⇒ 409 ``draft_version_stale``, nothing activated. Optional
    # on the wire for older clients (then unchecked, as the PATCH door).
    draft_version: int | None = Field(None, ge=0)


def _get_store():
    from .app import get_store

    return get_store()


def _revert_to_draft(workflow_id: str, tenant_id: str) -> None:
    """Hạ quy trình về ``draft`` khi không gắn được chủ — không để lại bản
    published vô chủ. Best-effort: lỗi ở đây được log, lỗi gốc vẫn được raise."""
    store = _get_store()
    try:
        with store._conn() as conn:
            store._exec(
                conn,
                "UPDATE workflows SET status='draft', updated_at=NOW() "
                "WHERE id=? AND tenant_id=?",
                (workflow_id, tenant_id),
            )
    except Exception:  # noqa: BLE001 — đã có lỗi gốc để raise; chỉ log thêm
        logger.exception("không hạ được quy trình %s về draft sau khi gắn chủ lỗi",
                         workflow_id)


def _require_exam(session_id: str, sess: dict | None) -> None:
    """teach-compose-v2 R-23 / D-29: a v3 lesson activates only after its final exam passed
    on the current ``ir_digest`` — checked BEFORE anything is created (422 ``EXAM_REQUIRED``)."""
    issue = lesson_exam_required(sess)
    if issue is None:
        return
    raise workflow_problem(
        "WORKFLOW_CONTRACT_INVALID",
        detail="Quy trình chưa qua bài thi cuối trên bản hiện tại nên chưa kích hoạt được.",
        detail_en="The workflow has not passed its final exam on the current version.",
        resolution="Chạy bài thi cuối với kết quả mong muốn rồi kích hoạt lại.",
        resolution_en="Run the final exam with the expected result, then activate again.",
        scope="team_creation", phase="activate", phase_label="Kích hoạt",
        phase_label_en="Activate", resource_id=session_id,
        errors=[ValidationIssue(code=issue["code"], detail=issue["message"],
                                pointer="/process_ir/loop/exam")],
        extensions={"reason": "exam_required", "ir_digest": issue["ir_digest"],
                    "exam_ir_digest": issue["exam_ir_digest"]},
    )


async def _bind_owner_and_extras(session_id: str, workflow_id: str, worker_id: str,
                                 tenant_id: str, form_draft: dict, p: Principal) -> dict:
    """Gắn chủ + lưu danh sách/người nhận thêm cho quy trình vừa tạo — dùng chung cho
    nhánh đã phát hành và nhánh giữ ở ``tested`` (#1585). Lỗi ⇒ quy trình về ``draft``,
    phiên về chưa kích hoạt (không để lại quy trình vô chủ / thiếu danh sách)."""
    try:
        bind_workflow_owner(workflow_id, worker_id, tenant_id)
    except Exception:
        logger.exception("gắn chủ %s cho quy trình %s thất bại", worker_id, workflow_id)
        _revert_to_draft(workflow_id, tenant_id)
        raise workflow_problem(
            "DEPENDENCY_UNAVAILABLE",
            detail="Không gắn được người phụ trách cho quy trình nên chưa kích hoạt.",
            detail_en="The workflow owner could not be assigned, so it was not activated.",
            resolution="Thử kích hoạt lại sau ít phút.",
            resolution_en="Try activating again in a few minutes.",
            scope="team_creation", phase="activate",
            phase_label="Kích hoạt", phase_label_en="Activate",
            step_name="Bước 5", step_name_en="Step 5",
            step_task="Thiết lập và kích hoạt quy trình.",
            step_task_en="Configure and activate the workflow.", resource_id=session_id,
        ) from None
    # B-4: danh sách của từng bước lặp + người nhận thêm — lỗi ⇒ hạ quy trình về draft,
    # phiên về chưa kích hoạt, 422 nêu tên phần sai (không có bản published thiếu danh sách).
    try:
        return await asyncio.to_thread(
            extras.persist_activation_extras, _get_store(), workflow_id=workflow_id,
            tenant_id=tenant_id, form_draft=form_draft, p=p)
    except extras.ActivationExtrasInvalid as exc:
        _revert_to_draft(workflow_id, tenant_id)
        _teams_store().update(session_id, activation=None, activation_pending=None,
                              status="draft")
        raise extras.extras_problem(exc, session_id) from None


@router.post("/{session_id}/activate")
@canonical_errors("VALIDATION_ERROR", "WORKFLOW_CONTRACT_INVALID",
                  "DEPENDENCY_UNAVAILABLE", "INVALID_SCHEDULE", "PERMISSION_DENIED",
                  "RESOURCE_CONFLICT")
async def activate_taught_workflow(
    session_id: str, body: TeachActivateBody,
    p: Principal = Depends(current_principal),
) -> dict:
    """Kích hoạt quy trình vừa dạy, **bắt buộc** có nhân viên số chủ (ADR-0058)."""
    # Hai nửa của động từ dùng chung (``_workflow_owner``), gọi ở hai thời điểm:
    # xác thực TRƯỚC khi kích hoạt, gắn chủ SAU khi đã có ``workflow_id``.
    worker_id = require_worker_id(body.worker_id, session_id, surface=TEACH_SURFACE)
    assert_worker_assignable(worker_id, p, session_id, surface=TEACH_SURFACE)
    tenant_id = _get_tenant_id(p)

    # B-4 (INV-1): những gì người dùng gõ TRƯỚC khi có quy trình nằm ở form_draft của
    # phiên. Quyền thêm người nhận khác được kiểm TRƯỚC khi tạo bất cứ thứ gì.
    sessions = _teams_store()
    form_draft = dict(_require_session(session_id, tenant_id, sessions,
                                       actor=p.username).get("form_draft") or {})
    if body.draft_version is not None and body.draft_version != sessions.draft_version(
            session_id):
        raise HTTPException(409, "draft_version_stale")
    _require_exam(session_id, sessions.get(session_id))
    try:
        extras.precheck_extras_permission(form_draft, p, tenant_id=tenant_id)
    except RecipientDomainNotAllowed as exc:
        raise extras.extras_problem(extras.domain_refused(exc), session_id) from None
    except RecipientsPermissionDenied:
        raise extras.denied_problem(session_id) from None

    # Gọi lại ĐÚNG hiện thực dùng chung ``routes_teams_activate.activate`` (mọi
    # gate + audit + lịch chạy giữ nguyên; nó không còn route riêng sau T-12).
    # ``model_dump`` lọc ``worker_id`` ra vì ActivateBody không có field đó.
    team_body = ActivateBody(**body.model_dump(exclude={"worker_id", "draft_version"}))
    team_body.timezone = extras.activation_timezone(team_body.timezone, form_draft)
    from services.runtime.workflow_versions import PublishRefused

    try:
        result = await _activate_team(session_id, team_body, p)
    except PublishRefused as exc:  # a pre-publish gate (e.g. owner credential, T-6)
        held = exc.workflow_id  # #1585: kept at ``tested`` — resolvable on that row
        if held:
            # Owner + lists exactly as the success branch, so the owner can bind the
            # connection on this workflow and publish it (no dead end, G0 inv. 4).
            await _bind_owner_and_extras(session_id, held, worker_id, tenant_id, form_draft, p)
            sessions.update(session_id, activation_pending={
                "workflow_id": held, "worker_id": worker_id, "reason": exc.reason,
                "schedule_mode": team_body.schedule_mode, "missing": exc.missing})
            _record_audit(tenant_id, session_id, p, "teach_activate_held", "activate",
                          after_state={"workflow_id": held, "reason": exc.reason})
        raise workflow_problem(
            "RESOURCE_CONFLICT",
            detail=(f"Đã lưu quy trình nhưng chưa phát hành: {exc}" if held
                    else f"Chưa kích hoạt được: {exc}"),
            detail_en=f"Activation refused ({exc.reason}).",
            resolution=("Gắn kết nối cho từng bước ở khung “Kết nối hệ thống” rồi bấm "
                        "Phát hành." if held else "Hoàn tất điều kiện nêu trên rồi kích hoạt lại."),
            resolution_en=("Bind a connection for each step, then publish." if held
                           else "Resolve the condition above, then activate again."),
            scope="team_creation", phase="activate", phase_label="Kích hoạt",
            phase_label_en="Activate", resource_id=session_id,
            extensions={"reason": exc.reason, "missing": exc.missing,
                        **({"workflow_id": held} if held else {})}) from exc

    data = dict(result.get("data") or {})
    workflow_id = str(data.get("workflow_id") or "")
    if not workflow_id:
        # Không thể gắn chủ cho một quy trình không có mã ⇒ không im lặng bỏ qua.
        raise workflow_problem(
            "WORKFLOW_CONTRACT_INVALID",
            detail="Kích hoạt không trả về mã quy trình nên không gắn được người phụ trách.",
            detail_en="Activation returned no workflow id, so no owner could be assigned.",
            resolution="Thử kích hoạt lại; nếu vẫn lỗi, báo quản trị hệ thống.",
            resolution_en="Try activating again; if it persists, contact an administrator.",
            scope="team_creation", phase="activate",
            phase_label="Kích hoạt", phase_label_en="Activate",
            step_name="Bước 5", step_name_en="Step 5",
            step_task="Thiết lập và kích hoạt quy trình.",
            step_task_en="Configure and activate the workflow.", resource_id=session_id,
        )

    data.update(await _bind_owner_and_extras(session_id, workflow_id, worker_id, tenant_id,
                                             form_draft, p))
    data["worker_id"] = worker_id
    # Registry R-2: activation published the row through ``set_published``; this is
    # its post-commit half (``workflow:<id>`` + ``status:<id>`` corpus). Never fails
    # the activation (metered + logged instead).
    from services.runtime.workflow_versions import Published, refresh_published_examples

    await asyncio.to_thread(
        refresh_published_examples,
        Published(workflow_id=workflow_id, tenant_id=tenant_id, version_id=None),
        kb_connection)
    _record_audit(tenant_id, session_id, p, "teach_activate", "activate",
                  after_state={"workflow_id": workflow_id, "worker_id": worker_id})
    logger.info("quy trình %s (phiên %s) được gắn cho nhân viên số %s bởi %s",
                workflow_id, session_id, worker_id, p.username)
    return {"ok": True, "data": data}


# teach-compose-v2 D-29: the v3 lesson doors (``/teach/{id}/lesson…``) live in their own module
# and are mounted here, under this router's ``/teach`` prefix — app.py stays at its LOC budget.
from .routes_teach_lesson import router as _lesson_router  # noqa: E402

router.include_router(_lesson_router)
