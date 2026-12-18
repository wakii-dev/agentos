"""#2443 / #2483 → #3343 — Start Date của WF-W1-02 (customfield_10403, «Ngày bắt đầu»).

Lịch sử: #2443 ghi Start Date = ngày tạo ticket cùng Hạn (derivation ``start_write`` ở ``s02e_transform``);
#2483 đổi thành ngày chuyển «1. Confirm» = ngày lượt use case vừa kết luận (``_handoff.parent_started_at``).

Spec jira-transition-start-date (#3343, B chốt 2026-12-18): Start Date = NGÀY HỆ THỐNG LÚC BƯỚC CHẠY (giờ VN của
lượt), ghi sau MỖI lệnh chuyển trạng thái bởi cụm ``clock_now → start_date_stamp → jira_update_issue`` mà thư viện
khai cho ``mcp_jira_write_jira_transition`` (follow_up ``start_date_on_transition``). Lượt không chuyển trạng thái
(giữ nguyên, chỉ Monitor, Bước 8) KHÔNG ghi. ``s02e_transform`` không còn ghi Start Date.

Các ca của file này giữ nguyên ý cũ, đổi sang hành vi mới: ngày theo giờ VN (nay là giờ bước chạy, không còn
``parent_started_at``) · chỉ lượt thực sự chuyển trạng thái mới ghi · không ghi khi project không có trường ngày ·
thẻ duyệt gọi tên trường · Hạn vẫn ghi ở ``s02e``. Cụm đủ ở cả sáu lệnh chuyển: ``test_3343_w1_02_start_date.py``.
Đỏ khi hoàn lại: ``start_write`` quay về ``s02e``; ngày lấy theo ``parent_started_at`` / ngày tạo; bước ghi không
gắn guard của lệnh chuyển. Không cần database.
"""
from __future__ import annotations

import asyncio
import datetime as dt
import json
from pathlib import Path

import pandas as pd
import pytest

from services.runtime.skills.contract_trial import bind_usage
from services.tests.test_3343_start_date_follow_up import DATE_FIELD, _entry

PACK = (Path(__file__).resolve().parents[1]
        / "runtime/workforce_seed/packs/ams-w1-ticket-coordination.json")
#: lệnh chuyển → bước ghi Start Date của cụm đi sau nó (id: hậu tố của làn)
MOVE_TO_WRITE = {
    "s06qe_jira_transition": "s06qh_start_date", "s07c_jira_transition": "s07f_start_date",
    "s07hc_jira_transition": "s07hf_start_date", "s07t3_jira_transition": "s07t6_start_date",
    "s07kc_jira_transition": "s07kf_start_date", "s07kmc_jira_transition": "s07kmf_start_date",
}


def _steps() -> dict[str, dict]:
    wf = next(w for w in json.loads(PACK.read_text("utf-8"))["workflows"] if w["id"] == "wf_ams_w1_02")
    return {s["id"]: s for s in wf["definition"]["steps"]}


def _derivations() -> dict[str, str]:
    return {d["as"]: d["expr"] for d in _steps()["s02e_transform"]["params"]["derivations"]}


def _stamp(monkeypatch, system_now: str, target: str = "1. Confirm", edit_fields=DATE_FIELD,
           run_at: str = "2026-11-24T10:00:00+07:00") -> dict:
    """Start Date as a run computes it: the REAL ``clock_now`` (system time fixed by ``system_now``, zone from
    the run's clock) then the REAL ``start_date_stamp``, both through the library definitions."""
    from services.runtime.operations import clock_now
    from services.runtime.run_param_check import PARAM_CLOCK_KEY
    from services.runtime.specs.interpreter import Interpreter

    at = dt.datetime.fromisoformat(system_now)
    monkeypatch.setattr(clock_now, "system_now", lambda: at)
    extra = {"run_id": "r1", "step_id": "s1",
             "run_inputs": {PARAM_CLOCK_KEY: {"at": run_at, "tz": "Asia/Ho_Chi_Minh"}}}
    now = asyncio.run(Interpreter().run_skill_spec(
        bind_usage(_entry("library-table", "clock_now"), {}),
        {"rows": pd.DataFrame([{"target_status": target, "edit_fields": edit_fields}])},
        extra=extra)).outputs["rows_derived"]
    out = asyncio.run(Interpreter().run_skill_spec(
        bind_usage(_entry("library-table", "start_date_stamp"), {}), {"rows": now},
        extra=extra)).outputs["rows_derived"].to_dict(orient="records")[0]
    return {"write": bool(out["write"]), "fields": out["fields"]}


def _fields(day: str) -> dict:
    return {"write": True, "fields": {"customfield_10403": day}}


