"""#2947 — the ticket poll holds a ticket behind a chain a PERSON started (chat / Portal), reads
it AGAIN once the chain ended, and never holds the watermark.

PG-only (run via ``scripts/test-eks.sh``); reuses the ticket-poll suite's seed helpers. The Jira
side is a STATEFUL fake that honours the watermark and ``top_k`` (a held watermark would starve
the page — the failure this design avoids), not a fixed answer.
"""
from __future__ import annotations

import asyncio
import json
from datetime import timedelta

import pytest

from services.runtime.triggers import ticket_hold, ticket_poll
from services.runtime.triggers.ticket_query import parse_ts
from services.tests.test_dwf_trigger_ticket_poll import (  # noqa: F401 - fixture reuse
    TENANT, WF, _issue, _mark, _poll, _register, _runs, _seed, store)

V1, V2, V3, V4, V5 = (f"2026-10-24T0{h}:00:00.000+0700" for h in (9, 10, 11, 12, 13))
PERSON = "ngannn10"


class Jira:
    """Tickets by key → (version, matches the trigger query). ``search`` answers like the real
    tool: ``updated >= watermark`` oldest first, cut at ``top_k``; by keys it ignores the mark."""

    def __init__(self, top_k: int = 50) -> None:
        self.tickets: dict[str, tuple[str, bool]] = {}
        self.top_k = top_k

    def put(self, key: str, version: str, matches: bool = True) -> None:
        self.tickets[key] = (version, matches)

    async def search(self, store, cursor, target, keys=None):
        cursor["_recheck"] = True
        rows = [(k, v) for k, (v, ok) in self.tickets.items() if ok]
        cursor["_page_limit"], cursor["_ordered"] = self.top_k, True
        if keys:
            rows = [(k, v) for k, v in rows if k in keys]
        else:
            mark = parse_ts(cursor.get("watermark"))
            rows = [(k, v) for k, v in rows if mark is None or parse_ts(v) >= mark]
        rows = sorted(rows, key=lambda r: parse_ts(r[1]))[: self.top_k]  # the tool cuts every call
        return {"issues": [_issue(k, v) for k, v in rows]}, None


@pytest.fixture
def jira(monkeypatch):
    fake = Jira()
    monkeypatch.setattr(ticket_poll, "_search", fake.search)
    return fake


def _chain_run(store, key: str, *, status="running", initiator=PERSON, tenant=TENANT,
               parent: str | None = None, age_h: float = 0) -> str:
    """A run of the workflow for ``key`` as the chat / Portal / a hand-off starts one."""
    run_id = store.create_run(WF, "", {"chain": tenant, "ticket": {"key": key},
                                            "_trigger": {"kind": "chat"}}, "/tmp", initiator)
    with store._conn() as conn:
        store._exec(conn, "UPDATE runs SET status=%s, parent_run_id=%s, started_at=%s "
                          "WHERE run_id=%s", (status, parent, store._now() - timedelta(hours=age_h),
                                              run_id))
    return run_id


def _status(store, run_id: str, status: str) -> None:
    with store._conn() as conn:
        store._exec(conn, "UPDATE runs SET status=%s WHERE run_id=%s", (status, run_id))


def _held(store, key: str) -> list[dict]:
    return [h for h in ticket_hold.held_rows(store, tenant_id=TENANT, source_ref=_key(store))
            if h["item_key"] == key]


def _key(store) -> str:
    return ticket_poll.trigger_key(WF, 0)


def _ticket_runs(store) -> list[tuple[str, str]]:
    """``(ticket key, version)`` of the runs the TRIGGER minted (the person's run is no spawn)."""
    return [(r["inputs_json"]["ticket"]["key"], r["inputs_json"]["ticket"]["updated"])
            for r in _runs(store) if r["initiator"] == ticket_poll.INITIATOR]


def _start(store, tmp_path):
    _seed(store)
    return _register(store)


@pytest.mark.parametrize("status", ["awaiting_approval", "running", "awaiting_login"])
def test_an_open_person_chain_holds_the_ticket_and_the_watermark_moves(
        store, jira, tmp_path, status):
    """Red when the hold is removed: the poll mints a second chain (the scan's own card)."""
    key = _start(store, tmp_path)
    _chain_run(store, "AMS-101", status=status)
    jira.put("AMS-101", V1)
    out = _poll(store, key, tmp_path)
    assert out["items"] == [] and _ticket_runs(store) == []
    assert out["watermark"] == V1                        # moved on: nothing starves behind it
    assert [h["item_version"] for h in _held(store, "AMS-101")] == [V1]


