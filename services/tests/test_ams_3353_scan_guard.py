"""#3353 (TADS-69133): the scan minted a SECOND W1-01 run while the W1-02 -> W1-01 REENTRY run
(``item_key`` ``<KEY>:continue``, origin ``handoff``) of the same ticket still waited on its card; both cards
were approved and the bot posted two identical comments (run_ed34fa1dbf05462d + run_0c96306206884a5f).

``spawn.open_spawned_run`` only read the ticket's own item_key; it now also sees a non-terminal run spawned with
item_key ``<KEY>:<suffix>`` that hangs below a run THIS source spawned for the ticket (generic, no per-workflow if).

PG-only (run via ``scripts/test-eks.sh``); reuses the ticket-poll suite's helpers.
"""
from __future__ import annotations

from datetime import timedelta

from services.runtime.triggers import spawn, ticket_hold, ticket_poll
from services.runtime.triggers.ticket_query import parse_ts
from services.tests.test_dwf_trigger_ticket_poll import (  # noqa: F401 - fixture reuse
    TENANT, WF, _fake_search, _issue, _mark, _poll, _register, _runs, _seed, store)

V1 = {"issues": [_issue("AMS-101", "2026-10-24T09:00:00.000+0700")], "total": 1}
V2 = {"issues": [_issue("AMS-101", "2026-10-24T09:10:00.000+0700")], "total": 1}


def _set(store, run_id: str, status: str) -> None:
    with store._conn() as conn:
        store._exec(conn, "UPDATE runs SET status = %s WHERE run_id = %s", (status, run_id))


def _root_of(store, ticket: str = "AMS-101") -> str:
    return [r for r in _runs(store) if r["inputs_json"]["ticket"]["key"] == ticket][0]["run_id"]


def _child(store, parent: str, status: str) -> str:
    run_id = store.create_run(WF, "", {"chain": TENANT, "ticket": {"key": "AMS-101"}}, "/tmp", "handoff")
    with store._conn() as conn:
        store._exec(conn, "UPDATE runs SET status = %s, parent_run_id = %s WHERE run_id = %s",
                    (status, parent, run_id))
    return run_id


def _reentry(store, parent: str, item_key: str = "AMS-101:continue", status: str = "awaiting_approval") -> str:
    """The run a hand-off spawns (W1-02's ``s09_continue_w1_01``): origin handoff, source_ref = the parent run."""
    got = spawn.mint_spawned_run(
        store, key=spawn.spawn_key("handoff", TENANT, parent, item_key, "v"), tenant_id=TENANT, origin="handoff",
        source_ref=parent, item_key=item_key, item_version="v", workflow_id=WF,
        inputs={"chain": TENANT, "ticket": {"key": "AMS-101"}}, initiator="handoff", workspace="/tmp",
        parent_run_id=parent)
    _set(store, got.run_id, status)
    return got.run_id


def _first_scan(store, monkeypatch, tmp_path, versions):
    _seed(store)
    key = _register(store)
    _fake_search(monkeypatch, versions)
    _mark(store, _poll(store, key, tmp_path))
    root = _root_of(store)
    _set(store, root, "degraded")  # the scan run ended; W1-02 handed the ticket back
    w102 = _child(store, root, "degraded")
    return key, root, w102


def test_a_reentry_run_waiting_on_its_card_holds_a_newer_version(store, monkeypatch, tmp_path):
    """Red when the continuation read is removed: the scan mints run #2 while the reentry run waits."""
    key, root, w102 = _first_scan(store, monkeypatch, tmp_path, [V1, V2])
    reentry = _reentry(store, w102)
    held = _poll(store, key, tmp_path)
    assert held["items"] == []
    assert len([r for r in _runs(store) if r["initiator"] == "ticket_poll"]) == 1
    _set(store, reentry, "succeeded")  # terminal => the ticket spawns again (R-8, unchanged)
    again = _poll(store, key, tmp_path)
    assert len(again["items"]) == 1


def test_open_spawned_run_names_the_continuation(store, monkeypatch, tmp_path):
    _, root, w102 = _first_scan(store, monkeypatch, tmp_path, [V1])
    reentry = _reentry(store, w102)
    src = ticket_poll.trigger_key(WF, 0)
    got = spawn.open_spawned_run(store, tenant_id=TENANT, origin="ticket", source_ref=src,
                                 item_key="AMS-101", exclude_version="x")
    assert got and got["run_id"] == reentry and got["status"] == "awaiting_approval"


def test_a_terminal_continuation_or_another_ticket_does_not_hold(store, monkeypatch, tmp_path):
    key, root, w102 = _first_scan(store, monkeypatch, tmp_path, [V1, V2])
    _reentry(store, w102, status="succeeded")
    _reentry(store, w102, item_key="AMS-1010:continue")  # another ticket's key shares the text prefix only
    src = ticket_poll.trigger_key(WF, 0)
    assert spawn.open_spawned_run(store, tenant_id=TENANT, origin="ticket", source_ref=src,
                                  item_key="AMS-101", exclude_version="x") is None
    assert len(_poll(store, key, tmp_path)["items"]) == 1


