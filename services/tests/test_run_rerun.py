"""Re-run a finished run from its detail page (spec run-rerun, GitLab #2684) — real app +
real cloned PostgreSQL, Temporal replaced by a recorder (the run row is created by the
real ``store.create_run``; nothing executes).

| Test | Red when… |
|---|---|
| a frozen instant is checked + stamped by ``run_start_clock(at=…)`` | D-3 ``at`` dropped |
| as-is re-run copies values + file keys + ``_param_clock``, new id, clicker initiates | D-1/D-3/D-7 |
| "last month" of a re-run resolves on the OLD clock | ``rerun_clock`` not passed (R-4) |
| a client ``_param_clock`` / ``_rerun_of`` is dropped | the stamps stop being server-owned |
| an edited re-run is audited ``edited`` with the new value | ``rerun_mode`` wrong |
| a newly required input ⇒ 422 ``param_missing``, no run row | the run-door checks skipped (R-3) |
| a file gone from the store ⇒ 422 ``file_missing``, no row; S3 error ⇒ 503 | D-6 gate gone |
| 403 without ``runs.trigger`` / co-worker's run / other tenant; 409 running; 422 other wf | R-6 |
| a spawned run's re-run carries no spawn / hand-off / actor stamp, no parent | D-7 |
| ``can_rerun`` truth table on ``GET /v2/runs/{id}`` | D-5 |
| ``GET /v2/runs/{id}/inputs`` filters by the current definition | D-2 |
| ``POST /v2/workflows/{wf}/run`` forwards ``rerun_of``; the source run's files need no re-upload | D-1/D-2 |
"""
from __future__ import annotations

import importlib
import json
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from pytest import MonkeyPatch

OWNER, TENANT = "finance.lead", "fptshop"
WF = "wf_rerun_main"
OLD_CLOCK = {"at": "2026-10-05T09:00:00+07:00", "tz": "Asia/Ho_Chi_Minh"}
FILE_KEY = f"tenants/{TENANT}/uploads/up_rerun_1/sao-ke.xlsx"
DECLARED = [
    {"name": "branch", "type": "string", "label": "Chi nhánh"},
    {"name": "amount", "type": "integer", "label": "Số tiền"},
    {"name": "statement", "type": "file", "source": "upload", "label": "Sao kê"},
]
OLD_INPUTS = {"branch": "HCM01", "amount": 12, "statement": FILE_KEY, "old_field": "x",
              "chain": TENANT, "_param_clock": OLD_CLOCK,
              "_execution_options": {"reconciliation_projection": False}}


class _Temporal:
    def __init__(self) -> None:
        self.started: list = []

    async def start_workflow(self, _entry, *, args, id, task_queue):  # noqa: A002
        self.started.append(args)


@pytest.fixture
def rerun_app(pg_store):
    temporal = _Temporal()
    with MonkeyPatch.context() as mp:
        mp.setenv("AGENTOS_DB_URL", pg_store.dsn)
        mp.setenv("AGENTOS_DEV_AUTH", "1")
        mp.delenv("AGENTOS_TEMPORAL_HOST", raising=False)
        mp.delenv("AGENTOS_REQUIRE_TEMPORAL", raising=False)
        mp.delenv("AGENTOS_S3_ENDPOINT", raising=False)
        import services.api.app as app_mod

        importlib.reload(app_mod)
        app_mod._store = pg_store
        from services.api import routes_runs

        async def _client():
            return temporal

        mp.setattr(routes_runs, "_get_temporal_client", _client)
        try:
            client = TestClient(app_mod.app, raise_server_exceptions=False)
            yield client, pg_store, temporal, mp
        finally:
            importlib.reload(app_mod)


