"""Teach-time test replay — R-6 / D-6 (spec teach-recorded-workflow-e2e, T-4).

Each test is red when the rule it names is removed:

* a test replay is an `edge_jobs` row of kind `replay_test` linked to an
  `edge_test_replays` row and NO `runs` row (drop `create_runless` ⇒ red);
* its steps come from the DB through the ONE replay builder (typed params validated
  and rendered at send time: an out-of-list enum is a coded 422 naming the key);
* a write recording stops before its submit point (`stop_before_seq`);
* the host's result is judged deterministically (pass / missing column / failed step /
  login) and `stale` follows the recording version and its parameter-schema hash.
"""
from __future__ import annotations

import json

import jsonschema
import pytest

from services.runtime.activities import device_download
from services.runtime.devices import artifacts, jobs as jobs_module, replay_test_ingest
from services.tests._de_support import OTHER, OWNER, TENANT, seed_device
from services.tests._teach_rec_device_support import (  # noqa: F401 — fixtures
    DOWNLOAD_STEPS, WRITE_STEPS, client, internal_post, rows, seed_recording, sent, signer,
    teach_session, typed_schema,
)

SCHEMA = json.loads(open("contracts/schemas/edge-job.schema.json", encoding="utf-8").read())


def _create(api, headers, session: str, recording_id: str, who: str = OWNER, **extra):
    body = {"teach_session_id": session, "step_key": "s_fetch", "recording_id": recording_id,
            "sample": {"date_from": "2026-10-01", "branch": "DN"}, **extra}
    return api.post("/devices/test-replays", headers=headers[who], json=body)


@pytest.fixture()
def ready(client, pg_store):
    api, headers = client
    seed_device(pg_store, user_sub=OWNER)
    seed_recording(pg_store, recording_id="rec_dl", steps=DOWNLOAD_STEPS, config=typed_schema())
    return api, headers, teach_session()


def _job(pg_store, test_replay_id: str) -> dict:
    found = rows(pg_store, "SELECT job_id FROM edge_jobs WHERE test_replay_id = ?",
                 (test_replay_id,))
    assert len(found) == 1
    with pg_store._conn() as c:
        return jobs_module.get_job(pg_store, c, job_id=found[0]["job_id"])


# ── create: a job, no run, the recording's own steps ─────────────────────────

def test_a_test_replay_queues_a_replay_test_job_and_creates_no_run(ready, pg_store):
    api, headers, session = ready
    runs_before = rows(pg_store, "SELECT count(*) AS n FROM runs")[0]["n"]

    created = _create(api, headers, session, "rec_dl")

    assert created.status_code == 202, created.text
    body = created.json()
    assert body["verdict"] == "pending" and body["stale"] is False
    assert body["test_replay_id"].startswith("etr_") and body["recording_version"] == 1
    job = _job(pg_store, body["test_replay_id"])
    assert job["kind"] == "replay_test" and job["run_id"] is None
    assert job["profile"] == {"mode": "default", "key": None, "label": None}
    payload = job["payload"]
    assert payload["level"] == 2 and payload["stop_before_seq"] is None
    # steps from the DB, typed values rendered by the one formatter (dd/MM/yyyy)
    assert payload["steps"][1]["value"] == "01/10/2026"
    assert payload["steps"][2]["value"] == "DN"
    assert {"upload", "report_upload", "screenshot_upload"} <= set(payload)
    assert rows(pg_store, "SELECT count(*) AS n FROM runs")[0]["n"] == runs_before


def test_the_wire_frame_of_a_test_replay_is_a_valid_edge_job(ready, pg_store):
    api, headers, session = ready
    body = _create(api, headers, session, "rec_dl").json()
    wire = jobs_module.to_wire(_job(pg_store, body["test_replay_id"]))

    assert wire["run_id"] == body["test_replay_id"]  # correlation id on the wire
    assert wire["test_replay_id"] == body["test_replay_id"]
    jsonschema.validate(json.loads(json.dumps(wire, default=str)), SCHEMA)


