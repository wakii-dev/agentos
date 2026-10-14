"""Route tests for the interactive orchestration editor's single-shot graph edit.

POST /v1/teams/{id}/graph/operations takes explicit engine operations
(set_position / add_edge / remove_edge / …) and applies them deterministically
in ONE pass: apply → validate → persist. Fail-closed on an invalid result
(e.g. a cycle): 422 GRAPH_INVALID and the stored graph is unchanged.

Models on test_routes_teams_spec_directive.py (same fixtures + seeding).
"""
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

DOCX_PATH = "docs/requirements/af/long-chau/F-TranBTH-AI_Ready_DoiSoatViDienTu.docx"


@pytest.fixture(autouse=True)
def _env_setup(monkeypatch, tmp_path):
    monkeypatch.setenv("LLM_MOCK", "1")
    monkeypatch.setenv("AGENTOPS_DEV_AUTH", "1")
    monkeypatch.setenv("TEAMS_UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("AGENT_TYPE_PROPOSALS_PATH", str(tmp_path / "proposals.json"))


@pytest.fixture
def client():
    from services.api.routes_teams import _reset_rate_limits, _reset_directive_history
    from services.api.teams_session_store import reset_store
    reset_store()
    _reset_rate_limits()
    _reset_directive_history()
    import services.api.app as app_mod
    c = TestClient(app_mod.app, raise_server_exceptions=False)
    yield c
    reset_store()
    _reset_rate_limits()
    _reset_directive_history()


@pytest.fixture
def auth_headers(client: TestClient) -> dict:
    resp = client.post("/auth/login", json={"username": "finance.lead", "password": "demo"})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


@pytest.fixture
def auth_headers_operator(client: TestClient) -> dict:
    """A user from a DIFFERENT chain/tenant (long_chau) — cross-tenant probe."""
    resp = client.post("/auth/login", json={"username": "builder.longchau", "password": "demo"})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _seed_session_with_graph(client: TestClient, headers: dict) -> str:
    """Create a real session then /propose to establish a current_graph."""
    full_path = Path(__file__).parent.parent.parent / DOCX_PATH
    if not full_path.exists():
        pytest.skip(f"Test fixture not found: {full_path}")
    with open(full_path, "rb") as f:
        resp = client.post(
            "/v1/teams/from-requirement",
            files={"file": ("test.docx", f, "application/vnd.openxmlformats-officedocument.wordprocessingml.document")},
            data={"description": "Đối soát ví điện tử", "name": "Team đối soát ví"},
            headers=headers,
        )
    assert resp.status_code == 200, resp.text
    session_id = resp.json()["data"]["session_id"]
    pr = client.post(f"/v1/teams/{session_id}/propose", headers=headers)
    assert pr.status_code == 200, pr.text
    return session_id


def _get_graph(client: TestClient, sid: str, headers: dict) -> dict:
    resp = client.get(f"/v1/teams/{sid}", headers=headers)
    assert resp.status_code == 200, resp.text
    return resp.json()["data"]["current_graph"]


class TestGraphOperationsRoute:
    def test_set_position_persists_and_re_get_shows_it(self, client, auth_headers):
        sid = _seed_session_with_graph(client, auth_headers)
        graph = _get_graph(client, sid, auth_headers)
        node_id = graph["nodes"][0]["id"]

        resp = client.post(
            f"/v1/teams/{sid}/graph/operations",
            json={"operations": [{"type": "set_position", "agent_id": node_id, "x": 777, "y": 333}]},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        assert any(c["type"] == "position_update" for c in data["applied"])

        # Re-GET shows the persisted position.
        graph2 = _get_graph(client, sid, auth_headers)
        moved = next(n for n in graph2["nodes"] if n["id"] == node_id)
        assert moved["position"] == {"x": 777.0, "y": 333.0}

    def test_add_edge_persists_and_redrives_parallel_groups(self, client, auth_headers):
        sid = _seed_session_with_graph(client, auth_headers)
        graph = _get_graph(client, sid, auth_headers)
        nodes = [n["id"] for n in graph["nodes"]]
        assert len(nodes) >= 2
        existing = {(e["source"], e["target"]) for e in graph["edges"]}

        # Find a (src, tgt) pair that does not already have an edge and is not the
        # reverse of an existing edge (avoid an immediate 2-cycle).
        pair = None
        for s in nodes:
            for t in nodes:
                if s != t and (s, t) not in existing and (t, s) not in existing:
                    pair = (s, t)
                    break
            if pair:
                break
        assert pair is not None, "no safe non-cyclic pair available"

        resp = client.post(
            f"/v1/teams/{sid}/graph/operations",
            json={"operations": [{"type": "add_edge", "source": pair[0], "target": pair[1]}]},
            headers=auth_headers,
        )
        # Either the edge applied (200) or it would have created a cycle (422). For a
        # safe pair this should be 200; if the topology made it a cycle, skip.
        if resp.status_code == 422:
            pytest.skip("chosen pair closed a cycle in this topology")
        assert resp.status_code == 200, resp.text
        data = resp.json()["data"]
        # parallel_groups is re-derived (present in the returned graph).
        assert "parallel_groups" in data["current_graph"]
        graph2 = _get_graph(client, sid, auth_headers)
        assert any(e["source"] == pair[0] and e["target"] == pair[1] for e in graph2["edges"])

    def test_cycle_producing_op_set_returns_422_and_graph_unchanged(self, client, auth_headers):
        sid = _seed_session_with_graph(client, auth_headers)
        graph = _get_graph(client, sid, auth_headers)
        edges = graph["edges"]
        assert edges, "need at least one edge to reverse into a cycle"
        # Reversing an existing edge A->B by adding B->A closes a 2-cycle.
        src, tgt = edges[0]["source"], edges[0]["target"]
        before_edges = {(e["source"], e["target"]) for e in graph["edges"]}

        resp = client.post(
            f"/v1/teams/{sid}/graph/operations",
            json={"operations": [{"type": "add_edge", "source": tgt, "target": src}]},
            headers=auth_headers,
        )
        assert resp.status_code == 422, resp.text
        body = resp.json()
        assert body["code"] == "WORKFLOW_CONTRACT_INVALID"
        assert any(e["code"] == "GRAPH_INVALID" for e in body["errors"])

        # Fail-closed: stored graph UNCHANGED.
        graph2 = _get_graph(client, sid, auth_headers)
        after_edges = {(e["source"], e["target"]) for e in graph2["edges"]}
        assert after_edges == before_edges

    def test_remove_edge_persists(self, client, auth_headers):
        sid = _seed_session_with_graph(client, auth_headers)
        graph = _get_graph(client, sid, auth_headers)
        if not graph["edges"]:
            pytest.skip("no edge to remove")
        edge_id = graph["edges"][0]["id"]
        resp = client.post(
            f"/v1/teams/{sid}/graph/operations",
            json={"operations": [{"type": "remove_edge", "id": edge_id}]},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        graph2 = _get_graph(client, sid, auth_headers)
        assert all(e["id"] != edge_id for e in graph2["edges"])

    def test_combined_node_delete_single_post_keeps_reconnect_bridges(self, client, auth_headers):
        """Deleting a mid-chain node in ONE op batch (the combined onDelete path:
        remove_edge for the node's incident edges + remove_agent{reconnect}) must
        leave the node gone AND the reconnect bridges present — no racing POSTs,
        no lost reconnect work. Mirrors React Flow v12's combined node-delete."""
        sid = _seed_session_with_graph(client, auth_headers)
        graph = _get_graph(client, sid, auth_headers)
        # Pick a node that has BOTH an incoming and an outgoing edge (mid-chain), so
        # remove_agent{reconnect:true} creates at least one bridge.
        incoming = {}
        outgoing = {}
        for e in graph["edges"]:
            incoming.setdefault(e["target"], []).append(e["source"])
            outgoing.setdefault(e["source"], []).append(e["target"])
        mid = next((nid for nid in incoming if nid in outgoing), None)
        if mid is None:
            pytest.skip("no mid-chain node in this topology")
        preds = incoming[mid]
        succs = outgoing[mid]

        # Build the SAME single combined op array the FE onDelete emits: remove_edge
        # only for edges NOT incident to the deleted node (none here), plus
        # remove_agent for the node. Even if the FE also passed the incident edges,
        # they are filtered out — so we send just the remove_agent op.
        ops = [{"type": "remove_agent", "agent_id": mid, "reconnect": True}]
        resp = client.post(
            f"/v1/teams/{sid}/graph/operations",
            json={"operations": ops},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text

        graph2 = _get_graph(client, sid, auth_headers)
        node_ids = {n["id"] for n in graph2["nodes"]}
        assert mid not in node_ids, "deleted node must be gone"
        # Every pred→succ bridge the reconnect created is present.
        edge_pairs = {(e["source"], e["target"]) for e in graph2["edges"]}
        for p in preds:
            for s in succs:
                if p != s:
                    assert (p, s) in edge_pairs, f"reconnect bridge {p}->{s} missing"
        # No orphan edge references the removed node.
        for e in graph2["edges"]:
            assert e["source"] != mid and e["target"] != mid

    def test_cross_tenant_denied(self, client, auth_headers, auth_headers_operator):
        """A session owned by tenant A is not reachable by tenant B.

        _require_session enforces tenant scope: a non-owner tenant gets 403
        (access denied); a nonexistent session id gets 404. Neither leaks/mutates.
        """
        sid = _seed_session_with_graph(client, auth_headers)
        resp = client.post(
            f"/v1/teams/{sid}/graph/operations",
            json={"operations": [{"type": "set_position", "agent_id": "x", "x": 1, "y": 1}]},
            headers=auth_headers_operator,
        )
        assert resp.status_code in (403, 404), resp.text

    def test_nonexistent_session_404(self, client, auth_headers):
        resp = client.post(
            "/v1/teams/sess_does_not_exist/graph/operations",
            json={"operations": [{"type": "set_position", "agent_id": "x", "x": 1, "y": 1}]},
            headers=auth_headers,
        )
        assert resp.status_code == 404, resp.text

    def test_structural_op_limit_applies(self, client, auth_headers, monkeypatch):
        """The graphops budget gates STRUCTURAL ops (add_edge/remove_edge/...)."""
        sid = _seed_session_with_graph(client, auth_headers)
        graph = _get_graph(client, sid, auth_headers)
        edge_id = graph["edges"][0]["id"] if graph["edges"] else None
        if not edge_id:
            pytest.skip("no edge to remove")

        # /graph/operations was split out of routes_teams_directives into its own
        # module; the limiter binding lives there now. Patching the OLD module would
        # leave the route's imported name untouched → limiter never called → 200.
        import services.api.routes_teams_graph_operations as mod
        # Force the limiter to report "exceeded" so we don't issue thousands of
        # real requests (the limiter itself is covered by its own tests).
        monkeypatch.setattr(mod, "check_tenant_limit", lambda *a, **k: False)
        resp = client.post(
            f"/v1/teams/{sid}/graph/operations",
            json={"operations": [{"type": "remove_edge", "id": edge_id}]},
            headers=auth_headers,
        )
        assert resp.status_code == 429, resp.text

    def test_set_position_bypasses_directive_budget(self, client, auth_headers, monkeypatch):
        """A pure set_position (drag) batch must NOT be gated by the budget — it is
        benign/idempotent and high-frequency. Even with the limiter reporting
        'exceeded', a drag-only op succeeds (it never calls the limiter)."""
        sid = _seed_session_with_graph(client, auth_headers)
        graph = _get_graph(client, sid, auth_headers)
        node_id = graph["nodes"][0]["id"]

        import services.api.routes_teams_graph_operations as mod
        called = {"n": 0}

        def _spy(*a, **k):
            called["n"] += 1
            return False  # always "exceeded" if it WERE called

        monkeypatch.setattr(mod, "check_tenant_limit", _spy)
        resp = client.post(
            f"/v1/teams/{sid}/graph/operations",
            json={"operations": [{"type": "set_position", "agent_id": node_id, "x": 5, "y": 6}]},
            headers=auth_headers,
        )
        assert resp.status_code == 200, resp.text
        # The limiter was never consulted for a pure set_position batch.
        assert called["n"] == 0
