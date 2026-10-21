"""`edge_dispatch` for teach-recorded workflows — R-20 profile + D-11 login wait (T-4).

Red when removed:
* the compiled step's `profile` must reach `edge_jobs.profile` (and the frame); an
  isolated step without a key is refused `profile_missing` BEFORE anything is queued;
* a machine step that meets a sign-in page parks the run ONCE (inbox task, run status
  `awaiting_login`, run event `awaiting_login{row_label, profile}`, one FPT Chat) and
  fails `login_timeout` past the tenant's login wait;
* the host's `account_mismatch` / `profile_*` refusals end the step, never a wait.
"""
from __future__ import annotations

import asyncio

import pytest
from temporalio.exceptions import ApplicationError

from services.runtime.activities import edge_dispatch as dispatch
from services.runtime.devices import artifacts, jobs as jobs_module
from services.runtime.tenant_config_store import set_value
from services.tests._de_support import OWNER, TENANT, WORKFLOW_ID, seed_device, seed_run
from services.tests._teach_rec_device_support import rows, sent, signer  # noqa: F401

KEY = "a" * 64


@pytest.fixture(autouse=True)
def no_wait(monkeypatch, signer):  # noqa: F811
    monkeypatch.setattr(dispatch, "MAX_WAIT_SECONDS", 0)
    monkeypatch.setattr(dispatch, "POLL_INTERVAL_SECONDS", 0.01)


def _dispatch(pg_store, run_id: str, **inputs):
    ctx = {"store": pg_store, "run_id": run_id, "vars": {}, "inputs": {}}
    payload = {"kind": "replay_web", "recording_id": "rec_demo", "step_id": "fetch_0__device[1]",
               "_run_id": run_id} | inputs
    return asyncio.run(dispatch.edge_dispatch(ctx, **payload))


def _job(pg_store, run_id: str) -> dict:
    with pg_store._conn() as c:
        return jobs_module.job_for_step(pg_store, c, run_id=run_id, step_id="fetch_0__device[1]")


def _queue(pg_store, run_id: str, **inputs) -> dict:
    with pytest.raises(dispatch.EdgeStepWaiting):
        _dispatch(pg_store, run_id, **inputs)
    return _job(pg_store, run_id)


ISOLATED = {"profile": {"mode": "isolated", "key": KEY, "label": None},
            "map_item": {"step_id": "map_0", "index": 1, "total": 3, "row_label": "Đà Nẵng",
                         "row_key": "wpr_2"}}  # the compiled shape (S1-C, AD-S1C-5)


# ── R-20: the profile travels, or the step is refused ───────────────────────

def test_the_compiled_profile_reaches_the_job_and_the_frame(pg_store):
    seed_run(pg_store, run_id="run_prof_1")
    job = _queue(pg_store, "run_prof_1", **ISOLATED)
    assert job["profile"] == {"mode": "isolated", "key": KEY, "label": "Đà Nẵng"}
    assert jobs_module.to_wire(job)["profile"]["key"] == KEY
    assert "profile" not in job["payload"] and "map_item" not in job["payload"]


def test_a_step_outside_a_map_runs_in_the_default_profile(pg_store):
    seed_run(pg_store, run_id="run_prof_2")
    assert _queue(pg_store, "run_prof_2")["profile"]["mode"] == "default"


def test_an_isolated_step_without_a_key_is_refused_before_queuing(pg_store):
    seed_run(pg_store, run_id="run_prof_3")
    with pytest.raises(ApplicationError) as excinfo:
        _dispatch(pg_store, "run_prof_3", profile={"mode": "isolated", "key": None})
    assert excinfo.value.type == "EdgeProfileMissing" and excinfo.value.non_retryable
    assert _job(pg_store, "run_prof_3") is None


@pytest.mark.parametrize("reason", ["account_mismatch", "profile_missing",
                                    "profile_unavailable"])
def test_a_host_account_or_profile_refusal_ends_the_step(pg_store, reason):
    seed_run(pg_store, run_id=f"run_deny_{reason}")
    job = _queue(pg_store, f"run_deny_{reason}")
    with pg_store._conn() as c:
        pg_store._exec(c, "UPDATE edge_jobs SET status = 'degraded', degrade_reason = ? "
                       "WHERE job_id = ?", (reason, job["job_id"]))
    with pytest.raises(ApplicationError) as excinfo:
        _dispatch(pg_store, f"run_deny_{reason}")
    assert excinfo.value.type == "EdgeJobDenied" and excinfo.value.non_retryable