def test_start_date_is_the_day_the_ticket_moves_in_vn_time(monkeypatch):
    """#2483 (vận hành 26/11) giữ ý «giờ VN»: 17:30 UTC ngày 24 là 00:30 ngày 25 ở VN. Nay ngày là giờ hệ thống
    lúc bước chạy (không phải ``parent_started_at`` của lượt bắt đầu) — lượt bắt đầu 10:00 ngày 24, duyệt xong
    sau nửa đêm ⇒ ngày 25."""
    assert _stamp(monkeypatch, "2026-11-24T17:30:00.123456+00:00") == _fields("2026-11-25")
    assert _stamp(monkeypatch, "2026-11-24T16:59:00.000001+00:00") == _fields("2026-11-24")
    assert _stamp(monkeypatch, "2026-11-25T07:13:31.703367+00:00") == _fields("2026-11-25")


def test_the_day_follows_the_step_not_the_run_start_nor_the_ticket_creation(monkeypatch):
    """Trước đây không có hand-off thì lấy ngày tạo ticket; nay không còn nguồn nào khác ngoài giờ bước chạy."""
    out = _stamp(monkeypatch, "2026-12-03T05:00:00+00:00", run_at="2026-11-20T23:15:19+07:00")
    assert out == _fields("2026-12-03")  # 23:15 ngày 20 (giờ VN) là lúc lượt bắt đầu / ticket tạo: không dùng


@pytest.mark.parametrize("target", ["9. Closed", "10. Cancelled"])
def test_a_closing_target_writes_nothing(monkeypatch, target):
    assert _stamp(monkeypatch, "2026-11-25T07:00:00+00:00", target=target) == {"write": False, "fields": {}}


def test_not_written_when_the_project_has_no_date_field(monkeypatch):
    no_field = [{"id": "summary", "schema_type": "string"}]
    other_type = [{"id": "customfield_10403", "schema_type": "datetime"}]
    for meta in (no_field, other_type, []):  # rà P3: kiểu khác «date» ⇒ không ghi, không làm hỏng lần ghi khác
        assert _stamp(monkeypatch, "2026-11-25T07:00:00+00:00", edit_fields=meta) == \
            {"write": False, "fields": {}}


def test_only_a_step_that_moves_the_ticket_writes_it():
    """rà #2483 P1 giữ ý: các bước ghi trường chạy cả khi không chuyển Confirm (ticket đã qua Open, lượt chưa xác
    nhận, kết luận không giao ai, chỉ Monitor) ⇒ không được ghi Start Date. Nay là luật của cụm: bước ghi chạy dưới
    đúng guard của lệnh chuyển VÀ ``write`` của bước tính; lệnh chuyển bị bỏ qua thì bước ghi cũng bị bỏ qua."""
    steps = _steps()
    for move, write in MOVE_TO_WRITE.items():
        guard = steps[move]["guard"]
        assert steps[write]["guard"] == f"({guard}) and ({steps[write]['depends_on'][0]}.rows_derived.0.write)"
    # ticket đã qua Open / lượt chưa xác nhận / chỉ Monitor: các điều kiện nằm trong guard của lệnh chuyển
    plain = steps["s07c_jira_transition"]["guard"]
    for need in ("status_open", "confirmed_run", "not s00_run_inputs.rows_derived.0.monitor_only_run"):
        assert need in plain
    assert "status_open" in steps["s07kc_jira_transition"]["guard"]
    assert "confirmed_run" in steps["s07kc_jira_transition"]["guard"]


def test_s02e_no_longer_writes_the_start_date_but_still_writes_the_due_date():
    derivations = _derivations()
    assert "start_write" not in derivations
    fields = derivations["fields"]
    assert "customfield_10403" not in fields
    assert "['duedate', col['due_write']], ['labels', col['labels_final']]" in fields


def test_the_approval_card_names_the_field():
    """rà P2: thẻ duyệt đọc tên trường từ approval_labels.json — thiếu thì hiện «trường khác»; bước ghi Start Date
    của cụm nằm trên cùng thẻ với lệnh chuyển và nêu việc bằng chữ thường."""
    labels = json.loads((Path(__file__).resolve().parents[1] / "runtime/tools/approval_labels.json").read_text("utf-8"))
    assert labels["field_ids"]["customfield_10403"] == "Ngày bắt đầu"
    steps = _steps()
    for write in MOVE_TO_WRITE.values():
        assert steps[write]["approval_text"] == "Ghi Start Date = ngày chuyển trạng thái"


def test_the_hand_off_start_is_no_longer_an_input_path():
    row = _steps()["s02e_transform"]["inputs"]["rows"][0]
    assert not {"run_started", "will_confirm", "start_on_conclusion"} & set(row)
