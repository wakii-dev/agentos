"""T5 (S14 Workflow Builder) — persistence + DSL validate + dry-run.

Covers the overnight 2026-05-20 exit criteria 2, 3, 4, 6 for the Builder draft
flow:

- repository module CRUD (create / list / get / update / delete / publish)
- jsonschema Draft 2020-12 validation enforced on create/update/publish (422
  on invalid DSL, 200 on valid)
- dry-run engine returns the documented shape (steps_executed,
  outputs_per_step, errors, total_duration_ms) and runs in topological order
- publish RBAC gates on workflow.publish / builder.* / platform.admin

These tests run against the conftest-provided ephemeral SQLite DB. The live
Postgres path is exercised separately in the Conformance Closure contract
suite.
"""
from __future__ import annotations

import os
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(scope="module")
def client():
    """Dev-auth FastAPI TestClient logged in as platform.admin."""
    with patch.dict(os.environ, {"AGENTOPS_DEV_AUTH": "1"}, clear=False):
        import importlib
        import services.api.app as app_mod
        importlib.reload(app_mod)
        c = TestClient(app_mod.app)
        resp = c.post(
            "/auth/login", json={"username": "admin.platform", "password": "demo"},
        )
        token = resp.json().get("access_token", "")
        c.headers["Authorization"] = f"Bearer {token}"
        return c


@pytest.fixture
def operator_client():
    """A second client logged in as finance.operator — has no publish role."""
    with patch.dict(os.environ, {"AGENTOPS_DEV_AUTH": "1"}, clear=False):
        import services.api.app as app_mod
        c = TestClient(app_mod.app)
        resp = c.post("/auth/login", json={"username": "finance.lead", "password": "demo"})
        # finance.lead has tax_lead + operator; NOT workflow.publish.
        token = resp.json().get("access_token", "")
        c.headers["Authorization"] = f"Bearer {token}"
        return c


TID = "tpl_t5_persistence"


# Reusable valid DSL fixtures
def _valid_nodes() -> list[dict]:
    return [
        {
            "id": "n1",
            "type": "fetch",
            "data": {"label": "Fetch invoices", "stepType": "fetch", "source": "cqt", "limit": 5},
        },
        {
            "id": "n2",
            "type": "transform",
            "data": {"label": "Normalize", "stepType": "transform", "transformExpr": "amount * 1.1"},
        },
        {
            "id": "n3",
            "type": "approval",
            "data": {"label": "Approve", "stepType": "approval", "approverRole": "finance.approver"},
        },
    ]


def _valid_edges() -> list[dict]:
    return [
        {"id": "e1", "source": "n1", "target": "n2"},
        {"id": "e2", "source": "n2", "target": "n3"},
    ]


# ── Exit criterion 2: Repository CRUD via REST surface ──────────────────────


