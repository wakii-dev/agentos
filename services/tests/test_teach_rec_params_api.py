"""``GET/PUT /recordings/{recording_id}/params`` on Postgres (spec
teach-recorded-workflow-e2e R-5; OpenAPI ``get_recording_params`` /
``put_recording_params``).

| Test | Red when… |
|---|---|
| legacy config upgraded on read, nothing written | GET writes, or returns the v1 list |
| PUT stores the canonical schema + audits | the write or the audit row moves |
| PUT refuses with coded errors, writes nothing | errors stop being ``CodedFieldError`` / a bad schema is stored |
| bind to a missing step ⇒ recording_invalid | binds are not checked against the steps |
| another person's teach recording ⇒ 404 | the teach-session owner rule is dropped |
| the legacy v1 GET still reads a typed schema | the wizard's route 500s after a v2 PUT |
"""
from __future__ import annotations

import json

import pytest

from ._de_support import OTHER, OWNER, TENANT, device_client, device_env, seed_recording

STEPS = [
    {"seq": 1, "action": "navigate", "url": "https://portal.example.test/report"},
    {"seq": 2, "action": "input", "value": "{{runtime.from_Date}}", "date_format": "dd/MM/yyyy",
     "selectors": [{"strategy": "css", "value": "#from"}]},
    {"seq": 3, "action": "click", "selectors": [{"strategy": "text", "value": "Tải"}]},
]
SCHEMA = {"schema_version": 2, "params": [
    {"key": "date_from", "label": "Từ ngày", "type": "date", "format": "dd/MM/yyyy",
     "required": True, "mode": "relative", "default": {"relative": "M-1:SOM"},
     "bind": {"step_seq": 2, "field": "value"}},
    {"key": "branch", "label": "Chi nhánh", "type": "enum", "enum_values": ["HN", "DN"],
     "required": True, "mode": "iterate", "bind": {"step_seq": 3, "field": "value"}},
], "expectations": {"file_kind": "xlsx", "required_columns": ["Số HĐ"]}}


class _Sessions:
    def get_scoped(self, session_id, tenant_id):
        owners = {"ts_mine": OWNER, "ts_other": OTHER}
        return {"owner": owners[session_id]} if session_id in owners else None


@pytest.fixture()
def client(pg_store, monkeypatch):
    device_env(monkeypatch)
    monkeypatch.setattr("services.api.routes_device_recordings.get_teams_session_store",
                        lambda: _Sessions())
    # The edit door reads the ONE owner rule (``_device_recording_access``, review PE R-4).
    monkeypatch.setattr("services.api.teams_session_store.get_teams_session_store",
                        lambda: _Sessions())
    with pg_store._conn() as c:
        seed_recording(pg_store, c, recording_id="rec_tp_mine", steps=STEPS,
                       session="ts_mine",
                       param_config=[{"key": "from_Date", "mode": "relative",
                                      "relative": "M-1:SOM"}])
        seed_recording(pg_store, c, recording_id="rec_tp_other", steps=STEPS,
                       session="ts_other")
        c.commit()
    yield from device_client(pg_store)


def _config(pg_store, rid: str):
    with pg_store._conn() as c:
        row = dict(pg_store._fetchone(
            c, "SELECT dynamic_param_config FROM skill_recordings WHERE id = ?", (rid,)))
    value = row["dynamic_param_config"]
    return json.loads(value) if isinstance(value, str) else value


def test_get_upgrades_a_legacy_config_without_writing(client, pg_store):
    api, headers = client
    got = api.get("/recordings/rec_tp_mine/params", headers=headers[OWNER])
    assert got.status_code == 200, got.text
    body = got.json()
    assert set(body) == {"recording_id", "skill_id", "version", "param_schema_hash",
                         "param_schema", "updated_at"}
    assert body["param_schema"]["schema_version"] == 2
    [param] = body["param_schema"]["params"]
    assert (param["key"], param["type"], param["format"]) == ("from_Date", "date", "dd/MM/yyyy")
    assert param["bind"] == {"step_seq": 2, "field": "value"}
    assert len(body["param_schema_hash"]) == 64
    assert isinstance(_config(pg_store, "rec_tp_mine"), list)  # nothing written


def test_put_stores_the_canonical_schema_and_audits(client, pg_store):
    api, headers = client
    put = api.put("/recordings/rec_tp_mine/params", headers=headers[OWNER], json=SCHEMA)
    assert put.status_code == 200, put.text
    stored = _config(pg_store, "rec_tp_mine")
    assert stored["schema_version"] == 2 and len(stored["params"]) == 2
    assert stored["params"][0]["min"] is None  # canonical: every field present
    again = api.get("/recordings/rec_tp_mine/params", headers=headers[OWNER]).json()
    assert again["param_schema_hash"] == put.json()["param_schema_hash"]
    with pg_store._conn() as c:
        audit = pg_store._fetchone(
            c, "SELECT payload_json FROM audit_events WHERE event_type = ? AND tenant_id = ? "
               "ORDER BY created_at DESC LIMIT 1", ("recording.params.updated", TENANT))
    payload = dict(audit)["payload_json"]
    payload = json.loads(payload) if isinstance(payload, str) else payload
    assert payload["recording_id"] == "rec_tp_mine" and payload["param_count"] == 2


