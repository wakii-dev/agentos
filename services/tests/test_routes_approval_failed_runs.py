"""approvals-rejected-block-failed-runs T-4 — the "Chạy lỗi" API (R-4, R-5 d/e/g, D-3, D-4).

PG-only (run via ``scripts/test-eks.sh``). The ticket run is minted by the REAL poll (the MCP
search is replaced as in ``test_dwf_trigger_ticket_poll``), failed through the ONE status writer
(``Store.set_run_status`` → ``run_waits.after_run_finished`` → ``auto_run_failure``), then driven
through the real routes with dev tokens. The durable engine is a recording fake.

Red when reverted (each gate on its own):
  * list not filtered by ``_approval_scope.failed_run_visible``     → test_list_by_viewer
  * detail / actions not 404 for a row the caller cannot see        → test_detail_*, test_actions_404_*
  * ``can_act`` not required on rerun / resolve                     → test_auditor_cannot_*
  * rerun key not a function of the row (second click → 2nd run)    → test_a_second_click_is_*
  * rerun minting through ``store.create_run`` (no spawn ledger)    → test_rerun_*_ledger
  * rerun status written before the engine accepted the start, and not put back on failure
                                                                    → test_engine_failure_*
  * the row claimed AFTER the start (review P2-1)                   → test_a_rerun_that_finishes_*,
                                                                      test_a_manual_close_while_*
  * rerun ignoring an active scan block (review P2-2)               → test_rerun_is_refused_while_*
  * ``resolve`` accepting a blank note                              → test_resolve_*_note
  * the rerun's ``rerun_requested`` row not closed by ``_resolve``  → test_a_rerun_that_goes_through_*
"""
from __future__ import annotations

import itertools

import pytest
from fastapi.testclient import TestClient

from services.api import app as app_module
from services.api import routes_approval_failed_runs as failed_routes
from services.api.app import app
from services.api.auth import SEED_USERS, make_dev_token
from services.tests.test_dwf_trigger_ticket_poll import TENANT, WF, _runs, store  # noqa: F401
from services.tests.test_ticket_scan_block import _audits, _handoff_child, _reject, _start

OTHER_TENANT = "long_chau"
BROWSE = "https://jira.example.test/browse/{key}"
LIST_KEYS = {"id", "item_key", "ticket_url", "workflow_id", "workflow_name", "run_id",
             "summary_code", "summary_step", "summary_tool", "hint_code", "hint_system",
             "hint_person", "can_act", "created_at", "kind", "rerun_count", "last_rerun_at",
             "last_rerun_by"}
DETAIL_KEYS = LIST_KEYS | {"status", "run_status", "faults", "run_error", "history",
                           "read_results", "read_results_cut", "held_writes", "held_writes_cut"}
MONITOR_EMAIL = "monitor.fr@example.test"
USERS = {  # name → (roles, email, tenant)
    "fr.lead": (["ams.lead"], "fr.lead@example.test", TENANT),
    "fr.auditor": (["ams.auditor"], "fr.auditor@example.test", TENANT),
    "fr.monitor": (["ams.operator"], MONITOR_EMAIL, TENANT),
    "fr.stranger": (["finance.approver"], "fr.stranger@example.test", TENANT),
    "fr.admin": (["platform.admin"], "fr.admin@example.test", TENANT),
    "fr.lead.other": (["ams.lead"], "fr.lead.other@example.test", OTHER_TENANT),
}


class FakeEngine:
    """Records ``start_workflow``; ``fail`` makes it refuse like an engine that is down."""

    def __init__(self) -> None:
        self.started: list[dict] = []
        self.fail = False

    async def start_workflow(self, workflow, *, args, id, task_queue, id_reuse_policy):
        if self.fail:
            raise RuntimeError("engine down")
        self.started.append({"workflow": workflow, "args": args, "id": id,
                             "task_queue": task_queue, "reuse": id_reuse_policy})


@pytest.fixture
def engine(monkeypatch) -> FakeEngine:
    fake = FakeEngine()

    async def _client():
        return fake

    monkeypatch.setattr(failed_routes, "_get_temporal_client", _client)
    return fake


