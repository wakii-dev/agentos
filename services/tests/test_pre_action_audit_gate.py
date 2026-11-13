"""W6 / OQ-3: the PRODUCTION ``worker.pre_action`` audit emitter + risky_action BLOCK
gate is enforced at PARITY on the dev :class:`Executor` and the prod Temporal engine.

Root cause this closes
----------------------
A ``risky_action`` worker (An Long ``resubmit.einvoice``; now An Đăng Bài
``publish.post``) MUST emit an ``worker.pre_action`` audit event BEFORE acting, and a
governance gate BLOCKS the side effect unless a human approval cleared the run. The
runtime precondition gate (``WorkerRuntime._enforce_risky_preconditions``) REQUIRES a
row of that audit type — but NOTHING wrote it in production (OQ-3), so a risky action
either dead-blocked forever (generic path) or ran UN-gated (the ai_generated /
interpreter path, which bypasses ``WorkerRuntime.invoke`` entirely).

The orchestration lane adds the single production writer:

  * ``workers.pre_action.evaluate_pre_action`` — the SHARED emit+gate both engines call
    (emits the ``worker.pre_action`` audit, then BLOCKS unless an ``approved`` approval
    row exists for the run);
  * the Temporal ``emit_pre_action_audit`` ``@activity.defn`` wraps it (DB I/O off the
    workflow sandbox); the workflow body calls it BEFORE dispatching a step the build
    stamped ``risky_action=True`` and BLOCKS on the verdict;
  * the dev ``Executor`` calls the SAME shared function in its ai_generated + generic
    branches before the step acts.

What this asserts
-----------------
(1) risky_action publish WITHOUT approval → BLOCKED (the protected side-effect step
    does NOT run) on the dev engine AND the real Temporal engine;
(2) the ``worker.pre_action`` audit row IS written (the production writer fired);
(3) risky_action publish WITH an approved approval → CLEARED (the action runs) on both
    engines;
(4) PARITY: the SAME definition yields the SAME block/clear outcome on both engines.

The publish step is modelled as a generic activity step carrying a ``capability`` that
resolves to a registered ``risky_action`` worker + the ``risky_action`` marker the build
stamps (so the gate fires) — the connector/persona itself is owned by other lanes and
referenced by behaviour only.
"""
from __future__ import annotations

import asyncio

import pytest

_RISKY_CAP = "publish.post"
_RISKY_WORKER = "an_dang_bai"


# ── Use the real risky_action publish persona (An Đăng Bài, publish.post) ──────
@pytest.fixture()
def risky_worker():
    """Register the marketing personas (idempotent) so the live registry resolves
    ``publish.post`` → ``an_dang_bai`` with ``risk_level='risky_action'`` — the exact
    persona the gate must enforce. Using the REAL persona (not a synthetic double)
    proves the orch lane gates the shipped An Đăng Bài off its registered marker.
    """
    from services.runtime.workers.registry import worker_registry
    from services.runtime.workers.bootstrap_marketing import register_marketing_workers

    register_marketing_workers(worker_registry)
    return {"capability": _RISKY_CAP, "worker_id": _RISKY_WORKER}


def _definition() -> dict:
    """A workflow whose publish step is risky_action (the build stamps the marker;
    here we stamp it directly) followed by a PROTECTED side-effect step. If the gate
    blocks, ``protected`` must NEVER run."""
    return {
        "id": "wf_pre_action_test",
        "name": "pre_action gate",
        "version": "1.0.0",
        "steps": [
            {
                "id": "publish",
                "type": "transform",
                "title": "An Đăng Bài — publish (risky)",
                "activity": "echo_publish",
                "capability": _RISKY_CAP,
                # The marker build_workflow_definition stamps from the registry — set
                # directly here so the gate fires without rebuilding the whole graph.
                "risky_action": True,
                "inputs": {},
            },
            {
                "id": "protected",
                "type": "transform",
                "title": "Protected downstream side effect",
                "activity": "echo_protected",
                "inputs": {},
                "depends_on": ["publish"],
            },
        ],
    }


def _pre_action_rows(store, run_id) -> int:
    from services.runtime.workers.pre_action import PRE_ACTION_EVENT_TYPE
    with store._conn() as c:
        rows = store._fetchall(
            c,
            "SELECT id FROM audit_events WHERE run_id=? AND event_type=?",
            (run_id, PRE_ACTION_EVENT_TYPE),
        )
    return len(rows or [])


