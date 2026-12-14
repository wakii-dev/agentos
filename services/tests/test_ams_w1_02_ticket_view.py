"""spec ams-w1-02-approval-ticket-view R-1/R-2/R-5 (#1998) — the parts that need no database.

The finished pack's ``s05_approval`` payload carries a read-only ``ticket_view`` resolved from
``s02a_jira_get_issue`` by the real approval-payload resolver (``resolve_display`` + the engine's
``_resolve_value``); the card title keys stay as they were. The run-level golden replays live in
the PG suite on EKS.
"""
from __future__ import annotations

import json
from pathlib import Path

PACK = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs/ams-w1-ticket-coordination.json"

TICKET_KEYS = {"issue_key", "title", "priority", "reporter", "status", "monitor", "description"}  # #2144: monitor; #2310 R-9: description


def _wf(wid: str) -> dict:
    data = json.loads(PACK.read_text(encoding="utf-8"))
    w = next(x for x in data["workflows"] if x["id"] == wid)
    return w.get("definition", w)


def _step(wid: str, sid: str) -> dict:
    return next(s for s in _wf(wid)["steps"] if s["id"] == sid)


def _resolve(payload: dict, vars_: dict) -> dict:
    from services.runtime.executor import _resolve_value
    from services.runtime.specs.text_render import resolve_display

    return resolve_display(payload, vars_, _resolve_value)


def _vars(**issue: object) -> dict:
    return {"issue_key": "TADS-1001", "s02a_jira_get_issue": issue}


def test_ticket_view_declared_without_epic_and_title_keys_unchanged() -> None:
    payload = _step("wf_ams_w1_02", "s05_approval")["payload"]
    assert set(payload["ticket_view"]) == TICKET_KEYS  # GĐ-1: no epic (OQ-5)
    # R-2: the card title still comes from the step's own keys, never the ticket's title.
    # #2310: the card title is the run's own title (mode + step), no ticket summary
    assert payload["title"] == "${s00_run_inputs.rows_derived.0.card_title_run}"
    # #2141: the ticket note (missing info) follows the fixed summary
    assert payload["summary"].startswith("AMS xác nhận đề xuất phân loại (chế độ đề xuất)")


def test_ticket_view_resolves_from_the_issue_already_read() -> None:
    payload = _step("wf_ams_w1_02", "s05_approval")["payload"]
    view = _resolve(payload, _vars(summary="Lỗi thanh toán ví", priority="High",
                                   reporter="nva", reporter_name="Nguyễn Văn A",
                                   status="Open", monitor_name="monitor.mau",
                                   description="Mô tả ticket"))["ticket_view"]
    assert view == {"issue_key": "TADS-1001", "title": "Lỗi thanh toán ví", "priority": "High",
                    "reporter": "Nguyễn Văn A", "status": "Open", "monitor": "monitor.mau",
                    "description": "Mô tả ticket"}
    # #2144: a ticket without a Monitor ⇒ monitor null (the FE shows no Monitor line)
    assert _resolve(payload, _vars(summary="x"))["ticket_view"]["monitor"] is None


def test_reporter_falls_back_to_the_account_then_empty() -> None:
    payload = _step("wf_ams_w1_02", "s05_approval")["payload"]
    view = _resolve(payload, _vars(summary="x", reporter="nva"))["ticket_view"]
    assert view["reporter"] == "nva"
    # the engine's `||` falls through on a MISSING value only: "" stays "" (FE: "chưa có").
    view = _resolve(payload, _vars(summary="x", reporter="nva", reporter_name=""))["ticket_view"]
    assert view["reporter"] == ""
    # absent fields must not raise; the FE shows "chưa có" for null/"" (R-3).
    view = _resolve(payload, _vars())["ticket_view"]
    assert all(view[k] in (None, "") for k in ("title", "priority", "reporter", "status"))


def test_no_write_step_consumes_ticket_view() -> None:
    steps = _wf("wf_ams_w1_02")["steps"]
    users = [s["id"] for s in steps
             if s["id"] != "s05_approval" and "ticket_view" in json.dumps(s, ensure_ascii=False)]
    # #2451: the later approval cards show it too (#2226 s05c, #2135 s05t, #2259 s05a,
    # #2201 s05h) — still display only: every user is an approval card, no write step
    assert users == ["s05h_chat_approval", "s05t_confirm_approval", "s05a_assign_approval",
                     "s05m_monitor_confirm_approval",  # #3166 R-14
                     "s05c_conclusion_approval", "s05cm_conclusion_manual_approval"]  # #3047
    assert {s["type"] for s in steps if s["id"] in users} == {"approval"}