@pytest.fixture
def client(monkeypatch, store) -> TestClient:  # noqa: F811 - the poll suite's PG store
    monkeypatch.setattr(app_module, "_store", store)
    monkeypatch.setattr("services.api.config_integrations.get_ticket_browse_url",
                        lambda: BROWSE)
    for name, (roles, email, tenant) in USERS.items():
        monkeypatch.setitem(SEED_USERS, name, {
            "password": "demo", "email": email, "name": name, "roles": list(roles),
            "groups": list(roles), "chain": tenant})
    return TestClient(app, raise_server_exceptions=False)


def _h(user: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {make_dev_token(user)}"}


def _rows(store, where: str = "TRUE", params: tuple = ()) -> list[dict]:
    with store._conn() as c:
        return [dict(r) for r in store._fetchall(
            c, f"SELECT * FROM auto_run_failures WHERE {where} ORDER BY id", params)]


def _failed_ticket(store, monkeypatch, tmp_path, *, domain: str = "ams",
                   monitor: str | None = MONITOR_EMAIL) -> tuple[str, dict]:
    """A ticket run the poll minted, ended ``failed`` → (its run id, the ``open`` row)."""
    key, run_id = _start(store, monkeypatch, tmp_path)
    with store._conn() as c:
        store._exec(c, "UPDATE workflows SET domain = %s WHERE id = %s", (domain, WF))
    store.set_run_status(run_id, "failed", error="boom")
    [row] = _rows(store, "status = 'open'")
    if monitor:
        with store._conn() as c:
            store._exec(c, "UPDATE auto_run_failures SET monitor_email = %s WHERE id = %s",
                        (monitor, row["id"]))
    return run_id, row


def _ids(resp) -> list[int]:
    assert resp.status_code == 200, resp.text
    return [r["id"] for r in resp.json()]


# ── GET /approvals/failed-runs ───────────────────────────────────────────────

@pytest.mark.parametrize("user,sees,can_act", [
    ("fr.admin", True, True),
    ("fr.lead", True, True),            # lead of the domain, holds failed_runs.act
    ("fr.auditor", True, False),        # reads the domain, may not act
    ("fr.monitor", True, True),         # the ticket's Monitor (email) + failed_runs.act
    ("fr.stranger", False, False),
    ("fr.lead.other", False, False),    # same role, other tenant
])
def test_list_by_viewer(client, store, monkeypatch, tmp_path, user, sees, can_act):
    _, row = _failed_ticket(store, monkeypatch, tmp_path)
    r = client.get("/approvals/failed-runs", headers=_h(user))
    assert r.status_code == 200, r.text
    if not sees:
        assert r.json() == []
        return
    [item] = r.json()
    assert set(item) == LIST_KEYS            # monitor_email / tenant_id never leave
    assert (item["id"], item["item_key"], item["run_id"], item["workflow_id"]) == (
        row["id"], "AMS-101", row["run_id"], WF)
    assert item["workflow_name"] == "Tiếp nhận"
    assert item["ticket_url"] == "https://jira.example.test/browse/AMS-101"
    assert (item["summary_code"], item["can_act"]) == ("run_failed", can_act)


def test_list_shows_only_open_rows(client, store, monkeypatch, tmp_path):
    _, row = _failed_ticket(store, monkeypatch, tmp_path)
    assert _ids(client.get("/approvals/failed-runs", headers=_h("fr.lead"))) == [row["id"]]
    with store._conn() as c:
        store._exec(c, "UPDATE auto_run_failures SET status = 'superseded' WHERE id = %s",
                    (row["id"],))
    assert _ids(client.get("/approvals/failed-runs", headers=_h("fr.lead"))) == []


def test_a_monitor_of_another_ticket_sees_nothing(client, store, monkeypatch, tmp_path):
    _failed_ticket(store, monkeypatch, tmp_path, domain="", monitor="someone.else@example.test")
    assert _ids(client.get("/approvals/failed-runs", headers=_h("fr.monitor"))) == []
    # no domain and no Monitor on the row: only an admin sees it (fail-closed)
    assert _ids(client.get("/approvals/failed-runs", headers=_h("fr.lead"))) == []
    assert len(_ids(client.get("/approvals/failed-runs", headers=_h("fr.admin")))) == 1


def test_a_row_nobody_monitors_is_seen_by_its_domain_but_only_read(
        client, store, monkeypatch, tmp_path, engine):
    """approval-ux-wave-3 C-2: no ``monitor_email`` ⇒ every member of the domain sees it (here an
    ``ams.operator``, who does not hold ``approvals.view_domain``); can_act is NOT widened."""
    _, row = _failed_ticket(store, monkeypatch, tmp_path, monitor=None)
    for user in ("fr.admin", "fr.lead", "fr.auditor", "fr.monitor"):
        assert _ids(client.get("/approvals/failed-runs", headers=_h(user))) == [row["id"]], user
    [item] = client.get("/approvals/failed-runs", headers=_h("fr.monitor")).json()
    assert item["can_act"] is False
    assert _ids(client.get("/approvals/failed-runs", headers=_h("fr.stranger"))) == []  # finance
    assert _ids(client.get("/approvals/failed-runs", headers=_h("fr.lead.other"))) == []  # tenant
    assert client.get(f"/approvals/failed-runs/{row['id']}", headers=_h("fr.monitor")
                      ).status_code == 200
    assert client.get(f"/approvals/failed-runs/{row['id']}", headers=_h("fr.stranger")
                      ).status_code == 404
    for path, body in (("rerun", None), ("resolve", {"note": "đã xử lý"})):
        r = client.post(f"/approvals/failed-runs/{row['id']}/{path}", json=body,
                        headers=_h("fr.monitor"))
        assert r.status_code == 403, (path, r.text)
    assert _rows(store)[0]["status"] == "open" and engine.started == []


def test_a_row_with_a_monitor_is_not_opened_to_the_domain(client, store, monkeypatch, tmp_path):
    _failed_ticket(store, monkeypatch, tmp_path, monitor="someone.else@example.test")
    assert _ids(client.get("/approvals/failed-runs", headers=_h("fr.monitor"))) == []


def test_a_link_is_absent_when_the_ticket_page_is_not_configured(client, store, monkeypatch,
                                                                  tmp_path):
    _failed_ticket(store, monkeypatch, tmp_path)
    monkeypatch.setattr("services.api.config_integrations.get_ticket_browse_url", lambda: "")
    [item] = client.get("/approvals/failed-runs", headers=_h("fr.lead")).json()
    assert item["ticket_url"] is None


# ── GET /approvals/failed-runs/{id} ──────────────────────────────────────────

def test_detail_has_faults_error_and_history(client, store, monkeypatch, tmp_path):
    run_id, row = _failed_ticket(store, monkeypatch, tmp_path)
    r = client.get(f"/approvals/failed-runs/{row['id']}", headers=_h("fr.lead"))
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) == DETAIL_KEYS
    assert (body["status"], body["run_status"], body["run_error"]) == ("open", "failed", "boom")
    assert body["faults"] == [] and body["history"] == []
    assert (body["read_results"], body["held_writes"]) == ([], [])
    assert (body["read_results_cut"], body["held_writes_cut"]) == (False, False)
    # a newer failure of the same ticket (a hand-off child of the same chain) supersedes it:
    # the old row is then the history of the new one
    child = _handoff_child(store, run_id, "hand_a", tmp_path)
    store.set_run_status(child, "failed", error="again")
    [new] = _rows(store, "status = 'open'")
    again = client.get(f"/approvals/failed-runs/{new['id']}", headers=_h("fr.lead")).json()
    assert [h["id"] for h in again["history"]] == [row["id"]]
    assert again["history"][0]["status"] == "superseded"
    old = client.get(f"/approvals/failed-runs/{row['id']}", headers=_h("fr.lead")).json()
    assert (old["status"], old["can_act"]) == ("superseded", False)  # history is never actionable