# ── D-11: the login wait ─────────────────────────────────────────────────────

def _login_needed(pg_store, run_id: str, ago: str = "1 minute") -> dict:
    seed_run(pg_store, run_id=run_id)
    seed_device(pg_store, user_sub=OWNER)
    with pg_store._conn() as c:
        pg_store._exec(c, "INSERT INTO notify_recipients (tenant_id, workflow_id, step_id, "
                       "email, role, added_by) VALUES (?,?,?,?,'owner',?) ON CONFLICT DO NOTHING",
                       (TENANT, WORKFLOW_ID, "notify_0", "finance.lead@example.test", OWNER))
    job = _queue(pg_store, run_id, **ISOLATED)
    with pg_store._conn() as c:
        pg_store._exec(c, "UPDATE edge_jobs SET status = 'degraded', degrade_reason = "
                       f"'login_required', finished_at = NOW() - interval '{ago}' "
                       "WHERE job_id = ?", (job["job_id"],))
    return job


def test_a_sign_in_page_parks_the_run_once_and_tells_the_owner_once(pg_store, sent):  # noqa: F811
    _login_needed(pg_store, "run_login_1")
    for _ in range(2):
        with pytest.raises(dispatch.EdgeStepWaiting) as excinfo:
            _dispatch(pg_store, "run_login_1", **ISOLATED)
        assert excinfo.value.state == dispatch.WAIT_AWAITING_LOGIN

    assert rows(pg_store, "SELECT status FROM runs WHERE run_id = ?",
                ("run_login_1",))[0]["status"] == "awaiting_login"
    tasks = rows(pg_store, "SELECT step_id, assignee FROM human_tasks WHERE run_id = ? "
                 "AND task_type = 'login_required'", ("run_login_1",))
    assert tasks == [{"step_id": "fetch_0__device[1]", "assignee": OWNER}]
    events = rows(pg_store, "SELECT payload_json FROM audit_events WHERE run_id = ? "
                  "AND event_type = 'awaiting_login'", ("run_login_1",))
    assert len(events) == 1
    payload = events[0]["payload_json"]
    payload = payload if isinstance(payload, dict) else __import__("json").loads(payload)
    assert payload["row_label"] == "Đà Nẵng" and payload["profile_mode"] == "isolated"
    assert payload["profile_key"] == KEY and payload["origin"] == "https://portal.example.test"
    assert len(sent) == 1 and sent[0]["recipients"] == ["finance.lead@example.test"]


def test_past_the_login_wait_the_step_fails_login_timeout(pg_store, sent):  # noqa: F811
    job = _login_needed(pg_store, "run_login_2", ago="5 hours")
    with pytest.raises(ApplicationError) as excinfo:
        _dispatch(pg_store, "run_login_2", **ISOLATED)
    assert excinfo.value.type == "EdgeLoginTimeout" and excinfo.value.non_retryable
    assert "login_timeout" in str(excinfo.value)
    with pg_store._conn() as c:
        after = jobs_module.get_job(pg_store, c, job_id=job["job_id"])
    assert (after["status"], after["error"]) == ("failed", "login_timeout")
    assert len(sent) == 1 and "login_timeout" in sent[0]["text"]


def test_the_login_wait_is_tenant_data(pg_store, sent):  # noqa: F811
    _login_needed(pg_store, "run_login_3", ago="3 minutes")
    set_value(pg_store, TENANT, "devices.login_wait_minutes", "2")
    with pytest.raises(ApplicationError) as excinfo:
        _dispatch(pg_store, "run_login_3", **ISOLATED)
    assert excinfo.value.type == "EdgeLoginTimeout"