def test_an_enum_value_outside_the_list_is_a_coded_422_and_nothing_is_queued(ready, pg_store):
    api, headers, session = ready
    bad = _create(api, headers, session, "rec_dl",
                  sample={"date_from": "2026-10-01", "branch": "Huế"})

    assert bad.status_code == 422, bad.text
    item = bad.json()["detail"][0]
    assert item["type"] == "param_invalid" and item["key"] == "branch"
    assert item["reason"] == "enum"
    assert rows(pg_store, "SELECT count(*) AS n FROM edge_test_replays")[0]["n"] == 0


def test_a_missing_required_value_is_param_missing(ready):
    api, headers, session = ready
    bad = _create(api, headers, session, "rec_dl", sample={"branch": "HN"})
    assert bad.status_code == 422
    assert bad.json()["detail"][0]["type"] == "param_missing"


def test_a_write_recording_stops_before_its_submit_point(client, pg_store):
    api, headers = client
    seed_device(pg_store, user_sub=OWNER)
    seed_recording(pg_store, recording_id="rec_w", steps=WRITE_STEPS, config=[],
                   target_url="https://portal.example.test/form", effect=None)
    created = _create(api, headers, teach_session(), "rec_w", sample={"amount": "12"})
    assert created.status_code == 202, created.text
    body = created.json()

    payload = _job(pg_store, body["test_replay_id"])["payload"]
    assert payload["stop_before_seq"] == 3  # the `submits` click — never run
    assert "result_fields" not in payload
    # the class rides on the job (H9: the host reads it for read-only origins); a test
    # replay still stops before the commit point and never asks
    assert payload["effect"] == "write" and "confirm" not in payload


def test_an_unclassified_recording_is_a_write_and_stops_at_its_commit_point(client, pg_store):
    """MCP R-13 / TD-0674 merge: the test replay pauses on the recording's `effect`
    column — the rule a production replay_web confirms on — not on its own guess from
    `submits` / `read_text`. An unclassified (NULL) download stops before the click."""
    api, headers = client
    seed_device(pg_store, user_sub=OWNER)
    seed_recording(pg_store, recording_id="rec_null", steps=DOWNLOAD_STEPS,
                   config=typed_schema(), effect=None)
    body = _create(api, headers, teach_session(), "rec_null").json()

    payload = _job(pg_store, body["test_replay_id"])["payload"]
    assert payload["stop_before_seq"] == 4  # the "Tải về" click — the earliest write
    assert payload["effect"] == "write" and "confirm" not in payload  # unclassified ⇒ write


def test_someone_elses_session_is_404_and_someone_elses_machine_is_409(ready, pg_store):
    api, headers, session = ready
    assert _create(api, headers, session, "rec_dl", who=OTHER).status_code == 404
    theirs = seed_device(pg_store, user_sub=OTHER, pubkey="9" * 43)
    pinned = _create(api, headers, session, "rec_dl", device_id=theirs)
    assert pinned.status_code == 409 and pinned.json()["detail"] == "device_unavailable"


# ── ingest: the host's report decides the verdict ───────────────────────────

def _frame(columns, n):
    """The canonical reader's output: a table with ``columns`` and ``n`` rows."""
    import pandas as pd

    return pd.DataFrame([[f"r{i}-{c}" for c in columns] for i in range(n)], columns=columns)


@pytest.fixture()
def host(monkeypatch):
    """The object store as the host left it: a report and a downloaded workbook."""
    state = {"report": {"steps": [{"seq": 1, "action": "navigate", "status": "ok"}]},
             "columns": ["Mã", "Số tiền"], "rows": 3}
    monkeypatch.setattr(replay_test_ingest, "_read_object",
                        lambda key: json.dumps(state["report"]).encode())
    monkeypatch.setattr(artifacts, "_stored_size", lambda key: 10)
    monkeypatch.setattr(device_download, "_head", lambda key: b"PK\x03\x04xl/")
    monkeypatch.setattr(device_download, "load_device_table",
                        lambda store, key, **kw: _frame(state["columns"], state["rows"]))
    return state