def test_detail_carries_the_runs_result_tables_when_declared(client, store, monkeypatch, tmp_path):
    """#2533 R-3: the row's detail carries the run's ``result_steps`` tables (INC-03: one row per
    order) read by the canonical ``run_result_tables.load_results``, under the ROW's visibility."""
    from services.runtime import run_result_tables

    _run_id, row = _failed_ticket(store, monkeypatch, tmp_path)
    table = {"step_id": "s06h_result", "title": "Từng đơn", "status": "succeeded",
             "columns": ["orderCode"], "rows": [["80006239781794888242925"]], "row_count": 1,
             "truncated": False}
    seen = []
    monkeypatch.setattr(run_result_tables, "load_results",
                        lambda run_id, *, run, store: seen.append(run_id) or [table])
    body = client.get(f"/approvals/failed-runs/{row['id']}", headers=_h("fr.lead")).json()
    assert body["results"] == [table] and seen == [row["run_id"]]


@pytest.mark.parametrize("user", ["fr.stranger", "fr.lead.other"])
def test_detail_is_404_for_a_row_the_caller_cannot_see(client, store, monkeypatch, tmp_path, user):
    _, row = _failed_ticket(store, monkeypatch, tmp_path)
    assert client.get(f"/approvals/failed-runs/{row['id']}", headers=_h(user)).status_code == 404
    assert client.get("/approvals/failed-runs/999999", headers=_h("fr.admin")).status_code == 404


