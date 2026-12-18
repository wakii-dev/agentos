"""insights-ticket-dashboard T-17 — the digital worker's time to move a ticket (``insights_tickets_timing``)
on PostgreSQL.

PG-only (run via ``scripts/test-eks.sh services/tests/test_insights_tickets_timing_pg.py``). Every
row is written straight into ``runs`` / ``run_spawns`` / ``tool_invocations`` / ``run_steps`` /
``approvals`` with explicit times, so the statements run for real. The two skills are made-up
names handed in as parameters: nothing in the module is tied to one process.

Red when reverted:
  * a start other than the ``received_at`` passed in                    → test_three_moves_*
  * a status counted at its LAST arrival, not its first                  → test_the_first_arrival_*
  * a move with no name dropped instead of ``unknown`` in the total      → test_a_move_with_no_*
  * a list read from another run, or a failed / foreign-skill write      → test_a_move_with_no_*,
                                                                           test_no_move_*
  * a ticket the digital worker did not move showing numbers                      → test_no_move_*
  * a ledger row with skill_id NULL (only tool_name) not counted         → test_calls_with_no_skill_id_*
  * waiting counting a pending / later-decided approval                  → test_waiting_*
  * a child run (``parent_run_id``) outside the tree                     → test_a_child_run_*
  * a run of ANOTHER ticket leaking in                                   → test_a_child_run_*
  * a median / a missing ticket in the average                           → test_summarize_*
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone

import pytest

from services.runtime import insights_tickets_timing as tm

T = "fptshop"
VN = timezone(timedelta(hours=7))
WRITE, LIST = "mcp_x_write_transition", "mcp_x_get_transitions"
START = datetime(2026, 12, 16, 9, 0, 0, tzinfo=VN)
LISTING = {"transitions": [{"id": "11", "to": "Confirm"}, {"id": "21", "to": "In Progress"},
                           {"id": "31", "to": "Testing"}]}


def at(seconds: float) -> datetime:
    return START + timedelta(seconds=seconds)


class Seed:
    def __init__(self, store):
        self.store = store
        self.sql("INSERT INTO workflows (id, name, status, domain) "
                 "VALUES ('wf_in', 'intake', 'published', 'ams') ON CONFLICT (id) DO NOTHING", ())

    def sql(self, sql: str, params: tuple) -> None:
        with self.store._conn() as c:
            self.store._exec(c, sql, params)

    def run(self, run_id: str, *, parent: str | None = None) -> str:
        self.sql("INSERT INTO runs (run_id, tenant_id, workflow_id, parent_run_id, status, "
                 "outputs_json, started_at, finished_at) "
                 "VALUES (%s,%s,'wf_in',%s,'succeeded','{}'::jsonb,%s,%s)",
                 (run_id, T, parent, START, START + timedelta(minutes=30)))
        return run_id

    def spawn(self, key: str, run_id: str, origin: str = "ticket") -> None:
        self.sql("INSERT INTO run_spawns (spawn_key, tenant_id, origin, source_ref, item_key, "
                 "workflow_id, run_id, claimed_at) VALUES (%s,%s,%s,'wf_in#ticket0',%s,'wf_in',"
                 "%s,%s)", (uuid.uuid4().hex, T, origin, key, run_id, START))

    def ticket(self, key: str, run_id: str) -> str:
        self.run(run_id)
        self.spawn(key, run_id)
        return run_id

    def call(self, run_id: str, step: str, skill: str | None, finished: datetime, *,
             request: dict | None = None, status: str = "succeeded",
             output: dict | None = None, tool: str = "t") -> None:
        """One ledger row of a skill (+ the ``run_steps`` row holding ``output``, if any).
        ``skill=None`` = a row with no ``skill_id`` (only its ``tool``), as a workflow step writes."""
        self.sql("INSERT INTO tool_invocations (idempotency_key, tenant_id, run_id, step_id, "
                 "server_key, tool_name, status, skill_id, request_redacted, started_at, "
                 "finished_at) VALUES (%s,%s,%s,%s,'jira',%s,%s,%s,%s::jsonb,%s,%s)",
                 (f"k-{uuid.uuid4().hex}", T, run_id, step, tool, status, skill,
                  json.dumps(request or {}), finished - timedelta(seconds=1), finished))
        if output is not None:
            self.sql("INSERT INTO run_steps (run_id, tenant_id, step_id, step_type, status, "
                     "outputs_json) VALUES (%s,%s,%s,'activity','succeeded',%s::jsonb)",
                     (run_id, T, step, json.dumps(output)))

    def listing(self, run_id: str, finished: datetime, output: dict | None = None,
                step: str = "s_list") -> None:
        self.call(run_id, step, LIST, finished, output=LISTING if output is None else output)

    def move(self, run_id: str, step: str, transition: str | None, finished: datetime,
             **kw) -> None:
        self.call(run_id, step, WRITE, finished,
                  request={} if transition is None else {"transition_id": transition}, **kw)

    def approval(self, aid: str, run_id: str, status: str, created: datetime,
                 decided: datetime | None) -> None:
        self.sql("INSERT INTO approvals (approval_id, run_id, step_id, status, payload_json, "
                 "decided_at, created_at) VALUES (%s,%s,'s_ok',%s,'{}'::jsonb,%s,%s)",
                 (aid, run_id, status, decided, created))


def rows(store, *keys: str) -> dict:
    out = tm.timing_rows(store, tickets=[{"tenant_id": T, "item_key": k, "received_at": START}
                                         for k in keys], write_skill=WRITE, list_skill=LIST)
    return {k: out[(T, k)] for k in keys}


def seen(row: dict) -> list[tuple[str, float]]:
    return [(m["status"], m["seconds"]) for m in row["moves"]]


def test_three_moves_have_three_marks_and_a_total(pg_store):
    s = Seed(pg_store)
    s.ticket("AD-1", "r1")
    s.listing("r1", at(5))
    s.move("r1", "s_m1", "11", at(10))
    s.move("r1", "s_m2", "21", at(20))
    s.move("r1", "s_m3", "31", at(60))
    row = rows(pg_store, "AD-1")["AD-1"]
    assert row["moved_by_worker"] is True
    assert seen(row) == [("Confirm", 10), ("In Progress", 20), ("Testing", 60)]
    assert row["total_seconds"] == 60 and row["last_status"] == "Testing"
    assert row["waiting_seconds"] == 0


def test_the_list_may_keep_its_elements_under_output_with_an_object_target(pg_store):
    s = Seed(pg_store)
    s.ticket("AD-2", "r2")
    s.listing("r2", at(5), output={"output": {"transitions": [
        {"id": 21, "name": "Start", "to": {"id": "3", "name": "In Progress"}}]}})
    s.move("r2", "s_m1", "21", at(7))
    assert seen(rows(pg_store, "AD-2")["AD-2"]) == [("In Progress", 7)]


def test_the_first_arrival_at_a_status_is_the_one_kept(pg_store):
    s = Seed(pg_store)
    s.ticket("AD-3", "r3")
    s.listing("r3", at(1))
    s.move("r3", "s_m1", "11", at(10))
    s.move("r3", "s_m2", "21", at(20))
    s.move("r3", "s_m3", "11", at(50))             # back to Confirm: not a new mark
    row = rows(pg_store, "AD-3")["AD-3"]
    assert seen(row) == [("Confirm", 10), ("In Progress", 20)]
    assert row["total_seconds"] == 50 and row["last_status"] == "Confirm"


def test_a_move_with_no_name_is_unknown_but_counts_in_the_total(pg_store):
    s = Seed(pg_store)
    s.ticket("AD-4", "r4")
    s.listing("r4", at(1))
    s.move("r4", "s_m1", "21", at(10))
    s.move("r4", "s_m2", "99", at(30))             # an id the list does not name
    s.move("r4", "s_m3", None, at(40))             # no transition id in the request at all
    row = rows(pg_store, "AD-4")["AD-4"]
    assert seen(row) == [("In Progress", 10), (tm.UNKNOWN, 30)]
    assert row["total_seconds"] == 40 and row["last_status"] == tm.UNKNOWN
    # a list written by ANOTHER run of the ticket does not name this run's move
    s.ticket("AD-5", "r5")
    s.run("r5b", parent="r5")
    s.listing("r5b", at(1))
    s.move("r5", "s_m1", "21", at(10))
    assert seen(rows(pg_store, "AD-5")["AD-5"]) == [(tm.UNKNOWN, 10)]


def test_no_move_by_the_worker_leaves_the_numbers_empty(pg_store):
    s = Seed(pg_store)
    s.ticket("AD-6", "r6")
    s.listing("r6", at(1))
    s.move("r6", "s_m1", "11", at(10), status="failed")          # did not happen
    s.call("r6", "s_o", "mcp_x_other_write", at(12), request={"transition_id": "21"})
    row = rows(pg_store, "AD-6")["AD-6"]
    assert row == {"moved_by_worker": False, "moves": [], "total_seconds": None,
                   "last_status": None, "waiting_seconds": None}
    s.spawn("AD-7", s.run("r7"))                                   # a ticket with no ledger row
    assert rows(pg_store, "AD-7")["AD-7"]["moved_by_worker"] is False
    assert tm.timing_rows(pg_store, tickets=[], write_skill=WRITE, list_skill=LIST) == {}


def test_waiting_counts_only_approvals_decided_before_the_last_move(pg_store):
    s = Seed(pg_store)
    s.ticket("AD-8", "r8")
    s.listing("r8", at(1))
    s.move("r8", "s_m1", "11", at(10))
    s.move("r8", "s_m2", "31", at(600))
    s.approval("a1", "r8", "approved", at(20), at(80))             # 60 s
    s.approval("a2", "r8", "rejected", at(100), at(250))           # 150 s
    s.approval("a3", "r8", "approved", at(500), at(700))           # decided after the last move
    s.approval("a4", "r8", "pending", at(300), None)               # still waiting
    row = rows(pg_store, "AD-8")["AD-8"]
    assert row["waiting_seconds"] == 210 and row["total_seconds"] == 600


def test_a_child_run_is_in_the_tree_and_another_ticket_is_not(pg_store):
    s = Seed(pg_store)
    s.ticket("AD-9", "r9")
    s.run("c9", parent="r9")
    s.run("g9", parent="c9")                                       # a grandchild
    s.run("h9")
    s.spawn("AD-9", "h9", origin="handoff")                        # a run handed over to it
    s.listing("c9", at(1))
    s.listing("g9", at(1))
    s.listing("h9", at(1))
    s.move("c9", "s_m1", "11", at(30))
    s.move("g9", "s_m1", "21", at(90))
    s.move("h9", "s_m1", "31", at(120))
    s.approval("a9", "g9", "approved", at(40), at(70))             # an approval of a child run
    s.ticket("AD-10", "r10")                                       # another ticket, own move
    s.listing("r10", at(1))
    s.move("r10", "s_m1", "11", at(500))
    row = rows(pg_store, "AD-9", "AD-10")
    assert seen(row["AD-9"]) == [("Confirm", 30), ("In Progress", 90), ("Testing", 120)]
    assert row["AD-9"]["waiting_seconds"] == 30
    assert seen(row["AD-10"]) == [("Confirm", 500)] and row["AD-10"]["waiting_seconds"] == 0


def test_the_start_is_the_received_at_passed_in(pg_store):
    s = Seed(pg_store)
    s.ticket("AD-11", "r11")
    s.listing("r11", at(1))
    s.move("r11", "s_m1", "11", at(100))
    out = tm.timing_rows(pg_store, tickets=[
        {"tenant_id": T, "item_key": "AD-11", "received_at": at(40)}],
        write_skill=WRITE, list_skill=LIST)
    assert out[(T, "AD-11")]["total_seconds"] == 60


WRITE_TOOL, LIST_TOOL = "jira_transition", "jira_get_transitions"


def test_calls_with_no_skill_id_are_found_by_their_tool_name(pg_store):
    """The ledger of a transition made by a workflow step has ``skill_id`` NULL and only the
    ``tool_name`` (measured on dev EKS): matching on the skill id alone read "never moved"."""
    s = Seed(pg_store)
    s.ticket("AD-12", "r12")
    s.call("r12", "s_list", None, at(5), tool=LIST_TOOL, output=LISTING)
    s.call("r12", "s_m1", None, at(10), tool=WRITE_TOOL, request={"transition_id": "11"})
    s.call("r12", "s_m2", None, at(40), tool=WRITE_TOOL, request={"transition_id": "31"})
    s.call("r12", "s_m3", None, at(50), tool="jira_other", request={"transition_id": "21"})
    s.call("r12", "s_m4", "mcp_x_other_write", at(55), tool=WRITE_TOOL,       # another skill's row
           request={"transition_id": "21"})
    s.call("r12", "s_m5", None, at(60), tool=WRITE_TOOL, status="failed",
           request={"transition_id": "21"})
    args = dict(tickets=[{"tenant_id": T, "item_key": "AD-12", "received_at": START}],
                write_skill=WRITE, list_skill=LIST)
    row = tm.timing_rows(pg_store, write_tool=WRITE_TOOL, list_tool=LIST_TOOL, **args)[(T, "AD-12")]
    assert row["moved_by_worker"] is True
    assert seen(row) == [("Confirm", 10), ("Testing", 40)]
    assert row["total_seconds"] == 40 and row["last_status"] == "Testing"
    # the tools are optional: left out, a row with no skill id is not matched (as before)
    assert tm.timing_rows(pg_store, **args)[(T, "AD-12")]["moved_by_worker"] is False


@pytest.mark.parametrize("output, expected", [
    ({"transitions": [{"id": "1", "to": "A"}, {"id": 2, "to": {"name": "B"}}]},
     {"1": "A", "2": "B"}),
    ([{"output": {"x": [{"id": "3", "to": "C"}]}}], {"3": "C"}),
    ('{"transitions": [{"id": "4", "to": "D"}]}', {"4": "D"}),
    ({"transitions": [{"id": "5", "to": {}}, {"id": "6"}, {"to": "E"}]}, {}),
    ("not json", {}), (None, {})])
def test_transition_targets(output, expected):
    assert tm.transition_targets(output) == expected


def test_summarize_is_a_mean_over_the_tickets_that_have_the_number():
    def row(*moves):
        return {"moves": [{"status": s, "seconds": n} for s, n in moves],
                "total_seconds": moves[-1][1] if moves else None}
    timings = {(T, "A"): row(("Confirm", 10), ("Testing", 100)),
               (T, "B"): row(("Confirm", 30), ("In Progress", 40), ("Testing", 400)),
               (T, "C"): row(("Confirm", 50)),
               (T, "D"): row()}                                   # not moved: left out
    out = tm.summarize(timings)
    assert out["total"] == {"avg_seconds": (100 + 400 + 50) / 3, "count": 3}
    assert out["statuses"] == [
        {"status": "Confirm", "avg_seconds": 30, "count": 3},
        {"status": "In Progress", "avg_seconds": 40, "count": 1},
        {"status": "Testing", "avg_seconds": 250, "count": 2}]
    assert tm.summarize(list(timings.values())) == out
    assert tm.summarize({}) == {"total": {"avg_seconds": None, "count": 0}, "statuses": []}
