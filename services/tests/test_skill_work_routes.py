"""Phase A1 BE — worker-work routes integration tests.

Validates the 6 prefix-stripped routes return 200 (not 404) plus the augmented
``/runs/:id/skill-work`` response shape introduced in UI Parity Pass-1. See
``docs/plans/run-detail-multi-agent-ux-plan.html`` §6 + §11.  naming-ignore: docs/** keeps v2 filenames (exclude_paths)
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
        ("report_writer_v1", "An Vinh", "report_tax", "queued"),
    ]
    with store._conn() as c:
        for i, (worker_id, display_name, task_id, status) in enumerate(seeds):
            # FK: worker_invocations.worker_id REFERENCES workers(worker_id). Ensure the
            # worker row exists (a no-op when _seed_workers_db already seeded it richly).
            store._exec(c, "INSERT INTO workers (worker_id, display_name, tenant_id) VALUES (?, ?, 'fptshop') ON CONFLICT (worker_id) DO NOTHING",
                        (worker_id, display_name))
            store._exec(
                c,
                "INSERT INTO worker_invocations "
                "(invocation_id, worker_id, run_id, task_id, attempt, status, "
                "display_name_at_decision, started_at, finished_at) "
                "VALUES (?, ?, ?, ?, 1, ?, ?, ?, ?)",
                (
                    f"inv_seed_{i}", worker_id, run_id, task_id, status,
                    display_name, store._now(),
                    store._now() if status == "succeeded" else None,
                ),
            )


def _bootstrap_registry():
    """Make sure the finance worker registry is populated so display_name + kind
    + capability lookups succeed even when tests pop AGENTOS_DB_URL."""
    from services.runtime.workers.registry import worker_registry
    from services.runtime.workers.bootstrap_finance import register_finance_workers
    register_finance_workers(worker_registry)


def _seed_workers_db(store):
    """Seed workers table with bootstrap finance workers for DB-backed endpoints."""
    from services.runtime.workers.bootstrap_finance import _FINANCE_WORKERS, _HUMAN_WORKER
    all_workers = _FINANCE_WORKERS + [_HUMAN_WORKER]
    with store._conn() as c:
        for defn in all_workers:
            # No skill-type column on ``workers`` (OQ-22 / ADR-0058 §6) — the skill type
            # is derived from the capability links, same shape as scripts/seed_db.py.
            store._exec(c,
                "INSERT INTO workers (worker_id, display_name, owner_role, version, status, risk_level, tenant_id) VALUES (?, ?, ?, '1.0.0', 'active', ?, 'fptshop') ON CONFLICT (worker_id) DO NOTHING",
                (defn["worker_id"], defn["display_name"], defn["owner_role"], defn["risk_level"]))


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
    _seed_workers_db(store)            # before _seed_invocations (worker_invocations.worker_id FK)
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
        f"/api/runs/{run_id}/skill-work",
        f"/api/runs/{run_id}/contributions",
        "/api/workers",
        "/api/workers/automation_cqt_browser",
    ]:
        resp = client.get(path, headers=headers)
        assert resp.status_code == 404, f"expected 404 for stale path {path}, got {resp.status_code}"


def test_runs_contributions_no_prefix(client_finance):
    client, headers, run_id, _ = client_finance
    resp = client.get(f"/runs/{run_id}/contributions", headers=headers)
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)


def test_workers_catalog_no_prefix(client_finance):
    client, headers, _, _ = client_finance
    resp = client.get("/workers", headers=headers)
    assert resp.status_code == 200
    # T-2: ``WorkerPage`` envelope (cursor paging), not a bare list.
    page = resp.json()
    assert set(page) == {"items", "next_cursor", "has_more"}
    assert isinstance(page["items"], list)


def test_worker_by_id_no_prefix(client_finance):
    """The carried v2 persona ids keep working; only the response SHAPE moved to
    the ``Worker`` schema (T-2). The finance personas live in ``fptshop`` (their
    ``org_seed.BOOTSTRAP_PERSONA_HOME``), finance.lead's chain — a blank tenant is no
    longer visible to everyone (TD-1207)."""
    client, headers, _, _ = client_finance
    resp = client.get("/workers/automation_cqt_browser", headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["worker_id"] == "automation_cqt_browser"
    assert body["display_name"] == "An Quang"
    assert body["visibility"] in ("personal", "department", "tenant", "ho")


# ── Augmented worker-work response ───────────────────────────────────────────


def test_worker_work_returns_augmented_shape(client_finance):
    client, headers, run_id, _ = client_finance
    resp = client.get(f"/runs/{run_id}/skill-work", headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    # Top-level contract
    for k in ("run_id", "workflow", "status", "phases", "nodes", "edges", "trust_signals"):
        assert k in body, f"missing key {k} in response"
    # Workflow display name resolved
    assert body["workflow"]["id"] == "finance.tax_reconciliation.v2"
    assert body["workflow"]["display_name"] == "Đối soát thuế CQT vs BI"


def test_worker_work_phases_for_v2_workflow(client_finance):
    client, headers, run_id, _ = client_finance
    resp = client.get(f"/runs/{run_id}/skill-work", headers=headers)
    body = resp.json()
    phases = body["phases"]
    assert len(phases) == 4
    assert [p["id"] for p in phases] == ["p1", "p2", "p3", "p4"]
    assert [p["label_vi"] for p in phases] == [
        "Lấy dữ liệu", "Chuẩn hoá", "Đối soát", "Báo cáo & Duyệt",
    ]
    assert "automation_cqt_browser" in phases[0]["worker_ids"]
    assert "reconcile_bi_cqt_v1" in phases[2]["worker_ids"]


def test_worker_work_nodes_enriched(client_finance):
    client, headers, run_id, _ = client_finance
    resp = client.get(f"/runs/{run_id}/skill-work", headers=headers)
    body = resp.json()
    nodes = body["nodes"]
    assert len(nodes) == 4
    by_worker = {n["worker_id"]: n for n in nodes}
    cqt = by_worker["automation_cqt_browser"]
    assert cqt["display_name"] == "An Quang"
    # AgentKind retired: ``kind`` now holds the skill_type derived from the
    # capability namespace (``fetch.cqt`` → ``fetch``), not the old "automation_browser".
    assert cqt["kind"] == "fetch"
    assert cqt["capability"] == "fetch.cqt"
    assert cqt["capability_label_vi"] == "Đọc tờ khai CQT"
    reconcile = by_worker["reconcile_bi_cqt_v1"]
    assert reconcile["capability_label_vi"] == "Đối soát BI vs CQT"
    assert reconcile["status"] == "running"
    # P1: every node carries the new mission + planned_op_count contract fields
    # (nullable/back-compat). Registry workers declare no mission/op list, so mission
    # is "" and planned_op_count is 0 here — but the KEYS must always be present so
    # the FE consumer of each GET /runs/{id}/skill-work ``nodes[]`` item can read them
    # without an undefined-shape mismatch.
    for n in nodes:
        assert "mission" in n, f"node {n['worker_id']} missing 'mission' key"
        assert isinstance(n.get("planned_op_count"), int), n.get("planned_op_count")
        assert n["planned_op_count"] == 0


def test_worker_work_trust_signals_when_awaiting_approval(client_finance):
    client, headers, run_id, store = client_finance
    # Transition the run to awaiting_approval
    store.set_run_status(run_id, "awaiting_approval")
    resp = client.get(f"/runs/{run_id}/skill-work", headers=headers)
    body = resp.json()
    assert body["status"] == "awaiting_approval"
    ts = body["trust_signals"]
    assert ts is not None, "trust_signals must be present when awaiting_approval"
    assert "summary" in ts
    assert "verified_by" in ts
    assert "rerun_history" in ts


def test_worker_work_trust_signals_null_when_running(client_finance):
    client, headers, run_id, _ = client_finance
    resp = client.get(f"/runs/{run_id}/skill-work", headers=headers)
    body = resp.json()
    # Status is whatever create_run set ("running" by default).
    if body["status"] != "awaiting_approval":
        assert body["trust_signals"] is None


def test_worker_work_unknown_workflow_falls_back(pg_store):
    """Unknown workflow → single phase 'Toàn bộ' with all worker_ids."""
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
        resp = client.get(f"/runs/{run_id}/skill-work", headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    assert len(body["phases"]) == 1
    assert body["phases"][0]["label_vi"] == "Toàn bộ"
    assert body["workflow"]["display_name"] == "custom.something.unknown"


def test_worker_work_returns_404_for_missing_run(client_finance):
    client, headers, _, _ = client_finance
    resp = client.get("/runs/run_nonexistent/skill-work", headers=headers)
    assert resp.status_code == 404
