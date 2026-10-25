"""A machine job lives exactly as long as its run, and never past its deadline.

One generic rule (spec `overnight-debt-burndown` S1, lifecycle fix): an
`edge_jobs` row is live only while its run is live and `timeout_at` is ahead.
Every reader of the outbox applies that rule through one predicate in
`devices.jobs_transitions`, so each symptom below is the same fix seen from a
different seat. Each test is red when its guard is removed:

* I-2 — `test_lease_skips_and_settles_a_job_whose_run_was_cancelled`,
  `test_resume_does_not_resend_a_cancelled_runs_job`: drop `live_run_sql()` from
  `lease_next` / `channel_seq.resume` and the laptop receives dead work.
* TD-0601 — `test_waiting_list_shows_only_live_work`: drop the run join or the
  deadline from `/devices/jobs/waiting` and dead rows stay on the list.
* TD-0596 — `test_dispatch_stops_with_a_non_retryable_error_past_the_deadline`,
  `test_dispatch_stops_when_the_run_has_ended`: drop the `job_lifecycle` check in
  `edge_dispatch` and the step raises the retryable `EdgeStepWaiting` forever.
* TD-0605 — `test_a_revoked_machine_ends_in_a_clear_failure_not_an_endless_wait`.

Real Postgres (`pg_store`): the rule *is* SQL, so a double would prove nothing.
"""
from __future__ import annotations

import asyncio

import pytest
from temporalio.exceptions import ApplicationError

from services.runtime import devices
from services.runtime.activities import edge_dispatch as dispatch
from services.runtime.devices import channel_seq
from services.runtime.devices import jobs as jobs_module
from services.tests._de_support import (
    OWNER, TENANT, device_client, device_env, ensure_pairing_schema, job_row,
    seed_device, seed_run,
)


def _queue(pg_store, run_id: str, *, step_id: str = "tai-bang-ke") -> dict:
    with pg_store._conn() as c:
        return jobs_module.create_or_reuse(
            pg_store, c, tenant_id=TENANT, run_id=run_id, step_id=step_id,
            kind="replay_web", payload={"recording_id": "rec_demo"},
            user_scope=OWNER, timeout_s=600)


def _lease(pg_store, device_id: str, lease: str = "l1"):
    with pg_store._conn() as c:
        return jobs_module.lease_next(
            pg_store, c, device_id=device_id, lease_id=lease, lease_pod="pod-a")


def _end_run(pg_store, run_id: str, status: str = "cancelled") -> None:
    pg_store.set_run_status(run_id, status, error="Cancelled by user")


def _expire(pg_store, job_id: str) -> None:
    with pg_store._conn() as c:
        pg_store._exec(
            c, "UPDATE edge_jobs SET timeout_at = NOW() - INTERVAL '1 minute' "
               "WHERE job_id = ?", (job_id,))


@pytest.fixture
def no_wait(monkeypatch):
    monkeypatch.setattr(dispatch, "MAX_WAIT_SECONDS", 0)
    monkeypatch.setattr(dispatch, "POLL_INTERVAL_SECONDS", 0.01)


def _dispatch(pg_store, run_id: str):
    ctx = {"store": pg_store, "run_id": run_id, "vars": {}, "inputs": {}}
    return asyncio.run(dispatch.edge_dispatch(
        ctx, kind="replay_web", recording_id="rec_demo", step_id="tai-bang-ke",
        _run_id=run_id))


# ── I-2: a dead run's work never reaches the laptop ─────────────────────────

@pytest.mark.parametrize("ended", ["cancelled", "failed", "succeeded", "partially_failed"])
def test_lease_skips_and_settles_a_job_whose_run_was_cancelled(pg_store, ended):
    seed_run(pg_store, run_id=f"run_dead_{ended}")
    device_id = seed_device(pg_store, user_sub=OWNER)
    job = _queue(pg_store, f"run_dead_{ended}")
    _end_run(pg_store, f"run_dead_{ended}", ended)

    assert _lease(pg_store, device_id) is None, "máy nhận việc của ca đã kết thúc"
    after = job_row(pg_store, job["job_id"])
    assert after["status"] == "cancelled"
    assert after["finished_at"] is not None


def test_lease_still_hands_out_a_live_runs_job_behind_a_dead_one(pg_store):
    """The dead row is settled, not merely skipped, so it cannot starve the scan."""
    seed_run(pg_store, run_id="run_dead_a")
    seed_run(pg_store, run_id="run_live_b")
    device_id = seed_device(pg_store, user_sub=OWNER)
    _queue(pg_store, "run_dead_a")
    live = _queue(pg_store, "run_live_b")
    _end_run(pg_store, "run_dead_a")

    leased = _lease(pg_store, device_id)
    assert leased is not None and leased["job_id"] == live["job_id"]


def test_resume_does_not_resend_a_cancelled_runs_job(pg_store):
    seed_run(pg_store, run_id="run_resume_dead")
    device_id = seed_device(pg_store, user_sub=OWNER)
    _queue(pg_store, "run_resume_dead")
    with pg_store._conn() as c:
        sent = channel_seq.lease(pg_store, c, device_id=device_id,
                                 lease_id="l1", lease_pod="pod-a")
    assert sent["job"] is not None
    _end_run(pg_store, "run_resume_dead")

    with pg_store._conn() as c:
        resumed = channel_seq.resume(
            pg_store, c, device_id=device_id, lease_id="l2", lease_pod="pod-b",
            last_seq_in=0, last_seq_out=0)
    assert resumed["jobs"] == []
    assert job_row(pg_store, sent["job"]["job_id"])["status"] == "cancelled"


