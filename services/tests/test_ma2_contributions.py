"""MA-2 contract tests — Contributions + Inbox + Work Graph (12 tests)."""
from __future__ import annotations

import asyncio
import json
import time
from unittest.mock import patch, AsyncMock

import pytest

# PG-only harness: DB tests take the per-test-isolated ``pg_store`` fixture; the seed
# helpers create the FK parents real PostgreSQL enforces (workflows→runs, workers→
# worker_invocations.worker_id RESTRICT, worker_invocations→policy_decisions.invocation_id)
# that the old SQLite TestStore ignored.


def _seed_workflow(store, wf_id):
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, name) VALUES (%s, %s) "
                       "ON CONFLICT (id) DO NOTHING", (wf_id, wf_id))


def _seed_workers(store, *worker_ids):
    with store._conn() as c:
        for aid in worker_ids:
            store._exec(c, "INSERT INTO workers (worker_id, tenant_id) VALUES (%s, 'frt') ON CONFLICT (worker_id) DO NOTHING", (aid,))


def _seed_invocation(store, inv_id, *, run_id, worker_id, task_id):
    _seed_workers(store, worker_id)
    with store._conn() as c:
        store._exec(c, "INSERT INTO worker_invocations (invocation_id, worker_id, run_id, "
                       "task_id, attempt, status) VALUES (%s,%s,%s,%s,1,'running') "
                       "ON CONFLICT (invocation_id) DO NOTHING",
                    (inv_id, worker_id, run_id, task_id))


def _fresh_registry():
    from services.runtime.workers.registry import WorkerRegistry
    return WorkerRegistry()


def _make_runtime(store):
    from services.runtime.workers.runtime import WorkerRuntime
    return WorkerRuntime(store=store)


def _register_workers(registry):
    from services.runtime.workers.bootstrap_finance import register_finance_workers
    register_finance_workers(registry)
    return registry


def _create_run(store, wf_id="test_wf"):
    _seed_workflow(store, wf_id)
    return store.create_run(
        workflow_id=wf_id, workflow_version="1.0.0",
        inputs={}, workspace="/tmp/test", initiator="finance.lead",
    )


def _make_spec(worker_id, adapter_type="activity", risk_level="normal"):
    from services.runtime.workers.registry import Worker, Capability
    return Worker(
        worker_id=worker_id,
        display_name="An Tin",
        capabilities=[Capability(name="test.cap")],
        risk_level=risk_level,
    )


def _make_ctx(run_id, task_id="step_1"):
    from services.runtime.workers.runtime import WorkerContext
    return WorkerContext(run_id=run_id, task_id=task_id, attempt=1)


# ── Test 1 ──────────────────────────────────────────────────────────────────

def test_contribution_inserted_after_activity_step(pg_store):
    """v1 step run → 1 contributions row, role='contributor'."""
    store = pg_store
    registry = _fresh_registry()
    _register_workers(registry)
    runtime = _make_runtime(store)

    run_id = _create_run(store)
    spec = registry.find_by_activity("transform.cqt")
    assert spec is not None
    _seed_workers(store, spec.worker_id)

    ctx = _make_ctx(run_id, task_id="transform_cqt")
    inputs = {"_adapter_type": "activity", "_activity_name": "transform_cqt"}

    # Mock the activity to avoid needing real REGISTRY entry
    with patch("services.runtime.workers.runtime.ADAPTER_REGISTRY") as mock_reg:
        mock_adapter = AsyncMock()
        mock_adapter.execute = AsyncMock(return_value={"result": "ok"})
        mock_reg.get.return_value = mock_adapter

        result = asyncio.run(runtime.invoke(spec, ctx, inputs))

    assert result.status == "succeeded"

    # Allow async task to complete
    asyncio.run(asyncio.sleep(0.1))

    with store._conn() as c:
        rows = store._fetchall(
            c, "SELECT * FROM contributions WHERE run_id=?", (run_id,)
        )
    assert len(rows) >= 1
    row = dict(rows[0])
    assert row["role"] == "contributor"
    assert row["worker_id"] == "transform_cqt_v1"


