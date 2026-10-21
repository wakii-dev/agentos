"""MR-H / Hazard-3: the PRODUCTION Temporal engine ENFORCES a ``governance_gate``
step (deny → BLOCK; escalate/require_human → create an approval + await a human),
at PARITY with the in-process dev Executor.

Root cause this guards
----------------------
The Temporal workflow body used to have NO ``governance_gate`` branch: such a step
fell through to the generic activity branch which (on shipped templates) dispatched
``policy_evaluate`` — and ``policy_evaluate`` only RECORDS the PolicyDecision; the
workflow proceeded to the protected next step REGARDLESS of effect=deny/escalate.
Safety relied on a following ``approval`` step. MR-H makes the gate SELF-ENFORCING:

  * a new ``governance_decide`` ``@activity.defn`` runs ALL policy evaluation + DB
    writes (determinism: the workflow body never touches the DSL/DB), returning the
    EFFECT (allow/deny/escalate);
  * ``RunWorkflow.run`` gained an ``elif step_type == "governance_gate"`` branch
    (gated by ``workflow.patched("governance-gate-enforce-v1")``) that BLOCKS on
    deny, ESCALATES on escalate (reusing the governed approval-create +
    ``_await_terminal`` machinery), and proceeds on allow.

What this asserts
-----------------
(1) effect=deny → the run is BLOCKED (failed); the protected next step does NOT run;
(2) effect=escalate → the run goes AWAITING_APPROVAL and proceeds ONLY after approve
    (a terminal reject blocks the protected step);
(3) effect=allow → the run proceeds to the protected step;
(4) PARITY: the SAME governance_gate definition yields the SAME block/escalate/allow
    outcome on the dev Executor and the Temporal engine.

Policy resolution: both engines read the repo-root ``policies/`` dir (the same dir
``policy_evaluate``/``governance_decide`` use and the MA-4 tests pass). The test
drops two temp policy files (``mrh_deny_v1``, ``mrh_allow_v1``) into that dir with
teardown; escalate reuses the shipped ``finance_resubmit_v1`` (effect=escalate).
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

_SHIPPED_POLICIES_DIR = Path(__file__).resolve().parents[2] / "policies"


# ── Hermetic policy fixture (real PolicyEngine file resolution on BOTH engines) ─
@pytest.fixture()
def mrh_policies(tmp_path_factory, monkeypatch):
    """Build a PER-TEST policies dir (deny + allow + a copy of the shipped escalate
    policy) and point BOTH governance engines at it via ``AGENTOS_POLICIES_DIR``
    (the single config knob ``get_policies_dir`` reads). This is hermetic — no
    mutation of the shared repo-root ``policies/`` dir — so it is xdist-safe and
    cannot collide with ``test_ma4_governance`` running on another worker.

    The Temporal activities run inside the worker IN-PROCESS (the test-server is
    out-of-process but the activities execute in this Python process), so the
    monkeypatched env var is visible to ``get_policies_dir()`` on both engines."""
    pol_dir = tmp_path_factory.mktemp("mrh_policies")
    (pol_dir / "mrh_deny_v1.json").write_text(json.dumps({
        "name": "mrh_deny_v1", "version": "1.0.0", "action": "mrh_deny_action",
        "effect": "deny", "required_human_role": "finance.tax_lead",
        "description": "MR-H test deny policy", "conditions": [],
    }), encoding="utf-8")
    (pol_dir / "mrh_allow_v1.json").write_text(json.dumps({
        "name": "mrh_allow_v1", "version": "1.0.0", "action": "mrh_allow_action",
        "effect": "allow", "required_human_role": "",
        "description": "MR-H test allow policy", "conditions": [],
    }), encoding="utf-8")
    # Copy the shipped escalate policy so the escalate case resolves identically.
    shipped = _SHIPPED_POLICIES_DIR / "finance_resubmit_v1.json"
    (pol_dir / "finance_resubmit_v1.json").write_text(
        shipped.read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setenv("AGENTOS_POLICIES_DIR", str(pol_dir))
    return {"deny": "mrh_deny_action", "allow": "mrh_allow_action",
            "escalate": "resubmit_invoices"}


def _definition(action: str, policy: str, *, guard: str | None = None) -> dict:
    """A workflow with a governance_gate followed by a PROTECTED transform step.
    If the gate blocks, the protected step ``protected`` must NEVER run. When
    ``guard`` is given it is attached to the gate (MR-H P2 — a guard-false gate is
    SKIPPED, not escalated, so the protected step runs unblocked)."""
    gate: dict = {
        "id": "gate",
        "type": "governance_gate",
        "title": "Governance gate",
        "policy": policy,
        "action": action,
        "inputs": {"policy": policy, "action": action},
    }
    if guard is not None:
        gate["guard"] = guard
    return {
        "id": "wf_gov_gate_test",
        "name": "governance_gate enforcement",
        "version": "1.0.0",
        "steps": [
            gate,
            {
                "id": "protected",
                "type": "transform",
                "title": "Protected side effect",
                "activity": "echo_protected",
                "inputs": {},
                "depends_on": ["gate"],
            },
        ],
    }


# ═══════════════════════════════════════════════════════════════════════════
# Dev Executor enforcement (in-process)
# ═══════════════════════════════════════════════════════════════════════════
async def _dev_run_async(tmp_path, action: str, policy: str, *, approve=None, guard=None):
    """Run the definition through the REAL in-process Executor. ``approve`` (when
    set) drives a background approver that decides the escalated approval terminal
    once it appears. Returns (run_id, store)."""
    from services.runtime.dsl import WorkflowDefinition
    from services.runtime.executor import Executor
    from services.runtime.store import Store

    # PG-only harness (Stage 3): the legacy ``Store(str(tmp_path/"gov.db"))`` SQLite
    # path now RAISES — Store() reads AGENTOS_DB_URL = the per-worker PG DB the
    # autouse clone fixture resets per test, so this run is DB-isolated like _new_run.
    store = Store()
    awaiting = asyncio.Event()
    original_set_run_status = store.set_run_status

    def _set_run_status(run_id, status, outputs=None, error=None):
        result = original_set_run_status(run_id, status, outputs=outputs, error=error)
        if status == "awaiting_approval":
            awaiting.set()
        return result

    # Test seam on this Store instance only: observe the real state transition
    # instead of polling the database for an arbitrary number of event-loop turns.
    store.set_run_status = _set_run_status
    wf = WorkflowDefinition(**_definition(action, policy, guard=guard))
    # Seed the workflow FK parent — Postgres enforces runs.workflow_id → workflows.id
    # (the old SQLite TestStore did not). Idempotent + dialect-safe via store._exec.
    with store._conn() as c:  # noqa: SLF001
        store._exec(c,
                    "INSERT INTO workflows (id, name, status) VALUES (?, ?, ?) "
                    "ON CONFLICT (id) DO NOTHING",
                    (wf.id, wf.name, "published"))
    executor = Executor(store, tmp_path / "ws")

    task = asyncio.ensure_future(
        executor.run_sync(wf, {"chain": "fptshop"}, initiator="test"))
    if approve is not None:
        from services.runtime.bus import bus
        # The state transition happens after the approval row is committed.
        await awaiting.wait()
        apprs = store.list_approvals()
        assert apprs, "awaiting_approval was emitted without a persisted approval"
        appr = apprs[0]
        store.decide_approval(appr["approval_id"], approve,
                              decided_by="human1", comment=approve)
        await bus.signal(
            f"approval:{appr['approval_id']}",
            {"approval_id": appr["approval_id"], "status": approve,
             "terminal": True})
    run_id = await task
    return run_id, store


def _dev_run(tmp_path, action: str, policy: str, *, approve=None, guard=None):
    """Sync wrapper for the non-async dev tests."""
    return asyncio.new_event_loop().run_until_complete(
        _dev_run_async(tmp_path, action, policy, approve=approve, guard=guard))


def _protected_ran(store, run_id) -> bool:
    steps = {s["step_id"]: s for s in store.list_steps(run_id)}
    p = steps.get("protected")
    return p is not None and p["status"] == "succeeded"


def test_dev_governance_gate_deny_blocks(tmp_path, mrh_policies):
    """Dev engine: effect=deny → run BLOCKED (failed); protected step never runs."""
    run_id, store = _dev_run(tmp_path, mrh_policies["deny"], "mrh_deny_v1")
    run = store.get_run(run_id)
    assert run["status"] == "failed", run
    assert "governance denied" in (run.get("error") or "").lower(), run.get("error")
    assert not _protected_ran(store, run_id), "protected step ran despite deny"


def test_dev_governance_gate_allow_proceeds(tmp_path, mrh_policies):
    """Dev engine: effect=allow → run proceeds to the protected step."""
    # ``echo_protected`` is not a registered activity; the run will fail AT the
    # protected step — but the gate let it THROUGH (it ran), which is the assertion.
    run_id, store = _dev_run(tmp_path, mrh_policies["allow"], "mrh_allow_v1")
    steps = {s["step_id"]: s for s in store.list_steps(run_id)}
    assert steps["gate"]["status"] == "succeeded", steps["gate"]
    # The gate did NOT block — the run advanced past it to attempt the protected
    # step (which then fails only because echo_protected isn't registered here).
    assert "protected" in steps, steps


def test_dev_governance_gate_escalate_approve_proceeds(tmp_path, mrh_policies):
    """Dev engine: effect=escalate → AWAITING_APPROVAL; APPROVE → proceeds."""
    run_id, store = _dev_run(tmp_path, mrh_policies["escalate"],
                             "finance_resubmit_v1", approve="approved")
    steps = {s["step_id"]: s for s in store.list_steps(run_id)}
    # The gate escalated, a human approved, and the run advanced to the protected
    # step (which then fails only because echo_protected isn't registered here).
    assert "protected" in steps, steps
    apprs = store.list_approvals(run_id=run_id)
    assert apprs and apprs[0]["status"] == "approved", apprs


def test_dev_governance_gate_escalate_reject_blocks(tmp_path, mrh_policies):
    """Dev engine: effect=escalate → AWAITING_APPROVAL; REJECT → protected blocked.

    The shipped v2 template and this definition use ``depends_on`` → the dev engine
    runs them through ``_run_dag`` → ``DAGScheduler``. The scheduler now RE-RAISES
    the ``_ApprovalRejected`` control signal out of ``run()`` (it used to swallow it
    into a node FAILED), so ``_run_dag``'s dedicated reject handler records the run
    'succeeded' with ``{rejected_step, reason}`` — the SAME terminal status the
    linear-dev path and the Temporal reject branch record (status-consistency parity,
    MR-H P2). Previously a DAG-path reject recorded the run 'failed'."""
    run_id, store = _dev_run(tmp_path, mrh_policies["escalate"],
                             "finance_resubmit_v1", approve="rejected")
    assert not _protected_ran(store, run_id), "protected step ran despite reject"
    apprs = store.list_approvals(run_id=run_id)
    assert apprs and apprs[0]["status"] == "rejected", apprs
    # Status-consistency: a governance reject = run 'succeeded' with rejected_step on
    # ALL three engines (dev-linear, dev-DAG, Temporal), not 'failed' on dev-DAG.
    run = store.get_run(run_id)
    assert run["status"] == "succeeded", run
    assert (run.get("outputs") or {}).get("rejected_step") == "gate", run.get("outputs")


# ═══════════════════════════════════════════════════════════════════════════
# Temporal engine enforcement (real WorkflowEnvironment)
# ═══════════════════════════════════════════════════════════════════════════
async def _temporal_run(store, run_id, action: str, policy: str, *, decide=None, guard=None):
    """Run the definition on a real time-skipping WorkflowEnvironment with the REAL
    governance_decide / record_governed_approval_step / approval_is_terminal /
    set_run_status activities (real DB writes via the test store).

    ``decide`` (when set to 'approved'/'rejected') spins a background task that, once
    the run parks at awaiting_approval, decides the approval terminal in the store
    and sends the ``approve`` signal to the workflow. Returns the captured statuses +
    whether the workflow raised."""
    from temporalio import activity
    from temporalio.worker import Worker
    from temporalio.client import WorkflowFailureError
    from services.runtime.workflow import (
        RunWorkflow, governance_decide, record_governed_approval_step,
        approval_is_terminal,
    )

    try:
        from temporalio.testing import WorkflowEnvironment
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"temporalio testing unavailable: {exc}")

    captured: dict = {"statuses": [], "protected_ran": False}
    # Set when the workflow genuinely parks at awaiting_approval (the deterministic
    # handshake — a time-skipping env auto-advances timers, so a tight sleep poll
    # would race the workflow to completion; we wait on THIS event instead, exactly
    # like the MR-F cancel e2e).
    awaiting = asyncio.Event()

    @activity.defn(name="load_workflow_def")
    async def _load(workflow_def_id: str) -> dict:
        return _definition(action, policy, guard=guard)

    @activity.defn(name="set_run_status")
    async def _srs(rid: str, status: str, outputs=None, error=None) -> dict:
        captured["statuses"].append(status)
        if outputs is not None:
            captured["final_outputs"] = outputs
        if error is not None:
            captured["error"] = error
        # mirror to the real store so the approver handshake can observe it
        store.set_run_status(rid, status, outputs=outputs, error=error)
        if status == "awaiting_approval":
            awaiting.set()
        return {"run_id": rid, "status": status}

    @activity.defn(name="echo_protected")
    async def _echo_protected(payload: dict) -> dict:
        captured["protected_ran"] = True
        return {"protected": "ran"}

    try:
        env = await WorkflowEnvironment.start_time_skipping()
    except Exception as exc:  # pragma: no cover - offline / binary unavailable
        pytest.skip(f"time-skipping Temporal test server unavailable: {exc}")

    raised = False
    async with env:
        async with Worker(
            env.client, task_queue="tq-gov",
            workflows=[RunWorkflow],
            activities=[_load, _srs, _echo_protected, governance_decide,
                        record_governed_approval_step, approval_is_terminal],
        ):
            handle = await env.client.start_workflow(
                RunWorkflow.run,
                args=[run_id, "wf_gov_gate_test", {"chain": "fptshop"}],
                id=run_id, task_queue="tq-gov",
            )

            async def _approver():
                # Park-then-decide handshake: wait until the workflow has actually
                # set awaiting_approval (the governed escalate path created the
                # approval + is blocked on _await_terminal), THEN decide the
                # approval terminal in the store and signal the workflow.
                # TD-0569: no fixed wall-clock cap — a 30s wait_for could expire under
                # load BEFORE the workflow parked, leaving it waiting for a signal that
                # never came. This task's lifetime is bounded by the workflow handle
                # instead: ``handle.result()`` below returns/raises, then ``finally``
                # cancels it.
                await awaiting.wait()
                apprs = store.list_approvals(run_id=run_id)
                assert apprs, "escalate did not create an approval before awaiting"
                appr = apprs[0]
                store.decide_approval(appr["approval_id"], decide,
                                      decided_by="human1", comment=decide)
                await handle.signal(
                    RunWorkflow.approve,
                    {"approval_id": appr["approval_id"], "status": decide,
                     "terminal": True})

            approver_task = (
                asyncio.ensure_future(_approver()) if decide is not None else None)
            try:
                await handle.result()
            except WorkflowFailureError as exc:
                raised = True
                captured.setdefault("error", str(getattr(exc, "cause", exc) or exc))
            finally:
                if approver_task is not None:
                    if not approver_task.done():
                        approver_task.cancel()
                    try:
                        await approver_task
                    except (asyncio.CancelledError, Exception):
                        pass
    captured["raised"] = raised
    return captured


def _new_run(tmp_path):
    # IMPORTANT: use the DEFAULT Store() (the conftest per-worker sqlite the
    # activities open inside the worker via ``Store()`` with no path). The
    # governance_decide / record_governed_approval_step / set_run_status activities
    # all open ``Store()`` with no arg, so the run row, the approval, and the
    # policy_decisions row MUST live in that SAME DB or the awaiting-approval
    # handshake (test reads store.list_approvals) would never see them.
    from services.runtime.store import Store
    store = Store()
    # Seed the workflow FK parent — Postgres enforces runs.workflow_id → workflows.id
    # (the SQLite TestStore did not). Idempotent + dialect-safe via store._exec.
    with store._conn() as c:  # noqa: SLF001
        store._exec(c,
                    "INSERT INTO workflows (id, name, status) VALUES (?, ?, ?) "
                    "ON CONFLICT (id) DO NOTHING",
                    ("wf_gov_gate_test", "Gov Gate Test", "published"))
    run_id = store.create_run(
        workflow_id="wf_gov_gate_test", workflow_version="1.0.0",
        inputs={"chain": "fptshop"}, workspace=str(tmp_path / "ws"),
        initiator="test")
    return store, run_id


@pytest.mark.asyncio
async def test_temporal_governance_gate_deny_blocks(tmp_path, mrh_policies):
    """Temporal: effect=deny → run FAILED; protected step never dispatched."""
    store, run_id = _new_run(tmp_path)
    cap = await _temporal_run(store, run_id, mrh_policies["deny"], "mrh_deny_v1")
    assert cap["raised"], "workflow should fail-closed on deny"
    assert "failed" in cap["statuses"], cap["statuses"]
    assert not cap["protected_ran"], "protected step ran despite deny"
    assert "GOVERNANCE_DENIED" in (cap.get("error") or ""), cap.get("error")


@pytest.mark.asyncio
async def test_temporal_governance_gate_allow_proceeds(tmp_path, mrh_policies):
    """Temporal: effect=allow → run proceeds; protected step IS dispatched."""
    store, run_id = _new_run(tmp_path)
    cap = await _temporal_run(store, run_id, mrh_policies["allow"], "mrh_allow_v1")
    assert not cap["raised"], cap.get("error")
    assert "succeeded" in cap["statuses"], cap["statuses"]
    assert cap["protected_ran"], "protected step did NOT run on allow"


@pytest.mark.asyncio
async def test_temporal_governance_gate_escalate_approve_proceeds(tmp_path, mrh_policies):
    """Temporal: effect=escalate → AWAITING_APPROVAL; APPROVE → protected runs."""
    store, run_id = _new_run(tmp_path)
    cap = await _temporal_run(store, run_id, mrh_policies["escalate"],
                              "finance_resubmit_v1", decide="approved")
    assert not cap["raised"], cap.get("error")
    assert "awaiting_approval" in cap["statuses"], cap["statuses"]
    assert "succeeded" in cap["statuses"], cap["statuses"]
    assert cap["protected_ran"], "protected step did NOT run after approve"


@pytest.mark.asyncio
async def test_temporal_governance_gate_escalate_reject_blocks(tmp_path, mrh_policies):
    """Temporal: effect=escalate → AWAITING_APPROVAL; REJECT → protected blocked."""
    store, run_id = _new_run(tmp_path)
    cap = await _temporal_run(store, run_id, mrh_policies["escalate"],
                              "finance_resubmit_v1", decide="rejected")
    assert "awaiting_approval" in cap["statuses"], cap["statuses"]
    assert not cap["protected_ran"], "protected step ran despite reject"


# ═══════════════════════════════════════════════════════════════════════════
# PARITY — same definition, same outcome on both engines
# ═══════════════════════════════════════════════════════════════════════════
@pytest.mark.asyncio
async def test_parity_deny_blocks_on_both_engines(tmp_path, mrh_policies):
    """The SAME governance_gate (deny) BLOCKS the protected step on BOTH engines."""
    # Dev
    dev_run, dev_store = await _dev_run_async(
        tmp_path / "dev", mrh_policies["deny"], "mrh_deny_v1")
    dev_blocked = (dev_store.get_run(dev_run)["status"] == "failed"
                   and not _protected_ran(dev_store, dev_run))
    # Temporal
    t_store, t_run = _new_run(tmp_path / "tmp_t")
    cap = await _temporal_run(t_store, t_run, mrh_policies["deny"], "mrh_deny_v1")
    temporal_blocked = cap["raised"] and not cap["protected_ran"]
    assert dev_blocked and temporal_blocked, (
        f"deny parity broken: dev_blocked={dev_blocked} "
        f"temporal_blocked={temporal_blocked}")


@pytest.mark.asyncio
async def test_parity_allow_proceeds_on_both_engines(tmp_path, mrh_policies):
    """The SAME governance_gate (allow) lets BOTH engines reach the protected step."""
    # Dev: the gate succeeds and the run advances to attempt the protected step.
    dev_run, dev_store = await _dev_run_async(
        tmp_path / "dev", mrh_policies["allow"], "mrh_allow_v1")
    dev_steps = {s["step_id"]: s for s in dev_store.list_steps(dev_run)}
    dev_gate_passed = dev_steps["gate"]["status"] == "succeeded" and "protected" in dev_steps
    # Temporal: the protected activity actually ran.
    t_store, t_run = _new_run(tmp_path / "tmp_t")
    cap = await _temporal_run(t_store, t_run, mrh_policies["allow"], "mrh_allow_v1")
    assert dev_gate_passed and cap["protected_ran"], (
        f"allow parity broken: dev_gate_passed={dev_gate_passed} "
        f"temporal_protected_ran={cap['protected_ran']}")


# ═══════════════════════════════════════════════════════════════════════════
# GUARD-SKIP — a governance_gate now HONORS its step ``guard`` (MR-H P2)
# ═══════════════════════════════════════════════════════════════════════════
def test_dev_governance_gate_guard_false_skips(tmp_path, mrh_policies):
    """Dev engine: a guard-false governance_gate is SKIPPED (NOT escalated) — the
    gate's escalate policy never fires, NO approval is created, and the run advances
    to the protected step. Locks the fix that makes the shipped v2 template's
    ``governance_gate_resubmit`` (guard ``logic_result.total_flagged > 0``) skip on a
    clean run instead of escalating to a human."""
    # The gate uses the ESCALATE policy, but a false guard short-circuits it before
    # any policy evaluation. NO approver is wired (approve=None) — proof the gate did
    # not park on a human.
    run_id, store = _dev_run(tmp_path, mrh_policies["escalate"],
                             "finance_resubmit_v1", guard="false")
    steps = {s["step_id"]: s for s in store.list_steps(run_id)}
    assert steps["gate"]["status"] == "skipped", steps["gate"]
    assert not store.list_approvals(run_id=run_id), "guard-false gate created an approval"
    # The run advanced past the skipped gate to attempt the protected step (which
    # then fails only because echo_protected isn't registered on the dev engine).
    assert "protected" in steps, steps


@pytest.mark.asyncio
async def test_temporal_governance_gate_guard_false_skips(tmp_path, mrh_policies):
    """Temporal: a guard-false governance_gate is SKIPPED (NOT escalated) — the run
    never parks at awaiting_approval and proceeds to dispatch the protected step.
    Parity with the dev engine's guard-skip."""
    store, run_id = _new_run(tmp_path)
    cap = await _temporal_run(store, run_id, mrh_policies["escalate"],
                              "finance_resubmit_v1", guard="false")
    assert not cap["raised"], cap.get("error")
    assert "awaiting_approval" not in cap["statuses"], cap["statuses"]
    assert cap["protected_ran"], "protected step did NOT run after a guard-skipped gate"


