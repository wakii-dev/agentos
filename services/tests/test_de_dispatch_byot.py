"""BYOT routing, revocation and the waiting states — the rules that must not bend.

Each test here is written so that removing the guard it covers turns it RED:

* `test_a_job_is_never_offered_to_another_persons_machine` — delete the
  `user_scope` predicate from `jobs.lease_next` and the other person's laptop
  leases the job.
* `test_revoking_a_machine_stops_its_undelivered_work` — drop the
  `cancel_for_device` call from `registry.revoke` and the job stays `queued`.
* `test_no_machine_means_the_step_waits_and_the_job_survives` — have
  `edge_dispatch` return instead of raise and the assertion on `EdgeStepWaiting`
  fails; delete the `create_or_reuse` call and the surviving-job assertion fails.

Real Postgres (`pg_store`), real SQL, no doubles: the predicate under test *is*
the SQL, so a mocked store would prove nothing.
"""
from __future__ import annotations

import asyncio

import pytest

from services.runtime import devices
from services.runtime.activities import edge_dispatch as dispatch
from services.runtime.devices import jobs as jobs_module
from services.tests._de_support import (
    OTHER, OWNER, TENANT, job_row, seed_device, seed_run,
)


def _queue_job(pg_store, *, run_id: str, user_scope: str, kind: str = "replay_web",
               step_id: str = "tai-bang-ke", timeout_s: int = 600) -> dict:
    with pg_store._conn() as c:
        return jobs_module.create_or_reuse(
            pg_store, c, tenant_id=TENANT, run_id=run_id, step_id=step_id,
            kind=kind, payload={"recording_id": "rec_demo"},
            user_scope=user_scope, timeout_s=timeout_s)


def _lease(pg_store, device_id: str, lease: str = "lease_1"):
    with pg_store._conn() as c:
        return jobs_module.lease_next(
            pg_store, c, device_id=device_id, lease_id=lease, lease_pod="pod-a")


# ── A. The job only ever reaches the machine of the person who started it ────

def test_a_job_is_never_offered_to_another_persons_machine(pg_store):
    """Two people, one tenant, both laptops online. The job belongs to one."""
    seed_run(pg_store, run_id="run_byot_1", initiator=f"user:{OWNER}")
    owner_device = seed_device(pg_store, user_sub=OWNER)
    other_device = seed_device(pg_store, user_sub=OTHER, pubkey="2" * 43)
    job = _queue_job(pg_store, run_id="run_byot_1", user_scope=OWNER)

    # The other person's machine polls first and must come away with nothing.
    assert _lease(pg_store, other_device) is None, (
        "một máy của người khác đã nhận được việc của người chạy ca làm")
    assert job_row(pg_store, job["job_id"])["status"] == "queued"

    leased = _lease(pg_store, owner_device, lease="lease_owner")
    assert leased is not None and leased["job_id"] == job["job_id"]
    assert leased["device_id"] == owner_device
    assert leased["status"] == "leased"


def test_a_job_pinned_to_one_machine_is_not_offered_to_the_owners_other_machine(
        pg_store):
    """Once leased, the pin holds: the same person's second laptop gets nothing.

    Otherwise a person with two machines could run one step twice.
    """
    seed_run(pg_store, run_id="run_byot_2", initiator=f"user:{OWNER}")
    first = seed_device(pg_store, user_sub=OWNER)
    second = seed_device(pg_store, user_sub=OWNER, pubkey="3" * 43)
    _queue_job(pg_store, run_id="run_byot_2", user_scope=OWNER)

    assert _lease(pg_store, first, lease="l1") is not None
    assert _lease(pg_store, second, lease="l2") is None


def test_a_machine_without_the_capability_skips_the_job_instead_of_failing_it(
        pg_store):
    """A browser-only laptop leaves a `file_read` job for a machine that may read.

    Skipping (not failing) is the point: another machine of the same person may
    hold the grant, and failing here would end the shift for no reason.
    """
    seed_run(pg_store, run_id="run_byot_3", initiator=f"user:{OWNER}")
    browser_only = seed_device(pg_store, user_sub=OWNER,
                               capabilities=["replay_web"])
    job = _queue_job(pg_store, run_id="run_byot_3", user_scope=OWNER,
                     kind="file_read")

    assert _lease(pg_store, browser_only) is None
    assert job_row(pg_store, job["job_id"])["status"] == "queued"

    with_grant = seed_device(pg_store, user_sub=OWNER, pubkey="4" * 43,
                             capabilities=["replay_web", "file.read"])
    leased = _lease(pg_store, with_grant, lease="l_grant")
    assert leased is not None and leased["job_id"] == job["job_id"]