# ── the three blocks of the detail (#2352): read · faults · held ─────────────

READ_KEYS = {"step_id", "server", "tool", "status", "write", "summary", "summary_truncated", "at"}
HELD_KEYS = {"step_id", "kind", "server", "tool", "target_workflow", "payload_redacted",
             "payload_truncated", "held_at"}
_TICK = itertools.count()


def _call_row(store, run_id: str, step_id: str, response: dict, *, status: str = "succeeded",
              tenant: str = TENANT) -> None:
    """One ``tool_invocations`` row as ``mcp_call._finish`` leaves it (response already redacted);
    each row closes one second after the previous one, so the order is the insert order."""
    import uuid

    with store._conn() as c:
        store._exec(c, "INSERT INTO tool_invocations (idempotency_key, tenant_id, run_id, step_id, "
                       "server_key, tool_name, status, response_redacted, error_reason, "
                       "finished_at) VALUES (%s,%s,%s,%s,'lc-rsa-order-read','getOrderHistory',"
                       "%s,%s,%s,NOW() + make_interval(secs => %s))",
                    (f"k-{uuid.uuid4().hex}", tenant, run_id, step_id, status,
                     store._json(response), "schema" if status == "failed" else None,
                     float(next(_TICK))))


def test_detail_shows_what_was_read_and_what_was_held(client, store, monkeypatch, tmp_path):
    """AMS sees the state of the ticket: the successful reads (redacted output, short), and the
    write / hand-off the platform kept back — the comment text word for word to paste by hand."""
    from services.runtime import run_held_writes as rhw

    run_id, row = _failed_ticket(store, monkeypatch, tmp_path)
    _call_row(store, run_id, "s03a_get_order_history[1]", {"orderCode": "B-0002",
                                                           "isPayment": True})
    _call_row(store, run_id, "s03a_get_order_history[0]", {}, status="failed")   # not a read
    _call_row(store, run_id, "s02_big", {"blob": "z" * 2000})
    _call_row(store, "run_someone_else", "s01", {"x": 1})                         # other run
    _call_row(store, run_id, "s01_other_tenant", {"x": 1}, tenant=OTHER_TENANT)   # other tenant
    comment = {"issue_key": "AMS-101", "comment_body": "Đơn B-0002 đã thanh toán.\nDòng 2."}
    assert rhw.record(store, tenant_id=TENANT, run_id=run_id, held=rhw.held_write(
        step_id="s05_jira_add_comment", server="jira-write", tool="jira_add_comment",
        request_redacted=comment))
    assert rhw.record(store, tenant_id=TENANT, run_id=run_id, held=rhw.HeldWrite(
        "handoff", "s09_to_w1_04", {"ticket_note": "n" * (rhw.TEXT_MAX + 10)},
        target_workflow="wf_ams_w1_04"))

    body = client.get(f"/approvals/failed-runs/{row['id']}", headers=_h("fr.lead")).json()
    reads = body["read_results"]
    assert [r["step_id"] for r in reads] == ["s03a_get_order_history[1]", "s02_big"]
    assert all(set(r) == READ_KEYS for r in reads)
    assert (reads[0]["server"], reads[0]["tool"], reads[0]["status"]) == (
        "lc-rsa-order-read", "getOrderHistory", "succeeded")
    import json

    assert json.loads(reads[0]["summary"]) == {"orderCode": "B-0002", "isPayment": True}  # key order is not contract
    assert reads[0]["summary_truncated"] is False and reads[0]["write"] is None  # tool unknown
    assert reads[1]["summary_truncated"] is True and reads[1]["summary"].endswith(rhw.CUT)
    assert len(reads[1]["summary"]) == rhw.SUMMARY_MAX + len(rhw.CUT)

    write, hand = body["held_writes"]
    assert set(write) == HELD_KEYS == set(hand)
    assert (write["kind"], write["step_id"], write["server"], write["tool"]) == (
        "mcp_write", "s05_jira_add_comment", "jira-write", "jira_add_comment")
    assert write["payload_redacted"] == comment and write["payload_truncated"] is False
    assert (hand["kind"], hand["target_workflow"], hand["payload_truncated"]) == (
        "handoff", "wf_ams_w1_04", True)
    note = hand["payload_redacted"]["ticket_note"]
    assert note == "n" * rhw.TEXT_MAX + rhw.CUT                                  # cut, marked
    assert (body["read_results_cut"], body["held_writes_cut"]) == (False, False)