@pytest.mark.asyncio
async def test_parity_guard_false_skips_on_both_engines(tmp_path, mrh_policies):
    """The SAME guard-false governance_gate is SKIPPED (no escalation, protected runs)
    on BOTH engines."""
    dev_run, dev_store = await _dev_run_async(
        tmp_path / "dev", mrh_policies["escalate"], "finance_resubmit_v1", guard="false")
    dev_steps = {s["step_id"]: s for s in dev_store.list_steps(dev_run)}
    dev_skipped = (dev_steps["gate"]["status"] == "skipped"
                   and not dev_store.list_approvals(run_id=dev_run))
    t_store, t_run = _new_run(tmp_path / "tmp_t")
    cap = await _temporal_run(t_store, t_run, mrh_policies["escalate"],
                              "finance_resubmit_v1", guard="false")
    temporal_skipped = ("awaiting_approval" not in cap["statuses"]
                        and cap["protected_ran"])
    assert dev_skipped and temporal_skipped, (
        f"guard-skip parity broken: dev_skipped={dev_skipped} "
        f"temporal_skipped={temporal_skipped}")


# ═══════════════════════════════════════════════════════════════════════════
# GUARD FAIL-CLOSED — an UNEVALUABLE gate guard ENFORCES, never silently skips
# (TD-0159). Contrast the guard-false skip above: a CLEANLY-false guard skips;
# a guard that cannot be evaluated (here ``a & b`` — Excel concat used as boolean,
# rejected by the predicate gate) must NOT disable the control (deny-by-default).
# ═══════════════════════════════════════════════════════════════════════════
def test_dev_governance_gate_unevaluable_guard_enforces_failclosed(tmp_path, mrh_policies):
    """Dev engine: a governance_gate whose guard cannot be evaluated is ENFORCED
    (escalates → creates an approval), NOT skipped. An approver approves so the run
    can finish; the DISCRIMINATOR vs the guard-false skip is that an approval EXISTS."""
    run_id, store = _dev_run(tmp_path, mrh_policies["escalate"],
                             "finance_resubmit_v1", approve="approved", guard="a & b")
    steps = {s["step_id"]: s for s in store.list_steps(run_id)}
    assert steps["gate"]["status"] != "skipped", steps["gate"]
    apprs = store.list_approvals(run_id=run_id)
    assert apprs and apprs[0]["status"] == "approved", (
        "unevaluable guard must ENFORCE the gate (escalate→approval), not skip")


