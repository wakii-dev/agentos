"""insights-ticket-dashboard T-18 — the facts added to ticket rows (``insights_tickets_enrich``),
offline: the Jira read and the timing read are doubled, everything else is the real module.

Red when reverted:
  * a second Jira / timing read for the second period                    → test_one_read_*
  * Jira failing (an error answer, a raise) not "unread" on every row    → test_a_failed_read_*
  * an older status shown in place of "unread"                            → test_unread_*
  * timing read for a department with no ``transitions``                  → test_no_transitions_*
  * a Monitor name holding ``|`` split wrong; "__none__" not "no Monitor" → test_monitor_value_*
  * a cell of a new metric not ``len`` of the rows it keeps                → test_select_*
  * the blocks of the summary not summing to the rows                      → test_blocks_*
  * a department / process named in this module                            → test_no_department_*
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path

import pytest

from services.runtime import insights_jira_store as jstore
from services.runtime import insights_tickets as it
from services.runtime import insights_tickets_enrich as en
from services.runtime import insights_tickets_jira as jira
from services.runtime import insights_tickets_read as rd
from services.runtime import insights_tickets_timing as tm
from services.runtime.domain_packs.schema import parse

NOW = datetime(2026, 12, 18, 3, 0, tzinfo=timezone.utc)
READ = "2026-12-18T03:00:00+00:00"
EARLIER = "2026-12-18T02:59:40+00:00"


def _dept(*, transitions=True, conclude=True):
    block = {"intake": {"workflow": "wf_in", "ticket_step": "s_read", "title_field": "summary"}}
    if conclude:
        block["conclude"] = {"workflow": "wf_done"}
    if transitions:
        block["transitions"] = {"write_skill": "w_move", "list_skill": "w_list",
                                "write_tool": "t_move", "list_tool": "t_list"}
    return it.Department("dept_x", "Phòng X", parse({
        "slug": "dept_x", "name": "Pack X", "insights": block}).insights)


def _row(key, state="auto_done", *, monitor=None, tenant="t1", reason=None) -> dict:
    return {"ticket_key": key, "tenant_id": tenant, "state": state, "monitor": monitor,
            "at": "2026-12-16T03:00:00+00:00", "reason": reason, "project": it.project_of(key)}


class Doubles:
    """The two reads, as the production seams are called (keyword arguments, same shapes)."""

    def __init__(self):
        self.jira_calls: list[dict] = []
        self.timing_calls: list[dict] = []
        self.answers: dict[tuple[str, str], jira.JiraStatus] = {}
        self.moves: dict[tuple[str, str], dict] = {}
        self.raises: Exception | None = None

    def load(self, store, tickets):
        """``insights_jira_store.load``: the stored status of the tickets that have a row."""
        self.jira_calls.append({"tickets": list(tickets)})
        if self.raises:
            raise self.raises
        return {t: self.answers[t] for t in tickets if t in self.answers}

    def timing_rows(self, store, *, tickets, write_skill, list_skill, write_tool=None,
                    list_tool=None):
        self.timing_calls.append({"tickets": list(tickets), "write": write_skill,
                                  "list": list_skill, "tools": (write_tool, list_tool)})
        return {(t["tenant_id"], t["item_key"]): self.moves[(t["tenant_id"], t["item_key"])]
                for t in tickets if (t["tenant_id"], t["item_key"]) in self.moves}


@pytest.fixture
def reads(monkeypatch):
    d = Doubles()
    monkeypatch.setattr(jstore, "load", d.load)
    monkeypatch.setattr(tm, "timing_rows", d.timing_rows)
    return d


def _status(text, at=READ, error=None):
    return jira.JiraStatus(text, at, error)


def _moved(*arrivals, total, last, wait=0.0):
    return {"moved_by_worker": True, "total_seconds": total, "last_status": last,
            "waiting_seconds": wait,
            "moves": [{"status": s, "at": NOW, "seconds": sec} for s, sec in arrivals]}


# ── enrich ───────────────────────────────────────────────────────────────────

def test_one_read_covers_both_periods_and_every_row_gets_its_facts(reads):
    reads.answers = {("t1", "AB-1"): _status("Done"), ("t1", "AB-2"): _status("Open", EARLIER),
                     ("t2", "AB-1"): _status("In Progress")}
    reads.moves = {("t1", "AB-1"): _moved(("Confirm", 60.0), ("Testing", 90.0), total=90.0,
                                          last="Testing", wait=30.0)}
    groups = {"current": [_row("AB-1"), _row("AB-2", monitor="Ca 1")],
              "previous": [_row("AB-1", tenant="t2"), _row("AB-1")]}   # (t1, AB-1) twice
    out = en.enrich(object(), _dept(), groups, NOW)
    assert len(reads.jira_calls) == len(reads.timing_calls) == 1       # ONE read, not one per period
    call = reads.jira_calls[0]
    assert call["tickets"] == [("t1", "AB-1"), ("t1", "AB-2"), ("t2", "AB-1")]   # distinct, sorted
    timed = reads.timing_calls[0]
    assert (timed["write"], timed["list"]) == ("w_move", "w_list")
    assert timed["tools"] == ("t_move", "t_list")      # the tool names reach the ledger match
    assert [(t["tenant_id"], t["item_key"]) for t in timed["tickets"]] == call["tickets"]
    assert all(t["received_at"] == datetime(2026, 12, 16, 3, 0, tzinfo=timezone.utc)
               for t in timed["tickets"])
    first, second = out["current"]
    assert (first["jira_status"], first["jira_error"], first["jira_read_at"]) == ("Done", None,
                                                                                   READ)
    assert second["jira_read_at"] == EARLIER                  # a cached answer keeps its own time
    assert first["moved_by_worker"] is True and first["total_seconds"] == 90.0
    assert (first["last_status"], first["waiting_seconds"]) == ("Testing", 30.0)
    assert first["moves"] == [{"status": "Confirm", "at": NOW.isoformat(), "seconds": 60.0},
                              {"status": "Testing", "at": NOW.isoformat(), "seconds": 90.0}]
    assert (second["moved_by_worker"], second["total_seconds"], second["moves"]) == (False, None, [])
    assert out["previous"][0]["jira_status"] == "In Progress"
    assert groups["current"][0].get("jira_status") is None    # the input rows are not touched
    assert set(en.ITEM_KEYS) <= set(first)


def test_a_failed_read_leaves_every_row_unread_and_never_raises(reads):
    reads.answers = {("t1", "AB-1"): _status(None, READ, "timeout"),
                     ("t1", "AB-2"): _status(None, READ, jira.NO_TRIGGER)}
    rows = en.enrich_rows(object(), _dept(), [_row("AB-1"), _row("AB-2"), _row("AB-3")], NOW)
    assert [(r["jira_status"], r["jira_error"]) for r in rows] == [
        (None, "timeout"), (None, jira.NO_TRIGGER), (None, en.NOT_READ)]   # AB-3: no answer at all
    reads.raises = RuntimeError("hub down")
    rows = en.enrich_rows(object(), _dept(), [_row("AB-1"), _row("AB-2")], NOW)
    assert [(r["jira_status"], r["jira_error"], r["jira_read_at"]) for r in rows] == [
        (None, en.READ_FAILED, NOW.isoformat())] * 2
    assert len(en.select(rows, "jira_status", en.UNREAD)) == 2


def test_no_transitions_means_no_timing_read(reads):
    rows = en.enrich_rows(object(), _dept(transitions=False), [_row("AB-1")], NOW)
    assert reads.timing_calls == [] and len(reads.jira_calls) == 1
    assert (rows[0]["moved_by_worker"], rows[0]["moves"], rows[0]["total_seconds"]) == (
        False, [], None)


def test_no_rows_means_no_read(reads):
    assert en.enrich(object(), _dept(), {"current": [], "previous": []}, NOW) == {
        "current": [], "previous": []}
    assert reads.jira_calls == [] and reads.timing_calls == []


# ── select / valid ───────────────────────────────────────────────────────────

def _enriched():
    return [{**_row("AB-1", "auto_done", monitor="Ca 1"), "jira_status": "Done",
             **_moved(("Confirm", 10.0), ("Testing", 20.0), total=20.0, last="Testing")},
            {**_row("AB-2", "running", monitor="Ca 1"), "jira_status": "Open", "moves": []},
            {**_row("AB-3", "unconcluded", reason="other"), "jira_status": None,
             "moved_by_worker": False, "moves": []},
            {**_row("AB-4", "unconcluded", monitor="Ca|2", reason="asking_requester"),
             "jira_status": "Open",
             **_moved(("Confirm", 5.0), total=5.0, last="Confirm")}]


def _keys(rows):
    return [r["ticket_key"] for r in rows]


def test_select_keeps_the_rows_of_each_cell():
    rows = _enriched()
    assert _keys(en.select(rows, "monitor", "Ca 1")) == ["AB-1", "AB-2"]
    assert _keys(en.select(rows, "monitor", "Ca 1|running")) == ["AB-2"]
    assert _keys(en.select(rows, "monitor", en.NO_MONITOR)) == ["AB-3"]
    assert _keys(en.select(rows, "monitor", f"{en.NO_MONITOR}|unconcluded")) == ["AB-3"]
    assert _keys(en.select(rows, "monitor", "Ca|2")) == ["AB-4"]           # the name holds a "|"
    assert _keys(en.select(rows, "monitor", "Ca|2|unconcluded")) == ["AB-4"]
    assert _keys(en.select(rows, "jira_status", "Open")) == ["AB-2", "AB-4"]
    assert _keys(en.select(rows, "jira_status", en.UNREAD)) == ["AB-3"]
    assert _keys(en.select(rows, "timing", en.TIMING_TOTAL)) == ["AB-1", "AB-4"]
    assert _keys(en.select(rows, "timing", "Confirm")) == ["AB-1", "AB-4"]
    assert _keys(en.select(rows, "timing", "Testing")) == ["AB-1"]
    assert en.select(rows, "timing", "Nowhere") == []
    assert _keys(en.select(rows, "reason", "asking_requester")) == ["AB-4"]
    assert _keys(en.select(rows, "reason", "no_handoff")) == []
    with pytest.raises(ValueError):
        en.select(rows, "project", "AB")


def test_monitor_value_splits_on_the_last_separator_only_when_it_names_a_status():
    assert en.split_monitor("Ca 1") == ("Ca 1", None)
    assert en.split_monitor("Ca 1|auto_done") == ("Ca 1", "auto_done")
    assert en.split_monitor("Ca|2") == ("Ca|2", None)
    assert en.split_monitor("Ca|2|running") == ("Ca|2", "running")
    assert en.split_monitor(en.NO_MONITOR) == (None, None)
    assert en.split_monitor(f"{en.NO_MONITOR}|needs_review") == (None, "needs_review")


@pytest.mark.parametrize("metric,value,ok", [
    ("monitor", "Ca 1", True), ("monitor", en.NO_MONITOR, True), ("monitor", "", False),
    ("monitor", "|auto_done", False), ("jira_status", "Done", True),
    ("jira_status", en.UNREAD, True), ("jira_status", "", False), ("timing", "total", True),
    ("timing", "Confirm", True), ("timing", "", False)] + [
    ("reason", r, True) for r in rd.REASONS] + [("reason", "bogus", False)])
def test_valid_values(metric, value, ok):
    assert en.valid(metric, value) is ok
    if ok:
        assert it.check_value(metric, value) == value
    else:
        with pytest.raises(it.InsightsQueryError):
            it.check_value(metric, value)


def test_missing_names_the_role_a_metric_needs():
    full, bare = _dept().config, _dept(transitions=False, conclude=False).config
    assert [en.missing(m, full) for m in en.METRICS] == [False] * 4
    assert {m: en.missing(m, bare) for m in en.METRICS} == {
        "monitor": False, "jira_status": False, "timing": True, "reason": True}
    assert all(en.missing(m, None) for m in en.METRICS) and not en.missing("status", None)


# ── the blocks ───────────────────────────────────────────────────────────────

def test_blocks_count_with_select_and_add_up():
    rows = _enriched()
    block = en.blocks(rows, _dept().config)
    assert [(m["monitor"], m["total"]) for m in block["monitors"]] == [
        ("Ca 1", 2), ("Ca|2", 1), (None, 1)]                      # biggest first, "none" last
    assert sum(m["total"] for m in block["monitors"]) == len(rows)
    for m in block["monitors"]:
        assert sum(m["groups"].values()) == m["total"] and list(m["groups"]) == list(it.STATUS_IDS)
    assert block["jira_status"] == {
        "read_at": None, "unread": 1,
        "groups": [{"status": "Open", "count": 2}, {"status": "Done", "count": 1}]}
    assert block["timing"]["total"] == {"avg_seconds": 12.5, "count": 2}
    assert {s["status"]: (s["avg_seconds"], s["count"]) for s in block["timing"]["statuses"]} == {
        "Confirm": (7.5, 2), "Testing": (20.0, 1)}
    reasons = en.reasons(rows)
    assert [r["id"] for r in reasons] == list(rd.REASONS)
    assert sum(r["count"] for r in reasons) == len(en.select(rows, "reason", "other")) + len(
        en.select(rows, "reason", "asking_requester"))


def test_blocks_without_the_roles():
    block = en.blocks(_enriched(), _dept(transitions=False, conclude=False).config)
    assert block["timing"] is None
    assert all(m["groups"] == {} for m in block["monitors"])


def test_blocks_read_at_is_the_oldest_read():
    rows = [{**_row("AB-1"), "jira_status": "Done", "jira_read_at": READ},
            {**_row("AB-2"), "jira_status": "Done", "jira_read_at": EARLIER},
            {**_row("AB-3"), "jira_status": None, "jira_read_at": None}]
    assert en.blocks(rows, _dept().config)["jira_status"]["read_at"] == EARLIER
    assert en.blocks([], _dept().config)["jira_status"] == {
        "read_at": None, "groups": [], "unread": 0}


def test_no_department_or_process_is_named_in_the_enrich_module():
    text = (Path(__file__).resolve().parents[1] / "runtime" / "insights_tickets_enrich.py"
            ).read_text("utf-8")
    assert not re.search(r"\bams\b|wf_ams|\bAMS\b|FADS|TADS|VADS|W1-0\d|Confirm|In Progress", text)