def test_a_continuation_of_a_chain_this_source_did_not_start_does_not_hold(store, monkeypatch, tmp_path):
    key, root, w102 = _first_scan(store, monkeypatch, tmp_path, [V1, V2])
    stranger = store.create_run(WF, "", {"chain": TENANT, "ticket": {"key": "AMS-101"}}, "/tmp", "handoff")
    _set(store, stranger, "degraded")
    _reentry(store, stranger)  # root of that chain was never a spawn of this source
    src = ticket_poll.trigger_key(WF, 0)
    assert spawn.open_spawned_run(store, tenant_id=TENANT, origin="ticket", source_ref=src,
                                  item_key="AMS-101", exclude_version="x") is None


class _Jira:
    """Stateful fake like the real tool: by watermark ``updated >= mark`` oldest first, by keys the mark
    is ignored (the key-restricted re-read of a held ticket)."""

    def __init__(self) -> None:
        self.t: dict[str, str] = {}

    async def search(self, store, cursor, target, keys=None):
        cursor["_recheck"], cursor["_page_limit"], cursor["_ordered"] = True, 50, True
        rows = list(self.t.items())
        if keys:
            rows = [(k, v) for k, v in rows if k in keys]
        else:
            mark = parse_ts(cursor.get("watermark"))
            rows = [(k, v) for k, v in rows if mark is None or parse_ts(v) >= mark]
        rows.sort(key=lambda r: parse_ts(r[1]))
        return {"issues": [_issue(k, v) for k, v in rows]}, None


def _minted(store):
    return [(r["inputs_json"]["ticket"]["key"], r["inputs_json"]["ticket"]["updated"])
            for r in _runs(store) if r["initiator"] == ticket_poll.INITIATOR]


def test_a_version_held_by_an_open_run_is_minted_after_the_watermark_moved_past_it(
        store, monkeypatch, tmp_path):
    """R-8 held V2 while run #1 was open; ANOTHER ticket then moved the watermark beyond V2. Red without the
    ``ticket_hold.hold`` call in the R-8 branch: the next poll never sees V2 again (lost update, no run)."""
    jira = _Jira()
    monkeypatch.setattr(ticket_poll, "_search", jira.search)
    _seed(store)
    key = _register(store)
    v1, v2, v3 = (f"2026-10-24T{h}:00:00.000+0700" for h in ("09", "10", "11"))
    jira.t["AMS-101"] = v1
    _mark(store, _poll(store, key, tmp_path))
    run1 = _root_of(store)
    _set(store, run1, "running")
    jira.t.update({"AMS-101": v2, "AMS-202": v3})  # V2 arrives, then another ticket moves the mark to v3
    out = _poll(store, key, tmp_path)
    assert [i["inputs"]["ticket"]["key"] for i in out["items"]] == ["AMS-202"]
    _mark(store, out)
    held = [h for h in ticket_hold.held_rows(store, tenant_id=TENANT, source_ref=key)
            if h["item_key"] == "AMS-101"]
    assert [h["item_version"] for h in held] == [v2]
    assert _poll(store, key, tmp_path)["items"] == []  # run #1 still open: still waits, no second run
    _set(store, run1, "succeeded")
    nxt = _poll(store, key, tmp_path)
    assert [(i["inputs"]["ticket"]["key"], i["inputs"]["ticket"]["updated"]) for i in nxt["items"]] \
        == [("AMS-101", v2)]
    assert ticket_hold.held_rows(store, tenant_id=TENANT, source_ref=key) == []  # settled on mint
    assert _minted(store).count(("AMS-101", v2)) == 1


def test_a_continuation_stuck_beyond_the_hold_horizon_stops_blocking(store, monkeypatch, tmp_path):
    """Same horizon as ``ticket_hold.open_chain_keys``: a non-terminal reentry run that never ends must not
    block the ticket for ever. Red without the cutoff in ``_OPEN_CONTINUATION_SQL``."""
    from services.api.config_run_limits import get_ticket_hold_horizon_hours

    _, root, w102 = _first_scan(store, monkeypatch, tmp_path, [V1])
    reentry = _reentry(store, w102)
    src = ticket_poll.trigger_key(WF, 0)
    args = dict(tenant_id=TENANT, origin="ticket", source_ref=src, item_key="AMS-101", exclude_version="x")
    assert spawn.open_spawned_run(store, **args)["run_id"] == reentry
    old = store._now() - timedelta(hours=get_ticket_hold_horizon_hours() + 1)
    with store._conn() as conn:
        store._exec(conn, "UPDATE runs SET started_at = %s WHERE run_id = %s", (old, reentry))
    assert spawn.open_spawned_run(store, **args) is None