def _report(api, pg_store, test_replay_id: str, **frame):
    job = _job(pg_store, test_replay_id)
    device_id = rows(pg_store, "SELECT device_id FROM edge_devices LIMIT 1")[0]["device_id"]
    internal_post(api, f"/internal/edge/devices/{device_id}/lease", {"lease_id": "l1"})
    return internal_post(api, f"/internal/edge/jobs/{job['job_id']}/report",
                         {"device_id": device_id, **frame})


def _ref(pg_store, test_replay_id):
    key = _job(pg_store, test_replay_id)["payload"]["upload"]["object_key"]
    return {"object_key": key, "sha256": "a" * 64, "bytes": 10}


def test_a_passing_replay_gets_a_preview_and_a_green_diff(ready, pg_store, host):
    api, headers, session = ready
    etr = _create(api, headers, session, "rec_dl").json()["test_replay_id"]

    out = _report(api, pg_store, etr, status="succeeded", result_ref=_ref(pg_store, etr))

    assert out["accepted"] is True
    view = api.get(f"/devices/test-replays/{etr}", headers=headers[OWNER]).json()
    assert view["verdict"] == "pass" and view["fail_reason"] is None
    assert view["preview"]["columns"] == ["Mã", "Số tiền"] and len(view["preview"]["rows"]) == 3
    assert view["diff"]["ok"] is True and view["diff"]["file_kind"]["actual"] == "xlsx"
    assert view["file"]["object_key"].endswith("/output.bin")
    events = rows(pg_store, "SELECT kind FROM teach_session_events WHERE teach_session_id = ? "
                  "ORDER BY seq", (session,))
    assert [e["kind"] for e in events] == ["test_replay.started", "test_replay.done"]


def test_a_missing_expected_column_fails_with_the_column_named(ready, pg_store, host):
    api, headers, session = ready
    host["columns"] = ["Mã"]
    etr = _create(api, headers, session, "rec_dl").json()["test_replay_id"]
    _report(api, pg_store, etr, status="succeeded", result_ref=_ref(pg_store, etr))

    view = api.get(f"/devices/test-replays/{etr}", headers=headers[OWNER]).json()
    assert view["verdict"] == "fail" and view["fail_reason"] == "expectation_failed"
    assert view["diff"]["required_columns"] == {"missing": ["Số tiền"], "ok": False}


def test_a_failed_step_names_its_seq_and_keeps_only_the_minted_screenshot(ready, pg_store, host):
    api, headers, session = ready
    etr = _create(api, headers, session, "rec_dl").json()["test_replay_id"]
    shot = _job(pg_store, etr)["payload"]["screenshot_upload"]["object_key"]
    host["report"] = {"failed_step_seq": 4, "fail_reason": "step_failed", "steps": [
        {"seq": 1, "action": "navigate", "status": "ok"},
        {"seq": 4, "action": "click", "status": "failed", "error": "selector",
         "screenshot_object_key": shot},
        {"seq": 5, "action": "click", "status": "failed", "screenshot_object_key": "edge/x"}]}
    _report(api, pg_store, etr, status="failed", error="không thấy nút Tải về")

    view = api.get(f"/devices/test-replays/{etr}", headers=headers[OWNER]).json()
    assert view["verdict"] == "fail" and view["failed_step_seq"] == 4
    assert view["fail_reason"] == "step_failed"
    assert view["step_results"][1]["screenshot_object_key"] == shot
    assert view["step_results"][2]["screenshot_object_key"] is None


