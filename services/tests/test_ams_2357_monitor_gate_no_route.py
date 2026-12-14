"""#2357 (spec ams-w1-monitor-gate-no-route R-1..R-3): W1-01's Monitor gate runs for EVERY ticket
of an AMS project, also one that cannot be classified (``s07b_route`` gives no ``workflow_id``).

Root: ``ams_ticket_fields_plan`` 1.1.0 (#2332) derived ``applies = 1 if cell_text(route) != ''``
and every Monitor column + the guards of ``s07e_fields_handoff`` / ``s07c_action`` read
``applies`` ⇒ an unclassified ticket got no Monitor and nobody held it. The skill did two jobs
behind one gate: choose the Monitor (ticket + ``ams_monitors`` + ``ams_open_statuses`` only) and
choose PL / Epic (needs the use case).

Fix (one place, library ``ams_ticket_fields_plan`` 1.2.0, W1-01 1.52.0): ``applies`` = the ticket
has a ``project_key``; PL / Epic / ``monitor_only`` / assignee still follow the use-case rows
(none without a route ⇒ blank), ``fields_note`` only with a route; ``s07c_action`` keeps skipping
and its «Chưa nhận diện được quy trình…» reason is the FIRST degrade case.

Red when reverted: (a) and (b) (``s07d_fields`` back to 1.1.0 ⇒ ``applies`` 0 ⇒ ``s07e`` skipped)
and the order check in (a) (reason order). (c), (d), (e) pin what must NOT change: a ticket whose
Monitor is in the AMS team, a ticket with no project, every routed use case. Offline, no DB.
"""
from __future__ import annotations

import pytest

from services.tests.test_ams_2332_monitor_gate_by_route import (
    ASK_BACK,
    LIB,
    SKILL,
    W1,
    _fields,
    _guard,
    _load,
    _routes,
    _steps,
    _tables,
    _vars,
    _wf,
)

NO_ROUTE_REASON = "Chưa nhận diện được quy trình"
OUTSIDE = "monitor.ngoai.doi.mock"   # a username no row of ams_monitors carries (asserted below)
OPEN = "0. OPEN"                      # a row of ams_open_statuses (asserted below)
CLOSED = "9. Closed (mock)"           # not a row of ams_open_statuses (asserted below)


def _first_reason(vars_: dict) -> str:
    from services.runtime.specs.guard import eval_guard_tristate

    cases = _steps()["s07c_action"]["degrade_when_skipped"]["cases"]
    return next(c["reason"] for c in cases if eval_guard_tristate(c["when"], vars_) is True)


def test_the_fixture_values_are_what_the_tests_say_they_are():
    t = _tables()
    assert OUTSIDE not in {r["username"] for r in t["ams_monitors"]}
    assert OPEN in {r["status"] for r in t["ams_open_statuses"]}
    assert CLOSED not in {r["status"] for r in t["ams_open_statuses"]}


# ── (a) no route, no Monitor: the Monitor is attached, the use case does not run ─────────────


def test_a_ticket_without_a_route_and_without_a_monitor_goes_to_w1_02():
    from services.runtime.triggers.targets import check_declared_inputs

    got = _fields("", "")
    assert (got["applies"], got["monitor"], got["monitor_only"]) == (1, "", False)
    assert (got["pl"], got["epic"], got["assignee"], got["assignee_from_monitor"]) == \
        ("", "", "", True)   # #2412 (fields_plan 1.3.0): W1-02 writes Assignee = the card Monitor
    assert got["fields_note"] == ""                      # no route ⇒ no configuration to report
    assert got["monitor_source"] == "ticket chưa có Monitor — AMS gắn Monitor ở phiếu W1-02"
    vars_ = _vars(got, "")
    assert _guard("s07e_fields_handoff", vars_) is True  # W1-02 attaches the Monitor
    assert _guard("s07c_action", vars_) is False         # no route ⇒ no use case (R-3)
    blocked = _vars(got, "", blocked=1)
    assert [_guard(s, blocked) for s in ASK_BACK] == [False, False]   # #2154: no ask-back
    assert _first_reason(vars_).startswith(NO_ROUTE_REASON)           # R-3: the old reason leads
    # the hand-off W1-02 receives (blank PL / Epic / Assignee) is one it declares
    w12 = _wf(_load(W1), "wf_ams_w1_02")["definition"]
    check_declared_inputs(w12, {
        "issue_key": "FADS-1", "project_key": "FADS", "issue_type": "Incident",
        "pl": got["pl"], "epic": got["epic"], "monitor": got["monitor"],
        "assignee": got["assignee"], "fields_only": True,
        "assignee_from_monitor": got["assignee_from_monitor"],
        "monitor_only": got["monitor_only"], "confirmed": False, "ticket_note": "",
        "assign_only": got["assign_only"]})


# ── (b) no route, a Monitor outside the AMS team on an open ticket: reassign ─────────────────


