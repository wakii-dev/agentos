"""Review patch PB — recording params versioning, the legacy v1 door, schedule audit and
the schedule preview's schema dates (spec teach-recorded-workflow-e2e R-5 / R-11 / R-12,
D-5; review MAP-3, MAP-4, MAP-5, MAP-11).

| Test | Red when… |
|---|---|
| PUT params on an ACTIVE recording forks a version; the active row is untouched | the schema of a frozen recording is rewritten in place (MAP-3) |
| a steps-only fork keeps the v2 schema | ``copy_on_write`` reduces a v2 dict to ``[]`` |
| a legacy v1 POST on a v2 row merges additively (iterate kept) | the v1 list overwrites the typed schema (MAP-4) |
| a legacy v1 POST on an active recording is ``409 RECORDING_FROZEN`` | the v1 door mutates a frozen row |
| schedule create / update / delete are audited | no ``schedule.*`` audit row (MAP-5) |
| the owned preview shows a bound recording's relative default | only ``default_inputs`` descriptors are previewed (MAP-11) |
"""
from __future__ import annotations

import json

from services.tests._de_support import OWNER, TENANT, seed_recording
from services.tests.test_teach_rec_params_api import (  # noqa: F401 — fixture by import
    SCHEMA, STEPS, _config, client,
)
from services.tests.test_teach_rec_s2l_schedule import api  # noqa: F401 — fixture by import

SKILL = "sk_pb_params"


def _seed_active(pg_store, rid: str, *, session: str | None = None, config=SCHEMA) -> None:
    with pg_store._conn() as c:
        pg_store._exec(c, "INSERT INTO skills (id, tenant_id, skill_type, name) "
                          "VALUES (?,?,'fetch',?) ON CONFLICT (id) DO NOTHING",
                       (SKILL, TENANT, "Kỹ năng thử"))
        pg_store._exec(
            c, "INSERT INTO skill_recordings (id, skill_id, tenant_id, version, current_version,"
               " recorded_steps, recorded_by, status, team_session_id, dynamic_param_config) "
               "VALUES (?,?,?,3,3,?,?,'active',?,?)",
            (rid, SKILL, TENANT, pg_store._json(STEPS), OWNER, session,
             pg_store._json(config)))
        c.commit()


def _row(pg_store, rid: str) -> dict:
    with pg_store._conn() as c:
        return dict(pg_store._fetchone(c, "SELECT * FROM skill_recordings WHERE id = ?", (rid,)))


# ── MAP-3 ────────────────────────────────────────────────────────────────────

def test_put_params_on_an_active_recording_forks_a_version(client, pg_store):
    api_, headers = client
    _seed_active(pg_store, "rec_pb_active")
    before = _row(pg_store, "rec_pb_active")
    edited = json.loads(json.dumps(SCHEMA))
    edited["params"][1]["enum_values"] = ["HN", "DN", "HCM"]
    got = api_.put("/recordings/rec_pb_active/params", headers=headers[OWNER], json=edited)
    assert got.status_code == 200, got.text
    body = got.json()
    assert body["recording_id"] != "rec_pb_active" and body["version"] == 4
    assert _row(pg_store, "rec_pb_active") == before  # byte-for-byte untouched
    fork = _row(pg_store, body["recording_id"])
    assert (fork["status"], fork["parent_recording_id"]) == ("draft", "rec_pb_active")
    assert _config(pg_store, body["recording_id"])["params"][1]["enum_values"] == [
        "HN", "DN", "HCM"]


def test_a_steps_only_fork_keeps_the_v2_schema(pg_store):
    from services.runtime.skills.recording_lifecycle import copy_on_write

    _seed_active(pg_store, "rec_pb_cow")
    forked = copy_on_write(pg_store, recording_id="rec_pb_cow", tenant_id=TENANT,
                           actor=OWNER, steps=STEPS[:2])
    assert forked["copy_on_write"]
    assert _config(pg_store, forked["recording_id"]) == _config(pg_store, "rec_pb_cow")


# ── MAP-4 ────────────────────────────────────────────────────────────────────

def test_a_legacy_v1_write_on_a_typed_schema_merges_and_keeps_iterate(client, pg_store):
    api_, headers = client
    assert api_.put("/recordings/rec_tp_mine/params", headers=headers[OWNER],
                    json=SCHEMA).status_code == 200
    got = api_.post("/setup/teach/ts_mine/recordings/rec_tp_mine/params",
                    headers=headers[OWNER],
                    json={"params": [{"key": "from_Date", "mode": "fixed",
                                      "value": "01/01/2026"}]})
    assert got.status_code == 200, got.text
    stored = _config(pg_store, "rec_tp_mine")
    assert stored["schema_version"] == 2  # never downgraded to a v1 list
    by_key = {p["key"]: p for p in stored["params"]}
    assert by_key["branch"]["mode"] == "iterate" and by_key["branch"]["type"] == "enum"
    assert by_key["date_from"]["default"] == {"relative": "M-1:SOM"}
    assert (by_key["from_Date"]["mode"], by_key["from_Date"]["default"]) == ("fixed", "01/01/2026")
    assert stored["expectations"] == SCHEMA["expectations"]
    assert {"key": "branch", "mode": "runtime"} in got.json()["params"]  # the v1 view


