"""MR-E — per-worker RISK GATING wired + deny-by-default + cross-engine parity.

Spec: docs/specs/orchestration-core-prod-execution-fixes.html (MR-E, P1-1/P1-10/P1-6)

Covers:
  * P1-1 capability → risk: a step's declared ``capability`` resolves the REAL
    risk_level (sensitive/risky_action) instead of the workflow_runtime=normal
    fallback, so the policy gate actually fires.
  * Parity: the SHARED ``risk_gate`` (used by the dev Executor) and the worker's
    spec-resolution (``find_by_capability`` first) bind the SAME spec.
  * deny-by-default: a sensitive action with no prior decision is EVALUATED (never
    blind-allowed); a matching deny/escalate policy BLOCKS.
  * dev Executor enforces the gate identically to the Temporal worker.
"""
from __future__ import annotations

import asyncio
import os

import pytest

# PG-only harness: DB tests take the per-test-isolated ``pg_store`` fixture. No
# module-level AGENTOS_DB_URL pop (would unset the per-test PG clone at COLLECTION
# and break sibling app imports). ``import os`` is kept — used for _PG_URL below.


def _seed_workflow(store, wf_id="wf"):
    with store._conn() as c:
        store._exec(c, "INSERT INTO workflows (id, name) VALUES (%s, %s) "
                       "ON CONFLICT (id) DO NOTHING", (wf_id, wf_id))


def _seed_invocation(store, inv_id, *, run_id, worker_id, task_id):
    """Seed the workers + worker_invocations FK parents so the gate's policy_decisions
    write (policy_decisions.invocation_id → worker_invocations FK, enforced on PG) is
    valid. In the full invoke flow the invocation row is created as part of the run;
    these gate/executor tests drive the gate directly, so seed the parent the flow
    would otherwise provide."""
    with store._conn() as c:
        store._exec(c, "INSERT INTO workers (worker_id, tenant_id) VALUES (%s, 'frt') ON CONFLICT (worker_id) DO NOTHING", (worker_id,))
        store._exec(c, "INSERT INTO worker_invocations (invocation_id, worker_id, run_id, "
                       "task_id, attempt, status) VALUES (%s,%s,%s,%s,1,'running') "
                       "ON CONFLICT (invocation_id) DO NOTHING",
                    (inv_id, worker_id, run_id, task_id))


def _registry():
    from services.runtime.workers.registry import WorkerRegistry
    from services.runtime.workers.bootstrap_finance import register_finance_workers
    r = WorkerRegistry()
    register_finance_workers(r)
    return r


def _create_run(store, *, version="1.0"):
    """Seed the workflow FK parent + create a run (runs.workflow_id → workflows)."""
    _seed_workflow(store)
    return store.create_run(workflow_id="wf", workflow_version=version,
                            inputs={}, workspace="/tmp", initiator="u")


# ── P1-1: capability resolves the REAL spec/risk (not workflow_runtime) ──────

def test_capability_resolves_sensitive_spec():
    """A step's capability (``fetch.cqt``) resolves the sensitive
    ``automation_cqt_browser`` — NOT the workflow_runtime fallback (normal)."""
    from services.runtime.workers.risk_gate import resolve_spec
    r = _registry()
    spec = resolve_spec(r, capability="fetch.cqt", activity_name="fetch_cqt_sources")
    assert spec is not None
    assert spec.worker_id == "automation_cqt_browser"
    assert spec.risk_level == "sensitive"


def test_activity_name_alone_does_not_resolve_capability_step():
    """WITHOUT the capability, the activity name ``fetch_cqt_sources`` does NOT
    match any registered capability — this is the exact fallback-to-normal hole
    P1-1 closes (the worker would degrade to workflow_runtime=normal)."""
    from services.runtime.workers.risk_gate import resolve_spec
    r = _registry()
    spec = resolve_spec(r, capability=None, activity_name="fetch_cqt_sources")
    assert spec is None  # → caller treats as ungated/normal (the dead-gating bug)


