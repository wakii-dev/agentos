"""Stage 4 of ``cowork-sheet-row-enrich`` — R-9 "Thử lại các dòng lỗi": a new run of the
same workflow over ONLY the failed rows of an earlier run, on that run's result copy;
the ``retry_failed`` chip through ``POST /chat``.

REAL: Postgres (runs, workflows, teach session, site grants, artifacts), the teach
compose + canonical activate + ``POST /runs`` implementation, the expansion
(``expand_maps_for_run``), the reader, the merge and the report writing the copy. Doubles:
the MinIO read / write (an in-memory dict), the Temporal client.

| Test | Red when… |
|---|---|
| the retry run gets the previous COPY and only the failed rows | ``ONLY_ROWS_INPUT`` / the copy not passed |
| a second retry of the same run returns the first one | no idempotency record / lock |
| another person's or an unknown run is "not found" | ownership check removed |
| nothing to retry / still running / grant revoked are refused | gates removed |
| the retry run's expansion dispatches only those rows, the final copy has every row | ``only_rows`` removed / the report rewrites other rows |
| the chip starts the retry and relays it; a stranger's run is a 404 before the stream | chip not wired |
"""
from __future__ import annotations

import asyncio
import io
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from services.runtime import map_items, map_step
from services.runtime import workflow_param_sets_store as store_mod
from services.runtime.ai import page_read_plan as prp
from services.runtime.intent.sheet_page_read import PLANNER_MODULE
from services.tests.test_chat_page_read_turn import (  # noqa: F401 — fixtures
    _cards, client, guard, intent_db, planner,
)
from services.tests.test_page_read_plan import (  # noqa: F401 — fixtures
    KEY, LINKS, ORIGIN, OWNER, TENANT, _env, _start, files, grant_read, principal, propose,
    session, store, temporal, workbook,
)

_FIX = Path(__file__).resolve().parent / "fixtures" / "page_readers"
PAGES = {LINKS[0]: "reel.html", LINKS[1]: "post_feed.html", LINKS[2]: "post_restricted.html"}
COPY_NAME = "List - Social post (đã cập nhật).xlsx"
HEADERS = ("Lượt reaction", "Lượt comment", "Lượt chia sẻ")


@pytest.fixture
def objects(monkeypatch, files):
    """MinIO as the ``files`` dict: captured pages under ``edge/…``, uploads written back."""
    from services.runtime.report_delivery import materialize
    from services.runtime.specs import artifact_data

    def read(_store, key, **_kw):
        if key.startswith("edge/"):
            return (_FIX / key.split("/")[1]).read_bytes(), "text/html"
        return files[key], None

    def upload(content, *, key, media_type):
        files[key] = content
        return len(content)

    monkeypatch.setattr(artifact_data, "resolve_artifact_bytes", read)
    monkeypatch.setattr(materialize, "upload_rendered_content", upload)
    monkeypatch.setattr(map_step, "publish_map_item", lambda **_kw: None)
    return files


def _copy_after_first_run() -> bytes:
    """The first run's result: rows 2 and 4 got new numbers, row 3 kept the old ones."""
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(workbook()))
    ws = wb.active
    col = {c.value: c.column for c in ws[1]}
    for row, values in ((2, (2346, 4, 19)), (4, (4718, 30, 171))):
        for header, value in zip(HEADERS, values):
            ws.cell(row=row, column=col[header], value=value)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _sql(sql: str, params: tuple = ()) -> list[dict]:
    s = store()
    with s._conn() as c:
        cur = s._exec(c, sql, params)
        return [dict(r) for r in cur.fetchall()] if cur.description else []


def _definition(workflow_id: str) -> dict:
    (row,) = _sql("SELECT definition_json FROM workflows WHERE id = ?", (workflow_id,))
    raw = row["definition_json"]
    return json.loads(raw) if isinstance(raw, str) else raw


def _map_id(definition: dict) -> str:
    return next(s["id"] for s in definition["steps"] if s.get("kind") == "map")


