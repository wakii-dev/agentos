"""TD-1925 (spec cowork-sheet-row-enrich R-10): activate refuses a machine step a real run
could not replay — still ``rec_pending_…`` (never taught) or no fresh passing "Chạy thử
bước này" of its CURRENT recording — so the failure shows at activate, not at the first
run (``recording_missing``). B 2026-10-28: "cần phải consistent, chạy thử phải đạt như thật".

One rule: ``trial_device_evidence.device_step_readiness`` reuses the trial's own evidence
selection (``_fresh_pass``); ``_activate_device_readiness`` only maps its verdicts to
contract issues for ``/activate`` and the ``/validate`` checklist.

Red when reverted: drop ``device_readiness_contract_issues`` from
``routes_teams_activate.activate`` ⇒ the untaught draft activates (no 422); drop the two
codes from ``_teams_contract._HARD_CONTRACT_CODES`` ⇒ the issues no longer block; drop the
``_fresh_pass`` / pending checks from ``device_step_readiness`` ⇒ the unit verdicts flip.
Requires LLM_MOCK=1 for the route half (the autouse ``_env_setup`` fixture).
"""
from __future__ import annotations

from services.api._activate_device_readiness import device_readiness_contract_issues
from services.runtime.ai.trial_device_evidence import device_step_readiness
from services.runtime.devices.replay_test import param_schema_hash
from services.tests._de_support import TENANT
from services.tests._teach_rec_device_support import DOWNLOAD_STEPS, WRITE_STEPS, seed_recording
from services.tests._teams_route_fixtures import (  # noqa: F401 — pytest fixtures by import
    _env_setup,
    _upload_requirement,
    auth_headers,
    client,
)
from services.tests._workflow_owner_support import activate_owner

SESSION = "ts_td1925"


def _card(recording_id: str, *, step_key: str = "s_dl", kind: str = "fetch",
          name: str = "Tải bảng kê") -> dict:
    op = {"id": "op_dev", "kind": kind, "params": {
        "source": "recording", "access_method": "device_recording",
        "recording_id": recording_id}}
    return {"id": step_key, "name": name, "config_draft": {"step_key": step_key},
            "skill_spec": {"skill_id": step_key, "operations": [op]}}


def _replay(pg_store, *, test_id: str, recording_id: str, version: int = 1,
            verdict: str = "pass", object_key: str | None = "edge/k/output.bin",
            step_key: str = "s_dl") -> None:
    with pg_store._conn() as c:
        pg_store._exec(
            c, "INSERT INTO edge_test_replays (test_replay_id, tenant_id, teach_session_id, "
            "step_key, recording_id, recording_version, verdict, object_key, param_schema_hash, "
            "created_by) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (test_id, TENANT, SESSION, step_key, recording_id, version, verdict, object_key,
             param_schema_hash([]), "finance.lead"))


def _ready(pg_store, card: dict) -> dict | None:
    return device_step_readiness(card, store=pg_store, tenant_id=TENANT,
                                 teach_session_id=SESSION)


# ── the rule (real Postgres) ──────────────────────────────────────────────────

def test_a_never_taught_step_is_unrecorded(pg_store):
    assert _ready(pg_store, _card("rec_pending_s_dl")) == {"status": "unrecorded"}
    assert _ready(pg_store, _card("")) == {"status": "unrecorded"}


def test_a_bound_recording_that_cannot_run_is_unrecorded(pg_store):
    assert _ready(pg_store, _card("rec_gone")) == {"status": "unrecorded"}  # no row
    seed_recording(pg_store, recording_id="rec_old", steps=DOWNLOAD_STEPS, config=[],
                   session=SESSION)
    with pg_store._conn() as c:
        pg_store._exec(c, "UPDATE skill_recordings SET status='needs_rerecord' WHERE id=?",
                       ("rec_old",))
    _replay(pg_store, test_id="etr_td1925_00001", recording_id="rec_old")
    assert _ready(pg_store, _card("rec_old")) == {"status": "unrecorded"}


def test_a_recorded_step_without_a_passing_replay_is_not_ready(pg_store):
    seed_recording(pg_store, recording_id="rec_a", steps=DOWNLOAD_STEPS, config=[],
                   session=SESSION)
    assert _ready(pg_store, _card("rec_a")) == {"status": "missing"}
    _replay(pg_store, test_id="etr_td1925_00002", recording_id="rec_a", verdict="fail")
    assert _ready(pg_store, _card("rec_a")) == {"status": "missing"}
    # A pass of an OLDER version of the recording proves nothing about the current one.
    _replay(pg_store, test_id="etr_td1925_00003", recording_id="rec_a", version=0)
    assert _ready(pg_store, _card("rec_a")) == {"status": "stale"}


def test_a_fresh_pass_of_the_bound_recording_is_ready(pg_store):
    seed_recording(pg_store, recording_id="rec_b", steps=DOWNLOAD_STEPS, config=[],
                   session=SESSION)
    _replay(pg_store, test_id="etr_td1925_00004", recording_id="rec_b")
    assert _ready(pg_store, _card("rec_b")) == {
        "status": "pass", "test_replay_id": "etr_td1925_00004"}


