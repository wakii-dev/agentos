"""Issue #8 — a failing activity must FAIL the run (workflow body except branch).

End-to-end on the real RunWorkflow body via a time-skipping
``WorkflowEnvironment``: when a step's activity raises a NON-retryable
``ApplicationError`` (what ``worker._finalize_worker_result`` now raises for a
ValueError-typed worker failure), the workflow body's ``except`` (workflow.py
~493) calls ``set_run_status(run_id, "failed", error=...)`` and re-raises so the
workflow itself ends FAILED — instead of the pre-fix silent succeed-with-garbage.

This requires the Temporal time-skipping test server binary (downloaded on first
run). If unavailable (offline CI), the test SKIPS rather than failing.
"""
from __future__ import annotations

import pytest

from services.runtime.workflow import RunWorkflow


@pytest.mark.asyncio
async def test_failing_step_sets_run_status_failed():
    from temporalio import activity
    from temporalio.exceptions import ApplicationError
    from temporalio.worker import Worker
    try:
        from temporalio.testing import WorkflowEnvironment
    except Exception as exc:  # pragma: no cover - SDK guaranteed present
        pytest.skip(f"temporalio testing unavailable: {exc}")

    captured: dict = {}

    @activity.defn(name="load_workflow_def")
    async def _load(workflow_def_id: str) -> dict:
        return {"id": workflow_def_id,
                "steps": [{"id": "fetch_cqt", "type": "fetch",
                           "activity": "fetch_cqt_sources", "inputs": {}}]}

    @activity.defn(name="fetch_cqt_sources")
    async def _fetch(payload: dict) -> dict:
        # Mirror what worker._finalize_worker_result raises for a ValueError-typed
        # worker failure: a non-retryable ApplicationError.
        raise ApplicationError(
            "ValueError: session sess_x has no bound fetch worker",
            type="ValueError", non_retryable=True)

    @activity.defn(name="set_run_status")
    async def _srs(run_id: str, status: str, outputs=None, error=None) -> dict:
        captured.setdefault("calls", []).append(
            {"run_id": run_id, "status": status, "error": error})
        return {"run_id": run_id, "status": status}

    try:
        env = await WorkflowEnvironment.start_time_skipping()
    except Exception as exc:  # pragma: no cover - offline / binary unavailable
        pytest.skip(f"time-skipping Temporal test server unavailable: {exc}")

    async with env:
        async with Worker(env.client, task_queue="tq", workflows=[RunWorkflow],
                          activities=[_load, _fetch, _srs]):
            with pytest.raises(Exception):
                # The workflow re-raises after marking failed → execute_workflow
                # surfaces a WorkflowFailureError.
                await env.client.execute_workflow(
                    RunWorkflow.run, args=["run-fail-1", "wf-1", {}],
                    id="run-fail-1", task_queue="tq")

    # R-4 (spec spec-and-run-fixes-2026-06-09 §R-4): the except branch now records
    # the SPECIFIC inner cause extracted from the Temporal cause chain via
    # ``workflow._describe_failure`` — NOT the opaque ``ActivityError`` wrapper
    # ("Activity task failed"). The inner ApplicationError(type="ValueError",
    # message="...no bound fetch worker") must surface as "ValueError: <message>"
    # so the FE can map error -> {human message, call-to-action}.
    calls = captured.get("calls", [])
    failed = [c for c in calls if c["status"] == "failed"]
    assert failed, f"expected a set_run_status(failed) call, got {calls}"
    err = failed[-1]["error"]
    assert err, "run.error must be populated on failure"
    # The recorded reason is SPECIFIC, not the opaque Temporal wrapper.
    assert err != "Activity task failed", (
        f"run.error must carry the inner cause, not the wrapper; got {err!r}")
    assert "Activity task failed" not in err, (
        f"run.error leaked the opaque wrapper string: {err!r}")
    # It carries the inner type + human-readable message.
    assert "ValueError" in err, f"expected inner type in run.error, got {err!r}"
    assert "no bound fetch worker" in err, (
        f"expected inner message in run.error, got {err!r}")
    # And NO succeeded status was recorded (no silent succeed-with-garbage — the
    # exact pre-fix bug this guards).
    assert not any(c["status"] == "succeeded" for c in calls)


# ── R-4 unit tests for the cause-walker (no Temporal server needed) ───────────
# These run OFFLINE (the integration tests above SKIP without the time-skipping
# test-server binary) so the R-4 contract is always exercised in CI.

def _make_activity_error(message: str, cause: BaseException | None):
    """Build a Temporal ``ActivityError`` wrapper (str() == ``message``) with the
    given inner ``cause`` — mirrors what the workflow body catches when an activity
    fails. Constructed via the real SDK class to keep the test faithful."""
    from temporalio.exceptions import ActivityError, RetryState
    err = ActivityError(
        message,
        scheduled_event_id=1, started_event_id=2, identity="test",
        activity_type="fetch_cqt_sources", activity_id="1",
        retry_state=RetryState.MAXIMUM_ATTEMPTS_REACHED,
    )
    err.__cause__ = cause  # what ``.cause`` reads from
    return err


