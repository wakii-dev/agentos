"""GitLab #2941: an archived workflow is not a gap of its digital worker's connections.

``GET /mcp/credentials/workers/{id}`` (the "Kết nối hệ thống" panel: the per-entity ready badge
and the listed workflows) skipped nothing: a workflow archived in a tenant kept showing red
"Thiếu kết nối" usages and kept the entity badge red. Real PostgreSQL clone, the real routes.
"""
from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from services.api import app as app_mod
from services.api import routes_sessions
from services.tests import _mcp_credentials_support as sup

OWNER = "finance.lead"  # fptshop
ARCHIVED_WF = "wf_cred_archived"


def _hdr() -> dict:
    from services.api.auth import make_dev_token
    return {"Authorization": f"Bearer {make_dev_token(OWNER)}"}


@pytest.fixture
def env(monkeypatch, pg_store, pg_conn):
    from services.tests.conftest import TestSessionVault

    sup.seed(pg_conn)
    with pg_conn.cursor() as cur:
        cur.execute("UPDATE workers SET owner_sub = %s WHERE worker_id = %s", (OWNER, sup.WORKER))
        cur.execute("UPDATE workflows SET owner_sub = %s WHERE id = %s", (OWNER, sup.WORKFLOW))
        # The same missing connections, in a workflow the tenant has archived.
        cur.execute(
            "INSERT INTO workflows (id, tenant_id, name, worker_id, owner_sub, status, "
            " definition_json) VALUES (%s, %s, 'Đã lưu trữ', %s, %s, 'archived', %s::jsonb)",
            (ARCHIVED_WF, sup.TENANT, sup.WORKER, OWNER, json.dumps(sup.DEFINITION)))
    pg_conn.commit()
    monkeypatch.setattr(app_mod, "_store", pg_store)
    monkeypatch.setattr(routes_sessions, "_vault_instance", TestSessionVault())
    return TestClient(app_mod.app, raise_server_exceptions=False)


def _worker(client) -> dict:
    resp = client.get(f"/mcp/credentials/workers/{sup.WORKER}", headers=_hdr())
    assert resp.status_code == 200, resp.text
    return resp.json()


def _register(client) -> str:
    resp = client.post("/mcp/credentials", headers=_hdr(), json={
        "server_key": sup.SERVER, "secret": sup.PAT, "label": "Tracker cá nhân",
        "expires_at": sup.future(30).isoformat(),
        "consent_text_version": "mcp-owner-consent-v1"})
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def test_archived_workflow_is_not_listed_as_missing_connections(env):
    body = _worker(env)
    assert [f["workflow_id"] for f in body["workflows"]] == [sup.WORKFLOW]
    assert body["ready"] is False  # the live workflow still lacks its connections


def test_entity_is_ready_once_its_live_workflows_are_bound(env):
    cred = _register(env)
    for usage in ("s_search_a", "s_search_b"):  # the live workflow only; not the archived one
        bound = env.put(f"/mcp/credentials/workflows/{sup.WORKFLOW}/usages/{usage}",
                        headers=_hdr(), json={"server_key": sup.SERVER, "credential_id": cred})
        assert bound.status_code == 200, bound.text
    body = _worker(env)
    assert body["ready"] is True  # the archived workflow's unbound usages no longer count
    assert [f["workflow_id"] for f in body["workflows"]] == [sup.WORKFLOW]


def test_workflow_archived_later_leaves_the_panel(env, pg_conn):
    with pg_conn.cursor() as cur:
        cur.execute("UPDATE workflows SET status = 'archived' WHERE id = %s", (sup.WORKFLOW,))
    pg_conn.commit()
    body = _worker(env)
    assert body["workflows"] == [] and body["ready"] is True