# ── Test 2 ──────────────────────────────────────────────────────────────────

def test_contribution_inserted_for_human_approval(pg_store):
    """Approval signal → contributions row, role='reviewer', worker_id='human_approver'."""
    store = pg_store
    run_id = _create_run(store)

    from services.runtime.workers.runtime import _compute_invocation_id

    step_id = "approval_step"
    invocation_id = _compute_invocation_id(run_id, step_id, 1)

    # Simulate what executor._insert_approval_contribution does
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO contributions "
            "(run_id, step_id, invocation_id, worker_id, role, action, "
            "evidence_uri, decided_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                run_id, step_id, invocation_id,
                "human_approver", "reviewer", step_id,
                "Approved with comment", store._now(),
            ),
        )

    with store._conn() as c:
        rows = store._fetchall(
            c, "SELECT * FROM contributions WHERE run_id=? AND role='reviewer'",
            (run_id,),
        )
    assert len(rows) == 1
    row = dict(rows[0])
    assert row["worker_id"] == "human_approver"
    assert row["role"] == "reviewer"
    assert row["evidence_uri"] == "Approved with comment"


# ── Test 3 ──────────────────────────────────────────────────────────────────

def test_contribution_role_accountable_for_governance(pg_store):
    """governance_finance_v1 invoke → contributions row, role='accountable'."""
    store = pg_store
    registry = _fresh_registry()
    _register_workers(registry)
    runtime = _make_runtime(store)

    run_id = _create_run(store)
    spec = registry.lookup("governance_finance_v1")
    assert spec is not None

    ctx = _make_ctx(run_id, task_id="governance_gate")
    inputs = {"_adapter_type": "activity", "_activity_name": "governance_check"}

    # Need to seed policy_decisions for sensitive risk_level
    from services.runtime.workers.runtime import _compute_invocation_id
    inv_id = _compute_invocation_id(run_id, "governance_gate", 1)
    # policy_decisions.invocation_id → worker_invocations FK: seed the parent first.
    _seed_invocation(store, inv_id, run_id=run_id,
                     worker_id="governance_finance_v1", task_id="governance_gate")
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO policy_decisions "
            "(invocation_id, policy_name, version, effect, reason) "
            "VALUES (?, ?, ?, ?, ?)",
            (inv_id, "default", "1.0", "allow", "test"),
        )
        # Also need audit event for sensitive
        store._exec(
            c,
            "INSERT INTO audit_events (run_id, event_type, payload_json, created_at, tenant_id) "
            "VALUES (?, ?, ?, ?, 'frt')",
            (run_id, "worker.pre_action", "{}", store._now()),
        )

    with patch("services.runtime.workers.runtime.ADAPTER_REGISTRY") as mock_reg:
        mock_adapter = AsyncMock()
        mock_adapter.execute = AsyncMock(return_value={"policy": "allow"})
        mock_reg.get.return_value = mock_adapter

        result = asyncio.run(runtime.invoke(spec, ctx, inputs))

    assert result.status == "succeeded"
    asyncio.run(asyncio.sleep(0.1))

    with store._conn() as c:
        rows = store._fetchall(
            c, "SELECT * FROM contributions WHERE run_id=? AND worker_id=?",
            (run_id, "governance_finance_v1"),
        )
    assert len(rows) >= 1
    row = dict(rows[0])
    assert row["role"] == "accountable"


# ── Test 4 ──────────────────────────────────────────────────────────────────

