"""#3341 (AMS FADS-54217) — FADS · INC-09.1 declares ``assignee = monitor`` in ``ams_use_case_fields``.

The row left Assignee blank, so a ticket with an AMS Monitor but no Assignee raised the «Xác nhận Monitor AMS» card that
always waited for AMS (like INC-12.1 / 12.3 / 18.1, whose rows already say ``monitor``, it is now filled at the scan).
Only the ``assignee`` cell of this one row changes; every other column and row stays as on ci. Offline, no DB.
Red when reverted: the row test (the assignee goes back to «») and the lane test (assign_only goes back to False).
"""
from __future__ import annotations

import json
from pathlib import Path

from services.tests.test_ams_w1_inc031_monitor_first import _fields

PACK = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs/ams-w1-ticket-coordination.json"


def _rows() -> dict[tuple[str, str], dict]:
    tables = {t["name"]: t for t in json.loads(PACK.read_text("utf-8"))["tables"]}
    return {(r["project"], r["use_case"]): r for r in tables["ams_use_case_fields"]["rows"]}


def test_inc091_assignee_is_the_monitor_like_its_inc12_18_siblings():
    rows = _rows()
    row = rows[("FADS", "INC-09.1")]
    assert row["assignee"] == "monitor"
    for sibling in (("FADS", "INC-12.1"), ("FADS", "INC-12.3"), ("FADS", "INC-18.1")):
        assert rows[sibling]["assignee"] == "monitor"


def test_inc091_row_keeps_every_other_column():
    row = _rows()[("FADS", "INC-09.1")]
    assert {k: v for k, v in row.items() if k != "assignee"} == {
        "project": "FADS", "use_case": "INC-09.1", "pl": "", "epic": "FADS-27169",
        "monitor_only": False, "monitor_ams_required": False, "ack_comment": "",
        "required_in_use_case": False, "labels": [], "final_assign_manual": False}
    assert [r for r in _rows() if r[1] == "INC-09.1"] == [("FADS", "INC-09.1")]


#: the Monitor is a person of the AMS team (ams_monitors), status Open — the ticket a #3260 R-15 scan picks up
TEAM = [{"username": "mon1", "label": "mon1 - Mau"}]


def _plan(**row) -> dict:
    """W1-01 ``s07d_fields`` on one INC-09.1 ticket, reading the table of the pack."""
    return _fields(project_key="FADS", use_case="INC-09.1", route="wf_ams_inc_09_1", ams_team=TEAM,
                   status="0. OPEN",
                   ticket_monitor="mon1", **row)


def test_lane_monitor_without_assignee_is_assigned_without_the_confirm_card():
    """Fix: Monitor on the ticket, no Assignee ⇒ the Assignee is written at the scan (``assign_only``);
    the «Xác nhận Monitor AMS» card (``monitor_confirm``) no longer waits for AMS."""
    d = _plan(ticket_assignee="")
    assert d["assign_pending"] is True and d["assign_only"] is True
    assert d["monitor_confirm"] is False
    assert d["assignee"] == "mon1"


def test_lane_assignee_other_than_the_monitor_still_asks_for_confirmation():
    d = _plan(ticket_assignee="someone")
    assert d["assign_pending"] is True and d["assign_only"] is False
    assert d["monitor_confirm"] is True