def test_worker_capability_resolution_matches_risk_gate():
    """Parity: the worker resolves the spec via ``find_by_capability`` first; the
    shared risk_gate uses the SAME resolution — they bind the SAME worker."""
    from services.runtime.workers.risk_gate import resolve_spec
    r = _registry()
    for cap in ("fetch.cqt", "policy.evaluate", "resubmit.einvoice", "transform.cqt"):
        worker_spec = r.find_by_capability(cap)[0]
        gate_spec = resolve_spec(r, capability=cap, activity_name="some_activity")
        assert gate_spec is worker_spec


# ── deny-by-default via the shared gate (sensitive) ──────────────────────────

def test_gate_evaluates_sensitive_no_blind_allow(pg_store):
    """A sensitive step with no prior decision is EVALUATED; with no matching deny
    policy → allowed (gate returns None) AND records the evaluated decision."""
    from services.runtime.workers.risk_gate import resolve_spec_and_gate
    from services.runtime.workers.runtime import WorkerContext, _compute_invocation_id
    store = pg_store
    r = _registry()
    run_id = _create_run(store)
    ctx = WorkerContext(run_id=run_id, task_id="fetch_cqt", attempt=1)
    _seed_invocation(store, _compute_invocation_id(run_id, "fetch_cqt", 1),
                     run_id=run_id, worker_id="automation_cqt_browser", task_id="fetch_cqt")
    block = resolve_spec_and_gate(
        r, store, capability="fetch.cqt", activity_name="fetch_cqt_sources",
        ctx=ctx, inputs={},
    )
    assert block is None  # evaluated allow → proceed
    inv = _compute_invocation_id(run_id, "fetch_cqt", 1)
    with store._conn() as c:
        row = store._fetchone(c, "SELECT effect, reason FROM policy_decisions WHERE invocation_id=?", (inv,))
    assert row is not None
    d = dict(row)
    assert d["effect"] == "allow"
    assert d["reason"] != "auto-allow"  # real evaluation, not the old blind grant


def test_gate_blocks_high_value_sensitive(pg_store):
    """A sensitive step whose input trips ``high_value_approval_v1`` (amount>100M)
    is BLOCKED by the gate (deny)."""
    from services.runtime.workers.risk_gate import resolve_spec_and_gate
    from services.runtime.workers.runtime import WorkerContext, _compute_invocation_id
    store = pg_store
    r = _registry()
    run_id = _create_run(store)
    ctx = WorkerContext(run_id=run_id, task_id="fetch_cqt", attempt=1)
    _seed_invocation(store, _compute_invocation_id(run_id, "fetch_cqt", 1),
                     run_id=run_id, worker_id="automation_cqt_browser", task_id="fetch_cqt")
    block = resolve_spec_and_gate(
        r, store, capability="fetch.cqt", activity_name="fetch_cqt_sources",
        ctx=ctx, inputs={"amount": 200_000_000},
    )
    assert block is not None
    assert block.status == "blocked"
    assert block.error_code == "precondition_missing"


def test_gate_passes_normal_risk_untouched(pg_store):
    """A normal-risk step (``transform.cqt`` → transform_cqt_v1) is NOT gated."""
    from services.runtime.workers.risk_gate import resolve_spec_and_gate
    from services.runtime.workers.runtime import WorkerContext, _compute_invocation_id
    store = pg_store
    r = _registry()
    run_id = _create_run(store)
    ctx = WorkerContext(run_id=run_id, task_id="transform_cqt", attempt=1)
    block = resolve_spec_and_gate(
        r, store, capability="transform.cqt", activity_name="transform_cqt",
        ctx=ctx, inputs={},
    )
    assert block is None
    # normal-risk steps are not gated → no policy_decisions row written.
    inv = _compute_invocation_id(run_id, "transform_cqt", 1)
    with store._conn() as c:
        row = store._fetchone(c, "SELECT effect FROM policy_decisions WHERE invocation_id=?", (inv,))
    assert row is None