def _first_run(objects, *, status="partially_failed", failed=("r3",)) -> dict:
    """A finished first run: started for real, then ended with ``failed`` rows + a copy."""
    p = propose()
    grant_read()
    run = _start(p)
    map_id = _map_id(_definition(run["workflow_id"]))
    parts = [{"row_key": key, "ok": key not in failed} for key in ("r2", "r3", "r4")]
    _sql("UPDATE runs SET status = ?, outputs_json = ? WHERE run_id = ?",
         (status, json.dumps({map_id: {"parts": parts}}), run["run_id"]))
    path = f"runs/{run['run_id']}/report_output/{COPY_NAME}"
    objects[path] = _copy_after_first_run()
    store().add_artifact(run["run_id"], COPY_NAME, path, content_type=None, size_bytes=10)
    return {**run, "proposal": p, "map_id": map_id, "copy": path}


def _retry(run_id: str, who: str = OWNER) -> dict:
    s = store()
    with s._conn() as c:
        return asyncio.run(prp.retry(c, principal=principal(who), tenant_id=TENANT,
                                     run_id=run_id, turn_id="turn_x"))


# ── the retry run ─────────────────────────────────────────────────────────────

def test_the_retry_runs_only_the_failed_rows_on_the_previous_copy(objects, temporal):
    first = _first_run(objects)
    out = _retry(first["run_id"])
    assert out["workflow_id"] == first["workflow_id"] and out["run_id"] != first["run_id"]
    (_name, args, run_id, _queue) = temporal.started[-1]
    assert run_id == out["run_id"]
    run_input = session(first["proposal"])[prp.PROPOSAL_KEY]["run_input"]
    inputs = args[2]
    assert inputs[map_items.ONLY_ROWS_INPUT] == {first["map_id"]: ["r3"]}
    key = inputs[run_input]
    assert key.startswith(f"tenants/{TENANT}/uploads/rty_") and key.endswith(COPY_NAME)
    assert objects[key] == objects[first["copy"]]                    # the copy, not the file
    (row,) = _sql("SELECT initiator, inputs_json FROM runs WHERE run_id = ?", (run_id,))
    recorded = row["inputs_json"] if isinstance(row["inputs_json"], dict) \
        else json.loads(row["inputs_json"])
    assert row["initiator"] == OWNER and recorded[map_items.ONLY_ROWS_INPUT] == {
        first["map_id"]: ["r3"]}


def test_a_second_retry_of_the_same_run_returns_the_first(objects, temporal):
    first = _first_run(objects)
    once = _retry(first["run_id"])
    started = len(temporal.started)
    assert _retry(first["run_id"]) == once and len(temporal.started) == started
    held = session(first["proposal"])[prp.PROPOSAL_KEY]
    assert held["retries"][first["run_id"]]["run_id"] == once["run_id"]
    assert held["retries"][first["run_id"]]["rows"] == 1


def test_two_concurrent_retries_start_one_run_without_blocking_the_event_loop(objects,
                                                                            temporal):
    """Review pass 2: a double click = two requests on ONE API event loop. The second
    waits on the session lock in a worker thread; the old code waited in the loop
    thread itself while the first request (holding the lock) needed that loop to finish
    ⇒ the whole API process hung (red: this test hangs until the DB kills the session)."""
    first = _first_run(objects)
    s = store()

    async def one() -> dict:
        with s._conn() as c:
            out = await prp.retry(c, principal=principal(OWNER), tenant_id=TENANT,
                                  run_id=first["run_id"], turn_id="turn_x")
            await asyncio.sleep(0.2)  # the lock is held while the other request waits
            return out

    async def both() -> list:
        return await asyncio.wait_for(asyncio.gather(one(), one()), timeout=30)

    a, b = asyncio.run(both())
    assert a == b and len(temporal.started) == 2                    # first run + ONE retry


def test_someone_elses_or_an_unknown_run_is_not_found(objects, temporal):
    first = _first_run(objects)
    grant_read(user="someone.else")
    with pytest.raises(prp.RetryNotFound):
        _retry(first["run_id"], who="someone.else")
    with pytest.raises(prp.RetryNotFound):
        _retry("run_00000000deadbeef")
    assert len(temporal.started) == 1                                  # the first run only


