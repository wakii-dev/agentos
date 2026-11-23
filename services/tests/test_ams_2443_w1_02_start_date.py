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


def _start(monitor_only: bool, has_field: bool, field_type: str = "date") -> str:
    from services.runtime.specs.expr_engine import evaluate
    created = dt.datetime.strptime("2026-11-20T23:15:19.000+0700", "%Y-%m-%dT%H:%M:%S.%f%z")
    ef = {"customfield_10403": {"id": "customfield_10403", "name": "Start Date", "schema_type": field_type}} if has_field else {}
    col = {"monitor_only_on": monitor_only, "ef": ef, "created": created}
    return evaluate(_derivations()["start_write"], {"col": col})


def test_start_date_is_the_ticket_creation_day_in_vn_time():
    assert _start(False, True) == "2026-11-20"  # 23:15 giờ VN vẫn là ngày 20, không lệch theo UTC


def test_not_written_on_a_monitor_only_run_or_without_the_field():
    assert _start(True, True) == ""
    assert _start(False, False) == ""
    assert _start(False, True, "datetime") == ""  # rà P3: kiểu khác «date» ⇒ không ghi, không làm hỏng lần ghi PL / Hạn


def test_the_approval_card_names_the_field():
    """rà P2: thẻ duyệt đọc tên trường từ approval_labels.json — thiếu thì hiện «trường khác»."""
    labels = json.loads((Path(__file__).resolve().parents[1] / "runtime/tools/approval_labels.json").read_text("utf-8"))
    assert labels["field_ids"]["customfield_10403"] == "Ngày bắt đầu"


def test_the_jira_write_carries_the_start_date_next_to_the_due_date():
    fields = _derivations()["fields"]
    assert "['duedate', col['due_write']], ['customfield_10403', col['start_write']]" in fields