def test_detail_blocks_are_capped_and_say_so(client, store, monkeypatch, tmp_path):
    from services.runtime import run_held_writes as rhw

    run_id, row = _failed_ticket(store, monkeypatch, tmp_path)
    for i in range(rhw.LIST_MAX + 1):
        _call_row(store, run_id, f"s_read[{i}]", {"i": i})
    body = client.get(f"/approvals/failed-runs/{row['id']}", headers=_h("fr.lead")).json()
    assert len(body["read_results"]) == rhw.LIST_MAX and body["read_results_cut"] is True
    assert body["held_writes_cut"] is False


# ── POST …/rerun ─────────────────────────────────────────────────────────────

def test_actions_404_for_a_row_the_caller_cannot_see(client, store, monkeypatch, tmp_path, engine):
    _, row = _failed_ticket(store, monkeypatch, tmp_path)
    for path, body in (("rerun", None), ("resolve", {"note": "đã xử lý"})):
        for user in ("fr.stranger", "fr.lead.other"):  # no scope / same role in another tenant
            r = client.post(f"/approvals/failed-runs/{row['id']}/{path}", json=body,
                            headers=_h(user))
            assert r.status_code == 404, (user, path, r.text)
    assert _rows(store)[0]["status"] == "open" and engine.started == []


def test_auditor_cannot_rerun_or_resolve(client, store, monkeypatch, tmp_path, engine):
    _, row = _failed_ticket(store, monkeypatch, tmp_path)
    for path, body in (("rerun", None), ("resolve", {"note": "đã xử lý"})):
        r = client.post(f"/approvals/failed-runs/{row['id']}/{path}", json=body,
                        headers=_h("fr.auditor"))
        assert r.status_code == 403, r.text
    assert _rows(store)[0]["status"] == "open" and engine.started == []
    assert len(_runs(store)) == 1  # nothing was minted


def test_rerun_mints_one_run_through_the_ledger_and_starts_it(client, store, monkeypatch,
                                                               tmp_path, engine):
    run_id, row = _failed_ticket(store, monkeypatch, tmp_path)
    r = client.post(f"/approvals/failed-runs/{row['id']}/rerun", headers=_h("fr.lead"))
    assert r.status_code == 202, r.text
    body = r.json()
    assert set(body) == {"id", "status", "rerun_run_id"}
    assert (body["id"], body["status"]) == (row["id"], "rerun_requested")
    new_run = body["rerun_run_id"]
    assert new_run != run_id
    # the engine got exactly this run, as dispatch_spawned would start it
    [start] = engine.started
    assert (start["workflow"], start["id"], start["task_queue"]) == (
        "RunWorkflow", new_run, "agentos-default")
    assert start["args"][:2] == [new_run, WF]
    assert start["args"][2]["ticket"]["key"] == "AMS-101"
    assert (start["args"][2]["run_id"], start["args"][2]["initiator"]) == (new_run, "ticket_poll")
    # the ledger: a ticket-origin row for the SAME ticket and trigger, dispatched, own key
    with store._conn() as c:
        spawns = [dict(s) for s in store._fetchall(
            c, "SELECT run_id, origin, source_ref, item_key, item_version, spawn_key, "
               "dispatched_at FROM run_spawns WHERE item_key = 'AMS-101' ORDER BY claimed_at")]
    first, second = spawns
    assert second["run_id"] == new_run and second["dispatched_at"] is not None
    assert (second["origin"], second["source_ref"], second["item_version"]) == (
        first["origin"], first["source_ref"], first["item_version"])
    assert second["spawn_key"] != first["spawn_key"]
    # the row now waits on the rerun; it is hidden from the open list
    [stored] = _rows(store, "id = %s", (row["id"],))
    assert (stored["status"], stored["rerun_run_id"], stored["closed_by"]) == (
        "rerun_requested", new_run, "fr.lead")
    assert _ids(client.get("/approvals/failed-runs", headers=_h("fr.lead"))) == []
    [audit] = _audits(store, "trigger.ticket.failed_run_rerun")
    assert audit["actor"] == "fr.lead" and audit["payload_json"]["rerun_run_id"] == new_run


