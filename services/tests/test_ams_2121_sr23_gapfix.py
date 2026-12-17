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
SR231, SR232, SR233 = "wf_ams_sr_23_1", "wf_ams_sr_23_2", "wf_ams_sr_23_3"  # SR-23.1 joined in #2126
SR222 = "wf_ams_sr_22_2"  # SR-22.2 (#2090) reads the same OMS status table


def _pack(path: Path = W2) -> dict:
    return json.loads(path.read_text("utf-8"))


def _table(name: str, path: Path = W2) -> dict:
    # #2333: the required-data table ams_required_fields is pack W1's (read by name from W2)
    tables = _pack(path)["tables"] + (_pack(W1)["tables"] if path == W2 else [])
    return next(t for t in tables if t["name"] == name)


def _steps(wf_id: str) -> dict[str, dict]:
    wf = next(w for w in _pack()["workflows"] if w["id"] == wf_id)
    return {s["id"]: s for s in wf["definition"]["steps"]}


def _derive(wf_id: str, step: str, rows: list[dict]) -> list[dict]:
    """The step's derivations on ``rows`` through the real ``derive_column`` op. #2333: a
    ``s00b_ticket_facts`` row that still carries ``required`` is first evaluated by the shared
    gate ``s00r_required`` (the W1-01 skill), whose rules / present s00b then reads."""
    import pandas as pd

    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    if step == "s00b_ticket_facts":
        rows = [_with_gate(wf_id, r) for r in rows]
        if wf_id == SR232:  # #2523: SR-23.2 s00b reads the ticket's Monitor (a row may still override it)
            rows = [{"monitor_email": "monitor.mau23@mock.example", **r} for r in rows]
    out = asyncio.run(derive_column.execute(_steps(wf_id)[step]["params"], pd.DataFrame(rows),
                                            OpContext(expr=ExprEngine())))
    return out.to_dict("records")


def _text_exprs(wf_id: str) -> dict[str, str]:
    """#2333 (delta review): THE ticket text of a SR-22/23 workflow is built by its gate
    ``s00r_required`` (the shared skill); s00b only reads the gate's ``text`` / ``key``."""
    from services.tests._pack_step_params import effective_step

    gate = effective_step(_steps(wf_id)["s00r_required"])
    ds = {d["as"]: d["expr"] for d in gate["resolved_spec"]["operations"][-1]["params"]["derivations"]}
    s00b = _steps(wf_id)["s00b_ticket_facts"]
    row = s00b["inputs"]["rows"][0]
    assert row["text"] == "${s00r_required.rows_derived.0.text}", wf_id
    other = "ticket_raw" if wf_id == SR231 else "key"
    assert row[other] == f"${{s00r_required.rows_derived.0.{other}}}", wf_id
    assert not {"ticket_raw", "ticket_lines", "text", "key"} & {
        d["as"] for d in s00b["params"]["derivations"]}, wf_id  # no second text builder
    return {n: ds[n] for n in ("ticket_raw", "ticket_lines", "text", "key")}


def _with_gate(wf_id: str, row: dict) -> dict:
    """#2333 (review P1 + delta): Bước 4.1 as the workflow runs it — ``s00p_chat_inputs`` (the
    chat inputs' validity filter, when the workflow has one), then ``s00r_required``
    (``ams_ticket_required_check``, the same skill and table as W1-01 ``s03r_required``, which
    also builds THE normalised ticket text), then s00b reads the gate's text / key / rules."""
    if "required" not in row:
        return row
    import pandas as pd

    from services.runtime.executor import _resolve_value
    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine
    from services.tests._pack_step_params import effective_step

    def run(step: dict, one: dict) -> dict:
        out = asyncio.run(derive_column.execute(step["params"], pd.DataFrame([one]),
                                                OpContext(expr=ExprEngine())))
        return out.iloc[0].to_dict()

    steps = _steps(wf_id)
    vars_ = {"s00a_jira_get_issue": {"summary": row.get("summary"),
                                     "description": row.get("description"),
                                     "comments": row.get("comments") or [], "attachments": []},
             "s00r_required_agent_comments": {"rows": []},
             "requester_goal": row.get("goal"), "expected_promotion_code": row.get("expected"),
             "expected_invoice_number": row.get("exp_no"),
             "expected_invoice_date": row.get("exp_date"), "order_code": row.get("order_code")}
    chat = {}
    if "s00p_chat_inputs" in steps:
        pre = steps["s00p_chat_inputs"]
        chat = run(pre, _resolve_value(pre["inputs"]["rows"][0], vars_))
        vars_["s00p_chat_inputs"] = {"rows_derived": [chat]}
    if "s00l_line_values" in steps:
        pre = steps["s00l_line_values"]
        raw = _resolve_value({**pre["inputs"]["rows"][0], "required": None}, vars_)
        vars_["s00l_line_values"] = {"rows_derived": [run(pre, dict(raw, required=row["required"]))]}
    if "s00g_order_guard" in steps:
        guard = steps["s00g_order_guard"]
        evidence = next(t["rows"] for t in json.loads((PACKS / "ams-w1-ticket-coordination.json").read_text("utf-8"))["tables"]
                        if t["name"] == "ams_line_evidence")
        raw = _resolve_value({**guard["inputs"]["rows"][0], "evidence": None}, vars_)
        vars_["s00g_order_guard"] = {"rows_derived": [run(guard, dict(raw, evidence=evidence))]}
    gate = effective_step(steps["s00r_required"])
    gate_row = _resolve_value({**gate["inputs"]["rows"][0], "required": None}, vars_)
    gate_row["required"] = (vars_["s00l_line_values"]["rows_derived"][0]["required"]
                            if "s00l_line_values" in vars_ else row["required"])
    from services.tests._ams_required_check import required_check

    got = required_check([gate_row])[0]
    if wf_id in (SR231, SR233):
        vars_["s00r_required"] = {"rows_derived": [got]}
        vars_["s00a_jira_get_issue"].update(
            monitor_email=row.get("monitor_email", "monitor.mau23@mock.example"),
            tool_error=row.get("ticket_error"),
        )
        return _resolve_value(steps["s00b_ticket_facts"]["inputs"]["rows"][0], vars_)
    rest = {k: v for k, v in row.items() if k != "required"}
    # #2779: SR-22.2 1.3.0 reads the chat code as ``code_in`` (its ``code`` also weighs the comments)
    code_in = {"code_in": chat["code"]} if "code" in chat else {}
    return rest | chat | code_in | {"text": got["text"], "key": got["key"], "req_rules": got["rules"],
                          "req_present": got["present"]}