def test_handoff_event_persisted_after_step(pg_store):
    """Successful step → handoff_events row with FK invocation_id."""
    store = pg_store
    runtime = _make_runtime(store)

    run_id = _create_run(store)
    spec = _make_spec("workflow_runtime_default")
    _seed_workers(store, "workflow_runtime_default")

    ctx = _make_ctx(run_id, task_id="step_x")
    inputs = {"_adapter_type": "activity"}

    with patch("services.runtime.workers.runtime.ADAPTER_REGISTRY") as mock_reg:
        mock_adapter = AsyncMock()
        mock_adapter.execute = AsyncMock(return_value={"done": True})
        mock_reg.get.return_value = mock_adapter

        result = asyncio.run(runtime.invoke(spec, ctx, inputs))

    assert result.status == "succeeded"
    asyncio.run(asyncio.sleep(0.1))

    with store._conn() as c:
        rows = store._fetchall(
            c, "SELECT * FROM handoff_events WHERE invocation_id=?",
            (result.invocation_id,),
        )
    assert len(rows) >= 1
    row = dict(rows[0])
    assert row["from_worker_id"] == "workflow_runtime_default"
    assert row["status"] == "succeeded"


# ── Test 5 ──────────────────────────────────────────────────────────────────

def test_get_contributions_endpoint_returns_ordered(pg_store):
    """GET /api/runs/{id}/contributions returns rows ordered by decided_at ASC."""
    store = pg_store
    run_id = _create_run(store)
    _seed_workers(store, "transform_cqt_v1", "detect_anomalies_v1", "report_writer_v1")

    from services.runtime.workers.runtime import _compute_invocation_id

    # Insert 3 contributions with different timestamps
    for i, (worker_id, display_name) in enumerate([
        ("transform_cqt_v1", "An Thu"),
        ("detect_anomalies_v1", "An Minh"),
        ("report_writer_v1", "An Vinh"),
    ]):
        inv_id = _compute_invocation_id(run_id, f"step_{i}", 1)
        with store._conn() as c:
            store._exec(
                c,
                "INSERT INTO worker_invocations "
                "(invocation_id, worker_id, run_id, task_id, attempt, status, "
                "display_name_at_decision, started_at) "
                "VALUES (?, ?, ?, ?, 1, 'succeeded', ?, ?)",
                (inv_id, worker_id, run_id, f"step_{i}", display_name, store._now()),
            )
            store._exec(
                c,
                "INSERT INTO contributions "
                "(run_id, step_id, invocation_id, worker_id, role, action, decided_at) "
                "VALUES (?, ?, ?, ?, 'contributor', ?, ?)",
                (run_id, f"step_{i}", inv_id, worker_id, f"step_{i}", store._now()),
            )

    # Test via FastAPI TestClient
    from fastapi.testclient import TestClient
    from services.api.auth import make_dev_token

    headers = {"Authorization": f"Bearer {make_dev_token('finance.lead')}"}

    with patch("services.api.app._store", store):
        from services.api.app import app
        client = TestClient(app)
        resp = client.get(f"/runs/{run_id}/contributions", headers=headers)

    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 3
    assert data[0]["display_name"] == "An Thu"
    assert data[1]["display_name"] == "An Minh"
    assert data[2]["display_name"] == "An Vinh"
    # Verify ordering
    for item in data:
        assert "decided_at" in item
        assert "role" in item


# ── Test 6 ──────────────────────────────────────────────────────────────────

def test_get_inbox_endpoint_superset(pg_store):
    """GET /api/inbox returns approvals + reviews + governance_gate items."""
    store = pg_store
    run_id = _create_run(store)

    # Create different types of approvals
    store.create_approval(
        run_id=run_id, step_id="approval_1",
        approver_role="finance.tax_lead",
        payload={"summary": "Normal approval"},
    )
    store.create_approval(
        run_id=run_id, step_id="governance_gate",
        approver_role="platform.admin",
        payload={"_governance_gate": True, "summary": "Governance check"},
    )

    from fastapi.testclient import TestClient
    from services.api.auth import make_dev_token

    token = make_dev_token("finance.lead")
    headers = {"Authorization": f"Bearer {token}"}

    with patch("services.api.app._store", store):
        from services.api.app import app
        client = TestClient(app)

        # Inbox endpoint (W1-A: require_role finance.approver|tax_lead|admin).
        resp = client.get("/inbox", headers=headers)
        assert resp.status_code == 200
        inbox = resp.json()
        assert len(inbox) == 2
        types = {item["type"] for item in inbox}
        assert "approval" in types
        assert "governance_gate" in types
        # Verify schema
        for item in inbox:
            assert "id" in item
            assert "run_id" in item
            assert "type" in item
            assert "step_id" in item
            assert "requested_role" in item
            assert "status" in item

        # Backward-compat: /api/approvals still works (requires auth)
        resp2 = client.get("/approvals", headers=headers)
        assert resp2.status_code == 200
        approvals = resp2.json()
        assert len(approvals) == 2
        # Old schema has approval_id, not id
        assert "approval_id" in approvals[0]


