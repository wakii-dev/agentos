"""Dạy việc — ``POST /teach/{session_id}/activate`` (spec v3-teach-byot, O-1 · O-7).

Chạy ở tầng route, thật, trên PostgreSQL đã migrate do harness PG-only cấp
(``AGENTOPS_TEST_PG_URL``) — khuôn lấy từ ``test_teams_schedule_mode_e2e.py``, nên
cái được kiểm là HỢP ĐỒNG người dùng thấy, không phải một hàm rời.

Mỗi test dưới đây **đỏ khi gỡ bản sửa**:

* ``worker_id`` thiếu / rỗng ⇒ 422 (gỡ field bắt buộc ⇒ 200 ⇒ đỏ).
* ``worker_id`` lạ hoặc của tenant khác ⇒ 422 và **không** có quy trình nào được
  published (gỡ ``_assert_worker_assignable`` ⇒ quy trình vô chủ ⇒ đỏ).
* thành công ⇒ ``workflows.worker_id`` = nhân viên số đã chọn (gỡ
  ``_bind_workflow_owner`` ⇒ NULL ⇒ đỏ).
* nhân viên số đã lưu trữ ⇒ 422 (gỡ nhánh ``archived`` ⇒ 200 ⇒ đỏ).
* đường ``/teach/{sid}/activate`` cũ vẫn chạy ⇒ chứng minh ``/teach`` là lớp bọc,
  không phải bản sao (gỡ việc gọi lại ``routes_teams_activate.activate`` ⇒ lệch).
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

TENANT = "fptshop"   # chain claim của finance.lead (SEED_USERS)
OWNER = "finance.lead"


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.setenv("LLM_MOCK", "1")
    monkeypatch.setenv("AGENTOS_DEV_AUTH", "1")
    monkeypatch.setenv("TEAMS_UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("SKILL_TYPE_PROPOSALS_PATH", str(tmp_path / "proposals.json"))
    # Không có Temporal host → kích hoạt manual không cần đăng ký lịch.
    monkeypatch.delenv("AGENTOS_TEMPORAL_HOST", raising=False)
    monkeypatch.delenv("AGENTOS_REQUIRE_TEMPORAL", raising=False)


@pytest.fixture
def client():
    from services.api.routes_teams import _reset_rate_limits, _reset_directive_history
    from services.api.teams_session_store import reset_store

    reset_store()
    _reset_rate_limits()
    _reset_directive_history()
    import services.api.app as app_mod
    from services.api import routes_teach
    # Router `/teach` được gắn vào `app.py` qua INTEGRATION REQUEST (file dùng chung —
    # orchestrator áp ở stage 2). Test tự gắn khi chưa có để chạy độc lập, và giữ
    # idempotent để không nhân đôi route sau khi IR đã được áp.
    if not any(getattr(r, "path", "").startswith("/teach") for r in app_mod.app.routes):
        app_mod.app.include_router(routes_teach.router)
    c = TestClient(app_mod.app, raise_server_exceptions=False)
    yield c
    reset_store()
    _reset_rate_limits()
    _reset_directive_history()


@pytest.fixture
def auth_headers(client):
    resp = client.post("/auth/login", json={"username": OWNER, "password": "demo"})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


# ── Seed helpers (y như test_teams_schedule_mode_e2e) ────────────────────────


def _valid_graph() -> dict:
    return {
        "nodes": [{"id": "a", "type": "fetch", "data": {}},
                  {"id": "b", "type": "transform", "data": {}}],
        "edges": [{"source": "a", "target": "b"}],
    }


def _specs_for_graph() -> list[dict]:
    """skill_specs khớp node (a, b) để activate dựng được definition CHẠY ĐƯỢC."""
    import os
    os.environ["LLM_MOCK"] = "1"
    from services.runtime.ai.spec_generator import generate_skill_specs
    analysis = {
        "domain_detected": "finance", "confidence": 0.9,
        "data_sources": [{"name": "src", "type": "file", "description": "x"}],
        "business_rules": [{"id": "BR-01", "condition": "x", "action": "y", "priority": 1}],
        "summary": "x",
        "detailed_operations": [{"kind": "merge", "params_sketch": {
            "mode": "concat", "expected_parts": 2, "dedupe_key": ["id"],
            "dedupe_strategy": "keep_first"}}],
    }
    specs = []
    for sid in ("a", "b"):
        proposal = {"skills": [{"id": sid, "name": f"Skill {sid}", "skill_type": "transform"}]}
        specs.append(generate_skill_specs(analysis, proposal, mock=True)["data"]["skill_specs"][0])
    return specs


def _seed_session(tenant: str = TENANT) -> str:
    from services.api._teams_session import get_store
    store = get_store()
    sid = store.create_session(tenant, owner=OWNER, name="Dạy thử")
    store.update(sid, current_graph=_valid_graph(), analysis={},
                 skill_specs=_specs_for_graph())
    return sid


def _seed_worker(tenant: str = TENANT, *, display_name: str = "An Đối Soát",
                 archived: bool = False) -> str:
    """Một nhân viên số THẬT trong bảng ``workers`` (visibility=tenant ⇒ mọi người
    trong tenant đó nhìn thấy, nên test không phụ thuộc owner_sub)."""
    from services.api.app import get_store
    from services.runtime.workers import roster_store
    store = get_store()
    worker_id = roster_store.create_worker(
        store, tenant_id=tenant, owner_sub=OWNER, display_name=display_name,
        visibility="tenant",
    )
    if archived:
        roster_store.archive_worker(store, worker_id)
    return worker_id


def _workflow_row(workflow_id: str) -> dict:
    from services.api.app import _store
    with _store._conn() as c:
        row = _store._fetchone(
            c, "SELECT id, tenant_id, worker_id, status FROM workflows WHERE id=%s",
            (workflow_id,))
    assert row is not None, f"không tìm thấy quy trình {workflow_id}"
    return dict(_store._row(row))


def _published_count() -> int:
    from services.api.app import _store
    with _store._conn() as c:
        row = _store._fetchone(
            c, "SELECT COUNT(*) AS n FROM workflows WHERE status='published'", ())
    return int(dict(_store._row(row))["n"])


# ── worker_id là BẮT BUỘC ────────────────────────────────────────────────────


class TestOwnerIsMandatory:
    def test_missing_worker_id_is_422_and_publishes_nothing(self, client, auth_headers):
        sid = _seed_session()
        before = _published_count()
        r = client.post(
            f"/teach/{sid}/activate",
            json={"workflow_name": "WF không chủ", "schedule_mode": "manual"},
            headers=auth_headers,
        )
        assert r.status_code == 422, r.text
        assert "worker_id" in r.text
        # Không có quy trình nào được xuất bản ⇒ không để lại bản vô chủ.
        assert _published_count() == before

    def test_blank_worker_id_is_422(self, client, auth_headers):
        sid = _seed_session()
        r = client.post(
            f"/teach/{sid}/activate",
            json={"workflow_name": "WF rỗng chủ", "schedule_mode": "manual",
                  "worker_id": "   "},
            headers=auth_headers,
        )
        assert r.status_code == 422, r.text

    def test_unknown_worker_id_is_422_and_publishes_nothing(self, client, auth_headers):
        sid = _seed_session()
        before = _published_count()
        r = client.post(
            f"/teach/{sid}/activate",
            json={"workflow_name": "WF chủ lạ", "schedule_mode": "manual",
                  "worker_id": "wkr_khong_ton_tai"},
            headers=auth_headers,
        )
        assert r.status_code == 422, r.text
        assert _published_count() == before

    def test_cross_tenant_worker_is_422(self, client, auth_headers):
        """Nhân viên số của tenant khác = không nhìn thấy ⇒ không gán được."""
        sid = _seed_session()
        other = _seed_worker(tenant="long_chau", display_name="An Tenant Khác")
        before = _published_count()
        r = client.post(
            f"/teach/{sid}/activate",
            json={"workflow_name": "WF chủ khác tenant", "schedule_mode": "manual",
                  "worker_id": other},
            headers=auth_headers,
        )
        assert r.status_code == 422, r.text
        assert _published_count() == before

    def test_archived_worker_is_422(self, client, auth_headers):
        sid = _seed_session()
        worker_id = _seed_worker(display_name="An Đã Lưu Trữ", archived=True)
        r = client.post(
            f"/teach/{sid}/activate",
            json={"workflow_name": "WF chủ lưu trữ", "schedule_mode": "manual",
                  "worker_id": worker_id},
            headers=auth_headers,
        )
        assert r.status_code == 422, r.text


# ── Thành công: quy trình có chủ ─────────────────────────────────────────────


class TestActivateBindsOwner:
    def test_activate_writes_workflows_worker_id(self, client, auth_headers):
        sid = _seed_session()
        worker_id = _seed_worker()
        r = client.post(
            f"/teach/{sid}/activate",
            json={"workflow_name": "WF có chủ", "schedule_mode": "manual",
                  "worker_id": worker_id},
            headers=auth_headers,
        )
        assert r.status_code == 200, r.text
        data = r.json()["data"]
        assert data["worker_id"] == worker_id
        wf_id = data["workflow_id"]

        row = _workflow_row(wf_id)
        assert row["worker_id"] == worker_id, "quy trình phải có nhân viên số chủ"
        assert row["status"] == "published"
        assert row["tenant_id"] == TENANT

        # Payload kích hoạt giữ nguyên hợp đồng của /teach/.../activate.
        assert data["schedule_mode"] == "manual"
        g = client.get(f"/workflows/{wf_id}", headers=auth_headers)
        assert g.status_code == 200, g.text
        assert g.json()["is_scheduled"] is False

    def test_auto_schedule_still_validated_by_the_reused_gate(self, client, auth_headers):
        """/teach KHÔNG bỏ gate nào của /teach: auto thiếu lịch vẫn 422."""
        sid = _seed_session()
        worker_id = _seed_worker(display_name="An Lịch")
        r = client.post(
            f"/teach/{sid}/activate",
            json={"workflow_name": "WF auto thiếu lịch", "schedule_mode": "auto",
                  "worker_id": worker_id},
            headers=auth_headers,
        )
        assert r.status_code == 422, r.text
        assert "schedule" in r.text

    def test_auto_schedule_activates_with_owner(self, client, auth_headers):
        sid = _seed_session()
        worker_id = _seed_worker(display_name="An Hằng Ngày")
        r = client.post(
            f"/teach/{sid}/activate",
            json={"workflow_name": "WF auto có chủ", "schedule_mode": "auto",
                  "schedule": "hằng ngày lúc 8h", "worker_id": worker_id},
            headers=auth_headers,
        )
        assert r.status_code == 200, r.text
        data = r.json()["data"]
        assert data["cron"] == "0 8 * * *"
        assert _workflow_row(data["workflow_id"])["worker_id"] == worker_id

    def test_no_session_is_404_not_a_silent_success(self, client, auth_headers):
        worker_id = _seed_worker(display_name="An Không Phiên")
        r = client.post(
            "/teach/sess_khong_ton_tai/activate",
            json={"workflow_name": "WF không phiên", "schedule_mode": "manual",
                  "worker_id": worker_id},
            headers=auth_headers,
        )
        assert r.status_code in (403, 404), r.text


# ── O-7: /teams không còn là bề mặt API ──────────────────────────────────────


class TestTeamsSurfaceIsGone:
    """O-7 (``docs/specs/v3-stage3-unblock.html`` T-12): chưa go-live nên đường cũ
    bị **đổi thẳng**, không giữ alias (rules §13.1). Ba điều được ghim:

    * đường cũ ``/teams`` trả 404 — không alias âm thầm để FE/BFF kẹt tên cũ;
    * đường mới ``/teach`` tồn tại (không 404) — rename không làm mất route;
    * chỉ còn **MỘT** cửa kích hoạt, và nó là ``routes_teach`` (cửa bắt buộc có
      chủ). Gỡ việc bỏ decorator ở ``routes_teams_activate.activate`` ⇒ hai route
      cùng path ⇒ test này đỏ.
    """

    def test_old_teams_path_is_404(self, client, auth_headers):
        r = client.get("/teams", headers=auth_headers)
        assert r.status_code == 404, r.text

    def test_new_teach_path_exists(self, client, auth_headers):
        r = client.get("/teach", headers=auth_headers)
        assert r.status_code != 404, r.text

    def test_no_route_is_registered_under_teams(self):
        import services.api.app as app_mod

        leftovers = sorted(
            getattr(r, "path", "") for r in app_mod.app.routes
            if getattr(r, "path", "").startswith(("/teams", "/v2/setup/teams",
                                                  "/setup/teams"))
        )
        assert leftovers == [], leftovers

    def test_activate_has_exactly_one_door_and_it_requires_an_owner(self):
        import services.api.app as app_mod

        doors = [r for r in app_mod.app.routes
                 if getattr(r, "path", "") == "/teach/{session_id}/activate"]
        assert len(doors) == 1, [getattr(d, "endpoint", None) for d in doors]
        endpoint = doors[0].endpoint
        assert endpoint.__module__ == "services.api.routes_teach", endpoint.__module__
        # Cửa duy nhất đó bắt buộc worker_id (chủ sở hữu) ở tầng schema.
        from services.api.routes_teach import TeachActivateBody

        assert TeachActivateBody.model_fields["worker_id"].is_required()