# ── P1-1-residual: declared-but-unresolved capability fails CLOSED ───────────

def test_declared_unresolved_capability_is_blocked(pg_store):
    """A step that DECLARES a capability resolving NO registered worker is BLOCKED
    (deny-by-default) — it can never silently downgrade to ungated workflow_runtime."""
    from services.runtime.workers.risk_gate import resolve_spec_and_gate
    from services.runtime.workers.runtime import WorkerContext
    store = pg_store
    r = _registry()
    run_id = _create_run(store)
    ctx = WorkerContext(run_id=run_id, task_id="ghost", attempt=1)
    block = resolve_spec_and_gate(
        r, store, capability="totally.unregistered.capability",
        activity_name="ghost_activity", ctx=ctx, inputs={},
    )
    assert block is not None
    assert block.status == "blocked"
    assert block.error_code == "capability_unresolved"


def test_no_declared_capability_does_not_overgate(pg_store):
    """A step with NO declared capability (pure orchestration / unregistered activity)
    still returns None — the fail-closed rule applies ONLY to a DECLARED capability,
    so normal orchestration steps are never over-gated."""
    from services.runtime.workers.risk_gate import resolve_spec_and_gate
    from services.runtime.workers.runtime import WorkerContext
    store = pg_store
    r = _registry()
    run_id = _create_run(store)
    ctx = WorkerContext(run_id=run_id, task_id="orch", attempt=1)
    block = resolve_spec_and_gate(
        r, store, capability=None, activity_name="some_unregistered_activity",
        ctx=ctx, inputs={},
    )
    assert block is None


def test_activate_rejects_step_declaring_unresolved_capability():
    """Activate-time gate (PRIMARY): a built definition whose step declares a
    capability that resolves no registered worker is GRAPH_INVALID — caught before it
    can reach a worker and fail closed."""
    from services.runtime.ai.activate_flow import _unresolved_capabilities
    # ai_generated steps carry no capability → no-op.
    assert _unresolved_capabilities(
        {"steps": [{"id": "s1", "type": "ai_generated"}]}) == []
    # a step declaring an unregistered capability is flagged.
    out = _unresolved_capabilities(
        {"steps": [{"id": "s1", "capability": "no.such.capability"}]})
    assert out == [("s1", "no.such.capability")]


# ── dev Executor enforces the gate (parity with the worker) ──────────────────

def test_dev_executor_blocks_high_value_sensitive_step(tmp_path, pg_store):
    """The in-process Executor runs the SAME gate: a sensitive step tripping a deny
    policy fails the step (fail-closed) — identical verdict to the Temporal worker
    (which gates via WorkerRuntime.invoke)."""
    from services.runtime.executor import Executor, ExecutionContext, RunStatus
    from services.runtime.dsl import WorkflowStep, WorkflowDefinition
    from services.runtime.activities import REGISTRY
    from pathlib import Path
    from services.runtime.workers.registry import worker_registry
    from services.runtime.workers.bootstrap_finance import register_finance_workers

    register_finance_workers(worker_registry)

    ran = {"count": 0}

    async def _fetch(ctx, **kwargs):
        ran["count"] += 1
        return {"ok": True}

    REGISTRY["fetch_cqt_sources"] = _fetch
    try:
        from services.runtime.workers.runtime import _compute_invocation_id
        store = pg_store
        ex = Executor(store=store, workspace_root=str(tmp_path / "ws"))
        run_id = _create_run(store)
        _seed_invocation(store, _compute_invocation_id(run_id, "fetch_cqt", 1),
                         run_id=run_id, worker_id="automation_cqt_browser", task_id="fetch_cqt")
        step = WorkflowStep(
            id="fetch_cqt", type="action", activity="fetch_cqt_sources",
            capability="fetch.cqt", inputs={"amount": 200_000_000},
        )
        ctx = ExecutionContext(run_id=run_id, workspace=Path(tmp_path / "ws"),
                               store=store, inputs={}, vars={"amount": 200_000_000},
                               initiator="u")
        with pytest.raises(PermissionError):
            asyncio.run(ex._run_step(WorkflowDefinition(id="wf", name="wf", steps=[step]), step, ctx))
        # The gate blocked BEFORE the activity ran (fail-closed).
        assert ran["count"] == 0
    finally:
        REGISTRY.pop("fetch_cqt_sources", None)