# --------------------------------------------------------------------------------- B1
ORDER = "ICT-MOCK-0201"
ORDER_23 = "99001000000000000002101"  # 23 digits: an order code, never a user code
USER_OK = "Mã user thao tác: NV-MOCK-011."
GOAL_OK = "Mong muốn: xác nhận KM áp đúng điều kiện."
TIME_OK = "Áp lúc 10:02 ngày 04/11/2026."
PROMO_OK = "Mã CTKM: KM-MOCK-01."
INVOICE_OK = "Thông tin hoá đơn điện tử: chưa thấy trên hệ thống."
M_USER, M_GOAL = "mã user thao tác", "mong muốn"
M_PROMO, M_TIME = "mã / tên cơ cấu khuyến mãi", "thời gian áp dụng"
M_TIME3, M_USER3 = "thời gian tạo, hoàn tất đơn hàng", "mã user thao tác tạo / hoàn tất đơn"


def _facts(wf_id: str, text: str) -> dict:
    row = {"summary": "Kiểm tra (mẫu)", "description": text, "order_code": ORDER, "goal": "",
           "required": _table("ams_required_fields")["rows"], "ticket_error": ""}
    if wf_id in (SR231, SR233):
        row["order_code"] = None
    row |= {"expected": ""} if wf_id == SR232 else {"exp_no": "", "exp_date": ""}
    return _derive(wf_id, "s00b_ticket_facts", [row])[0]


def _missing(wf_id: str, text: str) -> list[str]:
    return list(_facts(wf_id, text)["missing"])


def _missing_fields(wf_id: str, text: str) -> list[str]:
    if wf_id != SR231:
        return _missing(wf_id, text)
    facts = _facts(wf_id, text)
    return [r["label"] for r, present in zip(facts["rules"], facts["present"], strict=True) if not present]


# every wrong example of the gap report §2.2, plus the real positives, per use case
CASES_232 = [
    # (id, ticket text, missing)
    # #2646 (AMS FB-0022): SR-23.2 no longer asks for «mã user thao tác» — RSA ICT gives the people of each step
    ("user_label_without_a_code", f"{PROMO_OK} {TIME_OK} {GOAL_OK}\nMã user thao tác:\nXin cảm ơn.", []),
    ("no_user_at_all_is_complete", f"{PROMO_OK} {TIME_OK} {GOAL_OK}", []),
    ("user_other_wording", f"Nhân viên 106119 thao tác. {PROMO_OK} {TIME_OK} {GOAL_OK}", []),
    ("user_nv_wording", f"NV 106119 thao tác. {PROMO_OK} {TIME_OK} {GOAL_OK}", []),
    ("user_without_digit_is_not_a_code", f"Mã user thao tác: khuyentb. {PROMO_OK} {TIME_OK} {GOAL_OK}", []),
    # #2505: a 23-digit order code after «user tạo đơn» is the order, not the user (#2132 F-2)
    ("order_code_after_user_tao_don_is_not_a_user", f"Nhờ check user tạo đơn {ORDER_23} lúc 08:05. {PROMO_OK} {TIME_OK} {GOAL_OK}", []),  # #2646: user not asked
    ("goal_without_colon", f"{USER_OK} {PROMO_OK} {TIME_OK} Mong muốn kiểm tra lại điều kiện KM.", []),
    ("goal_label_without_text", f"{USER_OK} {PROMO_OK} {TIME_OK}\nMong muốn:\nXin cảm ơn.", [M_GOAL]),
    ("goal_asked_with_de_nghi", f"{USER_OK} {PROMO_OK} {TIME_OK} Đề nghị kiểm tra điều kiện áp dụng.", []),
    ("bare_date_is_not_a_time", f"Mã đơn {ORDER} 31/12. {USER_OK} {PROMO_OK} {GOAL_OK}", []),  # #3025: SR-23.2 time optional
    ("time_next_to_keyword", f"{USER_OK} {PROMO_OK} Thời gian áp dụng 10/11/2026. {GOAL_OK}", []),
    ("promotion_name_without_a_code", f"{USER_OK} Chương trình KM: Giảm giá hè. {TIME_OK} {GOAL_OK}", []),
    ("promotion_label_without_a_name", f"{USER_OK} CTKM: . {TIME_OK} {GOAL_OK}", [M_PROMO]),
    ("promotion_not_stated_at_all", f"{USER_OK} {TIME_OK} {GOAL_OK}", [M_PROMO]),
    ("everything_in_other_words", "NV 106119 thao tác. Cơ cấu khuyến mãi - Giảm giá hè. Thời gian áp dụng 10:02 04/11/2026. "
                                  "Nhờ kiểm tra điều kiện giúp.", []),
]
T233 = ("Thời gian tạo đơn: 04/11/2026 10:00", INVOICE_OK)
ORDER_LINE_233 = f"Số đơn hàng: {ORDER_23}"
ORDER_MISSING = "mã đơn hàng (20–25 chữ số)"