def test_a_ticket_without_a_route_and_a_monitor_outside_the_team_is_reassigned():
    got = _fields("", "", monitor=OUTSIDE, status=OPEN)
    assert (got["applies"], got["monitor_reassign"], got["monitor"]) == (1, True, "")
    assert got["monitor_prev"] == OUTSIDE
    assert (got["pl"], got["epic"], got["assignee"], got["assign_pending"]) == ("", "", "", False)
    vars_ = _vars(got, "")
    assert _guard("s07e_fields_handoff", vars_) is True
    assert _guard("s07c_action", vars_) is False
    assert _first_reason(vars_).startswith(NO_ROUTE_REASON)


def test_a_closed_ticket_without_a_route_keeps_a_monitor_outside_the_team():
    """Only the Open group is reassigned, route or not (no use case ⇒ no monitor_ams_required)."""
    got = _fields("", "", monitor=OUTSIDE, status=CLOSED)
    assert (got["applies"], got["monitor_reassign"], got["monitor"]) == (1, False, OUTSIDE)
    assert _guard("s07e_fields_handoff", _vars(got, "")) is False


# ── (c) no route, the Monitor is in the AMS team: nothing to hand over ───────────────────────


def test_a_ticket_without_a_route_and_an_ams_monitor_is_left_alone():
    ams = _tables()["ams_monitors"][0]["username"]
    got = _fields("", "", monitor=ams, status=OPEN)
    assert (got["applies"], got["monitor"], got["monitor_reassign"]) == (1, ams, False)
    assert got["monitor_source"] == "giữ Monitor đang có trên ticket"
    vars_ = _vars(got, "")
    # #2993 R-13: empty Assignee ⇒ W1-02 sets Assignee = Monitor (was: nothing to hand over)
    assert (got["assign_pending"], got["assignee"]) == (True, ams)
    assert _guard("s07e_fields_handoff", vars_) is True
    assert _guard("s07c_action", vars_) is False


# ── (d) no project: the gate stays off ───────────────────────────────────────────────────────


@pytest.mark.parametrize("route", ["", "wf_any_route"])
def test_a_ticket_without_a_project_key_has_no_monitor_gate(route):
    got = _fields("", route, project="")
    assert (got["applies"], got["monitor"], got["monitor_source"]) == (0, "", "")
    assert _guard("s07e_fields_handoff", _vars(got, route)) is False


# ── (e) every routed use case: 1.2.0 == 1.1.0 ────────────────────────────────────────────────


def _library(version: str) -> list[dict]:
    entry = next(e for e in _load(LIB)["skills"]
                 if e["skill_id"] == SKILL and e["version"] == version)
    return entry["spec"]["operations"][0]["params"]["derivations"]


def _plan(derivations: list[dict], use_case: str, route: str, project: str, monitor: str,
          status: str) -> dict:
    """One library derivation list in order on W1-01's input row (``_fields`` for a version)."""
    from services.runtime.specs.expr_engine import evaluate

    t = _tables()
    col = {"key": f"{project}-1", "project_key": project, "use_case": use_case, "route": route,
           "ticket_monitor": monitor, "ticket_pl": "", "ticket_assignee": "", "status": status,
           "fields_cfg": t["ams_use_case_fields"], "ams_team": t["ams_monitors"],
           "open_cfg": t["ams_open_statuses"], "todo_cfg": t["ams_todo_statuses"], "pl_hold_cfg": t["ams_pl_placeholders"]}
    for d in derivations:
        col[d["as"]] = evaluate(d["expr"], {"col": col})
    return col


def test_1_2_0_differs_from_1_1_0_in_applies_and_fields_note_only():
    old, new = _library("1.1.0"), _library("1.2.0")
    assert [d["as"] for d in new] == [d["as"] for d in old]
    changed = {n["as"] for o, n in zip(old, new, strict=True) if o["expr"] != n["expr"]}
    assert changed == {"applies", "fields_note"}
    expr = {d["as"]: d["expr"] for d in new}
    assert expr["applies"] == "1 if cell_text(col['project_key']) != '' else 0"
    assert "cell_text(col['route']) != ''" in expr["fields_note"]


@pytest.mark.parametrize("use_case", sorted(_routes()))
def test_a_routed_use_case_gets_the_same_plan_in_1_2_0_as_in_1_1_0(use_case):
    route = _routes()[use_case]
    old, new = _library("1.1.0"), _library("1.2.0")
    ams = _tables()["ams_monitors"][0]["username"]
    rows = _tables()["ams_use_case_fields"]
    projects = sorted({r["project"] for r in rows if r["use_case"] == use_case} | {"FADS"})
    for project in projects:
        for monitor, status in (("", OPEN), (ams, OPEN), (OUTSIDE, OPEN), (OUTSIDE, CLOSED)):
            args = (use_case, route, project, monitor, status)
            assert _plan(new, *args) == _plan(old, *args), args
