"""B-4 (spec teach-recorded-workflow-e2e INV-1 / D-2 / R-7 / R-15): what a person types
BEFORE activation lives in the teach session's ``form_draft`` and the activation door
persists it. Real routes on the migrated PostgreSQL test database; only the shared
``activate`` (graph → definition, covered by test_routes_teach) is replaced by a double
that publishes a known map + notify definition, so the extras path runs for real.

Red when removed:
* PATCH form_draft is a shallow MERGE (a second key never wipes the first; null removes);
* typed keys are validated fail-loud (422 naming the key), emails lower-cased + de-duplicated;
* activation writes the map step's list (row keys minted) and the extra recipients of every
  notify step, with the same audits as the PUT routes, and fills the schedule zone;
* a map step with no rows / a bad row value / a list for a non-map step ⇒ 422 naming the
  part, the workflow back to draft and the session not activated;
* adding somebody else without ``workflow.edit`` ⇒ 403 BEFORE any workflow exists.
"""
from __future__ import annotations

import copy

import pytest
from fastapi.testclient import TestClient

from services.tests.test_teach_rec_map_compile import MAP_ID, _build
from services.tests.test_teach_rec_map_param_sets import ROWS, SCHEMA

TENANT = "fptshop"
OWNER = "finance.lead"
NOTIFY = "notify_done"
EXTRA = "Ke.Toan@Corp.test"


@pytest.fixture(autouse=True)
def _env(monkeypatch, tmp_path):
    monkeypatch.setenv("LLM_MOCK", "1")
    monkeypatch.setenv("AGENTOS_DEV_AUTH", "1")
    monkeypatch.setenv("TEAMS_UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.delenv("AGENTOS_TEMPORAL_HOST", raising=False)


@pytest.fixture
def client():
    from services.api.teams_session_store import reset_store
    import services.api.app as app_mod

    reset_store()
    yield TestClient(app_mod.app, raise_server_exceptions=False)
    reset_store()


@pytest.fixture
def headers(client):
    resp = client.post("/auth/login", json={"username": OWNER, "password": "demo"})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _store():
    from services.api.app import get_store
    return get_store()


def _definition(*, approval: bool = True) -> dict:
    """The map + notify definition; by default a guarded approval gates the notify (an
    extra recipient is an L3 write, R-15 — review NE-7 refuses it at activation without)."""
    defn = copy.deepcopy(_build())
    if approval:
        defn["steps"].append({"id": "gate_0", "type": "approval", "title": "Duyệt",
                              "guard": "True", "depends_on": [MAP_ID]})
    defn["steps"].append({"id": NOTIFY, "type": "activity", "activity": "notify_send",
                          "depends_on": ["gate_0" if approval else MAP_ID]})
    return defn


@pytest.fixture
def activation(monkeypatch):
    """Replace the shared activate with a double that publishes ``_definition()`` the
    way ``activate_flow`` does (row + session activation), and records the body."""
    from services.api import routes_teach
    from services.api._teams_session import get_store as sessions
    from services.runtime.workers import roster_store
    from services.tests._de_support import seed_recording

    store = _store()
    with store._conn() as c:
        seed_recording(store, c, recording_id="rec_wh_stock", tenant_id=TENANT,
                       param_config=SCHEMA)
    # R6b: an extra recipient must pass the tenant's recipient policy (allowed domains).
    from services.runtime.notify_recipient_policy import set_domains
    set_domains(store, TENANT, ["corp.test"])
    seen: dict = {"calls": 0}

    async def fake_activate(session_id, body, p):
        seen["calls"] += 1
        seen["body"] = body
        wf_id = f"wf_s2l_{seen['calls']}"
        defn = {**_definition(approval=seen.get("approval", True)), "id": wf_id}
        now = store._now()
        with store._conn() as c:
            store._exec(c, "INSERT INTO workflows (id, name, domain, status, tenant_id, "
                           "owner_sub, created_by, definition_json, created_at, updated_at, "
                           "activated_by_session) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (wf_id, "Tồn kho", "ops", "published", TENANT, OWNER, OWNER,
                         store._json(defn), now, now, session_id))
        data = {"workflow_id": wf_id, "status": "published", "schedule_mode": "manual"}
        sessions().update(session_id, activation=data, status="activated")
        return {"ok": True, "data": data}

    monkeypatch.setattr(routes_teach, "_activate_team", fake_activate)
    worker = roster_store.create_worker(store, tenant_id=TENANT, owner_sub=OWNER,
                                        display_name="An Tồn Kho", visibility="tenant")
    return seen, worker


def _session() -> str:
    from services.api._teams_session import get_store
    return get_store().create_session(TENANT, owner=OWNER, name="Tồn kho từng kho")


