"""MA-1 contract tests — Registry Binding (13 finance workers + validation)."""
from __future__ import annotations

import asyncio

import pytest


def _fresh_registry():
    """Create a fresh WorkerRegistry (no singleton state)."""
    from services.runtime.workers.registry import WorkerRegistry
    return WorkerRegistry()


def _seed_worker(store, worker_id, skill_type="action"):
    """Seed the workers FK parent (worker_invocations.worker_id → workers, RESTRICT)."""
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO workers (worker_id, tenant_id) VALUES (?, 'frt') ON CONFLICT (worker_id) DO NOTHING",
            (worker_id,),
        )


def _seed_workflow(store, wf_id):
    """Seed a workflows row so create_run's runs.workflow_id → workflows(id) FK
    is satisfied on real PostgreSQL."""
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO workflows (id, name) VALUES (?, ?) "
            "ON CONFLICT (id) DO NOTHING",
            (wf_id, wf_id),
        )


# ── Test 1 ──────────────────────────────────────────────────────────────────

def test_register_finance_workers_registers_14_total(tmp_path):
    """register_finance_workers seeds exactly 16 workers (15 system + Người duyệt;
    HR-07b AD-7 added the generic ``automation_portal_api``)."""
    from services.runtime.workers.bootstrap_finance import register_finance_workers
    registry = _fresh_registry()
    count = register_finance_workers(registry)
    assert count == 16
    assert len(registry.list_all()) == 16


# ── Test 2 ──────────────────────────────────────────────────────────────────

def test_capability_mapping_per_plan_section_3(tmp_path):
    """Each capability maps to the expected worker_id per plan §3."""
    from services.runtime.workers.bootstrap_finance import register_finance_workers
    registry = _fresh_registry()
    register_finance_workers(registry)

    expected = {
        "fetch.cqt": "automation_cqt_browser",
        "fetch.einvoice": "automation_einvoice_browser",
        "fetch.bi": "automation_bi_browser",
        "workflow.coordinate": "workflow_runtime_default",
        "transform.cqt": "transform_cqt_v1",
        "transform.bi": "transform_bi_v1",
        "detect.tax_anomalies": "detect_anomalies_v1",
        "reconcile.bi_cqt": "reconcile_bi_cqt_v1",
        "report.tax_excel": "report_writer_v1",
        "policy.evaluate": "governance_finance_v1",
        "resubmit.einvoice": "api_einvoice_resubmit",
        "approve.tax_resubmit": "human_approver",
    }
    for cap, worker_id in expected.items():
        results = registry.find_by_capability(cap)
        ids = [s.worker_id for s in results]
        assert worker_id in ids, f"Expected {worker_id} for capability '{cap}', got {ids}"


# ── Test 3 ──────────────────────────────────────────────────────────────────

def test_display_name_validation_rejects_ambiguous():
    """Ambiguous names An Bao / An Tue / An Dao are rejected."""
    from services.runtime.workers.registry import Worker, Capability

    registry = _fresh_registry()
    for name in ("An Bao", "An Tue", "An Dao"):
        with pytest.raises(ValueError, match="banned"):
            registry.register(Worker(
                worker_id=f"test_{name.lower().replace(' ', '_')}",
                capabilities=[Capability(name="test")],
                display_name=name,
            ))


# ── Test 4 ──────────────────────────────────────────────────────────────────

def test_display_name_validation_rejects_stale_names():
    """Stale names An Tam / An Phuc / An Bach / An Hung / An Loc are rejected."""
    from services.runtime.workers.registry import Worker, Capability

    registry = _fresh_registry()
    for name in ("An Tam", "An Phuc", "An Bach", "An Hung", "An Loc"):
        with pytest.raises(ValueError, match="banned"):
            registry.register(Worker(
                worker_id=f"test_{name.lower().replace(' ', '_')}",
                capabilities=[Capability(name="test")],
                display_name=name,
            ))


# ── Test 5 ──────────────────────────────────────────────────────────────────

def test_find_by_activity_fallback_for_v1():
    """v1 step name 'transform_cqt' resolves via find_by_activity."""
    from services.runtime.workers.bootstrap_finance import register_finance_workers
    registry = _fresh_registry()
    register_finance_workers(registry)

    # find_by_activity searches capabilities by name
    result = registry.find_by_activity("transform.cqt")
    assert result is not None
    assert result.worker_id == "transform_cqt_v1"


