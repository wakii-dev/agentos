"""Machine login checks — R-13 / R-20c / D-11 (spec teach-recorded-workflow-e2e, T-4).

Red when removed:
* one probe per distinct (machine, origin, profile) of the version's machine steps —
  a map row with `login_policy = fresh` is its own isolated profile (R-20b);
* a scheduled check is idempotent per firing (unique index) and only runs inside the
  tenant's lead time; an offline machine is told once and the job still queues;
* `login_required` opens the sign-in page in the SAME profile and tells the owner ONCE;
* only the machine's owner may check / open; an offline machine cannot be opened.
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta

import pytest

from services.runtime import session_scheduled_gate as gate
from services.runtime.devices import login_notice, session_probe
from services.runtime.map_step import profile_key
from services.runtime.tenant_config_store import set_value
from services.tests._de_support import OTHER, OWNER, TENANT, seed_device
from services.tests._teach_rec_device_support import (  # noqa: F401 — fixtures
    client, internal_post, rows, seed_recording, sent, signer,
)

WF = "wf_probe_1"
MAP_RECORDING = "rec_map"
DEVICE_STEP = {"id": "fetch_bi__device", "type": "activity", "activity": "edge_dispatch",
               "inputs": {"kind": "replay_web", "recording_id": "rec_bi",
                          "step_id": "fetch_bi__device",
                          "profile": {"mode": "default", "key": None, "label": None}}}
MAP_STEP = {"id": "map_0", "type": "noop", "kind": "map", "map": {
    "over": {"param_set_id": None},
    "body": {"device": {"id": "fetch_0__device", "type": "activity",
                        "activity": "edge_dispatch",
                        "inputs": {"kind": "replay_web", "recording_id": MAP_RECORDING}},
             "skill": {"id": "fetch_0", "type": "ai_generated"}}}}


def _workflow(pg_store, *, login_policy: str = "fresh", steps=None) -> None:
    definition = {"id": WF, "steps": steps or [DEVICE_STEP, MAP_STEP]}
    seed_recording(pg_store, recording_id="rec_bi", steps=[
        {"seq": 1, "action": "navigate", "url": "https://bi.example.test/report"}], config=[],
        target_url="https://bi.example.test/report")
    seed_recording(pg_store, recording_id=MAP_RECORDING, steps=[
        {"seq": 1, "action": "navigate", "url": "https://einvoice.example.test/list"}],
        config=[], target_url="https://einvoice.example.test/list")
    now = pg_store._now()
    with pg_store._conn() as c:
        pg_store._exec(
            c, "INSERT INTO workflows (id, name, domain, status, tenant_id, owner_sub, "
            "created_by, definition_json, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (WF, "Kiểm hoá đơn", "finance", "published", TENANT, OWNER, OWNER,
             pg_store._json(definition), now, now))
        pg_store._exec(
            c, "INSERT INTO workflow_versions (id, workflow_id, tenant_id, version, "
            "definition_json, published_by) VALUES (?,?,?,?,?,?)",
            ("wfv_probe_1", WF, TENANT, "1.0.0", pg_store._json(definition), OWNER))
        pg_store._exec(
            c, "INSERT INTO workflow_param_sets (param_set_id, tenant_id, workflow_id, step_id, "
            "rows, login_policy, created_by) VALUES (?,?,?,?,?,?,?)",
            ("wps_0123456789abcdef", TENANT, WF, "map_0", json.dumps([
                {"row_key": "wpr_1", "label": "Hà Nội", "values": {"branch": "HN"}},
                {"row_key": "wpr_2", "label": "Đà Nẵng", "values": {"branch": "DN"}}]),
             login_policy, OWNER))
        pg_store._exec(
            c, "INSERT INTO notify_recipients (tenant_id, workflow_id, step_id, email, role, "
            "added_by) VALUES (?,?,?,?,'owner',?)",
            (TENANT, WF, "notify_0", "finance.lead@example.test", OWNER))


def _targets(pg_store, **kw):
    with pg_store._conn() as c:
        return session_probe.targets_for_workflow(pg_store, c, tenant_id=TENANT,
                                                  workflow_id=WF, **kw)


# ── targets (R-20) ───────────────────────────────────────────────────────────

def test_each_fresh_map_row_is_its_own_isolated_profile(pg_store):
    _workflow(pg_store)
    targets = sorted(_targets(pg_store), key=lambda t: (t.origin, t.row_label or ""))
    assert [(t.origin, t.profile["mode"], t.row_label) for t in targets] == [
        ("https://bi.example.test", "default", None),
        ("https://einvoice.example.test", "isolated", "Hà Nội"),
        ("https://einvoice.example.test", "isolated", "Đà Nẵng")]
    assert targets[2].profile["key"] == profile_key(TENANT, WF, "map_0", "wpr_2")


def test_a_shared_login_map_is_checked_once_in_the_default_profile(pg_store):
    _workflow(pg_store, login_policy="shared")
    assert sorted((t.origin, t.profile["mode"]) for t in _targets(pg_store)) == [
        ("https://bi.example.test", "default"), ("https://einvoice.example.test", "default")]


# ── manual check (route) ─────────────────────────────────────────────────────

def test_the_owner_checks_now_one_l0_job_per_target_pinned_to_their_machine(client, pg_store):
    api, headers = client
    _workflow(pg_store)
    device_id = seed_device(pg_store, user_sub=OWNER)

    out = api.post("/devices/probes", headers=headers[OWNER], json={"workflow_id": WF})

    assert out.status_code == 202, out.text
    items = out.json()["items"]
    assert len(items) == 3 and {i["result"] for i in items} == {"pending"}
    jobs = rows(pg_store, "SELECT kind, device_id, run_id, payload, profile FROM edge_jobs "
                "WHERE probe_id IS NOT NULL")
    assert len(jobs) == 3
    assert all(j["kind"] == "session_probe" and j["device_id"] == device_id
               and j["run_id"] is None and j["payload"]["level"] == 0 for j in jobs)
    assert sorted(j["profile"]["mode"] for j in jobs) == ["default", "isolated", "isolated"]


def test_someone_else_cannot_check_or_open(client, pg_store):
    api, headers = client
    _workflow(pg_store)
    seed_device(pg_store, user_sub=OWNER)
    seed_device(pg_store, user_sub=OTHER, pubkey="8" * 43)
    assert api.post("/devices/probes", headers=headers[OTHER],
                    json={"workflow_id": WF}).status_code == 404
    probe_id = api.post("/devices/probes", headers=headers[OWNER],
                        json={"workflow_id": WF}).json()["items"][0]["probe_id"]
    assert api.post(f"/devices/probes/{probe_id}/open-login",
                    headers=headers[OTHER]).status_code == 404
    opened = api.post(f"/devices/probes/{probe_id}/open-login", headers=headers[OWNER])
    assert opened.status_code == 202 and opened.json()["job_id"].startswith("ej_")


def test_an_offline_machine_is_told_once_and_gets_no_manual_job(client, pg_store, sent):  # noqa: F811
    api, headers = client
    _workflow(pg_store)
    seed_device(pg_store, user_sub=OWNER, online=False)

    items = api.post("/devices/probes", headers=headers[OWNER],
                     json={"workflow_id": WF}).json()["items"]

    assert {i["result"] for i in items} == {"offline"} and all(i["job_id"] is None
                                                               for i in items)
    assert len(sent) == 3  # one notice per (origin, profile)
    assert asyncio.run(login_notice.notify_probe(pg_store, items[0]["probe_id"])) is False
    assert len(sent) == 3
    assert api.post(f"/devices/probes/{items[0]['probe_id']}/open-login",
                    headers=headers[OWNER]).status_code == 409


# ── the machine's answer ─────────────────────────────────────────────────────

def test_login_required_opens_the_sign_in_page_in_the_same_profile(client, pg_store, sent):  # noqa: F811
    api, headers = client
    _workflow(pg_store)
    device_id = seed_device(pg_store, user_sub=OWNER)
    items = api.post("/devices/probes", headers=headers[OWNER],
                     json={"workflow_id": WF}).json()["items"]
    isolated = next(i for i in items if i["row_label"] == "Đà Nẵng")
    for i in range(3):
        internal_post(api, f"/internal/edge/devices/{device_id}/lease", {"lease_id": f"l{i}"})

    internal_post(api, f"/internal/edge/jobs/{isolated['job_id']}/report",
                  {"device_id": device_id, "status": "degraded",
                   "degrade_reason": "login_required"})

    probe = rows(pg_store, "SELECT result, notified_at FROM device_session_probes "
                 "WHERE probe_id = ?", (isolated["probe_id"],))[0]
    assert probe["result"] == "login_required" and probe["notified_at"] is not None
    opened = rows(pg_store, "SELECT kind, profile, payload FROM edge_jobs WHERE probe_id = ? "
                  "AND kind = 'open_login'", (isolated["probe_id"],))
    assert len(opened) == 1
    assert opened[0]["profile"]["key"] == profile_key(TENANT, WF, "map_0", "wpr_2")
    assert opened[0]["payload"]["label"] == "Đăng nhập cho: Đà Nẵng"
    assert len(sent) == 1 and "Đà Nẵng" in sent[0]["text"]
    inbox = rows(pg_store, "SELECT task_type, assignee FROM human_tasks WHERE workflow_id = ?",
                 (WF,))
    assert inbox == [{"task_type": "login_required", "assignee": OWNER}]

    ok = next(i for i in items if i["profile_mode"] == "default")
    internal_post(api, f"/internal/edge/jobs/{ok['job_id']}/report",
                  {"device_id": device_id, "status": "succeeded"})
    assert rows(pg_store, "SELECT result FROM device_session_probes WHERE probe_id = ?",
                (ok["probe_id"],))[0]["result"] == "ok"
    assert len(sent) == 1


# ── before a scheduled firing ───────────────────────────────────────────────

def _schedule(pg_store, cron: str = "0 8 3 * *") -> datetime:
    with pg_store._conn() as c:
        pg_store._exec(c, "INSERT INTO workflow_schedules (id, tenant_id, workflow_id, cron, "
                       "timezone, created_by) VALUES (?,?,?,?,?,?)",
                       ("sch_probe_1", TENANT, WF, cron, "Asia/Ho_Chi_Minh", OWNER))
    from croniter import croniter
    from zoneinfo import ZoneInfo

    return croniter(cron, datetime.now(ZoneInfo("Asia/Ho_Chi_Minh"))).get_next(datetime)


def test_a_firing_inside_the_lead_time_is_checked_once(pg_store, sent):  # noqa: F811
    _workflow(pg_store)
    seed_device(pg_store, user_sub=OWNER)
    firing = _schedule(pg_store)

    assert gate.probe_upcoming_firings(pg_store, now=firing - timedelta(hours=2)) == 0
    assert gate.probe_upcoming_firings(pg_store, now=firing - timedelta(minutes=10)) == 1
    gate.probe_upcoming_firings(pg_store, now=firing - timedelta(minutes=5))  # re-sent tick
    # the firing itself re-asserts the same firing: still no duplicate
    gate._probe_firing(pg_store, gate._schedule_rows(pg_store, workflow_id=WF)[0], firing)

    probes = rows(pg_store, "SELECT firing_at FROM device_session_probes")
    assert len(probes) == 3 and {p["firing_at"] for p in probes} == {firing}
    assert len(rows(pg_store, "SELECT 1 FROM edge_jobs WHERE kind = 'session_probe'")) == 3


def test_the_lead_time_is_tenant_data(pg_store):
    _workflow(pg_store)
    seed_device(pg_store, user_sub=OWNER)
    firing = _schedule(pg_store)
    set_value(pg_store, TENANT, session_probe.TENANT_KEY_PROBE_LEAD, "180")
    assert gate.probe_upcoming_firings(pg_store, now=firing - timedelta(hours=2)) == 1


def test_a_scheduled_check_of_an_offline_machine_queues_and_tells(pg_store, sent):  # noqa: F811
    _workflow(pg_store)
    seed_device(pg_store, user_sub=OWNER, online=False)
    firing = _schedule(pg_store)
    gate.probe_upcoming_firings(pg_store, now=firing - timedelta(minutes=10))

    probes = rows(pg_store, "SELECT result, job_id FROM device_session_probes")
    assert {p["result"] for p in probes} == {"offline"} and all(p["job_id"] for p in probes)
    assert len(sent) == 3
