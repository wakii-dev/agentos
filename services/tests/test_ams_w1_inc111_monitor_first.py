"""INC-11.1 in W1-01 (spec ams-inc-11-1-aegis R-13, OQ-16; #2091): the Monitor comes FIRST, like
INC-03.1 (#2000) and INC-15.1 (#2065) — a ticket of VADS · INC-11.1 without a Monitor goes to W1-02
(Monitor only, no PL / Assignee: ``monitor_only``) and only a ticket that already has one goes
straight to ``wf_ams_inc_11_1``, which reads as the Monitor and stops without one.

VADS, not TADS (2026-11-17, spec Pass 4): the real INC-11.1 tickets (Pay_Core.0090x on RSA VAC) are
in Jira project VADS (e.g. VADS-34224, VADS-34248); OQ-16 had assumed TADS. ``s07d_fields`` keys
``monitor_only`` by (project, use case), so with the TADS row a real VADS ticket without a Monitor
took the "no PL/Epic configuration" detour instead of Monitor-only — pinned below, red on revert.

What the single ``VADS · INC-11.1`` row does to OTHER projects is pinned too: an INC-11.1 ticket
of another project also goes Monitor-first, with the note that no PL / Epic is configured for it
(nothing is written) — exactly what INC-03.1 does in a project without its row. #2332: ``applies``
is "the use case has a route", so the Monitor gate no longer depends on the row at all.

Helpers of test_ams_w1_inc031_monitor_first.py (the same ``s07d_fields`` evaluation). Offline."""
from __future__ import annotations

import pytest

from services.tests.test_ams_w1_inc031_monitor_first import _fields, _guard, _steps, _table

ROUTE = "wf_ams_inc_11_1"
KEYS = ("applies", "monitor_only", "assignee_from_monitor", "pl", "epic", "assignee")


def _without_inc_11_1() -> list[dict]:
    return [r for r in _table("ams_use_case_fields")["rows"] if r["use_case"] != "INC-11.1"]


def _decision(fields: dict) -> tuple[bool | None, bool | None]:
    """(W1-02 first, straight to the use case) for one evaluated ``s07d_fields`` row."""
    steps = _steps()
    vars_ = {"s07d_fields": {"rows_derived": [fields]},
             "s07b_route": {"rows_mapped": [{"workflow_id": ROUTE}]},
             "s03_evaluator": {"verdict": {"blocked": 0}}}
    return (_guard(steps["s07e_fields_handoff"]["guard"], vars_),
            _guard(steps["s07c_action"]["guard"], vars_))


def test_the_vads_inc_11_1_row_is_monitor_only_with_nothing_to_write():
    table = _table("ams_use_case_fields")
    rows = [r for r in table["rows"] if r["use_case"] == "INC-11.1"]
    assert rows == [{"project": "VADS", "use_case": "INC-11.1", "pl": "", "epic": "",
                     "assignee": "", "monitor_only": True,
                     "monitor_ams_required": False}]  # #2218: only INC-15.1 sets it


def test_vads_inc_11_1_without_a_monitor_goes_to_w1_02_first_and_with_one_straight_on():
    nomon = _fields(project_key="VADS", use_case="INC-11.1", route=ROUTE, ticket_monitor="")
    assert {k: nomon[k] for k in KEYS} == {
        "applies": 1, "monitor_only": True, "assignee_from_monitor": False,
        "pl": "", "epic": "", "assignee": ""}
    assert nomon["fields_note"] == "" and nomon["monitor"] == ""
    assert _decision(nomon) == (True, False)            # W1-02 first (Monitor only)
    with_mon = _fields(project_key="VADS", use_case="INC-11.1", route=ROUTE,
                       ticket_monitor="66096")
    assert (with_mon["monitor"], with_mon["monitor_only"], with_mon["assignee"]) == (
        "66096", True, "")
    assert _decision(with_mon) == (False, True)         # straight to wf_ams_inc_11_1


def test_without_the_row_the_monitor_gate_still_runs_only_monitor_only_is_lost():
    """#2332 (spec ams-use-case-contract R-1, B 2026-11-19): ``applies`` = the use case has a
    route, so with the row removed INC-11.1 still goes Monitor-first (was: ran at once whatever
    the Monitor). The row only supplies ``monitor_only`` / PL / Epic."""
    nomon = _fields(project_key="VADS", use_case="INC-11.1", route=ROUTE,
                    ticket_monitor="", fields_cfg=_without_inc_11_1())
    assert (nomon["applies"], nomon["monitor_only"], nomon["pl"], nomon["epic"]) == (
        1, False, "", "")
    assert nomon["fields_note"] == "chưa có cấu hình PL/Epic cho project VADS — không ghi PL, Epic"
    assert _decision(nomon) == (True, False)            # W1-02 first
    with_mon = _fields(project_key="VADS", use_case="INC-11.1", route=ROUTE,
                       ticket_monitor="66096", fields_cfg=_without_inc_11_1())
    assert with_mon["applies"] == 1 and _decision(with_mon) == (False, True)


@pytest.mark.parametrize("project", ["FADS", "LADS"])
def test_another_project_now_takes_the_monitor_first_detour_like_inc_03_1(project):
    """Pinned CHANGE: the table keys the PL / Epic by (project, use case) but ``applies`` only by
    route (#2332; was: by use case), so INC-11.1 of another project goes to W1-02 first when it has no Monitor, with
    the note that it has no PL / Epic configuration (none is written, ``monitor_only`` False
    there) — the very same outcome INC-03.1 has in that project today."""
    nomon = _fields(project_key=project, use_case="INC-11.1", route=ROUTE, ticket_monitor="")
    assert (nomon["applies"], nomon["monitor_only"], nomon["pl"], nomon["epic"]) == (
        1, False, "", "")
    assert nomon["fields_note"] == (
        f"chưa có cấu hình PL/Epic cho project {project} — không ghi PL, Epic")
    assert _decision(nomon) == (True, False)
    sibling = _fields(project_key=project, use_case="INC-03.1", route="wf_ams_inc_03_1",
                      ticket_monitor="")
    assert {k: nomon[k] for k in KEYS} == {k: sibling[k] for k in KEYS}
    assert nomon["fields_note"] == sibling["fields_note"]
    # a ticket that already has a Monitor still goes straight on, as before
    with_mon = _fields(project_key=project, use_case="INC-11.1", route=ROUTE,
                       ticket_monitor="66096")
    assert _decision(with_mon) == (False, True)


def test_a_real_vads_ticket_is_monitor_only_and_a_tads_one_is_not():
    """OQ-16 (Pass 4): the row's project is the real tickets' project. Red when the row goes back
    to TADS: a VADS INC-11.1 ticket without a Monitor would get ``monitor_only`` False and the
    "no PL/Epic configuration" note instead of the Monitor-only hand-off."""
    vads = _fields(project_key="VADS", use_case="INC-11.1", route=ROUTE, ticket_monitor="")
    assert (vads["monitor_only"], vads["fields_note"]) == (True, "")
    tads = _fields(project_key="TADS", use_case="INC-11.1", route=ROUTE, ticket_monitor="")
    assert (tads["applies"], tads["monitor_only"]) == (1, False)
    assert tads["fields_note"] == (
        "chưa có cấu hình PL/Epic cho project TADS — không ghi PL, Epic")
