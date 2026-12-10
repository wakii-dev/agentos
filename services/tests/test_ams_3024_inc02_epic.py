"""#3024 (spec ams-inc-02-1-aegis AD-27) — INC-02.1 / INC-02.2 hand WF-W1-02 an Epic picked by
keyword from ``ams_w4_inc_02_epic_rules``: first row that matches wins (keywords of the ticket title +
description, then the conclusion, then the use case's default row).

Offline, no DB: the pack's own derivations, the golden's resolved hand-offs and W1-02's own Epic
rule. Red when reverted: the table, the two derivations, ``epic`` on the two hand-offs.
"""
from __future__ import annotations

import re

import pytest

from services.runtime.executor import _resolve_value
from services.runtime.specs.expr_text import _MAX_REGEX_PATTERN, _regex_match
from services.runtime.workforce_seed import load_pack
from services.tests._golden_fake_engine import compile_workflows, run_golden
from services.tests._w4_inc022_doubles import doubles
from services.tests.test_ams_2321_inc021_monitor import (
    GOLDEN,
    PACK_ID,
    _derive,
    _golden_runs,
    _steps,
)

TABLE = "ams_w4_inc_02_epic_rules"
GOLDEN_022 = GOLDEN.with_name("wf_ams_inc_02_2.jsonl")


def _rows() -> list[dict]:
    return next(t for t in load_pack(PACK_ID)["tables"] if t["name"] == TABLE)["rows"]


def _wf_steps(workflow_id: str) -> dict[str, dict]:
    wf = next(w for w in load_pack(PACK_ID)["workflows"] if w["id"] == workflow_id)
    return {s["id"]: s for s in wf["definition"]["steps"]}


NOTES = {"INC-02.1": ("wf_ams_inc_02_1", "s08d_ticket_note", "s08e_handoff"),
         "INC-02.2": ("wf_ams_inc_02_2", "s03d_ticket_note", "s03f_handoff")}


def _epic(use_case: str, summary: str, description: str = "", *, check_id: str = "",
          project: str = "FADS") -> str:
    """Only the Epic derivation of the pack's note step, on one ticket."""
    wf, note, _ = NOTES[use_case]
    params = _wf_steps(wf)[note]["params"]
    only = [d for d in params["derivations"] if d["as"] == "handoff_epic"]
    row = {"summary": summary, "description": description, "check_id": check_id,
           "project_key": project, "epic_rules": _rows()}
    return _derive(note, row, {**params, "derivations": only})["handoff_epic"]


@pytest.mark.parametrize("summary,check_id,epic", [
    ("Không thêm được sản phẩm vào giỏ hàng", "payment_error_logged", "FADS-7718"),
    ("Add sản phẩm báo lỗi trên web", "", "FADS-7718"),
    ("Thêm vào giỏ hàng không được", "promo_not_found", "FADS-7718"),
    ("Không add được KM khi thanh toán", "payment_error_logged", "FADS-1920"),
    ("Mã giảm giá / Voucher không áp dụng", "config_ok", "FADS-1920"),
    ("Sai số tiền màn hình thanh toán", "payment_error_logged", "FADS-1868"),
    ("Lỗi hiển thị trên web", "promo_not_found", "FADS-1920"),
    ("Lỗi hiển thị trên web", "promo_not_loaded_on_web", "FADS-1920"),
    ("Lỗi hiển thị trên web", "promo_condition_mismatch", "FADS-1920"),
    # the owner dropped the two extra rows: no Epic of their own
    ("Không click được nút Mua Ngay", "", "FADS-1868"),
    ("Lỗi trả góp trên web", "", "FADS-1868"),
])
def test_inc_02_1_picks_the_epic_by_keyword_then_conclusion_then_default(summary, check_id, epic):
    assert _epic("INC-02.1", summary, check_id=check_id) == epic


@pytest.mark.parametrize("summary,epic", [
    ("Trang detail thiếu thông tin sản phẩm", "FADS-4787"),
    ("Thiếu thông tin khuyến mãi ở chi tiết sản phẩm", "FADS-1920"),
    ("CTKM không hiện ở trang sản phẩm", "FADS-1920"),
    ("Lỗi layout trang chi tiết", "FADS-1868"),
    ("Bấm button không được", "FADS-1868"),
    ("Chọn màu không click được", "FADS-1868"),
])
def test_inc_02_2_picks_the_epic_by_keyword_then_default(summary, epic):
    assert _epic("INC-02.2", summary) == epic