CASES_233 = [
    ("user_label_without_a_code", "\n".join((ORDER_LINE_233, *T233, GOAL_OK,
                                             "Mã user thao tác:", "Xin cảm ơn.")), [M_USER3]),
    ("user_other_wording", "\n".join((ORDER_LINE_233, *T233, "Nhân viên 106119", GOAL_OK)), []),
    ("goal_without_colon", "\n".join((ORDER_LINE_233, *T233, USER_OK, "Mong muốn kiểm tra lại.")), []),
    ("goal_label_without_text", "\n".join((ORDER_LINE_233, *T233, USER_OK,
                                           "Mong muốn:", "Xin cảm ơn.")), [M_GOAL]),
    ("bare_date_is_not_a_time", "\n".join((ORDER_LINE_233, "31/12", INVOICE_OK, USER_OK, GOAL_OK)), [M_TIME3]),
    ("completion_time_next_to_keyword", "\n".join((ORDER_LINE_233, "Thời gian hoàn tất: 04/11/2026 10:30",
                                                 INVOICE_OK, USER_OK, GOAL_OK)), []),
]


GATE_CASES = [(SR232, *c) for c in CASES_232] + [(SR233, *c) for c in CASES_233]


@pytest.mark.parametrize(("wf_id", "case_id", "text", "missing"), GATE_CASES,
                         ids=[f"{w[-3:]}-{c[0]}" for w, *c in GATE_CASES])
def test_b1_the_gate_reads_the_content_of_each_field(wf_id, case_id, text, missing):
    assert _missing(wf_id, text) == missing


@pytest.mark.parametrize("wf_id", [SR232, SR233])
def test_b1_complete_is_exactly_no_missing_item(wf_id):
    text = f"{USER_OK} {PROMO_OK} {TIME_OK} {GOAL_OK} Đơn tạo lúc 10:00 {INVOICE_OK}"
    if wf_id == SR233:
        text = "\n".join((ORDER_LINE_233, USER_OK, *T233, GOAL_OK))
    done = _facts(wf_id, text)
    assert (done["complete"], list(done["missing"])) == (1, [])
    empty = _facts(wf_id, "Kiểm tra giúp đơn này")
    assert empty["complete"] == 0 and len(empty["missing"]) >= (2 if wf_id == SR232 else 3)  # #3025: SR-23.2 time optional