def _auth(client, username: str = OWNER) -> dict:
    r = client.post("/auth/login", json={"username": username, "password": "demo"})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _seed_workflow(store, wf_id: str = WF, *, definition: dict | None = None) -> None:
    definition = definition or {"id": wf_id, "name": "Rerun", "version": "1.0.0",
                                "inputs": DECLARED,
                                "steps": [{"id": "a", "type": "noop", "title": "A"}]}
    ts = store._now()
    with store._conn() as c:
        store._exec(c, "DELETE FROM workflows WHERE id=%s", (wf_id,))
        store._exec(
            c, "INSERT INTO workflows (id, name, description, version, domain, owner_role, "
               "definition_json, status, created_by, created_at, updated_at, published_at, "
               "tenant_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (wf_id, "Rerun", "", "1.0.0", "", "finance.tax_lead", store._json(definition),
             "published", OWNER, ts, ts, ts, TENANT))


def _seed_run(store, *, inputs: dict | None = None, status: str = "succeeded",
              initiator: str = OWNER, wf_id: str = WF) -> str:
    run_id = store.create_run(workflow_id=wf_id, workflow_version="",
                              inputs=dict(OLD_INPUTS if inputs is None else inputs),
                              workspace="/tmp", initiator=initiator)
    with store._conn() as c:
        store._exec(c, "UPDATE runs SET status=%s WHERE run_id=%s", (status, run_id))
    return run_id


def _inputs_of(store, run_id: str) -> dict:
    with store._conn() as c:
        row = dict(store._fetchone(c, "SELECT inputs_json FROM runs WHERE run_id=%s",
                                   (run_id,)))
    raw = row["inputs_json"]
    return json.loads(raw) if isinstance(raw, str) else raw


def _row(store, run_id: str) -> dict:
    with store._conn() as c:
        return dict(store._fetchone(c, "SELECT * FROM runs WHERE run_id=%s", (run_id,)))


def _count(store, table: str = "runs") -> int:
    with store._conn() as c:
        return int(dict(store._fetchone(c, f"SELECT count(*) AS n FROM {table}"))["n"])


def _audits(store, run_id: str) -> list[dict]:
    with store._conn() as c:
        rows = store._fetchall(c, "SELECT payload_json FROM audit_events WHERE run_id=%s "
                                  "AND event_type='run.rerun_requested'", (run_id,))
    out = []
    for r in rows:
        raw = dict(r)["payload_json"]
        out.append(json.loads(raw) if isinstance(raw, str) else raw)
    return out


def _as_is_body(client, headers, run_id: str) -> dict:
    got = client.get(f"/v2/runs/{run_id}/inputs", headers=headers)
    assert got.status_code == 200, got.text
    body = got.json()
    inputs = dict(body["inputs"])
    for name, files in body["files"].items():
        inputs[name] = files[0]["key"]
    return inputs


# ── T-1: the frozen instant ───────────────────────────────────────────────────

def test_run_start_clock_checks_and_stamps_a_given_instant():
    from services.runtime.run_param_check import ParamClockInvalid, run_start_clock

    at = datetime(2026, 10, 5, 9, 0, tzinfo=ZoneInfo("Asia/Ho_Chi_Minh"))
    assert run_start_clock(None, {}, {}, tenant_id=TENANT, workflow_id=WF, at=at) == {
        "at": "2026-10-05T09:00:00+07:00", "tz": "Asia/Ho_Chi_Minh"}
    with pytest.raises(ParamClockInvalid):  # a fixed offset is no IANA zone
        run_start_clock(None, {}, {}, tenant_id=TENANT, workflow_id=WF,
                        at=datetime.fromisoformat("2026-10-05T09:00:00+07:00"))


def test_rerun_of_is_server_owned():
    from services.api._run_start_service import build_run_inputs
    from services.runtime.session_runner_gate import SERVER_OWNED_RUN_INPUT_KEYS

    assert "_rerun_of" in SERVER_OWNED_RUN_INPUT_KEYS
    run_inputs, record = build_run_inputs({"a": 1, "_rerun_of": "run_x"}, TENANT, {},
                                          execution_options={})
    assert "_rerun_of" not in run_inputs and "_rerun_of" not in record


# ── R-1 / R-4 / D-2 / D-7 / R-8: the as-is re-run ─────────────────────────────