def test_a_chain_still_open_below_a_finished_chat_run_holds_too(store, jira, tmp_path):
    """The chat run is done, the W1-02 run it handed on is not (a ``handoff`` child)."""
    key = _start(store, tmp_path)
    root = _chain_run(store, "AMS-101", status="succeeded")
    _chain_run(store, "AMS-101", status="running", initiator="handoff", parent=root)
    jira.put("AMS-101", V1)
    assert _poll(store, key, tmp_path)["items"] == [] and _ticket_runs(store) == []


@pytest.mark.parametrize("initiator", ["ticket_poll", "handoff", "scheduler", ""])
def test_a_chain_nobody_started_never_holds(store, jira, tmp_path, initiator):
    key = _start(store, tmp_path)
    _chain_run(store, "AMS-101", status="running", initiator=initiator)
    jira.put("AMS-101", V1)
    assert len(_poll(store, key, tmp_path)["items"]) == 1
    assert _held(store, "AMS-101") == []


def test_another_tenants_chain_does_not_hold(store, jira, tmp_path):
    key = _start(store, tmp_path)
    _chain_run(store, "AMS-101", status="running", tenant="other-tenant")
    jira.put("AMS-101", V1)
    assert len(_poll(store, key, tmp_path)["items"]) == 1


def test_a_held_ticket_does_not_starve_a_page_of_two(store, jira, tmp_path):
    """``top_k = 2``: with a held watermark the page is forever [AMS-101, AMS-102]. The watermark
    moves, so AMS-103 and AMS-104 are reached — and AMS-101 is still held, never minted."""
    key = _start(store, tmp_path)
    jira.top_k = 2
    _chain_run(store, "AMS-101", status="awaiting_approval")
    for k, v in (("AMS-101", V1), ("AMS-102", V2), ("AMS-103", V3), ("AMS-104", V4)):
        jira.put(k, v)
    for _ in range(4):
        _mark(store, _poll(store, key, tmp_path))
    assert sorted(k for k, _v in _ticket_runs(store)) == ["AMS-102", "AMS-103", "AMS-104"]
    assert [h["item_version"] for h in _held(store, "AMS-101")] == [V1]


@pytest.mark.parametrize("end", ["cancelled", "failed", "succeeded"])
def test_when_the_chain_ends_unconcluded_the_ticket_is_read_again_without_a_new_update(
        store, jira, tmp_path, end):
    """The card expired / was cancelled / the run failed. Jira has NO new update of AMS-101 and
    the watermark is past it (AMS-102 moved it), so the page no longer returns it — yet the next
    poll runs it, once, from its current state. Red when the held row is not read again."""
    key = _start(store, tmp_path)
    person = _chain_run(store, "AMS-101", status="awaiting_approval")
    jira.put("AMS-101", V1)
    jira.put("AMS-102", V2)
    _mark(store, _poll(store, key, tmp_path))
    assert _ticket_runs(store) == [("AMS-102", V2)] and len(_held(store, "AMS-101")) == 1
    _status(store, person, end)
    again = _poll(store, key, tmp_path)               # page = [AMS-102] only
    assert [(i["inputs"]["ticket"]["key"], i["inputs"]["ticket"]["updated"])
            for i in again["items"]] == [("AMS-101", V1)]
    assert _held(store, "AMS-101") == []
    _mark(store, again)
    assert _poll(store, key, tmp_path)["items"] == []   # a second poll adds nothing
    assert sorted(_ticket_runs(store)) == [("AMS-101", V1), ("AMS-102", V2)]


def test_a_ticket_that_no_longer_matches_the_query_is_dropped_not_run(store, jira, tmp_path):
    key = _start(store, tmp_path)
    person = _chain_run(store, "AMS-101", status="awaiting_approval")
    jira.put("AMS-101", V1)
    jira.put("AMS-102", V2)
    _mark(store, _poll(store, key, tmp_path))
    jira.put("AMS-101", V1, matches=False)              # concluded / cancelled in Jira since
    _status(store, person, "cancelled")
    assert _poll(store, key, tmp_path)["items"] == []
    assert _ticket_runs(store) == [("AMS-102", V2)] and _held(store, "AMS-101") == []