def test_the_browser_failure_code_and_step_reach_the_api(ready, pg_store, host):
    """TD-1157: RED when the host's ``reason_code`` is not stored or not returned (the
    Portal then only ever says ``step_failed``), or when free text gets through."""
    api, headers, session = ready
    etr = _create(api, headers, session, "rec_dl").json()["test_replay_id"]
    host["report"] = {"failed_step_seq": 2, "fail_reason": "step_failed",
                      "reason_code": "step_2_element_not_found", "steps": [
                          {"seq": 2, "action": "click", "status": "failed",
                           "error": "step_2_element_not_found"}]}
    _report(api, pg_store, etr, status="failed", error="step_failed:2:step_2_element_not_found")

    view = api.get(f"/devices/test-replays/{etr}", headers=headers[OWNER]).json()
    assert (view["fail_reason"], view["failed_step_seq"], view["reason_code"]) == (
        "step_failed", 2, "step_2_element_not_found")
    stored = rows(pg_store, "SELECT reason_code FROM edge_test_replays "
                  "WHERE test_replay_id = ?", (etr,))
    assert stored[0]["reason_code"] == "step_2_element_not_found"


def test_a_free_text_reason_is_never_stored_and_an_old_host_still_names_its_step(
        ready, pg_store, host):
    api, headers, session = ready
    etr = _create(api, headers, session, "rec_dl").json()["test_replay_id"]
    host["report"] = {"failed_step_seq": None, "fail_reason": "step_failed",
                      "reason_code": "Không thấy nút https://x.test/?t=1", "steps": []}
    _report(api, pg_store, etr, status="failed", error="step_failed:busy")
    view = api.get(f"/devices/test-replays/{etr}", headers=headers[OWNER]).json()
    assert view["reason_code"] == replay_test_ingest.REASON_UNPARSEABLE

    # A host before TD-1157 sends no top-level code: the failed row's own code is used.
    etr = _create(api, headers, session, "rec_dl").json()["test_replay_id"]
    host["report"] = {"failed_step_seq": 3, "fail_reason": "step_failed", "steps": [
        {"seq": 3, "action": "download", "status": "failed",
         "error": "step_3_download_timeout"}]}
    _report(api, pg_store, etr, status="failed", error="step_failed:3:step_3_download_timeout")
    view = api.get(f"/devices/test-replays/{etr}", headers=headers[OWNER]).json()
    assert (view["failed_step_seq"], view["reason_code"]) == (3, "step_3_download_timeout")


def test_a_sign_in_page_is_a_login_required_failure(ready, pg_store, host):
    api, headers, session = ready
    etr = _create(api, headers, session, "rec_dl").json()["test_replay_id"]
    _report(api, pg_store, etr, status="degraded", degrade_reason="login_required")
    view = api.get(f"/devices/test-replays/{etr}", headers=headers[OWNER]).json()
    assert (view["verdict"], view["fail_reason"]) == ("fail", "login_required")


def test_a_report_naming_another_object_is_an_error_not_a_pass(ready, pg_store, host):
    api, headers, session = ready
    etr = _create(api, headers, session, "rec_dl").json()["test_replay_id"]
    _report(api, pg_store, etr, status="succeeded",
            result_ref={"object_key": "edge/other", "sha256": "a" * 64, "bytes": 10})
    view = api.get(f"/devices/test-replays/{etr}", headers=headers[OWNER]).json()
    assert (view["verdict"], view["fail_reason"]) == ("error", "bad_result")


# ── stale: evidence follows the recording ────────────────────────────────────

def test_evidence_goes_stale_when_the_recording_or_its_params_change(ready, pg_store, host):
    api, headers, session = ready
    etr = _create(api, headers, session, "rec_dl").json()["test_replay_id"]
    _report(api, pg_store, etr, status="succeeded", result_ref=_ref(pg_store, etr))
    get = lambda: api.get(f"/devices/test-replays/{etr}", headers=headers[OWNER]).json()  # noqa: E731
    assert get()["stale"] is False

    schema = typed_schema()
    schema["params"][1]["enum_values"] = ["HN", "DN"]
    with pg_store._conn() as c:
        pg_store._exec(c, "UPDATE skill_recordings SET dynamic_param_config = ? WHERE id = ?",
                       (json.dumps(schema), "rec_dl"))
    assert get()["stale"] is True

    with pg_store._conn() as c:
        pg_store._exec(c, "UPDATE skill_recordings SET dynamic_param_config = ?, version = 2, "
                       "current_version = 2 "
                       "WHERE id = ?", (json.dumps(typed_schema()), "rec_dl"))
    assert get()["stale"] is True


