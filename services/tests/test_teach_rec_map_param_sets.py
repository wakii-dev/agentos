"""Map param sets on PostgreSQL — store, route, run-start expansion, idempotent child
jobs (spec ``teach-recorded-workflow-e2e`` R-7 / R-20 / R-18, D-7 / D-14 / D-15).

Non-tax fixture (three warehouses). Runs the production router
``routes_workflow_param_sets`` on a local app (mounting is ``_teach_recorded_routers``'
job) against the migrated test database, like ``test_workflow_owner_assign``.

Red when removed:
* PUT validates every row with the ONE validator (iterate params of the body recording)
  and answers CodedFieldError items; unknown keys / foreign row_keys are refused;
* row_keys are minted once and survive an edit; the old list is archived, not deleted;
* another tenant's workflow is a 404, a non-owner's write a 403;
* ``param_set.updated`` is audited without the row values;
* ``load_workflow_def`` expands the map from the ACTIVE list (tenant from the run),
  publishes ``map_item`` pending events; no list ⇒ non-retryable MAP_EXPANSION_FAILED;
* a retried child is the same ``(run_id, step_id)`` edge job (no duplicate).
"""
from __future__ import annotations

import asyncio
import hashlib
import json
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from temporalio.exceptions import ApplicationError

from services.runtime import map_step
from services.runtime import workflow_param_sets_store as store_mod
from services.tests._de_support import OWNER, TENANT, seed_recording
from services.tests.test_teach_rec_map_compile import BODY_ID, MAP_ID, _build

WF = "wf_wh_stock"
OTHER_TENANT_USER = "builder.longchau"
NON_OWNER = "builder.finance"
SCHEMA = {"schema_version": 2, "params": [
    {"key": "ma_kho", "label": "Mã kho", "type": "enum", "required": True, "mode": "iterate",
     "enum_values": ["KHO-A", "KHO-B", "KHO-C"], "bind": {"step_seq": 1, "field": "value"}},
    {"key": "so_ngay", "label": "Số ngày", "type": "integer", "required": False,
     "mode": "iterate", "min": 1, "max": 90, "bind": {"step_seq": 2, "field": "value"}},
    {"key": "tu_ngay", "label": "Từ ngày", "type": "date", "format": "dd/MM/yyyy",
     "required": True, "mode": "relative", "default": {"relative": "M-1:SOM"},
     "bind": {"step_seq": 3, "field": "value"}},
]}
ROWS = [{"label": "Kho Bắc", "values": {"ma_kho": "KHO-A", "so_ngay": 30}},
        {"label": "Kho Trung", "values": {"ma_kho": "KHO-B"}},
        {"label": "Kho Nam", "values": {"ma_kho": "KHO-C", "so_ngay": 7}}]


def _seed_workflow(pg_store, *, wf_id: str = WF, owner: str = OWNER) -> dict:
    defn = _build()
    defn["id"] = wf_id
    now = pg_store._now()
    with pg_store._conn() as c:
        pg_store._exec(
            c, "INSERT INTO workflows (id, name, domain, status, tenant_id, owner_sub, "
               "created_by, definition_json, created_at, updated_at) "
               "VALUES (?,?,?,?,?,?,?,?,?,?)",
            (wf_id, "Tồn kho 3 kho", "ops", "draft", TENANT, owner, owner,
             pg_store._json(defn), now, now))
        seed_recording(pg_store, c, recording_id="rec_wh_stock", tenant_id=TENANT,
                       param_config=SCHEMA)
    return defn


def _seed_run(pg_store, run_id: str = "run_wh_1", wf_id: str = WF) -> str:
    with pg_store._conn() as c:
        pg_store._exec(
            c, "INSERT INTO runs (run_id, tenant_id, workflow_id, status, initiator, "
               "inputs_json, started_at) VALUES (?,?,?,?,?,?,?)",
            (run_id, TENANT, wf_id, "running", f"user:{OWNER}", pg_store._json({}),
             pg_store._now()))
    return run_id


@pytest.fixture
def api(pg_store):
    from services.api import routes_workflow_param_sets
    from services.api.auth import make_dev_token

    app = FastAPI()
    app.include_router(routes_workflow_param_sets.router)

    def headers(user: str = OWNER) -> dict:
        return {"Authorization": f"Bearer {make_dev_token(user)}"}

    with patch("services.api.app._store", pg_store):
        yield TestClient(app), headers, pg_store


def _url(step: str = MAP_ID, wf: str = WF) -> str:
    return f"/workflows/{wf}/param-sets/{step}"


def _put(api, rows, *, user: str = OWNER, login_policy: str = "fresh", step: str = MAP_ID):
    client, headers, _ = api
    return client.put(_url(step), json={"rows": rows, "login_policy": login_policy},
                      headers=headers(user))