def _seed_approval(store, run_id, status="approved"):
    """Create an approval row in the given terminal state for the run (the upstream
    approval/governance step would create this in a full team; here we seed it to
    isolate the pre_action gate's approval check)."""
    appr_id = store.create_approval(run_id, "approve_publish", "marketing.lead",
                                    {"summary": "approve the post"}, required_approvers=1)
    if status is not None:
        store.decide_approval(appr_id, status=status, decided_by="human1", comment=status)
    return appr_id


# ═══════════════════════════════════════════════════════════════════════════
# Dev Executor enforcement (in-process)
# ═══════════════════════════════════════════════════════════════════════════
async def _dev_run_async(tmp_path, *, approve: bool):
    from services.runtime.dsl import WorkflowDefinition
    from services.runtime.executor import Executor
    from services.runtime.store import Store
    from services.runtime.activities import REGISTRY
    from services.runtime.workers.worker_seed import seed_workers_to_db

    async def _echo_publish(ctx, **kwargs):
        return {"published": True}

    async def _echo_protected(ctx, **kwargs):
        return {"protected": "ran"}

    REGISTRY["echo_publish"] = _echo_publish
    REGISTRY["echo_protected"] = _echo_protected
    try:
        store = Store()
        # In prod the workers table is populated at APP BOOT (per-clone roster seed),
        # so the gate's _record_invocation_start (worker_invocations.worker_id ->
        # workers.worker_id FK) and its policy_decisions child FK both hold. This
        # harness uses Store() WITHOUT booting the app, so seed the roster here —
        # making the harness faithful to prod, not masking the gate.
        seed_workers_to_db(store)
        _seed_workflow(store, "wf_pre_action_test")  # PG: satisfy runs_workflow_id_fkey
        # Pre-create the run so the approval can be seeded BEFORE the publish step
        # runs (the gate reads it). Call ``_run`` directly against that run id —
        # ``run_sync`` would mint its own run, leaving no window to seed first.
        workspace = tmp_path / "ws"
        workspace.mkdir(parents=True, exist_ok=True)
        run_id = store.create_run(
            workflow_id="wf_pre_action_test", workflow_version="1.0.0",
            inputs={"chain": "fptshop"}, workspace=str(workspace),
            initiator="test")
        if approve:
            _seed_approval(store, run_id, "approved")
        executor = Executor(store, tmp_path / "ws")
        wf = WorkflowDefinition(**_definition())
        await executor._run(wf, {"chain": "fptshop"}, run_id, workspace, "test")
        return run_id, store
    finally:
        REGISTRY.pop("echo_publish", None)
        REGISTRY.pop("echo_protected", None)


def _dev_run(tmp_path, *, approve: bool):
    return asyncio.new_event_loop().run_until_complete(
        _dev_run_async(tmp_path, approve=approve))


def _protected_ran_dev(store, run_id) -> bool:
    steps = {s["step_id"]: s for s in store.list_steps(run_id)}
    p = steps.get("protected")
    return p is not None and p["status"] == "succeeded"


def test_dev_pre_action_blocks_without_approval(tmp_path, risky_worker):
    """Dev engine: a risky_action publish WITHOUT approval is BLOCKED — the protected
    side-effect step never runs — and the ``worker.pre_action`` audit IS emitted."""
    run_id, store = _dev_run(tmp_path, approve=False)
    assert not _protected_ran_dev(store, run_id), "protected ran despite a block"
    assert _pre_action_rows(store, run_id) >= 1, "pre_action audit was NOT emitted"
    # Terminal outcome: a missing-approval block is a HITL reject (run 'succeeded'
    # with rejected_step), NOT an engine 'failed' — parity with the Temporal branch.
    run = store.get_run(run_id)
    assert run["status"] == "succeeded", run
    assert (run.get("outputs") or {}).get("rejected_step") == "publish", run.get("outputs")


def test_dev_pre_action_clears_with_approval(tmp_path, risky_worker):
    """Dev engine: a risky_action publish WITH an approved approval CLEARS — the
    action runs and the protected step runs."""
    run_id, store = _dev_run(tmp_path, approve=True)
    assert _pre_action_rows(store, run_id) >= 1, "pre_action audit was NOT emitted"
    assert _protected_ran_dev(store, run_id), "protected did NOT run after clearance"


