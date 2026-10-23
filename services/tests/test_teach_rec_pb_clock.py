"""Review patch PB — relative dates on the run's frozen clock + the map-aware walker
(spec teach-recorded-workflow-e2e R-5 / R-12 / D-5; review MAP-1, MAP-2, MAP-12).

| Test | Red when… |
|---|---|
| send resolves "last month" on the run clock, in the schedule zone | ``_typed_params`` resolves at send time in UTC (MAP-1) |
| a legacy v1 relative resolves on the same clock | the v1 path keeps ``now`` |
| a malformed clock fails the send by name | a bad clock silently becomes "now" |
| a scheduled firing freezes its clock (schedule zone) into the run | no ``_param_clock`` stamped |
| POST /runs freezes the server clock, a client value is dropped | client smuggles a clock / none stamped |
| the walker yields a map body's skill | ``recording_fetch_ops`` skips ``kind: map`` (MAP-2) |
| a required runtime param of a map body is checked at run start | the run-start check misses map bodies |
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime

import pytest

from services.tests.test_teach_rec_map_compile import _build
from services.tests.test_teach_rec_s2l_runstart import (  # noqa: F401 — fixture by import
    SCHEMA, STEPS, _seed, _seed_schedule, app_client,
)

CLOCK_ICT = {"at": "2026-11-01T05:00:00+07:00", "tz": "Asia/Ho_Chi_Minh"}
RELATIVE = {"schema_version": 2, "expectations": None, "params": [
    {"key": "date_from", "label": "Từ ngày", "type": "date", "format": "dd/MM/yyyy",
     "required": True, "mode": "relative", "default": {"relative": "M-1:SOM"},
     "bind": {"step_seq": 2, "field": "value"}}]}


# ── MAP-1: the send resolves on the run's frozen clock ───────────────────────

@pytest.mark.parametrize("clock", [
    CLOCK_ICT,
    # the same instant written in UTC (still the 31st there): the ZONE decides the month
    {"at": "2026-10-31T22:00:00+00:00", "tz": "Asia/Ho_Chi_Minh"},
])
def test_send_resolves_last_month_on_the_run_clock_in_the_schedule_zone(clock):
    from services.runtime.devices.replay_payload import _typed_params

    run_inputs = {"_param_clock": clock}
    first = _typed_params(RELATIVE, {}, run_inputs)
    # every map child / retry sends with the same run inputs ⇒ the same period
    assert first["date_from"] == "01/10/2026" == _typed_params(RELATIVE, {}, run_inputs)[
        "date_from"]


def test_a_legacy_relative_resolves_on_the_same_clock():
    from services.runtime.devices.replay_payload import _resolve_params

    steps = [{"seq": 1, "action": "input", "value": "{{runtime.from_Date}}",
              "date_format": "dd/MM/yyyy"}]
    config = [{"key": "from_Date", "mode": "relative", "relative": "M-1:SOM"}]
    resolved, _ = _resolve_params(config, steps, {}, {"_param_clock": CLOCK_ICT})
    assert resolved["from_Date"] == "01/10/2026"


@pytest.mark.parametrize("bad", [{"at": "yesterday", "tz": "Asia/Ho_Chi_Minh"},
                                 {"at": "2026-11-01T05:00:00", "tz": "Asia/Ho_Chi_Minh"},
                                 {"at": "2026-11-01T05:00:00+07:00", "tz": "Not/AZone"},
                                 "2026-11-01"])
def test_a_malformed_clock_fails_the_send_by_name(bad):
    from services.runtime.devices.replay_payload import ReplayPayloadError, _typed_params

    with pytest.raises(ReplayPayloadError) as caught:
        _typed_params(RELATIVE, {}, {"_param_clock": bad})
    assert caught.value.reason == "param_invalid"


def test_no_clock_resolves_now_in_the_default_zone_not_utc():
    from services.runtime.run_param_check import DEFAULT_SCHEDULE_TZ, clock_of

    assert clock_of({}) == (None, DEFAULT_SCHEDULE_TZ)
    assert clock_of(None) == (None, DEFAULT_SCHEDULE_TZ)


def test_a_scheduled_firing_freezes_its_clock_in_the_schedule_zone():
    from services.runtime.store import Store
    from services.runtime.workflow import create_scheduled_run

    store = Store()
    _seed(store, "wf_pb_sched_clock")
    _seed_schedule(store, "wf_pb_sched_clock", "Europe/Paris", {"branch": "DN"})
    boot = asyncio.run(create_scheduled_run("wf_pb_sched_clock", {
        "branch": "DN", "_param_clock": {"at": "2000-01-01T00:00:00+00:00", "tz": "UTC"}}))
    clock = boot["inputs"]["_param_clock"]
    assert clock["tz"] == "Europe/Paris"
    assert datetime.fromisoformat(clock["at"]).year >= 2026  # a default_inputs value never wins
    with store._conn() as c:
        row = store._fetchone(c, "SELECT inputs_json FROM runs WHERE run_id=?", (boot["run_id"],))
    stored = dict(row)["inputs_json"]
    stored = json.loads(stored) if isinstance(stored, str) else stored
    assert stored["_param_clock"] == clock


def test_post_runs_freezes_the_server_clock_and_drops_a_client_one(app_client):
    client, headers, store = app_client
    _seed(store, "wf_pb_post_clock")
    got = client.post("/runs", headers=headers, json={
        "workflow_id": "wf_pb_post_clock",
        "inputs": {"branch": "HN",
                   "_param_clock": {"at": "2000-01-01T00:00:00+00:00", "tz": "UTC"}}})
    assert got.status_code == 200, got.text
    with store._conn() as c:
        row = store._fetchone(c, "SELECT inputs_json FROM runs WHERE workflow_id=?",
                              ("wf_pb_post_clock",))
    stored = dict(row)["inputs_json"]
    stored = json.loads(stored) if isinstance(stored, str) else stored
    assert stored["_param_clock"]["tz"] == "Asia/Ho_Chi_Minh"  # no schedule ⇒ default zone
    assert datetime.fromisoformat(stored["_param_clock"]["at"]).year >= 2026


def test_build_run_inputs_freezes_the_given_clock_into_both_snapshots():
    from services.api._run_start_service import build_run_inputs

    run_inputs, record = build_run_inputs(
        {"a": 1, "_param_clock": {"at": "x", "tz": "UTC"}}, "t1", {},
        execution_options={}, param_clock=CLOCK_ICT)
    assert run_inputs["_param_clock"] == record["_param_clock"] == CLOCK_ICT


# ── MAP-2: one walker, map bodies included ───────────────────────────────────

def test_recording_fetch_ops_descends_into_a_map_body():
    from services.runtime.ai.spec_inputs import recording_fetch_ops

    ids = {op["recording_id"] for op in recording_fetch_ops(_build())}
    assert ids == {"rec_wh_stock", "rec_wh_ledger"}


def test_a_required_runtime_param_of_a_map_body_is_checked_at_run_start():
    from services.runtime.recording_params import ParamInvalid
    from services.runtime.run_param_check import check_run_params

    schema = {"schema_version": 2, "expectations": None, "params": [
        {"key": "kho_tong", "label": "Kho tổng", "type": "text", "required": True,
         "mode": "runtime", "bind": {"step_seq": 1, "field": "value"}}]}

    def load(rid, sid):
        return ({"recorded_steps": STEPS, "dynamic_param_config": schema}
                if rid == "rec_wh_stock" else None)

    with pytest.raises(ParamInvalid) as caught:
        check_run_params(_build(), {}, load)
    assert (caught.value.code, caught.value.key) == ("param_missing", "kho_tong")
    check_run_params(_build(), {"kho_tong": "KT-1"}, load)


def test_the_run_form_lists_a_map_bodys_typed_inputs():
    from services.runtime.ai.spec_inputs import enrich_inputs_with_recording_params

    def load(rid, sid):
        return ({"recorded_steps": STEPS, "dynamic_param_config": SCHEMA}
                if rid == "rec_wh_stock" else None)

    names = {i["name"] for i in enrich_inputs_with_recording_params(_build(), [], load)}
    assert {"branch", "date_from"} <= names and "store_code" not in names  # iterate: rows