def test_get_inputs_filters_by_the_current_definition(rerun_app):
    client, store, _t, _mp = rerun_app
    _seed_workflow(store)
    source = _seed_run(store, inputs={**OLD_INPUTS, "_handoff": {"x": 1}, "_spawn_key": "k",
                                      "_on_behalf_of": "someone"})
    got = client.get(f"/v2/runs/{source}/inputs", headers=_auth(client))
    assert got.status_code == 200, got.text
    assert got.json() == {
        "workflow_id": WF, "has_clock": True,
        "inputs": {"branch": "HCM01", "amount": 12},
        "files": {"statement": [{"key": FILE_KEY, "filename": "sao-ke.xlsx"}]},
        "dropped_inputs": ["old_field"]}


def test_as_is_rerun_copies_values_files_and_the_old_clock(rerun_app):
    client, store, temporal, _mp = rerun_app
    _seed_workflow(store)
    source = _seed_run(store)
    headers = _auth(client)
    body = _as_is_body(client, headers, source)
    got = client.post("/runs", headers=headers,
                      json={"workflow_id": WF, "inputs": body, "rerun_of": source})
    assert got.status_code == 200, got.text
    out = got.json()
    new_id = out["run_id"]
    assert new_id != source and out["dropped_inputs"] == ["old_field"]
    new = _inputs_of(store, new_id)
    assert (new["branch"], new["amount"], new["statement"]) == ("HCM01", 12, FILE_KEY)
    assert new["_param_clock"] == OLD_CLOCK and new["_rerun_of"] == source
    assert "old_field" not in new
    assert _row(store, new_id)["initiator"] == OWNER
    assert temporal.started[0][2]["_rerun_of"] == source  # both snapshots carry the link
    assert _audits(store, new_id) == [{"run_id": new_id, "rerun_of": source, "mode": "as_is",
                                       "dropped_inputs": ["old_field"]}]


def test_last_month_resolves_on_the_old_runs_clock(rerun_app):
    """R-4: the re-run happens in 12/2026; "M-1:SOM" must still give 01/09/2026."""
    from services.runtime.devices.replay_payload import _typed_params

    client, store, _t, _mp = rerun_app
    _seed_workflow(store)
    source = _seed_run(store)
    headers = _auth(client)
    got = client.post("/runs", headers=headers, json={
        "workflow_id": WF, "inputs": _as_is_body(client, headers, source), "rerun_of": source})
    assert got.status_code == 200, got.text
    relative = {"schema_version": 2, "expectations": None, "params": [
        {"key": "date_from", "label": "Từ ngày", "type": "date", "format": "dd/MM/yyyy",
         "required": True, "mode": "relative", "default": {"relative": "M-1:SOM"},
         "bind": {"step_seq": 2, "field": "value"}}]}
    new = _inputs_of(store, got.json()["run_id"])
    assert _typed_params(relative, {}, new)["date_from"] == "01/09/2026"


def test_a_client_clock_or_rerun_link_is_dropped(rerun_app):
    client, store, _t, _mp = rerun_app
    _seed_workflow(store)
    source = _seed_run(store)
    headers = _auth(client)
    fake_clock = {"at": "2000-01-01T00:00:00+00:00", "tz": "UTC"}
    plain = client.post("/runs", headers=headers, json={"workflow_id": WF, "inputs": {
        "branch": "HN", "_param_clock": fake_clock, "_rerun_of": source}})
    assert plain.status_code == 200, plain.text
    stored = _inputs_of(store, plain.json()["run_id"])
    assert "_rerun_of" not in stored and stored["_param_clock"] != fake_clock
    assert "dropped_inputs" not in plain.json()
    rerun = client.post("/runs", headers=headers, json={"workflow_id": WF, "rerun_of": source,
                                                        "inputs": {"branch": "HN",
                                                                   "_param_clock": fake_clock}})
    assert rerun.status_code == 200, rerun.text
    assert _inputs_of(store, rerun.json()["run_id"])["_param_clock"] == OLD_CLOCK


