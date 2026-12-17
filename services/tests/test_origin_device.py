"""A run belongs to the machine it was started from (#3325), and says so in words (#3326).

| Test | Red when… |
|---|---|
| `test_only_an_active_machine_of_the_starter_is_believed` | the header is trusted without the lookup |
| `test_every_door_that_starts_a_run_reads_the_header` | a door loses the dependency |
| `test_the_chat_start_stamps_the_machine_and_drops_a_callers_value` | the stamp goes, or a plan can carry one |
| `test_a_caller_cannot_name_the_machine_in_the_inputs` | the key stops being server-owned |
| `test_the_folder_question_is_for_the_machine_that_started_the_run` | the pin goes |
| `test_without_an_origin_every_machine_may_ask` | the Portal and schedules stop working |
| `test_the_folder_may_still_be_chosen_on_another_machine` | the pin becomes a lock |
| `test_a_machine_that_is_gone_does_not_hold_its_run` | a run waits for a revoked machine |
| `test_a_step_the_machine_may_not_run_is_not_pinned_to_it` | a step waits for nothing |
| `test_a_resumed_step_goes_back_to_the_starting_machine` | a retry moves it to another machine |
| `test_the_words_*` | the name, the machine or the time goes, or an id is shown |
"""
from __future__ import annotations

import asyncio
import inspect
import json
from types import SimpleNamespace

import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from services.api._origin_device import bind_origin_device
from services.api._run_start_service import build_run_inputs
from services.runtime.devices import folder_jobs, jobs as jobs_module, origin, step_words
from services.runtime.intent import dispatch as intent_dispatch
from services.runtime.session_runner_gate import ORIGIN_DEVICE_INPUT_KEY

from . import _de_support
from ._de_support import (
    OTHER, OWNER, PUBKEY_B, TENANT, device_client, device_env, ensure_pairing_schema,
    register_device_permissions, seed_device, seed_run,
)

register_device_permissions()
RUN = "run_device_1"
STEP = "tai-bang-ke"


@pytest.fixture()
def client(pg_store, monkeypatch):
    device_env(monkeypatch)
    ensure_pairing_schema(pg_store)
    yield from device_client(pg_store)


@pytest.fixture(autouse=True)
def _no_claim():
    step_words._NAMES.clear()
    yield
    origin.claim_origin(None)


def _sql(store, sql, *params):
    with store._conn() as c:
        store._exec(c, sql, params)


def _started_on(store, device_id) -> None:
    _sql(store, "UPDATE runs SET inputs_json = ? WHERE run_id = ?",
         store._json({ORIGIN_DEVICE_INPUT_KEY: device_id}), RUN)


def _name(store, device_id, name) -> None:
    _sql(store, "UPDATE edge_devices SET display_name = ? WHERE device_id = ?", name, device_id)


def _titled(monkeypatch, title) -> None:
    """The seeded process with a named step (a published version cannot be changed)."""
    monkeypatch.setitem(_de_support.DEFINITION, "steps",
                        [{**_de_support.DEFINITION["steps"][0], "title": title}])


def _for(store, kind="replay_web"):
    with store._conn() as c:
        return origin.machine_for(store, c, run_id=RUN, tenant_id=TENANT, user_sub=OWNER,
                                  kind=kind)


def _list_job(store) -> dict:
    with store._conn() as c:
        return folder_jobs.create_list_request(
            store, c, tenant_id=TENANT, run_id=RUN, step_id=STEP, payload={"level": 1},
            user_scope=OWNER, timeout_s=3600, device_id=origin.machine_for(
                store, c, run_id=RUN, tenant_id=TENANT, user_sub=OWNER, kind="file_list"))


def _waiting(api, headers, who=OWNER) -> list[dict]:
    return api.get("/devices/jobs/waiting", headers=headers[who]).json()["items"]


# ── who is believed ─────────────────────────────────────────────────────────