@pytest.mark.parametrize("status, failed, reason", [
    ("running", ("r3",), "run_not_finished"),
    ("succeeded", (), "nothing_to_retry"),
])
def test_nothing_runs_when_there_is_nothing_to_retry(objects, temporal, status, failed,
                                                      reason):
    first = _first_run(objects, status=status, failed=failed)
    with pytest.raises(prp.RetryUnavailable) as caught:
        _retry(first["run_id"])
    assert caught.value.reason == reason and len(temporal.started) == 1


def test_a_revoked_read_grant_stops_the_retry(objects, temporal):
    first = _first_run(objects)
    _sql("UPDATE device_site_grants SET revoked_at = NOW() WHERE tenant_id = ? "
         "AND user_sub = ?", (TENANT, OWNER))
    with pytest.raises(prp.PermissionRequired) as caught:
        _retry(first["run_id"])
    assert caught.value.origin == ORIGIN and len(temporal.started) == 1


def test_rows_whose_read_failed_are_retried_too(objects, temporal):
    """A run recorded before TD-1907 (its part says ok) still retries the unread row."""
    first = _first_run(objects, failed=())
    s = store()
    sid = s.step_started(first["run_id"], "trang_cua_tung_link[2]", "ai_generated")
    s.step_finished(sid, "succeeded", outputs={"t": [{
        "__row_key": "r4", "__read_status": "failed", "__read_reason": "login_wall"}]})
    _retry(first["run_id"])
    assert temporal.started[-1][1][2][map_items.ONLY_ROWS_INPUT] == {first["map_id"]: ["r4"]}


# ── the retry run itself: only those rows, the final copy has every row ───────

def _run(spec: dict, inputs: dict, extra: dict | None = None) -> dict:
    from services.runtime.specs.interpreter import Interpreter

    return asyncio.run(Interpreter().run_skill_spec(spec, inputs, extra=extra or {})).outputs


def test_the_retry_run_reads_only_the_failed_row_and_the_copy_keeps_every_row(objects,
                                                                            temporal):
    from openpyxl import load_workbook

    from services.runtime.activities.device_download import (
        resolve_device_recording_fetch_data,
    )
    from services.runtime.specs.jsonsafe_outputs import jsonsafe_outputs

    first = _first_run(objects)
    retry = _retry(first["run_id"])
    definition = _definition(retry["workflow_id"])
    expanded = store_mod.expand_maps_for_run(store(), {**definition,
                                                       "id": retry["workflow_id"]},
                                             run_id=retry["run_id"])["steps"]
    by_id = {s["id"]: s for s in expanded}
    jobs = [s for s in expanded if s.get("map_of") and s.get("activity") == "edge_dispatch"]
    assert [j["inputs"]["map_item"]["row_key"] for j in jobs] == ["r3"]
    assert jobs[0]["inputs"]["dynamic_params"]["url"] == LINKS[1]
    assert jobs[0]["inputs"]["tab"] == "dedicated"                   # the reader's fetch block
    collect = by_id[first["map_id"]]
    (skill,) = [s for s in expanded if s.get("map_of") and s.get("type") == "ai_generated"]
    spec = skill["config"]["skill_spec"]
    fetch = resolve_device_recording_fetch_data(
        spec, None, run_id=retry["run_id"], task_id="t", store=None,
        inputs={**skill["inputs"], "_device_object_key": f"edge/{PAGES[LINKS[1]]}/page.html"})
    vars_ = {skill["id"]: jsonsafe_outputs(_run(spec, {}, extra=fetch))}
    collected = map_step.collect(collect, vars_)
    assert [(p["row_key"], p["ok"]) for p in collected["parts"]] == [("r3", True)]

    merge = next(s for s in expanded if s.get("depends_on") == [first["map_id"]])
    report = next(s for s in expanded if s.get("depends_on") == [merge["id"]])
    body_out = next(iter(collect["map_collect"]["outputs"]))
    merged = _run(merge["config"]["skill_spec"], {
        merge["config"]["skill_spec"]["inputs"][0]["name"]: collected[body_out]})
    report_spec = report["config"]["skill_spec"]
    run_input = session(first["proposal"])[prp.PROPOSAL_KEY]["run_input"]
    source = temporal.started[-1][1][2][run_input]
    out = _run(report_spec, {report_spec["inputs"][0]["name"]: next(iter(merged.values()))},
               extra={"template_files": {run_input: objects[source]}, "tenant_id": TENANT})
    artifact = next(iter(out.values()))
    assert artifact.public_dict()["summary"] == {"ok": 1, "partial": 0, "failed": 0,
                                                 "total": 1}
    (delivery,) = [d for d in artifact.deliveries if d.content]
    ws = load_workbook(io.BytesIO(delivery.content)).active
    col = {c.value: c.column for c in ws[1]}
    cell = lambda r, h: ws.cell(row=r, column=col[h]).value  # noqa: E731
    assert [cell(2, h) for h in HEADERS] == [2346, 4, 19]           # first run's numbers kept
    assert [cell(3, h) for h in HEADERS] == [37485, 391, 1300]      # the retried row, read now
    assert [cell(4, h) for h in HEADERS] == [4718, 30, 171]
    assert cell(2, "Ghi chú cập nhật") is None and str(cell(3, "Ghi chú cập nhật")).startswith(
        "✅")                                                          # untouched rows unwritten