def test_an_edited_rerun_is_audited_edited(rerun_app):
    client, store, _t, _mp = rerun_app
    _seed_workflow(store)
    source = _seed_run(store)
    headers = _auth(client)
    body = {**_as_is_body(client, headers, source), "branch": "DN02"}
    got = client.post("/runs", headers=headers,
                      json={"workflow_id": WF, "inputs": body, "rerun_of": source})
    assert got.status_code == 200, got.text
    new_id = got.json()["run_id"]
    assert _inputs_of(store, new_id)["branch"] == "DN02"
    assert _audits(store, new_id)[0]["mode"] == "edited"


# ── R-3: the newest version's checks apply ────────────────────────────────────

def test_a_newly_required_input_refuses_with_param_missing_and_no_row(rerun_app):
    from services.tests._de_support import seed_recording
    from services.tests.test_teach_rec_s2l_runstart import REC, SCHEMA, STEPS, _definition

    client, store, _t, _mp = rerun_app
    wf = "wf_rerun_required"
    _seed_workflow(store, wf, definition=_definition(wf))
    with store._conn() as c:
        seed_recording(store, c, recording_id=REC, steps=STEPS, session="ts_rerun_required")
        store._exec(c, "UPDATE skill_recordings SET dynamic_param_config=? WHERE id=?",
                    (store._json(SCHEMA), REC))  # the newest version asks for `branch`
        c.commit()
    source = _seed_run(store, wf_id=wf, inputs={"chain": TENANT, "_param_clock": OLD_CLOCK})
    before = _count(store)
    got = client.post("/runs", headers=_auth(client),
                      json={"workflow_id": wf, "inputs": {}, "rerun_of": source})
    assert got.status_code == 422, got.text
    err = got.json()["detail"][0]
    assert (err["type"], err["key"]) == ("param_missing", "branch")
    assert _count(store) == before


def test_a_recording_runtime_param_comes_back_and_is_not_dropped(rerun_app):
    """Review Pass 1: the run form's inputs include a taught recording's runtime params
    (``GET /workflows/{id}`` enrichment), not only ``definition.inputs`` — the filter must
    keep them, else "Chạy lại" of a recording workflow drops ``branch`` and fails."""
    from services.tests._de_support import seed_recording
    from services.tests.test_teach_rec_s2l_runstart import REC, SCHEMA, STEPS, _definition

    client, store, _t, _mp = rerun_app
    wf = "wf_rerun_recording"
    _seed_workflow(store, wf, definition=_definition(wf))
    with store._conn() as c:
        seed_recording(store, c, recording_id=REC, steps=STEPS, session="ts_rerun_rec")
        store._exec(c, "UPDATE skill_recordings SET dynamic_param_config=? WHERE id=?",
                    (store._json(SCHEMA), REC))
        c.commit()
    source = _seed_run(store, wf_id=wf, inputs={"branch": "DN", "chain": TENANT,
                                                "_param_clock": OLD_CLOCK})
    headers = _auth(client)
    got = client.get(f"/v2/runs/{source}/inputs", headers=headers)
    assert got.status_code == 200, got.text
    assert got.json()["inputs"] == {"branch": "DN"} and got.json()["dropped_inputs"] == []
    started = client.post("/runs", headers=headers, json={
        "workflow_id": wf, "inputs": got.json()["inputs"], "rerun_of": source})
    assert started.status_code == 200, started.text
    new_id = started.json()["run_id"]
    assert started.json()["dropped_inputs"] == []
    assert _inputs_of(store, new_id)["branch"] == "DN"
    assert _audits(store, new_id)[0]["mode"] == "as_is"


# ── R-7 / D-6: the input files must still exist ──────────────────────────────

class _S3:
    def __init__(self, present: set[str], fail: bool = False) -> None:
        self.present, self.fail = present, fail

    def head_object(self, *, Bucket, Key):  # noqa: N803 — boto3 signature
        if self.fail:
            raise ConnectionError("store unreachable")
        if Key not in self.present:
            exc = Exception("Not Found")
            exc.response = {"Error": {"Code": "404"}}
            raise exc
        return {}


