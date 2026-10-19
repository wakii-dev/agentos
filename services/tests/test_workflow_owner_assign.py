"""O-3 — gán nhân viên số phụ trách qua ``PUT /workflows/{id}`` (T-4).

Lỗ hổng mà lát này bịt: cổng O-7 bắt mọi quy trình **published phải có chủ**
(``workflow_owner_backfill.missing_owner_reason`` → 422 ở
``POST /workflows/{id}/publish``), nhưng động từ gán chủ chỉ tồn tại bên trong
``POST /teach/{sid}/activate``. Ai tạo quy trình bằng ``POST /workflows`` rồi
publish thì gặp một cổng đóng **không có chìa** — bằng chứng là chính
``services/tests/_workflow_owner_support.py``: nó phải ghi thẳng vào DB vì
"the ``/workflows`` lifecycle surface has **no** owner verb".

Chạy ở tầng route, thật, trên PostgreSQL đã migrate (``pg_store``), qua **router
production** ``routes_workflows.router`` — khuôn lấy từ
``test_workflow_lifecycle_api.py`` (cùng ``_PrefixedClient``, cùng dev-auth, cùng
exception handler), nên cái được kiểm là hợp đồng người dùng thấy.

Mỗi test dưới đây **đỏ khi gỡ bản sửa**:

* gán chủ rồi publish ⇒ 200 (gỡ nhánh ``worker_id`` trong ``update_workflow`` ⇒
  422 "chưa có nhân viên số phụ trách" ⇒ đỏ);
* ``worker_id`` của tenant khác ⇒ 422 và quy trình **vẫn vô chủ** (gỡ
  ``assert_worker_assignable`` ⇒ gán được ⇒ đỏ);
* thân request chỉ có ``worker_id`` ⇒ 200 (bỏ ``and body.worker_id is None`` ở cổng
  "không có trường nào để cập nhật" ⇒ 422 ⇒ đỏ);
* chỉ có **một** chỗ ghi ``workflows.worker_id`` trong ``services/api`` (mở đường
  thứ hai ⇒ đỏ — đây là bất biến §13.1.3 mà T-4 tồn tại để giữ).
"""
from __future__ import annotations

import re
from pathlib import Path
from unittest.mock import patch

import pytest
import yaml
from fastapi import FastAPI
from fastapi.testclient import TestClient

TENANT = "fptshop"
OWNER_USER = "finance.lead"          # chain fptshop
OTHER_TENANT = "long_chau"

API_DIR = Path(__file__).resolve().parents[1] / "api"
CONTRACT = Path(__file__).resolve().parents[2] / "contracts/openapi/agentos-core.yaml"

DEFINITION = {
    "inputs": [{"name": "file", "type": "file", "source": "user"}],
    "steps": [{"id": "step_1", "skill_id": "skl_read", "params": {"mode": "csv"}},
              {"id": "step_2", "skill_id": "skl_recon", "params": {"tol": 1}}],
}


@pytest.fixture
def api(pg_store):
    """``(client, headers, store)`` trên app cục bộ mang router ``/workflows`` thật.

    Mount cục bộ vì gắn router là việc của ``app.py`` (file dùng chung, lát này
    không sửa) — nhưng router LÀ bản production, nên path + cổng quyền được kiểm
    đúng là cái đã deploy. ``services.api.app._store`` được patch vì
    ``_workflow_owner._get_store`` đọc qua ``app.get_store()``.
    """
    from services.api import routes_workflows
    from services.api.auth import make_dev_token
    from services.api.error_handlers import app_exception_handler
    from services.api.errors import AppException

    app = FastAPI()
    app.include_router(routes_workflows.router)
    app.add_exception_handler(AppException, app_exception_handler)

    def headers(user: str = OWNER_USER) -> dict:
        return {"Authorization": f"Bearer {make_dev_token(user)}"}

    client = TestClient(app)
    with patch("services.api.app._store", pg_store):
        yield client, headers, pg_store