def test_put_refuses_with_coded_field_errors_and_writes_nothing(client, pg_store):
    api, headers = client
    bad = json.loads(json.dumps(SCHEMA))
    bad["params"][1]["enum_values"] = []
    bad["params"][0]["default"] = {"relative": "LAST_MONTH"}
    got = api.put("/recordings/rec_tp_mine/params", headers=headers[OWNER], json=bad)
    assert got.status_code == 422, got.text
    detail = got.json()["detail"]
    assert {(d["type"], d["key"], d["reason"]) for d in detail} == {
        ("param_invalid", "date_from", "relative"), ("param_invalid", "branch", "enum")}
    assert isinstance(_config(pg_store, "rec_tp_mine"), list)


def test_a_bind_to_a_step_the_recording_lacks_is_recording_invalid(client):
    api, headers = client
    bad = json.loads(json.dumps(SCHEMA))
    bad["params"][1]["bind"]["step_seq"] = 42
    got = api.put("/recordings/rec_tp_mine/params", headers=headers[OWNER], json=bad)
    assert got.status_code == 422
    assert [(d["type"], d["reason"]) for d in got.json()["detail"]] == [
        ("recording_invalid", "bind")]


def test_another_persons_teach_recording_is_a_404(client):
    api, headers = client
    for verb in ("get", "put"):
        got = getattr(api, verb)("/recordings/rec_tp_other/params", headers=headers[OWNER],
                                 **({"json": SCHEMA} if verb == "put" else {}))
        assert got.status_code == 404, (verb, got.text)
    assert api.get("/recordings/rec_nope/params", headers=headers[OWNER]).status_code == 404


def test_the_legacy_wizard_route_still_reads_a_typed_schema(client):
    api, headers = client
    assert api.put("/recordings/rec_tp_mine/params", headers=headers[OWNER],
                   json=SCHEMA).status_code == 200
    # the legacy route scopes by the draft session id (``team_session_id``)
    legacy = api.get("/setup/teach/ts_mine/recordings/rec_tp_mine/params",
                     headers=headers[OWNER])
    assert legacy.status_code == 200, legacy.text
    assert legacy.json()["params"] == [
        {"key": "date_from", "mode": "relative", "relative": "M-1:SOM"},
        {"key": "branch", "mode": "runtime"}]


def test_the_run_form_loader_reads_the_typed_schema(client, pg_store):
    """S1-I (S1-B request 5): ``routes_workflows._recording_steps_loader`` returns the
    row, so the run form / schedule preview declare the TYPED inputs (label, type,
    resolved relative default) instead of re-deriving bare strings from placeholders."""
    from services.api.routes_workflows import _recording_steps_loader
    from services.runtime.ai.spec_inputs import enrich_inputs_with_recording_params

    api, headers = client
    assert api.put("/recordings/rec_tp_mine/params", headers=headers[OWNER],
                   json=SCHEMA).status_code == 200
    definition = {"id": "wf_typed", "steps": [{"id": "fetch", "type": "ai_generated",
        "config": {"skill_spec": {"skill_id": "fetch", "operations": [
            {"id": "op_0", "kind": "fetch", "params": {
                "source": "recording", "access_method": "device_recording",
                "recording_id": "rec_tp_mine"}}]}}}]}
    loader = _recording_steps_loader(pg_store, TENANT)
    inputs = {i["name"]: i for i in enrich_inputs_with_recording_params(definition, [], loader)}
    assert set(inputs) == {"date_from"}  # iterate `branch` never reaches a form
    assert inputs["date_from"]["label"] == "Từ ngày"
    assert inputs["date_from"]["default"] == {"relative": "M-1:SOM", "format": "dd/MM/yyyy"}
    assert loader("rec_tp_mine", None)["dynamic_param_config"]["schema_version"] == 2
    assert loader("rec_tp_other", None) is not None and loader("rec_absent", None) is None


def test_a_legacy_key_round_trips_get_to_put_within_the_contract(client):
    """S1-I decision (S1-B request 4): a legacy placeholder key (``from_Date``) is read
    by GET inside the closed ``RecordingParamsView`` and an unchanged GET→PUT is stored
    — red when the key pattern goes back to lowercase-only on either side."""
    import pathlib

    import jsonschema
    import yaml

    spec = yaml.safe_load((pathlib.Path(__file__).resolve().parents[2]
                           / "contracts/openapi/agentos-core.yaml").read_text())
    defs = json.loads(json.dumps(spec["components"]["schemas"])
                      .replace("#/components/schemas/", "#/$defs/"))
    api, headers = client
    got = api.get("/recordings/rec_tp_mine/params", headers=headers[OWNER]).json()
    jsonschema.validate(got, {**defs["RecordingParamsView"], "$defs": defs})
    put = api.put("/recordings/rec_tp_mine/params", headers=headers[OWNER],
                  json=got["param_schema"])
    assert put.status_code == 200, put.text
    assert put.json()["param_schema"]["params"][0]["key"] == "from_Date"
