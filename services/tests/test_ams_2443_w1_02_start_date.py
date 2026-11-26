"""#2443 — WF-W1-02 ghi Start Date (customfield_10403) = ngày tạo ticket (giờ VN) cùng Hạn.

Vận hành 23/11 (INC-13.1 TADS-67460 / TADS-67531): ticket chuyển «1. Confirm» mà Start Date trống; AMS làm tay
luôn điền. Chốt (chiennd22, cách 1): ngày tạo ticket — Jira TADS 20/11: 38/42 ticket Start Date = ngày tạo.
Không ghi ở lượt chỉ gắn Monitor (như Hạn) và khi project không có trường trong edit meta.
Đỏ khi hoàn lại: start_write thiếu / fields không có customfield_10403. Không cần database.
"""
from __future__ import annotations

import datetime as dt
import json
from pathlib import Path

PACK = (Path(__file__).resolve().parents[1]
        / "runtime/workforce_seed/packs/ams-w1-ticket-coordination.json")


def _derivations() -> dict[str, str]:
    wf = next(w for w in json.loads(PACK.read_text("utf-8"))["workflows"] if w["id"] == "wf_ams_w1_02")
    step = next(s for s in wf["definition"]["steps"] if s["id"] == "s02e_transform")
    return {d["as"]: d["expr"] for d in step["params"]["derivations"]}


def _start(monitor_only: bool, has_field: bool, field_type: str = "date", run_started: str | None = None,
           open_: bool = True, confirmed: bool = True) -> str:
    """start_write through the real column_derive op (column_formats parse created / run_started)."""
    import asyncio
    import pandas as pd
    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine
    wf = next(w for w in json.loads(PACK.read_text("utf-8"))["workflows"] if w["id"] == "wf_ams_w1_02")
    params = next(s for s in wf["definition"]["steps"] if s["id"] == "s02e_transform")["params"]
    names = {"monitor_only_on", "ef", "start_write"}
    plan = {**params, "derivations": [d for d in params["derivations"] if d["as"] in names - {"monitor_only_on", "ef"}]}
    ef = {"customfield_10403": {"id": "customfield_10403", "name": "Start Date", "schema_type": field_type}} if has_field else {}
    row = {"monitor_only_on": monitor_only, "ef": ef, "created": "2026-11-20T23:15:19.000+0700", "run_started": run_started,
           "will_confirm": open_, "confirmed_run": confirmed}
    out = asyncio.run(derive_column.execute(plan, pd.DataFrame([row]), OpContext(expr=ExprEngine())))
    return out.iloc[0]["start_write"]


def test_start_date_is_the_day_the_ticket_moves_to_confirm_in_vn_time():
    """#2483 (vận hành 26/11): Start Date = ngày chuyển «1. Confirm» = ngày lượt use case vừa kết luận
    (``_handoff.parent_started_at``, UTC) đổi sang giờ VN — 17:30 UTC ngày 24 là 00:30 ngày 25 ở VN."""
    assert _start(False, True, run_started="2026-11-24T17:30:00.123456Z") == "2026-11-25"  # dạng thật (_utc_text)
    assert _start(False, True, run_started="2026-11-24T16:59:00.000001Z") == "2026-11-24"
    assert _start(False, True, run_started="2026-11-24T17:30:00.123456") == "2026-11-25"
    assert _start(False, True, run_started="2026-11-25T07:13:31.703367") == "2026-11-25"


def test_only_a_run_that_moves_the_ticket_to_confirm_writes_it():
    """rà #2483 P1: các bước ghi trường chạy cả khi không chuyển Confirm (ticket đã qua Open, lượt chưa xác nhận /
    kết luận không giao ai) ⇒ không được ghi đè Start Date."""
    z = "2026-11-25T07:13:31.703367Z"
    assert _start(False, True, run_started=z, open_=False) == ""
    assert _start(False, True, run_started=z, confirmed=False) == ""


def test_without_a_hand_off_the_ticket_creation_day_is_kept():
    assert _start(False, True) == "2026-11-20"  # 23:15 giờ VN vẫn là ngày 20, không lệch theo UTC


def test_not_written_on_a_monitor_only_run_or_without_the_field():
    assert _start(True, True) == ""
    assert _start(False, False) == ""
    assert _start(False, True, "datetime") == ""  # rà P3: kiểu khác «date» ⇒ không ghi, không làm hỏng lần ghi PL / Hạn


def test_the_approval_card_names_the_field():
    """rà P2: thẻ duyệt đọc tên trường từ approval_labels.json — thiếu thì hiện «trường khác»."""
    labels = json.loads((Path(__file__).resolve().parents[1] / "runtime/tools/approval_labels.json").read_text("utf-8"))
    assert labels["field_ids"]["customfield_10403"] == "Ngày bắt đầu"


def test_the_hand_off_start_is_an_input_path():
    wf = next(w for w in json.loads(PACK.read_text("utf-8"))["workflows"] if w["id"] == "wf_ams_w1_02")
    step = next(s for s in wf["definition"]["steps"] if s["id"] == "s02e_transform")
    assert step["inputs"]["rows"][0]["run_started"] == "${_handoff.parent_started_at?}"


def test_the_jira_write_carries_the_start_date_next_to_the_due_date():
    fields = _derivations()["fields"]
    assert "['duedate', col['due_write']], ['customfield_10403', col['start_write']]" in fields
