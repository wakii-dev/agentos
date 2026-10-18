"""Dạy việc — ``/teach/*`` (spec ``docs/specs/v3-teach-byot.html``, O-1 · O-7).

Vì sao có file này: trong mô hình v3 (ADR-0058) **một quy trình phải có một nhân
viên số chủ** (``workflows.worker_id``) — đó là cái mà quyền chạy (O-3), duyệt
theo người được giao (O-4) và danh sách quy trình đọc. Đường kích hoạt cũ
``POST /teams/{sid}/activate`` (``routes_teams_activate.py``) **không** nhận
``worker_id``, nên mọi quy trình mới sinh ra vô chủ và O-3/O-4 không có gì để
chặn. O-7 cũng bỏ tên ``teams`` ở bề mặt người dùng.

Đây **không phải đường thứ hai** (rules §13.1.3): route này *gọi lại* hàm
``routes_teams_activate.activate`` — một hiện thực duy nhất cho mọi cổng gate
(publish gate, contract validator, lịch chạy, audit) — rồi gắn chủ cho quy trình
vừa tạo trong CÙNG request. Không chép logic, không bỏ gate nào.

Thứ tự là cố ý: **xác thực nhân viên số TRƯỚC khi kích hoạt**. Nếu kiểm sau, một
``worker_id`` sai sẽ để lại một quy trình đã published nhưng vô chủ — đúng loại
"silent-wrong" mà §0 cấm. Và nếu lệnh gắn chủ lỗi, quy trình bị **đưa về
``draft``** rồi mới raise, để không có bản published vô chủ nào sống sót.

Endpoint:

* ``POST /teach/{session_id}/activate`` — body = body của ``/teams/.../activate``
  **cộng ``worker_id`` bắt buộc** → ``{ok, data}`` (y nguyên payload kích hoạt,
  thêm ``worker_id``).
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from .auth import Principal, current_principal, tenant_of
from .error_models import ValidationIssue
from .errors import canonical_errors, workflow_problem
from ._teams_helpers import _get_tenant_id, _record_audit
from .routes_teams_activate import ActivateBody, activate as _activate_team

logger = logging.getLogger("agentos.api.routes_teach")

router = APIRouter(prefix="/teach", tags=["teach"])


class TeachActivateBody(ActivateBody):
    """``ActivateBody`` + chủ sở hữu bắt buộc.

    ``min_length=1`` ở tầng schema để một chuỗi rỗng bị 422 TRƯỚC khi chạm DB
    (fail-loud ngay ở biên); khoảng trắng được xử ở route.
    """

    worker_id: str = Field(..., min_length=1, max_length=64)


def _get_store():
    from .app import get_store

    return get_store()


def _invalid_worker(session_id: str, detail: str, detail_en: str, resolution: str,
                    resolution_en: str):
    """422 cùng khuôn lỗi của ``/teams/.../activate`` (``workflow_problem``) để FE
    render inline bằng đúng presenter đang dùng — không sinh shape lỗi thứ hai."""
    return workflow_problem(
        "VALIDATION_ERROR", detail=detail, detail_en=detail_en,
        resolution=resolution, resolution_en=resolution_en,
        scope="team_creation", phase="activate",
        phase_label="Kích hoạt", phase_label_en="Activate",
        step_name="Bước 5", step_name_en="Step 5",
        step_task="Thiết lập và kích hoạt quy trình.",
        step_task_en="Configure and activate the workflow.",
        resource_id=session_id, field="worker_id",
        errors=[ValidationIssue(
            code="REQUIRED_FIELD", detail=detail, pointer="/worker_id",
            location={"scope": "team_creation", "phase": "activate",
                      "resource_id": session_id, "field": "worker_id"},
        )],
    )


def _assert_worker_assignable(worker_id: str, p: Principal, session_id: str) -> None:
    """Nhân viên số phải TỒN TẠI, người gọi phải THẤY được nó, và nó chưa bị lưu trữ.

    Đọc qua ``roster_store.get_worker`` + phạm vi tenant của ``ho_access`` — đúng
    cổng mà ``GET /workers/{id}`` dùng (``routes_workers._read_scope``) — nên quyền
    nhìn ở hai bề mặt không thể lệch nhau: một ``worker_id`` mò được của tenant
    khác trả ``None`` ở đây y như nó 404 ở ``/workers/{id}``.
    """
    from ..runtime.workers import ho_access, roster_store

    store = _get_store()
    tenants = ho_access.allowed_read_tenants(store, tenant_of(p))
    row = roster_store.get_worker(
        store, worker_id, tenants=tenants, viewer_sub=p.username, is_admin=p.is_admin,
    )
    if row is None:
        raise _invalid_worker(
            session_id,
            "Không tìm thấy nhân viên số được chọn.",
            "The selected digital worker was not found.",
            "Chọn một nhân viên số trong danh sách rồi kích hoạt lại.",
            "Pick a digital worker from the list, then activate again.",
        )
    if str(row.get("status") or "") == "archived":
        raise _invalid_worker(
            session_id,
            "Nhân viên số này đã được lưu trữ, không nhận thêm việc.",
            "This digital worker is archived and cannot take new work.",
            "Chọn một nhân viên số đang làm việc.",
            "Pick an active digital worker.",
        )


def _bind_workflow_owner(workflow_id: str, worker_id: str, tenant_id: str) -> None:
    """Gắn chủ cho quy trình vừa kích hoạt (``workflows.worker_id``).

    ``tenant_id`` nằm trong WHERE để một ``workflow_id`` của tenant khác không bao
    giờ bị ghi. ``rowcount == 0`` ⇒ raise: thà fail loud còn hơn trả 200 cho một
    quy trình vẫn vô chủ (nhánh gọi sẽ hạ nó về ``draft``).
    """
    store = _get_store()
    with store._conn() as conn:
        cur = store._exec(
            conn,
            "UPDATE workflows SET worker_id=?, updated_at=NOW() "
            "WHERE id=? AND tenant_id=?",
            (worker_id, workflow_id, tenant_id),
        )
        if cur.rowcount != 1:
            raise RuntimeError(
                f"workflow {workflow_id} không nhận được chủ (rowcount={cur.rowcount})"
            )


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


@router.post("/{session_id}/activate")
@canonical_errors("VALIDATION_ERROR", "WORKFLOW_CONTRACT_INVALID",
                  "DEPENDENCY_UNAVAILABLE", "INVALID_SCHEDULE", "PERMISSION_DENIED")
async def activate_taught_workflow(
    session_id: str, body: TeachActivateBody,
    p: Principal = Depends(current_principal),
) -> dict:
    """Kích hoạt quy trình vừa dạy, **bắt buộc** có nhân viên số chủ (ADR-0058)."""
    worker_id = body.worker_id.strip()
    if not worker_id:
        raise _invalid_worker(
            session_id,
            "Hãy chọn nhân viên số phụ trách quy trình này.",
            "Select the digital worker that owns this workflow.",
            "Chọn một nhân viên số rồi kích hoạt lại.",
            "Pick a digital worker, then activate again.",
        )
    _assert_worker_assignable(worker_id, p, session_id)

    # Gọi lại ĐÚNG hàm của /teams/.../activate (mọi gate + audit + lịch chạy giữ
    # nguyên). ``model_dump`` lọc ``worker_id`` ra vì ActivateBody không có field đó.
    team_body = ActivateBody(**body.model_dump(exclude={"worker_id"}))
    result = await _activate_team(session_id, team_body, p)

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

    tenant_id = _get_tenant_id(p)
    try:
        _bind_workflow_owner(workflow_id, worker_id, tenant_id)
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

    data["worker_id"] = worker_id
    _record_audit(tenant_id, session_id, p, "teach_activate", "activate",
                  after_state={"workflow_id": workflow_id, "worker_id": worker_id})
    logger.info("quy trình %s (phiên %s) được gắn cho nhân viên số %s bởi %s",
                workflow_id, session_id, worker_id, p.username)
    return {"ok": True, "data": data}
