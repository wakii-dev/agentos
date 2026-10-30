"""Biểu mẫu dự phòng cũng phải có chủ — ``POST /v2/setup/teach/{sid}/activate``.

Vì sao có file này: T-12 (O-7, ``docs/specs/v3-stage3-unblock.html``) bỏ cửa kích
hoạt không-chủ ``POST /teams/{sid}/activate``, nhưng facade Portal-v2 vẫn gọi
THẲNG hiện thực dùng chung ``routes_teams_activate.activate`` — hàm không bao giờ
ghi ``workflows.worker_id``. Biểu mẫu dự phòng của trình dạy việc
(``WizardFlow`` → ``api.activate``) đi đúng đường đó, nên một người dùng thật vẫn
xuất bản được quy trình **vô chủ**: O-3 (quyền chạy) và O-4 (duyệt theo người được
giao) khi ấy không có gì để đọc, và cổng ``o7c`` của
lane ``teach_byot`` (đã xoá cùng kind, GitLab #1588; ``published`` ∧ ``worker_id IS NULL``)
sẽ đỏ. Phát hiện ở ``docs/_handoff/v3-stage3-unblock-T-12-clients-done.md`` §4a.

Mỗi test dưới đây **đỏ khi gỡ bản sửa**:

* thiếu / rỗng ``worker_id`` ⇒ 422 và **không** xuất bản gì (gỡ
  ``TeachActivateBody`` khỏi chữ ký facade ⇒ 200 ⇒ đỏ);
* ``worker_id`` của tenant khác ⇒ 422, không xuất bản (gỡ việc đi qua cửa dạy
  việc ⇒ ``assert_worker_assignable`` không chạy ⇒ đỏ);
* thành công ⇒ ``workflows.worker_id`` đúng **và** vẫn còn presentation snapshot
  của v2 (gỡ ``save_snapshot`` ⇒ đỏ — đây là phần riêng của facade, không được
  mất khi gộp cửa);
* gọi lại (replay) ⇒ không xuất bản quy trình thứ hai, chủ mới vẫn được gắn (gỡ
  nhánh ``assign_workflow_owner`` ⇒ ``worker_id`` đứng im ⇒ đỏ);
* và hợp đồng tổng: MỌI route công khai đi tới hiện thực activate dùng chung đều
  bắt buộc ``worker_id`` + thực sự xác thực nó (thêm cửa thứ ba không-chủ ⇒ đỏ).

Fixture (``_env``/``client``/``auth_headers``) và cách seed phiên lấy từ
``test_routes_teach`` — cùng khuôn, nên hai cửa không thể lệch nhau về "thế nào là
một phiên kích hoạt được"; nhân viên số seed qua helper dùng chung
``_workflow_owner_support.activate_owner`` (đi qua chính writer roster mà
``assert_worker_assignable`` đọc lại).
"""
from __future__ import annotations

import ast
import inspect
from pathlib import Path

from pydantic import BaseModel

from services.tests._workflow_owner_support import activate_owner
from services.tests.test_routes_teach import (  # noqa: F401 - fixtures used by name
    OWNER,
    TENANT,
    _env,
    _published_count,
    _seed_session,
    _workflow_row,
    auth_headers,
    client,
)

V2_ACTIVATE = "/v2/setup/teach/{session_id}/activate"


def _seed_v2_session(tenant: str = TENANT) -> str:
    """Phiên dạy việc + ``v2_setup`` đã dựng xong.

    Facade đòi một bản dựng đã review (``setup_presentation`` → 422 nếu chưa), nên
    một phiên chỉ có ``current_graph`` là chưa đủ để chạm tới cổng chủ sở hữu.
    Shape lấy từ ``test_workflow_presentation`` (cùng nguồn sự thật
    ``workflow_presentation.from_setup``)."""
    from services.api._teams_session import get_store

    session_id = _seed_session(tenant)
    get_store().update(session_id, v2_setup={
        "output_config": {"filename": "doi-soat.xlsx"},
        "built": {
            "columns": [{"output_col": "chenh_lech",
                         "sources": [{"file": "sao-ke.xlsx", "col": "so_tien"}]}],
            "intake": {"transforms": [{"op": "reconcile", "description": "Đối chiếu tổng tiền"}]},
        },
    })
    return session_id


def _activate(client, headers, session_id: str, **body):
    """Gọi facade bằng ĐÚNG thân request của biểu mẫu dự phòng.

    Khuôn lấy từ ``WizardFlow.activate`` (``api.activate`` → ``ActivateRequest``:
    ``worker_id`` · ``workflow_name`` · ``schedule`` · ``schedule_mode``), nên test này
    là một lần trace thật xuyên biên FE ↔ core (rules §8.5), không phải một shape tự
    nghĩ ra cho dễ xanh."""
    payload = {"workflow_name": "WF dự phòng", "schedule": "", "schedule_mode": "manual", **body}
    return client.post(f"/v2/setup/teach/{session_id}/activate", json=payload, headers=headers)


