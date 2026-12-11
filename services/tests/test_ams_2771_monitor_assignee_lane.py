"""#2771 — vận hành 07/12 (TADS-68377, SR-22.2 qua chat): AMS phải bấm duyệt 2 lần mới có comment.

Chain: the chat card of W1-01 (s06 / s06m) is approved → SR-22.2 concludes «Bước 8, trả Monitor»
and hands W1-02 ``assignee = monitor``, ``confirmed = false``, no PL / team (#2441; INC-13.1 #2433
and INC-06.1 do the same). W1-02 ``uc_unassigned`` required an EMPTY assignee ⇒ False ⇒
``conclusion_lane`` False ⇒ the full card ``s05_approval`` (editable, never auto-approved) — the
second click. Fix (W1-02 1.60.0): an assignee equal to the run's own Monitor counts as «names
nobody» ⇒ the conclusion card ``s05c_conclusion_approval`` (ADR-0112). The Assignee written stays
the Monitor; the status stays. Any other assignee keeps ``s05_approval``.

Offline, no DB. Red when the pack change is reverted: the tests marked «fix».
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.tests.test_ams_2477_unassigned_conclusion_lane import _assignee_final
from services.tests.test_ams_w1_02_conclusion_approval import (
    CARD, MONITOR, NEW_BRANCH, OLD_BRANCH, OLD_CARD, _run_vars, _verdicts, _wf,
)

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
MOVES = ("s07ka_jira_get_transitions", "s07kb_transition", "s07kc_jira_transition")
# what SR-22.2 / INC-13.1 / INC-06.1 hand W1-02 on their «trả Monitor» branch
TO_MONITOR = {"pl": "", "assignee": MONITOR, "monitor": MONITOR, "confirmed": False,
              "skip_narrative": True}


def _row(vars_: dict, sid: str) -> dict:
    return vars_[sid]["rows_derived"][0]


def test_fix_monitor_as_assignee_takes_the_conclusion_card():
    vars_ = _run_vars(**TO_MONITOR)
    s00 = _row(vars_, "s00_run_inputs")
    assert (s00["uc_unassigned"], s00["conclusion_run"], s00["confirmed_run"]) == (True, False, False)
    assert _row(vars_, "s02h_ticket_state")["conclusion_lane"] is True
    cards = _verdicts(vars_, (CARD, OLD_CARD, "s05h_chat_approval", "s05a_assign_approval",
                              "s05t_confirm_approval"))
    assert [sid for sid, on in cards.items() if on is True] == [CARD]


def test_fix_the_lane_writes_the_comment_but_keeps_the_status():
    vars_ = _run_vars(**TO_MONITOR)
    assert _verdicts(vars_, ("s06kb_jira_add_comment", "s06kc_jira_update_issue")) == {
        "s06kb_jira_add_comment": True, "s06kc_jira_update_issue": True}
    assert _verdicts(vars_, MOVES) == dict.fromkeys(MOVES, False)
    assert _verdicts(vars_, OLD_BRANCH) == dict.fromkeys(OLD_BRANCH, False)


def test_the_assignee_written_is_still_the_monitor():
    """#2441 kept: Assignee = Monitor, also when the ticket already left Open."""
    assert _assignee_final(uc_unassigned=True, conclusion_lane=True, assignee=MONITOR) == MONITOR
    assert _assignee_final(uc_unassigned=True, conclusion_lane=True, assignee=MONITOR,
                           status_open=False) == MONITOR


@pytest.mark.parametrize("inputs", [
    {"assignee": "u12345"},                       # requester / someone else
    {"assignee": MONITOR, "monitor": "u12345"},   # the run's Monitor is another person
    {"assignee": MONITOR, "labels": ["PayNT"]},   # labels to write
])
def test_another_assignee_still_waits_on_the_editable_card(inputs):
    vars_ = _run_vars(**{**TO_MONITOR, **inputs})
    assert _row(vars_, "s00_run_inputs")["uc_unassigned"] is False
    assert _row(vars_, "s02h_ticket_state")["conclusion_lane"] is False
    assert _verdicts(vars_, (CARD, OLD_CARD)) == {CARD: False, OLD_CARD: True}


def test_monitor_outside_ams_keeps_the_editable_card():
    vars_ = _run_vars(ticket_monitor="nhanvienmau01", **TO_MONITOR)
    assert _row(vars_, "s02h_ticket_state")["conclusion_lane"] is False
    assert _verdicts(vars_, (CARD, OLD_CARD)) == {CARD: False, OLD_CARD: True}


def test_a_pl_conclusion_is_unchanged():
    vars_ = _run_vars(assignee=MONITOR)  # PL1.2 + Monitor as assignee ⇒ team handover
    assert _row(vars_, "s00_run_inputs")["uc_unassigned"] is False
    assert _verdicts(vars_, NEW_BRANCH) == dict.fromkeys(NEW_BRANCH, True)


@pytest.mark.parametrize(("wid", "step", "row"), [
    ("wf_ams_sr_22_2", "s03e_handoff", "s03d_ticket_text"),
    ("wf_ams_inc_06_1", "s03d_handoff", "s03c_ticket_text"),
])
def test_the_callers_still_hand_the_monitor_as_assignee(wid, step, row):
    """The shape this fix reads: the use case's «trả Monitor» branch passes its Monitor."""
    pack = json.loads((PACKS / "ams-w2-order-payment-investigation.json").read_text("utf-8"))
    wf = next(w for w in pack["workflows"] if w["id"] == wid)
    steps = {s["id"]: s for s in wf["definition"]["steps"]}
    hi = steps[step]["params"]["handoff_inputs"]
    assert hi["monitor"] == "${monitor}"
    assert hi["assignee"] == f"${{{row}.rows_derived.0.handoff_assignee?}}"
    expr = {d["as"]: d["expr"] for d in steps[row]["params"]["derivations"]}["handoff_assignee"]
    assert expr.startswith("(cell_text(col['monitor']) or None) if col['to_monitor'] == 1")


def test_version():
    overlay = json.loads((PACKS / "authoring/ams-w1-ticket-coordination.json").read_text("utf-8"))
    assert _wf()["version"] == overlay["workflows"]["wf_ams_w1_02"]["version"] == "1.73.0"  # #2934: W1-02 1.65.0