def test_a_newer_version_replaces_the_held_one(store, jira, tmp_path):
    key = _start(store, tmp_path)
    person = _chain_run(store, "AMS-101", status="awaiting_approval")
    jira.put("AMS-101", V1)
    _poll(store, key, tmp_path)
    jira.put("AMS-101", V2)
    _poll(store, key, tmp_path)
    assert [h["item_version"] for h in _held(store, "AMS-101")] == [V2]
    _status(store, person, "cancelled")
    assert [i["inputs"]["ticket"]["updated"] for i in _poll(store, key, tmp_path)["items"]] == [V2]


def test_a_chain_that_hangs_past_the_horizon_stops_holding(store, jira, tmp_path):
    """``awaiting_login`` for 9 days (card TTL 7 d + 1 d): nobody ends it, the scan takes over."""
    from services.api.config_run_limits import get_ticket_hold_horizon_hours

    key = _start(store, tmp_path)
    _chain_run(store, "AMS-101", status="awaiting_login",
               age_h=get_ticket_hold_horizon_hours() + 24)
    jira.put("AMS-101", V1)
    assert len(_poll(store, key, tmp_path)["items"]) == 1


def test_a_pending_card_with_a_real_deadline_holds_beyond_the_horizon(store, jira, tmp_path):
    """The card's own ``expires_at`` decides while it is still ahead; the horizon is the cap only
    for a chain with no readable deadline."""
    from services.api.config_run_limits import get_ticket_hold_horizon_hours

    key = _start(store, tmp_path)
    person = _chain_run(store, "AMS-101", status="awaiting_approval",
                        age_h=get_ticket_hold_horizon_hours() + 24)
    appr = store.create_approval(person, "s06m_chat_confirm_monitor", "ams.approver", {})
    with store._conn() as conn:
        store._exec(conn, "UPDATE approvals SET expires_at=%s WHERE approval_id=%s",
                    (store._now() + timedelta(days=1), appr))
    jira.put("AMS-101", V1)
    assert _poll(store, key, tmp_path)["items"] == [] and _ticket_runs(store) == []


def _audit(store) -> dict:
    with store._conn() as conn:
        row = store._fetchall(
            conn, "SELECT payload_json FROM audit_events WHERE event_type = "
                  "'trigger.ticket.polled' ORDER BY id DESC LIMIT 1")[0]["payload_json"]
    return json.loads(row) if isinstance(row, str) else row


def _break_key_reads(monkeypatch, fake, bad=None):
    """The tool refuses a read by key (Jira rejects ``key in (X)`` for a deleted ticket): every
    batch containing ``bad`` (all keys when None) raises."""
    from services.runtime.tools.mcp_client_hub import McpCallError

    async def search(store_, cursor, target, keys=None):
        if keys and (bad is None or bad in keys):
            raise McpCallError("The issue key does not exist", reason="http")
        return await fake.search(store_, cursor, target, keys)

    monkeypatch.setattr(ticket_poll, "_search", search)


def test_a_failing_read_again_does_not_stop_the_poll_and_keeps_the_hold(
        store, jira, monkeypatch, tmp_path):
    """The re-read of a held ticket fails: new tickets are still minted, the watermark moves, the
    held row stays and the audit says so. Red when the re-read is not guarded."""
    key = _start(store, tmp_path)
    person = _chain_run(store, "AMS-101", status="awaiting_approval")
    jira.put("AMS-101", V1)
    jira.put("AMS-102", V2)
    _mark(store, _poll(store, key, tmp_path))
    _status(store, person, "cancelled")
    _break_key_reads(monkeypatch, jira)
    jira.put("AMS-103", V3)
    out = _poll(store, key, tmp_path)
    assert [i["inputs"]["ticket"]["key"] for i in out["items"]] == ["AMS-103"]
    assert _audit(store)["read_again_failed"] == ["AMS-101"]
    assert len(_held(store, "AMS-101")) == 1


def test_one_bad_key_does_not_block_the_other_held_tickets(store, jira, monkeypatch, tmp_path):
    key = _start(store, tmp_path)
    p1 = _chain_run(store, "AMS-101", status="awaiting_approval")
    p2 = _chain_run(store, "AMS-102", status="awaiting_approval")
    jira.put("AMS-101", V1)
    jira.put("AMS-102", V2)
    jira.put("AMS-103", V3)
    _mark(store, _poll(store, key, tmp_path))
    _status(store, p1, "cancelled")
    _status(store, p2, "cancelled")
    _break_key_reads(monkeypatch, jira, bad="AMS-101")
    out = _poll(store, key, tmp_path)
    assert sorted(i["inputs"]["ticket"]["key"] for i in out["items"]) == ["AMS-102"]
    assert _audit(store)["read_again_failed"] == ["AMS-101"]