class TestV2FallbackFormNeedsAnOwner:
    def test_missing_worker_id_is_422_and_publishes_nothing(self, client, auth_headers):
        session_id = _seed_v2_session()
        before = _published_count()
        response = _activate(client, auth_headers, session_id)
        assert response.status_code == 422, response.text
        assert "worker_id" in response.text
        assert _published_count() == before

    def test_blank_worker_id_is_422(self, client, auth_headers):
        """Khoảng trắng dài 3 ký tự qua được ``min_length=1`` ⇒ phải bị chặn ở route."""
        session_id = _seed_v2_session()
        before = _published_count()
        response = _activate(client, auth_headers, session_id, worker_id="   ")
        assert response.status_code == 422, response.text
        assert _published_count() == before

    def test_unknown_worker_id_is_422_and_publishes_nothing(self, client, auth_headers):
        session_id = _seed_v2_session()
        before = _published_count()
        response = _activate(client, auth_headers, session_id, worker_id="wk_khong_ton_tai")
        assert response.status_code == 422, response.text
        assert _published_count() == before

    def test_cross_tenant_worker_is_422_and_publishes_nothing(self, client, auth_headers):
        session_id = _seed_v2_session()
        other = activate_owner(tenant_id="long_chau", owner_sub="builder.longchau")
        before = _published_count()
        response = _activate(client, auth_headers, session_id, worker_id=other)
        assert response.status_code == 422, response.text
        assert _published_count() == before


class TestV2FallbackFormBindsOwnerAndKeepsItsSnapshot:
    def test_activate_writes_worker_id_and_keeps_the_presentation_snapshot(
        self, client, auth_headers,
    ):
        from services.api._v2_workflow_presentation import stored_presentation

        session_id = _seed_v2_session()
        worker_id = activate_owner(tenant_id=TENANT, owner_sub=OWNER)
        response = _activate(client, auth_headers, session_id, worker_id=worker_id)

        assert response.status_code == 200, response.text
        data = response.json()["data"]
        assert data["worker_id"] == worker_id
        row = _workflow_row(data["workflow_id"])
        assert row["worker_id"] == worker_id, "quy trình phải có nhân viên số chủ"
        assert row["status"] == "published"

        snapshot = stored_presentation(data["workflow_id"], TENANT)
        assert snapshot is not None, "facade phải còn lưu presentation snapshot của v2"
        assert "Đối chiếu dữ liệu: Đối chiếu tổng tiền" in snapshot["steps"]

    def test_replay_rebinds_the_owner_without_publishing_a_second_workflow(
        self, client, auth_headers,
    ):
        session_id = _seed_v2_session()
        first = activate_owner(tenant_id=TENANT, owner_sub=OWNER)
        before = _published_count()
        created = _activate(client, auth_headers, session_id, worker_id=first)
        assert created.status_code == 200, created.text
        workflow_id = created.json()["data"]["workflow_id"]
        assert _published_count() == before + 1

        second = activate_owner(tenant_id=TENANT, owner_sub=OWNER)
        again = _activate(client, auth_headers, session_id, worker_id=second)
        assert again.status_code == 200, again.text
        assert again.json()["data"]["workflow_id"] == workflow_id
        # Không sinh quy trình thứ hai, và chủ mới được ghi thật (không bị nuốt).
        assert _published_count() == before + 1
        assert _workflow_row(workflow_id)["worker_id"] == second

    def test_replay_still_refuses_a_worker_from_another_tenant(self, client, auth_headers):
        session_id = _seed_v2_session()
        mine = activate_owner(tenant_id=TENANT, owner_sub=OWNER)
        created = _activate(client, auth_headers, session_id, worker_id=mine)
        assert created.status_code == 200, created.text
        workflow_id = created.json()["data"]["workflow_id"]

        other = activate_owner(tenant_id="long_chau", owner_sub="builder.longchau")
        again = _activate(client, auth_headers, session_id, worker_id=other)
        assert again.status_code == 422, again.text
        assert _workflow_row(workflow_id)["worker_id"] == mine


# ── Hợp đồng: MỌI cửa công khai tới activate đều bắt buộc chủ ────────────────

