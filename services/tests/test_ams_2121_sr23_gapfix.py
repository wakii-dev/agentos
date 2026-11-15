"""#2121 (spec ams-sr-23-ict-order-checks AD-15) — gaps of SR-23.2 / SR-23.3 against the AMS sheet of 15/11.

Each test is red when its fix is removed (measured, see the stage handoff):

* B1 — the «đủ thông tin» gate (table ``ams_ticket_required_fields``, ONE source for SR-23.2 and
  SR-23.3) reads the CONTENT of a field, not only its label: an empty «Mã user thao tác:» is
  missing, «Nhân viên 106119 thao tác» / «Mong muốn kiểm tra lại» are present, a bare date
  («Mã đơn 31/12») is not an application time, a promotion NAME counts as much as its code.
* B2 — ONE definition of «đơn đã hoàn tất» / «đã chốt» (table ``ams_oms_order_status``) read by
  both workflows; no status constant is left inside an expression.
* B5 — the SR-23.2 evidence image carries the name and the applied time of each promotion on the
  order (from ``s02g_code_table``, no new source).
* A3 — WF-W1-02 with PL ICT1 (project FADS) assigns VanLTB8 from ``ams_assignee_by_pl`` and writes
  Jira only after the approval card.

Offline: the real ``derive_column`` op / the fake engine, no DB.
"""
from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services/runtime/workforce_seed/packs"
W2 = PACKS / "ams-w2-order-payment-investigation.json"
W1 = PACKS / "ams-w1-ticket-coordination.json"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
SR232, SR233 = "wf_ams_sr_23_2", "wf_ams_sr_23_3"


def _pack(path: Path = W2) -> dict:
    return json.loads(path.read_text("utf-8"))


def _table(name: str, path: Path = W2) -> dict:
    return next(t for t in _pack(path)["tables"] if t["name"] == name)


def _steps(wf_id: str) -> dict[str, dict]:
    wf = next(w for w in _pack()["workflows"] if w["id"] == wf_id)
    return {s["id"]: s for s in wf["definition"]["steps"]}


def _derive(wf_id: str, step: str, rows: list[dict]) -> list[dict]:
    """The step's derivations on ``rows`` through the real ``derive_column`` op."""
    import pandas as pd

    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    out = asyncio.run(derive_column.execute(_steps(wf_id)[step]["params"], pd.DataFrame(rows),
                                            OpContext(expr=ExprEngine())))
    return out.to_dict("records")


# --------------------------------------------------------------------------------- B1
ORDER = "ICT-MOCK-0201"
USER_OK = "Mã user thao tác: NV-MOCK-011."
GOAL_OK = "Mong muốn: xác nhận KM áp đúng điều kiện."
TIME_OK = "Áp lúc 10:02 ngày 04/11/2026."
PROMO_OK = "Mã CTKM: KM-MOCK-01."
INVOICE_OK = "Thông tin hoá đơn điện tử: chưa thấy trên hệ thống."
M_USER, M_GOAL = "mã user thao tác", "mong muốn"
M_PROMO, M_TIME = "mã / tên cơ cấu khuyến mãi", "thời gian áp dụng"
M_PROMO_SEEN = " (ticket có nhắc nhưng chưa đọc được mã)"  # the label is there, no code / name follows
M_TIME3, M_USER3 = "thời gian tạo, hoàn tất đơn hàng", "mã user thao tác tạo / hoàn tất đơn"


def _facts(wf_id: str, text: str) -> dict:
    row = {"summary": "Kiểm tra (mẫu)", "description": text, "order_code": ORDER, "goal": "",
           "required": _table("ams_ticket_required_fields")["rows"], "ticket_error": ""}
    row |= {"expected": ""} if wf_id == SR232 else {"exp_no": "", "exp_date": ""}
    return _derive(wf_id, "s00b_ticket_facts", [row])[0]


def _missing(wf_id: str, text: str) -> list[str]:
    return list(_facts(wf_id, text)["missing"])


