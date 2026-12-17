"""A machine step waits until its own deadline, whatever happens to the worker (#3349),
and a mistake in its definition ends it at once (#3298).

| Test | Red when… |
|---|---|
| `test_a_wait_outlives_deploys_and_a_mistake_does_not_repeat` | attempts are counted again, or a permanent error is retried |
| `test_the_policy_of_a_machine_step` | a declared policy loses the permanent errors |
| `test_no_error_class_of_a_machine_step_is_forgotten` | a new class is neither a wait nor permanent |
| `test_a_waiting_step_lets_its_worker_go_and_is_not_failed` | it polls for 25 minutes, or its row says "failed" |
| `test_a_step_scheduled_with_counted_attempts_does_not_spend_them` | a deploy ends what waits |
| `test_a_wait_after_a_failed_attempt_is_shown_as_running` | one database error marks the wait |
| `test_a_step_is_found_by_the_id_the_worker_gives` | the id is read from the inputs only |
| `test_the_last_allowed_attempt_is_the_end` | a step with counted attempts ends with a running row |
| `test_a_long_wait_does_not_fill_the_audit_log` | every look writes a row, or the reaper sees silence |
| `test_a_wait_that_begins_or_ends_is_written_at_once` | the rows follow the clock only |
| `test_the_end_of_a_wait_is_said_in_words` | a reason code reaches the person |
"""
from __future__ import annotations

import asyncio
import dataclasses
from datetime import timedelta

import pytest
from temporalio.common import RetryPolicy
from temporalio.exceptions import ApplicationError
from temporalio.testing import ActivityEnvironment

from services.runtime import workflow, workflow_step_policy as policy
from services.runtime.activities import _edge_outcome as outcome, edge_dispatch as dispatch
from services.runtime.ai.chat_run_chain import safe_failure_reason
from services.runtime.devices import jobs as jobs_module
from services.runtime.worker import all_activities

from ._de_support import OWNER, PUBKEY_B, seed_device, seed_run

RUN, STEP = "run_wait_1", "s01_folder"
NAME = policy.MACHINE_STEP_ACTIVITY
LOOK = timedelta(seconds=outcome.EdgeStepWaiting.retry_in_s)


def _attempt(store, *, seconds: float = 10, number: int = 1, retry: RetryPolicy | None = None, **payload):
    """One attempt through the worker's REAL wrapper, as Temporal would run it."""
    (wrapped,) = all_activities(name_filter=lambda n: n == NAME, store=store)
    env = ActivityEnvironment()
    env.info = dataclasses.replace(
        env.info, attempt=number, retry_policy=retry or policy._retry_policy_for(NAME))

    async def run():
        return await asyncio.wait_for(env.run(wrapped, {
            "_run_id": RUN, "_task_id": STEP, "kind": "file_list", **payload}), seconds)
    return asyncio.run(run())


def _steps(store) -> list[tuple]:
    return [(r["step_id"], r["status"]) for r in store.list_steps(RUN)]


def _dispatched(store) -> int:
    with store._conn() as c:
        return len(store._fetchall(
            c, "SELECT 1 FROM audit_events WHERE event_type = ?", (dispatch.DISPATCHED,)))


def test_the_constants_are_the_activitys_own():
    from services.runtime.activities import REGISTRY

    assert NAME in REGISTRY
    assert policy._MACHINE_STEP_SECONDS == dispatch.DEFAULT_JOB_TIMEOUT_SECONDS
    assert workflow._heartbeat_timeout(NAME) == timedelta(minutes=2)


@pytest.mark.parametrize("declared,attempts,longest", [
    (None, 0, 60), ({}, 0, 60), ({"initial_interval_s": 60, "max_interval_s": 900}, 0, 900),
    ({"max_attempts": 0, "max_interval_s": 900}, 0, 900), ({"max_attempts": 3}, 3, 60),
    ({"initial_interval_s": 120}, 0, 120),
])
def test_the_policy_of_a_machine_step(declared, attempts, longest):
    made = policy._retry_policy_for(NAME, declared)
    assert made.maximum_attempts == attempts
    assert made.maximum_interval == timedelta(seconds=longest)
    assert {"EdgeDispatchError", "EdgeStepGrantMissing", "DeviceJobError", "ValueError"} <= set(
        made.non_retryable_error_types)
    assert "EdgeStepWaiting" not in made.non_retryable_error_types
    assert "EdgeDispatchError" in policy._retry_policy_for(
        policy.FOLDER_TRANSFER_ACTIVITY).non_retryable_error_types


def test_no_error_class_of_a_machine_step_is_forgotten():
    def all_of(base):
        return {base} | {c for sub in base.__subclasses__() for c in all_of(sub)}

    permanent = policy._retry_policy_for(NAME).non_retryable_error_types
    for cls in all_of(outcome.EdgeDispatchError) | {outcome.EdgeStepGrantMissing}:
        assert getattr(cls, "is_wait", False) != (cls.__name__ in permanent), cls