def test_a_legacy_v1_relative_turns_a_runtime_param_into_a_date(pg_store):
    from services.runtime.recording_params import merge_v1_params

    schema = {"schema_version": 2, "expectations": None, "params": [
        {"key": "from_Date", "label": "Từ ngày", "type": "text", "required": True,
         "mode": "runtime", "bind": {"step_seq": 2, "field": "value"}}]}
    merged = merge_v1_params(schema, [{"key": "from_Date", "mode": "relative",
                                       "relative": "m-1:som"}], steps=STEPS)
    [param] = merged["params"]
    assert (param["mode"], param["type"], param["format"]) == ("relative", "date", "dd/MM/yyyy")
    assert param["default"] == {"relative": "M-1:SOM"}
    back = merge_v1_params(merged, [{"key": "from_Date", "mode": "runtime"}], steps=STEPS)
    assert (back["params"][0]["mode"], back["params"][0]["default"]) == ("runtime", None)


def test_a_legacy_v1_write_on_an_active_recording_is_refused(client, pg_store):
    api_, headers = client
    _seed_active(pg_store, "rec_pb_active_v1", session="ts_mine")
    before = _row(pg_store, "rec_pb_active_v1")
    got = api_.post("/setup/teach/ts_mine/recordings/rec_pb_active_v1/params",
                    headers=headers[OWNER],
                    json={"params": [{"key": "from_Date", "mode": "runtime"}]})
    assert got.status_code == 409, got.text
    assert got.json()["detail"]["error"] == "RECORDING_FROZEN"
    assert _row(pg_store, "rec_pb_active_v1") == before


# ── MAP-5 / MAP-11 (schedule routes, tenant long_chau) ───────────────────────

def _audits(pg_store, event: str) -> list[dict]:
    with pg_store._conn() as c:
        rows = pg_store._fetchall(
            c, "SELECT payload_json, tenant_id FROM audit_events WHERE event_type = %s",
            (event,))
    out = []
    for r in rows:
        payload = dict(r)["payload_json"]
        out.append({**(json.loads(payload) if isinstance(payload, str) else payload),
                    "_tenant": dict(r)["tenant_id"]})
    return out


def test_schedule_create_update_delete_are_audited(api, pg_store):  # noqa: F811
    wf = "test.s2l.preview.v1"
    made = api.post(f"/workflows/{wf}/schedule", json={
        "cron_expression": "0 7 * * *", "timezone": "Asia/Ho_Chi_Minh",
        "default_inputs": {"report_date": {"relative": "D-1"}}})
    assert made.status_code == 200, made.text
    sid = made.json()["id"]
    assert api.put(f"/workflows/{wf}/schedule",
                   json={"timezone": "Europe/Paris"}).status_code == 200
    assert api.delete(f"/workflows/{wf}/schedule").status_code == 200
    [created] = [a for a in _audits(pg_store, "schedule.created") if a["schedule_id"] == sid]
    assert created["_tenant"] == "long_chau" and created["cron"] == "0 7 * * *"
    assert created["default_input_keys"] == ["report_date"]  # names only, never values
    [updated] = [a for a in _audits(pg_store, "schedule.updated") if a["schedule_id"] == sid]
    assert updated["changed"] == {"timezone": "Europe/Paris"}
    assert [a for a in _audits(pg_store, "schedule.deleted") if a["schedule_id"] == sid]


def test_the_owned_preview_shows_a_bound_recordings_relative_default(api, pg_store):  # noqa: F811
    wf, rec = "test.pb.preview.schema", "rec_pb_preview"
    definition = {"id": wf, "steps": [{"id": "fetch", "type": "ai_generated", "config": {
        "skill_spec": {"skill_id": "fetch", "operations": [{"id": "op_0", "kind": "fetch",
            "params": {"source": "recording", "access_method": "device_recording",
                       "recording_id": rec}}]}}}]}
    with pg_store._conn() as c:
        pg_store._exec(c, "INSERT INTO workflows (id, name, version, status, created_by, "
                          "tenant_id, definition_json) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                       (wf, "Preview", "1.0.0", "published", "seed", "long_chau",
                        pg_store._json(definition)))
        seed_recording(pg_store, c, recording_id=rec, tenant_id="long_chau", steps=STEPS)
        pg_store._exec(c, "UPDATE skill_recordings SET dynamic_param_config = %s WHERE id = %s",
                       (pg_store._json(SCHEMA), rec))
    got = api.post(f"/workflows/{wf}/schedule/preview-dates", json={
        "cron_expression": "0 5 1 * *", "timezone": "Asia/Ho_Chi_Minh", "count": 2})
    assert got.status_code == 200, got.text
    for firing in got.json()["firings"]:
        day = firing["at"][:10]  # the 1st of a month ⇒ the 1st of the month before
        year, month = int(day[:4]), int(day[5:7])
        prev = (year - 1, 12) if month == 1 else (year, month - 1)
        assert firing["resolved"] == {"date_from": f"01/{prev[1]:02d}/{prev[0]}"}
    explicit = api.post(f"/workflows/{wf}/schedule/preview-dates", json={
        "default_inputs": {"date_from": {"relative": "D-1", "format": "dd/MM/yyyy"}},
        "cron_expression": "0 5 1 * *", "timezone": "Asia/Ho_Chi_Minh"}).json()
    assert explicit["resolved"]["date_from"] != got.json()["resolved"]["date_from"]
