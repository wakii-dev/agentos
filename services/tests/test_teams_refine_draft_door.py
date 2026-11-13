"""TD-0570 — ``POST /teach/{sid}/refine`` writes the analysis through ``mutate_draft``.

A raw ``store.update(analysis=…)`` skipped the draft write door: no
``draft_version`` bump, no trial invalidation, no stale-write guard. Same harness as
``test_routes_teams_chat`` (LLM_MOCK, dev auth, real app).
"""
from __future__ import annotations

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

TENANT = "fptshop"
OWNER = "finance.lead"


@pytest.fixture(autouse=True)
def _env_setup(monkeypatch, tmp_path):
    monkeypatch.setenv("LLM_MOCK", "1")
    monkeypatch.setenv("AGENTOS_DEV_AUTH", "1")
    monkeypatch.setenv("TEAMS_UPLOAD_DIR", str(tmp_path / "uploads"))


@pytest.fixture
def client():
    from services.api.routes_teams import _reset_rate_limits
    from services.api.teams_chat_store import reset_store as reset_chat_store
    from services.api.teams_session_store import reset_store as reset_session_store

    reset_session_store()
    reset_chat_store()
    _reset_rate_limits()
    import services.api.app as app_mod
    yield TestClient(app_mod.app, raise_server_exceptions=False)
    reset_session_store()
    reset_chat_store()
    _reset_rate_limits()


@pytest.fixture
def session_id() -> str:
    from services.api.teams_session_store import get_teams_session_store
    store = get_teams_session_store()
    sid = store.create_session(TENANT, owner=OWNER, name="Đội thử refine")
    store.update(sid, analysis={"summary": "Đối soát ví điện tử"}, phase="recruit")
    return sid


def _headers(client) -> dict:
    resp = client.post("/auth/login", json={"username": OWNER, "password": "demo"})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_refine_goes_through_the_draft_write_door(client, session_id):
    from services.api.teams_session_store import get_teams_session_store
    before = get_teams_session_store().get(session_id)
    resp = client.post(f"/teach/{session_id}/refine",
                       json={"message": "Thêm nguồn dữ liệu từ báo cáo BI"},
                       headers=_headers(client))
    assert resp.status_code == 200, resp.text
    after = get_teams_session_store().get(session_id)
    assert after["analysis"] == resp.json()["data"]["analysis"]
    assert int(after.get("draft_version") or 0) == int(before.get("draft_version") or 0) + 1


def test_a_stale_refine_is_refused_and_writes_nothing(session_id):
    from services.api._teams_refine_commit import commit_refined_analysis
    from services.api.teams_session_store import get_teams_session_store
    store = get_teams_session_store()
    store.update(session_id, draft_version=3)
    stale = dict(store.get(session_id), draft_version=2)
    with pytest.raises(HTTPException) as exc:
        commit_refined_analysis(store, session_id, TENANT, stale, {"summary": "mới"})
    assert exc.value.status_code == 409
    assert store.get(session_id)["analysis"] == {"summary": "Đối soát ví điện tử"}