def test_a_download_pass_needs_its_file_but_a_form_submit_does_not(pg_store):
    """Same rule the trial uses: a download's pass carries the file; a write recording
    stops at its submit point and passes with none (``replay_test_ingest``)."""
    seed_recording(pg_store, recording_id="rec_c", steps=DOWNLOAD_STEPS, config=[],
                   session=SESSION)
    _replay(pg_store, test_id="etr_td1925_00005", recording_id="rec_c", object_key=None)
    assert _ready(pg_store, _card("rec_c")) == {"status": "stale"}

    seed_recording(pg_store, recording_id="rec_w", steps=WRITE_STEPS, config=[],
                   session=SESSION, effect="write")
    _replay(pg_store, test_id="etr_td1925_00006", recording_id="rec_w", object_key=None,
            step_key="s_form")
    form = _card("rec_w", step_key="s_form", kind="tool_call", name="Gửi biểu mẫu")
    assert _ready(pg_store, form) == {"status": "pass", "test_replay_id": "etr_td1925_00006"}


def test_the_live_version_of_a_skill_is_ready_and_a_server_step_is_untouched(pg_store):
    """A recording that is its skill's live (``active``) version — platform-provisioned
    (page reader, cowork-sheet-row-enrich O1) or explicitly promoted — is what production
    already replays, not a teaching draft."""
    seed_recording(pg_store, recording_id="rec_live", steps=DOWNLOAD_STEPS, config=[],
                   session=SESSION)
    with pg_store._conn() as c:
        pg_store._exec(c, "UPDATE skill_recordings SET status='active' WHERE id=?",
                       ("rec_live",))
    assert _ready(pg_store, _card("rec_live")) == {"status": "pass", "recording_id": "rec_live"}
    server = {"id": "merge_0", "skill_spec": {"operations": [{"id": "m", "kind": "merge"}]}}
    assert _ready(pg_store, server) is None


def test_issues_name_the_step_and_what_to_do(pg_store):
    seed_recording(pg_store, recording_id="rec_d", steps=DOWNLOAD_STEPS, config=[],
                   session=SESSION)
    sess = {"team_proposal": {"skills": [
        _card("rec_pending_s1", step_key="s1", name="Tải hoá đơn"),
        _card("rec_d", step_key="s2", name="Tải sao kê"),
        {"id": "merge_0", "skill_spec": {"operations": [{"id": "m", "kind": "merge"}]}},
    ]}}
    issues = device_readiness_contract_issues(sess, TENANT, SESSION, pg_store)
    assert [(i["code"], i["where"]) for i in issues] == [
        ("DEVICE_STEP_NOT_RECORDED", "team_proposal.skills.s1"),
        ("DEVICE_STEP_NOT_TESTED", "team_proposal.skills.s2")]
    assert "Tải hoá đơn" in issues[0]["message"] and "ghi lại" in issues[0]["message"]
    assert "Tải sao kê" in issues[1]["message"] and "Chạy thử bước này" in issues[1]["message"]
    assert all(i["severity"] == "error" for i in issues)


# ── the real activate door + the /validate checklist ──────────────────────────

def _untaught_session(client, auth_headers, monkeypatch) -> str:
    from services.api import routes_teams_activate as rta
    from services.api._teams_session import get_store

    session_id = _upload_requirement(client, auth_headers)["data"]["session_id"]
    client.post(f"/teach/{session_id}/propose", headers=auth_headers)
    proposal = dict(get_store().get(session_id).get("team_proposal") or {})
    proposal["skills"] = [*(proposal.get("skills") or []),
                          _card("rec_pending_s_dl", name="Tải bảng kê")]
    get_store().update(session_id, team_proposal=proposal)
    # The contract build itself is not under test: keep it clean so only this gate speaks.
    monkeypatch.setattr(rta, "_contract_issues_for_session", lambda *_a, **_k: ([], None))
    return session_id


def test_activate_refuses_an_untaught_machine_step(client, auth_headers, monkeypatch):
    from services.api import routes_teams_activate as rta

    session_id = _untaught_session(client, auth_headers, monkeypatch)
    assert rta._publish_gate_enabled("any") is False  # always on, not the opt-in gate
    resp = client.post(
        f"/teach/{session_id}/activate",
        json={"schedule_mode": "manual", "workflow_name": "Tải bảng kê",
              "worker_id": activate_owner()},
        headers=auth_headers,
    )
    assert resp.status_code == 422, resp.text
    body = resp.json()
    assert body["code"] == "WORKFLOW_CONTRACT_INVALID"
    assert [e["code"] for e in body["errors"]] == ["DEVICE_STEP_NOT_RECORDED"]
    assert "Tải bảng kê" in body["errors"][0]["detail"]
    detail = client.get(f"/teach/{session_id}", headers=auth_headers).json()["data"]
    assert detail["status"] != "activated" and detail["activation"] is None


def test_validate_checklist_shows_the_same_blocking_issue(client, auth_headers, monkeypatch):
    session_id = _untaught_session(client, auth_headers, monkeypatch)
    resp = client.post(f"/teach/{session_id}/validate", headers=auth_headers)
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert data["ok"] is False
    assert [i["code"] for i in data["blocking"]] == ["DEVICE_STEP_NOT_RECORDED"]
