"""TD-0168 — directive approve/undo write the graph through ``mutate_draft``.

They used raw ``store.update(current_graph=…, trial_status={})`` plus a second raw
write for the proposal's ``config_draft``: no row lock, no ``draft_version`` bump,
config sync from the pre-lock session. Same harness as ``test_routes_teams``.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

TENANT = "fptshop"
OWNER = "finance.lead"


def _node(node_id: str, config: dict) -> dict:
    return {"id": node_id, "type": "transform", "position": {"x": 0, "y": 0},
            "data": {"label": node_id, "stepType": "transform", "title": node_id,
                     "config": config}}


@pytest.fixture(autouse=True)
def _env_setup(monkeypatch, tmp_path):
    monkeypatch.setenv("LLM_MOCK", "1")
    monkeypatch.setenv("AGENTOS_DEV_AUTH", "1")
    monkeypatch.setenv("TEAMS_UPLOAD_DIR", str(tmp_path / "uploads"))


@pytest.fixture
def client():
    from services.api.routes_teams import _reset_directive_history, _reset_rate_limits
    from services.api.teams_session_store import reset_store
    reset_store()
    _reset_rate_limits()
    _reset_directive_history()
    import services.api.app as app_mod
    yield TestClient(app_mod.app, raise_server_exceptions=False)
    reset_store()
    _reset_rate_limits()
    _reset_directive_history()


@pytest.fixture
def headers(client) -> dict:
    resp = client.post("/auth/login", json={"username": OWNER, "password": "demo"})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_approve_then_undo_each_commit_one_versioned_mutation(client, headers):
    from services.api._teams_session import get_directive_history, get_store

    store = get_store()
    sid = store.create_session(TENANT, owner=OWNER, name="Đội chỉ thị")
    before = {"nodes": [_node("sk_a", {"mode": "daily"})], "edges": [], "parallel_groups": []}
    after = {"nodes": [_node("sk_a", {"mode": "weekly"})], "edges": [], "parallel_groups": []}
    store.update(sid, current_graph=before, phase="orchestrate", team_proposal={
        "skills": [{"id": "sk_a", "name": "A", "config_draft": {"mode": "daily"}}]})
    v0 = int(store.get(sid).get("draft_version") or 0)
    get_directive_history().record(
        session_id=sid, directive_id="dir_cfg", before_graph=before, after_graph=after,
        operations=[{"type": "update_config", "skill_id": "sk_a"}], interpretation="weekly")

    resp = client.post(f"/teach/{sid}/directive/approve", json={"directive_id": "dir_cfg"},
                       headers=headers)
    assert resp.status_code == 200, resp.text
    sess = store.get(sid)
    assert sess["current_graph"] == after
    assert sess["team_proposal"]["skills"][0]["config_draft"] == {"mode": "weekly"}
    assert int(sess.get("draft_version") or 0) == v0 + 1

    resp = client.post(f"/teach/{sid}/directive/undo", json={}, headers=headers)
    assert resp.status_code == 200, resp.text
    sess = store.get(sid)
    assert sess["current_graph"] == before
    assert int(sess.get("draft_version") or 0) == v0 + 2


def test_sync_config_drafts_is_a_pure_projection():
    from services.api._teams_directive_commit import sync_config_drafts

    proposal = {"skills": [{"id": "a", "config_draft": {"x": 1}}]}
    graph = {"nodes": [_node("a", {"x": 2})]}
    out = sync_config_drafts(proposal, graph)
    assert out["skills"][0]["config_draft"] == {"x": 2}
    assert proposal["skills"][0]["config_draft"] == {"x": 1}
    assert sync_config_drafts(out, graph) is None
    assert sync_config_drafts({}, graph) is None
