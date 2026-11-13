"""Phase A1 BE — rerun-single-worker endpoint integration tests."""
from __future__ import annotations

from unittest.mock import patch

import pytest


def _seed_workflow(store, wf_id="finance.tax_reconciliation.v2"):
    """Seed the workflows FK parent (runs.workflow_id → workflows.id on real PG)."""
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, name) VALUES (?, ?) "
                    "ON CONFLICT (id) DO NOTHING", (wf_id, wf_id))


def _seed_worker(store, worker_id="reconcile_bi_cqt_v1", skill_type="reconcile"):
    """Seed the workers FK parent (worker_invocations.worker_id → workers.worker_id
    RESTRICT on real PG — needed by BOTH the seed invocation and the rerun
    endpoint's new invocation insert)."""
    with store._conn() as c:
        store._exec(c, "INSERT INTO workers (worker_id, tenant_id) VALUES (?, 'frt') ON CONFLICT (worker_id) DO NOTHING", (worker_id,))


def _create_run(store):
    _seed_workflow(store)
    return store.create_run(
        workflow_id="finance.tax_reconciliation.v2", workflow_version="2.0.0",
        inputs={}, workspace="/tmp/test", initiator="finance.lead",
    )


def _bootstrap_registry():
    from services.runtime.workers.registry import worker_registry
    from services.runtime.workers.bootstrap_finance import register_finance_workers
    register_finance_workers(worker_registry)


def _seed_one_invocation(store, run_id, worker_id="reconcile_bi_cqt_v1"):
    _seed_worker(store, worker_id)
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO worker_invocations "
            "(invocation_id, worker_id, run_id, task_id, attempt, status, "
            "display_name_at_decision, started_at, finished_at, error_code) "
            "VALUES ('inv_orig', ?, ?, 'reconcile_bi_cqt', 1, 'failed', "
            "'An Hoa', ?, ?, 'amount_mismatch')",
            (worker_id, run_id, store._now(), store._now()),
        )


@pytest.fixture
def client_tax_lead(pg_store, monkeypatch):
    from fastapi.testclient import TestClient
    from services.api.auth import make_dev_token

    monkeypatch.delenv("FF_RERUN_SKILL", raising=False)  # default off
    store = pg_store  # real PgStore on an isolated cloned PG DB (was: per-test SQLite file)
    run_id = _create_run(store)
    _seed_one_invocation(store, run_id)
    _bootstrap_registry()

    headers = {"Authorization": f"Bearer {make_dev_token('finance.lead')}"}
    with patch("services.api.app._store", store):
        from services.api.app import app
        yield TestClient(app), headers, run_id, store, monkeypatch


# ── Feature-flag gate ───────────────────────────────────────────────────────


def test_rerun_returns_feature_disabled_when_flag_off(client_tax_lead):
    client, headers, run_id, _, _ = client_tax_lead
    resp = client.post(
        f"/runs/{run_id}/skills/reconcile_bi_cqt_v1/rerun",
        json={"reason": "diff > 0.5%"},
        headers=headers,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "feature_disabled"
    assert body["message"] == "Tính năng đang chuẩn bị"


def test_rerun_creates_invocation_when_flag_on(client_tax_lead):
    client, headers, run_id, store, monkeypatch = client_tax_lead
    monkeypatch.setenv("FF_RERUN_SKILL", "true")

    resp = client.post(
        f"/runs/{run_id}/skills/reconcile_bi_cqt_v1/rerun",
        json={"reason": "fail diff > 0.5%"},
        headers=headers,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "queued"
    assert body["invocation_id"].startswith("inv_")
    # The route reruns ONE SKILL; its response carries the node id
    # (routes_runs.py:374 → {invocation_id, status, skill_id}).
    assert body["skill_id"] == "reconcile_bi_cqt_v1"

    # Side effect: new row in worker_invocations
    with store._conn() as c:
        rows = store._fetchall(
            c,
            "SELECT invocation_id, status, worker_id, task_id "
            "FROM worker_invocations WHERE run_id=? ORDER BY started_at DESC",
            (run_id,),
        )
    # We expect at least the seed row + the new queued row
    assert len(rows) >= 2
    queued = next(dict(r) for r in rows if dict(r)["status"] == "queued")
    assert queued["worker_id"] == "reconcile_bi_cqt_v1"
    # Task id should join back to original task_id from the prior invocation
    assert queued["task_id"] == "reconcile_bi_cqt"


def test_rerun_audit_event_logged(client_tax_lead):
    client, headers, run_id, store, monkeypatch = client_tax_lead
    monkeypatch.setenv("FF_RERUN_SKILL", "true")
    client.post(
        f"/runs/{run_id}/skills/reconcile_bi_cqt_v1/rerun",
        json={"reason": "manual retry"},
        headers=headers,
    )
    audit = store.list_audit_for_run(run_id)
    types = [e.get("event_type") for e in audit]
    assert "worker.reran" in types


# ── Permission ──────────────────────────────────────────────────────────────


def test_rerun_forbidden_for_non_tax_lead(pg_store, monkeypatch):
    from fastapi.testclient import TestClient
    from services.api.auth import make_dev_token

    store = pg_store
    run_id = _create_run(store)
    _seed_one_invocation(store, run_id)
    _bootstrap_registry()
    monkeypatch.setenv("FF_RERUN_SKILL", "true")

    headers = {"Authorization": f"Bearer {make_dev_token('finance.auditor')}"}
    with patch("services.api.app._store", store):
        from services.api.app import app
        client = TestClient(app)
        resp = client.post(
            f"/runs/{run_id}/skills/reconcile_bi_cqt_v1/rerun",
            json={"reason": "audit retry"},
            headers=headers,
        )
    assert resp.status_code == 403


def test_rerun_returns_404_for_missing_run(client_tax_lead, monkeypatch):
    client, headers, _, _, mp = client_tax_lead
    mp.setenv("FF_RERUN_SKILL", "true")
    resp = client.post(
        "/runs/run_does_not_exist/skills/reconcile_bi_cqt_v1/rerun",
        json={"reason": "nope"},
        headers=headers,
    )
    assert resp.status_code == 404