# ── B. Revoking a machine stops its undelivered work ────────────────────────

def test_revoking_a_machine_stops_its_undelivered_work(pg_store):
    """Revoke → the leased job is no longer deliverable, and says why."""
    seed_run(pg_store, run_id="run_revoke_1", initiator=f"user:{OWNER}")
    device_id = seed_device(pg_store, user_sub=OWNER)
    job = _queue_job(pg_store, run_id="run_revoke_1", user_scope=OWNER)
    assert _lease(pg_store, device_id, lease="l_before") is not None

    with pg_store._conn() as c:
        result = devices.revoke(
            pg_store, c, tenant_id=TENANT, device_id=device_id,
            actor_sub=OWNER, reason="máy bị mất")

    assert result["status"] == "revoked"
    assert result["cancelled_jobs"] == 1
    after = job_row(pg_store, job["job_id"])
    assert after["status"] == "degraded"
    assert after["degrade_reason"] == jobs_module.DEGRADE_DEVICE_REVOKED
    # And the machine can no longer be handed anything, even if it still holds a
    # socket: `lease_next` re-reads the status.
    assert _lease(pg_store, device_id, lease="l_after") is None


def test_revoking_one_machine_leaves_the_owners_unpinned_work_alone(pg_store):
    """Work merely *scoped* to the person stays queued for their other laptop.

    Degrading it as well would turn "I lost one laptop" into "my shift died".
    """
    seed_run(pg_store, run_id="run_revoke_2", initiator=f"user:{OWNER}")
    lost = seed_device(pg_store, user_sub=OWNER)
    job = _queue_job(pg_store, run_id="run_revoke_2", user_scope=OWNER)

    with pg_store._conn() as c:
        devices.revoke(pg_store, c, tenant_id=TENANT, device_id=lost,
                        actor_sub=OWNER, reason="")

    assert job_row(pg_store, job["job_id"])["status"] == "queued"
    replacement = seed_device(pg_store, user_sub=OWNER, pubkey="5" * 43)
    assert _lease(pg_store, replacement, lease="l_new") is not None


def test_a_revoked_machine_cannot_keep_itself_looking_alive(pg_store):
    """A heartbeat from a revoked machine is refused, so presence cannot lie."""
    device_id = seed_device(pg_store, user_sub=OWNER)
    with pg_store._conn() as c:
        devices.revoke(pg_store, c, tenant_id=TENANT, device_id=device_id,
                        actor_sub=OWNER, reason="")
        assert devices.touch_presence(pg_store, c, device_id=device_id) is False


def test_a_revoked_key_cannot_be_re_enrolled(pg_store):
    """Re-sending a revoked machine's key is a conflict, not a resurrection."""
    device_id = seed_device(pg_store, user_sub=OWNER)
    with pg_store._conn() as c:
        devices.revoke(pg_store, c, tenant_id=TENANT, device_id=device_id,
                        actor_sub=OWNER, reason="")
    with pytest.raises(devices.DeviceRegistryError) as excinfo:
        seed_device(pg_store, user_sub=OWNER)
    assert excinfo.value.reason == "conflict"


def test_one_persons_key_cannot_be_claimed_by_another_person(pg_store):
    """A device credential binds to one identity."""
    seed_device(pg_store, user_sub=OWNER)
    with pytest.raises(devices.DeviceRegistryError) as excinfo:
        seed_device(pg_store, user_sub=OTHER)
    assert excinfo.value.reason == "conflict"


# ── C. No machine means the step waits, and the work survives ───────────────

@pytest.fixture
def no_wait(monkeypatch):
    """Collapse the activity's in-attempt wait so a test does not sleep 25 min."""
    monkeypatch.setattr(dispatch, "MAX_WAIT_SECONDS", 0)
    monkeypatch.setattr(dispatch, "POLL_INTERVAL_SECONDS", 0.01)


def _dispatch(pg_store, run_id: str, **inputs):
    ctx = {"store": pg_store, "run_id": run_id, "vars": {}, "inputs": {}}
    payload = {"kind": "replay_web", "recording_id": "rec_demo",
               "step_id": "tai-bang-ke", "_run_id": run_id} | inputs
    return asyncio.run(dispatch.edge_dispatch(ctx, **payload))