def test_a_second_click_is_409_and_never_a_second_run(client, store, monkeypatch, tmp_path,
                                                       engine):
    _, row = _failed_ticket(store, monkeypatch, tmp_path)
    assert client.post(f"/approvals/failed-runs/{row['id']}/rerun",
                       headers=_h("fr.lead")).status_code == 202
    again = client.post(f"/approvals/failed-runs/{row['id']}/rerun", headers=_h("fr.lead"))
    assert again.status_code == 409, again.text
    assert len(_runs(store)) == 2 and len(engine.started) == 1


def test_two_concurrent_clicks_reach_the_same_run(store, monkeypatch, tmp_path):
    """The key is a function of the row: the second caller (which read the row while it was
    still ``open``) mints nothing new, starts nothing, and is told it is the same run."""
    import asyncio

    from services.runtime.triggers.failed_run_rerun import rerun

    _, row = _failed_ticket(store, monkeypatch, tmp_path)
    engine = FakeEngine()
    first = asyncio.run(rerun(store, engine, row, requested_by="a"))
    second = asyncio.run(rerun(store, engine, row, requested_by="b"))
    assert (first.changed, second.changed) == (True, False)
    assert first.run_id == second.run_id
    assert len(_runs(store)) == 2 and len(engine.started) == 1
    assert [r["closed_by"] for r in _rows(store, "id = %s", (row["id"],))] == ["a"]


def test_rerun_is_refused_when_the_target_cannot_run_now(client, store, monkeypatch, tmp_path,
                                                          engine):
    _, row = _failed_ticket(store, monkeypatch, tmp_path)
    with store._conn() as c:
        store._exec(c, "UPDATE workflows SET status = 'draft' WHERE id = %s", (WF,))
    r = client.post(f"/approvals/failed-runs/{row['id']}/rerun", headers=_h("fr.lead"))
    assert r.status_code == 409, r.text
    assert r.json()["reason"] == "rerun_refused" and r.json()["refusal"] == "TargetNotReady"
    assert _rows(store)[0]["status"] == "open"
    assert len(_runs(store)) == 1 and engine.started == []


def test_rerun_without_a_durable_engine_is_503(client, store, monkeypatch, tmp_path):
    _, row = _failed_ticket(store, monkeypatch, tmp_path)

    async def _none():
        return None

    monkeypatch.setattr(failed_routes, "_get_temporal_client", _none)
    r = client.post(f"/approvals/failed-runs/{row['id']}/rerun", headers=_h("fr.lead"))
    assert r.status_code == 503, r.text
    assert _rows(store)[0]["status"] == "open" and len(_runs(store)) == 1


def test_engine_failure_keeps_the_row_open_and_the_next_click_reuses_the_minted_run(
        client, store, monkeypatch, tmp_path, engine):
    _, row = _failed_ticket(store, monkeypatch, tmp_path)
    engine.fail = True
    r = client.post(f"/approvals/failed-runs/{row['id']}/rerun", headers=_h("fr.lead"))
    assert r.status_code == 503, r.text
    assert _rows(store)[0]["status"] == "open"
    minted = [x["run_id"] for x in _runs(store)]
    assert len(minted) == 2  # the run was minted, never dispatched
    engine.fail = False
    ok = client.post(f"/approvals/failed-runs/{row['id']}/rerun", headers=_h("fr.lead"))
    assert ok.status_code == 202, ok.text
    assert [x["run_id"] for x in _runs(store)] == minted  # same key ⇒ same run, no third
    assert ok.json()["rerun_run_id"] == minted[1] and len(engine.started) == 1