def _patch(client, headers, sid, form):
    return client.patch(f"/teach/{sid}", json={"form_draft": form}, headers=headers)


def _form(client, headers, sid) -> dict:
    return client.get(f"/teach/{sid}", headers=headers).json()["data"]["form_draft"]


def _activate(client, headers, sid, worker, **extra):
    return client.post(f"/teach/{sid}/activate", headers=headers, json={
        "workflow_name": "Tồn kho", "schedule_mode": "manual", "worker_id": worker, **extra})


def _wf(wf_id: str) -> dict:
    store = _store()
    with store._conn() as c:
        row = store._fetchone(c, "SELECT status FROM workflows WHERE id=%s", (wf_id,))
        sets = store._fetchall(c, "SELECT step_id, rows, status FROM workflow_param_sets "
                                  "WHERE workflow_id=%s", (wf_id,))
        extras = store._fetchall(c, "SELECT step_id, email FROM notify_recipients "
                                    "WHERE workflow_id=%s AND role='extra' "
                                    "AND status='active'", (wf_id,))
    return {"status": dict(row)["status"], "sets": [dict(s) for s in sets],
            "extras": [dict(e) for e in extras]}


def _audits(prefix: str) -> list[str]:
    store = _store()
    with store._conn() as c:
        rows = store._fetchall(c, "SELECT event_type FROM audit_events WHERE event_type "
                                  "LIKE %s ORDER BY id", (prefix + "%",))
    return [dict(r)["event_type"] for r in rows]


# ── PATCH form_draft: merge + typed keys ─────────────────────────────────────

def test_patch_merges_and_null_removes(client, headers):
    sid = _session()
    assert _patch(client, headers, sid, {"schedule": "0 8 * * *",
                                         "timezone": "Asia/Ho_Chi_Minh"}).status_code == 200
    resp = _patch(client, headers, sid, {"notifyExtras": [EXTRA, EXTRA.lower()],
                                         "timezone": None})
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"]["form_draft"] == {"schedule": "0 8 * * *",
                                                 "notifyExtras": ["ke.toan@corp.test"]}
    assert _form(client, headers, sid) == {"schedule": "0 8 * * *",
                                           "notifyExtras": ["ke.toan@corp.test"]}


def test_patch_param_sets_drop_row_key_and_default_policy(client, headers):
    sid = _session()
    rows = [{**ROWS[0], "row_key": "wpr_0123abcd"}, ROWS[1]]
    assert _patch(client, headers, sid, {"paramSets": {MAP_ID: {"rows": rows}}}).status_code == 200
    assert _form(client, headers, sid)["paramSets"] == {MAP_ID: {
        "login_policy": "fresh", "rows": [ROWS[0], ROWS[1]]}}


@pytest.mark.parametrize("key,value", [
    ("timezone", "Mars/Olympus"), ("timezone", ""),
    ("notifyExtras", ["not-an-email"]), ("notifyExtras", [f"a{i}@x.vn" for i in range(51)]),
    ("paramSets", {MAP_ID: {"rows": []}}),
    ("paramSets", {MAP_ID: {"rows": [{"label": "x", "values": {}, "extra": 1}]}}),
    ("paramSets", {MAP_ID: {"rows": ROWS, "login_policy": "sometimes"}}),
    ("paramSets", {f"s{i}": {"rows": ROWS} for i in range(21)}),
])
def test_patch_bad_typed_value_is_422_naming_the_key(client, headers, key, value):
    sid = _session()
    _patch(client, headers, sid, {"schedule": "kept"})
    resp = _patch(client, headers, sid, {key: value})
    assert resp.status_code == 422, resp.text
    assert resp.json()["detail"] == {"error": "VALIDATION_ERROR", "fields": {key: "invalid"}}
    assert _form(client, headers, sid) == {"schedule": "kept"}  # nothing merged


# ── activation persists what was typed before ─────────────────────────────────

def test_activation_persists_param_sets_extras_and_timezone(client, headers, activation):
    seen, worker = activation
    sid = _session()
    form = {"paramSets": {MAP_ID: {"rows": ROWS, "login_policy": "shared"}},
            "notifyExtras": [EXTRA], "timezone": "Asia/Bangkok"}
    assert _patch(client, headers, sid, form).status_code == 200
    resp = _activate(client, headers, sid, worker)
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    assert seen["body"].timezone == "Asia/Bangkok"
    assert set(data["param_sets"]) == {MAP_ID}
    assert data["param_sets"][MAP_ID].startswith("wps_")
    assert data["notify_extras"] == 1
    state = _wf(data["workflow_id"])
    assert state["status"] == "published"
    [ps] = state["sets"]
    assert (ps["step_id"], ps["status"], len(ps["rows"])) == (MAP_ID, "active", 3)
    assert all(r["row_key"].startswith("wpr_") for r in ps["rows"])
    assert state["extras"] == [{"step_id": NOTIFY, "email": "ke.toan@corp.test"}]
    assert _audits("param_set.") == ["param_set.updated"]
    assert _audits("notify.recipient.") == ["notify.recipient.added"]
    # The draft keeps its values (history).
    assert _form(client, headers, sid)["notifyExtras"] == ["ke.toan@corp.test"]