# ═══════════════════════════════════════════════════════════════════════════
# Temporal engine enforcement (real WorkflowEnvironment)
# ═══════════════════════════════════════════════════════════════════════════
async def _temporal_run(store, run_id, *, approve: bool):
    from temporalio import activity
    from temporalio.worker import Worker
    from temporalio.client import WorkflowFailureError
    from services.runtime.workflow import RunWorkflow, emit_pre_action_audit, set_run_status

    try:
        from temporalio.testing import WorkflowEnvironment
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"temporalio testing unavailable: {exc}")

    captured: dict = {"statuses": [], "protected_ran": False, "published_ran": False}

    @activity.defn(name="load_workflow_def")
    async def _load(workflow_def_id: str) -> dict:
        return _definition()

    @activity.defn(name="set_run_status")
    async def _srs(rid: str, status: str, outputs=None, error=None) -> dict:
        captured["statuses"].append(status)
        if outputs is not None:
            captured["final_outputs"] = outputs
        store.set_run_status(rid, status, outputs=outputs, error=error)
        return {"run_id": rid, "status": status}

    @activity.defn(name="echo_publish")
    async def _echo_publish(payload: dict) -> dict:
        captured["published_ran"] = True
        return {"published": True}

    @activity.defn(name="echo_protected")
    async def _echo_protected(payload: dict) -> dict:
        captured["protected_ran"] = True
        return {"protected": "ran"}

    if approve:
        _seed_approval(store, run_id, "approved")

    try:
        env = await WorkflowEnvironment.start_time_skipping()
    except Exception as exc:  # pragma: no cover - offline / binary unavailable
        pytest.skip(f"time-skipping Temporal test server unavailable: {exc}")

    raised = False
    async with env:
        async with Worker(
            env.client, task_queue="tq-preaction",
            workflows=[RunWorkflow],
            activities=[_load, _srs, _echo_publish, _echo_protected,
                        emit_pre_action_audit],
        ):
            handle = await env.client.start_workflow(
                RunWorkflow.run,
                args=[run_id, "wf_pre_action_test", {"chain": "fptshop"}],
                id=run_id, task_queue="tq-preaction",
            )
            try:
                await handle.result()
            except WorkflowFailureError as exc:
                raised = True
                captured.setdefault("error", str(getattr(exc, "cause", exc) or exc))
    captured["raised"] = raised
    return captured


def _seed_workflow(store, wf_id: str) -> None:
    """Seed the parent ``workflows`` row so the ``runs_workflow_id_fkey`` FK is
    satisfied on the PG-flip lane (PG enforces it; the legacy SQLite TestStore did
    not). Dialect-safe: ``store._exec`` converts the placeholder for BOTH PG and
    SQLite; ``ON CONFLICT (id) DO NOTHING`` is valid on both; status='active'
    satisfies the PG CHECK constraint."""
    with store._conn() as c:
        store._exec(
            c,
            "INSERT INTO workflows (id, name, status) VALUES (?, ?, ?) "
            "ON CONFLICT (id) DO NOTHING",
            (wf_id, wf_id, "published"),
        )


def _new_run(tmp_path):
    from services.runtime.store import Store
    store = Store()
    _seed_workflow(store, "wf_pre_action_test")  # PG flip: satisfy runs_workflow_id_fkey
    run_id = store.create_run(
        workflow_id="wf_pre_action_test", workflow_version="1.0.0",
        inputs={"chain": "fptshop"}, workspace=str(tmp_path / "ws"),
        initiator="test")
    return store, run_id


@pytest.mark.asyncio
async def test_temporal_pre_action_blocks_without_approval(tmp_path, risky_worker):
    """Temporal: a risky_action publish WITHOUT approval is BLOCKED — the publish
    activity + the protected step never run — and the pre_action audit IS emitted."""
    store, run_id = _new_run(tmp_path)
    cap = await _temporal_run(store, run_id, approve=False)
    assert not cap["raised"], cap.get("error")
    assert not cap["published_ran"], "publish side effect ran despite a block"
    assert not cap["protected_ran"], "protected step ran despite a block"
    assert _pre_action_rows(store, run_id) >= 1, "pre_action audit was NOT emitted"
    # Terminal: 'succeeded' with rejected_step (HITL block), parity with the dev branch.
    assert "succeeded" in cap["statuses"], cap["statuses"]
    assert (cap.get("final_outputs") or {}).get("rejected_step") == "publish", cap