#: Hiện thực activate dùng chung + cửa duy nhất bọc nó. Một route gọi tới một
#: trong hai cái này là một "cửa kích hoạt" công khai.
SHARED_ACTIVATE = {
    ("services.api.routes_teams_activate", "activate"),
    ("services.api.routes_teach", "activate_taught_workflow"),
}
#: Hàm chứng minh ``worker_id`` thực sự được xác thực (không chỉ khai trong schema).
OWNER_VERBS = {"require_worker_id", "assign_workflow_owner", "activate_taught_workflow"}
API_DIR = Path(__file__).resolve().parents[1] / "api"


def _module_of(node: ast.ImportFrom) -> str:
    """``from .routes_teach import x`` trong ``services/api`` → ``services.api.routes_teach``."""
    return f"services.api.{node.module}" if node.level and node.module else (node.module or "")


def _calls_in(func: ast.AST) -> set[str]:
    """Tên được GỌI trong thân hàm — cả ``f()`` lẫn ``module.f()``."""
    called: set[str] = set()
    for node in ast.walk(func):
        if not isinstance(node, ast.Call):
            continue
        if isinstance(node.func, ast.Name):
            called.add(node.func.id)
        elif isinstance(node.func, ast.Attribute):
            called.add(node.func.attr)
    return called


def _is_route(decorator: ast.AST) -> bool:
    """``@router.post(...)`` / ``put`` / ``patch`` — tức một route CÔNG KHAI."""
    target = decorator.func if isinstance(decorator, ast.Call) else decorator
    return (isinstance(target, ast.Attribute)
            and isinstance(target.value, ast.Name) and target.value.id == "router"
            and target.attr in {"post", "put", "patch"})


def _public_activate_doors() -> dict[tuple[str, str], set[str]]:
    """Quét ``services/api/*.py``: {(module, tên hàm) → các tên nó gọi}.

    Dùng AST thay vì danh sách tay: một cửa thứ ba thêm vào sau này cũng bị test
    này soi, không cần ai nhớ cập nhật."""
    doors: dict[tuple[str, str], set[str]] = {}
    for path in sorted(API_DIR.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        module = f"services.api.{path.stem}"
        aliases = {
            alias.asname or alias.name
            for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)
            for alias in node.names if (_module_of(node), alias.name) in SHARED_ACTIVATE
        }
        # Tên gọi qua module (``routes_teams_activate.activate(...)``) cũng tính.
        aliases |= {name for _mod, name in SHARED_ACTIVATE}
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if not any(_is_route(d) for d in node.decorator_list):
                continue
            calls = _calls_in(node)
            if calls & aliases:
                doors[(module, node.name)] = calls
    return doors


def _body_fields(endpoint) -> dict[str, bool]:
    """{tên field: bắt buộc?} của model thân request mà route nhận.

    ``eval_str=True`` là bắt buộc: các module route dùng ``from __future__ import
    annotations`` nên annotation là CHUỖI; đọc thẳng sẽ ra rỗng và test xanh rỗng."""
    signature = inspect.signature(endpoint, eval_str=True)
    for param in signature.parameters.values():
        annotation = param.annotation
        if isinstance(annotation, type) and issubclass(annotation, BaseModel):
            return {name: field.is_required()
                    for name, field in annotation.model_fields.items()}
    return {}


class TestEveryPublicActivateDoorRequiresAnOwner:
    def test_the_scan_still_sees_both_known_doors(self):
        """Neo cho chính bộ quét: quét hỏng ⇒ test dưới xanh rỗng ⇒ vô nghĩa."""
        doors = set(_public_activate_doors())
        assert ("services.api.routes_teach", "activate_taught_workflow") in doors, doors
        assert ("services.api.routes_v2_setup_build", "v2_activate") in doors, doors

    def test_each_door_is_registered_and_demands_a_validated_worker_id(self):
        import services.api.app as app_mod

        doors = _public_activate_doors()
        for (module, name), calls in sorted(doors.items()):
            route = next(
                (r for r in app_mod.app.routes
                 if getattr(getattr(r, "endpoint", None), "__module__", None) == module
                 and getattr(r.endpoint, "__name__", None) == name),
                None,
            )
            assert route is not None, f"{module}.{name} không có route đăng ký"
            fields = _body_fields(route.endpoint)
            assert fields.get("worker_id") is True, (
                f"{route.path} ({module}.{name}) phải BẮT BUỘC worker_id, có: {fields}")
            # Khai trong schema là chưa đủ: khoảng trắng / nhân viên số tenant khác
            # chỉ bị chặn khi route thật sự gọi động từ xác thực dùng chung.
            assert calls & OWNER_VERBS, (
                f"{route.path} ({module}.{name}) phải đi qua một trong {sorted(OWNER_VERBS)}")