def test_b1_one_table_feeds_both_workflows_and_every_pattern_fits_the_expression_cap():
    from services.runtime.specs.expr_text import _MAX_REGEX_PATTERN

    table = _table("ams_required_fields")
    assert table["version"] == "1.37.0"  # #2848: 1.21.0 = INC-11.1 ticket_code tier optional (on top of ci 1.20.0, #2681); #2536: 1.5.0 = + INC-24.1 image, order_code; #2171: 1.1.9 = + INC-14.1 order_code, shop; #2488: 1.1.8 = − SR-22.2 user; #2465: W1-01 1.63.0 (SR-04.2 confirm); #2394 fix: ask; #2394: + INC-21.1 shop, print_type; #2333: W1 ams_required_fields 1.0.0 = W2 ams_ticket_required_fields 1.7.0; 1.7.0 (#2333): + column ask, + the W1-01 presence rules and the sheet rows of the Done + Testing use cases; 1.6.0 (#2275): + column source, + the INC-15.1 set; 1.5.0 (#2132): + the SR-22.1 set; 1.4.0 (#2090): + the SR-22.2 set; 1.3.0 (#2126): + the SR-23.1 set
    assert {r["use_case"] for r in table["rows"]} == {"SR-22.1", "SR-22.2", "SR-23.1", "SR-23.2", "SR-23.3", "INC-15.1", "SR-02.1-VAC", "SR-02.2-VAC", "SR-02.3-VAC"} | {  # + SR-22.1 (#2132), INC-15.1 (#2275), SR-02.1 VAC (#2086), SR-02.2 VAC (#2087)
        "INC-01.1", "INC-05.1", "INC-16.1", "INC-16.2", "SR-06.1", "SR-07.1", "SR-08.1", "SR-09.1", "SR-10.1",  # #2333: W1-01 presence rules
        "INC-03.1", "INC-03.2", "INC-07.1", "INC-08.1", "INC-11.1", "INC-14.1", "INC-15.2", "INC-19.1", "INC-21.1", "SR-13.1",  # #2333: sheet rows
        "SR-24.01",  # #2377: sku + shop (W1-01 branch B asks before the use case)
        "SR-04.2",  # #2465: SĐT, khách đồng ý mất quyền lợi, confirm Trưởng bộ phận CSKH
        "SR-05.1",  # #2463: mã shop (bảng KSNH)
        "INC-06.1",  # #2683: mã đơn + ảnh portal NVC (sheet Bước 2.1)
        "SR-17.1",  # #2607: mã shop + khu vực mới (ticket thiếu ⇒ hỏi lại một lần)
        "INC-26.1",  # #2681: SĐT khách, giống dòng SR-13.1 (ticket Incident OTP)
        "SR-22.3", "INC-02.3",  # #2451: SR-22.3 W1 rows (67c0d141); INC-02.3 (#2437, 2bbb2b4b)
        "INC-24.1", "SR-01.1", "SR-01.2", "SR-14.1", "SR-15.1", "SR-18.1", "SR-20.1",
        "SR-03.1", "INC-09.1", "SR-16.1"}  # #3012: SR-16.1 five rows  # #3039: mã đơn + ảnh/clip lỗi (hai dòng như INC-08.1)  # #2837: SR-03.1 VADS rows; #2536: ảnh lỗi + mã đơn ecom 23 số; #2756: SR-20.1 mã đơn, mã SP, số lượng key, xác nhận
    for sid in ("s00r_required",):  # #2333: the shared gate reads the table (s00b no longer)
        for wf_id in (SR231, SR232, SR233):
            assert "${table.ams_required_fields}" in json.dumps(_steps(wf_id)["s00l_line_values" if wf_id == SR233 else sid]["inputs"])
    for r in table["rows"]:
        assert len(r["pattern"]) <= _MAX_REGEX_PATTERN, r  # an over-cap pattern answers False silently
        re.compile(r["pattern"])
    # a field the step computes itself (a promotion CODE read from the text) keeps no pattern of its own
    # beyond the NAME fallback: the name alternative is the only way a code-less ticket passes
    promo = next(r for r in table["rows"] if r["field"] == "promo_code")
    assert promo["pattern"]


# ------------------------------------------------------- B1 after the review of !530 (F-1, F-2)
# The patterns are matched on `form_key` (ONE expression, the same in both workflows): wiki / markdown / table
# marks between a label and its value become spaces (F-1); ONE line break after «label:» is joined when the next
# line is neither another label nor a closing courtesy (F-2). The patterns themselves are unchanged.
def _ticket(*lines: str) -> str:
    return "\n".join(lines)


P232 = ("Mã CTKM: KM-MOCK-01", "Thời gian áp dụng: 04/11/2026 10:02")
U232, G232 = "Mã user thao tác: 106119", "Mong muốn: kiểm tra"


def _t232(user: str = U232, goal: str = G232, *rest: str) -> str:
    return _ticket(user, *P232, goal, *rest)


def _t233(user: str = U232, goal: str = G232) -> str:
    return _ticket(ORDER_LINE_233, user, *T233, goal)


MARKED_USER_GOAL = [
    # (id, user line, goal line) — every way the review of !530 (F-1) wrote the text between label and value
    ("wiki_bold_label", "*Mã user thao tác:* 106119", "*Mong muốn:* kiểm tra"),
    ("wiki_table", "|Mã user thao tác|106119|", "|Mong muốn|kiểm tra lại KM|"),
    ("wiki_table_header_cells", "||Mã user thao tác||106119||", "||Mong muốn||kiểm tra||"),
    ("paren_remark_on_the_label", "Mã user thao tác (NV): 106119", "Mong muốn: kiểm tra"),
    ("paren_remark_then_a_space", "Mã user thao tác (NV) : 106119", "Mong muốn: kiểm tra"),
    ("en_dash", "Mã user thao tác – 106119", "Mong muốn – kiểm tra"),
    ("em_dash", "Mã user thao tác — 106119", "Mong muốn — kiểm tra"),
    ("wiki_bold_value", "Mã user thao tác: *106119*", "Mong muốn: *kiểm tra*"),
    ("markdown_bold", "**Mã user thao tác**: 106119", "**Mong muốn**: kiểm tra"),
    ("jira_mention", "Mã user thao tác: [~nv106119]", "Mong muốn: [kiểm tra]"),
    ("wiki_italic", "_Mã user thao tác:_ 106119", "_Mong muốn:_ kiểm tra"),
    ("markdown_double_underscore", "__Mã user thao tác__: 106119", "__Mong muốn__: kiểm tra"),
    ("hash_before_value", "Mã user thao tác: #106119", "Mong muốn: ~kiểm tra~"),
    ("a_user_code_with_underscores_is_kept", "Mã user thao tác: NV_MOCK_011", "Mong muốn: kiểm tra"),
]