@pytest.mark.asyncio
async def test_temporal_pre_action_clears_with_approval(tmp_path, risky_worker):
    """Temporal: a risky_action publish WITH an approved approval CLEARS — the publish
    activity + the protected step run; the pre_action audit IS emitted."""
    store, run_id = _new_run(tmp_path)
    cap = await _temporal_run(store, run_id, approve=True)
    assert not cap["raised"], cap.get("error")
    assert cap["published_ran"], "publish did NOT run after clearance"
    assert cap["protected_ran"], "protected did NOT run after clearance"
    assert _pre_action_rows(store, run_id) >= 1, "pre_action audit was NOT emitted"


# ═══════════════════════════════════════════════════════════════════════════
# PARITY — same definition, same block/clear on both engines
# ═══════════════════════════════════════════════════════════════════════════
@pytest.mark.asyncio
async def test_parity_pre_action_blocks_on_both_engines(tmp_path, risky_worker):
    """The SAME risky_action publish (no approval) BLOCKS the protected step on BOTH
    engines; the pre_action audit fires on both."""
    dev_run, dev_store = await _dev_run_async(tmp_path / "dev", approve=False)
    dev_blocked = (not _protected_ran_dev(dev_store, dev_run)
                   and _pre_action_rows(dev_store, dev_run) >= 1)

    t_store, t_run = _new_run(tmp_path / "tmp_t")
    cap = await _temporal_run(t_store, t_run, approve=False)
    temporal_blocked = (not cap["protected_ran"]
                        and _pre_action_rows(t_store, t_run) >= 1)

    assert dev_blocked and temporal_blocked, (
        f"pre_action block parity broken: dev_blocked={dev_blocked} "
        f"temporal_blocked={temporal_blocked}")


# ═══════════════════════════════════════════════════════════════════════════
# on_approve dispatch — the An Long LIVE-path shape (senior-review W6 follow-up).
# The risky side effect is dispatched from an approval step's on_approve branch
# (NOT a standalone step), so the standalone-step emitters never fire for it; the
# emit must happen in the dispatch branch itself. NO test self-insert of the
# audit row — the production writer must fire.
# ═══════════════════════════════════════════════════════════════════════════
def test_dev_on_approve_emits_pre_action_and_clears(tmp_path, risky_worker):
    """Dev engine: an APPROVED on_approve dispatch of a risky_action capability
    emits the worker.pre_action audit itself (production writer) so the risk
    gate's precondition chain clears and the side effect runs."""
    from pathlib import Path
    from unittest.mock import AsyncMock, patch

    from services.runtime import executor_governance
    from services.runtime.activities import REGISTRY
    from services.runtime.workers.worker_seed import seed_workers_to_db
    from services.runtime.dsl import ApprovalBranch, WorkflowStep
    from services.runtime.executor import ExecutionContext, Executor, RunStatus
    from services.runtime.store import Store

    ran = {"count": 0}

    async def _publish(ctx, **kwargs):
        ran["count"] += 1
        return {"published": True}

    REGISTRY["echo_publish"] = _publish
    try:
        store = Store()
        seed_workers_to_db(store)  # prod seeds the roster at boot; this harness does not
        _seed_workflow(store, "wf")  # PG: satisfy runs_workflow_id_fkey
        ex = Executor(store, tmp_path / "ws")
        run_id = store.create_run(workflow_id="wf", workflow_version="1.0.0",
                                  inputs={}, workspace=str(tmp_path / "ws"),
                                  initiator="test")
        step = WorkflowStep(
            id="publish_approval", type="approval",
            approver_role="marketing.publisher",
            payload={"summary": "approve the post"},
            on_approve=ApprovalBranch(
                activity="echo_publish", capability=_RISKY_CAP, inputs={}),
        )
        ctx = ExecutionContext(run_id=run_id, workspace=Path(tmp_path / "ws"),
                               store=store, inputs={}, vars={}, initiator="test")

        async def _decide(key):
            # Mirror the API: decide the approval row TERMINAL in the store
            # BEFORE releasing the bus wait (the pre_action evaluator reads it).
            appr = store.list_approvals(status="pending", run_id=run_id)[0]
            store.decide_approval(appr["approval_id"], status="approved",
                                  decided_by="human1", comment="ok")
            return {"status": "approved", "decided_by": "human1"}

        class _WF:
            approver_role = "marketing.publisher"

        with patch.object(executor_governance, "bus") as mock_bus:
            mock_bus.wait = AsyncMock(side_effect=_decide)
            out = asyncio.new_event_loop().run_until_complete(
                executor_governance.handle_approval(ex, _WF(), step, ctx, RunStatus))
        assert out["status"] == "approved"
        assert ran["count"] == 1, "approved on_approve side effect did not run"
        assert _pre_action_rows(store, run_id) >= 1, \
            "production pre_action writer did not fire on the on_approve path"
    finally:
        REGISTRY.pop("echo_publish", None)


