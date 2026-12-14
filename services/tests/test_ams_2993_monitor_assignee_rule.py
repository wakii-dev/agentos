"""#2993 — spec ams-use-case-contract R-13: the Monitor / Assignee rule when W1-01 takes a ticket.

Owner 2026-12-12 / 2026-12-14, every use case, chat and scan alike:
(a) no Monitor ⇒ W1-02 card picks one, then Assignee = Monitor;
(b) a Monitor outside ``ams_monitors`` on a To Do status (``ams_todo_statuses``: 0. OPEN,
    8. Re-Open, 1. Confirm) ⇒ W1-02 card re-assigns it; outside To Do it is kept;
(c) an AMS Monitor and an Assignee ≠ Monitor (empty or someone else) ⇒ W1-02 sets
    Assignee = Monitor (``assign_only``).
Regression: TADS-68802 (run_20c3189a11684ff3, W1-01 1.136.0): Monitor 39668 in the team,
Assignee empty, INC-06.1 ``monitor_only`` ⇒ ``assign_pending`` was False, nothing was handed on.

Red when reverted: each test below (skill ams_ticket_fields_plan 1.5.0, W1-02 s02h_ticket_state).
"""
from __future__ import annotations

import pytest

from services.tests.test_ams_w1_monitor_reassign import (
    AMS,
    OUTSIDER,
    _fields,
    _ticket_state,
    _w1_01,
    _w1_01_guard,
)

MONITOR_ONLY_UC = "INC-06.1"   # TADS-68802: monitor_only row, no assignee=monitor column


def _plan(status: str, monitor: str, *, assignee: str = "", use_case: str = "SR-10.1") -> tuple:
    vars_ = _w1_01(status, monitor, assignee=assignee, use_case=use_case)
    return _fields(vars_), vars_


def test_tads_68802_ams_monitor_empty_assignee_monitor_only_use_case_is_handed_to_w1_02():
    got, vars_ = _plan("0. OPEN", AMS, use_case=MONITOR_ONLY_UC)
    assert got["monitor_only"] is True and got["monitor_in_ams"] is True
    assert (got["monitor"], got["assignee"]) == (AMS, AMS)
    assert (got["assign_pending"], got["assign_only"]) == (True, True)
    assert _w1_01_guard("s07e_fields_handoff", vars_) is True


@pytest.mark.parametrize("use_case", ["SR-10.1", MONITOR_ONLY_UC])
def test_an_assignee_who_is_someone_else_is_set_to_the_ams_monitor(use_case):
    got, vars_ = _plan("0. OPEN", AMS, assignee="nguoi.khac", use_case=use_case)
    assert (got["assign_pending"], got["assign_only"], got["assignee"]) == (True, True, AMS)
    assert _w1_01_guard("s07e_fields_handoff", vars_) is True


def test_an_assignee_who_is_the_monitor_is_left_alone():
    got, vars_ = _plan("0. OPEN", AMS, assignee=AMS)
    assert got["assign_pending"] is False
    assert _w1_01_guard("s07e_fields_handoff", vars_) is False


def test_no_monitor_goes_to_the_w1_02_card_and_the_assignee_follows_the_monitor():
    got, vars_ = _plan("0. OPEN", "", assignee="nguoi.khac")
    assert (got["monitor"], got["assign_pending"]) == ("", False)
    assert got["assignee_from_monitor"] is True
    assert _w1_01_guard("s07e_fields_handoff", vars_) is True


@pytest.mark.parametrize("status", ["0. OPEN", "8. Re-Open", "1. Confirm"])
def test_an_outside_monitor_on_a_to_do_status_is_reassigned(status):
    got, vars_ = _plan(status, OUTSIDER, assignee=OUTSIDER)
    assert (got["monitor_reassign"], got["monitor"], got["monitor_prev"]) == (True, "", OUTSIDER)
    assert got["assign_pending"] is False
    assert _w1_01_guard("s07e_fields_handoff", vars_) is True
    assert _w1_01_guard("s07c_action", vars_) is False


def test_an_outside_monitor_outside_to_do_is_kept():
    got, vars_ = _plan("2. In Progress", OUTSIDER, assignee=OUTSIDER)
    assert (got["monitor_reassign"], got["monitor"]) == (False, OUTSIDER)
    assert _w1_01_guard("s07e_fields_handoff", vars_) is False


@pytest.mark.parametrize(("status", "monitor"), [
    ("0. OPEN", OUTSIDER), ("8. Re-Open", OUTSIDER), ("1. Confirm", OUTSIDER),
    ("2. In Progress", OUTSIDER), ("0. OPEN", AMS), ("1. Confirm", AMS)])
def test_w1_01_and_w1_02_agree_on_an_outside_monitor(status, monitor):
    w1, _ = _plan(status, monitor)
    w2 = _ticket_state(status, monitor)
    assert w2["monitor_outside"] is w1["monitor_reassign"]