def test_dev_executor_runs_normal_sensitive_step(tmp_path, pg_store):
    """A sensitive step with no matching deny policy runs on the dev Executor (the
    gate evaluates → allow), so the legitimate fetch flow is NOT broken."""
    from services.runtime.executor import Executor, ExecutionContext
    from services.runtime.dsl import WorkflowStep, WorkflowDefinition
    from services.runtime.activities import REGISTRY
    from pathlib import Path
    from services.runtime.workers.registry import worker_registry
    from services.runtime.workers.bootstrap_finance import register_finance_workers

    register_finance_workers(worker_registry)

    ran = {"count": 0}

    async def _fetch(ctx, **kwargs):
        ran["count"] += 1
        return {"ok": True}

    REGISTRY["fetch_cqt_sources"] = _fetch
    try:
        from services.runtime.workers.runtime import _compute_invocation_id
        store = pg_store
        ex = Executor(store=store, workspace_root=str(tmp_path / "ws"))
        run_id = _create_run(store)
        _seed_invocation(store, _compute_invocation_id(run_id, "fetch_cqt", 1),
                         run_id=run_id, worker_id="automation_cqt_browser", task_id="fetch_cqt")
        step = WorkflowStep(
            id="fetch_cqt", type="action", activity="fetch_cqt_sources",
            capability="fetch.cqt", inputs={},
        )
        ctx = ExecutionContext(run_id=run_id, workspace=Path(tmp_path / "ws"),
                               store=store, inputs={}, vars={}, initiator="u")
        out = asyncio.run(ex._run_step(WorkflowDefinition(id="wf", name="wf", steps=[step]), step, ctx))
        assert ran["count"] == 1  # the sensitive fetch ran (evaluated allow)
        assert out == {"ok": True}
    finally:
        REGISTRY.pop("fetch_cqt_sources", None)


# ── P0: the on_approve risky_action dispatch is GATED on the dev Executor ─────
#
# The approval step's on_approve branch dispatches the roster's ONLY risky_action
# worker (api_einvoice_resubmit, capability resubmit.einvoice, activity
# resubmit_invoices — the live CQT-portal POST). Before MR-E P0 this dispatch
# bypassed the generic-branch gate entirely → the side effect ran un-governed.
# These two tests pin: (a) a missing-precondition risky_action is BLOCKED (the
# side effect does NOT run, fail-closed); (b) a fully-precondition'd run proceeds
# AND records a policy_decisions row keyed on the resubmit invocation_id.

from unittest.mock import AsyncMock, patch


def _approval_step_with_risky_on_approve():
    from services.runtime.dsl import WorkflowStep, ApprovalBranch
    return WorkflowStep(
        id="resubmit_approval", type="approval",
        approver_role="finance.approver",
        payload={"summary": "resubmit"},
        on_approve=ApprovalBranch(
            activity="resubmit_invoices", capability="resubmit.einvoice",
            inputs={"chain": "fptshop", "logic_result": {"total_flagged": 3}},
        ),
    )


