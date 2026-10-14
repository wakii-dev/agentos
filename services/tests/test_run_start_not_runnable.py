"""R-2 (AC-2.2): POST /runs refuses a stepless (bare-graph) workflow.

A workflow that was activated BEFORE the activate fail-loud gate existed (e.g.
``wf_4f9264a796e8``) is persisted as a bare graph (nodes/edges, NO ``steps``).
Running it used to either raise a raw pydantic ValidationError (in-process dev
path) or — for a definition that parsed with an empty steps list — report a
SILENT fake success. ``start_run`` now rejects such a workflow up-front with
422 NOT_RUNNABLE for BOTH the Temporal and the in-process path, so the user
gets an actionable error instead of an empty "successful" run.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from pytest import MonkeyPatch


def _bare_graph_definition(wf_id: str) -> dict:
    """A previously-activated bare graph: nodes/edges, NO executable steps."""
    return {
        "id": wf_id,
        "name": "Legacy bare-graph workflow",
        "nodes": [{"id": "a", "type": "fetch", "data": {"label": "A"}},
                  {"id": "b", "type": "transform", "data": {"label": "B"}}],
        "edges": [{"source": "a", "target": "b"}],
    }


def _runnable_definition(wf_id: str) -> dict:
    """A real runnable WorkflowDefinition — a non-empty steps list."""
    return {
        "id": wf_id,
        "name": "Runnable workflow",
        "version": "1.0.0",
        "steps": [{"id": "a", "type": "noop", "title": "A"}],
        "nodes": [{"id": "a", "type": "fetch", "data": {"label": "A"}}],
        "edges": [],
    }


def _seed_workflow(store, wf_id: str, definition: dict, *, tenant_id: str) -> None:
    ts = store._now()
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO workflows (id, name, description, version, domain, owner_role, "
            "definition_json, status, created_by, created_at, updated_at, published_at, tenant_id) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (wf_id, definition.get("name", "WF"), "", "1.0.0", "", "finance.tax_lead",
             store._json(definition), "active", "finance.lead", ts, ts, ts, tenant_id),
        )


@pytest.fixture
def app_client(pg_store):
    """Fresh app on a real cloned-cluster PostgreSQL DB with dev-auth enabled."""
    with MonkeyPatch.context() as mp:
        mp.setenv("AGENTOPS_DB_URL", pg_store.dsn)
        mp.setenv("AGENTOPS_DEV_AUTH", "1")
        # No Temporal host → the in-process dev path; require_temporal off → dev fallback.
        mp.delenv("AGENTOPS_TEMPORAL_HOST", raising=False)
        mp.delenv("AGENTOPS_REQUIRE_TEMPORAL", raising=False)
        import importlib
        import services.api.app as app_mod
        importlib.reload(app_mod)
        app_mod._store = pg_store
        try:
            client = TestClient(app_mod.app, raise_server_exceptions=False)
            yield client, app_mod._store
        finally:
            importlib.reload(app_mod)


def _auth(client: TestClient) -> dict:
    # finance.lead → chain=fptshop, holds finance.tax_lead + finance.operator.
    r = client.post("/auth/login", json={"username": "finance.lead", "password": "demo"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_start_run_on_stepless_workflow_returns_not_runnable_422(app_client):
    client, store = app_client
    headers = _auth(client)
    wf_id = "wf_4f9264a796e8"  # the exact bare-graph workflow the user reported
    _seed_workflow(store, wf_id, _bare_graph_definition(wf_id), tenant_id="fptshop")

    resp = client.post("/runs", json={"workflow_id": wf_id, "inputs": {}}, headers=headers)
    assert resp.status_code == 422, resp.text
    body = resp.json()
    assert body["code"] == "RUN_NOT_RUNNABLE"
    # No fake success: no run id handed back.
    assert "run_id" not in body


def test_start_run_on_runnable_workflow_is_not_blocked(app_client):
    """Guard: the gate must NOT false-block a real, step-carrying definition — it
    proceeds past the NOT_RUNNABLE check (returns a run_id via the in-process path)."""
    client, store = app_client
    headers = _auth(client)
    wf_id = "wf_runnable_ok"
    _seed_workflow(store, wf_id, _runnable_definition(wf_id), tenant_id="fptshop")

    resp = client.post("/runs", json={"workflow_id": wf_id, "inputs": {}}, headers=headers)
    # The runnable workflow is NOT rejected by the NOT_RUNNABLE gate.
    assert resp.status_code != 422, resp.text
    assert resp.status_code == 200, resp.text
    assert "run_id" in resp.json()