def test_an_unreported_job_past_its_deadline_settles_on_read(ready, pg_store, host):
    api, headers, session = ready
    etr = _create(api, headers, session, "rec_dl").json()["test_replay_id"]
    with pg_store._conn() as c:
        pg_store._exec(c, "UPDATE edge_jobs SET timeout_at = NOW() - interval '1 minute' "
                       "WHERE test_replay_id = ?", (etr,))
    view = api.get(f"/devices/test-replays/{etr}", headers=headers[OWNER]).json()
    assert (view["verdict"], view["fail_reason"]) == ("error", "timeout")
    assert TENANT  # tenant-scoped read path exercised above


# ── S1-I: server ↔ host alignment (S1-G §4) ─────────────────────────────────

def test_account_checks_carry_the_contract_op_and_the_screenshot_is_jpeg(monkeypatch):
    """The host compares with the schema's own ``op`` (``contains`` was collapsed to
    ``equals`` ⇒ a false ``account_mismatch``) and uploads JPEG bytes (a ``.png`` key
    signed ``image/png`` mislabels them / fails a signed content type)."""
    from services.runtime.devices import replay_payload, replay_test

    checks = replay_payload.account_checks(CHECKED_SCHEMA, {"mst": "0101", "cn": "HN"})
    assert checks == [{"key": "mst", "step_seq": 1, "op": "contains", "expected": "0101"},
                      {"key": "cn", "step_seq": 1, "op": "equals", "expected": "HN"}]
    assert replay_payload.account_checks(["legacy"], {}) == []
    signed = []
    monkeypatch.setattr(replay_test.artifacts, "presign_put",
                        lambda key, content_type=None: signed.append((key, content_type)) or {})
    replay_test._grants("t", "etr_00000001", "s1")
    assert ("edge/t/etr_00000001/s1/failed-step.jpg", "image/jpeg") in signed


CHECKED_SCHEMA = {"schema_version": 2, "params": [
    {"key": "mst", "label": "MST", "type": "text", "mode": "runtime", "required": True,
     "bind": {"step_seq": 2, "field": "value"}, "check": {"step_seq": 1, "op": "contains"}},
    {"key": "cn", "label": "CN", "type": "text", "mode": "runtime", "required": True,
     "check": {"step_seq": 1, "op": "equals"}}]}


def test_a_real_run_replay_carries_the_account_checks_too(pg_store):
    """S1-I (S1-G §7): the account check is built by the ONE material builder, so a
    ``replay_web`` of a real run (each map row signs in by hand) stops a wrong-account
    download — before, only a test replay carried ``account_checks``."""
    from services.runtime.devices import replay_payload
    from services.tests._teach_rec_device_support import seed_recording

    steps = [{"seq": 1, "action": "click", "url": "https://p.example.test/a",
              "selectors": [{"strategy": "css", "value": "#mst"}]},
             {"seq": 2, "action": "input", "value": "{{mst}}",
              "selectors": [{"strategy": "css", "value": "#q"}]}]
    seed_recording(pg_store, recording_id="rec_chk", steps=steps, config=CHECKED_SCHEMA)
    with pg_store._conn() as c:
        material = replay_payload.replay_web_material(
            pg_store, c, tenant_id=TENANT, recording_id="rec_chk", user_sub=OWNER,
            fixed_params={"mst": "0101", "cn": "HN"})
    assert [(x["key"], x["op"], x["expected"]) for x in material["account_checks"]] == [
        ("mst", "contains", "0101"), ("cn", "equals", "HN")]