def test_on_approve_risky_action_blocked_without_preconditions(tmp_path, pg_store):
    """A human approves, but the risky_action resubmit has NO satisfied
    preconditions (no pre-action audit / no human-approval precondition row) →
    the gate BLOCKS the on_approve dispatch (PermissionError) and the side effect
    NEVER runs. Fail-closed on the highest-risk path."""
    from services.runtime.executor import Executor, ExecutionContext, RunStatus
    from services.runtime.activities import REGISTRY
    from services.runtime import executor_governance
    from services.runtime.workers.registry import worker_registry
    from services.runtime.workers.bootstrap_finance import register_finance_workers
    from pathlib import Path

    register_finance_workers(worker_registry)
    ran = {"count": 0}

    async def _resubmit(ctx, **kwargs):
        ran["count"] += 1
        return {"submitted": True}

    REGISTRY["resubmit_invoices"] = _resubmit
    try:
        from services.runtime.workers.runtime import _compute_invocation_id
        store = pg_store
        ex = Executor(store=store, workspace_root=str(tmp_path / "ws"))
        run_id = _create_run(store, version="2.0")
        _seed_invocation(store, _compute_invocation_id(run_id, "resubmit_invoices", 1),
                         run_id=run_id, worker_id="api_einvoice_resubmit",
                         task_id="resubmit_invoices")
        step = _approval_step_with_risky_on_approve()
        ctx = ExecutionContext(run_id=run_id, workspace=Path(tmp_path / "ws"),
                               store=store, inputs={}, vars={"chain": "fptshop"},
                               initiator="u")
        # The human approves (mock the bus wait), but no risky preconditions exist.
        with patch.object(executor_governance, "bus") as mock_bus:
            mock_bus.wait = AsyncMock(return_value={"status": "approved", "decided_by": "u"})
            with pytest.raises(PermissionError):
                asyncio.run(executor_governance.handle_approval(ex, _WF(), step, ctx, RunStatus))
        # The gate blocked BEFORE the resubmit side effect ran (fail-closed).
        assert ran["count"] == 0
    finally:
        REGISTRY.pop("resubmit_invoices", None)


def test_on_approve_risky_action_runs_with_full_preconditions(tmp_path, pg_store):
    """With ALL risky_action preconditions satisfied (pre-action audit + a prior
    allow policy decision + the human approval), the gate clears and the resubmit
    side effect runs — AND a policy_decisions row is keyed on the resubmit's OWN
    invocation_id (the gate's audit invariant)."""
    from services.runtime.executor import Executor, ExecutionContext, RunStatus
    from services.runtime.activities import REGISTRY
    from services.runtime import executor_governance
    from services.runtime.workers.registry import worker_registry
    from services.runtime.workers.bootstrap_finance import register_finance_workers
    from services.runtime.workers.runtime import _compute_invocation_id
    from pathlib import Path

    register_finance_workers(worker_registry)
    ran = {"count": 0}

    async def _resubmit(ctx, **kwargs):
        ran["count"] += 1
        return {"submitted": True}

    REGISTRY["resubmit_invoices"] = _resubmit
    try:
        store = pg_store
        ex = Executor(store=store, workspace_root=str(tmp_path / "ws"))
        run_id = _create_run(store, version="2.0")
        # The gate keys the resubmit invocation on task_id = the activity name
        # (parity with the worker, whose _task_id defaults to the activity name).
        resubmit_inv = _compute_invocation_id(run_id, "resubmit_invoices", 1)
        # policy_decisions.invocation_id → worker_invocations FK: seed the parent
        # (the full invoke flow would create it) before the decision row below.
        _seed_invocation(store, resubmit_inv, run_id=run_id,
                         worker_id="api_einvoice_resubmit", task_id="resubmit_invoices")
        # Pre-action audit + a prior ALLOW decision + an approved approval satisfy
        # the full _enforce_risky_preconditions chain.
        store.audit(run_id=run_id, event_type="worker.pre_action", payload={"step": "resubmit"})
        with store._conn() as c:
            store._exec(
                c,
                "INSERT INTO policy_decisions (invocation_id, policy_name, version, effect, reason) "
                "VALUES (?, ?, ?, ?, ?)",
                (resubmit_inv, "finance_resubmit_v1", "1.0.0", "allow", "approved"),
            )
            store._exec(
                c,
                "INSERT INTO approvals (approval_id, run_id, step_id, approver_role, status, "
                "payload_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                ("appr_pre", run_id, "governance_gate_resubmit", "finance.tax_lead",
                 "approved", "{}", store._now()),
            )
        step = _approval_step_with_risky_on_approve()
        ctx = ExecutionContext(run_id=run_id, workspace=Path(tmp_path / "ws"),
                               store=store, inputs={}, vars={"chain": "fptshop"},
                               initiator="u")
        with patch.object(executor_governance, "bus") as mock_bus:
            mock_bus.wait = AsyncMock(return_value={"status": "approved", "decided_by": "u"})
            out = asyncio.run(executor_governance.handle_approval(ex, _WF(), step, ctx, RunStatus))
        assert ran["count"] == 1  # the resubmit ran (gate cleared)
        assert out["status"] == "approved"
        # A policy_decisions row exists keyed on the resubmit invocation_id (the
        # pre-seeded allow — the gate read it and cleared without re-persisting).
        with store._conn() as c:
            row = store._fetchone(
                c, "SELECT effect FROM policy_decisions WHERE invocation_id=?", (resubmit_inv,))
        assert row is not None
        assert dict(row)["effect"] == "allow"
    finally:
        REGISTRY.pop("resubmit_invoices", None)