# every wrong example of the gap report §2.2, plus the real positives, per use case
CASES_232 = [
    # (id, ticket text, missing)
    ("user_label_without_a_code", f"{PROMO_OK} {TIME_OK} {GOAL_OK}\nMã user thao tác:\nXin cảm ơn.", [M_USER]),
    ("user_other_wording", f"Nhân viên 106119 thao tác. {PROMO_OK} {TIME_OK} {GOAL_OK}", []),
    ("user_nv_wording", f"NV 106119 thao tác. {PROMO_OK} {TIME_OK} {GOAL_OK}", []),
    ("user_without_digit_is_not_a_code", f"Mã user thao tác: khuyentb. {PROMO_OK} {TIME_OK} {GOAL_OK}", [M_USER]),
    ("goal_without_colon", f"{USER_OK} {PROMO_OK} {TIME_OK} Mong muốn kiểm tra lại điều kiện KM.", []),
    ("goal_label_without_text", f"{USER_OK} {PROMO_OK} {TIME_OK}\nMong muốn:\nXin cảm ơn.", [M_GOAL]),
    ("goal_asked_with_de_nghi", f"{USER_OK} {PROMO_OK} {TIME_OK} Đề nghị kiểm tra điều kiện áp dụng.", []),
    ("bare_date_is_not_a_time", f"Mã đơn {ORDER} 31/12. {USER_OK} {PROMO_OK} {GOAL_OK}", [M_TIME]),
    ("time_next_to_keyword", f"{USER_OK} {PROMO_OK} Thời gian áp dụng 10/11/2026. {GOAL_OK}", []),
    ("promotion_name_without_a_code", f"{USER_OK} Chương trình KM: Giảm giá hè. {TIME_OK} {GOAL_OK}", []),
    ("promotion_label_without_a_name", f"{USER_OK} CTKM: . {TIME_OK} {GOAL_OK}", [M_PROMO + M_PROMO_SEEN]),
    ("promotion_not_stated_at_all", f"{USER_OK} {TIME_OK} {GOAL_OK}", [M_PROMO]),
    ("everything_in_other_words", "NV 106119 thao tác. Cơ cấu khuyến mãi - Giảm giá hè. Thời gian áp dụng 10:02 04/11/2026. "
                                  "Nhờ kiểm tra điều kiện giúp.", []),
]
CASES_233 = [
    ("user_label_without_a_code", f"Đơn tạo lúc 10:00 ngày 04/11/2026. {INVOICE_OK} {GOAL_OK}\nMã user thao tác:\nXin cảm ơn.", [M_USER3]),
    ("user_other_wording", f"Đơn tạo lúc 10:00 ngày 04/11/2026. {INVOICE_OK} Nhân viên 106119 thao tác. {GOAL_OK}", []),
    ("goal_without_colon", f"Đơn tạo lúc 10:00 ngày 04/11/2026. {INVOICE_OK} {USER_OK} Mong muốn kiểm tra lại.", []),
    ("goal_label_without_text", f"Đơn tạo lúc 10:00 ngày 04/11/2026. {INVOICE_OK} {USER_OK}\nMong muốn:\nXin cảm ơn.", ["mong muốn"]),
    ("bare_date_is_not_a_time", f"Mã đơn {ORDER} 31/12. {INVOICE_OK} {USER_OK} {GOAL_OK}", [M_TIME3]),
    ("completion_time_next_to_keyword", f"Hoàn tất 04/11/2026 10:30. {INVOICE_OK} {USER_OK} {GOAL_OK}", []),
]


GATE_CASES = [(SR232, *c) for c in CASES_232] + [(SR233, *c) for c in CASES_233]


@pytest.mark.parametrize(("wf_id", "case_id", "text", "missing"), GATE_CASES,
                         ids=[f"{w[-3:]}-{c[0]}" for w, *c in GATE_CASES])
def test_b1_the_gate_reads_the_content_of_each_field(wf_id, case_id, text, missing):
    assert _missing(wf_id, text) == missing


@pytest.mark.parametrize("wf_id", [SR232, SR233])
def test_b1_complete_is_exactly_no_missing_item(wf_id):
    text = f"{USER_OK} {PROMO_OK} {TIME_OK} {GOAL_OK} Đơn tạo lúc 10:00 {INVOICE_OK}"
    done = _facts(wf_id, text)
    assert (done["complete"], list(done["missing"])) == (1, [])
    empty = _facts(wf_id, "Kiểm tra giúp đơn này")
    assert empty["complete"] == 0 and len(empty["missing"]) >= 3


def test_b1_one_table_feeds_both_workflows_and_every_pattern_fits_the_expression_cap():
    from services.runtime.specs.expr_text import _MAX_REGEX_PATTERN

    table = _table("ams_ticket_required_fields")
    assert table["version"] == "1.2.0"
    assert {r["use_case"] for r in table["rows"]} == {"SR-23.2", "SR-23.3"}
    for sid in ("s00b_ticket_facts",):
        for wf_id in (SR232, SR233):
            assert "${table.ams_ticket_required_fields}" in json.dumps(_steps(wf_id)[sid]["inputs"])
    for r in table["rows"]:
        assert len(r["pattern"]) <= _MAX_REGEX_PATTERN, r  # an over-cap pattern answers False silently
        re.compile(r["pattern"])
    # a field the step computes itself (a promotion CODE read from the text) keeps no pattern of its own
    # beyond the NAME fallback: the name alternative is the only way a code-less ticket passes
    promo = next(r for r in table["rows"] if r["field"] == "promo_code")
    assert promo["pattern"]


