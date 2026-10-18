"""Một động từ gán nhân viên số phụ trách quy trình — ``workflows.worker_id``.

Vì sao có file này (spec ``docs/specs/v3-stage3-unblock.html`` O-3): cổng O-7 bắt
mọi quy trình **published phải có chủ**
(``runtime/migrations/workflow_owner_backfill.missing_owner_reason`` → 422 ở
``POST /workflows/{id}/publish``), nhưng động từ gán chủ chỉ tồn tại *bên trong*
``POST /teach/{session_id}/activate``. Hệ quả: ai tạo quy trình bằng
``POST /workflows`` rồi publish thì gặp 422 **không có đường ra** — một cổng đã
đóng mà không có chìa, đúng loại bế tắc mà §0 gọi là degrade-to-UNresolvable.

Đây là chìa đó, và là **chủ duy nhất của luật** (rules §13.1.3): hai bề mặt
(``POST /teach/{sid}/activate`` và ``PUT /workflows/{id}``) gọi CÙNG các hàm dưới
đây, nên không có đường ghi ``workflows.worker_id`` thứ hai để hai bề mặt lệch
nhau về "ai được gán cho ai". Trước lát này, SQL ``UPDATE workflows SET
worker_id`` chỉ có một chỗ (``routes_teach``); sau lát này nó vẫn chỉ có một chỗ —
chỗ này.

Tách làm ba việc vì ``/teach`` cần chúng ở **hai thời điểm** khác nhau (xác thực
nhân viên số TRƯỚC khi kích hoạt — nếu kiểm sau, một ``worker_id`` sai sẽ để lại
một quy trình đã published nhưng vô chủ — rồi gắn chủ SAU khi đã có
``workflow_id``), trong khi ``/workflows`` làm cả hai trong một nhịp:

* :func:`require_worker_id` — chuẩn hoá (strip) + 422 nếu rỗng;
* :func:`assert_worker_assignable` — tồn tại · người gọi thấy được · chưa lưu trữ;
* :func:`bind_workflow_owner` — ghi, fail-loud nếu không trúng đúng một dòng;
* :func:`assign_workflow_owner` — cả ba, cho bề mặt làm một nhịp.

Khuôn lỗi: mọi lời từ chối đều là ``workflow_problem`` (RFC 9457) y như
``/teach/*/activate``, để FE render bằng đúng một presenter. Phần "trang trí"
theo bề mặt (``scope`` · ``phase`` · nhãn bước) nằm trong :class:`OwnerSurface`,
vì một lỗi gán chủ ở trình dạy việc là "Bước 5 · Kích hoạt" còn ở ``/workflows``
thì không có bước nào cả — nội dung lỗi giống nhau, chỗ đứng khác nhau.
"""
from __future__ import annotations

from dataclasses import dataclass

from .auth import Principal, tenant_of
from .error_models import ValidationIssue
from .errors import AppException, workflow_problem

#: Tên field trên thân request VÀ con trỏ JSON của nó — một hằng để FE không phải
#: đoán giữa ``worker_id`` và ``/worker_id``.
WORKER_FIELD = "worker_id"


@dataclass(frozen=True)
class OwnerSurface:
    """Chỗ đứng của lỗi gán chủ trên bề mặt gọi (``ErrorLocation``/``ErrorContext``).

    Không phải cấu hình: hai instance dưới đây là *toàn bộ* các bề mặt có động từ
    này. Thêm bề mặt thứ ba ⇒ thêm một hằng ở đây, không phải truyền chuỗi rời ở
    chỗ gọi (đó là cách hai bề mặt bắt đầu nói khác nhau về cùng một lỗi).
    """

    scope: str
    phase: str | None = None
    phase_label: str | None = None
    phase_label_en: str | None = None
    step_name: str | None = None
    step_name_en: str | None = None
    step_task: str | None = None
    step_task_en: str | None = None


#: Trình dạy việc — lỗi hiện inline ở Bước 5 của wizard.
TEACH_SURFACE = OwnerSurface(
    scope="team_creation", phase="activate",
    phase_label="Kích hoạt", phase_label_en="Activate",
    step_name="Bước 5", step_name_en="Step 5",
    step_task="Thiết lập và kích hoạt quy trình.",
    step_task_en="Configure and activate the workflow.",
)

#: Bề mặt vòng đời ``/workflows`` — không có wizard, nên không có nhãn bước.
WORKFLOW_SURFACE = OwnerSurface(scope="workflow")


def _get_store():
    from .app import get_store

    return get_store()