# ── the chip (POST /chat) ─────────────────────────────────────────────────────

@pytest.fixture
def chat(monkeypatch, planner, client, intent_db):  # noqa: F811
    """The chat harness of ``test_chat_page_read_turn`` + ``retry`` on the planner double."""
    from services.tests.test_chat_page_read_turn_run import _Store

    calls: list[dict] = []
    fake = sys.modules[PLANNER_MODULE]

    class RetryNotFound(LookupError):
        pass

    class RetryUnavailable(ValueError):
        def __init__(self, reason, message):
            super().__init__(message)
            self.reason = reason

    async def retry(conn, *, principal, tenant_id, run_id, turn_id=None):
        calls.append({"run_id": run_id, "user": principal.username, "turn_id": turn_id})
        if run_id != "run_0123456789abcdef":
            raise RetryNotFound(run_id)
        return {"run_id": "run_retry_1", "workflow_id": "wf_pr_1"}

    fake.retry, fake.RetryNotFound, fake.RetryUnavailable = retry, RetryNotFound, \
        RetryUnavailable
    runs = _Store(phase="succeeded")
    monkeypatch.setattr("services.api.routes_runs._get_store", lambda: runs)
    monkeypatch.setattr("services.api.authz_evaluator.authorize",
                        lambda principal, permission: SimpleNamespace(allow=True))
    monkeypatch.setattr("services.runtime.run_summary.load", lambda run_id, store=None: None)
    return SimpleNamespace(client=client, calls=calls)


def _chip(client, chip_id: str):
    return client.post("/chat", json={"surface": "cowork", "conversation_id": "conv_5e1a0c77",
                                      "message": {"kind": "chip", "of_turn": "turn_s1",
                                                  "chip_id": chip_id}})


def test_the_retry_chip_starts_the_retry_and_relays_its_run(chat, guard):
    res = _chip(chat.client, "sheet_read:retry:run_0123456789abcdef")
    assert res.status_code == 200, res.text
    assert chat.calls == [{"run_id": "run_0123456789abcdef", "user": OWNER,
                           "turn_id": "turn_s1"}]
    cards = _cards(res)
    assert cards[0]["card"] == "run_status" and cards[0]["run_id"] == "run_retry_1"
    assert guard.calls == []                         # no free text: nothing for the guard


def test_a_retry_chip_for_someone_elses_run_is_refused_before_the_stream(chat):
    res = _chip(chat.client, "sheet_read:retry:run_00000000deadbeef")
    assert res.status_code == 404, res.text
    assert res.json()["reason"] == "retry_run_not_found"


def test_a_form_naming_a_retry_label_never_starts_a_retry(chat, guard):
    res = chat.client.post("/chat", json={
        "surface": "cowork", "conversation_id": "conv_5e1a0c77",
        "message": {"kind": "form", "of_turn": "turn_s1",
                    "form_id": "sheet_read:retry:run_0123456789abcdef", "values": {}}})
    assert res.status_code == 200 and chat.calls == []
    assert [c["card"] for c in _cards(res)] == ["thinking", "held"]   # gateway: not allowed