def test_settle_for_run_leaves_a_live_run_alone(pg_store):
    seed_run(pg_store, run_id="run_alive")
    job = _queue(pg_store, "run_alive")
    with pg_store._conn() as c:
        assert jobs_module.settle_for_run(pg_store, c, run_id="run_alive") == 0
    assert job_row(pg_store, job["job_id"])["status"] == "queued"


# ── TD-0596 / TD-0605: the wait is bounded, and ends loudly ─────────────────

def test_dispatch_stops_when_the_run_has_ended(pg_store, no_wait):
    seed_run(pg_store, run_id="run_dispatch_dead")
    job = _queue(pg_store, "run_dispatch_dead")
    _end_run(pg_store, "run_dispatch_dead")

    with pytest.raises(ApplicationError) as excinfo:
        _dispatch(pg_store, "run_dispatch_dead")
    assert excinfo.value.type == "EdgeRunEnded"
    assert excinfo.value.non_retryable is True
    assert job_row(pg_store, job["job_id"])["status"] == "cancelled"


def test_dispatch_for_an_ended_run_queues_nothing(pg_store, no_wait):
    seed_run(pg_store, run_id="run_dispatch_late", status="cancelled")
    with pytest.raises(ApplicationError) as excinfo:
        _dispatch(pg_store, "run_dispatch_late")
    assert excinfo.value.type == "EdgeRunEnded"
    with pg_store._conn() as c:
        assert jobs_module.job_for_step(
            pg_store, c, run_id="run_dispatch_late", step_id="tai-bang-ke") is None


def test_dispatch_stops_with_a_non_retryable_error_past_the_deadline(pg_store, no_wait):
    seed_run(pg_store, run_id="run_overdue")
    seed_device(pg_store, user_sub=OWNER)
    job = _queue(pg_store, "run_overdue")
    _expire(pg_store, job["job_id"])

    with pytest.raises(ApplicationError) as excinfo:
        _dispatch(pg_store, "run_overdue")
    assert excinfo.value.type == "EdgeJobExpired"
    assert excinfo.value.non_retryable is True
    after = job_row(pg_store, job["job_id"])
    assert after["status"] == "degraded"
    assert after["degrade_reason"] == jobs_module.DEGRADE_TIMEOUT


def test_a_revoked_machine_ends_in_a_clear_failure_not_an_endless_wait(
        pg_store, no_wait):
    """TD-0605: revoke → the person has no active machine → wait, but only until
    the deadline, and the failure then names the cause."""
    seed_run(pg_store, run_id="run_revoked")
    device_id = seed_device(pg_store, user_sub=OWNER)
    with pg_store._conn() as c:
        devices.revoke(pg_store, c, tenant_id=TENANT, device_id=device_id,
                       actor_sub=OWNER, reason="máy bị mất")

    with pytest.raises(dispatch.EdgeStepWaiting):  # within the deadline: a wait
        _dispatch(pg_store, "run_revoked")
    with pg_store._conn() as c:
        job = jobs_module.job_for_step(pg_store, c, run_id="run_revoked",
                                       step_id="tai-bang-ke")
    _expire(pg_store, job["job_id"])

    with pytest.raises(ApplicationError) as excinfo:
        _dispatch(pg_store, "run_revoked")
    assert excinfo.value.type == "EdgeJobExpired"
    assert excinfo.value.non_retryable is True
    assert "không có máy nào đang liên kết" in str(excinfo.value)


# ── TD-0601: "Ca làm đang chờ" lists only live work ─────────────────────────

@pytest.fixture
def client(pg_store, monkeypatch):
    device_env(monkeypatch)
    ensure_pairing_schema(pg_store)
    yield from device_client(pg_store)


def _degrade(pg_store, run_id: str, device_id: str, lease: str) -> dict:
    job = _queue(pg_store, run_id)
    assert _lease(pg_store, device_id, lease=lease)["job_id"] == job["job_id"]
    with pg_store._conn() as c:
        jobs_module.report(pg_store, c, job_id=job["job_id"], device_id=device_id,
                           status="degraded",
                           degrade_reason=jobs_module.DEGRADE_LOGIN_REQUIRED)
    return job


def test_waiting_list_shows_only_live_work(pg_store, client):
    c, headers = client
    for run_id in ("run_w_live", "run_w_cancelled", "run_w_overdue"):
        seed_run(pg_store, run_id=run_id)
    device_id = seed_device(pg_store, user_sub=OWNER)
    live = _degrade(pg_store, "run_w_live", device_id, "la")
    dead = _degrade(pg_store, "run_w_cancelled", device_id, "lb")
    overdue = _degrade(pg_store, "run_w_overdue", device_id, "lc")
    _end_run(pg_store, "run_w_cancelled")
    _expire(pg_store, overdue["job_id"])

    response = c.get("/devices/jobs/waiting", headers=headers[OWNER])
    assert response.status_code == 200, response.text
    listed = {item["job_id"] for item in response.json()["items"]}
    assert live["job_id"] in listed
    assert dead["job_id"] not in listed, "việc của ca đã huỷ vẫn hiện trong danh sách chờ"
    assert overdue["job_id"] not in listed