# --------------------------------------------------------------------------------- B2
STATUS_TABLE_ROWS = {
    "1": ("Confirmed", 0, 0), "2": ("Cancel", 0, 1), "3": ("FullReturn", 1, 1),
    "4": ("Completed", 1, 1), "5": ("PartialReturn", 1, 1), "6": ("FinishDeposit", 0, 0),
}


def _order_row(wf_id: str, code) -> dict:
    row = {"lookup": [{"order_code": ORDER}], "order_code": ORDER, "error": "", "found_code": ORDER,
           "order_status": f"S{code}", "order_status_code": code, "created": "2026-11-04T03:00:00.000Z",
           "modified": "2026-11-04T04:00:00.000Z", "commit": "2026-11-04T03:05:00.000Z", "created_by": "NV-1",
           "err_labels": [], "source": "x", "status_table": _table("ams_oms_order_status")["rows"]}
    if wf_id == SR232:
        row |= {"promotions": [], "asked": [], "total_bill": 1}
    else:
        row |= {"modified_by": "NV-2"}
    return row


def _order(wf_id: str, code) -> dict:
    return _derive(wf_id, "s01b_order_facts", [_order_row(wf_id, code)])[0]


def test_b2_the_status_table_is_the_one_source_with_its_provenance():
    table = _table("ams_oms_order_status")
    assert table["version"] == "1.0.0"
    assert [c["name"] for c in table["columns"]] == ["code", "name", "completed", "final"]
    assert {r["code"]: (r["name"], r["completed"], r["final"]) for r in table["rows"]} == STATUS_TABLE_ROWS
    # the source is written verbatim and the unverified part is said, not hidden
    assert "order-status.enum.ts:159" in table["description"] and "order-button.enum.ts:6-7" in table["description"]
    assert "Chưa xác minh" in table["description"]


def test_b2_both_workflows_read_it_and_no_status_constant_is_left_in_an_expression():
    for wf_id in (SR232, SR233):
        step = _steps(wf_id)["s01b_order_facts"]
        assert "${table.ams_oms_order_status}" in json.dumps(step["inputs"])
        for d in step["params"]["derivations"]:
            assert not re.search(r"order_status_code'\]\)?\s*(==|in\b|!=)", d["expr"]), (wf_id, d["as"])
            assert not re.search(r"\[\s*'[1-6]'\s*(,\s*'[1-6]'\s*)*\]", d["expr"]), (wf_id, d["as"])
    readers = {w["id"] for w in _pack()["workflows"] for s in w["definition"]["steps"]
               if "${table.ams_oms_order_status}" in json.dumps(s.get("inputs"))}
    assert readers == {SR232, SR233}


@pytest.mark.parametrize("code", [1, 2, 3, 4, 5, 6, 7, None])
def test_b2_one_definition_of_completed_and_final_for_both_workflows(code):
    name, completed, final = STATUS_TABLE_ROWS.get(str(code), ("", 0, 0))
    got = {wf_id: _order(wf_id, code) for wf_id in (SR232, SR233)}
    for wf_id, row in got.items():
        assert (row["completed"], row["final"]) == (completed, final), (wf_id, code)
    # the same sentence in both workflows — the old pack said «đã hoàn tất» for 4 only while SR-23.3 counted 3 / 4 / 5
    assert got[SR232]["completion_text"] == got[SR233]["completion_text"]
    text = got[SR232]["completion_text"]
    if completed:
        assert text.startswith(f"đã hoàn tất (trạng thái S{code})")
    elif str(code) in ("1", "6"):
        assert text == f"chưa hoàn tất (trạng thái S{code})"
    else:
        assert text.startswith(f"trạng thái S{code}, hệ thống không lưu giờ hoàn tất riêng")


def test_b2_an_order_that_was_not_read_is_never_completed():
    row = _order_row(SR233, 4) | {"found_code": "", "error": "status: 503"}
    got = _derive(SR233, "s01b_order_facts", [row])[0]
    assert (got["order_found"], got["completed"]) == (0, 0)


