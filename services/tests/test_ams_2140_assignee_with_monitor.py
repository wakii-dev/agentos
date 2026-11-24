"""#2140 — W1-01: a ticket that already has a Monitor still gets its Assignee written.

``s07e_fields_handoff`` used to fire only for a ticket without Monitor, and ``s07f`` hands
W1-02 ``transition_only`` (no fields), so the Assignee of a Monitor-first ticket was dropped.
Now ``s07d_fields.assign_pending`` (Monitor on the ticket, use case wants Assignee = Monitor,
ticket has no Assignee) sends the ticket through ``s07e`` (one W1-02 run, which also
transitions when confirmed) and keeps ``s07f`` for the rest.

Red when reverted: each test below.
"""
from __future__ import annotations

from services.tests.test_ams_w1_inc031_monitor_first import _fields, _guard, _steps

ROUTE = "wf_ams_sr_10_1"


def _vars(**row) -> dict:
    d = _fields(use_case="SR-10.1", route=ROUTE, **row)
    return d, {"s07d_fields": {"rows_derived": [d]},
               "s07b_route": {"rows_mapped": [{"workflow_id": ROUTE, "needs_confirmation": 1}]},
               "s08k_confirm_gate": {"rows_derived": [{"transition_due": True, "confirmed": True}]},
               "s03_evaluator": {"verdict": {"blocked": 0}}}


def test_ticket_with_monitor_and_no_assignee_goes_through_s07e_once():
    d, v = _vars(ticket_monitor="mon1", ticket_assignee="")
    assert d["assign_pending"] is True and d["assignee"] == "mon1"
    s = _steps()
    assert _guard(s["s07e_fields_handoff"]["guard"], v) is True
    assert _guard(s["s07f_transition_handoff"]["guard"], v) is False   # not a second run
    ins = s["s07e_fields_handoff"]["params"]["handoff_inputs"]
    # #2451: #2380 (9a4b335b) — Monitor hand-off goes through s07g_chat_decided.monitor_hand
    assert ins["assignee"].endswith("assignee || ''}")
    assert ins["monitor"] == "${s07g_chat_decided.rows_derived.0.monitor_hand}"


def test_ticket_that_already_has_an_assignee_is_left_alone():
    d, v = _vars(ticket_monitor="mon1", ticket_assignee="someone")
    s = _steps()
    assert d["assign_pending"] is False
    assert _guard(s["s07e_fields_handoff"]["guard"], v) is False
    assert _guard(s["s07f_transition_handoff"]["guard"], v) is True


def test_monitor_only_use_case_never_pends_an_assignee():
    d = _fields(use_case="INC-03.1", ticket_monitor="mon1", ticket_assignee="")
    assert d["assignee"] == "" and d["assign_pending"] is False