def make_workflow(api, user: str = OWNER_USER) -> str:
    """Quy trình nháp qua ĐÚNG ``POST /workflows`` — không seed thẳng DB.

    Đây là tiền đề của O-3: quy trình sinh ra **ngoài** đường dạy việc, nên nó vô
    chủ, nên nó là cái mà cổng publish chặn.
    """
    client, headers, _ = api
    resp = client.post("/workflows", json={
        "name": "Đối soát ví", "domain": "finance", "definition": DEFINITION,
    }, headers=headers(user))
    assert resp.status_code == 200, resp.text
    return resp.json()["id"]


def seed_worker(store, *, tenant: str = TENANT, display_name: str,
                archived: bool = False) -> str:
    """Nhân viên số THẬT trong bảng ``workers``.

    ``visibility="tenant"`` ⇒ mọi người trong tenant đó nhìn thấy, nên test không
    phụ thuộc ``owner_sub`` (y như ``test_routes_teach._seed_worker``).
    """
    from services.runtime.workers import roster_store

    worker_id = roster_store.create_worker(
        store, tenant_id=tenant, owner_sub=OWNER_USER, display_name=display_name,
        visibility="tenant",
    )
    if archived:
        roster_store.archive_worker(store, worker_id)
    return worker_id


def owner_of(store, workflow_id: str) -> str | None:
    with store._conn() as c:
        row = store._fetchone(
            c, "SELECT worker_id FROM workflows WHERE id=%s", (workflow_id,))
    assert row is not None, f"không tìm thấy quy trình {workflow_id}"
    return dict(store._row(row))["worker_id"]


def assign(api, wf_id: str, worker_id, user: str = OWNER_USER):
    client, headers, _ = api
    return client.put(f"/workflows/{wf_id}", json={"worker_id": worker_id},
                      headers=headers(user))


# ── Đường ra của cổng O-7 ────────────────────────────────────────────────────


class TestAssignThenPublish:
    """O-3: "tạo bằng POST /workflows rồi publish → gán được chủ qua một động từ
    có thật, không còn 422 không có đường ra"."""

    def test_publish_is_blocked_before_the_owner_is_assigned(self, api):
        """Tiền đề: không có bản sửa nào nới cổng O-7."""
        client, headers, store = api
        wf_id = make_workflow(api)
        assert owner_of(store, wf_id) is None
        resp = client.post(f"/workflows/{wf_id}/publish", headers=headers())
        assert resp.status_code == 422, resp.text
        assert "nhân viên số" in resp.text

    def test_assigning_an_owner_then_publishing_succeeds(self, api):
        client, headers, store = api
        wf_id = make_workflow(api)
        worker_id = seed_worker(store, display_name="An Chủ Giao")

        resp = assign(api, wf_id, worker_id)
        assert resp.status_code == 200, resp.text
        assert owner_of(store, wf_id) == worker_id

        published = client.post(f"/workflows/{wf_id}/publish", headers=headers())
        assert published.status_code == 200, published.text
        # Cổng O-7 đo bằng dữ liệu: published ⇒ worker_id IS NOT NULL.
        assert owner_of(store, wf_id) == worker_id

    def test_a_worker_id_only_body_is_not_no_fields_to_update(self, api):
        """Thân request chỉ có ``worker_id`` là ca dùng CHÍNH, không phải ca rìa.

        Đỏ nếu cổng "không có trường nào để cập nhật" không đếm ``worker_id``.
        """
        client, headers, store = api
        wf_id = make_workflow(api)
        worker_id = seed_worker(store, display_name="An Một Trường")
        resp = assign(api, wf_id, worker_id)
        assert resp.status_code == 200, resp.text
        assert "Không có trường nào để cập nhật" not in resp.text

    def test_an_empty_body_is_still_a_422(self, api):
        """Và cổng đó vẫn còn: thân rỗng vẫn bị từ chối."""
        client, headers, _ = api
        wf_id = make_workflow(api)
        resp = client.put(f"/workflows/{wf_id}", json={}, headers=headers())
        assert resp.status_code == 422, resp.text
        assert "Không có trường nào để cập nhật" in resp.text

    def test_the_owner_can_be_assigned_together_with_a_rename(self, api):
        client, headers, store = api
        wf_id = make_workflow(api)
        worker_id = seed_worker(store, display_name="An Vừa Đổi Tên")
        resp = client.put(f"/workflows/{wf_id}",
                          json={"name": "Đối soát ví — bản 2", "worker_id": worker_id},
                          headers=headers())
        assert resp.status_code == 200, resp.text
        assert owner_of(store, wf_id) == worker_id
        detail = client.get(f"/workflows/{wf_id}", headers=headers())
        assert detail.json()["name"] == "Đối soát ví — bản 2"