@pytest.mark.parametrize(("case_id", "user", "goal"), MARKED_USER_GOAL, ids=[c[0] for c in MARKED_USER_GOAL])
def test_b1_f1_marks_between_a_label_and_its_value_do_not_hide_the_value(case_id, user, goal):
    assert _missing(SR232, _t232(user, goal)) == []
    assert _missing(SR233, _t233(user, goal)) == []


def test_b1_f1_a_whole_ticket_in_jira_wiki_is_complete():
    wiki = _ticket("*Mã user thao tác:* 106119", "*Mã CTKM:* KM-1026-0151", "*Thời gian áp dụng:* 04/11/2026 10:02",
                   "*Mong muốn:* kiểm tra")
    assert _missing(SR232, wiki) == []
    wiki3 = _ticket(ORDER_LINE_233, "|*Mã user thao tác*|106119|", "|*Thời gian tạo đơn*|04/11/2026 10:00|",
                    "|*Thông tin hoá đơn điện tử*|chưa thấy trên hệ thống|", "|*Mong muốn*|kiểm tra HĐĐT|")
    assert _missing(SR233, wiki3) == []


def test_b1_f1_time_and_promotion_name_in_wiki_marks():
    got = _missing(SR232, _ticket(U232, "*CTKM:* \"Giảm giá hè\"", "|Thời gian áp dụng|04/11/2026 10:02|", G232))
    assert got == []
    assert _missing(SR233, _ticket(ORDER_LINE_233, U232, "|*Thời gian hoàn tất*|04/11/2026 10:30|", INVOICE_OK, G232)) == []


def test_b1_f1_marks_do_not_invent_content_an_empty_value_stays_missing():
    # the label is wrapped in marks and nothing follows: still missing — the marks are only removed, never filled in
    assert _missing(SR232, _t232("*Mã user thao tác:*", "*Mong muốn:*")) == [M_GOAL]  # #2646: user not asked
    assert _missing(SR233, _t233("|Mã user thao tác||", "|Mong muốn||")) == [M_USER3, "mong muốn"]
    assert _missing(SR233, _t233("**Mã user thao tác**: khuyentb")) == [M_USER3]  # no digit: still no code (#2646: on SR-23.3)
    # a parenthesis that OPENS the value is a placeholder, not a value (the golden «Mã CTKM: (chưa rõ)»)
    assert _missing(SR232, _ticket(U232, "Mã CTKM: (chưa rõ) áp lúc 10:02 ngày 04/11/2026", G232)) == [M_PROMO]
    assert _missing(SR233, _t233("Mã user thao tác: (chưa rõ)")) == [M_USER3]


# F-2: the value on the line after the label
NEXT_LINE = [
    # (id, ticket text, missing)
    ("user_value_on_the_next_line", _ticket("Mã user thao tác:", "106119", *P232, G232), []),
    ("goal_value_on_the_next_line", _ticket(U232, *P232, "Mong muốn:", "Kiểm tra CTKM có áp đúng không"), []),
    ("time_value_on_the_next_line", _ticket(U232, "Mã CTKM: KM-MOCK-01", "Thời gian áp dụng:", "04/11/2026 10:02", G232), []),
    ("time_value_starting_with_a_word_is_not_a_label", _ticket(U232, "Mã CTKM: KM-MOCK-01", "Thời gian áp dụng:",
                                                               "lúc 10:02 04/11", G232), []),
    ("a_blank_line_between_label_and_value", _ticket("Mã user thao tác:", "", "106119", *P232, G232), []),
    ("crlf_lines", "Mã user thao tác:\r\n106119\r\nMã CTKM: KM-MOCK-01\r\nThời gian áp dụng:\r\n04/11/2026 10:02\r\n"
                   "Mong muốn:\r\nKiểm tra", []),
    ("label_marked_in_wiki_then_the_value", _ticket("*Mã user thao tác:*", "106119", *P232, "*Mong muốn:*", "kiểm tra"), []),
    ("bullet_labels_with_the_values_below", _ticket("- Mã user thao tác:", "106119", "- Mã CTKM: KM-MOCK-01",
                                                     "- Thời gian áp dụng: 04/11/2026 10:02", "- Mong muốn:", "kiểm tra"), []),
    # an EMPTY label followed by another label is still missing — the next line is a label, not its value
    ("empty_user_then_another_label", _ticket("Mã user thao tác:", *P232, G232), []),  # #2646: SR-23.2 asks no user
    ("empty_goal_then_another_label", _ticket(U232, *P232, "Mong muốn:", "Mã đơn: ICT-MOCK-0201"), [M_GOAL]),
    ("empty_goal_then_a_bullet_label", _ticket(U232, *P232, "Mong muốn:", "- Mã đơn: ICT-MOCK-0201"), [M_GOAL]),
    ("empty_time_then_another_label", _ticket(U232, "Mã CTKM: KM-MOCK-01", "Thời gian áp dụng:", "Mong muốn: kiểm tra"), []),  # #3025: SR-23.2 time optional
    # a closing courtesy is not the value of a label (the golden q_goal_label_without_text)
    ("empty_goal_then_a_thank_you", _ticket(U232, *P232, "Mong muốn:", "Xin cảm ơn."), [M_GOAL]),
    ("empty_goal_then_regards", _ticket(U232, *P232, "Mong muốn:", "Trân trọng,"), [M_GOAL]),
    ("empty_goal_then_thanks", _ticket(U232, *P232, "Mong muốn:", "Thanks!"), [M_GOAL]),
    # ONE line break only: the value two lines below a label is not its value
    ("one_break_only", _ticket(U232, *P232, "Mong muốn:", "Xin cảm ơn.", "Kiểm tra KM"), [M_GOAL]),
    # a request that merely starts with «xin» is a request, not a courtesy
    ("xin_kiem_tra_is_a_request", _ticket(U232, *P232, "Mong muốn:", "Xin AMS kiểm tra lại KM"), []),
]