@pytest.mark.parametrize("inputs,hours", [
    ({}, 15), ({"timeout_s": 7200}, 5), ({"timeout_s": "7200"}, 5), ({"timeout_s": "x"}, 15),
    ({"timeout_s": float("inf")}, 15),
])
def test_the_whole_step_ends_some_hours_after_its_job(inputs, hours):
    assert policy._whole_step_limit(NAME, inputs) == timedelta(hours=hours)
    assert policy._whole_step_limit("detect_anomalies", inputs) is None


def test_a_waiting_step_lets_its_worker_go_and_is_not_failed(pg_store):
    seed_run(pg_store, run_id=RUN)
    seed_device(pg_store, user_sub=OWNER)
    for number in (1, 40):  # nobody chose a folder yet
        with pytest.raises(ApplicationError) as waited:
            _attempt(pg_store, number=number)
        assert (waited.value.type, waited.value.non_retryable) == ("EdgeStepWaiting", False)
        assert waited.value.next_retry_delay == LOOK
    assert _steps(pg_store) == [(STEP, "running")]


def _sql(store, sql: str, *params) -> None:
    with store._conn() as c:
        store._exec(c, sql, params)


@pytest.mark.parametrize("case", ["none linked", "closed in the middle", "cannot do it"])
def test_no_machine_to_do_it_lets_the_worker_go_too(pg_store, case):
    seed_run(pg_store, run_id=RUN)
    if case != "none linked":
        device = seed_device(pg_store, user_sub=OWNER, capabilities=["file.read"])
    if case == "cannot do it":  # online, beside the one that can, which is off
        _sql(pg_store, "UPDATE edge_devices SET last_seen_at = NOW() - INTERVAL '1 day'")
        seed_device(pg_store, user_sub=OWNER, pubkey=PUBKEY_B, capabilities=["replay_web"])
    if case == "closed in the middle":
        with pytest.raises(asyncio.TimeoutError):  # at work: it is followed
            _attempt(pg_store, seconds=1, kind="file_read", path="/a")
        _sql(pg_store, "UPDATE edge_jobs SET status = 'running', device_id = ?", device)
        _sql(pg_store, "UPDATE edge_devices SET last_seen_at = NOW() - INTERVAL '1 day'")
    with pytest.raises(ApplicationError) as waited:
        _attempt(pg_store, kind="file_read", path="/a")
    assert waited.value.next_retry_delay == LOOK
    assert _steps(pg_store) == [(STEP, "running")]


def test_a_step_scheduled_with_counted_attempts_does_not_spend_them(pg_store, monkeypatch):
    """Runs that were waiting when this was deployed keep three attempts on the server."""
    seed_run(pg_store, run_id=RUN)
    seed_device(pg_store, user_sub=OWNER)
    three = RetryPolicy(maximum_attempts=3)
    with pytest.raises(asyncio.TimeoutError):
        _attempt(pg_store, seconds=1, retry=three)
    monkeypatch.setattr(dispatch, "MAX_WAIT_SECONDS", 0)
    with pytest.raises(ApplicationError) as waited:
        _attempt(pg_store, number=2, retry=three)
    assert waited.value.type == "EdgeStepWaiting" and waited.value.next_retry_delay is None


def test_a_wait_after_a_failed_attempt_is_shown_as_running(pg_store):
    seed_run(pg_store, run_id=RUN)
    seed_device(pg_store, user_sub=OWNER)
    with pytest.raises(ApplicationError):
        _attempt(pg_store)
    _sql(pg_store, "UPDATE run_steps SET status = 'failed', error = 'mất kết nối'")
    with pytest.raises(ApplicationError):
        _attempt(pg_store)
    (row,) = pg_store.list_steps(RUN)
    assert (row["status"], row["error"], row["finished_at"]) == ("running", None, None)


def test_a_step_is_found_by_the_id_the_worker_gives(pg_store):
    seed_run(pg_store, run_id=RUN)
    seed_device(pg_store, user_sub=OWNER)
    with pytest.raises(ApplicationError):
        _attempt(pg_store)  # no ``step_id`` in the inputs
    with pg_store._conn() as c:
        assert jobs_module.job_for_step(pg_store, c, run_id=RUN, step_id=STEP)
    # The worker was given none: it names the activity, which is no step.
    ctx = {"store": pg_store, "run_id": RUN, "task_id": NAME}
    with pytest.raises(dispatch.EdgeDispatchError, match="step_id") as refused:
        asyncio.run(dispatch.edge_dispatch(ctx, kind="file_list"))
    assert type(refused.value) is dispatch.EdgeDispatchError


def test_the_last_allowed_attempt_is_the_end(pg_store, monkeypatch):
    monkeypatch.setattr(dispatch, "MAX_WAIT_SECONDS", 0)
    seed_run(pg_store, run_id=RUN)
    seed_device(pg_store, user_sub=OWNER)
    with pytest.raises(outcome.EdgeStepWaiting):
        _attempt(pg_store, number=3, retry=RetryPolicy(maximum_attempts=3))
    assert _steps(pg_store) == [(STEP, "failed")]