# ── route + store ────────────────────────────────────────────────────────────

def test_put_mints_row_keys_then_get_returns_the_active_list(api):
    client, headers, store = api
    _seed_workflow(store)
    resp = _put(api, ROWS)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["param_set_id"].startswith("wps_") and body["status"] == "active"
    assert body["login_policy"] == "fresh" and body["updated_by"] == OWNER
    assert [r["label"] for r in body["rows"]] == ["Kho Bắc", "Kho Trung", "Kho Nam"]
    assert all(r["row_key"].startswith("wpr_") for r in body["rows"])
    assert body["rows"][0]["values"] == {"ma_kho": "KHO-A", "so_ngay": 30}
    got = client.get(_url(), headers=headers())
    assert got.status_code == 200 and got.json() == body


def test_edit_keeps_row_keys_archives_the_old_list_and_audits_without_values(api):
    _, _, store = api
    _seed_workflow(store)
    first = _put(api, ROWS).json()
    kept = [dict(first["rows"][2], label="Kho Nam (mới)"), first["rows"][0]]
    second = _put(api, kept, login_policy="shared").json()
    assert [r["row_key"] for r in second["rows"]] == [first["rows"][2]["row_key"],
                                                     first["rows"][0]["row_key"]]
    assert second["login_policy"] == "shared"
    with store._conn() as c:
        statuses = [r["status"] for r in store._fetchall(
            c, "SELECT status FROM workflow_param_sets WHERE workflow_id=? ORDER BY created_at",
            (WF,))]
        audit = store._fetchall(
            c, "SELECT payload_json FROM audit_events WHERE event_type='param_set.updated' "
               "ORDER BY id")
    assert sorted(statuses) == ["active", "archived"]
    payload = audit[-1]["payload_json"]
    payload = json.loads(payload) if isinstance(payload, str) else payload
    assert payload["previous_param_set_id"] == first["param_set_id"]
    assert payload["removed_row_keys"] == [first["rows"][1]["row_key"]]
    assert payload["rows"] == 2
    blob = json.dumps(payload, ensure_ascii=False)
    assert "KHO-A" not in blob and "Kho Nam" not in blob       # values stay out of audit


@pytest.mark.parametrize("rows, loc, type_, reason", [
    ([{"label": "x", "values": {"ma_kho": "KHO-Z"}}], ["body", "rows", 0, "values", "ma_kho"],
     "param_invalid", "enum"),
    ([{"label": "x", "values": {"ma_kho": "KHO-A", "so_ngay": 365}}],
     ["body", "rows", 0, "values", "so_ngay"], "param_invalid", "max"),
    ([{"label": "x", "values": {}}], ["body", "rows", 0, "values", "ma_kho"],
     "param_missing", "required"),
    ([{"label": "x", "values": {"ma_kho": "KHO-A", "mat_khau": "x"}}],
     ["body", "rows", 0, "values", "mat_khau"], "param_invalid", "unknown"),
    ([{"label": "x", "values": {"ma_kho": "KHO-A", "tu_ngay": "2026-09-01"}}],
     ["body", "rows", 0, "values", "tu_ngay"], "param_invalid", "unknown"),
])
def test_put_validates_every_row_with_the_one_validator(api, rows, loc, type_, reason):
    _seed_workflow(api[2])
    resp = _put(api, rows)
    assert resp.status_code == 422, resp.text
    [err] = resp.json()["detail"]
    assert err["loc"] == loc and err["type"] == type_ and err["reason"] == reason


def test_a_row_key_outside_the_current_list_is_refused(api):
    _seed_workflow(api[2])
    resp = _put(api, [{"row_key": "wpr_00000000deadbeef", "label": "x",
                       "values": {"ma_kho": "KHO-A"}}])
    assert resp.status_code == 422
    assert resp.json()["detail"][0]["reason"] == "unknown"
    with api[2]._conn() as c:
        assert api[2]._fetchone(c, "SELECT count(*) AS n FROM workflow_param_sets")["n"] == 0


def test_not_a_map_step_or_no_list_yet_is_404(api):
    client, headers, store = api
    _seed_workflow(store)
    assert client.get(_url(MAP_ID), headers=headers()).status_code == 404   # no list yet
    assert client.get(_url("gop_ton_kho"), headers=headers()).status_code == 404
    assert _put(api, ROWS, step="gop_ton_kho").status_code == 404


def test_tenant_isolation_and_owner_write(api):
    client, headers, store = api
    _seed_workflow(store)
    assert _put(api, ROWS).status_code == 200
    assert client.get(_url(), headers=headers(OTHER_TENANT_USER)).status_code == 404
    assert _put(api, ROWS, user=OTHER_TENANT_USER).status_code == 404
    assert _put(api, ROWS, user=NON_OWNER).status_code == 403