@pytest.mark.parametrize(("case_id", "text", "missing"), NEXT_LINE, ids=[c[0] for c in NEXT_LINE])
def test_b1_f2_one_line_break_after_a_label_is_joined_unless_the_next_line_is_a_label(case_id, text, missing):
    assert _missing(SR232, text) == missing


def test_b1_f2_the_review_cases_a02_and_b02_are_complete():
    a02 = ("Mã đơn: ICT-MOCK-0201\nMã user thao tác:\n106119\nMã CTKM: KM-1026-0151\nThời gian áp dụng:\n"
           "04/11/2026 10:02\nMong muốn:\nKiểm tra CTKM có áp đúng không")
    assert _missing(SR232, a02) == []
    b02 = (f"{ORDER_LINE_233}\nThời gian tạo đơn:\n04/11/2026 10:00\nThời gian hoàn tất: 04/11/2026 10:30\n"
           "Thông tin hoá đơn điện tử: chưa thấy trên hệ thống.\nMã user thao tác:\n106119\nMong muốn:\nKiểm tra HĐĐT")
    assert _missing(SR233, b02) == []


def test_b1_f2_use_case_233_keeps_an_empty_label_missing():
    text = _ticket(ORDER_LINE_233, "Mã user thao tác:", *T233, "Mong muốn:", "Xin cảm ơn.")
    assert _missing(SR233, text) == [M_USER3, "mong muốn"]
    assert _missing(SR233, _ticket(ORDER_LINE_233, U232, *T233, "Mong muốn:", "Mã đơn: ICT-MOCK-0201")) == ["mong muốn"]


def test_b1_f1_f2_the_normalisation_is_one_expression_shared_by_both_workflows():
    exprs = {}
    for wf_id in (SR231, SR232, SR233):
        # #2333 (delta review): the text is built ONCE, by the gate s00r_required (the shared skill,
        # same as W1-01); s00b reads its text / key and builds none of its own (_text_exprs asserts it)
        ds = _text_exprs(wf_id)
        exprs[wf_id] = (ds["ticket_raw"], ds["ticket_lines"], ds["text"])
        assert ds["key"] == "fold_text(col['text'])[:10000]"
        if wf_id in (SR231, SR233):
            step = _steps(wf_id)["s00b_ticket_facts"]
            assert step["inputs"]["rows"][0]["initial_present"] == "${s00r_required.rows_derived.0.present}"
            assert "initial_present" in next(d["expr"] for d in step["params"]["derivations"] if d["as"] == "present")
        else:
            missing = next(d["expr"] for d in _steps(wf_id)["s00b_ticket_facts"]["params"]["derivations"]
                           if d["as"] == "missing")
            assert "col['req_present']" in missing and "pattern" not in missing
    assert exprs[SR231] == exprs[SR232] == exprs[SR233]  # #2126: ONE expression for the three workflows
    from services.runtime.specs.expr_text import _MAX_REGEX_PATTERN

    pats = [p for expr in exprs[SR232] for p in re.findall(r"regex_match\([^,]+, '((?:[^'\\]|\\.)*)'\)", expr)]
    assert len(pats) == 2  # the «ends with a colon» test and the label / courtesy test
    assert all(len(p) <= _MAX_REGEX_PATTERN for p in pats)  # an over-cap pattern answers False silently


def test_b1_f1_f2_a_ticket_of_thousands_of_lines_still_gets_an_answer():
    # the text is cut at 10 000 characters, so at most 5 000 non-blank lines reach the line comprehension (cap 5 000)
    text = _ticket(U232, *P232, G232, *["a"] * 4000)
    assert len(text) < 10_000 and _missing(SR232, text) == []
    assert _missing(SR232, "a\n" * 6000) == [M_PROMO, M_GOAL]  # #2646: − user; #3025: − time
    assert _missing(SR233, "a\n" * 6000) == [
        ORDER_MISSING, M_TIME3, "thông tin hóa đơn điện tử", M_USER3, M_GOAL,
    ]