def test_only_an_active_machine_of_the_starter_is_believed(pg_store):
    mine = seed_device(pg_store)
    theirs = seed_device(pg_store, user_sub=OTHER, pubkey=PUBKEY_B)

    def stamped(device_id, *, tenant=TENANT):
        origin.claim_origin(device_id)
        return origin.origin_inputs(pg_store, tenant_id=tenant, user_sub=OWNER)

    assert stamped(mine) == {ORIGIN_DEVICE_INPUT_KEY: mine}
    for refused in (theirs, "dev_ffffffffffffffff", "'; DROP TABLE runs", "", None):
        assert stamped(refused) == {}, refused
    assert stamped(mine, tenant="another") == {}
    _sql(pg_store, "UPDATE edge_devices SET status = 'revoked' WHERE device_id = ?", mine)
    assert stamped(mine) == {}


def test_every_door_that_starts_a_run_reads_the_header():
    from services.api.routes_chat_gateway import router as chat
    from services.api.routes_runs import router as runs

    for router, path in ((chat, "/chat"), (runs, "/runs")):
        route = next(r for r in router.routes if r.path == path and "POST" in r.methods)
        assert bind_origin_device in [d.call for d in route.dependant.dependencies], path

    app = FastAPI()

    @app.post("/x", dependencies=[Depends(bind_origin_device)])
    async def _x() -> dict:
        # Like the sheet plan, which starts its run from a worker thread.
        return {"seen": await asyncio.to_thread(origin._claimed.get)}

    api = TestClient(app)
    device_id = "dev_" + "a" * 16
    assert api.post("/x", headers={"X-Cowork-Device": device_id}).json()["seen"] == device_id
    assert api.post("/x").json()["seen"] is None  # nothing is left of the request before


def test_the_chat_start_stamps_the_machine_and_drops_a_callers_value(monkeypatch):
    monkeypatch.setattr(intent_dispatch, "_assert_assigned",
                        lambda *_a, **_k: {"definition_json": json.dumps({"inputs": []})})
    monkeypatch.setattr(intent_dispatch, "_assert_credentials_ready", lambda *_a, **_k: None)
    created, started = [], []

    async def start_workflow(_entry, *, args, id, task_queue):  # noqa: A002
        started.append(args)

    def start() -> list[dict]:
        asyncio.run(intent_dispatch.start_run(
            SimpleNamespace(params={ORIGIN_DEVICE_INPUT_KEY: "dev_forged"}, plan_hash="h"),
            principal=SimpleNamespace(username="an", tenant_id="t1", identity_provider=None),
            store=SimpleNamespace(create_run=lambda **kw: created.append(kw) or "run_1"),
            client=SimpleNamespace(start_workflow=start_workflow), workflow_id="wf1"))
        return [created[-1]["inputs"], started[-1][2]]

    monkeypatch.setattr(origin, "origin_inputs",
                        lambda *_a, **_k: {ORIGIN_DEVICE_INPUT_KEY: "dev_mine"})
    assert [i[ORIGIN_DEVICE_INPUT_KEY] for i in start()] == ["dev_mine", "dev_mine"]
    monkeypatch.setattr(origin, "origin_inputs", lambda *_a, **_k: {})
    assert all(ORIGIN_DEVICE_INPUT_KEY not in i for i in start())


def test_a_caller_cannot_name_the_machine_in_the_inputs():
    for snapshot in build_run_inputs({ORIGIN_DEVICE_INPUT_KEY: "dev_x", "n": 1}, "t", {},
                                     execution_options={}):
        assert ORIGIN_DEVICE_INPUT_KEY not in snapshot and snapshot["n"] == 1


# ── where the steps go ──────────────────────────────────────────────────────

def test_the_folder_question_is_for_the_machine_that_started_the_run(client, pg_store):
    api, headers = client
    seed_run(pg_store)
    seed_device(pg_store)
    windows = seed_device(pg_store, pubkey=PUBKEY_B)
    _name(pg_store, windows, "LAPTOP-01")
    _started_on(pg_store, windows)

    _list_job(pg_store)

    item = _waiting(api, headers)[0]
    assert (item["device_id"], item["device_name"], item["device_online"]) == (
        windows, "LAPTOP-01", True)
    assert _waiting(api, headers, OTHER) == []


def test_without_an_origin_every_machine_may_ask(client, pg_store):
    api, headers = client
    seed_run(pg_store)
    seed_device(pg_store)
    _list_job(pg_store)
    item = _waiting(api, headers)[0]
    assert (item["device_id"], item["device_name"], item["device_online"]) == (None, None, False)


