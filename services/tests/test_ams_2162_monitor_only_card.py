"""#2162 — the W1-02 approval card of a monitor_only run says PL / assignee are set later.

The engine has no conditional / hidden flag on ``editable_inputs`` (grep: none), so the card
summary carries a deterministic line instead (no new engine feature, G4.1.6). Runs the real
``s02e_transform`` derivations through the expression engine and the real payload resolver.
"""
from __future__ import annotations

import json
from pathlib import Path

PACK = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs/ams-w1-ticket-coordination.json"
LINE = "Lượt này chỉ gắn Monitor; PL và người phụ trách sẽ được gắn sau khi có kết luận."


def _steps() -> dict:
    data = json.loads(PACK.read_text(encoding="utf-8"))
    w = next(x for x in data["workflows"] if x["id"] == "wf_ams_w1_02")
    return {s["id"]: s for s in w.get("definition", w)["steps"]}


def _s02e(monitor_only: bool) -> dict:
    from services.runtime.specs.expr_engine import evaluate

    col = {"issue_key_in": "TADS-1",
           "s02a_issue": {"key": "TADS-1", "status": "0. OPEN", "summary": "Ticket mau",
                          "created": "2026-10-20T09:15:00.000+0700", "issuetype": "Incident",
                          "assignee": None, "monitor_name": "39668"},
           "assignee": "", "assignee_team": "", "chain_map": [], "pl_rows": [], "edit_fields": [],
           "labels": None, "monitor": "39668", "pl": "", "project_key": "TADS", "team_assignee": "",
           "ticket_note": "", "epic": "", "pl_all": "", "monitor_only": monitor_only,
           "will_confirm": False, "due_date": "2026-11-20"}
    dates = {"sla_days", "base_date", "train_days", "due_date_rule", "due_date"}
    for d in _steps()["s02e_transform"]["params"]["derivations"]:
        if d["as"] not in dates:
            col[d["as"]] = evaluate(d["expr"], {"col": col})
    return col


def _summary(monitor_only: bool) -> str:
    from services.runtime.executor import _resolve_value
    from services.runtime.specs.text_render import resolve_display

    payload = _steps()["s05_approval"]["payload"]
    vars_ = {"s02e_transform": {"rows_derived": [_s02e(monitor_only)]}}
    return resolve_display(payload, vars_, _resolve_value)["summary"]


def test_monitor_only_card_says_pl_and_assignee_come_later() -> None:
    s = _summary(True)
    assert s.startswith("AMS xác nhận đề xuất phân loại (chế độ đề xuất)")
    assert LINE in s


def test_other_runs_keep_the_summary_unchanged() -> None:
    # #2162: no monitor-only line, same heading. #2335 (K6) added the one-line plan
    # (PL · due — the due is today-derived in this fixture) and the Epic note.
    head, plan, epic, hint = _summary(False).split("\n\n")  # #2361: + the decision hint
    assert hint == "Duyệt để ghi lên Jira; Từ chối nếu kết luận chưa đúng."
    assert head == "AMS xác nhận đề xuất phân loại (chế độ đề xuất)"
    assert LINE not in plan
    assert plan.startswith("PL: chưa có · Hạn xử lý: ")
    assert epic == "Epic: kết luận chưa có — AMS gắn nếu ticket chưa có Epic"
