"""#3260 — spec ams-use-case-contract R-15: ``assign_pending`` only while the ticket is Open /
Re-Open (``ams_open_statuses``).

Bug (TADS-68989): W1-02 concluded the ticket (Assignee chosen by AMS ≠ Monitor) and moved it to
«1. Confirm»; the next W1-01 scan derived ``assign_pending`` (fields plan 1.5.0 / 1.6.0: AMS
Monitor and Assignee ≠ Monitor, no status check) ⇒ ``monitor_confirm`` ⇒ handed again to W1-02,
which reopened ``s05m_monitor_confirm_approval``.
Fix: ``ams_ticket_fields_plan`` 1.7.0 = 1.6.0 + ``col['status_open']`` in ``assign_pending``
(the rule #3166 already uses for ``monitor_reassign``); W1-01 1.159.0 ``s07d_fields`` pins it.
``s07f_transition_handoff`` is unchanged: ``s08k_confirm_gate.transition_due`` already needs
``status_open``.

Red when reverted: the «1. Confirm» cases fail on fields plan 1.6.0. Synthetic codes only.
"""
from __future__ import annotations

import pytest

from services.tests.test_ams_w1_monitor_reassign import (
    AMS,
    W1_01,
    _derive,
    _fields,
    _resolve,
    _steps,
    _w1_01,
    _w1_01_guard,
)

ASSIGNEE_UC = "SR-10.1"   # assignee = monitor row; needs_confirmation = 1
OTHER = "NV-MOCK-0001"    # an Assignee who is not the Monitor (synthetic)

def _plan(status: str, monitor: str, *, assignee: str = "", use_case: str = ASSIGNEE_UC):
    vars_ = _w1_01(status, monitor, assignee=assignee, use_case=use_case)
    return _fields(vars_), vars_

def test_w1_01_pins_fields_plan_1_7_0():
    assert _steps(W1_01)["s07d_fields"]["skill_ref"] == {
        "skill_id": "ams_ticket_fields_plan", "version": "1.7.0"}

def test_a_confirm_ticket_with_an_ams_monitor_and_another_assignee_is_not_rehanded():
    """TADS-68989: concluded by W1-02, now «1. Confirm» — no second Monitor-confirm card."""
    got, vars_ = _plan("1. Confirm", AMS, assignee=OTHER)
    assert got["assign_pending"] is False and got["monitor_confirm"] is False
    assert got["assign_only"] is False
    assert _w1_01_guard("s07e_fields_handoff", vars_) is False

@pytest.mark.parametrize("status", ["0. OPEN", "8. Re-Open"])
def test_an_open_ticket_still_gets_the_confirm_card(status):
    got, vars_ = _plan(status, AMS, assignee=OTHER)
    assert got["assign_pending"] is True and got["monitor_confirm"] is True
    assert _w1_01_guard("s07e_fields_handoff", vars_) is True

def test_open_with_empty_assignee_keeps_the_assign_only_lane():
    got, _ = _plan("0. OPEN", AMS)
    assert got["assign_only"] is True and got["monitor_confirm"] is False

def test_a_confirm_ticket_without_monitor_is_still_handed():
    got, vars_ = _plan("1. Confirm", "")
    assert got["monitor"] == "" and got["assign_pending"] is False
    assert _w1_01_guard("s07e_fields_handoff", vars_) is True

def _with_valid_confirmation(vars_: dict) -> dict:
    """Recompute s08k_confirm_gate with a valid requester confirmation (s08c facts all ok)."""
    vars_ = {**vars_, "s08c_confirm_facts": {"rows_derived": [{
        "quote_use": "đồng ý", "confirmer_use": OTHER, "ok_is_reporter": 0,
        "ok_approval": 1, "ok_in_comment": 1, "ok_allowed": 1}]}}
    step = _steps(W1_01)["s08k_confirm_gate"]
    vars_["s08k_confirm_gate"] = {"rows_derived": [_derive(step, _resolve(
        step["inputs"]["rows"][0], vars_))]}
    return vars_

@pytest.mark.parametrize(("status", "due"), [("1. Confirm", False), ("0. OPEN", True)])
def test_s07f_transition_only_runs_on_an_open_ticket(status, due):
    """Item 4: with assign_pending now false at «1. Confirm», s07f is still held by
    s08k_confirm_gate.transition_due (status_open) — no transition-only hand-off."""
    _, vars_ = _plan(status, AMS, assignee=AMS)
    vars_ = _with_valid_confirmation(vars_)
    assert vars_["s08k_confirm_gate"]["rows_derived"][0]["transition_due"] is due
    assert _w1_01_guard("s07f_transition_handoff", vars_) is due
