"""#2706 (AMS anh Khải, ticket thử TADS-68161): ``ams_use_case_fields`` 1.35.0 + TADS · SR-05.1.

A TADS SR-05.1 ticket had its Monitor but W1 gave it no Assignee and no Epic: the table had a VADS
row only, so W1-01 ``s07d_fields`` planned ``assignee_from_monitor = false`` and a blank Epic. The
new row follows TADS · SR-10.1 / FADS · INC-12.1: Epic TADS-5960 (3.16.AMS. Tạo kho và shop, still
editable on the W1-02 card), Assignee = Monitor, ``monitor_only`` false, PL blank (AMS handles it
itself, no PL BO2 — owner decision 2026-12-02). VADS · SR-05.1 is unchanged.
Offline (no DB): the shipped pack's own ``s07d_fields`` expressions on the shipped table rows.
"""
from __future__ import annotations

import json
from pathlib import Path

from services.tests._pack_step_params import effective_steps

PACK = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs/ams-w1-ticket-coordination.json"


def _pack() -> dict:
    return json.loads(PACK.read_text(encoding="utf-8"))


def _rows(name: str) -> list[dict]:
    return next(t for t in _pack()["tables"] if t["name"] == name)["rows"]


def _plan(project: str, monitor: str = "39668", status: str = "1. Confirm") -> dict:
    """W1-01 ``s07d_fields`` on one SR-05.1 ticket, with every ``${table.*}`` input bound to the shipped rows."""
    from services.runtime.specs.expr_engine import evaluate

    wf = next(w for w in _pack()["workflows"] if w["id"] == "wf_ams_w1_01")["definition"]
    step = next(s for s in effective_steps(wf["steps"]) if s["id"] == "s07d_fields")
    tables = {k: _rows(v[len("${table."):-1]) for k, v in step["inputs"]["rows"][0].items()
              if isinstance(v, str) and v.startswith("${table.")}
    col = {"key": f"{project}-1", "project_key": project, "use_case": "SR-05.1", "route": "wf_ams_sr_05_1",
           "ticket_monitor": monitor, "ticket_pl": "", "ticket_assignee": "", "status": status, **tables}
    for d in step["params"]["derivations"]:
        col[d["as"]] = evaluate(d["expr"], {"col": col})
    return col


def test_the_table_has_the_tads_row_like_sr_10_1():
    t = next(t for t in _pack()["tables"] if t["name"] == "ams_use_case_fields")
    assert t["version"] == "1.60.0"  # #2841: + ack_comment column
    rows = {(r["project"], r["use_case"]): r for r in t["rows"]}
    assert rows[("TADS", "SR-05.1")] == {"project": "TADS", "use_case": "SR-05.1", "pl": "", "epic": "TADS-5960",
                                         "assignee": "monitor", "monitor_only": False, "monitor_ams_required": False,
                                         "ack_comment": "Em nhận tin hỗ trợ tạo shop.", "required_in_use_case": False, "labels": [], "final_assign_manual": False}  # #2798
    assert rows[("VADS", "SR-05.1")]["monitor_only"] is True and rows[("VADS", "SR-05.1")]["epic"] == ""


def test_a_tads_sr_05_1_ticket_gets_the_epic_and_assignee_equal_monitor():
    got = _plan("TADS")
    assert got["epic"] == "TADS-5960"
    assert got["assignee_from_monitor"] is True and got["monitor_only"] is False
    assert got["monitor"] == "39668"


def test_a_vads_sr_05_1_ticket_is_unchanged():
    got = _plan("VADS")
    assert got["monitor_only"] is True and got["epic"] == ""