@pytest.mark.asyncio
async def test_temporal_on_approve_emits_pre_action_and_clears(tmp_path, risky_worker):
    """Temporal (REAL sandboxed WorkflowEnvironment): the body's on_approve
    dispatch emits the worker.pre_action audit via the production
    ``emit_pre_action_audit`` activity BEFORE dispatching the approved side
    effect — no test self-insert; the worker-side precondition row exists."""
    from temporalio import activity
    from temporalio.worker import Worker

    from services.runtime.workflow import RunWorkflow, emit_pre_action_audit

    try:
        from temporalio.testing import WorkflowEnvironment
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"temporalio testing unavailable: {exc}")

    store, run_id = _new_run(tmp_path)
    # Production parity: a quorum-met / auto-approved approval is TERMINAL
    # 'approved' in the store BEFORE the on_approve dispatch (the API / the
    # governed-approval activity records it) — seed that state only.
    _seed_approval(store, run_id, "approved")

    captured = {"published_ran": False, "statuses": []}

    definition = {
        "id": "wf_pre_action_on_approve",
        "name": "on_approve pre_action",
        "version": "1.0.0",
        "steps": [
            {
                "id": "publish_approval",
                "type": "approval",
                "approver_role": "marketing.publisher",
                "payload": {"summary": "approve the post"},
                "on_approve": {"activity": "echo_publish",
                               "capability": _RISKY_CAP, "inputs": {}},
            },
        ],
    }

    @activity.defn(name="load_workflow_def")
    async def _load(workflow_def_id: str) -> dict:
        return definition

    @activity.defn(name="set_run_status")
    async def _srs(rid: str, status: str, outputs=None, error=None) -> dict:
        captured["statuses"].append(status)
        store.set_run_status(rid, status, outputs=outputs, error=error)
        return {"run_id": rid, "status": status}

    @activity.defn(name="record_governed_approval_step")
    async def _rec(rid: str, step_id: str, role: str, summary: str,
                   auto_skip: bool, amount=None, payload=None) -> dict:
        # Policy auto-approved (terminal already — the approved row was seeded
        # above, mirroring the production activity's own write).
        return {"approval_id": "appr_onapprove", "auto_skip": False,
                "auto_approved": True}

    @activity.defn(name="finish_approval_step")
    async def _fin(rid: str, step_id: str, status: str, result=None) -> dict:
        return {"ok": True}

    @activity.defn(name="echo_publish")
    async def _echo_publish(payload: dict) -> dict:
        captured["published_ran"] = True
        return {"published": True}

    try:
        env = await WorkflowEnvironment.start_time_skipping()
    except Exception as exc:  # pragma: no cover - offline / binary unavailable
        pytest.skip(f"time-skipping Temporal test server unavailable: {exc}")

    async with env:
        async with Worker(
            env.client, task_queue="tq-preaction-onapprove",
            workflows=[RunWorkflow],
            activities=[_load, _srs, _rec, _fin, _echo_publish,
                        emit_pre_action_audit],
        ):
            handle = await env.client.start_workflow(
                RunWorkflow.run,
                args=[run_id, "wf_pre_action_on_approve", {"chain": "fptshop"}],
                id=run_id, task_queue="tq-preaction-onapprove",
            )
            await handle.result()

    assert captured["published_ran"], "approved on_approve side effect did not run"
    assert _pre_action_rows(store, run_id) >= 1, \
        "production pre_action writer did not fire on the Temporal on_approve path"