def test_the_folder_may_still_be_chosen_on_another_machine(client, pg_store):
    api, headers = client
    seed_run(pg_store)
    mac = seed_device(pg_store)
    _started_on(pg_store, seed_device(pg_store, pubkey=PUBKEY_B))
    api.post(f"/devices/{mac}/client", headers=headers[OWNER],
             json={"features": ["folder_transfer"]})
    job = _list_job(pg_store)

    answer = api.post(f"/devices/jobs/{job['job_id']}/folder", headers=headers[OWNER],
                      json={"device_id": mac, "root": "/Users/an/Ho so"})

    assert answer.status_code == 200, answer.text
    assert answer.json()["device_id"] == mac


def test_the_whole_run_moves_to_the_machine_where_the_folder_is_chosen(client, pg_store):
    """Also a run of the Portal, which had no machine until then."""
    api, headers = client
    seed_run(pg_store)
    mac = seed_device(pg_store)
    api.post(f"/devices/{mac}/client", headers=headers[OWNER],
             json={"features": ["folder_transfer"]})
    for first in (None, seed_device(pg_store, pubkey=PUBKEY_B)):
        _sql(pg_store, "DELETE FROM edge_jobs")
        _sql(pg_store, "UPDATE runs SET inputs_json = ?", pg_store._json(
            {"keep": 1, **({ORIGIN_DEVICE_INPUT_KEY: first} if first else {})}))
        assert _for(pg_store) == first
        job = _list_job(pg_store)
        api.post(f"/devices/jobs/{job['job_id']}/folder", headers=headers[OWNER],
                 json={"device_id": mac, "root": "/Users/an/Ho so"})
        assert _for(pg_store) == mac
        with pg_store._conn() as c:
            row = pg_store._fetchone(c, "SELECT inputs_json AS i FROM runs", ())
        assert dict(row)["i"]["keep"] == 1
        again = api.post(f"/devices/jobs/{job['job_id']}/folder", headers=headers[OWNER],
                         json={"device_id": mac, "root": "/Users/an/Khac"})
        assert again.status_code == 409


def test_moving_a_run_takes_along_what_no_machine_has_yet(pg_store):
    seed_run(pg_store)
    caps = ["replay_web"]
    mac = seed_device(pg_store, capabilities=caps)
    windows = seed_device(pg_store, pubkey=PUBKEY_B, capabilities=caps)
    _started_on(pg_store, windows)
    with pg_store._conn() as c:
        for step, kind, payload in (
                ("cho", "replay_web", {}), ("dang-chay", "replay_web", {}),
                ("tai", "replay_web", {"download_dir": "/x"}),
                ("gui#1", "file_upload", {"grant_id": "g1"})):
            jobs_module.create_or_reuse(
                pg_store, c, tenant_id=TENANT, run_id=RUN, step_id=step, kind=kind,
                payload=payload, user_scope=OWNER, timeout_s=3600, device_id=windows)
    _sql(pg_store, "UPDATE edge_jobs SET status = 'running' WHERE step_id = 'dang-chay'")
    with pg_store._conn() as c:
        origin.move_run(pg_store, c, run_id=RUN, device_id=mac)
        at = {step: jobs_module.job_for_step(pg_store, c, run_id=RUN, step_id=step)["device_id"]
              for step in ("cho", "dang-chay", "tai", "gui#1")}
    # The file to send is in the folder of the OTHER machine; the same path here is not it.
    assert at == {"cho": mac, "dang-chay": windows, "tai": windows, "gui#1": windows}


def test_a_parked_download_stays_where_its_folder_is(pg_store):
    seed_run(pg_store)
    caps = ["replay_web", "file.write"]
    holder = seed_device(pg_store, capabilities=caps)
    _started_on(pg_store, seed_device(pg_store, pubkey=PUBKEY_B, capabilities=caps))
    with pg_store._conn() as c:
        job = jobs_module.create_or_reuse(
            pg_store, c, tenant_id=TENANT, run_id=RUN, step_id=STEP, kind="replay_web",
            payload={"download_dir": "/Users/an/Tai"}, user_scope=OWNER, timeout_s=3600,
            device_id=holder)
    _sql(pg_store, "UPDATE edge_jobs SET status = 'degraded', degrade_reason = 'login_required'")
    with pg_store._conn() as c:
        back = jobs_module.requeue(pg_store, c, job_id=job["job_id"], tenant_id=TENANT)
    assert back["device_id"] == holder