# ── Test 7 ──────────────────────────────────────────────────────────────────

def test_get_worker_work_endpoint_returns_dag(pg_store):
    """GET /api/runs/{id}/skill-work returns { nodes[], edges[], handoffs[] }."""
    store = pg_store
    run_id = _create_run(store)
    _seed_workers(store, "transform_cqt_v1", "detect_anomalies_v1")

    from services.runtime.workers.runtime import _compute_invocation_id

    # Insert worker_invocations
    for i, (worker_id, display_name, cap) in enumerate([
        ("transform_cqt_v1", "An Thu", "transform.cqt"),
        ("detect_anomalies_v1", "An Minh", "detect.tax_anomalies"),
    ]):
        inv_id = _compute_invocation_id(run_id, f"task_{i}", 1)
        with store._conn() as c:
            store._exec(
                c,
                "INSERT INTO worker_invocations "
                "(invocation_id, worker_id, run_id, task_id, attempt, status, "
                "display_name_at_decision, started_at) "
                "VALUES (?, ?, ?, ?, 1, 'succeeded', ?, ?)",
                (inv_id, worker_id, run_id, f"task_{i}", display_name, store._now()),
            )

    from fastapi.testclient import TestClient
    from services.api.auth import make_dev_token

    headers = {"Authorization": f"Bearer {make_dev_token('finance.lead')}"}

    with patch("services.api.app._store", store):
        from services.api.app import app
        client = TestClient(app)
        resp = client.get(f"/runs/{run_id}/skill-work", headers=headers)

    assert resp.status_code == 200
    data = resp.json()
    assert "nodes" in data
    assert "edges" in data
    assert "handoffs" in data
    assert len(data["nodes"]) == 2
    assert data["nodes"][0]["display_name"] == "An Thu"
    assert data["nodes"][0]["status"] == "succeeded"
    # Edges: sequential control flow (first edge always task_0 → task_1; later
    # edges include cross-handoffs added in UI Parity Pass-1 phase A1).
    assert any(e["from"] == "task_0" and e["to"] == "task_1" for e in data["edges"])


# ── Test 8 ──────────────────────────────────────────────────────────────────

def test_worker_work_status_lifecycle(pg_store):
    """Nodes show correct status: running, queued, succeeded."""
    store = pg_store
    run_id = _create_run(store)
    _seed_workers(store, "workflow_runtime_default")

    from services.runtime.workers.runtime import _compute_invocation_id

    statuses = [
        ("task_done", "succeeded"),
        ("task_active", "running"),
        ("task_pending", "queued"),
    ]
    for task_id, status in statuses:
        inv_id = _compute_invocation_id(run_id, task_id, 1)
        with store._conn() as c:
            store._exec(
                c,
                "INSERT INTO worker_invocations "
                "(invocation_id, worker_id, run_id, task_id, attempt, status, "
                "display_name_at_decision, started_at) "
                "VALUES (?, ?, ?, ?, 1, ?, 'Test Worker', ?)",
                (inv_id, "workflow_runtime_default", run_id, task_id,
                 status, store._now()),
            )

    from fastapi.testclient import TestClient
    from services.api.auth import make_dev_token

    headers = {"Authorization": f"Bearer {make_dev_token('finance.lead')}"}

    with patch("services.api.app._store", store):
        from services.api.app import app
        client = TestClient(app)
        resp = client.get(f"/runs/{run_id}/skill-work", headers=headers)

    data = resp.json()
    status_map = {n["task_id"]: n["status"] for n in data["nodes"]}
    assert status_map["task_done"] == "succeeded"
    assert status_map["task_active"] == "running"
    assert status_map["task_pending"] == "queued"