def invalid_worker(resource_id: str, detail: str, detail_en: str, resolution: str,
                   resolution_en: str, *,
                   surface: OwnerSurface = TEACH_SURFACE) -> AppException:
    """422 cùng khuôn lỗi của ``/teach/.../activate`` (``workflow_problem``) để FE
    render inline bằng đúng presenter đang dùng — không sinh shape lỗi thứ hai."""
    return workflow_problem(
        "VALIDATION_ERROR", detail=detail, detail_en=detail_en,
        resolution=resolution, resolution_en=resolution_en,
        scope=surface.scope, phase=surface.phase,
        phase_label=surface.phase_label, phase_label_en=surface.phase_label_en,
        step_name=surface.step_name, step_name_en=surface.step_name_en,
        step_task=surface.step_task, step_task_en=surface.step_task_en,
        resource_id=resource_id, field=WORKER_FIELD,
        errors=[ValidationIssue(
            code="REQUIRED_FIELD", detail=detail, pointer=f"/{WORKER_FIELD}",
            location={"scope": surface.scope, "phase": surface.phase,
                      "resource_id": resource_id, "field": WORKER_FIELD},
        )],
    )


def require_worker_id(raw: str | None, resource_id: str, *,
                      surface: OwnerSurface = TEACH_SURFACE) -> str:
    """``raw`` đã strip, hoặc 422 nếu rỗng/toàn khoảng trắng.

    Schema ở biên (``min_length=1``) đã chặn chuỗi rỗng TRƯỚC khi chạm DB; hàm này
    đóng phần schema không nói được: ``"   "`` dài 3 ký tự vẫn là "chưa chọn ai".
    """
    worker_id = (raw or "").strip()
    if not worker_id:
        raise invalid_worker(
            resource_id,
            "Hãy chọn nhân viên số phụ trách quy trình này.",
            "Select the digital worker that owns this workflow.",
            "Chọn một nhân viên số rồi kích hoạt lại.",
            "Pick a digital worker, then activate again.",
            surface=surface,
        )
    return worker_id


def assert_worker_assignable(worker_id: str, p: Principal, resource_id: str, *,
                             surface: OwnerSurface = TEACH_SURFACE) -> None:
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
        raise invalid_worker(
            resource_id,
            "Không tìm thấy nhân viên số được chọn.",
            "The selected digital worker was not found.",
            "Chọn một nhân viên số trong danh sách rồi kích hoạt lại.",
            "Pick a digital worker from the list, then activate again.",
            surface=surface,
        )
    if str(row.get("status") or "") == "archived":
        raise invalid_worker(
            resource_id,
            "Nhân viên số này đã được lưu trữ, không nhận thêm việc.",
            "This digital worker is archived and cannot take new work.",
            "Chọn một nhân viên số đang làm việc.",
            "Pick an active digital worker.",
            surface=surface,
        )


def bind_workflow_owner(workflow_id: str, worker_id: str, tenant_id: str) -> None:
    """Gắn chủ cho quy trình (``workflows.worker_id``) — **writer duy nhất**.

    ``tenant_id`` nằm trong WHERE để một ``workflow_id`` của tenant khác không bao
    giờ bị ghi. ``rowcount != 1`` ⇒ raise: thà fail loud còn hơn trả 200 cho một
    quy trình vẫn vô chủ (``/teach`` bắt lỗi này để hạ quy trình về ``draft``).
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


def assign_workflow_owner(workflow_id: str, raw_worker_id: str | None, p: Principal,
                          tenant_id: str, *,
                          surface: OwnerSurface = TEACH_SURFACE) -> str:
    """Chuẩn hoá → xác thực → ghi, trả ``worker_id`` đã gán.

    Cho bề mặt đã có ``workflow_id`` trong tay ngay từ đầu (``PUT /workflows/{id}``),
    và nên gọi **TRƯỚC** mọi lệnh ghi field khác trong cùng request: một
    ``worker_id`` bị từ chối khi ấy không để lại thay đổi nào (422 sạch), thay vì
    đổi xong tên rồi mới bỏ dở ở nửa sau.

    ``/teach`` KHÔNG dùng hàm này vì nó chỉ biết ``workflow_id`` sau khi kích hoạt,
    mà xác thực phải xảy ra TRƯỚC đó.
    """
    worker_id = require_worker_id(raw_worker_id, workflow_id, surface=surface)
    assert_worker_assignable(worker_id, p, workflow_id, surface=surface)
    bind_workflow_owner(workflow_id, worker_id, tenant_id)
    return worker_id


__all__ = [
    "OwnerSurface",
    "TEACH_SURFACE",
    "WORKER_FIELD",
    "WORKFLOW_SURFACE",
    "assert_worker_assignable",
    "assign_workflow_owner",
    "bind_workflow_owner",
    "invalid_worker",
    "require_worker_id",
]