def test_no_machine_means_the_step_waits_and_the_job_survives(pg_store, no_wait):
    """Nothing linked yet → the step parks, and the job is queued for later.

    This is O-5: the 07:00 schedule finds the laptop closed, waits, and the work
    is still there when the person opens it.
    """
    seed_run(pg_store, run_id="run_wait_1", initiator=f"user:{OWNER}")

    with pytest.raises(dispatch.EdgeStepWaiting) as excinfo:
        _dispatch(pg_store, "run_wait_1")

    assert excinfo.value.state == dispatch.WAIT_AWAITING_DEVICE
    assert "chờ máy" in str(excinfo.value).lower() or "chờ" in str(excinfo.value)

    with pg_store._conn() as c:
        job = jobs_module.job_for_step(
            pg_store, c, run_id="run_wait_1", step_id="tai-bang-ke")
    assert job is not None, "việc trên máy phải còn lại để chạy khi mở máy"
    assert job["status"] == "queued"
    assert job["user_scope"] == OWNER
    assert job["device_id"] is None

    # The laptop comes back: the SAME job is leasable, not a second one.
    device_id = seed_device(pg_store, user_sub=OWNER)
    leased = _lease(pg_store, device_id, lease="l_morning")
    assert leased is not None and leased["job_id"] == job["job_id"]


def test_a_retry_of_the_waiting_step_reuses_the_same_job(pg_store, no_wait):
    """Temporal re-runs the activity; the machine must not get two jobs."""
    seed_run(pg_store, run_id="run_wait_2", initiator=f"user:{OWNER}")
    for _ in range(3):
        with pytest.raises(dispatch.EdgeStepWaiting):
            _dispatch(pg_store, "run_wait_2")

    with pg_store._conn() as c:
        rows = pg_store._fetchall(
            c, "SELECT job_id FROM edge_jobs WHERE run_id = ?", ("run_wait_2",))
    assert len(rows) == 1, "mỗi bước chỉ được tạo đúng một việc trên máy"


def test_a_machine_asking_for_a_login_parks_the_step_with_that_reason(
        pg_store, no_wait):
    """O-4: the portal needed an OTP → `awaiting_login`, not a failure."""
    seed_run(pg_store, run_id="run_login_1", initiator=f"user:{OWNER}")
    device_id = seed_device(pg_store, user_sub=OWNER)
    job = _queue_job(pg_store, run_id="run_login_1", user_scope=OWNER)
    _lease(pg_store, device_id, lease="l_login")
    with pg_store._conn() as c:
        jobs_module.report(
            pg_store, c, job_id=job["job_id"], device_id=device_id,
            status="degraded",
            degrade_reason=jobs_module.DEGRADE_LOGIN_REQUIRED)

    with pytest.raises(dispatch.EdgeStepWaiting) as excinfo:
        _dispatch(pg_store, "run_login_1")
    assert excinfo.value.state == dispatch.WAIT_AWAITING_LOGIN
    assert "đăng nhập" in str(excinfo.value)


def test_logging_in_then_resuming_puts_the_same_job_back_in_the_outbox(pg_store):
    """O-4's ending: resume after the OTP, and no completed step is re-run."""
    seed_run(pg_store, run_id="run_login_2", initiator=f"user:{OWNER}")
    device_id = seed_device(pg_store, user_sub=OWNER)
    job = _queue_job(pg_store, run_id="run_login_2", user_scope=OWNER)
    _lease(pg_store, device_id, lease="l_otp")
    with pg_store._conn() as c:
        jobs_module.report(
            pg_store, c, job_id=job["job_id"], device_id=device_id,
            status="degraded",
            degrade_reason=jobs_module.DEGRADE_LOGIN_REQUIRED)
        resumed = jobs_module.requeue(
            pg_store, c, job_id=job["job_id"], tenant_id=TENANT,
            user_scope=OWNER)

    assert resumed["status"] == "queued"
    assert resumed["degrade_reason"] is None
    assert resumed["device_id"] is None, "bỏ ghim máy cũ để máy khác cũng chạy được"
    assert _lease(pg_store, device_id, lease="l_again") is not None


def test_another_person_cannot_resume_your_waiting_job(pg_store):
    seed_run(pg_store, run_id="run_login_3", initiator=f"user:{OWNER}")
    device_id = seed_device(pg_store, user_sub=OWNER)
    job = _queue_job(pg_store, run_id="run_login_3", user_scope=OWNER)
    _lease(pg_store, device_id, lease="l_x")
    with pg_store._conn() as c:
        jobs_module.report(
            pg_store, c, job_id=job["job_id"], device_id=device_id,
            status="degraded",
            degrade_reason=jobs_module.DEGRADE_LOGIN_REQUIRED)
        with pytest.raises(jobs_module.DeviceJobError) as excinfo:
            jobs_module.requeue(pg_store, c, job_id=job["job_id"],
                                 tenant_id=TENANT, user_scope=OTHER)
    assert excinfo.value.reason == "not_found"