# ── review P2-1: claim before start · P2-2: a rejection is not bypassed ─────

class FinishingEngine(FakeEngine):
    """The started run ENDS before ``start_workflow`` returns (a fast rerun); ``resolve`` also
    tries "Đã xử lý tay" in that very window."""

    def __init__(self, store, row=None) -> None:
        super().__init__()
        self.store, self.row, self.resolve_refused = store, row, None

    async def start_workflow(self, workflow, *, args, id, task_queue, id_reuse_policy):
        from services.runtime.triggers.failed_run_rerun import FailureNotOpen, resolve_manual

        await super().start_workflow(workflow, args=args, id=id, task_queue=task_queue,
                                     id_reuse_policy=id_reuse_policy)
        if self.row is not None:
            try:
                resolve_manual(self.store, self.row, closed_by="fr.monitor", note="tay")
                self.resolve_refused = False
            except FailureNotOpen:
                self.resolve_refused = True
        self.store.set_run_status(id, "succeeded")


def _use(monkeypatch, engine) -> None:
    async def _client():
        return engine

    monkeypatch.setattr(failed_routes, "_get_temporal_client", _client)


def test_a_rerun_that_finishes_before_the_click_returns_is_202_and_resolved(client, store,
                                                                            monkeypatch, tmp_path):
    """The row is claimed and points at the run BEFORE the start: the run's own end closes it
    (``resolved_rerun``) and the click is still answered 202, never 409."""
    _, row = _failed_ticket(store, monkeypatch, tmp_path)
    _use(monkeypatch, FinishingEngine(store))
    r = client.post(f"/approvals/failed-runs/{row['id']}/rerun", headers=_h("fr.lead"))
    assert r.status_code == 202, r.text
    [stored] = _rows(store, "id = %s", (row["id"],))
    assert (stored["status"], stored["rerun_run_id"]) == ("resolved_rerun", r.json()["rerun_run_id"])
    [audit] = _audits(store, "trigger.ticket.failed_run_rerun")
    assert audit["payload_json"]["rerun_run_id"] == r.json()["rerun_run_id"]


def test_a_manual_close_while_the_rerun_starts_is_refused(client, store, monkeypatch, tmp_path):
    """No running rerun is ever left behind a ``resolved_manual`` row."""
    _, row = _failed_ticket(store, monkeypatch, tmp_path)
    engine = FinishingEngine(store, row=row)
    _use(monkeypatch, engine)
    r = client.post(f"/approvals/failed-runs/{row['id']}/rerun", headers=_h("fr.lead"))
    assert r.status_code == 202, r.text
    assert engine.resolve_refused is True
    [stored] = _rows(store, "id = %s", (row["id"],))
    assert stored["status"] == "resolved_rerun" and stored["closed_by"] == "system:auto_run_failure"


def test_rerun_is_refused_while_a_rejection_blocks_the_ticket(client, store, monkeypatch,
                                                               tmp_path, engine):
    """A person rejected an approval of this ticket: "Chạy lại" would bypass that "no". 409
    ``ticket_scan_blocked``, nothing claimed or minted; after "Cho quét lại" it runs."""
    from services.runtime.triggers.ticket_scan_block import release

    run_id, row = _failed_ticket(store, monkeypatch, tmp_path)
    _reject(store, run_id)
    r = client.post(f"/approvals/failed-runs/{row['id']}/rerun", headers=_h("fr.lead"))
    assert r.status_code == 409, r.text
    assert r.json()["reason"] == "ticket_scan_blocked" and r.json()["code"] == "RESOURCE_CONFLICT"
    assert _rows(store, "id = %s", (row["id"],))[0]["status"] == "open"
    assert len(_runs(store)) == 1 and engine.started == []
    release(store, tenant_id=TENANT, item_key="AMS-101", released_by="fr.lead")
    ok = client.post(f"/approvals/failed-runs/{row['id']}/rerun", headers=_h("fr.lead"))
    assert ok.status_code == 202, ok.text
    assert len(engine.started) == 1