def test_after_the_login_the_run_is_unparked(pg_store, sent, monkeypatch):  # noqa: F811
    job = _login_needed(pg_store, "run_login_4")
    with pytest.raises(dispatch.EdgeStepWaiting):
        _dispatch(pg_store, "run_login_4", **ISOLATED)
    key = job["payload"]["upload"]["object_key"]
    monkeypatch.setattr(artifacts, "_stored_size", lambda k: 5)
    with pg_store._conn() as c:
        pg_store._exec(c, "UPDATE edge_jobs SET status = 'succeeded', degrade_reason = NULL, "
                       "result_ref = ?::jsonb WHERE job_id = ?",
                       (pg_store._json({"object_key": key, "sha256": "b" * 64, "bytes": 5}),
                        job["job_id"]))
    out = _dispatch(pg_store, "run_login_4", **ISOLATED)
    assert out["object_key"] == key
    assert rows(pg_store, "SELECT status FROM runs WHERE run_id = ?",
                ("run_login_4",))[0]["status"] == "running"
    assert rows(pg_store, "SELECT status FROM human_tasks WHERE run_id = ?",
                ("run_login_4",))[0]["status"] != "pending"


# ── S1-I: run-stream frames of a map child (R-7 / R-16) ─────────────────────

@pytest.fixture()
def frames(monkeypatch):
    """Every frame the ONE validated publisher (``services.api.run_frames``) emits."""
    from services.api import run_frames

    seen: list[tuple[str, dict]] = []
    monkeypatch.setattr(run_frames.sse_bus, "publish_sync",
                        lambda topic, kind, data, **_: seen.append((kind, dict(data))) or 1)
    return seen


def test_a_map_child_reports_running_awaiting_login_then_ok(pg_store, sent, frames,  # noqa: F811
                                                            monkeypatch):
    job = _login_needed(pg_store, "run_frames_1")
    for _ in range(2):
        with pytest.raises(dispatch.EdgeStepWaiting):
            _dispatch(pg_store, "run_frames_1", **ISOLATED)
    key = job["payload"]["upload"]["object_key"]
    monkeypatch.setattr(artifacts, "_stored_size", lambda k: 5)
    with pg_store._conn() as c:
        pg_store._exec(c, "UPDATE edge_jobs SET status = 'succeeded', degrade_reason = NULL, "
                       "result_ref = ?::jsonb WHERE job_id = ?",
                       (pg_store._json({"object_key": key, "sha256": "b" * 64, "bytes": 5}),
                        job["job_id"]))
    _dispatch(pg_store, "run_frames_1", **ISOLATED)
    items = [d["status"] for k, d in frames if k == "map_item"]
    assert items[-1] == "ok" and items.count("awaiting_login") == 1 and "running" in items
    item = next(d for k, d in frames if k == "map_item")
    assert item == {"step_id": "map_0", "child_step_id": "fetch_0__device[1]", "index": 1,
                    "total": 3, "row_label": "Đà Nẵng", "status": item["status"]}
    [login] = [d for k, d in frames if k == "awaiting_login"]
    assert login == {"step_id": "fetch_0__device[1]", "job_id": job["job_id"],
                     "origin": "https://portal.example.test", "row_label": "Đà Nẵng",
                     "profile_mode": "isolated", "profile_key": KEY}  # no audit extras


def test_a_wrong_account_names_the_map_item(pg_store, frames):
    seed_run(pg_store, run_id="run_frames_2")
    job = _queue(pg_store, "run_frames_2", **ISOLATED)
    with pg_store._conn() as c:
        pg_store._exec(c, "UPDATE edge_jobs SET status = 'degraded', "
                       "degrade_reason = 'account_mismatch' WHERE job_id = ?", (job["job_id"],))
    with pytest.raises(ApplicationError):
        _dispatch(pg_store, "run_frames_2", **ISOLATED)
    assert [d["status"] for k, d in frames if k == "map_item"][-1] == "account_mismatch"


def test_a_step_outside_a_map_emits_no_map_item(pg_store, frames):
    seed_run(pg_store, run_id="run_frames_3")
    _queue(pg_store, "run_frames_3")
    assert not [k for k, _ in frames if k == "map_item"]


def test_a_map_item_goes_through_the_one_validated_publisher(frames):
    """``map_step.publish_map_item`` reaches ``run_frames.publish_run_frame``: a frame
    outside its contract shape is refused loudly, never published and never swallowed
    as a bus hiccup (red when the emitter calls ``sse_bus.publish_sync`` directly)."""
    from services.api.run_frames import RunFrameInvalid
    from services.runtime.map_step import publish_map_item

    with pytest.raises(RunFrameInvalid):
        publish_map_item(run_id="run_frames_4", status="ok", tenant_id=TENANT,
                         item={"step_id": "map_0", "index": 3, "total": 3})
    assert frames == []