# ── Test 6 ──────────────────────────────────────────────────────────────────

def test_find_by_capability_works_for_v2():
    """find_by_capability('map.columns') returns both ai_mapping_worker and heuristic_mapping_worker."""
    from services.runtime.workers.bootstrap_finance import register_finance_workers
    registry = _fresh_registry()
    register_finance_workers(registry)

    results = registry.find_by_capability("map.columns")
    ids = {s.worker_id for s in results}
    assert "ai_mapping_worker" in ids
    assert "heuristic_mapping_worker" in ids
    assert len(results) >= 2


# ── Test 7 ──────────────────────────────────────────────────────────────────

def test_risk_level_assignment_per_worker():
    """Risk levels match plan: sensitive for governance/automation, risky_action for resubmit."""
    from services.runtime.workers.bootstrap_finance import register_finance_workers
    registry = _fresh_registry()
    register_finance_workers(registry)

    assert registry.lookup("governance_finance_v1").risk_level == "sensitive"
    assert registry.lookup("api_einvoice_resubmit").risk_level == "risky_action"
    assert registry.lookup("transform_cqt_v1").risk_level == "normal"
    assert registry.lookup("automation_cqt_browser").risk_level == "sensitive"
    assert registry.lookup("automation_einvoice_browser").risk_level == "sensitive"
    assert registry.lookup("automation_bi_browser").risk_level == "sensitive"


# ── Test 8 ──────────────────────────────────────────────────────────────────

def test_display_name_at_decision_immutable(pg_store):
    """display_name_at_decision snapshot is immutable after invocation persisted."""
    from services.runtime.workers.bootstrap_finance import register_finance_workers
    from services.runtime.workers.runtime import WorkerRuntime, WorkerContext
    from services.runtime.workers.registry import WorkerRegistry

    registry = _fresh_registry()
    register_finance_workers(registry)
    store = pg_store
    # FK parents: worker_invocations.worker_id → workers (RESTRICT) and
    # worker_invocations.run_id → runs (SET NULL) are enforced on PG.
    _seed_worker(store, "reconcile_bi_cqt_v1", skill_type="transform")
    _seed_workflow(store, "wf")
    run_id = store.create_run(workflow_id="wf", workflow_version="1.0",
                              inputs={}, workspace="/tmp", initiator="test")

    runtime = WorkerRuntime(store=store)
    spec = registry.lookup("reconcile_bi_cqt_v1")
    assert spec.display_name == "An Hoa"

    ctx = WorkerContext(run_id=run_id, task_id="task_01", attempt=1, workspace="/tmp")

    # Invoke — this persists the invocation row with display_name_at_decision
    result = asyncio.get_event_loop().run_until_complete(
        runtime.invoke(spec, ctx, {"_adapter_type": "activity", "_activity_name": "reconcile_bi_cqt_v1"})
    )

    # Read the persisted display_name_at_decision
    import hashlib
    invocation_id = hashlib.sha256(f"{run_id}:task_01:1".encode()).hexdigest()[:32]
    with store._conn() as c:
        row = store._fetchone(c, "SELECT display_name_at_decision FROM worker_invocations WHERE invocation_id=?", (invocation_id,))
    assert row is not None
    val = row["display_name_at_decision"] if isinstance(row, dict) else row[0]
    assert val == "An Hoa"

    # Now "rename" the worker in registry (simulate)
    spec_copy = registry.lookup("reconcile_bi_cqt_v1")
    # Direct mutation to simulate rename (registry allows overwrite)
    from services.runtime.workers.registry import Worker, Capability
    renamed = Worker(
        worker_id="reconcile_bi_cqt_v1",
        display_name="An Hoa Renamed",
        capabilities=[Capability(name="reconcile.bi_cqt")],
        owner_role="finance.tax_lead",
        version="1.0.0",
        risk_level="normal",
    )
    registry.register(renamed)

    # Re-read the invocation row — must still be "An Hoa"
    with store._conn() as c:
        row2 = store._fetchone(c, "SELECT display_name_at_decision FROM worker_invocations WHERE invocation_id=?", (invocation_id,))
    val2 = row2["display_name_at_decision"] if isinstance(row2, dict) else row2[0]
    assert val2 == "An Hoa"
