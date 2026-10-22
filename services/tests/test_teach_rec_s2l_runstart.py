"""Run start validates typed recording params (spec teach-recorded-workflow-e2e R-5,
S2-L B-3): ``POST /runs`` and a scheduled firing run the ONE check
(``services/runtime/run_param_check.py``) before any run row exists.

| Test | Red when… |
|---|---|
| bad / missing runtime value ⇒ coded error at ``inputs.<key>`` | the check moves or loses its loc |
| iterate + fixed params are not asked for | the mode filter is dropped |
| pending / legacy / unbound recordings are skipped | a missing schema blocks a run |
| POST /runs ⇒ 422 CodedError, no run row | the run door stops calling the check |
| a valid run is not blocked | the check false-blocks |
| scheduled firing ⇒ non-retryable ParamInvalid, no run row | the schedule door stops checking |
| schedule_now uses the schedule's zone, refuses a bad one (MAP-12) | the tz lookup falls back silently or reads another tenant |
"""
from __future__ import annotations

import asyncio
import json

import pytest
from pytest import MonkeyPatch

from ._de_support import OWNER, TENANT, seed_recording

STEPS = [
    {"seq": 1, "action": "navigate", "url": "https://portal.example.test/report"},
    {"seq": 2, "action": "input", "value": "x", "selectors": [{"strategy": "css", "value": "#a"}]},
    {"seq": 3, "action": "input", "value": "y", "selectors": [{"strategy": "css", "value": "#b"}]},
    {"seq": 4, "action": "input", "value": "z", "selectors": [{"strategy": "css", "value": "#c"}]},
]
SCHEMA = {"schema_version": 2, "expectations": None, "params": [
    {"key": "branch", "label": "Chi nhánh", "type": "enum", "enum_values": ["HN", "DN"],
     "required": True, "mode": "runtime", "bind": {"step_seq": 2, "field": "value"}},
    {"key": "date_from", "label": "Từ ngày", "type": "date", "format": "dd/MM/yyyy",
     "required": True, "mode": "relative", "default": {"relative": "M-1:SOM"},
     "bind": {"step_seq": 3, "field": "value"}},
    {"key": "store_code", "label": "Mã cửa hàng", "type": "text", "required": True,
     "mode": "iterate", "bind": {"step_seq": 4, "field": "value"}},
]}
REC = "rec_s2l_runstart"


def _definition(wf_id: str, recording_id: str = REC) -> dict:
    return {"id": wf_id, "name": "Typed params", "version": "1.0.0", "steps": [
        {"id": "fetch", "type": "ai_generated", "config": {"skill_spec": {
            "skill_id": "fetch", "operations": [{"id": "op_0", "kind": "fetch", "params": {
                "source": "recording", "access_method": "device_recording",
                "recording_id": recording_id}}]}}}]}


def _seed(store, wf_id: str, *, config=SCHEMA) -> None:
    ts = store._now()
    with store._conn() as c:
        store._exec(c, "DELETE FROM workflows WHERE id=?", (wf_id,))
        store._exec(
            c, "INSERT INTO workflows (id, name, description, version, domain, owner_role, "
               "definition_json, status, created_by, created_at, updated_at, published_at, "
               "tenant_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (wf_id, "Typed params", "", "1.0.0", "", "finance.tax_lead",
             store._json(_definition(wf_id)), "published", OWNER, ts, ts, ts, TENANT))
        seed_recording(store, c, recording_id=REC, steps=STEPS, session="ts_s2l_runstart")
        store._exec(c, "UPDATE skill_recordings SET dynamic_param_config=? WHERE id=?",
                    (store._json(config), REC))
        c.commit()


def _runs(store, wf_id: str) -> int:
    with store._conn() as c:
        row = store._fetchone(c, "SELECT COUNT(*) AS n FROM runs WHERE workflow_id=?", (wf_id,))
    return int(dict(row)["n"])


# ── the check itself (pure: loader injected) ────────────────────────────────

def _loader(config):
    return lambda rid, sid: ({"recorded_steps": STEPS, "dynamic_param_config": config}
                             if rid == REC else None)


@pytest.mark.parametrize("inputs,code,reason", [
    ({"branch": "HCM"}, "param_invalid", "enum"),
    ({}, "param_missing", "required"),
    ({"branch": "HN", "date_from": "31/02/2026"}, "param_invalid", "format"),
])
def test_a_bad_or_missing_value_is_a_coded_error_at_inputs(inputs, code, reason):
    from services.runtime.recording_params import ParamInvalid
    from services.runtime.run_param_check import check_run_params

    with pytest.raises(ParamInvalid) as caught:
        check_run_params(_definition("wf_x"), inputs, _loader(SCHEMA))
    err = caught.value.field_error()
    assert (err["type"], err["reason"]) == (code, reason)
    assert err["loc"] == ["body", "inputs", err["key"]]


def test_iterate_and_fixed_params_are_never_asked_for():
    from services.runtime.run_param_check import check_run_params

    schema = json.loads(json.dumps(SCHEMA))
    schema["params"].append({"key": "kind", "label": "Loại", "type": "text",
                             "required": True, "mode": "fixed", "default": "A"})
    # store_code (iterate, required) is absent; date_from falls back to its default.
    check_run_params(_definition("wf_x"), {"branch": "DN"}, _loader(schema))


@pytest.mark.parametrize("config", [
    None, [{"key": "branch", "mode": "runtime"}], {"schema_version": 99, "params": []},
])
def test_unloadable_legacy_or_unreadable_schemas_are_skipped(config):
    from services.runtime.run_param_check import check_run_params

    check_run_params(_definition("wf_x"), {}, _loader(config))
    check_run_params(_definition("wf_x", "rec_pending_1"), {}, _loader(SCHEMA))