def _with_s3(mp, s3: _S3) -> None:
    from services.api import _run_start_flow

    mp.setenv("AGENTOS_S3_ENDPOINT", "http://s3.test")
    mp.setenv("AGENTOS_S3_BUCKET", "agentos-test")
    mp.setattr(_run_start_flow, "_s3_client", lambda: s3)


def test_a_file_gone_from_the_store_refuses_on_its_input_and_leaves_no_row(rerun_app):
    client, store, _t, mp = rerun_app
    _seed_workflow(store)
    source = _seed_run(store)
    headers = _auth(client)
    body = _as_is_body(client, headers, source)
    _with_s3(mp, _S3(set()))
    before = _count(store)
    got = client.post("/runs", headers=headers,
                      json={"workflow_id": WF, "inputs": body, "rerun_of": source})
    assert got.status_code == 422, got.text
    assert got.json()["detail"] == [{
        "loc": ["body", "inputs", "statement"], "msg": "Tệp của ca trước không còn — chọn lại tệp.",
        "type": "param_invalid", "key": "statement", "reason": "file_missing"}]
    assert _count(store) == before
    _with_s3(mp, _S3({FILE_KEY}))  # the file is there ⇒ the run starts
    ok = client.post("/runs", headers=headers,
                     json={"workflow_id": WF, "inputs": body, "rerun_of": source})
    assert ok.status_code == 200, ok.text


def test_an_object_store_error_is_503_not_a_guess(rerun_app):
    client, store, _t, mp = rerun_app
    _seed_workflow(store)
    _with_s3(mp, _S3(set(), fail=True))
    before = _count(store)
    got = client.post("/runs", headers=_auth(client),
                      json={"workflow_id": WF, "inputs": {"statement": FILE_KEY}})
    assert got.status_code == 503, got.text
    assert got.json()["code"] == "DEPENDENCY_UNAVAILABLE"
    assert _count(store) == before


# ── R-5 / R-6: who and which run ──────────────────────────────────────────────

def test_no_runs_trigger_is_403_and_can_rerun_false(rerun_app):
    client, store, _t, _mp = rerun_app
    _seed_workflow(store)
    source = _seed_run(store)
    approver = _auth(client, "finance.approver")  # sees the run (oversight), cannot run
    before = _count(store)
    got = client.post("/runs", headers=approver,
                      json={"workflow_id": WF, "inputs": {}, "rerun_of": source})
    assert got.status_code == 403, got.text
    assert client.get(f"/v2/runs/{source}/inputs", headers=approver).status_code == 403
    detail = client.get(f"/v2/runs/{source}", headers=approver)
    assert detail.status_code == 200, detail.text
    assert detail.json()["can_rerun"] is False
    assert _count(store) == before


@pytest.mark.parametrize("who", ["co_worker", "other_tenant"])
def test_a_run_the_caller_cannot_see_is_403_with_no_row(rerun_app, who):
    client, store, _t, _mp = rerun_app
    _seed_workflow(store)
    if who == "co_worker":
        source = _seed_run(store, initiator="finance.someone")
    else:
        source = _seed_run(store, inputs={**OLD_INPUTS, "chain": "long_chau"},
                           initiator="builder.longchau")
    headers = _auth(client)
    before = _count(store)
    got = client.post("/runs", headers=headers,
                      json={"workflow_id": WF, "inputs": {}, "rerun_of": source})
    assert got.status_code == 403, got.text
    assert client.get(f"/v2/runs/{source}/inputs", headers=headers).status_code == 403
    assert _count(store) == before


