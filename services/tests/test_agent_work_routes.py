"""Phase A1 BE — agent-work routes integration tests.

Validates the 6 prefix-stripped routes return 200 (not 404) plus the augmented
``/runs/:id/agent-work`` response shape introduced in UI Parity Pass-1. See
``docs/plans/run-detail-multi-agent-ux-plan.html`` §6 + §11.
"""
from __future__ import annotations

from unittest.mock import patch

import pytest


def _create_run(store, workflow_id="finance.tax_reconciliation.v2"):
    return store.create_run(
        workflow_id=workflow_id, workflow_version="2.0.0",
        inputs={}, workspace="/tmp/test", initiator="finance.lead",
    )


def _seed_invocations(store, run_id):
    """Insert 4 invocations spanning all 4 phases of the v2 workflow."""
    seeds = [
        ("automation_cqt_browser", "An Quang", "fetch_cqt_sources", "succeeded"),
        ("transform_cqt_v1", "An Thu", "transform_cqt", "succeeded"),
        ("reconcile_bi_cqt_v1", "An Hoa", "reconcile_bi_cqt", "running"),
        ("report_writer_v1", "An Vinh", "report_tax", "pending"),
    ]
    with store._conn() as c:
        for i, (agent_id, display_name, task_id, status) in enumerate(seeds):
            # FK: agent_invocations.agent_id REFERENCES agents(agent_id). Ensure the
            # agent row exists (a no-op when _seed_agents_db already seeded it richly).
            store._exec(c, "INSERT INTO agents (agent_id, archetype, display_name) "
                        "VALUES (?, 'transform', ?) ON CONFLICT (agent_id) DO NOTHING",
                        (agent_id, display_name))
            store._exec(
                c,
                "INSERT INTO agent_invocations "
                "(invocation_id, agent_id, run_id, task_id, attempt, status, "
                "display_name_at_decision, started_at, finished_at) "
                "VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?)",
                (
                    f"inv_seed_{i}", agent_id, run_id, task_id, status,
                    display_name, store._now(),
                    store._now() if status == "succeeded" else None,
                ),
            )


def _bootstrap_registry():
    """Make sure the finance agent registry is populated so display_name + kind
    + capability lookups succeed even when tests pop AGENTOPS_DB_URL."""
    from services.runtime.agents.registry import agent_registry
    from services.runtime.agents.bootstrap_finance import register_finance_agents
    register_finance_agents(agent_registry)


def _seed_agents_db(store):
    """Seed agents table with bootstrap finance agents for DB-backed endpoints."""
    from services.runtime.agents.bootstrap_finance import _FINANCE_AGENTS, _HUMAN_AGENT
    from services.runtime.agents.registry import archetype_for_agent
    all_agents = _FINANCE_AGENTS + [_HUMAN_AGENT]
    with store._conn() as c:
        for defn in all_agents:
            # AgentKind retired: derive the archetype (the `kind` column) from
            # capabilities, mirroring scripts/seed_db.py (roster dicts carry no "kind").
            kind = archetype_for_agent(defn.get("capabilities", []))
            store._exec(c,
                "INSERT INTO agents (agent_id, display_name, archetype, owner_role, "
                "version, status, risk_level) "
                "VALUES (?, ?, ?, ?, '1.0.0', 'active', ?) "
                "ON CONFLICT (agent_id) DO NOTHING",
                (defn["agent_id"], defn["display_name"], kind,
                 defn["owner_role"], defn["risk_level"]))


@pytest.fixture
def client_finance(pg_store):
    """TestClient authenticated as finance.lead with a seeded run."""
    from fastapi.testclient import TestClient
    from services.api.auth import make_dev_token

    store = pg_store
    # Seed the workflows FK parent (runs.workflow_id REFERENCES workflows(id)).
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, name) VALUES (%s,%s) "
                    "ON CONFLICT (id) DO NOTHING",
                    ("finance.tax_reconciliation.v2", "Tax Reconciliation v2"))
    _bootstrap_registry()
    _seed_agents_db(store)            # before _seed_invocations (agent_invocations.agent_id FK)
    run_id = _create_run(store)
    _seed_invocations(store, run_id)

    token = make_dev_token("finance.lead")
    headers = {"Authorization": f"Bearer {token}"}

    with patch("services.api.app._store", store):
        from services.api.app import app
        yield TestClient(app), headers, run_id, store


# ── Prefix-strip verification ───────────────────────────────────────────────


def test_old_api_prefix_returns_404(client_finance):
    """All routes registered without /api/ prefix — the literal /api/... path
    must 404 when sent directly to backend (ingress strips /api/, so backend
    never sees /api/...). This proves the contract."""
    client, headers, run_id, _ = client_finance
    for path in [
        f"/api/runs/{run_id}/agent-work",
        f"/api/runs/{run_id}/contributions",
        "/api/agents",
        "/api/agents/automation_cqt_browser",
    ]:
        resp = client.get(path, headers=headers)
        assert resp.status_code == 404, f"expected 404 for stale path {path}, got {resp.status_code}"


def test_runs_contributions_no_prefix(client_finance):
    client, headers, run_id, _ = client_finance
    resp = client.get(f"/runs/{run_id}/contributions", headers=headers)
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)


def test_agents_catalog_no_prefix(client_finance):
    client, headers, _, _ = client_finance
    resp = client.get("/agents", headers=headers)
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)