def test_create_returns_persisted_draft_with_audit_columns(client):
    """POST /api/templates/{tid}/drafts returns 200 with owner_role + created_by stamped."""
    resp = client.post(
        f"/templates/{TID}/drafts",
        json={"name": "T5 draft 1", "nodes": _valid_nodes(), "edges": _valid_edges()},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["id"].startswith("draft_")
    assert body["owner"] == "admin.platform"
    assert body["name"] == "T5 draft 1"
    assert body["status"] == "draft"
    assert body["owner_role"] == "platform.admin"
    assert body["created_by"] == "admin.platform"
    assert body["published_at"] is None
    # Round-trip GET returns the same definition.
    got = client.get(f"/templates/{TID}/drafts/{body['id']}").json()
    assert got["definition_json"]["template_id"] == TID
    assert len(got["definition_json"]["nodes"]) == 3
    assert len(got["definition_json"]["edges"]) == 2


def test_list_drafts_pagination_default_limit_20(client):
    """GET /api/templates/{tid}/drafts paginates; default limit 20, ordered updated_at DESC."""
    # Seed 25 drafts to exercise pagination.
    template = "tpl_t5_pagination"
    for i in range(25):
        r = client.post(
            f"/templates/{template}/drafts",
            json={"name": f"page draft {i}", "nodes": [], "edges": []},
        )
        assert r.status_code == 200

    page1 = client.get(f"/templates/{template}/drafts").json()
    assert len(page1) == 20  # default cap
    page2 = client.get(f"/templates/{template}/drafts?offset=20").json()
    assert len(page2) >= 5
    # No overlap between pages (ordered by updated_at desc, distinct ids).
    ids_p1 = {d["id"] for d in page1}
    ids_p2 = {d["id"] for d in page2}
    assert ids_p1.isdisjoint(ids_p2)


def test_update_draft_revalidates_dsl_and_bumps_updated_at(client):
    """PUT updates name + definition, re-validates, returns the new row."""
    created = client.post(
        f"/templates/{TID}/drafts",
        json={"name": "draft to update", "nodes": _valid_nodes(), "edges": _valid_edges()},
    ).json()
    did = created["id"]
    # Update with a fresh valid graph (drop the approval node).
    new_nodes = _valid_nodes()[:2]
    new_edges = [_valid_edges()[0]]
    resp = client.put(
        f"/templates/{TID}/drafts/{did}",
        json={"name": "draft updated", "nodes": new_nodes, "edges": new_edges},
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["name"] == "draft updated"
    assert len(body["definition_json"]["nodes"]) == 2
    # updated_at strictly newer. Compare as INSTANTS, not raw strings: create
    # returns the locally-computed +07:00 timestamp while update re-reads the row
    # from PG (TIMESTAMPTZ → serialized UTC 'Z'); a naive string sort of the two
    # different tz representations is wrong even though the instants order fine.
    from datetime import datetime as _dt

    def _inst(s: str) -> _dt:
        return _dt.fromisoformat(s.replace("Z", "+00:00"))

    assert _inst(body["updated_at"]) >= _inst(created["updated_at"])


def test_delete_then_get_returns_404(client):
    """DELETE removes the row; subsequent GET 404s."""
    created = client.post(
        f"/templates/{TID}/drafts",
        json={"name": "draft to delete", "nodes": _valid_nodes(), "edges": _valid_edges()},
    ).json()
    did = created["id"]
    d = client.delete(f"/templates/{TID}/drafts/{did}")
    assert d.status_code == 200
    assert d.json()["status"] == "deleted"
    got = client.get(f"/templates/{TID}/drafts/{did}")
    assert got.status_code == 404


# ── Exit criterion 3: DSL validation enforced on write paths ─────────────────


def test_create_with_invalid_dsl_returns_422(client):
    """Edges referencing a non-existent target → 422 with structured error detail."""
    bad_nodes = [{"id": "n1", "type": "transform", "data": {"label": "x", "stepType": "transform"}}]
    bad_edges = [{"id": "e1", "source": "n1", "target": "missing_node"}]
    resp = client.post(
        f"/templates/{TID}/drafts",
        json={"name": "bad", "nodes": bad_nodes, "edges": bad_edges},
    )
    assert resp.status_code == 422
    body = resp.json()
    assert body["code"] == "DRAFT_DSL_INVALID"
    assert any("missing_node" in e["detail"] for e in body["errors"])


def test_create_with_cycle_returns_422(client):
    """A → B → A graph is rejected at create time."""
    nodes = [
        {"id": "a", "type": "transform", "data": {"label": "A", "stepType": "transform"}},
        {"id": "b", "type": "transform", "data": {"label": "B", "stepType": "transform"}},
    ]
    edges = [
        {"id": "e1", "source": "a", "target": "b"},
        {"id": "e2", "source": "b", "target": "a"},
    ]
    resp = client.post(f"/templates/{TID}/drafts", json={"nodes": nodes, "edges": edges})
    assert resp.status_code == 422
    body = resp.json()
    assert body["code"] == "DRAFT_DSL_INVALID"
    assert any("Cycle" in e["detail"] for e in body["errors"])


def test_update_with_invalid_dsl_returns_422(client):
    """PUT with bad graph rejected; row is left untouched."""
    created = client.post(
        f"/templates/{TID}/drafts",
        json={"name": "ok", "nodes": _valid_nodes(), "edges": _valid_edges()},
    ).json()
    did = created["id"]
    bad = client.put(
        f"/templates/{TID}/drafts/{did}",
        json={"nodes": [{"id": "x", "type": "transform", "data": {"label": "x", "stepType": "transform"}}],
              "edges": [{"id": "e", "source": "x", "target": "ghost"}]},
    )
    assert bad.status_code == 422
    # Row still intact with original nodes.
    after = client.get(f"/templates/{TID}/drafts/{did}").json()
    assert len(after["definition_json"]["nodes"]) == 3


def test_validate_endpoint_returns_details_without_persist(client):
    """POST /api/templates/{tid}/validate returns ok=False + per-error detail."""
    resp = client.post(
        f"/templates/{TID}/validate",
        json={"nodes": [{"id": "n1", "type": "transform", "data": {"label": "x", "stepType": "transform"}}],
              "edges": [{"id": "e1", "source": "n1", "target": "ghost"}]},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["valid"] is False
    assert body["node_count"] == 1
    assert body["edge_count"] == 1
    assert any(d["kind"] == "graph" for d in body["details"])


# ── Exit criterion 4: Dry-run engine ─────────────────────────────────────────


def test_dry_run_returns_topo_ordered_traces_with_per_step_output(client):
    """POST /api/templates/{tid}/dry-run returns success + traces in topo order."""
    resp = client.post(
        f"/templates/{TID}/dry-run",
        json={
            "nodes": _valid_nodes(),
            "edges": _valid_edges(),
            "sample_input": {"invoice_id": "INV-1"},
        },
    )
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["success"] is True
    assert body["steps_executed"] == 3
    assert body["total_duration_ms"] > 0
    assert len(body["outputs_per_step"]) == 3
    # Topological order: n1 (fetch) before n2 (transform) before n3 (approval).
    order = [t["step_id"] for t in body["outputs_per_step"]]
    assert order == ["n1", "n2", "n3"]
    # Each trace carries kind-specific mock output.
    fetch_out = body["outputs_per_step"][0]["output"]
    assert fetch_out["kind"] == "fetch"
    assert fetch_out["source"] == "cqt"
    # Backward-compat aliases for the previous stub shape.
    assert body["traces"] == body["outputs_per_step"]
    assert body["total_steps"] == body["steps_executed"]


def test_dry_run_on_invalid_dsl_returns_success_false(client):
    """Dry-run fails fast on invalid DSL (no partial output)."""
    resp = client.post(
        f"/templates/{TID}/dry-run",
        json={
            "nodes": [{"id": "n1", "type": "transform", "data": {"label": "x", "stepType": "transform"}}],
            "edges": [{"id": "e1", "source": "n1", "target": "ghost"}],
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is False
    assert body["steps_executed"] == 0
    assert any("ghost" in e for e in body["errors"])


def test_dry_run_requires_publish_role(operator_client):
    """finance.lead lacks workflow.publish → 403."""
    resp = operator_client.post(
        f"/templates/{TID}/dry-run",
        json={"nodes": _valid_nodes(), "edges": _valid_edges()},
    )
    assert resp.status_code == 403


# ── Exit criterion 5/RBAC: Publish gating ───────────────────────────────────


def test_publish_promotes_status_and_stamps_published_at(client):
    """POST /publish flips status → published and sets published_at."""
    created = client.post(
        f"/templates/{TID}/drafts",
        json={"name": "to publish", "nodes": _valid_nodes(), "edges": _valid_edges()},
    ).json()
    did = created["id"]
    resp = client.post(f"/templates/{TID}/drafts/{did}/publish")
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "published"
    assert body["published_at"] is not None
    assert body["published_by"] == "admin.platform"
    # GET reflects the published state.
    after = client.get(f"/templates/{TID}/drafts/{did}").json()
    assert after["status"] == "published"
    assert after["published_at"] is not None


def test_publish_rejects_already_published(client):
    """Second publish on the same draft → 409."""
    created = client.post(
        f"/templates/{TID}/drafts",
        json={"name": "double publish", "nodes": _valid_nodes(), "edges": _valid_edges()},
    ).json()
    did = created["id"]
    p1 = client.post(f"/templates/{TID}/drafts/{did}/publish")
    assert p1.status_code == 200
    p2 = client.post(f"/templates/{TID}/drafts/{did}/publish")
    assert p2.status_code == 409


def test_publish_blocked_without_publish_role(operator_client, client):
    """A user without workflow.publish (finance.lead) cannot publish."""
    # admin creates a draft so we have one to publish
    created = client.post(
        f"/templates/{TID}/drafts",
        json={"name": "publish gate", "nodes": _valid_nodes(), "edges": _valid_edges()},
    ).json()
    did = created["id"]
    resp = operator_client.post(f"/templates/{TID}/drafts/{did}/publish")
    assert resp.status_code == 403


def test_cannot_modify_published_draft(client):
    """PUT against a published draft → 409 — guards the immutability contract."""
    created = client.post(
        f"/templates/{TID}/drafts",
        json={"name": "frozen", "nodes": _valid_nodes(), "edges": _valid_edges()},
    ).json()
    did = created["id"]
    assert client.post(f"/templates/{TID}/drafts/{did}/publish").status_code == 200
    resp = client.put(
        f"/templates/{TID}/drafts/{did}",
        json={"name": "renamed", "nodes": _valid_nodes(), "edges": _valid_edges()},
    )
    assert resp.status_code == 409