def test_the_step_itself_is_queued_for_the_starting_machine(pg_store, monkeypatch):
    """Through the activity: red when the pin, or the machine asked first for a download, goes."""
    from services.runtime.activities import edge_dispatch as dispatch
    from services.runtime.devices import replay_payload

    seed_run(pg_store)
    seed_device(pg_store, capabilities=["replay_web", "file.read"])
    windows = seed_device(pg_store, pubkey=PUBKEY_B, capabilities=["replay_web", "file.read"])
    _started_on(pg_store, windows)
    asked, real = [], replay_payload.replay_web_material

    def material(*args, device_id=None, **kw):
        asked.append(device_id)
        if device_id:
            raise replay_payload.ReplayPayloadError("download_grant_missing", "x")
        return real(*args, device_id=device_id, **kw)

    monkeypatch.setattr(replay_payload, "replay_web_material", material)
    monkeypatch.setattr(dispatch, "MAX_WAIT_SECONDS", 0)
    for step, inputs in ((STEP, {"kind": "replay_web", "recording_id": "rec_demo"}),
                         ("doc-thu-muc", {"kind": "file_list"})):
        with pytest.raises(Exception, match="."):
            asyncio.run(dispatch.edge_dispatch({"store": pg_store}, run_id=RUN, step_id=step,
                                               **inputs))
        with pg_store._conn() as c:
            job = jobs_module.job_for_step(pg_store, c, run_id=RUN, step_id=step)
        assert job["device_id"] == windows, step
    assert asked == [windows, None]  # no folder there ⇒ any machine that has one


def test_a_child_of_a_hand_off_keeps_the_machine():
    from services.runtime.activities import handoff

    assert origin.carried_origin({ORIGIN_DEVICE_INPUT_KEY: "dev_" + "a" * 16, "n": 1}) == {
        ORIGIN_DEVICE_INPUT_KEY: "dev_" + "a" * 16}
    assert origin.carried_origin({ORIGIN_DEVICE_INPUT_KEY: "x"}) == origin.carried_origin({}) == {}
    assert "**carried_origin(_inputs_of(parent" in inspect.getsource(handoff)


def test_the_run_form_stamps_the_machine_on_both_copies():
    from services.api import _run_start_flow

    source = inspect.getsource(_run_start_flow.start_run_flow)
    assert "run_inputs.update(_origin)" in source and "record_inputs.update(_origin)" in source


def test_a_machine_that_is_gone_does_not_hold_its_run(client, pg_store):
    api, headers = client
    seed_run(pg_store)
    gone = seed_device(pg_store)
    _started_on(pg_store, gone)
    _list_job(pg_store)
    _sql(pg_store, "UPDATE edge_devices SET status = 'revoked' WHERE device_id = ?", gone)

    assert _waiting(api, headers)[0]["device_id"] is None  # any machine may ask now
    assert _for(pg_store) is None


def test_a_step_the_machine_may_not_run_is_not_pinned_to_it(pg_store):
    seed_run(pg_store)
    reader = seed_device(pg_store, capabilities=["file.read"])
    _started_on(pg_store, reader)
    assert _for(pg_store, "file_read") == reader
    assert _for(pg_store, "replay_web") is None
    # Choosing the folder is what approves listing it, so this one is asked all the same.
    assert _for(pg_store, "file_list") == reader


def test_a_resumed_step_goes_back_to_the_starting_machine(pg_store):
    seed_run(pg_store)
    mac = seed_device(pg_store, capabilities=["replay_web"])
    windows = seed_device(pg_store, pubkey=PUBKEY_B, capabilities=["replay_web"])
    _started_on(pg_store, windows)
    with pg_store._conn() as c:
        job = jobs_module.create_or_reuse(
            pg_store, c, tenant_id=TENANT, run_id=RUN, step_id=STEP, kind="replay_web",
            payload={}, user_scope=OWNER, timeout_s=3600, device_id=windows)
    _sql(pg_store, "UPDATE edge_jobs SET status = 'degraded', degrade_reason = 'login_required'")
    with pg_store._conn() as c:
        jobs_module.requeue(pg_store, c, job_id=job["job_id"], tenant_id=TENANT)
        assert jobs_module.lease_next(pg_store, c, device_id=mac, lease_id="l1") is None
        held = jobs_module.lease_next(pg_store, c, device_id=windows, lease_id="l2")
    assert held["job_id"] == job["job_id"]