# ── Nhân viên số không gán được ⇒ 422, và quy trình VẪN vô chủ ───────────────


class TestOwnerIsValidated:
    """Cùng luật với ``/teach/*/activate`` — một ``worker_id`` không gán được thì
    không để lại trạng thái nửa vời."""

    def test_a_cross_tenant_worker_is_422_and_leaves_the_workflow_unowned(self, api):
        """Nhân viên số của tenant khác = không nhìn thấy ⇒ không gán được.

        Đây là ca mà ``assert_worker_assignable`` tồn tại để chặn: nếu gỡ nó, một
        ``worker_id`` mò được của ``long_chau`` sẽ thành chủ quy trình ``fptshop``.
        """
        client, headers, store = api
        wf_id = make_workflow(api)
        other = seed_worker(store, tenant=OTHER_TENANT, display_name="An Khác Chuỗi")

        resp = assign(api, wf_id, other)
        assert resp.status_code == 422, resp.text
        assert owner_of(store, wf_id) is None, "không được gán chủ xuyên tenant"
        # Và cổng publish vẫn đóng ⇒ không có bản published vô chủ nào sống sót.
        assert client.post(f"/workflows/{wf_id}/publish",
                           headers=headers()).status_code == 422

    def test_an_unknown_worker_is_422(self, api):
        client, headers, store = api
        wf_id = make_workflow(api)
        resp = assign(api, wf_id, "wk_khong_ton_tai")
        assert resp.status_code == 422, resp.text
        assert owner_of(store, wf_id) is None

    def test_an_archived_worker_is_422(self, api):
        client, headers, store = api
        wf_id = make_workflow(api)
        worker_id = seed_worker(store, display_name="An Nghỉ Việc", archived=True)
        resp = assign(api, wf_id, worker_id)
        assert resp.status_code == 422, resp.text
        assert owner_of(store, wf_id) is None

    def test_a_blank_worker_id_is_422(self, api):
        """``""`` bị schema chặn ở biên; ``"   "`` qua schema nên hàm phải chặn."""
        client, headers, store = api
        wf_id = make_workflow(api)
        for blank in ("", "   "):
            resp = assign(api, wf_id, blank)
            assert resp.status_code == 422, f"{blank!r} → {resp.text}"
            assert owner_of(store, wf_id) is None

    def test_the_error_is_the_same_rfc9457_shape_as_teach(self, api):
        """FE render lỗi gán chủ bằng MỘT presenter, nên shape phải khớp:
        ``workflow_problem`` + ``location.field = worker_id``."""
        client, headers, _ = api
        wf_id = make_workflow(api)
        body = assign(api, wf_id, "wk_khong_ton_tai").json()
        assert body["code"] == "VALIDATION_ERROR", body
        assert body["type"].startswith("/problems/"), body
        assert body["location"]["field"] == "worker_id", body
        assert body["location"]["scope"] == "workflow", body

    def test_a_stranger_cannot_assign_an_owner(self, api):
        """Cổng ``load_for_write`` của route vẫn đứng trước động từ gán chủ."""
        client, headers, store = api
        wf_id = make_workflow(api)
        worker_id = seed_worker(store, display_name="An Người Lạ")
        resp = assign(api, wf_id, worker_id, user="finance.auditor")
        assert resp.status_code in (403, 404), resp.text
        assert owner_of(store, wf_id) is None


# ── Bất biến: một chủ của luật, một hợp đồng ─────────────────────────────────


