"""SR-13.1 in W1-01 (#2762, owner 2026-12-07): the ``TADS · SR-13.1`` row of ``ams_use_case_fields`` makes a
ticket without a Monitor a MONITOR-ONLY W1-02 run (no PL / Epic / Assignee written), like ``VADS · INC-11.1``
and ``VADS · SR-14.1``. Without the row SR-13.1 had a route but no configuration, so W1-01 handed W1-02 a normal
PL run with an empty PL («chưa có cấu hình PL/Epic»). PL2.2 / PL2.3, epic TADS-2424 and the Assignee are
written after the conclusion by ``wf_ams_sr_13_1`` (2.4.0, ``ams_w2_conclusions`` 1.52.0). VADS keeps no row.
Dòng TADS · SR-13.1: ticket chưa Monitor ⇒ W1-02 chỉ gắn Monitor; PL / epic / Assignee gắn sau kết luận.

Helpers of test_ams_w1_inc031_monitor_first.py (the same ``s07d_fields`` evaluation). Offline."""
from __future__ import annotations

import json
from pathlib import Path

from services.tests.test_ams_w1_inc031_monitor_first import _fields, _guard, _steps, _table

ROUTE = "wf_ams_sr_13_1"
KEYS = ("applies", "monitor_only", "assignee_from_monitor", "pl", "epic", "assignee")
W2 = Path(__file__).resolve().parents[2] / "services/runtime/workforce_seed/packs/ams-w2-order-payment-investigation.json"


def _without_sr_13_1() -> list[dict]:
    return [r for r in _table("ams_use_case_fields")["rows"] if r["use_case"] != "SR-13.1"]


def _decision(fields: dict, project: str = "TADS") -> tuple[bool | None, bool | None]:
    """(W1-02 first, straight to the use case) for one evaluated ``s07d_fields`` row."""
    vars_ = {"s07d_fields": {"rows_derived": [fields]},
             "s07b_route": {"rows_mapped": [{"workflow_id": ROUTE}]},
             "s07a_project_key": {"rows_derived": [{"project_key": project}]},
             "s03_evaluator": {"verdict": {"blocked": 0}},
             "s01t_tracking": {"rows_derived": [{"skip": False}]}}
    steps = _steps()
    return (_guard(steps["s07e_fields_handoff"]["guard"], vars_),
            _guard(steps["s07c_action"]["guard"], vars_))  # SR-13.1 is a s07c_action target


def test_the_tads_sr_13_1_row_is_monitor_only_with_nothing_to_write_and_vads_has_none():
    rows = [r for r in _table("ams_use_case_fields")["rows"] if r["use_case"] == "SR-13.1"]
    assert rows == [{"project": "TADS", "use_case": "SR-13.1", "pl": "", "epic": "", "assignee": "",
                     "monitor_only": True, "monitor_ams_required": False}]
    route = [r for r in _table("ams_use_case_routes")["rows"] if r["use_case"] == "SR-13.1"]
    assert [r["workflow_id"] for r in route] == [ROUTE]


def test_tads_sr_13_1_without_a_monitor_is_monitor_only_and_with_one_goes_straight_on():
    nomon = _fields(project_key="TADS", use_case="SR-13.1", route=ROUTE, ticket_monitor="")
    assert {k: nomon[k] for k in KEYS} == {
        "applies": 1, "monitor_only": True, "assignee_from_monitor": False, "pl": "", "epic": "", "assignee": ""}
    assert nomon["fields_note"] == ""  # no «chưa có cấu hình PL/Epic» detour any more
    assert _decision(nomon) == (True, False)            # W1-02 first (Monitor only)
    with_mon = _fields(project_key="TADS", use_case="SR-13.1", route=ROUTE, ticket_monitor="66096")
    assert (with_mon["monitor"], with_mon["monitor_only"], with_mon["pl"], with_mon["assignee"]) == (
        "66096", True, "", "")
    assert _decision(with_mon) == (False, True)         # straight to wf_ams_sr_13_1


def test_without_the_row_tads_takes_the_empty_pl_detour_red_on_revert():
    """The bug the row fixes: no row ⇒ ``monitor_only`` False and the «no PL/Epic configuration» note, i.e. W1-02
    runs a normal PL lane with an empty PL. Lỗi cũ khi thiếu dòng."""
    nomon = _fields(project_key="TADS", use_case="SR-13.1", route=ROUTE, ticket_monitor="",
                    fields_cfg=_without_sr_13_1())
    assert (nomon["applies"], nomon["monitor_only"], nomon["pl"]) == (1, False, "")
    assert nomon["fields_note"] == "chưa có cấu hình PL/Epic cho project TADS — không ghi PL, Epic"


def test_vads_sr_13_1_is_unchanged_no_row_no_monitor_only():
    nomon = _fields(project_key="VADS", use_case="SR-13.1", route=ROUTE, ticket_monitor="")
    assert (nomon["applies"], nomon["monitor_only"], nomon["pl"], nomon["epic"]) == (1, False, "", "")
    assert _decision(nomon, "VADS") == (True, False)


def test_the_pl_epic_and_assignee_come_later_from_the_sr_13_1_conclusion_rows():
    """Boundary W1 row ↔ W2 conclusion rows: W1 writes nothing (Monitor only); every TADS conclusion that carries a PL
    carries epic TADS-2424 (since 2.3.1), so PL / epic / Assignee are written once, after the conclusion.
    W1 không ghi PL / epic; dòng kết luận W2 mang PL + epic TADS-2424."""
    w2 = json.loads(W2.read_text("utf-8"))
    rows = [r for t in w2["tables"] if t["name"] == "ams_w2_conclusions" for r in t["rows"]
            if (r["use_case"], r["project"]) == ("SR-13.1", "TADS")]
    with_pl = {r["conclusion"]: (r["pl"], r["epic"]) for r in rows if r["pl"]}
    assert with_pl == {"not_sent": ("PL2.3", "TADS-2424"), "system_sent": ("PL2.2", "TADS-2424"),
                       "noti_not_received": ("PL2.3", "TADS-2424")}  # #2762 (2026-12-08): noti = not_sent row