# ── the words ───────────────────────────────────────────────────────────────

def test_the_words_name_the_step_the_machine_and_since_when(client, pg_store, monkeypatch):
    api, headers = client
    _titled(monkeypatch, "Chọn thư mục hồ sơ")
    seed_run(pg_store)
    windows = seed_device(pg_store)
    _name(pg_store, windows, "LAPTOP-01")
    _started_on(pg_store, windows)
    _list_job(pg_store)
    _sql(pg_store, "UPDATE edge_jobs SET created_at = '2026-12-17T07:28:29Z'")

    assert _waiting(api, headers)[0]["step_name"] == "Chọn thư mục hồ sơ"
    assert step_words.run_step_text(pg_store, RUN, STEP) == (
        "Đang chờ chọn thư mục trên máy LAPTOP-01 từ 14:28. Bước: Chọn thư mục hồ sơ.")

    _sql(pg_store, "UPDATE edge_devices SET last_seen_at = NULL")
    assert "LAPTOP-01 (đang tắt hoặc mất kết nối) từ" in step_words.run_step_text(
        pg_store, RUN, STEP)
    _sql(pg_store, "UPDATE edge_jobs SET status = 'queued', degrade_reason = NULL")
    assert step_words.run_step_text(pg_store, RUN, STEP).startswith(
        "Đang chờ máy LAPTOP-01 mở Cowork và kết nối từ 14:28.")
    _sql(pg_store, "UPDATE edge_jobs SET status = 'running'")
    assert step_words.run_step_text(pg_store, RUN, f"{STEP}[2]") == (
        "Đang làm trên máy LAPTOP-01: Chọn thư mục hồ sơ.")
    # Between two files of one step the machine is still named; a later step is not on it.
    _sql(pg_store, "UPDATE edge_jobs SET status = 'succeeded', step_id = ?", f"{STEP}#ab12")
    assert step_words.run_step_text(pg_store, RUN, f"{STEP}__device") == (
        "Đang làm trên máy LAPTOP-01: Chọn thư mục hồ sơ.")
    assert step_words.run_step_text(pg_store, RUN, "buoc-sau") == ""


@pytest.mark.parametrize("reason,words", [
    ("login_required", "đăng nhập trên"), ("grant_miss", "cấp quyền thư mục"),
    ("manual_input_required", "mã xác nhận"), ("queue_full", "bấm Chạy lại"),
    ("some_new_reason", "xử lý trên"),
])
def test_the_words_of_a_parked_step_are_a_wait_never_work(pg_store, reason, words):
    seed_run(pg_store)
    mac = seed_device(pg_store)
    _name(pg_store, mac, "Máy macos")
    with pg_store._conn() as c:
        jobs_module.create_or_reuse(
            pg_store, c, tenant_id=TENANT, run_id=RUN, step_id=STEP, kind="replay_web",
            payload={}, user_scope=OWNER, timeout_s=3600, device_id=mac)
    _sql(pg_store, "UPDATE edge_jobs SET status = 'degraded', degrade_reason = ?", reason)
    text = step_words.run_step_text(pg_store, RUN, STEP)
    assert text.startswith("Đang chờ") and words in text and "máy macos" in text
    assert "máy Máy" not in text and reason not in text


@pytest.mark.parametrize("ended", [
    "degrade_reason = 'account_mismatch'",
    "degrade_reason = 'some_new_reason', timeout_at = NOW() - make_interval(secs => 1)",
])
def test_a_step_that_was_refused_for_good_is_not_waited_for(pg_store, ended):
    """A map that collects errors goes on past it; its row stays degraded."""
    seed_run(pg_store)
    mac = seed_device(pg_store)
    for step in (STEP, "sau"):
        with pg_store._conn() as c:
            jobs_module.create_or_reuse(
                pg_store, c, tenant_id=TENANT, run_id=RUN, step_id=step, kind="replay_web",
                payload={}, user_scope=OWNER, timeout_s=3600, device_id=mac)
    _sql(pg_store, f"UPDATE edge_jobs SET status = 'degraded', {ended} WHERE step_id = ?", STEP)
    _sql(pg_store, "UPDATE edge_jobs SET status = 'running' WHERE step_id = 'sau'")
    assert "Đang chờ" not in step_words.run_step_text(pg_store, RUN, "sau")
    _sql(pg_store, "UPDATE edge_jobs SET status = 'succeeded' WHERE step_id = 'sau'")
    assert "Đang chờ" not in step_words.run_step_text(pg_store, RUN, "buoc-may-chu")
    _sql(pg_store, "DELETE FROM edge_jobs WHERE step_id = 'sau'")  # other rows of the same map
    assert "Đang chờ" not in step_words.run_step_text(pg_store, RUN, f"{STEP}[2]")