@pytest.mark.asyncio
async def test_temporal_governance_gate_unevaluable_guard_enforces_failclosed(tmp_path, mrh_policies):
    """Temporal: a governance_gate whose guard cannot be evaluated ENFORCES the gate
    (parks at awaiting_approval), NOT skips. Parity with the dev engine. Gated by
    ``workflow.patched('barrier-guard-failclosed-v1')`` — a NEW run takes the strict
    fail-closed path."""
    store, run_id = _new_run(tmp_path)
    cap = await _temporal_run(store, run_id, mrh_policies["escalate"],
                              "finance_resubmit_v1", decide="approved", guard="a & b")
    assert not cap["raised"], cap.get("error")
    assert "awaiting_approval" in cap["statuses"], (
        "unevaluable guard must ENFORCE the gate (awaiting_approval), not skip")
    assert cap["protected_ran"], "protected step did not run after fail-closed approve"


@pytest.mark.asyncio
async def test_parity_unevaluable_guard_enforces_on_both_engines(tmp_path, mrh_policies):
    """The SAME unevaluable-guard governance_gate is ENFORCED (escalate, not skip) on
    BOTH engines — no engine silently disables the control on a broken guard."""
    dev_run, dev_store = await _dev_run_async(
        tmp_path / "dev", mrh_policies["escalate"], "finance_resubmit_v1",
        approve="approved", guard="a & b")
    dev_enforced = bool(dev_store.list_approvals(run_id=dev_run))
    t_store, t_run = _new_run(tmp_path / "tmp_t")
    cap = await _temporal_run(t_store, t_run, mrh_policies["escalate"],
                              "finance_resubmit_v1", decide="approved", guard="a & b")
    temporal_enforced = "awaiting_approval" in cap["statuses"]
    assert dev_enforced and temporal_enforced, (
        f"fail-closed parity broken: dev_enforced={dev_enforced} "
        f"temporal_enforced={temporal_enforced}")