def test_unknown_running_or_foreign_workflow_source_is_refused(rerun_app):
    client, store, _t, _mp = rerun_app
    _seed_workflow(store)
    _seed_workflow(store, "wf_rerun_other")
    headers = _auth(client)
    running = _seed_run(store, status="running")
    other = _seed_run(store, wf_id="wf_rerun_other")
    before = _count(store)
    cases = [("run_does_not_exist", 404), (running, 409), (other, 422)]
    for source, status in cases:
        got = client.post("/runs", headers=headers,
                          json={"workflow_id": WF, "inputs": {}, "rerun_of": source})
        assert got.status_code == status, (source, got.text)
    assert client.get(f"/v2/runs/{running}/inputs", headers=headers).status_code == 409
    assert _count(store) == before


def test_a_spawned_runs_rerun_is_a_plain_run_of_the_clicker(rerun_app):
    client, store, _t, _mp = rerun_app
    _seed_workflow(store)
    source = _seed_run(store, initiator="ticket_poll", status="failed", inputs={
        **OLD_INPUTS, "_spawn_key": "spawn-1", "_handoff": {"from": "run_a"},
        "_on_behalf_of": "finance.other", "_trigger": {"kind": "ticket"}})
    headers = _auth(client)  # finance.lead owns the workflow ⇒ sees the unattended run
    failures_before = _count(store, "auto_run_failures")
    got = client.post("/runs", headers=headers, json={
        "workflow_id": WF, "inputs": _as_is_body(client, headers, source), "rerun_of": source})
    assert got.status_code == 200, got.text
    new_id = got.json()["run_id"]
    new = _inputs_of(store, new_id)
    assert not {"_spawn_key", "_handoff", "_on_behalf_of", "_trigger"} & set(new)
    row = _row(store, new_id)
    assert row["initiator"] == OWNER and row.get("parent_run_id") is None
    assert _count(store, "auto_run_failures") == failures_before


@pytest.mark.parametrize("status,expected", [
    ("succeeded", True), ("partially_failed", True), ("failed", True), ("degraded", True),
    ("cancelled", True), ("running", False), ("pending", False),
    ("awaiting_approval", False), ("awaiting_login", False),
])
def test_can_rerun_truth_table(rerun_app, status, expected):
    client, store, _t, _mp = rerun_app
    _seed_workflow(store)
    source = _seed_run(store, status=status)
    got = client.get(f"/v2/runs/{source}", headers=_auth(client))
    assert got.status_code == 200, got.text
    assert got.json()["can_rerun"] is expected


def test_can_rerun_is_false_once_the_workflow_is_gone(rerun_app):
    client, store, _t, _mp = rerun_app
    _seed_workflow(store)
    source = _seed_run(store)
    with store._conn() as c:
        store._exec(c, "UPDATE workflows SET tenant_id=%s WHERE id=%s", ("long_chau", WF))
    got = client.get(f"/v2/runs/{source}", headers=_auth(client))
    assert got.status_code == 200, got.text
    assert got.json()["can_rerun"] is False


# ── D-1: the Portal door forwards rerun_of; the old run's files need no re-upload ─

def test_the_v2_door_reruns_with_the_source_runs_files(rerun_app):
    client, store, _t, _mp = rerun_app
    _seed_workflow(store)
    # the file was uploaded by another person (an approver re-running is the same case):
    # it is NOT in the caller's upload registry, yet it is the source run's own file.
    source = _seed_run(store, initiator="scheduler")
    headers = _auth(client)
    body = _as_is_body(client, headers, source)
    got = client.post(f"/v2/workflows/{WF}/run", headers=headers,
                      json={"inputs": body, "rerun_of": source})
    assert got.status_code == 200, got.text
    new_id = got.json()["run_id"]
    assert _inputs_of(store, new_id)["_rerun_of"] == source
    assert got.json()["dropped_inputs"] == ["old_field"]
    foreign = f"tenants/{TENANT}/uploads/up_other/khac.xlsx"  # a NEW file is still checked
    refused = client.post(f"/v2/workflows/{WF}/run", headers=headers,
                          json={"inputs": {**body, "statement": foreign}, "rerun_of": source})
    assert refused.status_code == 403, refused.text