def test_describe_failure_extracts_inner_application_error():
    """An activity failure wrapped as ``ActivityError("Activity task failed")`` with
    an inner ``ApplicationError(type="ValueError", message=...)`` must be described
    as ``"ValueError: <message>"`` — never the opaque wrapper."""
    from temporalio.exceptions import ApplicationError
    from services.runtime.workflow import _describe_failure

    inner = ApplicationError(
        "session sess_x has no bound fetch worker",
        type="ValueError", non_retryable=True)
    wrapper = _make_activity_error("Activity task failed", cause=inner)

    reason = _describe_failure(wrapper)
    assert reason == "ValueError: session sess_x has no bound fetch worker", reason
    assert "Activity task failed" not in reason


def test_describe_failure_not_runnable_guard():
    """The R-2 ``NOT_RUNNABLE`` guard is an ``ApplicationError`` raised directly in
    the workflow body (no ``.cause``). Its type/message must come through; the
    str() form already renders ``"NOT_RUNNABLE: ..."`` so we must NOT double-prefix."""
    from temporalio.exceptions import ApplicationError
    from services.runtime.workflow import _describe_failure

    guard = ApplicationError(
        "NOT_RUNNABLE: workflow has no executable worker steps — "
        "(re)generate the team specs before running",
        type="NOT_RUNNABLE", non_retryable=True)
    reason = _describe_failure(guard)
    assert reason.startswith("NOT_RUNNABLE:"), reason
    assert reason.count("NOT_RUNNABLE:") == 1, f"double-prefixed: {reason!r}"
    assert "executable worker steps" in reason


def test_describe_failure_permission_error():
    """A PermissionError-typed worker failure surfaces type + message for the
    'Liên hệ hỗ trợ' CTA mapping on the FE."""
    from temporalio.exceptions import ApplicationError
    from services.runtime.workflow import _describe_failure

    inner = ApplicationError("not allowed to run this team", type="PermissionError")
    wrapper = _make_activity_error("Activity task failed", cause=inner)
    reason = _describe_failure(wrapper)
    assert reason == "PermissionError: not allowed to run this team", reason


def test_describe_failure_session_expired():
    """A SESSION_EXPIRED-typed failure surfaces so the FE can offer the
    'Tạo phiên đăng nhập mới' CTA."""
    from temporalio.exceptions import ApplicationError
    from services.runtime.workflow import _describe_failure

    inner = ApplicationError("session sess_x expired", type="SESSION_EXPIRED")
    wrapper = _make_activity_error("Activity task failed", cause=inner)
    reason = _describe_failure(wrapper)
    assert reason == "SESSION_EXPIRED: session sess_x expired", reason


def test_describe_failure_untyped_wrapper_falls_back_to_inner_message():
    """When no link carries a ``.type`` (e.g. a plain ``ValueError`` cause), fall
    back to the best human-readable message — still NOT the opaque wrapper."""
    from services.runtime.workflow import _describe_failure

    inner = ValueError("disk full while writing evidence")
    wrapper = _make_activity_error("Activity task failed", cause=inner)
    reason = _describe_failure(wrapper)
    assert "disk full while writing evidence" in reason, reason
    assert reason != "Activity task failed"


def test_describe_failure_never_raises_and_handles_no_cause():
    """The capture path must never raise. A bare exception with no ``.cause`` and
    no ``.type`` yields its own string (and an empty-string exception still yields
    a non-empty reason)."""
    from services.runtime.workflow import _describe_failure

    assert _describe_failure(RuntimeError("boom")) == "boom"
    # Empty message → falls back to the class name, never empty/raises.
    assert _describe_failure(RuntimeError("")) == "RuntimeError"