def test_body_timezone_wins_over_the_draft(client, headers, activation):
    seen, worker = activation
    sid = _session()
    _patch(client, headers, sid, {"paramSets": {MAP_ID: {"rows": ROWS}},
                                  "timezone": "Asia/Bangkok"})
    resp = _activate(client, headers, sid, worker, timezone="Asia/Tokyo")
    assert resp.status_code == 200, resp.text
    assert seen["body"].timezone == "Asia/Tokyo"


def _assert_reverted(client, headers, sid, resp, part, seen):
    assert resp.status_code == 422, resp.text
    body = resp.json()
    assert body["code"] == "VALIDATION_ERROR"
    assert body["part"] == part
    assert body["param_errors"], body
    state = _wf(f"wf_s2l_{seen['calls']}")
    assert state["status"] == "draft"          # no published workflow without its list
    assert state["sets"] == [] and state["extras"] == []
    detail = client.get(f"/teach/{sid}", headers=headers).json()["data"]
    assert detail["status"] == "draft" and detail["activation"] is None
    return body


def test_map_step_without_rows_fails_and_reverts(client, headers, activation):
    seen, worker = activation
    sid = _session()
    _patch(client, headers, sid, {"notifyExtras": [EXTRA]})
    resp = _activate(client, headers, sid, worker)
    body = _assert_reverted(client, headers, sid, resp, f"paramSets.{MAP_ID}", seen)
    assert body["param_errors"][0]["type"] == "rows_required"


def test_bad_row_value_fails_with_param_errors(client, headers, activation):
    seen, worker = activation
    sid = _session()
    rows = [{"label": "Kho lạ", "values": {"ma_kho": "KHO-Z"}}]
    _patch(client, headers, sid, {"paramSets": {MAP_ID: {"rows": rows}}})
    body = _assert_reverted(client, headers, sid, _activate(client, headers, sid, worker),
                            f"paramSets.{MAP_ID}", seen)
    assert body["param_errors"][0]["key"] == "ma_kho"
    assert body["param_errors"][0]["loc"][:3] == ["body", "rows", 0]


def test_list_for_a_step_that_is_not_a_map_fails(client, headers, activation):
    seen, worker = activation
    sid = _session()
    _patch(client, headers, sid, {"paramSets": {MAP_ID: {"rows": ROWS},
                                                NOTIFY: {"rows": ROWS}}})
    body = _assert_reverted(client, headers, sid, _activate(client, headers, sid, worker),
                            f"paramSets.{NOTIFY}", seen)
    assert body["param_errors"][0]["type"] == "not_a_map_step"


def test_someone_else_without_workflow_edit_is_403_before_anything(
        client, headers, activation, monkeypatch):
    from services.api import routes_notify_recipients

    seen, worker = activation
    monkeypatch.setattr(routes_notify_recipients, "has_lifecycle_permission",
                        lambda *_a, **_k: False)
    sid = _session()
    _patch(client, headers, sid, {"paramSets": {MAP_ID: {"rows": ROWS}},
                                  "notifyExtras": [EXTRA]})
    resp = _activate(client, headers, sid, worker)
    assert resp.status_code == 403, resp.text
    assert resp.json()["part"] == "notifyExtras"
    assert seen["calls"] == 0                 # nothing was created


def test_own_address_needs_no_workflow_edit(client, headers, activation, monkeypatch):
    from services.api import routes_notify_recipients
    from services.api.auth import SEED_USERS

    seen, worker = activation
    monkeypatch.setattr(routes_notify_recipients, "has_lifecycle_permission",
                        lambda *_a, **_k: False)
    sid = _session()
    _patch(client, headers, sid, {"paramSets": {MAP_ID: {"rows": ROWS}},
                                  "notifyExtras": [SEED_USERS[OWNER]["email"]]})
    resp = _activate(client, headers, sid, worker)
    assert resp.status_code == 200, resp.text
    # The activator owns the workflow: their own address is the implicit owner row.
    assert resp.json()["data"]["notify_extras"] == 0
