"""digital-worker-factory T-5 — ticket trigger: exactly one run per ticket (R-6c).

PG-only. The MCP call itself (hub, owner credential, mock server) is covered by the
0A suites; here ``ticket_poll._search`` is replaced by the SAME output the
``jira-confluence`` mock returns, so what is proven is the poll's own contract:
dedup, watermark, crash recovery, gating — plus one test that ``_search`` calls the
hub as the worker owner with the usage binding.
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime, timezone

import pytest

TENANT = "fptshop"
OWNER = "sub-owner-dwf"
WF = "wf_dwf_tp_target"
WORKER = "wk_dwf_tp"
DEFINITION = {"inputs": [{"name": "ticket", "type": "object", "required": True}],
              "steps": [{"id": "s1", "type": "noop"}]}
TRIGGER = {"kind": "ticket", "server": "jira-confluence", "tool": "jira_search",
           "query": "project = AMS AND status = Open", "interval_s": 120}


def _issue(key: str, updated: str) -> dict:
    return {"key": key, "summary": "Đơn mẫu", "status": "Open", "priority": "High",
            "duedate": None, "updated": updated, "assignee": None, "reporter": None}


BATCH = {"issues": [_issue("AMS-102", "2026-10-24T09:05:00.000+0700"),
                    _issue("AMS-101", "2026-10-24T09:00:00.000+0700")], "total": 2}


@pytest.fixture
def store(pg_store):
    from services.runtime.migrations.trigger_cursor import apply_postgres

    with pg_store._conn() as conn:
        apply_postgres(conn)
        apply_postgres(conn)  # idempotent: a second pass is a no-op
    return pg_store


def _seed(store, *, status: str = "published", definition: dict | None = None,
          wf: str = WF, owner: str = OWNER) -> None:
    with store._conn() as conn:
        store._exec(conn, "INSERT INTO workers (worker_id, tenant_id, display_name, owner_sub)"
                          " VALUES (%s,%s,'',%s) ON CONFLICT (worker_id) DO NOTHING",
                    (WORKER, TENANT, owner))
        store._exec(conn, "INSERT INTO workflows (id, tenant_id, name, status, worker_id, "
                          "created_by, definition_json) VALUES (%s,%s,'Tiếp nhận',%s,%s,%s,"
                          "%s::jsonb)",
                    (wf, TENANT, status, WORKER, owner, json.dumps(definition or DEFINITION)))


def _fake_search(monkeypatch, outputs: list[dict], calls: list | None = None):
    from services.runtime.triggers import ticket_poll

    seq = list(outputs)

    async def fake(store, cursor, target):
        if calls is not None:
            calls.append(cursor["trigger_key"])
        out = seq.pop(0) if len(seq) > 1 else seq[0]
        return json.loads(json.dumps(out)), None

    monkeypatch.setattr(ticket_poll, "_search", fake)


def _register(store) -> str:
    from services.runtime.triggers.ticket_poll import register_ticket_trigger

    return register_ticket_trigger(store, workflow_id=WF, trigger=TRIGGER)["trigger_key"]


def _poll(store, key: str, tmp_path) -> dict:
    from services.runtime.triggers.ticket_poll import poll_once

    return asyncio.run(poll_once(store, tenant_id=TENANT, key=key, workspace=str(tmp_path)))


def _runs(store) -> list[dict]:
    with store._conn() as conn:
        return [dict(r) for r in store._fetchall(
            conn, "SELECT run_id, inputs_json, initiator FROM runs WHERE workflow_id = %s "
                  "ORDER BY started_at", (WF,))]


def _mark(store, batch: dict) -> None:
    from services.runtime.triggers.spawn import mark_dispatched

    mark_dispatched(store, [i["spawn_key"] for i in batch["items"]])


def test_two_polls_of_the_same_batch_start_one_run_per_ticket(store, monkeypatch, tmp_path):
    _seed(store)
    key = _register(store)
    _fake_search(monkeypatch, [BATCH])
    first = _poll(store, key, tmp_path)
    assert [i["inputs"]["ticket"]["key"] for i in first["items"]] == ["AMS-101", "AMS-102"]
    _mark(store, first)                       # the workflow dispatched them
    second = _poll(store, key, tmp_path)      # the same tickets come back
    assert second["items"] == []
    runs = _runs(store)
    assert len(runs) == 2
    inputs = runs[0]["inputs_json"]
    assert inputs["chain"] == TENANT and inputs["_on_behalf_of"] == OWNER
    assert runs[0]["initiator"] == "ticket_poll"


def test_restart_between_mint_and_dispatch_redispatches_the_same_runs(store, monkeypatch,
                                                                      tmp_path):
    """Worker dies after the poll minted runs but before the child start: the next
    poll hands back the SAME run ids (no loss) and mints nothing new (no dup)."""
    _seed(store)
    key = _register(store)
    _fake_search(monkeypatch, [BATCH])
    first = _poll(store, key, tmp_path)       # no _mark: crash before dispatch
    second = _poll(store, key, tmp_path)
    assert sorted(i["run_id"] for i in second["items"]) == sorted(
        i["run_id"] for i in first["items"])
    assert len(_runs(store)) == 2


def test_restart_mid_batch_loses_nothing_and_keeps_watermark(store, monkeypatch, tmp_path):
    from services.runtime.triggers import ticket_poll

    _seed(store)
    key = _register(store)
    _fake_search(monkeypatch, [BATCH])
    real = ticket_poll.mint_spawned_run
    count = {"n": 0}

    def crash_after_first(*a, **kw):
        count["n"] += 1
        if count["n"] == 2:
            raise RuntimeError("worker killed")
        return real(*a, **kw)

    monkeypatch.setattr(ticket_poll, "mint_spawned_run", crash_after_first)
    with pytest.raises(RuntimeError):
        _poll(store, key, tmp_path)
    with store._conn() as conn:
        wm = store._fetchone(conn, "SELECT watermark FROM trigger_cursor WHERE trigger_key=%s",
                             (key,))["watermark"]
    assert wm is None, "watermark must not move before the whole batch is ledgered"
    first_run = _runs(store)[0]["run_id"]
    monkeypatch.setattr(ticket_poll, "mint_spawned_run", real)
    batch = _poll(store, key, tmp_path)
    assert first_run in [i["run_id"] for i in batch["items"]]
    assert len(batch["items"]) == 2 and len(_runs(store)) == 2
    assert batch["watermark"] == "2026-10-24T09:05:00.000+0700"


def _full_page_search(monkeypatch, *, ordered: bool):
    """A tool that returns at most 2 tickets per call (``top_k`` maximum 2)."""
    from services.runtime.triggers import ticket_poll

    async def fake(store, cursor, target):
        cursor["_page_limit"], cursor["_ordered"] = 2, ordered
        return json.loads(json.dumps(BATCH)), None

    monkeypatch.setattr(ticket_poll, "_search", fake)


def test_a_full_page_in_an_unknown_order_holds_the_watermark(store, monkeypatch, tmp_path):
    """Senior review 2026-10-25 (R-6c): an ``updated_since`` tool returning its NEWEST
    ``top_k`` tickets moved the watermark past the ones it did not return — lost for good.
    A full page in an unknown order now holds the watermark (re-reads hit the ledger)."""
    _seed(store)
    key = _register(store)
    _full_page_search(monkeypatch, ordered=False)
    batch = _poll(store, key, tmp_path)
    assert len(batch["items"]) == 2 and batch["watermark"] is None


def test_a_full_page_ordered_oldest_first_still_advances(store, monkeypatch, tmp_path):
    _seed(store)
    key = _register(store)
    _full_page_search(monkeypatch, ordered=True)
    assert _poll(store, key, tmp_path)["watermark"] == "2026-10-24T09:05:00.000+0700"


def test_a_tenantless_target_is_never_runnable():
    """Senior review 2026-10-25: a NULL-tenant workflow loaded as '' passed '' == ''."""
    from types import SimpleNamespace

    from services.runtime.triggers.targets import SpawnRefused, assert_target_runnable

    target = SimpleNamespace(id="wf_x", tenant_id="", status="published", row={})
    with pytest.raises(SpawnRefused) as exc:
        assert_target_runnable(None, target, tenant_id="", subject_sub=OWNER)
    assert exc.value.code == "TargetForbidden"


def test_orphan_run_from_the_crash_window_is_adopted(store, tmp_path):
    """A run row committed under the key but whose ledger write was lost is reused."""
    from services.runtime.triggers.spawn import mint_spawned_run, spawn_key

    _seed(store)
    k = spawn_key("ticket", TENANT, "t", "AMS-9", "v1")
    orphan = store.create_run(workflow_id=WF, workflow_version="",
                              inputs={"chain": TENANT, "_spawn_key": k}, workspace=str(tmp_path),
                              initiator="ticket_poll")
    got = mint_spawned_run(store, key=k, tenant_id=TENANT, origin="ticket", source_ref="t",
                           item_key="AMS-9", item_version="v1", workflow_id=WF,
                           inputs={"chain": TENANT}, initiator="ticket_poll",
                           workspace=str(tmp_path))
    assert got.run_id == orphan and not got.created
    assert len(_runs(store)) == 1


def test_an_updated_ticket_is_a_new_run(store, monkeypatch, tmp_path):
    _seed(store)
    key = _register(store)
    later = {"issues": [_issue("AMS-101", "2026-10-24T10:00:00.000+0700")], "total": 1}
    _fake_search(monkeypatch, [BATCH, later])
    _mark(store, _poll(store, key, tmp_path))
    # R-8 (#1845): a newer version is only a new run once the open one is terminal.
    with store._conn() as conn:
        conn.execute("UPDATE runs SET status = 'succeeded' WHERE workflow_id = %s", (WF,))
    again = _poll(store, key, tmp_path)
    assert [i["inputs"]["ticket"]["updated"] for i in again["items"]] == [
        "2026-10-24T10:00:00.000+0700"]
    assert len(_runs(store)) == 3


def test_unpublished_target_is_not_polled(store, monkeypatch, tmp_path):
    _seed(store, status="tested")
    key = _register(store)
    calls: list = []
    _fake_search(monkeypatch, [BATCH], calls)
    out = _poll(store, key, tmp_path)
    assert out["skipped"] == "not_published" and calls == [] and _runs(store) == []


def test_target_without_a_ticket_input_fails_loud(store, monkeypatch, tmp_path):
    from services.runtime.triggers.targets import SpawnRefused

    _seed(store, definition={"inputs": [], "steps": [{"id": "s1", "type": "noop"}]})
    key = _register(store)
    _fake_search(monkeypatch, [BATCH])
    with pytest.raises(SpawnRefused) as exc:
        _poll(store, key, tmp_path)
    assert exc.value.code == "HandoffInputInvalid" and _runs(store) == []


def test_readiness_refusal_stops_the_poll(store, monkeypatch, tmp_path):
    from services.runtime.tools import mcp_credential_gate as gate
    from services.runtime.triggers.targets import SpawnRefused

    _seed(store)
    key = _register(store)
    calls: list = []
    _fake_search(monkeypatch, [BATCH], calls)

    def not_ready(*_a, **_k):
        raise gate.CredentialNotReady([{"message": "Kỹ năng 'Tra ticket' chưa có kết nối"}])

    monkeypatch.setattr(gate, "assert_run_ready", not_ready)
    with pytest.raises(SpawnRefused) as exc:
        _poll(store, key, tmp_path)
    assert exc.value.code == "CredentialNotReady" and calls == []


def test_search_calls_the_hub_as_the_owner_with_the_usage_binding(store, monkeypatch):
    from services.runtime.tools import mcp_client_hub, mcp_policy
    from services.runtime.triggers import ticket_poll
    from services.runtime.triggers.targets import SpawnRefused, load_target

    step = {"id": "read_ticket", "type": "activity", "activity": "mcp_call",
            "inputs": {"step_id": "read_ticket", "server": "jira-confluence",
                       "tool": "jira_get_issue", "arguments": {}}}
    _seed(store, definition={**DEFINITION, "steps": [step], "triggers": [TRIGGER]})
    key = _register(store)
    fixture = json.loads(open("tools/mcp_mock/fixtures/jira-confluence.json").read())
    tool = next(t for t in fixture["tools"] if t["name"] == "jira_search")

    class Policy:
        is_write = False
        input_schema = tool["input_schema"]

    seen: dict = {}

    class Outcome:
        output = tool["fixtures"]["default"]
        identity = None

    async def fake_call(conn, **kw):
        seen.update(kw)
        return Outcome()

    monkeypatch.setattr(mcp_policy, "resolve_tool_policy", lambda conn, **kw: Policy())
    monkeypatch.setattr(mcp_client_hub, "call_tool", fake_call)
    cursor = ticket_poll._cursor(store, TENANT, key)
    out, _ = asyncio.run(ticket_poll._search(store, cursor, load_target(store, WF)))
    assert out["issues"][0]["key"] == "AMS-101"
    # the trigger's OWN usage (stage-0c-wire), never the step's binding
    assert seen["workflow_id"] == WF and seen["usage_id"] == "trigger:ticket0"
    assert seen["principal_sub"] == OWNER and seen["worker_id"] == WORKER
    assert seen["compiled_effects"] == "read"
    assert 'AND updated >= "' in seen["arguments"]["jql"] and seen["arguments"]["top_k"] == 100
    Policy.is_write = True
    with pytest.raises(SpawnRefused):
        asyncio.run(ticket_poll._search(store, cursor, load_target(store, WF)))


def test_poll_arguments_follow_the_tool_schema():
    from services.runtime.triggers.targets import SpawnRefused
    from services.runtime.triggers.ticket_query import build_poll_arguments

    since = datetime(2026, 10, 24, 9, 7, 31, tzinfo=timezone.utc)
    jira = {"properties": {"jql": {}, "query": {}, "top_k": {"maximum": 100}}}
    args = build_poll_arguments(jira, query="project = AMS ORDER BY created DESC", since=since)
    assert args == {"jql": '(project = AMS) AND updated >= "2026-10-24 09:07" '
                           "ORDER BY updated ASC", "top_k": 100}
    ssc = {"required": ["category", "updated_since"],
           "properties": {"category": {}, "status": {}, "updated_since": {}}}
    assert build_poll_arguments(ssc, query="bhxh", since=since) == {
        "category": "bhxh", "updated_since": since.isoformat()}
    with pytest.raises(SpawnRefused):  # no query arg, no watermark → cannot poll
        build_poll_arguments({"properties": {"a": {}, "b": {}}}, query="x", since=since)


def test_items_come_from_the_only_ticket_list():
    from services.runtime.triggers.targets import SpawnRefused
    from services.runtime.triggers.ticket_query import extract_items, next_watermark

    items = extract_items({"tickets": [{"id": "T2", "created_at": "2026-10-02T00:00:00Z"},
                                       {"id": "T1", "created_at": "2026-10-01T00:00:00Z"}]})
    assert [i.key for i in items] == ["T1", "T2"]
    assert next_watermark("2026-10-03T00:00:00Z", items) == "2026-10-03T00:00:00Z"
    # TD-2049: a keyless ticket is skipped and reported, never an abort
    from services.runtime.triggers.ticket_query import split_items

    out = {"tickets": [{"summary": "no key"}, {"id": "T1", "created_at": "2026-10-01T00:00:00Z"}]}
    got, skipped = split_items(out)
    assert [i.key for i in got] == ["T1"] and [i.key for i in extract_items(out)] == ["T1"]
    assert skipped == [{"position": 0, "missing": ["key", "id"]}]
    assert "no key" not in json.dumps(skipped)  # descriptor only, never the payload
    with pytest.raises(SpawnRefused):  # schema problem, not a bad ticket
        extract_items({"a": [], "b": []})


def test_a_keyless_ticket_does_not_abort_the_poll(store, monkeypatch, tmp_path):
    """TD-2049: one ticket without key/id used to raise before minting — the trigger was
    stuck forever and the pending (minted, undispatched) rows were never returned."""
    _seed(store)
    key = _register(store)
    _fake_search(monkeypatch, [{"issues": [_issue("AMS-101", "2026-10-24T09:00:00.000+0700")]}])
    pending = _poll(store, key, tmp_path)          # mints AMS-101, not dispatched
    assert len(pending["items"]) == 1
    bad = {"summary": "không có key", "updated": "2026-10-24T11:00:00.000+0700"}
    mixed = {"issues": [bad, _issue("AMS-102", "2026-10-24T09:05:00.000+0700")]}
    _fake_search(monkeypatch, [mixed])
    out = _poll(store, key, tmp_path)              # must not raise
    keys = sorted(i["inputs"]["ticket"]["key"] for i in out["items"])
    assert keys == ["AMS-101", "AMS-102"]          # pending row kept + the good ticket minted
    assert out["watermark"] == "2026-10-24T09:05:00.000+0700"  # valid items only
    assert len(_runs(store)) == 2
    with store._conn() as conn:
        row = store._fetchall(conn, "SELECT payload_json FROM audit_events WHERE event_type = "
                                    "'trigger.ticket.polled' ORDER BY id DESC LIMIT 1")[0]
    payload = row["payload_json"]
    payload = json.loads(payload) if isinstance(payload, str) else payload
    assert payload["skipped_no_key"] == 1 and payload["seen"] == 1
    assert payload["skipped_no_key_items"] == [{"position": 0, "missing": ["key", "id"]}]


def _run_count(outcome: str) -> float:
    from services.runtime import factory_metrics as fm

    return fm.FACTORY_RUNS.labels(*fm.run_labels(worker=WORKER, workflow=WF, trigger="ticket",
                                                 outcome=outcome))._value.get()


def test_a_skipped_keyless_ticket_is_counted_in_the_factory_metric(store, monkeypatch, tmp_path):
    """Review of !395: the skip was only in the log and the audit row, so alerting on
    `agentos_factory_runs_total` could not see a source that keeps sending keyless tickets."""
    _seed(store)
    key = _register(store)
    before = _run_count("skipped_no_key")
    _fake_search(monkeypatch, [{"issues": [{"summary": "x"}, {"summary": "y"},
                                           _issue("AMS-7", "2026-10-24T09:00:00.000+0700")]}])
    _poll(store, key, tmp_path)
    assert _run_count("skipped_no_key") - before == 2


def test_a_page_where_no_ticket_has_a_key_refuses_the_poll(store, monkeypatch, tmp_path):
    """Review of !395: when the tool's answer changes shape (`key` renamed) EVERY ticket is
    keyless. Skipping them one by one would report a successful poll that starts nothing,
    forever; that is a schema problem and must stay a loud refusal."""
    from services.runtime.triggers.targets import SpawnRefused
    from services.runtime.triggers.ticket_query import split_items

    drifted = {"issues": [{"issueKey": "AMS-1", "updated": "2026-10-24T09:00:00.000+0700"},
                          {"issueKey": "AMS-2", "updated": "2026-10-24T09:01:00.000+0700"}]}
    with pytest.raises(SpawnRefused) as exc:
        split_items(drifted)
    assert exc.value.code == "TicketOutputUnsupported"
    assert split_items({"issues": []}) == ([], [])   # an empty page is not a schema problem
    _seed(store)
    key = _register(store)
    _fake_search(monkeypatch, [drifted])
    with pytest.raises(SpawnRefused):
        _poll(store, key, tmp_path)
    assert _runs(store) == []                         # nothing minted


def test_a_full_page_with_a_keyless_ticket_still_holds_the_watermark(store, monkeypatch,
                                                                     tmp_path):
    """The keyless ticket counts toward the page size: 1 valid + 1 keyless = a full page of 2."""
    from services.runtime.triggers import ticket_poll

    _seed(store)
    key = _register(store)

    async def fake(store_, cursor, target):
        cursor["_page_limit"], cursor["_ordered"] = 2, False
        return {"issues": [{"summary": "x"}, _issue("AMS-1", "2026-10-24T09:00:00.000+0700")]}, None

    monkeypatch.setattr(ticket_poll, "_search", fake)
    out = _poll(store, key, tmp_path)
    assert len(out["items"]) == 1 and out["watermark"] is None


def test_schedule_is_an_interval_poll_that_never_overlaps():
    from temporalio.client import ScheduleOverlapPolicy

    from services.runtime.triggers.ticket_schedule import (TICKET_POLL_WORKFLOW,
                                                           build_ticket_poll_schedule,
                                                           schedule_id)

    s = build_ticket_poll_schedule(tenant_id=TENANT, trigger_key="wf#ticket0", interval_s=180)
    assert s.action.workflow == TICKET_POLL_WORKFLOW
    assert list(s.action.args) == [TENANT, "wf#ticket0"]
    assert s.spec.intervals[0].every.total_seconds() == 180
    assert s.policy.overlap == ScheduleOverlapPolicy.SKIP
    assert schedule_id(TENANT, "wf#ticket0") == "tpoll:fptshop:wf#ticket0"


def test_register_rejects_out_of_range_interval(store):
    from services.runtime.triggers.ticket_poll import register_ticket_trigger

    _seed(store)
    with pytest.raises(ValueError):
        register_ticket_trigger(store, workflow_id=WF, trigger={**TRIGGER, "interval_s": 30})


def test_workflow_literals_match_registered_names():
    from services.runtime.activities.handoff import start_handoff_run
    from services.runtime.triggers import workflows as tw
    from services.runtime.triggers.spawn import mark_spawns_dispatched
    from services.runtime.triggers.ticket_poll import poll_ticket_trigger
    from services.runtime.triggers.ticket_schedule import TICKET_POLL_WORKFLOW

    def name(fn):
        return fn.__temporal_activity_definition.name

    assert name(poll_ticket_trigger) == tw.POLL_ACTIVITY
    assert name(mark_spawns_dispatched) == tw.MARK_ACTIVITY
    assert name(start_handoff_run) == tw.HANDOFF_ACTIVITY
    assert tw.TicketPollWorkflow.__temporal_workflow_definition.name == TICKET_POLL_WORKFLOW


def test_summary_prefix_matcher_is_lenient_but_anchored():
    from services.runtime.triggers.ticket_query import summary_prefix_matcher

    assert summary_prefix_matcher(()) is None
    wanted = summary_prefix_matcher(("AI TEST", "test ai"))
    for summary in ("[AI TEST] Hỗ trợ phân quyền", "[ai-test]x", "AITEST: lỗi", "(Ai_Test) a",
                    "  [TEST AI] b", "Test.AI c", "[AI TEST]"):
        assert wanted({"summary": summary}), summary
    for summary in ("Hỗ trợ [AI TEST]", "AI TESTER thử", "AI", "", None):
        assert not wanted({"summary": summary}), summary
    assert not wanted({})


def test_summary_prefix_filter_starts_runs_only_for_test_tickets(store, monkeypatch, tmp_path):
    from services.runtime.triggers.ticket_poll import _cursor

    monkeypatch.setenv("AGENTOS_TICKET_POLL_SUMMARY_PREFIXES", "AI TEST, TEST AI")
    _seed(store)
    key = _register(store)
    batch = {"issues": [{**_issue("AMS-101", "2026-10-24T09:00:00.000+0700"),
                         "summary": "[ai-test] Phân quyền"},
                        _issue("AMS-102", "2026-10-24T09:05:00.000+0700")], "total": 2}
    _fake_search(monkeypatch, [batch])
    out = _poll(store, key, tmp_path)
    assert [i["inputs"]["ticket"]["key"] for i in out["items"]] == ["AMS-101"]
    assert len(_runs(store)) == 1
    # the skipped ticket still moves the watermark (not re-read every poll)
    assert _cursor(store, TENANT, key)["watermark"] == "2026-10-24T09:05:00.000+0700"
