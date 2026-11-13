"""TD-1216 — an ``approval`` step WITHOUT a ``guard`` must WAIT for a human on the
production Temporal engine (fail-closed), at parity with the dev Executor.

Root cause this guards
----------------------
``RunWorkflow._execute_step`` computed
``auto_skip = _barrier_skip(guard_expr, …) if guard_expr else True`` — a guardless
approval was AUTO-APPROVED by ``system`` (``comment=guard_false``) and the run went
straight on: the human gate was theater. The dev Executor (``handle_approval`` →
``_guard_verdict(None) is True``) always required the human, so the two engines
disagreed and only the dev one was safe. Two builders had grown per-case
workarounds (``mcp_gate.ENFORCED_APPROVAL_GUARD``, ``cross_domain._BOUNDARY_GUARD``)
instead of fixing the engine; every other guardless approval (taught "Duyệt" nodes,
``templates/bank.reconciliation.v1.json`` ``approve_publish`` …) was auto-approved.

Fix (generic tier, the shared barrier policy ``specs.guard.barrier_skip`` that
``workflow._barrier_skip`` calls): no guard ⇒ never skip — the approval always reaches
the governed path and waits for a terminal human decision. Gated by
``workflow.patched("approval-no-guard-failclosed-v1")`` so a run recorded BEFORE the
fix replays its original (auto-approve) commands — proven by the recorded fixture
``fixtures/run_workflow_approval_noguard_prepatch_history.json``.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

_WF_ID = "wf_approval_noguard_test"
_PREPATCH_FIXTURE = (
    Path(__file__).parent / "fixtures" / "run_workflow_approval_noguard_prepatch_history.json"
)
_PREPATCH_WORKFLOW_ID = "run-approval-noguard-prepatch-1"


def _definition(*, guard: str | None = None) -> dict:
    """An approval followed by a PROTECTED step that must never run un-approved."""
    approval: dict = {
        "id": "approve",
        "type": "approval",
        "title": "Quản lý duyệt",
        "approver_role": "finance.approver",
    }
    if guard is not None:
        approval["guard"] = guard
    return {
        "id": _WF_ID,
        "name": "approval without guard",
        "version": "1.0.0",
        "steps": [
            approval,
            {
                "id": "protected",
                "type": "transform",
                "title": "Protected side effect",
                "activity": "echo_protected",
                "inputs": {},
                "depends_on": ["approve"],
            },
        ],
    }


def _new_run(tmp_path):
    from services.runtime.store import Store

    store = Store()
    with store._conn() as c:  # noqa: SLF001 — seed the runs.workflow_id FK parent
        store._exec(c,
                    "INSERT INTO workflows (id, name, status) VALUES (?, ?, ?) "
                    "ON CONFLICT (id) DO NOTHING",
                    (_WF_ID, "Approval no-guard test", "published"))
    run_id = store.create_run(
        workflow_id=_WF_ID, workflow_version="1.0.0", inputs={},
        workspace=str(tmp_path / "ws"), initiator="test")
    return store, run_id


async def _temporal_run(store, run_id, *, guard=None, decide=None, park_timeout=None):
    """Run the definition on a time-skipping WorkflowEnvironment with the REAL
    ``record_governed_approval_step`` / ``approval_is_terminal`` / ``finish_approval_step``
    activities. ``decide`` → once parked, decide terminal in the store + signal.
    ``park_timeout`` (no ``decide``) → wait for the park, observe, then terminate."""
    from temporalio import activity
    from temporalio.client import WorkflowFailureError
    from temporalio.worker import Worker

    from services.runtime.workflow import (
        RunWorkflow, approval_is_terminal, finish_approval_step,
        record_governed_approval_step,
    )

    try:
        from temporalio.testing import WorkflowEnvironment
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"temporalio testing unavailable: {exc}")

    captured: dict = {"statuses": [], "protected_ran": False}
    awaiting = asyncio.Event()

    @activity.defn(name="load_workflow_def")
    async def _load(workflow_def_id: str) -> dict:
        return _definition(guard=guard)

    @activity.defn(name="set_run_status")
    async def _srs(rid: str, status: str, outputs=None, error=None) -> dict:
        captured["statuses"].append(status)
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

    async with env:
        async with Worker(
            env.client, task_queue="tq-appr-noguard",
            workflows=[RunWorkflow],
            activities=[_load, _srs, _echo_protected, record_governed_approval_step,
                        approval_is_terminal, finish_approval_step],
        ):
            handle = await env.client.start_workflow(
                RunWorkflow.run, args=[run_id, _WF_ID, {}],
                id=run_id, task_queue="tq-appr-noguard")

            if decide is None and park_timeout is not None:
                # No human ever decides. Either the run parks (fail-closed) or it
                # finishes on its own (the hole) — whichever comes first.
                done = asyncio.ensure_future(handle.result())
                parked = asyncio.ensure_future(awaiting.wait())
                await asyncio.wait({done, parked}, timeout=park_timeout,
                                   return_when=asyncio.FIRST_COMPLETED)
                captured["finished_unattended"] = done.done() and not done.exception()
                captured["parked"] = parked.done()
                for t in (done, parked):
                    if not t.done():
                        t.cancel()
                if not captured["finished_unattended"]:
                    await handle.terminate("test: no human decision")
                return captured

            async def _approver():
                await awaiting.wait()
                appr = store.list_approvals(run_id=run_id)[0]
                store.decide_approval(appr["approval_id"], decide,
                                      decided_by="human1", comment=decide)
                await handle.signal(RunWorkflow.approve,
                                    {"approval_id": appr["approval_id"],
                                     "status": decide, "terminal": True})

            approver = asyncio.ensure_future(_approver()) if decide else None
            try:
                await handle.result()
            except WorkflowFailureError as exc:  # pragma: no cover - diagnostic
                captured["error"] = str(getattr(exc, "cause", exc) or exc)
            finally:
                if approver is not None and not approver.done():
                    approver.cancel()
    return captured


@pytest.mark.asyncio
async def test_guardless_approval_never_passes_on_its_own(tmp_path):
    """RED before the fix: the guardless approval was auto-approved by ``system`` and
    the protected step ran with NO human. Now the run parks at awaiting_approval and
    the protected step never runs while nobody decides."""
    store, run_id = _new_run(tmp_path)
    cap = await _temporal_run(store, run_id, park_timeout=60)
    assert not cap["finished_unattended"], "run completed with no human decision"
    assert cap["parked"], f"run never parked at awaiting_approval: {cap['statuses']}"
    assert not cap["protected_ran"], "protected step ran without an approval"
    apprs = store.list_approvals(run_id=run_id)
    assert len(apprs) == 1, apprs
    assert apprs[0]["status"] == "pending", apprs[0]
    assert apprs[0].get("decided_by") in (None, ""), "approval self-decided"


@pytest.mark.asyncio
async def test_guardless_approval_proceeds_after_human_approves(tmp_path):
    store, run_id = _new_run(tmp_path)
    cap = await _temporal_run(store, run_id, decide="approved")
    assert "awaiting_approval" in cap["statuses"], cap["statuses"]
    assert cap["protected_ran"], "approved run did not proceed"
    appr = store.list_approvals(run_id=run_id)[0]
    assert (appr["status"], appr["decided_by"]) == ("approved", "human1"), appr


@pytest.mark.asyncio
async def test_guardless_approval_rejected_blocks_protected_step(tmp_path):
    store, run_id = _new_run(tmp_path)
    cap = await _temporal_run(store, run_id, decide="rejected")
    assert "awaiting_approval" in cap["statuses"], cap["statuses"]
    assert not cap["protected_ran"], "protected step ran despite reject"


@pytest.mark.asyncio
async def test_cleanly_false_guard_still_auto_skips(tmp_path):
    """Unchanged semantics: an author-written guard that is cleanly FALSE is the one
    and only way an approval is passed without a human. mcp-aegis-jira-confluence R-5:
    it is recorded as SKIPPED (no approvals row), never as "approved by system"."""
    store, run_id = _new_run(tmp_path)
    cap = await _temporal_run(store, run_id, guard="1 > 2", park_timeout=60)
    assert cap["finished_unattended"] and cap["protected_ran"], cap
    assert store.list_approvals(run_id=run_id) == []


def test_dev_executor_parity_guardless_requires_human():
    """The dev engine already treated a missing guard as ``True`` (enforce); the
    Temporal fix makes both engines agree."""
    from services.runtime.executor import _guard_verdict

    assert _guard_verdict(None, {}) is True
    assert _guard_verdict("", {}) is True


def test_prepatch_guardless_history_replays_deterministically():
    """A run recorded BEFORE the fix (guardless approval auto-approved) must replay
    against the current code without a non-determinism error. On the governed path the
    skip is read back from the recorded activity result; the ``approval-no-guard-
    failclosed-v1`` patch additionally keeps the pre-quorum legacy branch (which decides
    the skip in the workflow body) on its original command stream."""
    from temporalio.client import WorkflowHistory
    from temporalio.worker import Replayer

    from services.runtime.workflow import RunWorkflow

    hist = json.loads(_PREPATCH_FIXTURE.read_text(encoding="utf-8"))
    replayer = Replayer(workflows=[RunWorkflow])
    asyncio.run(replayer.replay_workflow(
        WorkflowHistory.from_json(_PREPATCH_WORKFLOW_ID, hist)))


# ── Pre-patch fixture recorder (NOT a test) ────────────────────────────────────
# Recorded ONCE against the pre-fix workflow body (origin/ci 574bac9). Stub
# activities only — replay never executes activities, it re-checks the commands.
async def _record_prepatch_fixture() -> None:  # pragma: no cover - tooling
    from temporalio import activity
    from temporalio.testing import WorkflowEnvironment
    from temporalio.worker import Worker

    from services.runtime.workflow import RunWorkflow

    @activity.defn(name="load_workflow_def")
    async def _load(workflow_def_id: str) -> dict:
        return _definition()

    @activity.defn(name="record_governed_approval_step")
    async def _rec(run_id, step_id, role, summary, auto_skip, amount, payload=None):
        return {"approval_id": "appr-1", "auto_skip": auto_skip, "auto_approved": False,
                "required_approvers": 1, "escalated": False}

    @activity.defn(name="echo_protected")
    async def _echo(payload: dict) -> dict:
        return {"protected": "ran"}

    @activity.defn(name="set_run_status")
    async def _srs(run_id, status, outputs=None, error=None):
        return {"run_id": run_id, "status": status}

    async with await WorkflowEnvironment.start_time_skipping() as env:
        async with Worker(env.client, task_queue="tq", workflows=[RunWorkflow],
                          activities=[_load, _rec, _echo, _srs]):
            await env.client.execute_workflow(
                RunWorkflow.run, args=[_PREPATCH_WORKFLOW_ID, _WF_ID, {}],
                id=_PREPATCH_WORKFLOW_ID, task_queue="tq")
            hist = await env.client.get_workflow_handle(
                _PREPATCH_WORKFLOW_ID).fetch_history()
            _PREPATCH_FIXTURE.write_text(
                json.dumps(hist.to_json_dict(), indent=2), encoding="utf-8")


# ── Shared policy unit (``specs.guard.barrier_skip``) ──────────────────────────
def _patched(*ids):
    return lambda patch_id: patch_id in ids


def test_barrier_skip_policy_matrix():
    from services.runtime.specs.guard import (
        APPROVAL_NO_GUARD_PATCH, BARRIER_FAILCLOSED_PATCH, barrier_skip,
    )

    new_run = _patched(APPROVAL_NO_GUARD_PATCH, BARRIER_FAILCLOSED_PATCH)

    def legacy(expr, vars_):
        return expr == "1 < 2"

    for missing in (None, ""):
        assert barrier_skip(missing, {}, new_run, legacy=legacy) is False  # human decides
        assert barrier_skip(missing, {}, _patched(), legacy=legacy) is True  # pre-patch replay
    assert barrier_skip("1 > 2", {}, new_run, legacy=legacy) is True  # cleanly false
    assert barrier_skip("1 < 2", {}, new_run, legacy=legacy) is False  # true
    assert barrier_skip("((", {}, new_run, legacy=legacy) is False  # unevaluable enforces