# ── the row follows its rerun (T-2 lifecycle × this API) ─────────────────────

def test_a_rerun_that_goes_through_resolves_the_row(client, store, monkeypatch, tmp_path, engine):
    _, row = _failed_ticket(store, monkeypatch, tmp_path)
    new_run = client.post(f"/approvals/failed-runs/{row['id']}/rerun",
                          headers=_h("fr.lead")).json()["rerun_run_id"]
    store.set_run_status(new_run, "succeeded")
    [stored] = _rows(store, "id = %s", (row["id"],))
    assert (stored["status"], stored["closed_by"]) == (
        "resolved_rerun", "system:auto_run_failure")
    assert _ids(client.get("/approvals/failed-runs", headers=_h("fr.lead"))) == []


def test_a_rerun_that_fails_again_opens_a_new_row(client, store, monkeypatch, tmp_path, engine):
    _, row = _failed_ticket(store, monkeypatch, tmp_path)
    new_run = client.post(f"/approvals/failed-runs/{row['id']}/rerun",
                          headers=_h("fr.lead")).json()["rerun_run_id"]
    store.set_run_status(new_run, "failed", error="still")
    [fresh] = [r for r in _rows(store, "status = 'open'")]
    assert fresh["id"] != row["id"] and fresh["run_id"] == new_run
    [closed] = _rows(store, "id = %s", (row["id"],))
    assert (closed["status"], closed["close_note"], closed["closed_by"]) == (
        "superseded", "Chạy lại vẫn chưa qua", "fr.lead")
    resp = client.get("/approvals/failed-runs", headers=_h("fr.lead"))
    assert _ids(resp) == [fresh["id"]]
    [item] = resp.json()
    assert (item["rerun_count"], item["last_rerun_by"]) == (1, "fr.lead")
    assert item["last_rerun_at"]


# ── POST …/resolve ───────────────────────────────────────────────────────────

def test_resolve_by_hand_records_who_when_and_why(client, store, monkeypatch, tmp_path):
    _, row = _failed_ticket(store, monkeypatch, tmp_path)
    r = client.post(f"/approvals/failed-runs/{row['id']}/resolve",
                    json={"note": "  Đã xử lý trên Jira  "}, headers=_h("fr.monitor"))
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) == {"id", "status", "closed_by", "closed_at"}
    assert (body["id"], body["status"], body["closed_by"]) == (
        row["id"], "resolved_manual", "fr.monitor")
    [stored] = _rows(store, "id = %s", (row["id"],))
    assert (stored["status"], stored["close_note"], stored["closed_by"]) == (
        "resolved_manual", "Đã xử lý trên Jira", "fr.monitor")
    assert stored["closed_at"] is not None
    assert _ids(client.get("/approvals/failed-runs", headers=_h("fr.lead"))) == []
    [audit] = _audits(store, "trigger.ticket.failed_run_resolved")
    assert audit["actor"] == "fr.monitor" and audit["payload_json"]["note"] == "Đã xử lý trên Jira"
    # not open any more: a second attempt is a conflict, nothing rewritten
    again = client.post(f"/approvals/failed-runs/{row['id']}/resolve",
                        json={"note": "lại"}, headers=_h("fr.lead"))
    assert again.status_code == 409
    assert _rows(store, "id = %s", (row["id"],))[0]["closed_by"] == "fr.monitor"


@pytest.mark.parametrize("payload", [{}, {"note": ""}, {"note": "   "}, {"note": "x" * 501},
                                     {"note": None}])
def test_resolve_needs_a_note_of_1_to_500_characters(client, store, monkeypatch, tmp_path,
                                                      payload):
    _, row = _failed_ticket(store, monkeypatch, tmp_path)
    r = client.post(f"/approvals/failed-runs/{row['id']}/resolve", json=payload,
                    headers=_h("fr.lead"))
    assert r.status_code == 422, r.text
    assert _rows(store)[0]["status"] == "open"


def test_a_note_of_exactly_500_characters_is_taken(client, store, monkeypatch, tmp_path):
    _, row = _failed_ticket(store, monkeypatch, tmp_path)
    r = client.post(f"/approvals/failed-runs/{row['id']}/resolve", json={"note": "x" * 500},
                    headers=_h("fr.lead"))
    assert r.status_code == 200, r.text