def test_a_shift_nobody_started_cannot_run_on_a_machine(pg_store, no_wait):
    """A worker-initiated run has no owner, so there is no machine to use.

    Guessing one — the tenant's first active laptop, say — is how one person's
    session ends up running another person's work.
    """
    seed_run(pg_store, run_id="run_noowner", initiator="worker:wk_robot")
    seed_device(pg_store, user_sub=OWNER)

    with pytest.raises(dispatch.EdgeDispatchError) as excinfo:
        _dispatch(pg_store, "run_noowner")
    assert excinfo.value.reason == "no_owner"
    with pg_store._conn() as c:
        assert jobs_module.job_for_step(
            pg_store, c, run_id="run_noowner", step_id="tai-bang-ke") is None


def test_a_capability_no_machine_holds_fails_fast_instead_of_waiting(
        pg_store, no_wait):
    """Waiting cannot grant a capability, so this is a non-retryable error."""
    seed_run(pg_store, run_id="run_grant", initiator=f"user:{OWNER}")
    seed_device(pg_store, user_sub=OWNER, capabilities=["replay_web"])

    with pytest.raises(dispatch.EdgeStepGrantMissing):
        _dispatch(pg_store, "run_grant", kind="file_read")
    # `ValueError` is in Temporal's default non_retryable list — the mechanism
    # that makes "fails fast" true rather than just intended.
    assert issubclass(dispatch.EdgeStepGrantMissing, ValueError)


# ── E. What travels to the machine (review finding P2-6) ────────────────────

def test_engine_private_inputs_never_travel_to_the_machine(pg_store, no_wait):
    """The payload leaves the cluster; `_`-prefixed inputs are the engine's own.

    Every value the workflow engine threads into an activity is `_`-prefixed,
    and `edge_jobs.payload` is both stored and delivered to a user's laptop.
    Filtering by a hardcoded list meant the next engine key — a session
    reference, a bound credential, an approval id — would travel silently, which
    is the wrong direction to fail in (`devices/__init__.py` invariant 5).

    Red when the prefix rule in `_job_payload` goes back to list-only filtering:
    `_session_ref` below lands in the payload a laptop receives.
    """
    import json

    seed_run(pg_store, run_id="run_payload_1", initiator=f"user:{OWNER}")

    with pytest.raises(dispatch.EdgeStepWaiting):
        _dispatch(pg_store, "run_payload_1", path="bang-ke.xlsx",
                  _session_ref="sess_secret_123",
                  _approval_decision="approved")

    with pg_store._conn() as c:
        job = jobs_module.job_for_step(
            pg_store, c, run_id="run_payload_1", step_id="tai-bang-ke")
    payload = job["payload"]
    if isinstance(payload, str):
        payload = json.loads(payload)

    assert "path" in payload, "dữ liệu bước vẫn phải tới máy"
    assert not [k for k in payload if k.startswith("_")], sorted(payload)
    assert "sess_secret_123" not in json.dumps(payload)


def test_a_job_the_machine_reported_failed_fails_the_step_without_retrying(pg_store, no_wait):
    """O-8k E2E (2026-10-18): the job row is unique per (run_id, step_id), so a Temporal
    retry only re-reads the SAME terminal row — three attempts and minutes of "running"
    for an outcome already decided (e.g. `host_restarted`). Red when the raise is
    retryable again."""
    from temporalio.exceptions import ApplicationError

    seed_run(pg_store, run_id="run_failed_1", initiator=f"user:{OWNER}")
    device_id = seed_device(pg_store, user_sub=OWNER)
    job = _queue_job(pg_store, run_id="run_failed_1", user_scope=OWNER)
    _lease(pg_store, device_id)
    with pg_store._conn() as c:
        jobs_module.report(pg_store, c, job_id=job["job_id"], device_id=device_id,
                           status="failed", error="host_restarted")

    with pytest.raises(ApplicationError) as excinfo:
        _dispatch(pg_store, "run_failed_1")
    assert excinfo.value.non_retryable is True
    assert excinfo.value.type == "EdgeJobFailed"
    assert "host_restarted" in str(excinfo.value)