@pytest.mark.asyncio
async def test_stepless_workflow_fails_loud_not_silent_success():
    """R-2 defence-in-depth: a LEGACY stepless (bare-graph) workflow that reaches
    the Temporal worker DIRECTLY (e.g. via a still-registered cron Schedule that
    bypasses the API ``start_run`` gate) must FAIL the run with an actionable
    error, NOT report a silent fake-success (zero work → "succeeded"), which is the
    exact bug the user reported for wf_4f9264a796e8."""
    from temporalio import activity
    from temporalio.client import WorkflowFailureError
    from temporalio.exceptions import ApplicationError
    from temporalio.worker import Worker
    try:
        from temporalio.testing import WorkflowEnvironment
    except Exception as exc:  # pragma: no cover - SDK guaranteed present
        pytest.skip(f"temporalio testing unavailable: {exc}")

    captured: dict = {}

    @activity.defn(name="load_workflow_def")
    async def _load(workflow_def_id: str) -> dict:
        # A bare graph: nodes/edges, NO executable ``steps`` — exactly what a
        # pre-gate activation persisted (wf_4f9264a796e8).
        return {"id": workflow_def_id,
                "nodes": [{"id": "a", "type": "fetch"}],
                "edges": [{"source": "a", "target": "b"}]}

    @activity.defn(name="set_run_status")
    async def _srs(run_id: str, status: str, outputs=None, error=None) -> dict:
        captured.setdefault("calls", []).append(
            {"run_id": run_id, "status": status, "error": error})
        return {"run_id": run_id, "status": status}

    try:
        env = await WorkflowEnvironment.start_time_skipping()
    except Exception as exc:  # pragma: no cover - offline / binary unavailable
        pytest.skip(f"time-skipping Temporal test server unavailable: {exc}")

    async with env:
        async with Worker(env.client, task_queue="tq", workflows=[RunWorkflow],
                          activities=[_load, _srs]):
            # The guard raises a non_retryable ApplicationError → the workflow
            # FAILS terminally (a bare RuntimeError would only fail the workflow
            # TASK and retry forever, hanging the run — this asserts the terminal
            # failure, the whole point of fail-loud).
            with pytest.raises(WorkflowFailureError) as exc_info:
                await env.client.execute_workflow(
                    RunWorkflow.run, args=["run-noop-1", "wf_4f9264a796e8", {}],
                    id="run-noop-1", task_queue="tq")
    assert isinstance(exc_info.value.cause, ApplicationError)
    assert "NOT_RUNNABLE" in str(exc_info.value.cause)

    calls = captured.get("calls", [])
    # Fail loud: the run is marked FAILED with a non-empty (NOT_RUNNABLE) error.
    failed = [c for c in calls if c["status"] == "failed"]
    assert failed, f"expected a set_run_status(failed) call, got {calls}"
    assert failed[-1]["error"], "run.error must be populated on a stepless run"
    assert "NOT_RUNNABLE" in (failed[-1]["error"] or "")
    # And — critically — NO silent succeeded was recorded for the zero-work run.
    assert not any(c["status"] == "succeeded" for c in calls)


@pytest.mark.asyncio
async def test_step_missing_id_fails_loud_not_keyerror_hang():
    """TD-0579: a step MISSING its ``id`` must FAIL the run terminally with an
    actionable ``INVALID_STEP`` error — NOT raise a bare ``KeyError`` in the
    workflow body. A bare ``KeyError`` only fails the workflow TASK, so Temporal
    retries it FOREVER and the run hangs in ``running`` with nobody notified
    (observed: run_c6853208256b41b9 / run_27f69e50fff14f93 / run_7bba3cd03b5a46a3
    looped ≥3h on ``services/runtime/workflow.py:_run_frontier`` ``sid = s["id"]``).
    This asserts the terminal failure, which is the whole point of fail-loud.

    RED-WHEN-REVERTED: remove the INVALID_STEP guard in ``RunWorkflow.run`` and the
    body raises ``KeyError('id')`` instead — no ``WorkflowFailureError`` carrying
    ``INVALID_STEP`` is surfaced and no ``failed`` status is recorded."""
    from temporalio import activity
    from temporalio.client import WorkflowFailureError
    from temporalio.exceptions import ApplicationError
    from temporalio.worker import Worker
    try:
        from temporalio.testing import WorkflowEnvironment
    except Exception as exc:  # pragma: no cover - SDK guaranteed present
        pytest.skip(f"temporalio testing unavailable: {exc}")

    captured: dict = {}

    @activity.defn(name="load_workflow_def")
    async def _load(workflow_def_id: str) -> dict:
        # A def whose single step is MISSING ``id`` — exactly the shape that pinned
        # the three stuck runs (the frontier dereferences ``s["id"]``).
        return {"id": workflow_def_id,
                "steps": [{"type": "fetch", "activity": "fetch_cqt_sources",
                           "inputs": {}}]}

    @activity.defn(name="set_run_status")
    async def _srs(run_id: str, status: str, outputs=None, error=None) -> dict:
        captured.setdefault("calls", []).append(
            {"run_id": run_id, "status": status, "error": error})
        return {"run_id": run_id, "status": status}

    try:
        env = await WorkflowEnvironment.start_time_skipping()
    except Exception as exc:  # pragma: no cover - offline / binary unavailable
        pytest.skip(f"time-skipping Temporal test server unavailable: {exc}")

    async with env:
        async with Worker(env.client, task_queue="tq", workflows=[RunWorkflow],
                          activities=[_load, _srs]):
            with pytest.raises(WorkflowFailureError) as exc_info:
                await env.client.execute_workflow(
                    RunWorkflow.run, args=["run-badstep-1", "wf-badstep", {}],
                    id="run-badstep-1", task_queue="tq")
    assert isinstance(exc_info.value.cause, ApplicationError)
    assert "INVALID_STEP" in str(exc_info.value.cause)

    calls = captured.get("calls", [])
    # Fail loud: the run is marked FAILED with the offending step index in error.
    failed = [c for c in calls if c["status"] == "failed"]
    assert failed, f"expected a set_run_status(failed) call, got {calls}"
    assert "INVALID_STEP" in (failed[-1]["error"] or "")
    assert "step[0]" in (failed[-1]["error"] or "")
    # And NO silent succeeded for the never-runnable def.
    assert not any(c["status"] == "succeeded" for c in calls)