def test_b1_f1_f2_the_other_readers_of_the_ticket_text_see_the_same_normalised_text():
    # SR-23.3 reads the invoice number / date from `key`: plain and wiki-marked tickets give the same answer
    for no_line, date_line in (("Số hoá đơn: 1234", "Ngày hoá đơn: 04/11/2026"),
                               ("*Số hoá đơn:* 1234", "*Ngày hoá đơn:* 04/11/2026"),
                               ("|Số hoá đơn|1234|", "|Ngày hoá đơn|04/11/2026|")):
        done = _facts(SR233, _ticket(U232, no_line, date_line, G232))
        assert (done["asked_no"], done["asked_date_text"]) == ("1234", "04/11/2026"), no_line
    # SR-23.2 reads the promotion codes from the same text: a wiki-bold code is read, not lost
    done = _facts(SR232, _ticket(U232, "*Mã CTKM:* KM-1026-0151", *P232[1:], G232))
    assert list(done["asked_codes"]) == ["KM-1026-0151"] and done["code_label"] == 1
    done = _facts(SR232, _ticket(U232, "|Mã CTKM|KM-1026-0151|", *P232[1:], G232))
    assert list(done["asked_codes"]) == ["KM-1026-0151"]


def test_b1_f1_f2_versions_and_the_provenance_line_numbers():
    assert _table("ams_required_fields")["version"] == "1.37.0"  # #2848: 1.21.0 = INC-11.1 ticket_code tier optional; #2536: 1.5.0 = + INC-24.1 image, order_code; #2171: 1.1.9 = + INC-14.1 order_code, shop; #2488: 1.1.8 = − SR-22.2 user; #2465: W1-01 1.63.0 (SR-04.2 confirm); + INC-21.1 shop, print_type (#2394); + SR-22.2 (#2090), SR-22.1 (#2132), INC-15.1 + source (#2275), + ask + every use case (#2333)
    status = _table("ams_oms_order_status")
    assert status["version"] == "1.0.1"
    # review F-7: OrderStatus is at :2-9 of order-status.enum.ts (:159 is EmployeeStep), still «Chưa xác minh»
    assert "order-status.enum.ts:2-9" in status["description"]
    assert "order-status.enum.ts:159" not in status["description"]
    assert "Chưa xác minh" in status["description"]
    versions = {w["id"]: w["version"] for w in _pack()["workflows"] if w["id"] in (SR231, SR232, SR233)}
    # #2259: each +0.0.1 — the W1-02 hand-off carries item_key + item_version + single_card
    assert versions == {SR231: "1.2.0", SR232: "1.5.0", SR233: "1.4.0"}  # #2912: SR-23.2 1.5.0 (ICT order checks); #2630: SR-23.2 bare KM-dddd-ddd; #2523: SR-23.2 reads as the Monitor (+0.0.1); #2333: +0.0.1 each (table ams_required_fields of W1); #2126: D-9 / T-5 + review !530 Δ-F2; + columns_only on s03a_detect  # #2334/#2335: patch bump (ams_w2_conclusions 1.25.0, #2066)  # #2086: +0.0.1 each (ams_required_fields 1.2.0, ams_w2_conclusions 1.42.0); SR-23.3 also its s00l_line_values


def test_b1_f9_the_two_workflows_and_the_tables_are_byte_equal_to_the_generator():
    # `status_table` / `source` key order (review F-9): the shipped text of the two workflows == the finish output
    from services.tests._dwf_finish_support import finished_text

    gen = json.loads(finished_text("ams-w2-order-payment-investigation"))
    pack = _pack()

    def dump(o):
        return json.dumps(o, ensure_ascii=False, indent=2)

    for wf_id in (SR231, SR232, SR233):
        got = next(w for w in pack["workflows"] if w["id"] == wf_id)
        want = next(w for w in gen["workflows"] if w["id"] == wf_id)
        assert dump(got) == dump(want), wf_id
    assert dump(pack["tables"]) == dump(gen["tables"])


# --------------------------------------------------------------------------------- B2
STATUS_TABLE_ROWS = {
    "1": ("Confirmed", 0, 0), "2": ("Cancel", 0, 1), "3": ("FullReturn", 1, 1),
    "4": ("Completed", 1, 1), "5": ("PartialReturn", 1, 1), "6": ("FinishDeposit", 0, 0),
}


def _order_row(wf_id: str, code) -> dict:
    row = {"lookup": [{"order_code": ORDER}], "order_code": ORDER, "error": "", "found_code": ORDER,
           "order_status": f"S{code}", "order_status_code": code, "created": "2026-11-04T03:00:00.000Z",
           "modified": "2026-11-04T04:00:00.000Z", "commit": "2026-11-04T03:05:00.000Z", "created_by": "NV-1",
           "err_labels": [], "source": "x", "status_table": _table("ams_oms_order_status")["rows"]}  # SR-23.1 reads the same facts as SR-23.3
    if wf_id == SR232:
        row |= {"promotions": [], "asked": [], "total_bill": 1}
    else:
        row |= {"modified_by": "NV-2", "pre_stop": "", "count": 1, "failed": 0,
                "status": "succeeded", "upstream_code": "", "reason": "",
                "monitor_email": "monitor.mau23@mock.example",
                "status_labels": _steps(SR233)["s01b_order_facts"]["inputs"]["rows"][0]["status_labels"]}
    return row


def _order(wf_id: str, code) -> dict:
    return _derive(wf_id, "s01b_order_facts", [_order_row(wf_id, code)])[0]


