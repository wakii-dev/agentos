"""#3024 (spec ams-inc-02-1-aegis AD-27) — INC-02.1 / INC-02.2 hand WF-W1-02 an Epic picked by
keyword from ``ams_w4_inc_02_epic_rules``: first row that matches wins (keywords of the ticket title +
description, then the conclusion, then the use case's default row).

Offline, no DB: the pack's own derivations, the golden's resolved hand-offs and W1-02's own Epic
rule. Red when reverted: the table, the two derivations, ``epic`` on the two hand-offs.
"""
from __future__ import annotations

import json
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
# the Epic each golden case hands on (review P2: a value, not «one of the table»)
EPICS_021: dict[str, str] = {
    "inc021_link_without_sku_promo_for_another_sku": "FADS-1920",
    "inc021_payment_error_logged": "FADS-1868",
    "inc021_promo_condition_mismatch": "FADS-1920",
    "inc021_promo_not_found": "FADS-1920",
    "inc021_promo_not_found_with_pl_input": "FADS-1920",
    "inc021_promo_not_loaded_on_web": "FADS-1920",
    "inc021_promo_shown_for_another_sku": "FADS-1920",
    "inc021_order_only_amount_mismatch": "FADS-1868",
    "inc021_product_promo_order_mismatch_promo_read_failed": "FADS-1920",
    # #3204: web_display_mismatch takes the 02.1 default (no new row); a sure conclusion keeps its own Epic
    "inc021_display_claim_only_cod": "FADS-1868",
    "inc021_display_claim_label_only_deposit": "FADS-1868",
    "inc021_display_image_cod": "FADS-1868",
    "inc021_display_image_vision_value_not_in_comment": "FADS-1868",
    "inc021_display_image_dep_label": "FADS-1868",
    "inc021_display_claim_and_image_image_wins": "FADS-1868",
    "inc021_display_promo_ok_claim": "FADS-1920",
    "inc021_display_promo_wrong_claim_secondary": "FADS-1920",
    "inc021_display_paid_mismatch_claim_secondary": "FADS-1868",
}


def _rows() -> list[dict]:
    return next(t for t in load_pack(PACK_ID)["tables"] if t["name"] == TABLE)["rows"]


def _wf_steps(workflow_id: str) -> dict[str, dict]:
    wf = next(w for w in load_pack(PACK_ID)["workflows"] if w["id"] == workflow_id)
    return {s["id"]: s for s in wf["definition"]["steps"]}


NOTES = {"INC-02.1": ("wf_ams_inc_02_1", "s08d_ticket_note", "s08e_handoff"),
         "INC-02.2": ("wf_ams_inc_02_2", "s03d_ticket_note", "s03f_handoff")}


def _epic(use_case: str, summary: str, description: str = "", *, check_id: str = "",
          project: str = "FADS") -> str:
    """Only the Epic derivations of the pack's note step, on one ticket."""
    wf, note, _ = NOTES[use_case]
    params = _wf_steps(wf)[note]["params"]
    only = [d for d in params["derivations"] if d["as"] in ("title_epic", "handoff_epic")]
    row = {"summary": summary, "description": description, "check_id": check_id,
           "project_key": project, "epic_rules": _rows()}
    return _derive(note, row, {**params, "derivations": only})["handoff_epic"]


@pytest.mark.parametrize("summary,check_id,epic", [
    ("Không thêm được sản phẩm vào giỏ hàng", "payment_error_logged", "FADS-7718"),
    ("Không add được sản phẩm vào giỏ hàng", "", "FADS-7718"),
    ("Không add được máy vào giỏ", "", "FADS-7718"),
    ("Không thêm được SP.", "", "FADS-7718"),
    ("Add sản phẩm báo lỗi trên web", "", "FADS-7718"),
    ("Thêm vào giỏ hàng không được", "promo_not_found", "FADS-7718"),
    ("Không add dc sản phẩm vào giỏ", "", "FADS-7718"),
    ("Ko thêm đc sp vào giỏ", "", "FADS-7718"),
    ("Không thêm được phụ kiện vào giỏ", "", "FADS-7718"),
    ("Không cho thêm sản phẩm vào giỏ", "", "FADS-7718"),
    ("Chưa thêm được sản phẩm vào giỏ", "", "FADS-7718"),
    ("Thêm sp vào giỏ không thành công", "", "FADS-7718"),
    ("Lỗi thêm giỏ hàng", "", "FADS-7718"),
    # a promotion problem that merely mentions the cart is a promotion problem (review P1-2)
    ("Không add được KM khi thanh toán", "payment_error_logged", "FADS-1920"),
    ("Không có KM khi thêm sản phẩm vào giỏ", "", "FADS-1920"),
    ("Thêm sản phẩm vào giỏ hàng nhưng không có KM", "", "FADS-1920"),
    ("Lỗi khuyến mãi khi thêm vào giỏ", "", "FADS-1920"),
    ("Mã giảm giá / Voucher không áp dụng", "config_ok", "FADS-1920"),
    # «thêm» in passing is not «không thêm được vào giỏ»
    ("Xem thêm sản phẩm không hiển thị", "", "FADS-1868"),
    ("Lỗi khi xem thêm sản phẩm", "", "FADS-1868"),
    ("Chưa thêm sản phẩm vào giỏ nhưng thanh toán lỗi", "payment_error_logged", "FADS-1868"),
    ("Không thêm được gió điều hoà", "", "FADS-1868"),
    ("Giao hàng 5 km bị tính phí", "", "FADS-1868"),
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
    ("Bấm button không phản hồi", "FADS-1868"),
    ("Chọn màu không click được", "FADS-1868"),
])
def test_inc_02_2_picks_the_epic_by_keyword_then_default(summary, epic):
    assert _epic("INC-02.2", summary) == epic