# --------------------------------------------------------------------------------- B5
def test_b5_the_evidence_image_carries_the_promotion_names_and_applied_times():
    steps = _steps(SR232)
    check, image = steps["s02h_check"], steps["s03c_evidence"]
    assert "${s02g_code_table.rows_templated?}" in json.dumps(check["inputs"])  # the existing source, nothing new
    assert "s02g_code_table" in check["depends_on"]
    derived = {d["as"] for d in check["params"]["derivations"]}
    assert "order_promos_detail_text" in derived
    info = {i["from"]: i["label"] for i in image["params"]["info"]}
    assert info["order_promos_text"] == "KM trên đơn"
    assert info["order_promos_detail_text"] == "CTKM trên đơn: tên, giờ áp"


def test_b5_the_detail_line_lists_only_the_codes_on_the_order():
    code_table = [
        {"code": "KM-1", "name": "Giảm 10%", "on_order": "có", "applied_vn": "04/11/2026 10:02"},
        {"code": "KM-2", "name": "Quà", "on_order": "không được áp", "applied_vn": "–"},
        {"code": "KM-3", "name": "", "on_order": "có", "applied_vn": "–"},
    ]
    row = {"use_case": "SR-23.2", "project": "FADS", "order_code": ORDER, "code_valid": 1, "complete": 1,
           "order_found": 1, "promo_count": 3, "missing_final": 0, "open": 0, "not_met": 0, "unread": 0,
           "status_text": "x", "created_vn": "x", "commit_vn": "x", "created_by_text": "x",
           "order_codes": ["KM-1", "KM-3"], "people": [], "code_table": code_table}
    got = _derive(SR232, "s02h_check", [row])[0]["order_promos_detail_text"]
    assert got == ("KM-1 – Giảm 10% (giờ áp trên đơn: 04/11/2026 10:02); "
                   "KM-3 – chưa có tên (giờ áp trên đơn: –)")
    assert _derive(SR232, "s02h_check", [row | {"code_table": None}])[0]["order_promos_detail_text"] == "không có"


# --------------------------------------------------------------------------------- goldens
def _cases(workflow: str) -> dict[str, dict]:
    rows = (GOLDEN / f"{workflow}.jsonl").read_text("utf-8").splitlines()[1:]
    return {c["id"]: c for c in map(json.loads, rows)}


def test_the_new_gate_cases_are_pinned_in_the_goldens():
    assert {"q_user_label_without_a_code", "q_employee_wording_counts_as_user", "q_goal_without_colon",
            "q_goal_label_without_text", "q_bare_date_is_not_a_time",
            "q_promotion_name_without_a_code"} <= set(_cases(SR232))
    assert {"q_user_label_without_a_code", "q_employee_wording_counts_as_user", "q_goal_label_without_text",
            "q_bare_date_is_not_a_time"} <= set(_cases(SR233))


def test_the_promotion_detail_line_is_pinned_in_the_goldens():
    key = "outputs.s02h_check.rows_derived.0.order_promos_detail_text"
    pinned = {cid: c["expect"]["decisions"][key] for cid, c in _cases(SR232).items()
              if key in c["expect"]["decisions"]}
    assert pinned["c_conditions_met_code_from_ticket_text"] == (
        "KM-MOCK-01 – Khuyến mãi KM-MOCK-01 (giờ áp trên đơn: 04/11/2026 10:02)")
    assert pinned["e2_code_not_on_cancelled_order"] == "không có"


# --------------------------------------------------------------------------------- A3: WF-W1-02 ICT1 ⇒ VanLTB8
def test_a3_the_w1_table_maps_fads_ict1_to_vanltb8():
    rows = [r for r in _table("ams_assignee_by_pl", W1)["rows"] if r["project"] == "FADS" and r["pl"] == "ICT1"]
    assert [r["assignee"] for r in rows] == ["VanLTB8"]


def test_a3_the_w1_02_golden_has_the_ict1_case_with_the_write_after_the_approval():
    case = _cases("wf_ams_w1_02")["ict1_assigns_vanltb8_write_only_after_approval"]
    assert case["trigger"]["inputs"]["project_key"] == "FADS" and case["trigger"]["inputs"]["pl"] == "ICT1"
    assert "assignee_team" not in case["trigger"]["inputs"]  # the PL row decides, not a team row
    d = case["expect"]["decisions"]
    assert d["outputs.s02e_transform.rows_derived.0.fields"]["assignee"] == {"name": "VanLTB8"}
    assert d["outputs.s02f_assignee_line.rows_derived.0.assignee_written"] == "VanLTB8"
    assert d["writes_before_approval"] == 0 and d["human_approvals"] == 1
    assert case["approvals"] == [{"step_id": "s05_approval", "decision": "approved", "as_user": "approver"}]