def test_the_description_counts_and_a_link_does_not():
    assert _epic("INC-02.1", "Lỗi web", "Khách không thêm được SP vào giỏ.") == "FADS-7718"
    link = "https://fptshop.com.vn/khuyen-mai/iphone?km=1 [xem|https://fptshop.com.vn/voucher]"
    assert _epic("INC-02.1", "Lỗi web", link) == "FADS-1868"


@pytest.mark.parametrize("use_case", sorted(NOTES))
def test_a_project_without_rows_gets_no_epic(use_case):
    assert _epic(use_case, "Lỗi khuyến mãi", project="TADS") == ""


def test_every_row_is_usable_and_each_use_case_ends_with_its_default():
    rows = _rows()
    for row in rows:
        assert re.fullmatch(r"FADS-[0-9]+", row["epic"]) and row["epic_name"], row
        # a pattern over the engine's cap matches nothing, silently
        assert len(row["pattern"]) <= _MAX_REGEX_PATTERN, row
        re.compile(row["pattern"])
    for use_case in NOTES:
        own = [r for r in rows if r["use_case"] == use_case]
        defaults = [r for r in own if not r["pattern"] and not r["conclusion"]]
        assert defaults == own[-1:], use_case
    assert _regex_match("khong them duoc san pham", rows[0]["pattern"])


@pytest.mark.parametrize("use_case", sorted(NOTES))
def test_the_steps_read_the_ticket_and_the_table_and_hand_the_epic_on(use_case):
    wf, note, handoff = NOTES[use_case]
    steps = _wf_steps(wf)
    row = steps[note]["inputs"]["rows"][0]
    assert (row["summary"], row["description"], row["epic_rules"]) == (
        "${s00a_jira_get_issue.summary?}", "${s00a_jira_get_issue.description?}",
        "${table." + TABLE + "}")
    params = steps[handoff]["params"]
    assert params["handoff_inputs"]["epic"] == "${%s.rows_derived.0.handoff_epic}" % note
    assert "epic" in params["business_keys"]


def _w1_02_writes(epic: str) -> bool:
    """W1-02's own ``epic_ok`` on a conclusion run whose Epic Link field is editable."""
    pack = load_pack("ams-w1-ticket-coordination")
    wf = next(w for w in pack["workflows"] if w["id"] == "wf_ams_w1_02")
    params = next(s for s in wf["definition"]["steps"] if s["id"] == "s02e_transform")["params"]
    only = [d for d in params["derivations"] if d["as"] == "epic_ok"]
    return bool(_derive("", {"epic": epic, "ef": ["customfield_10101"], "monitor_only_on": False},
                        {**params, "derivations": only})["epic_ok"])


def test_every_epic_of_the_table_is_one_w1_02_writes():
    assert all(_w1_02_writes(r["epic"]) for r in _rows())


def test_the_golden_hand_offs_of_inc_02_1_carry_an_epic_of_the_table(tmp_path):
    epics = {r["epic"] for r in _rows() if r["use_case"] == "INC-02.1"}
    sent = [_resolve_value(steps["s08e_handoff"]["inputs"], vars_)["inputs"]["epic"]
            for vars_, steps, _ in _golden_runs(tmp_path)
            if vars_.get("s08e_handoff", {}).get("target_workflow")]
    assert sent and set(sent) <= epics


def test_the_golden_hand_offs_of_inc_02_2_carry_an_epic_of_the_table(tmp_path, monkeypatch):
    epics = {r["epic"] for r in _rows() if r["use_case"] == "INC-02.2"}
    code, _scores, engine = run_golden(
        GOLDEN_022, tmp_path, compile_workflows(load_pack(PACK_ID), "fptshop"), tenant="fptshop",
        **doubles(monkeypatch, "wf_ams_inc_02_2"))
    assert code == 0
    sent = []
    for state in engine._state.values():
        compiled, vars_ = state["compiled"], state["vars"]
        if compiled.canonical.split(".")[0] != "wf_ams_inc_02_2":
            continue
        if vars_.get("s03f_handoff", {}).get("target_workflow"):
            step = next(x for x in compiled.definition["steps"] if x["id"] == "s03f_handoff")
            sent.append(_resolve_value(step["inputs"], vars_)["inputs"]["epic"])
    assert sent and set(sent) <= epics