# ── run start (load_workflow_def) ────────────────────────────────────────────

def test_load_workflow_def_expands_the_map_from_the_active_list(api, monkeypatch):
    from services.runtime.workflow import load_workflow_def
    from services.runtime.workflow_versions import runtime_load

    _, _, store = api
    _seed_workflow(store)
    rows = _put(api, ROWS).json()["rows"]
    run_id = _seed_run(store)
    monkeypatch.setattr(runtime_load, "current_run_id", lambda: run_id)
    monkeypatch.setattr("services.runtime.store.Store", lambda *a, **k: store)  # the clone
    published: list[tuple] = []
    from services.api import sse_bus as bus_mod
    monkeypatch.setattr(bus_mod.sse_bus, "publish_sync",
                        lambda topic, event, data, **kw: published.append((topic, event, data)))

    defn = asyncio.run(load_workflow_def(WF))
    ids = [s["id"] for s in defn["steps"]]
    assert [i for i in ids if i.startswith(BODY_ID)] == [
        f"{BODY_ID}__device[0]", f"{BODY_ID}[0]", f"{BODY_ID}__device[1]", f"{BODY_ID}[1]",
        f"{BODY_ID}__device[2]", f"{BODY_ID}[2]"]
    dev = next(s for s in defn["steps"] if s["id"] == f"{BODY_ID}__device[1]")
    key = hashlib.sha256(f"{TENANT}|{WF}|{MAP_ID}|{rows[1]['row_key']}".encode()).hexdigest()
    assert dev["inputs"]["profile"] == {"mode": "isolated", "key": key, "label": "Kho Trung"}
    assert [(t, e, d["index"], d["status"]) for t, e, d in published] == [
        (f"runs:{run_id}", "map_item", i, "pending") for i in range(3)]


def test_a_map_without_a_list_fails_the_run_once_and_by_name(api):
    _, _, store = api
    defn = _seed_workflow(store)
    run_id = _seed_run(store)
    with pytest.raises(ApplicationError) as ei:
        store_mod.expand_maps_for_run(store, defn, run_id=run_id)
    assert ei.value.type == "MAP_EXPANSION_FAILED" and ei.value.non_retryable


def test_retrying_a_child_reuses_its_edge_job(api):
    from services.runtime.devices import jobs as jobs_module

    _, _, store = api
    defn = _seed_workflow(store)
    _put(api, ROWS)
    run_id = _seed_run(store)
    first = store_mod.expand_maps_for_run(store, defn, run_id=run_id)
    again = store_mod.expand_maps_for_run(store, defn, run_id=run_id)
    child = f"{BODY_ID}__device[1]"
    assert child in {s["id"] for s in first["steps"]} & {s["id"] for s in again["steps"]}
    job_ids = []
    for _ in range(2):
        with store._conn() as c:
            job = jobs_module.create_or_reuse(
                store, c, tenant_id=TENANT, run_id=run_id, step_id=child, kind="replay_web",
                payload={"kind": "replay_web", "level": 2}, user_scope=OWNER, timeout_s=60)
            job_ids.append(job["job_id"])
    assert job_ids[0] == job_ids[1]
    with store._conn() as c:
        n = store._fetchone(c, "SELECT count(*) AS n FROM edge_jobs WHERE run_id=? AND step_id=?",
                            (run_id, child))["n"]
    assert n == 1


def test_definitions_without_a_map_only_get_the_default_profile(pg_store):
    defn = {"id": "wf_plain", "steps": [
        {"id": "d", "type": "activity", "activity": "edge_dispatch",
         "inputs": {"kind": "replay_web", "recording_id": "rec_x", "step_id": "d"}}]}
    out = store_mod.expand_maps_for_run(pg_store, defn, run_id="run_never_read")
    assert out["steps"][0]["inputs"]["profile"] == map_step.default_profile()


def test_map_item_outcomes_are_counted(monkeypatch):
    from prometheus_client import REGISTRY

    from services.api import sse_bus as bus_mod
    monkeypatch.setattr(bus_mod.sse_bus, "publish_sync", lambda *a, **k: None)
    before = REGISTRY.get_sample_value("agentos_map_items_total", {"status": "ok"}) or 0.0
    item = {"step_id": MAP_ID, "index": 0, "total": 3, "row_label": "Kho Bắc"}
    map_step.publish_map_item(run_id="run_x", item=item, status="ok")
    map_step.publish_map_item(run_id="run_x", item=item, status="pending")  # not an outcome
    assert REGISTRY.get_sample_value("agentos_map_items_total", {"status": "ok"}) == before + 1
    with pytest.raises(ValueError):
        map_step.publish_map_item(run_id="run_x", item=item, status="done")