def test_a_key_unreadable_past_the_horizon_is_dropped(store, jira, monkeypatch, tmp_path):
    from services.api.config_run_limits import get_ticket_hold_horizon_hours

    key = _start(store, tmp_path)
    person = _chain_run(store, "AMS-101", status="awaiting_approval")
    jira.put("AMS-101", V1)
    jira.put("AMS-102", V2)
    _mark(store, _poll(store, key, tmp_path))
    _status(store, person, "cancelled")
    _break_key_reads(monkeypatch, jira)
    _poll(store, key, tmp_path)                       # the first failure only stamps the row
    assert _audit(store)["held_dropped_unreadable"] == [] and len(_held(store, "AMS-101")) == 1
    assert "failed_since" in json.dumps(_held(store, "AMS-101")[0]["held_item"])
    old = (store._now() - timedelta(hours=get_ticket_hold_horizon_hours() + 1)).isoformat()
    with store._conn() as conn:
        store._exec(conn, "UPDATE run_spawns SET held_item = jsonb_set(held_item, "
                          "'{failed_since}', to_jsonb(%s::text)) WHERE run_id IS NULL", (old,))
    _poll(store, key, tmp_path)
    assert _audit(store)["held_dropped_unreadable"] == ["AMS-101"] and _held(store, "AMS-101") == []


def test_a_read_again_cut_at_top_k_never_drops_the_tickets_past_the_cut(store, monkeypatch,
                                                                       tmp_path):
    """Three held tickets, ``top_k=2``: the re-read goes in batches of 2, so none reads as
    "gone"; all three run. Red with one unbatched read (the 3rd would be settled unrun)."""
    fake = Jira(top_k=2)
    monkeypatch.setattr(ticket_poll, "_search", fake.search)
    key = _start(store, tmp_path)
    persons = []
    for n, v in ((101, V1), (102, V2), (103, V3)):
        persons.append(_chain_run(store, f"AMS-{n}", status="awaiting_approval"))
        fake.put(f"AMS-{n}", v)
    fake.put("AMS-104", V4)
    for _ in range(3):
        _mark(store, _poll(store, key, tmp_path))
    for p in persons:
        _status(store, p, "cancelled")
    for _ in range(3):
        _mark(store, _poll(store, key, tmp_path))
    assert sorted(k for k, _v in _ticket_runs(store)) == ["AMS-101", "AMS-102", "AMS-103",
                                                          "AMS-104"]


def test_a_tool_that_cannot_read_by_key_never_holds(store, monkeypatch, tmp_path):
    """No ``jql`` ⇒ no way to read the ticket again ⇒ the poll mints as before (no silent loss)."""
    key = _start(store, tmp_path)
    _chain_run(store, "AMS-101", status="awaiting_approval")
    fake = Jira()
    fake.put("AMS-101", V1)

    async def search(store_, cursor, target, keys=None):
        out = await fake.search(store_, cursor, target, keys)
        cursor["_recheck"] = False
        return out

    monkeypatch.setattr(ticket_poll, "_search", search)
    assert len(_poll(store, key, tmp_path)["items"]) == 1


def test_the_key_query_is_the_triggers_own_condition_plus_the_keys():
    from services.runtime.triggers.ticket_query import build_key_arguments

    args = build_key_arguments(
        {"properties": {"jql": {}, "top_k": {"maximum": 50}}},
        query='project = AMS AND statusCategory = "To Do" ORDER BY created ASC',
        keys=["AMS-2", "AMS-1"])
    assert args == {"jql": '(project = AMS AND statusCategory = "To Do") AND key in (AMS-1, AMS-2) '
                           'ORDER BY updated ASC', "top_k": 50}
    for bad in (["AMS-1) OR (x"], [], ["1"]):
        with pytest.raises(Exception, match="mã ticket"):
            build_key_arguments({"properties": {"jql": {}}}, query="p = 1", keys=bad)
    with pytest.raises(Exception, match="jql"):
        build_key_arguments({"properties": {"query": {}}}, query="p = 1", keys=["AMS-1"])


def test_migration_adds_the_held_column_once(store):
    from services.runtime.migrations.trigger_cursor import apply_postgres

    with store._conn() as conn:
        apply_postgres(conn)
        row = store._fetchone(conn, "SELECT data_type FROM information_schema.columns "
                                    "WHERE table_name = 'run_spawns' AND column_name = 'held_item'")
    assert row["data_type"] == "jsonb"