def test_a_long_wait_does_not_fill_the_audit_log(pg_store):
    seed_run(pg_store, run_id=RUN)
    seed_device(pg_store, user_sub=OWNER)

    def look():
        with pytest.raises(ApplicationError):
            _attempt(pg_store)
        return _dispatched(pg_store)

    assert [look(), look(), look()] == [1, 1, 1]
    with pg_store._conn() as c:
        pg_store._exec(c, "UPDATE audit_events SET created_at = NOW() - INTERVAL '31 minutes'", ())
    assert [look(), look()] == [2, 2]


def test_a_wait_that_begins_or_ends_is_written_at_once(pg_store):
    seed_run(pg_store, run_id=RUN)  # its machine is off

    def look():
        with pytest.raises(ApplicationError):
            _attempt(pg_store, kind="file_read", path="/a")
        return _dispatched(pg_store)

    assert [look(), look()] == [1, 1]
    _sql(pg_store, "UPDATE edge_jobs SET status = 'degraded', degrade_reason = 'grant_miss'")
    assert [look(), look()] == [2, 2]
    _sql(pg_store, "UPDATE edge_jobs SET status = 'queued', degrade_reason = NULL")
    assert [look(), look()] == [3, 3]


@pytest.mark.parametrize("kind,reason", [
    ("file_list", "folder_needed"), ("replay_web", jobs_module.DEGRADE_LOGIN_REQUIRED),
    ("replay_web", jobs_module.DEGRADE_GRANT_MISS),
    ("replay_web", "manual_input_required"), ("replay_web", jobs_module.DEGRADE_APPROVAL_TIMEOUT), ("replay_web", "queue_full"),
    ("replay_web", jobs_module.DEGRADE_TIMEOUT),
])
def test_the_end_of_a_wait_is_said_in_words(kind, reason):
    job = {"job_id": "ej_1", "kind": kind, "status": "degraded", "degrade_reason": reason}
    with pytest.raises(ApplicationError) as ended:
        outcome.raise_for(job, "expired", linked_devices=1)
    assert ended.value.type == "EdgeJobExpired" and ended.value.non_retryable
    assert reason not in str(ended.value)
    said = safe_failure_reason({"error": f"EdgeJobExpired: {ended.value.message}"})
    assert said == ended.value.message


# ── on Temporal, through the real workflow ──────────────────────────────────

def _run_workflow(step: dict, body) -> tuple[int, str]:
    """``(attempts, "ok" | the type of the error that ended it)``."""
    from temporalio import activity
    from temporalio.client import WorkflowFailureError
    from temporalio.worker import Worker

    attempts = 0
    definition = {"id": "wf_wait", "steps": [
        {"id": STEP, "type": "activity", "activity": NAME, "inputs": {"kind": "file_list"},
         **step}]}

    @activity.defn(name="load_workflow_def")
    async def load(_: str) -> dict:
        return definition

    @activity.defn(name="set_run_status")
    async def status(*_args) -> dict:
        return {}

    @activity.defn(name=NAME)
    async def machine(_: dict) -> dict:
        nonlocal attempts
        attempts += 1
        return body(attempts)

    async def run() -> str:
        from temporalio.testing import WorkflowEnvironment
        try:
            env = await WorkflowEnvironment.start_time_skipping()
        except Exception as exc:  # pragma: no cover - offline / binary unavailable
            pytest.skip(f"time-skipping Temporal test server unavailable: {exc}")
        async with env, Worker(env.client, task_queue="tq", workflows=[workflow.RunWorkflow],
                               activities=[load, status, machine]):
            try:
                await env.client.execute_workflow(
                    workflow.RunWorkflow.run, args=[RUN, "wf_wait", {}], id=RUN, task_queue="tq")
                return "ok"
            except WorkflowFailureError as failed:
                cause = failed.cause
                while getattr(cause, "cause", None) is not None:
                    cause = cause.cause
                return getattr(cause, "type", "") or str(cause)
    ended = asyncio.run(run())
    return attempts, ended


def _waits_then_done(number: int) -> dict:
    if number < 60:
        kind = "WorkerShutdown" if number % 5 == 0 else "EdgeStepWaiting"
        raise ApplicationError("chờ", type=kind, next_retry_delay=timedelta(seconds=15))
    return {"ok": True}


def _raises(kind: str):
    def body(_: int) -> dict:
        raise ApplicationError("hỏng", type=kind)
    return body


@pytest.mark.parametrize("declared", [{}, {"retry_policy": {"initial_interval_s": 60}}])
def test_a_wait_outlives_deploys_and_a_mistake_does_not_repeat(declared):
    assert _run_workflow(declared, _waits_then_done) == (60, "ok")
    for kind in ("EdgeDispatchError", "EdgeStepGrantMissing", "DeviceJobError"):
        assert _run_workflow(declared, _raises(kind)) == (1, kind)


def test_an_error_that_never_ends_stops_with_the_step():
    attempts, _ended = _run_workflow(
        {"inputs": {"kind": "file_list", "timeout_s": 60}}, _raises("OperationalError"))
    assert 150 < attempts < 220  # three hours and a minute, at most one a minute