def test_agent_by_id_no_prefix(client_finance):
    client, headers, _, _ = client_finance
    resp = client.get("/agents/automation_cqt_browser", headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    assert body["agent_id"] == "automation_cqt_browser"
    assert body["display_name"] == "An Quang"


# ── Augmented agent-work response ───────────────────────────────────────────


def test_agent_work_returns_augmented_shape(client_finance):
    client, headers, run_id, _ = client_finance
    resp = client.get(f"/runs/{run_id}/agent-work", headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    # Top-level contract
    for k in ("run_id", "workflow", "status", "phases", "nodes", "edges", "trust_signals"):
        assert k in body, f"missing key {k} in response"
    # Workflow display name resolved
    assert body["workflow"]["id"] == "finance.tax_reconciliation.v2"
    assert body["workflow"]["display_name"] == "Đối soát thuế CQT vs BI"


def test_agent_work_phases_for_v2_workflow(client_finance):
    client, headers, run_id, _ = client_finance
    resp = client.get(f"/runs/{run_id}/agent-work", headers=headers)
    body = resp.json()
    phases = body["phases"]
    assert len(phases) == 4
    assert [p["id"] for p in phases] == ["p1", "p2", "p3", "p4"]
    assert [p["label_vi"] for p in phases] == [
        "Lấy dữ liệu", "Chuẩn hoá", "Đối soát", "Báo cáo & Duyệt",
    ]
    assert "automation_cqt_browser" in phases[0]["agent_ids"]
    assert "reconcile_bi_cqt_v1" in phases[2]["agent_ids"]


def test_agent_work_nodes_enriched(client_finance):
    client, headers, run_id, _ = client_finance
    resp = client.get(f"/runs/{run_id}/agent-work", headers=headers)
    body = resp.json()
    nodes = body["nodes"]
    assert len(nodes) == 4
    by_agent = {n["agent_id"]: n for n in nodes}
    cqt = by_agent["automation_cqt_browser"]
    assert cqt["display_name"] == "An Quang"
    # AgentKind retired: ``kind`` now holds the archetype derived from the
    # capability namespace (``fetch.cqt`` → ``fetch``), not the old "automation_browser".
    assert cqt["kind"] == "fetch"
    assert cqt["capability"] == "fetch.cqt"
    assert cqt["capability_label_vi"] == "Đọc tờ khai CQT"
    reconcile = by_agent["reconcile_bi_cqt_v1"]
    assert reconcile["capability_label_vi"] == "Đối soát BI vs CQT"
    assert reconcile["status"] == "running"
    # P1: every node carries the new mission + planned_op_count contract fields
    # (nullable/back-compat). Registry agents declare no mission/op list, so mission
    # is "" and planned_op_count is 0 here — but the KEYS must always be present so
    # the FE (AgentWorkNode) can read them without an undefined-shape mismatch.
    for n in nodes:
        assert "mission" in n, f"node {n['agent_id']} missing 'mission' key"
        assert isinstance(n.get("planned_op_count"), int), n.get("planned_op_count")
        assert n["planned_op_count"] == 0


def test_agent_work_trust_signals_when_awaiting_approval(client_finance):
    client, headers, run_id, store = client_finance
    # Transition the run to awaiting_approval
    store.set_run_status(run_id, "awaiting_approval")
    resp = client.get(f"/runs/{run_id}/agent-work", headers=headers)
    body = resp.json()
    assert body["status"] == "awaiting_approval"
    ts = body["trust_signals"]
    assert ts is not None, "trust_signals must be present when awaiting_approval"
    assert "summary" in ts
    assert "verified_by" in ts
    assert "rerun_history" in ts


def test_agent_work_trust_signals_null_when_running(client_finance):
    client, headers, run_id, _ = client_finance
    resp = client.get(f"/runs/{run_id}/agent-work", headers=headers)
    body = resp.json()
    # Status is whatever create_run set ("running" by default).
    if body["status"] != "awaiting_approval":
        assert body["trust_signals"] is None


def test_agent_work_unknown_workflow_falls_back(pg_store):
    """Unknown workflow → single phase 'Toàn bộ' with all agent_ids."""
    from fastapi.testclient import TestClient
    from services.api.auth import make_dev_token

    store = pg_store
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, name) VALUES (%s,%s) "
                    "ON CONFLICT (id) DO NOTHING", ("custom.something.unknown", "custom"))
    run_id = store.create_run(
        workflow_id="custom.something.unknown",
        workflow_version="0.1.0",
        inputs={}, workspace="/tmp/x", initiator="finance.lead",
    )
    _seed_invocations(store, run_id)
    _bootstrap_registry()

    headers = {"Authorization": f"Bearer {make_dev_token('finance.lead')}"}
    with patch("services.api.app._store", store):
        from services.api.app import app
        client = TestClient(app)
        resp = client.get(f"/runs/{run_id}/agent-work", headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["phases"]) == 1
    assert body["phases"][0]["label_vi"] == "Toàn bộ"
    assert body["workflow"]["display_name"] == "custom.something.unknown"


def test_agent_work_returns_404_for_missing_run(client_finance):
    client, headers, _, _ = client_finance
    resp = client.get("/runs/run_nonexistent/agent-work", headers=headers)
    assert resp.status_code == 404