def test_no_open_machine_is_said(pg_store):
    seed_run(pg_store)
    with pg_store._conn() as c:
        jobs_module.create_or_reuse(
            pg_store, c, tenant_id=TENANT, run_id=RUN, step_id=STEP, kind="replay_web",
            payload={}, user_scope=OWNER, timeout_s=3600)
    assert "Đang chờ một máy của anh chị mở Cowork" in step_words.run_step_text(
        pg_store, RUN, STEP)
    seed_device(pg_store)
    assert "Đang chờ" not in step_words.run_step_text(pg_store, RUN, STEP)


def test_the_activity_route_and_the_chat_card_say_the_same(client, pg_store, monkeypatch):
    api, headers = client
    _titled(monkeypatch, "Chọn thư mục hồ sơ")
    seed_run(pg_store)
    _list_job(pg_store)
    _sql(pg_store, "UPDATE runs SET initiator = ?", OWNER)  # as the run doors write it
    _sql(pg_store, "INSERT INTO run_steps (tenant_id, run_id, step_id, step_type, status, started_at) "
                   "VALUES (?, ?, ?, 'activity', 'running', NOW())", TENANT, RUN, STEP)

    answer = api.get(f"/runs/{RUN}/activity", headers=headers[OWNER])
    assert answer.status_code == 200, answer.text
    text = answer.json()["text"]
    assert text.startswith("Đang chờ chọn thư mục trên một máy của anh chị")

    from services.runtime.ai.chat_stream import relay_run_status

    async def first_card() -> dict:
        async for card in relay_run_status(
                run_id=RUN, workflow_id="w", steps_total=1, read_run=lambda: {"status": "running"},
                read_steps=lambda: [{"step_id": STEP, "status": "running"}],
                read_step_text=lambda step: step_words.run_step_text(pg_store, RUN, step)):
            return card
        return {}
    assert asyncio.run(first_card())["status_text"] == text

    _sql(pg_store, "UPDATE runs SET status = 'succeeded'")
    assert api.get(f"/runs/{RUN}/activity", headers=headers[OWNER]).json()["text"] == ""
    # The gate of GET /runs/{id}: an approver of the tenant may read it, another tenant not.
    assert api.get(f"/runs/{RUN}/activity", headers=headers[OTHER]).status_code == 200
    _sql(pg_store, "UPDATE runs SET tenant_id = 'long_chau', inputs_json = ?",
         pg_store._json({"chain": "long_chau"}))
    assert api.get(f"/runs/{RUN}/activity", headers=headers[OTHER]).status_code == 404


def test_the_words_never_show_an_id(client, pg_store):
    api, headers = client
    seed_run(pg_store)  # its step has no title
    _list_job(pg_store)
    assert _waiting(api, headers)[0]["step_name"] is None
    text = step_words.run_step_text(pg_store, RUN, STEP)
    assert STEP not in text and "trên một máy của anh chị" in text
    _sql(pg_store, "UPDATE edge_jobs SET status = 'succeeded'")
    assert step_words.run_step_text(pg_store, RUN, STEP) == ""


def test_the_words_of_a_taught_process_are_the_task_not_the_workers_name():
    definition = {"nodes": [{"id": "s", "data": {"desc": "Tải bảng kê"}}],
                  "steps": [{"id": "s", "title": "An Dũng"}]}
    assert step_words.step_words(definition, "s") == ("Tải bảng kê", "An Dũng")


def test_a_title_that_is_the_id_is_no_name(client, pg_store, monkeypatch):
    api, headers = client
    _titled(monkeypatch, STEP)
    seed_run(pg_store)
    _list_job(pg_store)
    assert _waiting(api, headers)[0]["step_name"] is None
