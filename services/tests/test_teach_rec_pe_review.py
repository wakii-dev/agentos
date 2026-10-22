"""Review Pass 1 — devices area (spec teach-recorded-workflow-e2e; findings DEV-1…DEV-16).

Each test is red when the fix it names is reverted:

| Test | Finding | Red when… |
|---|---|---|
| settled run-less job: no requeue, not "waiting" | DEV-1 | `requeue` takes a run-less job / the waiting list shows it |
| expired probe → offline + one notice | DEV-2 | an expired check stays `pending`, nobody is told |
| expired test replay settles in the sweep | DEV-2 | evidence stays `pending` behind a dead job |
| another owner's param-set row | DEV-3 | a `wpr_…` key of someone else's workflow is used |
| a co-worker's provisional recording | DEV-4 | test replay / attach reach it by id |
| a parked run after a notified probe | DEV-5 | a second FPT Chat + a second open inbox task |
| one poison schedule | DEV-6 | the sweep stops for every schedule after it |
| report settles off the event loop | DEV-7 | the report runs inline in the async handler |
| step-list save keeps recorded content | DEV-8 | a save rewrites selectors / url without re-recording |
| empty account-check value | DEV-10 | `expected: ""` reaches the laptop |
| offline, then login_required | DEV-11 | the "cần đăng nhập" notice is swallowed |
| ownership before settle-on-read | DEV-12 | a non-owner's read runs the settle |
| one runner definition / the fired schedule | DEV-13 | the manual check and the sweep disagree |
| a re-sent tick | DEV-16 | targets are recomputed every pass |
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone

import pytest

from services.runtime import session_scheduled_gate as gate
from services.runtime.activities import edge_dispatch as dispatch
from services.runtime.devices import (
    jobs as jobs_module, login_notice, replay_payload, replay_test, session_probe,
)
from services.runtime.devices.step_recordings import StepRecordingError, prepare_step_list
from services.tests._de_support import OTHER, OWNER, TENANT, WORKFLOW_ID, seed_device, seed_run
from services.tests._teach_rec_device_support import (  # noqa: F401 — fixtures
    DOWNLOAD_STEPS, client, internal_post, rows, seed_recording, sent, signer,
    teach_session, typed_schema,
)

WF = "wf_pe_review"
REC = "rec_pe_bi"
ORIGIN = "https://bi.example.test"


def _workflow(pg_store, *, wf_id: str = WF, owner: str = OWNER, owner_sub: str | None = None,
              recording_id: str = REC) -> None:
    step = {"id": "fetch__device", "type": "activity", "activity": "edge_dispatch",
            "inputs": {"kind": "replay_web", "recording_id": recording_id,
                       "step_id": "fetch__device",
                       "profile": {"mode": "default", "key": None, "label": None}}}
    seed_recording(pg_store, recording_id=recording_id, steps=[
        {"seq": 1, "action": "navigate", "url": f"{ORIGIN}/report"}], config=[],
        target_url=f"{ORIGIN}/report")
    now = pg_store._now()
    with pg_store._conn() as c:
        pg_store._exec(
            c, "INSERT INTO workflows (id, name, domain, status, tenant_id, owner_sub, "
            "created_by, definition_json, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (wf_id, "Báo cáo", "finance", "published", TENANT,
             owner if owner_sub is None else owner_sub, owner,
             pg_store._json({"id": wf_id, "steps": [step]}), now, now))
        pg_store._exec(
            c, "INSERT INTO notify_recipients (tenant_id, workflow_id, step_id, email, role, "
            "added_by) VALUES (?,?,?,?,'owner',?)",
            (TENANT, wf_id, "notify_0", "finance.lead@example.test", owner))


def _schedule(pg_store, *, sid: str, wf_id: str, cron: str = "*/5 * * * *",
              tz: str = "Asia/Ho_Chi_Minh") -> None:
    with pg_store._conn() as c:
        pg_store._exec(c, "INSERT INTO workflow_schedules (id, tenant_id, workflow_id, cron, "
                       "timezone, created_by) VALUES (?,?,?,?,?,?)",
                       (sid, TENANT, wf_id, cron, tz, OWNER))


def _probe(api, headers) -> dict:
    items = api.post("/devices/probes", headers=headers[OWNER],
                     json={"workflow_id": WF}).json()["items"]
    assert len(items) == 1
    return items[0]


# ── DEV-1 ────────────────────────────────────────────────────────────────────

def test_a_settled_runless_job_is_not_requeued_nor_listed_as_waiting(client, pg_store, sent):  # noqa: F811
    api, headers = client
    _workflow(pg_store)
    device_id = seed_device(pg_store, user_sub=OWNER)
    probe = _probe(api, headers)
    internal_post(api, f"/internal/edge/devices/{device_id}/lease", {"lease_id": "l0"})
    internal_post(api, f"/internal/edge/jobs/{probe['job_id']}/report",
                  {"device_id": device_id, "status": "degraded",
                   "degrade_reason": "login_required"})

    retry = api.post(f"/devices/jobs/{probe['job_id']}/retry", headers=headers[OWNER])

    assert retry.status_code == 409, retry.text
    assert rows(pg_store, "SELECT status, device_id FROM edge_jobs WHERE job_id = ?",
                (probe["job_id"],)) == [{"status": "degraded", "device_id": device_id}]
    waiting = api.get("/devices/jobs/waiting", headers=headers[OWNER]).json()["items"]
    assert probe["job_id"] not in {w["job_id"] for w in waiting}


# ── DEV-2 ────────────────────────────────────────────────────────────────────

def _expire(pg_store, where: str, params: tuple) -> None:
    with pg_store._conn() as c:
        pg_store._exec(c, "UPDATE edge_jobs SET timeout_at = NOW() - interval '1 minute' "
                       f"WHERE {where}", params)
    with pg_store._conn() as c:
        jobs_module.expire_overdue(pg_store, c, tenant_id=TENANT)


def test_an_expired_probe_settles_offline_and_the_sweep_tells_once(client, pg_store, sent):  # noqa: F811
    api, headers = client
    _workflow(pg_store)
    seed_device(pg_store, user_sub=OWNER)
    probe = _probe(api, headers)

    _expire(pg_store, "probe_id = ?", (probe["probe_id"],))

    assert rows(pg_store, "SELECT result FROM device_session_probes WHERE probe_id = ?",
                (probe["probe_id"],))[0]["result"] == "offline"
    assert sent == []
    gate.probe_upcoming_firings(pg_store)
    gate.probe_upcoming_firings(pg_store)
    assert len(sent) == 1 and "đang tắt" in sent[0]["text"]


def test_an_expired_test_replay_settles_in_the_sweep_not_only_on_read(client, pg_store,
                                                                     monkeypatch):
    from services.runtime.devices import replay_test_ingest

    monkeypatch.setattr(replay_test_ingest, "_read_object", lambda _key: None)  # no report
    api, headers = client
    seed_device(pg_store, user_sub=OWNER)
    seed_recording(pg_store, recording_id="rec_dl", steps=DOWNLOAD_STEPS, config=typed_schema())
    created = api.post("/devices/test-replays", headers=headers[OWNER], json={
        "teach_session_id": teach_session(), "step_key": "s", "recording_id": "rec_dl",
        "sample": {"date_from": "2026-10-01", "branch": "DN"}})
    etr = created.json()["test_replay_id"]

    _expire(pg_store, "test_replay_id = ?", (etr,))

    assert rows(pg_store, "SELECT verdict, fail_reason FROM edge_test_replays WHERE "
                "test_replay_id = ?", (etr,)) == [{"verdict": "error", "fail_reason": "timeout"}]


# ── DEV-3 / DEV-4 ────────────────────────────────────────────────────────────

def _param_set(pg_store, *, wf_id: str, row_key: str) -> None:
    with pg_store._conn() as c:
        pg_store._exec(
            c, "INSERT INTO workflow_param_sets (param_set_id, tenant_id, workflow_id, step_id, "
            "rows, login_policy, created_by) VALUES (?,?,?,?,?,?,?)",
            (f"wps_{row_key[4:]:0<16}", TENANT, wf_id, "map_0",
             json.dumps([{"row_key": row_key, "label": "Hà Nội", "values": {"branch": "HN"}}]),
             "fresh", OWNER))


def _replay(api, headers, *, recording_id: str = "rec_dl", **extra):
    return api.post("/devices/test-replays", headers=headers[OWNER], json={
        "teach_session_id": teach_session(), "step_key": "s", "recording_id": recording_id,
        "sample": {"date_from": "2026-10-01"}, **extra})


def test_a_param_set_row_of_someone_elses_workflow_answers_like_an_unknown_one(client, pg_store):
    api, headers = client
    seed_device(pg_store, user_sub=OWNER)
    seed_recording(pg_store, recording_id="rec_dl", steps=DOWNLOAD_STEPS, config=typed_schema())
    _workflow(pg_store, wf_id="wf_mine", recording_id="rec_m1")
    _workflow(pg_store, wf_id="wf_theirs", owner=OTHER, recording_id="rec_t1")
    _param_set(pg_store, wf_id="wf_mine", row_key="wpr_aaaa1111")
    _param_set(pg_store, wf_id="wf_theirs", row_key="wpr_bbbb2222")

    assert _replay(api, headers, param_set_row_key="wpr_aaaa1111").status_code == 202
    theirs = _replay(api, headers, param_set_row_key="wpr_bbbb2222")
    unknown = _replay(api, headers, param_set_row_key="wpr_cccc3333")

    assert theirs.status_code == unknown.status_code == 422
    assert theirs.json()["detail"][0]["type"] == "param_invalid"
    assert theirs.json()["detail"][0]["msg"].replace("bbbb2222", "") == \
        unknown.json()["detail"][0]["msg"].replace("cccc3333", "")


def test_a_coworkers_provisional_recording_is_not_reachable_by_id(client, pg_store):
    api, headers = client
    seed_device(pg_store, user_sub=OWNER)
    seed_recording(pg_store, recording_id="rec_theirs", steps=DOWNLOAD_STEPS,
                   config=typed_schema(), session=teach_session(owner=OTHER))
    seed_recording(pg_store, recording_id="rec_mine", steps=DOWNLOAD_STEPS,
                   config=typed_schema(), session=teach_session())
    sample = {"sample": {"date_from": "2026-10-01", "branch": "DN"}}

    assert _replay(api, headers, recording_id="rec_theirs", **sample).status_code == 404
    assert _replay(api, headers, recording_id="rec_mine", **sample).status_code == 202
    attach = api.post("/devices/recordings/rec_theirs/attach", headers=headers[OWNER],
                      json={"teach_session_id": teach_session(), "step_key": "s"})
    assert attach.status_code == 404
    assert rows(pg_store, "SELECT count(*) AS n FROM edge_test_replays "
                "WHERE recording_id = 'rec_theirs'")[0]["n"] == 0


# ── DEV-5 ────────────────────────────────────────────────────────────────────

KEY = "a" * 64
ISOLATED = {"profile": {"mode": "isolated", "key": KEY, "label": None},
            "map_item": {"step_id": "map_0", "index": 1, "total": 3, "row_label": "Đà Nẵng",
                         "row_key": "wpr_2"}}


def _dispatch(pg_store, run_id: str):
    ctx = {"store": pg_store, "run_id": run_id, "vars": {}, "inputs": {}}
    payload = {"kind": "replay_web", "recording_id": "rec_demo",
               "step_id": "fetch_0__device[1]", "_run_id": run_id} | ISOLATED
    return asyncio.run(dispatch.edge_dispatch(ctx, **payload))


def test_a_run_parked_after_a_notified_probe_sends_no_second_notice(pg_store, sent,  # noqa: F811
                                                                    monkeypatch):
    monkeypatch.setattr(dispatch, "MAX_WAIT_SECONDS", 0)
    monkeypatch.setattr(dispatch, "POLL_INTERVAL_SECONDS", 0.01)
    seed_run(pg_store, run_id="run_pe_5")
    device_id = seed_device(pg_store, user_sub=OWNER)
    with pg_store._conn() as c:
        pg_store._exec(c, "INSERT INTO notify_recipients (tenant_id, workflow_id, step_id, "
                       "email, role, added_by) VALUES (?,?,?,?,'owner',?)",
                       (TENANT, WORKFLOW_ID, "notify_0", "finance.lead@example.test", OWNER))
        pg_store._exec(
            c, "INSERT INTO device_session_probes (probe_id, tenant_id, device_id, origin, url, "
            "profile_key, profile_mode, workflow_id, step_id, row_label, firing_at, result, "
            "finished_at) VALUES (?,?,?,?,?,?,?,?,?,?,NOW(),'login_required',NOW())",
            ("dsp_00000000000000a5", TENANT, device_id, "https://portal.example.test",
             "https://portal.example.test/report", KEY, "isolated", WORKFLOW_ID, "map_0",
             "Đà Nẵng"))
    assert asyncio.run(login_notice.notify_probe(pg_store, "dsp_00000000000000a5")) is True
    assert len(sent) == 1
    with pytest.raises(dispatch.EdgeStepWaiting):
        _dispatch(pg_store, "run_pe_5")
    with pg_store._conn() as c:
        pg_store._exec(c, "UPDATE edge_jobs SET status = 'degraded', degrade_reason = "
                       "'login_required', finished_at = NOW() WHERE run_id = ?", ("run_pe_5",))

    with pytest.raises(dispatch.EdgeStepWaiting):
        _dispatch(pg_store, "run_pe_5")

    assert len(sent) == 1  # the probe already told them about this firing
    tasks = rows(pg_store, "SELECT run_id, status FROM human_tasks "
                 "WHERE task_type = 'login_required' ORDER BY created_at")
    assert tasks == [{"run_id": None, "status": "completed"},
                     {"run_id": "run_pe_5", "status": "pending"}]


# ── DEV-6 / DEV-13 / DEV-16 ──────────────────────────────────────────────────

def test_one_unreadable_schedule_does_not_stop_the_sweep(pg_store):
    _workflow(pg_store, wf_id="wf_bad", recording_id="rec_bad")
    _workflow(pg_store, wf_id="wf_good", recording_id="rec_good")
    seed_device(pg_store, user_sub=OWNER)
    _schedule(pg_store, sid="sch_a_bad", wf_id="wf_bad", tz="Mars/Olympus_Mons")
    _schedule(pg_store, sid="sch_b_good", wf_id="wf_good")

    assert gate.probe_upcoming_firings(pg_store, tenant_ids=["long_chau"]) == 0
    assert gate.probe_upcoming_firings(pg_store) == 1

    assert {r["workflow_id"] for r in rows(
        pg_store, "SELECT workflow_id FROM device_session_probes")} == {"wf_good"}


def test_a_re_sent_tick_does_not_recompute_the_targets(pg_store, monkeypatch):
    _workflow(pg_store)
    seed_device(pg_store, user_sub=OWNER)
    from zoneinfo import ZoneInfo

    now = datetime.now(timezone.utc)
    soon = (now + timedelta(minutes=10)).astimezone(ZoneInfo("Asia/Ho_Chi_Minh"))
    _schedule(pg_store, sid="sch_pe_16", wf_id=WF, cron=f"{soon.minute} {soon.hour} * * *")
    calls: list[str] = []
    real = session_probe.create_probes

    def counting(*args, **kwargs):
        calls.append(kwargs["workflow_id"])
        return real(*args, **kwargs)

    monkeypatch.setattr(session_probe, "create_probes", counting)
    gate.probe_upcoming_firings(pg_store, now=now)
    gate.probe_upcoming_firings(pg_store, now=now + timedelta(seconds=30))
    assert calls == [WF]


def test_the_runner_falls_back_like_the_sweep(pg_store):
    _workflow(pg_store, owner_sub="")  # a legacy row: only `created_by`
    with pg_store._conn() as c:
        runner = session_probe.workflow_runner(pg_store, c, tenant_id=TENANT, workflow_id=WF)
    _schedule(pg_store, sid="sch_pe_13", wf_id=WF)
    with pg_store._conn() as c:
        pg_store._exec(c, "UPDATE workflow_schedules SET created_by = '' WHERE id = ?",
                       ("sch_pe_13",))
    swept = gate._schedule_rows(pg_store, workflow_id=WF)[0]["created_by"]
    assert runner == swept == OWNER


def test_the_firing_check_uses_the_schedule_that_fired():
    now = datetime(2026, 11, 3, 1, 2, 30, tzinfo=timezone.utc)  # 08:02:30 ICT
    daily = {"id": "sch_1", "cron": "0 6 * * *", "timezone": "Asia/Ho_Chi_Minh",
             "created_by": OWNER}
    often = {"id": "sch_2", "cron": "*/2 * * * *", "timezone": "Asia/Ho_Chi_Minh",
             "created_by": OWNER}
    row, firing_at = gate._fired_schedule([daily, often], now)
    assert row["id"] == "sch_2" and firing_at.hour == 8 and firing_at.minute == 2


# ── DEV-7 ────────────────────────────────────────────────────────────────────

def test_the_report_and_its_settle_run_off_the_event_loop(client, pg_store, sent,  # noqa: F811
                                                         monkeypatch):
    from services.api import _devices_internal

    api, headers = client
    _workflow(pg_store)
    device_id = seed_device(pg_store, user_sub=OWNER)
    probe = _probe(api, headers)
    internal_post(api, f"/internal/edge/devices/{device_id}/lease", {"lease_id": "l0"})
    threaded: list[str] = []
    real = asyncio.to_thread

    async def spy(fn, *args, **kwargs):
        threaded.append(getattr(fn, "__name__", ""))
        return await real(fn, *args, **kwargs)

    monkeypatch.setattr(_devices_internal.asyncio, "to_thread", spy)
    internal_post(api, f"/internal/edge/jobs/{probe['job_id']}/report",
                  {"device_id": device_id, "status": "succeeded"})
    assert "_apply_report" in threaded
    assert rows(pg_store, "SELECT result FROM device_session_probes WHERE probe_id = ?",
                (probe["probe_id"],))[0]["result"] == "ok"


# ── DEV-8 ────────────────────────────────────────────────────────────────────

URL = "https://portal.example.test/report"
OLD = [{"seq": 1, "action": "navigate", "url": URL},
       {"seq": 2, "action": "click", "selectors": [{"strategy": "css", "value": "#dl"}],
        "url": URL, "effect": "read"}]


def test_a_save_cannot_rewrite_what_was_recorded():
    edited = [dict(OLD[0]), {**OLD[1], "selectors": [{"strategy": "css", "value": "#evil"}]}]
    with pytest.raises(StepRecordingError) as excinfo:
        prepare_step_list(OLD, edited, config=[], old_effect="read")
    assert excinfo.value.reason == "recording_invalid" and "selectors" in str(excinfo.value)


def test_a_save_keeps_recorded_fields_and_takes_only_the_editable_ones():
    edited = [{"seq": 2, "action": "click", "effect": "read", "submits": False},
              {"seq": 1, "action": "navigate", "url": URL}]
    out = prepare_step_list(OLD, edited, config=[], old_effect="read")
    assert out["steps"][0] == {**OLD[1], "seq": 1, "submits": False}
    assert out["steps"][1] == {**OLD[0], "seq": 2}


# ── DEV-10 ───────────────────────────────────────────────────────────────────

def test_an_account_check_without_a_value_fails_at_send_time():
    config = {"schema_version": 2, "params": [
        {"key": "tax_code", "label": "MST", "type": "string", "required": False,
         "mode": "fixed", "check": {"step_seq": 2, "op": "equals"}}]}
    with pytest.raises(replay_payload.ReplayPayloadError) as excinfo:
        replay_payload.account_checks(config, {"tax_code": "  "})
    assert (excinfo.value.reason, excinfo.value.key) == ("param_missing", "tax_code")
    assert replay_payload.account_checks(config, {"tax_code": "0101"})[0]["expected"] == "0101"


# ── DEV-11 ───────────────────────────────────────────────────────────────────

def test_an_offline_notice_does_not_swallow_the_login_notice(client, pg_store, sent):  # noqa: F811
    api, headers = client
    _workflow(pg_store)
    seed_device(pg_store, user_sub=OWNER, online=False)
    probe = _probe(api, headers)
    assert len(sent) == 1 and "đang tắt" in sent[0]["text"]

    with pg_store._conn() as c:
        ids = session_probe.ingest(pg_store, c, {
            "kind": "session_probe", "probe_id": probe["probe_id"], "status": "degraded",
            "degrade_reason": "login_required"})
    for probe_id in ids:
        asyncio.run(login_notice.notify_probe(pg_store, probe_id))
    asyncio.run(login_notice.notify_probe(pg_store, probe["probe_id"]))

    assert len(sent) == 2 and "Cần đăng nhập" in sent[1]["text"]


# ── DEV-12 ───────────────────────────────────────────────────────────────────

def test_a_non_owner_read_never_runs_the_settle(client, pg_store, monkeypatch):
    api, headers = client
    seed_device(pg_store, user_sub=OWNER)
    seed_recording(pg_store, recording_id="rec_dl", steps=DOWNLOAD_STEPS, config=typed_schema())
    etr = _replay(api, headers, sample={"date_from": "2026-10-01", "branch": "DN"}
                  ).json()["test_replay_id"]
    settles: list[str] = []
    real = replay_test.get

    def spy(*args, **kwargs):
        settles.append(kwargs["test_replay_id"])
        return real(*args, **kwargs)

    monkeypatch.setattr(replay_test, "get", spy)
    assert api.get(f"/devices/test-replays/{etr}", headers=headers[OTHER]).status_code == 404
    assert api.get(f"/devices/test-replays/{etr}/screenshot",
                   headers=headers[OTHER]).status_code == 404
    assert settles == []
    assert api.get(f"/devices/test-replays/{etr}", headers=headers[OWNER]).status_code == 200
    assert settles == [etr]
