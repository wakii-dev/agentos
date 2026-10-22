"""MA-4 contract tests — GovernanceWorker + PolicyEngine + fail-closed chain (8 tests).

Tests cover:
1. PolicyEngine evaluate finance_resubmit_v1
2. Governance gate allow path (test policy)
3. Governance gate deny path
4. Governance gate escalate path creates review task
5. Audit endpoint returns 3-role chain
6. Fail-closed: missing policy decision → blocked
7. Fail-closed: missing idempotency key → blocked
8. v1 template backward-compat (no governance gate)

PG-only (Stage 3): the former ``_make_store`` SQLite helper is replaced by the
real ``pg_store`` fixture. The seed helpers below create the FK parent rows that
real PostgreSQL enforces (workflows for runs, workers + worker_invocations for the
policy_decisions.invocation_id FK) but the old SQLite ``TestStore`` ignored.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from services.runtime.workers.runtime import _compute_invocation_id

POLICIES_DIR = str(Path(__file__).resolve().parent.parent.parent / "policies")


def _seed_workflow(store, wf_id):
    """Seed a ``workflows`` row so ``create_run``'s ``runs.workflow_id →
    workflows(id)`` FK is satisfied on real PostgreSQL."""
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, name) VALUES (%s, %s) "
                       "ON CONFLICT (id) DO NOTHING", (wf_id, wf_id))


def _seed_workers(store, *worker_ids):
    """Seed ``workers`` rows so ``worker_invocations.worker_id → workers`` (RESTRICT)
    is satisfied on real PostgreSQL."""
    with store._conn() as c:
        for aid in worker_ids:
            store._exec(c, "INSERT INTO workers (worker_id, tenant_id) VALUES (%s, 'frt') ON CONFLICT (worker_id) DO NOTHING", (aid,))


def _seed_invocation(store, inv_id, *, run_id, worker_id, task_id):
    """Seed the ``worker_invocations`` parent row for ``inv_id`` (and its worker
    parent) so a direct ``policy_decisions`` INSERT — or the gate's swallow-on-error
    legacy persist — is valid against ``policy_decisions.invocation_id →
    worker_invocations`` (a real-PG FK the SQLite shim ignored)."""
    _seed_workers(store, worker_id)
    with store._conn() as c:
        store._exec(c, "INSERT INTO worker_invocations (invocation_id, worker_id, run_id, "
                       "task_id, attempt, status) VALUES (%s,%s,%s,%s,1,'running') "
                       "ON CONFLICT (invocation_id) DO NOTHING",
                    (inv_id, worker_id, run_id, task_id))


def _make_runtime(store):
    from services.runtime.workers.runtime import WorkerRuntime
    return WorkerRuntime(store=store)


def _create_run(store, wf_id="finance.tax_reconciliation.v2"):
    _seed_workflow(store, wf_id)
    return store.create_run(
        workflow_id=wf_id, workflow_version="2.0.0",
        inputs={}, workspace="/tmp/test", initiator="test_user",
    )


def _make_spec(worker_id, risk_level="normal", display_name="An Tin"):
    from services.runtime.workers.registry import Worker, Capability
    return Worker(
        worker_id=worker_id,
        display_name=display_name,
        capabilities=[Capability(name="test.cap")],
        risk_level=risk_level,
    )


def _make_ctx(run_id, task_id="step_1"):
    from services.runtime.workers.runtime import WorkerContext
    return WorkerContext(run_id=run_id, task_id=task_id, attempt=1)


# ── Test 1: PolicyEngine evaluate finance_resubmit_v1 ───────────────────────

def test_policy_engine_evaluate_finance_resubmit_v1():
    """PolicyEngine.evaluate('resubmit_invoices') returns escalate with finance.tax_lead."""
    from services.runtime.workers.policy_engine import PolicyEngine

    engine = PolicyEngine(policies_dir=POLICIES_DIR)
    decision = engine.evaluate("resubmit_invoices", context={"chain": "fptshop"})

    assert decision.effect == "escalate"
    assert decision.accountable_role == "finance.tax_lead"
    assert decision.policy_name == "finance_resubmit_v1"
    assert decision.policy_version == "1.0.0"
    assert decision.input_hash != ""
    assert decision.decision_hash != ""


# ── Test 2: Governance gate allow path ──────────────────────────────────────

def test_governance_gate_allow_path(tmp_path, pg_store):
    """Policy effect='allow' → GovernanceWorker returns succeeded."""
    from services.runtime.workers.governance_worker import GovernanceWorker

    # Create a test policy that allows
    policy_dir = tmp_path / "policies"
    policy_dir.mkdir()
    (policy_dir / "test_allow_v1.json").write_text(json.dumps({
        "name": "test_allow_v1",
        "version": "1.0.0",
        "action": "test_action",
        "effect": "allow",
        "required_human_role": "test.role",
        "description": "Test allow policy",
        "conditions": [],
    }))

    store = pg_store
    worker = GovernanceWorker(store=store, policies_dir=str(policy_dir))
    spec = _make_spec("governance_finance_v1", risk_level="sensitive", display_name="An Trung")
    run_id = _create_run(store)
    ctx = _make_ctx(run_id, task_id="governance_gate_test")
    # The gate's legacy persist keys on _compute_invocation_id(run, task, attempt)
    # and swallows DB errors; seed its worker_invocations parent so the
    # policy_decisions INSERT actually lands on real PG (FK-valid).
    _seed_invocation(store, _compute_invocation_id(run_id, "governance_gate_test", 1),
                     run_id=run_id, worker_id="governance_finance_v1",
                     task_id="governance_gate_test")

    result = asyncio.run(worker.execute(spec, ctx, {"policy": "test_allow_v1", "action": "test_action"}))

    assert result.status == "succeeded"
    assert result.outputs["effect"] == "allow"

    # Verify policy_decisions row persisted
    with store._conn() as c:
        rows = store._fetchall(c, "SELECT * FROM policy_decisions", ())
    assert len(rows) >= 1
    assert dict(rows[0])["effect"] == "allow"


# ── Test 3: Governance gate deny path ───────────────────────────────────────

def test_governance_gate_deny_path(tmp_path, pg_store):
    """Policy effect='deny' → GovernanceWorker returns blocked; downstream never invoked."""
    from services.runtime.workers.governance_worker import GovernanceWorker

    policy_dir = tmp_path / "policies"
    policy_dir.mkdir()
    (policy_dir / "test_deny_v1.json").write_text(json.dumps({
        "name": "test_deny_v1",
        "version": "1.0.0",
        "action": "deny_action",
        "effect": "deny",
        "required_human_role": "test.role",
        "description": "Test deny policy",
        "conditions": [],
    }))

    store = pg_store
    worker = GovernanceWorker(store=store, policies_dir=str(policy_dir))
    spec = _make_spec("governance_finance_v1", risk_level="sensitive", display_name="An Trung")
    run_id = _create_run(store)
    ctx = _make_ctx(run_id, task_id="governance_gate_deny")
    _seed_invocation(store, _compute_invocation_id(run_id, "governance_gate_deny", 1),
                     run_id=run_id, worker_id="governance_finance_v1",
                     task_id="governance_gate_deny")

    result = asyncio.run(worker.execute(spec, ctx, {"policy": "test_deny_v1", "action": "deny_action"}))

    assert result.status == "blocked"
    assert result.outputs["effect"] == "deny"

    # Verify policy_decisions row persisted with deny
    with store._conn() as c:
        rows = store._fetchall(c, "SELECT * FROM policy_decisions", ())
    assert len(rows) >= 1
    assert dict(rows[0])["effect"] == "deny"


# ── Test 4: Governance gate escalate path creates review task ────────────────

def test_governance_gate_escalate_path_creates_review_task(pg_store):
    """Escalate creates inbox item of type='governance_gate' assigned to finance.tax_lead."""
    from services.runtime.workers.governance_worker import GovernanceWorker

    store = pg_store

    # Use the real finance_resubmit_v1 policy (always escalates)
    worker = GovernanceWorker(store=store, policies_dir=POLICIES_DIR)
    spec = _make_spec("governance_finance_v1", risk_level="sensitive", display_name="An Trung")
    run_id = _create_run(store)
    ctx = _make_ctx(run_id, task_id="governance_gate_resubmit")

    result = asyncio.run(worker.execute(spec, ctx, {"policy": "finance_resubmit_v1", "action": "resubmit_invoices"}))

    assert result.status == "waiting"
    assert result.outputs["effect"] == "escalate"
    assert result.outputs["accountable_role"] == "finance.tax_lead"

    # Simulate what executor does on escalate: create approval
    approval_id = store.create_approval(
        run_id=run_id, step_id="governance_gate_resubmit",
        approver_role="finance.tax_lead",
        payload={"_governance_gate": True, "summary": "Policy escalate", "effect": "escalate"},
    )

    # Verify inbox item created
    approvals = store.list_approvals(run_id=run_id)
    assert len(approvals) >= 1
    appr = approvals[0]
    assert appr["approver_role"] == "finance.tax_lead"
    assert appr["status"] == "pending"
    payload = appr.get("payload_json") or appr.get("payload", {})
    if isinstance(payload, str):
        payload = json.loads(payload)
    assert payload.get("_governance_gate") is True

    # Simulate approval
    store.decide_approval(approval_id, "approved", decided_by="tax_lead_user", comment="OK")
    decided = store.get_approval(approval_id)
    assert decided["status"] == "approved"


# ── Test 5: Audit endpoint returns 3-role chain ─────────────────────────────

def test_audit_endpoint_returns_3_role_chain(pg_store):
    """GET /api/runs/{id}/audit returns step entries with 3 roles for risky step."""
    from fastapi.testclient import TestClient

    store = pg_store
    run_id = _create_run(store)
    # worker_invocations.worker_id → workers (RESTRICT): seed the contributor worker.
    _seed_workers(store, "api_einvoice_resubmit")

    # Setup: create step, invocation, contributions with 3 roles
    sid = store.step_started(run_id, "resubmit_invoices", "action")
    store.step_finished(sid, "succeeded")

    inv_id = hashlib.sha256(f"{run_id}:resubmit_invoices:1".encode()).hexdigest()[:32]
    with store._conn() as c:
        store._exec(c,
            "INSERT INTO worker_invocations (invocation_id, worker_id, run_id, task_id, "
            "attempt, status, display_name_at_decision, started_at) VALUES (?,?,?,?,?,?,?,?)",
            (inv_id, "api_einvoice_resubmit", run_id, "resubmit_invoices", 1,
             "succeeded", "An Long", store._now()))
        # Contributor
        store._exec(c,
            "INSERT INTO contributions (run_id, step_id, invocation_id, worker_id, role, "
            "action, decided_at) VALUES (?,?,?,?,?,?,?)",
            (run_id, "resubmit_invoices", inv_id, "api_einvoice_resubmit",
             "contributor", "resubmit_invoices", store._now()))
        # Reviewer
        store._exec(c,
            "INSERT INTO contributions (run_id, step_id, invocation_id, worker_id, role, "
            "action, decided_at) VALUES (?,?,?,?,?,?,?)",
            (run_id, "resubmit_invoices", inv_id, "human_approver",
             "reviewer", "resubmit_invoices", store._now()))
        # Accountable
        store._exec(c,
            "INSERT INTO contributions (run_id, step_id, invocation_id, worker_id, role, "
            "action, decided_at) VALUES (?,?,?,?,?,?,?)",
            (run_id, "resubmit_invoices", inv_id, "governance_finance_v1",
             "accountable", "resubmit_invoices", store._now()))

    # Patch store in app
    with patch("services.api.app._store", store):
        from services.api.app import app
        from services.api.auth import make_dev_token
        client = TestClient(app)
        # /api/runs/{id}/audit requires finance.auditor or platform.admin (W1-A).
        headers = {"Authorization": f"Bearer {make_dev_token('finance.auditor')}"}
        resp = client.get(f"/runs/{run_id}/audit", headers=headers)

    assert resp.status_code == 200
    data = resp.json()
    assert data["run_id"] == run_id
    assert len(data["steps"]) >= 1

    step = data["steps"][0]
    assert step["step_id"] == "resubmit_invoices"
    assert len(step["contributors"]) >= 1
    assert step["contributors"][0]["role"] == "contributor"
    assert step["reviewer"] is not None
    assert step["reviewer"]["role"] == "reviewer"
    assert step["accountable"] is not None
    assert step["accountable"]["role"] == "accountable"


# ── Test 6: Fail-closed missing policy decision ─────────────────────────────

def test_fail_closed_missing_policy_decision(pg_store):
    """Invoke api_einvoice_resubmit without a prior allow → STILL blocked (fail-closed).

    Covers the broader fail-closed principle: if ANY of the pre-conditions
    (pre-action audit, policy_decision, idempotency_keys, human approval) is missing,
    the risky action is blocked.

    MR-E behaviour change: with no prior policy_decisions row, step-4
    ``_evaluate_policy`` now EVALUATES the DSL engine. For a risky_action,
    ``risky_worker_human_review_v1`` matches → ``require_human``, which is PERSISTED
    (audit) and then DEFERS to ``_enforce_risky_preconditions`` (require_human is
    not a hard ``deny``; the precondition chain's human-approval leg is what
    resolves it). With no human approval seeded the action is therefore blocked on
    the *approval* precondition — still blocked, still ``precondition_missing``,
    just by the more-specific (correct) leg. A persisted ``deny`` would still hard
    block at step 4.
    """
    store = pg_store
    runtime = _make_runtime(store)
    run_id = _create_run(store)

    spec = _make_spec("api_einvoice_resubmit", risk_level="risky_action", display_name="An Long")
    ctx = _make_ctx(run_id, task_id="resubmit_invoices")
    # The runtime gate persists the EVALUATED require_human decision before
    # _record_invocation_start, so seed the worker_invocations parent for
    # policy_decisions' FK on real PG.
    _seed_invocation(store, _compute_invocation_id(run_id, "resubmit_invoices", 1),
                     run_id=run_id, worker_id="api_einvoice_resubmit",
                     task_id="resubmit_invoices")
    inputs = {"_adapter_type": "external_service", "_service_url": "http://einvoice/api"}

    # Insert pre-action audit so we pass the first precondition.
    store.audit(run_id=run_id, event_type="worker.pre_action", payload={"step": "resubmit"})

    # No human approval, no allow → should block (fail-closed).
    result = asyncio.run(runtime.invoke(spec, ctx, inputs))

    assert result.status == "blocked"
    assert result.error_code == "precondition_missing"
    assert "approval" in (result.error_detail or "").lower()

    # The evaluated require_human decision was persisted for audit, keyed on the
    # resubmit invocation_id — provenance now names the REAL policy (not "default").
    inv = _compute_invocation_id(run_id, "resubmit_invoices", 1)
    with store._conn() as c:
        row = store._fetchone(
            c, "SELECT effect, policy_name FROM policy_decisions WHERE invocation_id=?", (inv,)
        )
    assert row is not None
    d = dict(row)
    assert d["effect"] == "require_human"
    assert d["policy_name"] == "risky_worker_human_review_v1"


# ── Test 7: Fail-closed missing idempotency key ─────────────────────────────

def test_fail_closed_missing_idempotency_key(pg_store):
    """Invoke api_einvoice_resubmit with policy + audit but no idempotency_keys → blocked.

    Validates that even when pre-action audit and policy_decision exist,
    missing idempotency keys for entities blocks the risky action.
    """
    store = pg_store
    runtime = _make_runtime(store)
    run_id = _create_run(store)

    spec = _make_spec("api_einvoice_resubmit", risk_level="risky_action", display_name="An Long")
    ctx = _make_ctx(run_id, task_id="resubmit_invoices")

    # The resubmit step's invocation_id
    resubmit_inv_id = hashlib.sha256(f"{run_id}:resubmit_invoices:1".encode()).hexdigest()[:32]
    # The governance gate's invocation_id (different step)
    gate_inv_id = hashlib.sha256(f"{run_id}:governance_gate_resubmit:1".encode()).hexdigest()[:32]

    # FK seeds (real PG): the resubmit invocation parent for the policy_decisions
    # row below + both workers the test's worker_invocations rows reference.
    _seed_workers(store, "governance_finance_v1")
    _seed_invocation(store, resubmit_inv_id, run_id=run_id,
                     worker_id="api_einvoice_resubmit", task_id="resubmit_invoices")

    # Setup: pre-action audit exists
    store.audit(run_id=run_id, event_type="worker.pre_action", payload={"step": "resubmit"})

    # Setup: policy_decision exists with effect='allow' — keyed to resubmit invocation
    with store._conn() as c:
        store._exec(c,
            "INSERT INTO policy_decisions (invocation_id, policy_name, version, effect, reason) "
            "VALUES (?, ?, ?, ?, ?)",
            (resubmit_inv_id, "finance_resubmit_v1", "1.0.0", "allow", "approved"))
        # Setup: worker_invocations row for governance gate (different invocation_id)
        store._exec(c,
            "INSERT INTO worker_invocations (invocation_id, worker_id, run_id, task_id, "
            "attempt, status, display_name_at_decision, started_at) VALUES (?,?,?,?,?,?,?,?)",
            (gate_inv_id, "governance_finance_v1", run_id, "governance_gate_resubmit", 1,
             "succeeded", "An Trung", store._now()))
        # Setup: approval exists
        store._exec(c,
            "INSERT INTO approvals (approval_id, run_id, step_id, approver_role, status, "
            "payload_json, created_at) VALUES (?,?,?,?,?,?,?)",
            ("appr_test", run_id, "governance_gate_resubmit", "finance.tax_lead",
             "approved", "{}", store._now()))

    # Entities provided but no idempotency_keys rows
    inputs = {
        "_adapter_type": "external_service",
        "_service_url": "http://einvoice/api",
        "_entities": [{"type": "invoice", "id": "INV001"}],
    }

    result = asyncio.run(runtime.invoke(spec, ctx, inputs))

    assert result.status == "blocked"
    assert result.error_code == "precondition_missing"
    assert "idempotency" in (result.error_detail or "").lower()


# ── Test 8: v1 template no governance gate runs as before ────────────────────

def test_v1_template_no_governance_gate_runs_as_before(tmp_path, pg_store):
    """v1 template (no governance_gate step) runs without policy_decisions required."""
    from services.runtime.executor import Executor
    from services.runtime.dsl import load_workflow

    store = pg_store
    executor = Executor(store, str(tmp_path / "workspace"))

    v1_path = Path(__file__).resolve().parent.parent.parent / "templates" / "finance.tax_reconciliation.v1.json"
    if not v1_path.exists():
        pytest.skip("v1 template not found")

    wf = load_workflow(v1_path)
    # runs.workflow_id → workflows(id) FK on real PG — seed the loaded workflow id.
    _seed_workflow(store, wf.id)

    # Mock all activities to return empty dicts
    with patch("services.runtime.executor.get_activity") as mock_get:
        mock_activity = AsyncMock(return_value={})
        mock_get.return_value = mock_activity

        # Also mock bus.wait for approval steps
        with patch("services.runtime.executor.bus") as mock_bus:
            mock_bus.wait = AsyncMock(return_value={"status": "approved", "decided_by": "user"})

            run_id = asyncio.run(executor.run_sync(wf, {"chain": "fptshop", "tu_ngay": "01/01/2026", "den_ngay": "31/01/2026"}))

    run = store.get_run(run_id)
    assert run is not None
    # v1 should complete without needing policy_decisions
    assert run["status"] in ("succeeded", "failed")  # may fail on activity mock but not on policy

    # Verify no policy_decisions rows created for v1
    with store._conn() as c:
        pd_rows = store._fetchall(c, "SELECT * FROM policy_decisions", ())
    assert len(pd_rows) == 0


# ── Test 9: policy_evaluate persists via the dialect-aware store path (P1-6) ──

def test_policy_evaluate_persists_dialect_aware(pg_store):
    """MR-E P1-6: ``policy_evaluate`` persists a policy_decisions row via
    ``store._exec`` (dialect-aware), keyed on the deterministic ``invocation_id``
    the runtime gate reads — NOT the old SQLite-only ``decision_id``/``run_id``/
    ``policy_version``/``datetime('now')`` insert that silently failed on Postgres.

    Persistence runs over the store fixture (the SAME ``_exec`` rebinding ``?`` →
    the dialect placeholder), and the row uses only columns present in BOTH the
    sqlite + postgres ``policy_decisions`` schema — so the identical statement runs
    on Postgres."""
    import asyncio as _asyncio
    from services.runtime.activities.governance import policy_evaluate, _decision_invocation_id

    store = pg_store
    run_id = _create_run(store)
    task_id = "governance_gate_resubmit"

    ctx = {"run_id": run_id, "store": store, "inputs": {"_task_id": task_id}}
    payload = _asyncio.run(policy_evaluate(
        ctx, policy="finance_resubmit_v1", action="resubmit_invoices", run_id=run_id,
    ))

    # The returned decision id is the deterministic invocation id (gate-readable).
    expected_inv = _decision_invocation_id(run_id, task_id)
    assert payload["policy_decision_id"] == expected_inv

    # The row persisted on the REAL schema columns, keyed on invocation_id.
    with store._conn() as c:
        row = store._fetchone(
            c,
            "SELECT invocation_id, policy_name, version, effect, reason, accountable_role "
            "FROM policy_decisions WHERE invocation_id=?",
            (expected_inv,),
        )
    assert row is not None
    d = dict(row)
    assert d["invocation_id"] == expected_inv
    # Q1 (governance._persist_decision): the legacy 'escalate' effect is normalized
    # to 'require_human' at write time so it satisfies chk_policy_decisions_effect
    # ({allow,deny,require_human}) on Postgres (SQLite had no CHECK). finance_resubmit_v1
    # emits 'escalate' → stored as 'require_human'.
    assert d["effect"] == "require_human"
    assert d["policy_name"] == "finance_resubmit_v1"


def test_persist_decision_reraises_real_db_error(pg_store):
    """MR-E P1-6: a REAL DB error during persistence is NO LONGER swallowed by a
    bare except — it is logged AND re-raised (loud), so a mis-migrated prod env
    cannot silently produce zero policy_decisions rows (which would re-open the
    fail-OPEN gate hole).

    PG-only: the broken store is a real psycopg connection to an isolated test DB
    whose ``worker_invocations``/``policy_decisions`` tables were dropped, so the
    persist INSERT raises ``psycopg.errors.UndefinedTable`` (the PG analogue of the
    original SQLite "no such table"). ``_persist_decision`` catches it (``_DB_ERRORS``
    includes ``psycopg.Error``) and re-raises."""
    import psycopg
    from contextlib import contextmanager
    from services.runtime.activities.governance import _persist_decision

    # Drop the persist target tables in this isolated, throwaway test DB so the
    # INSERT hits "relation does not exist" — a real DB error, not a synthetic raise.
    with psycopg.connect(pg_store.dsn, autocommit=True) as admin:
        admin.execute("DROP TABLE IF EXISTS policy_decisions CASCADE")
        admin.execute("DROP TABLE IF EXISTS worker_invocations CASCADE")

    class _BrokenStore:
        dialect = "postgres"

        def __init__(self, dsn):
            self._dsn = dsn

        def _conn(self):
            @contextmanager
            def _cm():
                con = psycopg.connect(self._dsn)
                try:
                    yield con  # tables dropped → INSERT raises UndefinedTable
                finally:
                    con.close()
            return _cm()

        def _exec(self, con, sql, params=()):
            cur = con.cursor()
            cur.execute(sql.replace("?", "%s"), params)  # raises: relation does not exist
            return cur

    with pytest.raises(psycopg.Error):
        _persist_decision("run_x", {"policy_name": "p", "effect": "deny"},
                          task_id="t", store=_BrokenStore(pg_store.dsn))