def test_the_title_is_read_before_the_description():
    assert _epic("INC-02.1", "Không thêm được sản phẩm vào giỏ",
                 "Kèm mã khuyến mãi KM-1.") == "FADS-7718"
    assert _epic("INC-02.1", "Lỗi web", "Khách không thêm được SP vào giỏ.") == "FADS-7718"
    assert _epic("INC-02.2", "Lỗi layout", "Có khuyến mãi") == "FADS-1868"


@pytest.mark.parametrize("log", ["dong log\n" * 3000, "\n" * 20000, "a " * 20000, "…" * 20000],
                         ids=["lines", "blank-lines", "words", "nfkd-grows"])
def test_a_long_description_neither_fails_the_step_nor_loses_the_keywords(log):
    """Each field is cut before the word split: the engine stops a comprehension at 5 000 items
    and its regex answers False over 10 000 characters."""
    assert _epic("INC-02.1", "Lỗi web", "Không áp được khuyến mãi.\n" + log) == "FADS-1920"
    assert _epic("INC-02.1", "Lỗi khuyến mãi", log) == "FADS-1920"
    assert _epic("INC-02.2", "Lỗi web", "Sai layout.\n" + log) == "FADS-1868"


def test_a_link_does_not_count():
    link = ("https://fptshop.com.vn/khuyen-mai/iphone?km=1 [xem|https://fptshop.com.vn/voucher] "
            "fptshop.com.vn/khuyen-mai?km=1")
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
    add = next(r for r in rows if r["epic"] == "FADS-7718")
    assert _regex_match("khong them duoc san pham", add["pattern"])
    assert [r["epic"] for r in rows[:3]] == ["FADS-1920", "FADS-7718", "FADS-7718"]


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
    # no ticket text in the step's output: the inputs are blanked, only Epic codes are derived
    derived = {d["as"]: d["expr"] for d in steps[note]["params"]["derivations"]}
    assert [derived[c] for c in ("summary", "description", "epic_rules")] == ["None"] * 3
    assert {c for c, e in derived.items() if "col['summary']" in e or "col['description']" in e} == {
        "title_epic", "handoff_epic"}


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


def test_the_golden_hand_offs_of_inc_02_1_carry_the_epic_of_each_case(tmp_path):
    sent = {case["id"]: _resolve_value(steps["s08e_handoff"]["inputs"], vars_)["inputs"]["epic"]
            for vars_, steps, case in _golden_runs(tmp_path)
            if vars_.get("s08e_handoff", {}).get("target_workflow")}
    assert sent == EPICS_021


def test_the_golden_hand_offs_of_inc_02_2_carry_the_epic_of_each_case(tmp_path, monkeypatch):
    code, _scores, engine = run_golden(
        GOLDEN_022, tmp_path, compile_workflows(load_pack(PACK_ID), "fptshop"), tenant="fptshop",
        **doubles(monkeypatch, "wf_ams_inc_02_2"))
    assert code == 0
    cases = {c["trigger"]["inputs"]["issue_key"]: c["id"]
             for c in map(json.loads, GOLDEN_022.read_text("utf-8").splitlines()[1:])}
    sent = {}
    for state in engine._state.values():
        compiled, vars_ = state["compiled"], state["vars"]
        if compiled.canonical.split(".")[0] != "wf_ams_inc_02_2":
            continue
        if vars_.get("s03f_handoff", {}).get("target_workflow"):
            step = next(x for x in compiled.definition["steps"] if x["id"] == "s03f_handoff")
            sent[cases[vars_["issue_key"]]] = _resolve_value(step["inputs"], vars_)["inputs"]["epic"]
    # no golden ticket of INC-02.2 names a promotion or a UI fault: all 46 hand-offs take the default
    assert len(sent) == 46 and sent == dict.fromkeys(sent, "FADS-4787")