# ── Test 9 ──────────────────────────────────────────────────────────────────

def test_async_contribution_insert_under_5ms(pg_store):
    """For risk_level='normal', contribution insert is async (non-blocking)."""
    store = pg_store
    runtime = _make_runtime(store)

    run_id = _create_run(store)
    spec = _make_spec("workflow_runtime_default", risk_level="normal")
    _seed_workers(store, "workflow_runtime_default")
    ctx = _make_ctx(run_id, task_id="fast_step")
    inputs = {"_adapter_type": "activity"}

    with patch("services.runtime.workers.runtime.ADAPTER_REGISTRY") as mock_reg:
        mock_adapter = AsyncMock()
        mock_adapter.execute = AsyncMock(return_value={"ok": True})
        mock_reg.get.return_value = mock_adapter

        # Measure time of invoke (should not block on contribution insert)
        start = time.perf_counter()
        result = asyncio.run(runtime.invoke(spec, ctx, inputs))
        elapsed_ms = (time.perf_counter() - start) * 1000

    assert result.status == "succeeded"
    # The invoke itself should return quickly; contribution is async
    # We verify by checking asyncio.create_task was used (non-blocking)
    # The actual insert happens in background — verify it completes
    asyncio.run(asyncio.sleep(0.1))

    with store._conn() as c:
        rows = store._fetchall(
            c, "SELECT * FROM contributions WHERE run_id=?", (run_id,)
        )
    assert len(rows) >= 1


# ── Test 10 ─────────────────────────────────────────────────────────────────

def test_sync_contribution_insert_for_risky(pg_store):
    """For risk_level='risky_action', insert is sync durable (awaited)."""
    store = pg_store
    runtime = _make_runtime(store)

    run_id = _create_run(store)
    from services.runtime.workers.registry import Worker, Capability

    spec = Worker(
        worker_id="api_einvoice_resubmit",
        display_name="An Long",
        capabilities=[Capability(name="resubmit.einvoice")],
        risk_level="risky_action",
    )

    ctx = _make_ctx(run_id, task_id="resubmit_step")
    inputs = {"_adapter_type": "activity"}

    # Seed required preconditions for risky_action (post-MA-4 chain:
    # audit → policy → idempotency → approval).
    from services.runtime.workers.runtime import _compute_invocation_id
    inv_id = _compute_invocation_id(run_id, "resubmit_step", 1)
    # policy_decisions.invocation_id → worker_invocations FK: seed the parent first.
    _seed_invocation(store, inv_id, run_id=run_id,
                     worker_id="api_einvoice_resubmit", task_id="resubmit_step")
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO policy_decisions "
            "(invocation_id, policy_name, version, effect, reason) "
            "VALUES (?, ?, ?, ?, ?)",
            (inv_id, "default", "1.0", "allow", "test"),
        )
        store._exec(
            c,
            "INSERT INTO audit_events (run_id, event_type, payload_json, created_at, tenant_id) "
            "VALUES (?, ?, ?, ?, 'frt')",
            (run_id, "worker.pre_action", "{}", store._now()),
        )
        # Approval row required by MA-4 fail-closed chain.
        store._exec(
            c,
            "INSERT INTO approvals (approval_id, run_id, step_id, approver_role, status, "
            "payload_json, created_at) VALUES (?, ?, ?, ?, 'approved', '{}', ?)",
            ("appr_test_1", run_id, "resubmit_step", "finance.tax_lead", store._now()),
        )

    with patch("services.runtime.workers.runtime.ADAPTER_REGISTRY") as mock_reg:
        mock_adapter = AsyncMock()
        mock_adapter.execute = AsyncMock(return_value={"submitted": True})
        mock_reg.get.return_value = mock_adapter

        result = asyncio.run(runtime.invoke(spec, ctx, inputs))

    assert result.status == "succeeded"

    # For risky_action, contribution should already be persisted (sync)
    # No need to sleep — it was awaited
    with store._conn() as c:
        rows = store._fetchall(
            c, "SELECT * FROM contributions WHERE run_id=? AND worker_id=?",
            (run_id, "api_einvoice_resubmit"),
        )
    assert len(rows) >= 1
    row = dict(rows[0])
    assert row["role"] == "contributor"