def test_b2_the_status_table_is_the_one_source_with_its_provenance():
    table = _table("ams_oms_order_status")
    assert table["version"] == "1.0.1"
    assert [c["name"] for c in table["columns"]] == ["code", "name", "completed", "final"]
    assert {r["code"]: (r["name"], r["completed"], r["final"]) for r in table["rows"]} == STATUS_TABLE_ROWS
    # the source is written verbatim and the unverified part is said, not hidden
    assert "order-status.enum.ts:2-9" in table["description"] and "order-button.enum.ts:6-7" in table["description"]
    assert "Chưa xác minh" in table["description"]


def test_b2_both_workflows_read_it_and_no_status_constant_is_left_in_an_expression():
    for wf_id in (SR231, SR232, SR233, SR222):
        step = _steps(wf_id)["s01b_order_facts"]
        assert "${table.ams_oms_order_status}" in json.dumps(step["inputs"])
        for d in step["params"]["derivations"]:
            assert not re.search(r"order_status_code'\]\)?\s*(==|in\b|!=)", d["expr"]), (wf_id, d["as"])
            assert not re.search(r"\[\s*'[1-6]'\s*(,\s*'[1-6]'\s*)*\]", d["expr"]), (wf_id, d["as"])
    readers = {w["id"] for w in _pack()["workflows"] for s in w["definition"]["steps"]
               if "${table.ams_oms_order_status}" in json.dumps(s.get("inputs"))}
    assert readers == {SR231, SR232, SR233, SR222, "wf_ams_sr_02_1_vac", "wf_ams_sr_02_2_vac", "wf_ams_sr_02_3_vac", "wf_ams_sr_20_1"}  # #2756: SR-20.1 «Completed» from the same table (ok_status_names); + SR-22.2 (#2090): RSA đơn LC = the same OMS codes; + SR-02.1 VAC (#2086): same codes 1 Confirmed / 2 Cancel / 4 Completed on the real vaccine orders


@pytest.mark.parametrize("code", [1, 2, 3, 4, 5, 6, 7, None])
def test_b2_one_source_for_order_status_and_for_promotion_invoice_completion(code):
    name, completed, final = STATUS_TABLE_ROWS.get(str(code), ("", 0, 0))
    got = {wf_id: _order(wf_id, code) for wf_id in (SR232, SR233)}
    step = _steps(SR231)["s01b_order_facts"]
    row = {key: None for key in step["inputs"]["rows"][0]}
    row.update(code=ORDER, found_code=ORDER, count=1, failed=0, status="succeeded",
               order_status_code=code, status_table=_table("ams_oms_order_status")["rows"],
               status_labels=step["inputs"]["rows"][0]["status_labels"])
    (sr231,) = _derive(SR231, step["id"], [row])
    assert sr231["verdict"] == "order_read"
    assert sr231["status_text"] == row["status_labels"].get(name, "Chưa có thông tin")
    for wf_id, row in got.items():
        assert (row["completed"], row["final"]) == (completed, final), (wf_id, code)
    assert got[SR233]["status_text"] == sr231["status_text"]
    # SR-23.3 shows the time derived from the recorded payment confirmation separately.
    text = got[SR232]["completion_text"]
    # D-9 (#2126): the completion TIME is written once, by the check step («Giờ hoàn tất (thay thế: …)»); this sentence
    # only says whether the order is completed — it no longer claims «hệ thống không lưu giờ hoàn tất riêng»
    assert "không lưu giờ hoàn tất" not in text
    if completed:
        assert text == f"đã hoàn tất (trạng thái S{code}); giờ sửa cuối không phải giờ hoàn tất"
    elif str(code) in ("1", "6"):
        assert text == f"chưa hoàn tất (trạng thái S{code})"
    else:
        assert text == f"trạng thái S{code}"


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
    # R-13 (#3171, AMS FADS-53851): the image keeps only the 6 order lines; the promotions on the order are
    # rows of its one table (s02f); order_promos_detail_text is still derived but no longer shown
    info = [i["from"] for i in image["params"]["info"]]
    assert info == ["order_code", "status_plain", "created_vn", "finish_vn", "created_by_text", "finish_user"]


def test_b5_the_detail_line_lists_only_the_codes_on_the_order():
    code_table = [
        {"code": "KM-1", "name": "Giảm 10%", "on_order": "có", "applied_vn": "04/11/2026 10:02"},
        {"code": "KM-2", "name": "Quà", "on_order": "không được áp", "applied_vn": "–"},
        {"code": "KM-3", "name": "", "on_order": "có", "applied_vn": "–"},
    ]
    row = {"use_case": "SR-23.2", "project": "FADS", "order_code": ORDER, "code_valid": 1, "complete": 1,
           "order_found": 1, "promo_count": 3, "missing_final": 0, "open": 0, "not_met": 0, "unread": 0,
           "status_text": "x", "created_vn": "x", "commit_vn": "x", "created_by_text": "x",
           "order_codes": ["KM-1", "KM-3"], "people": [], "code_table": code_table,
           "steps": _table("ams_oms_employee_steps")["rows"]}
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