class TestOneOwnerVerb:
    def test_only_one_place_in_services_api_writes_workflows_worker_id(self):
        """§13.1.3 — mở đường ghi thứ hai là đúng cái lỗi T-4 đi dọn.

        Quét nguồn thay vì tin lời: bất kỳ ``UPDATE workflows SET worker_id`` nào
        ngoài ``_workflow_owner.py`` làm test này đỏ.
        """
        pattern = re.compile(r"UPDATE\s+workflows\s+SET\s+worker_id", re.I)
        writers = sorted(
            path.name for path in API_DIR.rglob("*.py")
            if pattern.search(path.read_text(encoding="utf-8"))
        )
        assert writers == ["_workflow_owner.py"], writers

    def test_both_surfaces_call_the_shared_verb(self):
        """``/teach`` và ``/workflows`` dùng CÙNG module, không bản sao."""
        from services.api import routes_teach, routes_workflows
        from services.api import _workflow_owner as shared

        assert routes_teach.bind_workflow_owner is shared.bind_workflow_owner
        assert routes_teach.assert_worker_assignable is shared.assert_worker_assignable
        assert routes_workflows.assign_workflow_owner is shared.assign_workflow_owner

    def test_every_body_field_the_contract_declares_is_read_by_the_handler(self):
        """Bài học P1-3 (device): một field công bố mà handler không đọc — hoặc
        ngược lại — là silent-wrong. Đọc CẢ HAI PHÍA: OpenAPI ↔ model pydantic.
        """
        from services.api.routes_workflows import WorkflowCreateBody, WorkflowUpdateBody

        spec = yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))
        schemas = spec["components"]["schemas"]
        for schema_name, model in (("WorkflowUpdate", WorkflowUpdateBody),
                                   ("WorkflowCreate", WorkflowCreateBody)):
            declared = set(schemas[schema_name].get("properties") or {})
            read = set(model.model_fields)
            assert declared <= read, (
                f"{schema_name} công bố field mà handler không đọc: {declared - read}")

    def test_every_query_param_the_contract_declares_is_read_by_the_handler(self):
        """Nửa còn lại của cổng T-4: query param công bố cho ``/workflows*``.

        So với **bảng route thật** (alias, không phải tên biến Python — ``from``/``to``
        là từ khoá Python nên handler dùng ``Query(alias=...)``), nên một param công
        bố rồi không ai đọc sẽ đỏ ở đây thay vì âm thầm bị bỏ qua lúc chạy.
        """
        from fastapi.routing import APIRoute

        from services.api import routes_workflows

        spec = yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))
        components = spec.get("components", {}).get("parameters", {})

        def deref(param: dict) -> dict:
            ref = param.get("$ref")
            return components[ref.split("/")[-1]] if ref else param

        read: dict[tuple[str, str], set[str]] = {}
        for route in routes_workflows.router.routes:
            if not isinstance(route, APIRoute):
                continue
            for method in route.methods:
                read[(route.path, method)] = {
                    f.alias for f in route.dependant.query_params}

        checked = 0
        for path, item in spec["paths"].items():
            if not path.startswith("/workflows"):
                continue
            shared = [deref(p) for p in item.get("parameters") or []]
            for verb, op in item.items():
                if verb == "parameters" or not isinstance(op, dict):
                    continue
                declared = {p["name"] for p in shared + [deref(p) for p in
                                                         op.get("parameters") or []]
                            if p.get("in") == "query"}
                if not declared:
                    continue
                key = (path, verb.upper())
                assert key in read, f"hợp đồng công bố {key} mà app không đăng ký"
                assert declared <= read[key], (
                    f"{verb.upper()} {path} công bố query param mà handler không "
                    f"đọc: {declared - read[key]}")
                checked += 1
        # Cổng phải THỰC SỰ kiểm cái gì đó — nếu không, nó chỉ là một hàm xanh.
        assert checked >= 1, "không tìm thấy operation /workflows* nào có query param"

    def test_the_update_route_is_the_only_write_verb_on_the_path(self):
        """"Không endpoint mới" (§13.1.6): ``worker_id`` đi trên route sẵn có.

        Ghim luôn method THẬT (``PUT``) — spec §Design O-3 gọi nó là "PATCH", nên
        nếu ai đó thêm một ``PATCH`` song song thì đó là đường thứ hai, và test này
        bắt được.
        """
        from fastapi.routing import APIRoute

        from services.api import routes_workflows

        methods = {m for route in routes_workflows.router.routes
                   if isinstance(route, APIRoute) and route.path == "/workflows/{wf_id}"
                   for m in route.methods}
        assert methods == {"GET", "PUT", "DELETE"}, methods