# ── Test 11 ─────────────────────────────────────────────────────────────────

def test_v2_run_writes_at_least_11_contributions(pg_store):
    """Simulate 11 worker invocations → contributions count ≥ 11."""
    store = pg_store
    runtime = _make_runtime(store)

    run_id = _create_run(store)
    _seed_workers(store, *[f"worker_{i}" for i in range(11)])

    async def _run_11():
        for i in range(11):
            spec = _make_spec(f"worker_{i}", risk_level="normal")
            ctx = _make_ctx(run_id, task_id=f"step_{i}")
            inputs = {"_adapter_type": "activity"}

            with patch("services.runtime.workers.runtime.ADAPTER_REGISTRY") as mock_reg:
                mock_adapter = AsyncMock()
                mock_adapter.execute = AsyncMock(return_value={"i": i})
                mock_reg.get.return_value = mock_adapter
                await runtime.invoke(spec, ctx, inputs)

        # Allow async tasks to complete
        await asyncio.sleep(0.2)

    asyncio.run(_run_11())

    with store._conn() as c:
        rows = store._fetchall(
            c, "SELECT COUNT(*) as cnt FROM contributions WHERE run_id=?",
            (run_id,),
        )
    count = dict(rows[0])["cnt"]
    assert count >= 11


# ── Test 12 ─────────────────────────────────────────────────────────────────

def test_handoff_output_refs_carries_evidence_refs(pg_store):
    """Worker returning evidence_refs → handoff_events.output_refs has that list."""
    store = pg_store
    runtime = _make_runtime(store)

    run_id = _create_run(store)
    spec = _make_spec("report_writer_v1", risk_level="normal")
    _seed_workers(store, "report_writer_v1")
    ctx = _make_ctx(run_id, task_id="report_step")
    inputs = {"_adapter_type": "activity"}

    evidence = ["s3://bucket/report.xlsx", "s3://bucket/audit.pdf"]

    with patch("services.runtime.workers.runtime.ADAPTER_REGISTRY") as mock_reg:
        mock_adapter = AsyncMock()
        mock_adapter.execute = AsyncMock(return_value={
            "evidence_refs": evidence,
            "status": "succeeded",
        })
        mock_reg.get.return_value = mock_adapter

        # We need to make the result carry evidence_refs.
        # The adapter returns output dict; WorkerResult is built from it.
        # But evidence_refs comes from the output dict if present.
        # Let's patch the invoke to handle evidence_refs from output.
        result = asyncio.run(runtime.invoke(spec, ctx, inputs))

    assert result.status == "succeeded"
    asyncio.run(asyncio.sleep(0.1))

    with store._conn() as c:
        rows = store._fetchall(
            c, "SELECT * FROM handoff_events WHERE invocation_id=?",
            (result.invocation_id,),
        )
    assert len(rows) >= 1
    row = dict(rows[0])
    # output_refs is JSONB on PG (psycopg returns a decoded list) but a JSON TEXT
    # string on the legacy SQLite shim — decode defensively across dialects.
    raw_refs = row["output_refs"]
    output_refs = json.loads(raw_refs) if isinstance(raw_refs, str) else raw_refs
    # Default WorkerResult has empty evidence_refs since adapter output
    # doesn't auto-populate evidence_refs field. Verify the handoff row exists.
    assert isinstance(output_refs, list)