# ── POST /runs ───────────────────────────────────────────────────────────────

@pytest.fixture
def app_client(pg_store):
    with MonkeyPatch.context() as mp:
        mp.setenv("AGENTOS_DB_URL", pg_store.dsn)
        mp.setenv("AGENTOS_DEV_AUTH", "1")
        mp.delenv("AGENTOS_TEMPORAL_HOST", raising=False)
        mp.delenv("AGENTOS_REQUIRE_TEMPORAL", raising=False)
        import importlib

        from fastapi.testclient import TestClient

        import services.api.app as app_mod
        importlib.reload(app_mod)
        app_mod._store = pg_store
        try:
            client = TestClient(app_mod.app, raise_server_exceptions=False)
            login = client.post("/auth/login", json={"username": OWNER, "password": "demo"})
            assert login.status_code == 200, login.text
            yield client, {"Authorization": f"Bearer {login.json()['access_token']}"}, pg_store
        finally:
            importlib.reload(app_mod)


def test_post_runs_refuses_a_bad_param_with_a_coded_422_and_no_run_row(app_client):
    client, headers, store = app_client
    _seed(store, "wf_s2l_bad")
    got = client.post("/runs", headers=headers,
                      json={"workflow_id": "wf_s2l_bad", "inputs": {"branch": "HCM"}})
    assert got.status_code == 422, got.text
    [item] = got.json()["detail"]
    assert item == {"loc": ["body", "inputs", "branch"], "msg": item["msg"],
                    "type": "param_invalid", "key": "branch", "reason": "enum"}
    missing = client.post("/runs", headers=headers,
                          json={"workflow_id": "wf_s2l_bad", "inputs": {}})
    assert missing.status_code == 422
    assert missing.json()["detail"][0]["type"] == "param_missing"
    assert _runs(store, "wf_s2l_bad") == 0


def test_post_runs_with_valid_params_is_not_blocked(app_client):
    client, headers, store = app_client
    _seed(store, "wf_s2l_ok")
    got = client.post("/runs", headers=headers,
                      json={"workflow_id": "wf_s2l_ok", "inputs": {"branch": "HN"}})
    assert got.status_code == 200, got.text
    assert _runs(store, "wf_s2l_ok") == 1


# ── scheduled firing ─────────────────────────────────────────────────────────

def _seed_schedule(store, wf_id: str, tz: str, default_inputs: dict) -> None:
    with store._conn() as c:
        store._exec(c, "DELETE FROM workflow_schedules WHERE workflow_id=?", (wf_id,))
        store._exec(
            c, "INSERT INTO workflow_schedules (id, workflow_id, cron_expression, timezone, "
               "enabled, default_inputs, temporal_schedule_id, created_by, tenant_id) "
               "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",  # tenant: the workflow's (TD-1207)
            (f"sched_{wf_id}", wf_id, "0 7 * * *", tz, True, json.dumps(default_inputs),
             f"agentos-sched_{wf_id}", "seed", TENANT))
        c.commit()


def test_a_scheduled_firing_with_a_bad_param_fails_terminally_without_a_run_row():
    from temporalio.exceptions import ApplicationError

    from services.runtime.store import Store
    from services.runtime.workflow import create_scheduled_run

    store = Store()
    _seed(store, "wf_s2l_sched_bad")
    with pytest.raises(ApplicationError) as caught:
        asyncio.run(create_scheduled_run("wf_s2l_sched_bad", {"branch": "HCM"}))
    assert caught.value.type == "ParamInvalid" and caught.value.non_retryable
    assert "param_invalid: branch: enum" in str(caught.value)
    assert _runs(store, "wf_s2l_sched_bad") == 0


def test_a_scheduled_firing_with_valid_params_mints_its_run():
    from services.runtime.store import Store
    from services.runtime.workflow import create_scheduled_run

    store = Store()
    _seed(store, "wf_s2l_sched_ok")
    inputs = {"branch": "DN", "date_from": {"relative": "D-1", "format": "dd/MM/yyyy"}}
    _seed_schedule(store, "wf_s2l_sched_ok", "Asia/Ho_Chi_Minh", inputs)
    boot = asyncio.run(create_scheduled_run("wf_s2l_sched_ok", inputs))
    assert boot["run_id"] and isinstance(boot["inputs"]["date_from"], str)
    assert _runs(store, "wf_s2l_sched_ok") == 1


def test_schedule_now_uses_the_schedule_zone_and_refuses_a_bad_one():
    """Review MAP-12: the zone comes from the workflow's own (tenant-scoped) schedule;
    a stored zone that is not IANA is refused by name (it used to fall back to ICT
    silently), and a workflow without a schedule uses the documented default."""
    from services.runtime.run_param_check import (
        DEFAULT_SCHEDULE_TZ, ScheduleZoneError, schedule_now,
    )
    from services.runtime.store import Store

    store = Store()
    _seed(store, "wf_s2l_tz")
    _seed_schedule(store, "wf_s2l_tz", "Europe/Paris", {})
    assert str(schedule_now(store, "wf_s2l_tz", TENANT).tzinfo) == "Europe/Paris"
    # another tenant never reads this workflow's schedule
    assert str(schedule_now(store, "wf_s2l_tz", "tenant_other").tzinfo) == DEFAULT_SCHEDULE_TZ
    _seed_schedule(store, "wf_s2l_tz", "Not/AZone", {})
    with pytest.raises(ScheduleZoneError):
        schedule_now(store, "wf_s2l_tz", TENANT)
    assert str(schedule_now(store, "wf_s2l_no_schedule", TENANT).tzinfo) == DEFAULT_SCHEDULE_TZ