class _WF:
    """Minimal workflow stub for handle_approval (only ``approver_role`` is read)."""
    approver_role = "finance.approver"


# ── P2: EXECUTED Postgres coverage for the P1-6 persistence fix ───────────────
#
# P1-6's root cause was Postgres-SPECIFIC (SQLite-only SQL silently swallowed →
# zero rows on prod). The SQLite tests above are dialect-aware but only EXECUTED
# against SQLite. This round-trips a _persist_decision row against a REAL
# Postgres (gated on AGENTOPS_TEST_PG_URL, mirroring
# test_migration_pg_integration.py) so a future PG-incompatible SQL change to the
# governance persistence path is regression-caught.

_PG_URL = os.environ.get("AGENTOPS_TEST_PG_URL")


@pytest.mark.skipif(
    not _PG_URL,
    reason="AGENTOPS_TEST_PG_URL not set — Postgres integration test skipped "
           "(dialect logic is covered by the SQLite tests above)",
)
def test_persist_decision_roundtrip_on_postgres(pg_store):
    """Round-trip governance._persist_decision against a real Postgres: insert via
    the dialect-aware store path, then SELECT back all 8 columns and assert
    decided_at auto-populated. Locks the exact dialect-correctness P1-6 fixed.

    PG-only (Stage 3): uses the fully-migrated ``pg_store`` clone (phase4c applied →
    the '__governance__' sentinel worker that _persist_decision seeds + the decided_at
    column + the effect CHECK all exist), replacing the former hand-built boot-only
    DB which lacked phase4c → no '__governance__' worker (FK) / no decided_at."""
    from services.runtime.activities.governance import _persist_decision

    store = pg_store
    # FK parent for create_run (runs.workflow_id → workflows).
    _seed_workflow(store)
    run_id = store.create_run(workflow_id="wf", workflow_version="2.0",
                              inputs={}, workspace="/tmp", initiator="u")
    payload = {
        "policy_name": "risky_worker_human_review_v1",
        "policy_version": "1.0.0",
        "effect": "require_human",
        "reason": "risky_action requires human review",
        "accountable_role": "platform.governance",
        "decision_hash": "deadbeef",
        "input_hash": "cafebabe",
    }
    inv = _persist_decision(run_id, payload, task_id="resubmit_invoices", store=store)
    with store._conn() as c:
        row = store._fetchone(
            c,
            "SELECT invocation_id, policy_name, version, effect, reason, "
            "accountable_role, decision_hash, input_hash, decided_at "
            "FROM policy_decisions WHERE invocation_id=?",
            (inv,),
        )
    assert row is not None
    d = dict(row)
    assert d["invocation_id"] == inv
    assert d["policy_name"] == "risky_worker_human_review_v1"
    assert d["version"] == "1.0.0"
    assert d["effect"] == "require_human"
    assert d["accountable_role"] == "platform.governance"
    assert d["decision_hash"] == "deadbeef"
    assert d["input_hash"] == "cafebabe"
    assert d["decided_at"] is not None  # DB default populated it
