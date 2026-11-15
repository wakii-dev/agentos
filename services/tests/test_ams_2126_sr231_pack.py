"""#2126 (spec ams-sr-23-ict-order-checks R-8; decisions-sr23 D-2 / D-3 / D-5 / D-9, T-1…T-5) — wf_ams_sr_23_1
«Check log thao tác của user trên đơn hàng», the ticket side of SR-23.1 in the W2 pack beside SR-23.2 / SR-23.3.

Ticket → «đủ thông tin» gate (ONE table ``ams_ticket_required_fields``, the order code a hard stop) → RSA ICT order
(getOrderCheckSnapshot) → user per step + the substitute completion time → ONE conclusion → evidence image →
WF-W1-02 (the only write path: its approval card). The log worker is only an addition after the conclusion.
Each group is red when its fix is removed (measured, see the stage handoff):

* B1 / B2 — the workflow, its rows in the three shared tables (conclusion ``order_read`` → PL ICT1; the sheet's four
  fields; one pattern per field), the gate, the hand-offs;
* D-9 / T-5 — ONE way to write the completion time for SR-23.1 / 23.2 / 23.3, read from the DATA column
  ``ams_oms_employee_steps.finish_substitute``, no step number / label inside an expression;
* D-2 / T-4 — the log is one visible status line, never a conclusion, never ``degraded``;
* review !530 Δ-F1 / Δ-F2 — a label followed by a label is not joined; only a line that IS a courtesy is a courtesy;
* B3 / B4 — W1 routes the FADS «log thao tác» tickets to SR-23.1 (the three rows that named SR-02.1).

Offline: the real ``derive_column`` op / the fake engine, no DB.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from services.tests.test_ams_2121_sr23_gapfix import (
    SR231, SR232, SR233, _derive, _facts, _missing, _pack, _steps, _table, _ticket)
from services.tests.test_ams_2077_sr223_routing import _derived, _route

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services/runtime/workforce_seed/packs"
W1 = PACKS / "ams-w1-ticket-coordination.json"
LT = PACKS / "ams-log-trace.json"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
THREE = (SR231, SR232, SR233)
CHECK = {SR231: "s02b_check", SR232: "s02h_check", SR233: "s02g_check"}  # the step that holds the one-row facts
FINISH_LABEL = "Giờ hoàn tất (thay thế: giờ xác nhận thu tiền — OMS không lưu giờ hoàn tất)"
M_ACTION, M_USER, M_GOAL = "mô tả hành động thao tác trên đơn", "mã user thao tác", "mong muốn"

ACTION_OK = "Mô tả hành động: nhân viên tạo đơn lúc 10:00 ngày 04/11/2026"
USER_OK = "Mã user thao tác: 106119"
GOAL_OK = "Mong muốn: xác nhận user thao tác"  # no operation verb: the action line is the ONLY action in the ticket
CODE_LINE = "Mã đơn ICT-MOCK-0201"


def _load(path: Path) -> dict:
    return json.loads(path.read_text("utf-8"))


def _cases(workflow: str = SR231) -> dict[str, dict]:
    rows = (GOLDEN / f"{workflow}.jsonl").read_text("utf-8").splitlines()[1:]
    return {c["id"]: c for c in map(json.loads, rows)}


def _ticket231(*lines: str) -> str:
    return "\n".join(lines)


# ------------------------------------------------------------------------------- the workflow (B1)
def test_the_workflow_is_a_fragment_carried_verbatim_and_equal_to_the_generator():
    from services.tests._dwf_finish_support import finished_text

    frag = _load(PACKS / "authoring/fragments/wf_ams_sr_23_1.json")
    pack = _pack()
    got = next(w for w in pack["workflows"] if w["id"] == SR231)
    assert got == frag["workflow"]
    gen = next(w for w in json.loads(finished_text("ams-w2-order-payment-investigation"))["workflows"] if w["id"] == SR231)
    assert json.dumps(got, ensure_ascii=False, indent=2) == json.dumps(gen, ensure_ascii=False, indent=2)
    assert pack["deployment"]["workflow_tenants"][SR231] == ["fptshop"]
    assert f"workflow:{SR231}" in pack["intent_labels"]
    assert got["version"] == "1.0.0" and got["golden"] == f"services/tests/fixtures/workflow_golden/{SR231}.jsonl"


def test_it_declares_every_input_w1_01_hands_over_and_the_chat_boxes():
    w1 = _load(W1)
    send = next(s for w in w1["workflows"] if w["id"] == "wf_ams_w1_01" for s in w["definition"]["steps"]
                if s["id"] == "s07c_action")
    declared = {i["name"] for i in next(w for w in _pack()["workflows"] if w["id"] == SR231)["definition"]["inputs"]}
    assert set(send["params"]["handoff_inputs"]) <= declared  # a hand-over key the target does not declare is refused
    assert {"requester_goal", "as_of", "date_from", "date_to"} <= declared
    assert "expected_promotion_code" not in declared  # the CTKM box is SR-23.2's


def test_reads_are_two_aegis_tools_and_the_conclusion_never_reads_the_log():
    steps = _steps(SR231)
    skills = {s["skill_ref"]["skill_id"] for s in steps.values()}
    assert {s for s in skills if s.startswith("mcp_")} == {"mcp_jira_jira_get_issue",
                                                            "mcp_ict_order_read_get_order_check_snapshot"}
    assert not [sid for sid, s in steps.items() if s.get("degrade_when_skipped")]  # D-2: never `degraded` for a log
    rules = steps["s03a_detect"]["params"]["rules"]
    assert {r["id"] for r in rules} == {"missing_info", "order_not_found", "info_incomplete", "order_read"}
    cols = {c["column"] for r in rules for c in r["conditions"]}
    assert cols == {"code_valid", "order_found", "complete"}  # the log status is no condition of any conclusion


def test_the_only_write_path_is_the_w1_02_hand_off_and_the_log_worker_comes_after_it():
    steps = _steps(SR231)
    hand = steps["s03e_handoff"]
    assert hand["params"]["allowed_targets"] == ["wf_ams_w1_02"] == [hand["params"]["target_workflow"]]
    w1_02 = next(w for w in _load(W1)["workflows"] if w["id"] == "wf_ams_w1_02")
    assert set(hand["params"]["handoff_inputs"]) <= {i["name"] for i in w1_02["definition"]["inputs"]}
    assert hand["guard"] == "s03b_conclusion.rows_mapped.0.check_id"  # every conclusion hands over (D-5: questions too)
    log = steps["s03f_log_trace_handoff"]
    assert log["params"]["allowed_targets"] == ["wf_ams_log_trace"] == [log["params"]["target_workflow"]]
    assert log["depends_on"] == ["s03e_handoff"]  # the conclusion path is complete before the log is asked
    assert log["guard"] == ("s01e_log_scope.rows_derived.0.found == 1 and "
                            "s01e_log_scope.rows_derived.0.log_expired == 0")  # the s01j mould of SR-02.1
    lt = next(w for w in _load(LT)["workflows"] if w["id"] == "wf_ams_log_trace")["definition"]["inputs"]
    assert set(log["params"]["handoff_inputs"]) <= {i["name"] for i in lt}
    assert {i["name"] for i in lt if i.get("required")} <= set(log["params"]["handoff_inputs"])
    sr021 = next(s for w in _pack()["workflows"] if w["id"] == "wf_ams_sr_02_1" for s in w["definition"]["steps"]
                 if s["id"] == "s01j_log_trace_handoff")
    assert set(log["params"]["handoff_inputs"]) == set(sr021["params"]["handoff_inputs"])  # one shape of the hand-over


# ------------------------------------------------------------------- shared tables (B2): one pattern per field
def test_required_field_pattern_one_per_field():
    """The same ``field`` of two use cases that ask for the same thing keeps ONE pattern (red when one is edited)."""
    rows = _table("ams_ticket_required_fields")["rows"]
    for field in ("user", "goal"):
        pats = {r["pattern"] for r in rows if r["field"] == field}
        assert len(pats) == 1, (field, pats)
        assert {r["use_case"] for r in rows if r["field"] == field} == {"SR-23.1", "SR-23.2", "SR-23.3"}
    assert [r["field"] for r in rows if r["use_case"] == "SR-23.1"] == ["action", "user", "goal"]  # the sheet's Bước 1


def test_the_conclusion_row_and_the_pl():
    table = _table("ams_w2_conclusions")
    mine = [r for r in table["rows"] if r["use_case"] == "SR-23.1"]
    assert {(r["project"], r["conclusion"], r["pl"], r["assignee"]) for r in mine} == {("FADS", "order_read", "ICT1", "")}
    assert table["version"] == "1.15.0"
    # Bước 8 conclusions have NO row: no PL, the question only travels in the note (D-5)
    assert not {"missing_info", "order_not_found", "info_incomplete"} & {r["conclusion"] for r in mine}


ACTIONS_YES = [
    "Nhân viên tạo đơn lúc 10:00", "Sửa đơn ICT-0001 sai giá", "Huỷ đơn không báo", "Thu tiền đơn hai lần",
    "Áp KM cho đơn", "Gỡ khuyến mãi khỏi đơn", "Hoàn tất đơn nhưng không thấy", "Xuất đơn hàng ra kho",
    "Đơn bị gỡ KM lúc 9h",
]
ACTIONS_NO = ["Nhờ AMS kiểm tra giúp em", "Mã đơn ICT-MOCK-0201", "Xem log giúp", "Kiểm tra user thao tác trên đơn"]


@pytest.mark.parametrize("sentence", ACTIONS_YES)
def test_t3_an_operation_verb_next_to_don_is_an_action(sentence):
    assert _missing(SR231, _ticket231(CODE_LINE, sentence, USER_OK, GOAL_OK)) == []


@pytest.mark.parametrize("sentence", ACTIONS_NO)
def test_t3_no_operation_verb_means_the_action_is_asked_back(sentence):
    # T-3 reads the whole text: a verb anywhere next to «đơn» counts, so the other lines carry none
    assert _missing(SR231, _ticket231(sentence, USER_OK, GOAL_OK)) == [M_ACTION]


def test_the_sheet_fields_of_sr_23_1_are_read_one_by_one():
    full = _ticket231(CODE_LINE, ACTION_OK, USER_OK, GOAL_OK)
    assert _facts(SR231, full)["complete"] == 1
    for missing, text in ((M_ACTION, _ticket231(CODE_LINE, USER_OK, GOAL_OK)),
                          (M_USER, _ticket231(CODE_LINE, ACTION_OK, GOAL_OK)),
                          (M_GOAL, _ticket231(CODE_LINE, ACTION_OK, USER_OK))):
        assert _missing(SR231, text) == [missing]
    assert _missing(SR231, "Kiểm tra giúp") == [M_ACTION, M_USER, M_GOAL]
    wiki = _ticket231("*Mã đơn:* ICT-MOCK-0201", "*Mô tả hành động:* tạo đơn lúc 10:00", "*Mã user thao tác:* 106119",
                      "*Mong muốn:* xác nhận user")
    assert _missing(SR231, wiki) == []  # a Jira-wiki ticket reads like a plain one (one text expression)
    assert _missing(SR231, wiki.replace("106119", "")) == [M_USER]  # an empty value stays missing


def test_the_goal_box_of_the_chat_counts_as_stated():
    row = {"summary": "x", "description": _ticket231(CODE_LINE, ACTION_OK, USER_OK), "order_code": "ICT-MOCK-0201",
           "goal": "kiểm tra user tạo đơn", "required": _table("ams_ticket_required_fields")["rows"], "ticket_error": ""}
    assert _derive(SR231, "s00b_ticket_facts", [row])[0]["missing"] == []


# ------------------------------------------- review !530 Δ-F2 / Δ-F1: ONE text expression, three workflows
def _base(wf_id: str) -> list[str]:
    """The complete ticket lines of a workflow WITHOUT its goal line (the goal is added by the case)."""
    if wf_id == SR231:
        return [CODE_LINE, ACTION_OK, USER_OK]
    if wf_id == SR232:
        return ["Mã đơn ICT-MOCK-0201", USER_OK, "Mã CTKM: KM-MOCK-01", "Thời gian áp dụng: 04/11/2026 10:02"]
    return ["Mã đơn ICT-MOCK-0201", USER_OK, "Thời gian tạo đơn: 04/11/2026 10:00",
            "Thông tin hoá đơn điện tử: chưa thấy trên hệ thống."]


#: the next line of «Mong muốn:» → is it the value of the goal (missing []) or not (missing «mong muốn»)
GOAL_NEXT_LINES = [
    # Δ-F2: a line that STARTS with a courtesy but carries a request is a request
    ("Cảm ơn AMS kiểm tra giúp KM", []),
    ("Xin cảm ơn AMS kiểm tra giúp", []),
    ("Trân trọng nhờ AMS kiểm tra KM", []),
    # … and a line that IS only a courtesy is not a value
    ("Xin cảm ơn.", [M_GOAL]), ("Cảm ơn!", [M_GOAL]), ("Trân trọng,", [M_GOAL]), ("Thanks!", [M_GOAL]),
    ("Thank you", [M_GOAL]), ("Best regards,", [M_GOAL]),
    # a request that only starts with «xin» was never a courtesy
    ("Xin AMS kiểm tra lại KM", []),
    # Δ-F1: the next line is a LABEL (a word group + colon): not joined, so the goal stays empty
    ("Ngày hoàn tất: 04/11/2026", [M_GOAL]),
    ("Ticket: FADS-1234", [M_GOAL]),
]


@pytest.mark.parametrize("wf_id", THREE)
@pytest.mark.parametrize(("next_line", "missing"), GOAL_NEXT_LINES, ids=[c[0] for c in GOAL_NEXT_LINES])
def test_f2_f1_the_line_after_an_empty_goal_label(wf_id, next_line, missing):
    assert _missing(wf_id, _ticket231(*_base(wf_id), "Mong muốn:", next_line)) == missing


def test_f2_the_closing_courtesy_is_one_anchored_pattern_not_a_phrase_list():
    from services.runtime.specs.expr_text import _MAX_REGEX_PATTERN

    for wf_id in THREE:
        expr = next(d["expr"] for d in _steps(wf_id)["s00b_ticket_facts"]["params"]["derivations"] if d["as"] == "text")
        pats = re.findall(r"regex_match\([^,]+, '((?:[^'\\]|\\.)*)'\)", expr)
        assert len(pats) == 2 and all(len(p) <= _MAX_REGEX_PATTERN for p in pats), wf_id
        assert pats[1].endswith("\\\\b[^a-z0-9]*$")  # the WHOLE line must be the courtesy (anchored at its end)
        assert "thanks?(?:\\\\s*you)?" in pats[1]


def test_the_three_workflows_read_the_ticket_with_one_expression():
    got = {}
    for wf_id in THREE:
        ds = {d["as"]: d["expr"] for d in _steps(wf_id)["s00b_ticket_facts"]["params"]["derivations"]}
        got[wf_id] = tuple(ds[n] for n in ("ticket_raw", "ticket_lines", "text", "key"))
    assert got[SR231] == got[SR232] == got[SR233]


# ------------------------------------------------------------------------------- D-9 / T-5 (the three alike)
STEPS = [{"step": str(i), "label": f"L{i}", "finish_substitute": "xác nhận thu tiền" if i == 2 else ""} for i in range(1, 9)]
PEOPLE = [{"step_label": "Tạo đơn", "employee_code": "NV-1", "ts_vn": "04/11/2026 10:00:00", "is_finish": 0},
          {"step_label": "Xác nhận thu tiền", "employee_code": "NV-2", "ts_vn": "04/11/2026 10:20:00", "is_finish": 1}]


def _check(wf_id: str, people, steps) -> dict:
    step = _steps(wf_id)[CHECK[wf_id]]
    row = {k: None for k in step["inputs"]["rows"][0]} | {"people": people, "steps": steps, "order_found": 1}
    return _derive(wf_id, CHECK[wf_id], [row])[0]


@pytest.mark.parametrize("wf_id", THREE)
def test_d9_one_label_one_time_from_the_column(wf_id):
    got = _check(wf_id, PEOPLE, STEPS)
    assert got["finish_label"] == FINISH_LABEL  # the SAME wording as wf_ams_log_trace
    assert got["finish_text"] == f"{FINISH_LABEL}: 04/11/2026 10:20:00"
    assert got["finish_image"] == "04/11/2026 10:20:00 — giờ xác nhận thu tiền, OMS không lưu giờ hoàn tất"


@pytest.mark.parametrize("wf_id", THREE)
def test_d9_an_order_without_that_step_says_chua_co_and_a_table_without_the_column_says_nothing(wf_id):
    got = _check(wf_id, PEOPLE[:1], STEPS)
    assert got["finish_text"] == f"{FINISH_LABEL}: chưa có" and got["finish_time"] == ""
    # red when the column is removed: with no step standing in, no completion line is invented (no constant in the expression)
    bare = _check(wf_id, PEOPLE, [{k: v for k, v in r.items() if k != "finish_substitute"} for r in STEPS])
    assert (bare["finish_label"], bare["finish_text"]) == ("", "")
    # the step that stands in is DATA: move the column to step 3 and the same expression follows it
    moved = [dict(r, finish_substitute="đảm trách" if r["step"] == "3" else "") for r in STEPS]
    got = _check(wf_id, [dict(PEOPLE[0], is_finish=0), dict(PEOPLE[1], is_finish=0, step_label="Đảm trách", ts_vn="05/11/2026 08:00:00")
                         | {"is_finish": 1}], moved)
    assert got["finish_label"].startswith("Giờ hoàn tất (thay thế: giờ đảm trách")
    assert got["finish_time"] == "05/11/2026 08:00:00"


def _people(wf_id: str, steps: list[dict]) -> list[dict]:
    """``s01c_step_people`` on three employees (steps 1, 2, 3) with the ``steps`` table, through the real op."""
    import asyncio

    import pandas as pd

    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    employees = [{"step": s, "employeeCode": f"NV-{s}", "createdDate": f"2026-11-04T0{s}:00:00.000Z"} for s in (1, 2, 3)]
    ctx = OpContext(expr=ExprEngine(), extra={"_blackboard": {"replacements": steps}})
    out = asyncio.run(derive_column.execute(_steps(wf_id)["s01c_step_people"]["params"], pd.DataFrame(employees), ctx))
    return out.to_dict("records")


@pytest.mark.parametrize("wf_id", THREE)
def test_d9_the_people_step_marks_the_step_the_column_names_and_follows_the_column(wf_id):
    marked = {r["step_label"]: r["is_finish"] for r in _people(wf_id, STEPS)}
    assert marked == {"L1": 0, "L2": 1, "L3": 0}  # only the step whose finish_substitute is set stands in
    moved = [dict(r, finish_substitute="đảm trách" if r["step"] == "3" else "") for r in STEPS]
    assert {r["step_label"]: r["is_finish"] for r in _people(wf_id, moved)} == {"L1": 0, "L2": 0, "L3": 1}
    bare = [{k: v for k, v in r.items() if k != "finish_substitute"} for r in STEPS]
    with pytest.raises(Exception, match="finish_substitute"):  # no silent «no step»: a table without the column fails loud
        _people(wf_id, bare)


def test_d9_the_table_column_is_the_only_place_that_names_the_step():
    table = _table("ams_oms_employee_steps")
    assert table["version"] == "1.1.0" and [c["name"] for c in table["columns"]] == ["step", "label", "finish_substitute"]
    assert {r["step"]: r["finish_substitute"] for r in table["rows"] if r["finish_substitute"]} == {"2": "xác nhận thu tiền"}
    # LT carries the same fact under the same column name (ONE convention for the four workflows)
    lt = next(t for t in _load(LT)["tables"] if t["name"] == "order_employee_steps")
    assert {r["step"]: r["finish_substitute"] for r in lt["rows"] if r["finish_substitute"]} == {2: "xác nhận thu tiền"}
    for wf_id in THREE:
        for step in _steps(wf_id).values():
            for d in (step.get("params") or {}).get("derivations") or []:
                expr = d.get("expr") or ""
                assert "xác nhận thu tiền" not in expr, (wf_id, step["id"], d["as"])
                assert not re.search(r"\bstep(?:_text)?\b[^=!<>]{0,6}==\s*'?2\b|process_step\s*==\s*2", expr), (wf_id, step["id"], d["as"])
        derived = {d.get("as") for d in _steps(wf_id)["s01c_step_people"]["params"]["derivations"]}
        assert {"finish_named", "is_finish"} <= derived
    finish = next(d for d in _steps(SR231)["s01c_step_people"]["params"]["derivations"] if d["as"] == "finish_named")
    assert (finish["op"], finish["table"], finish["to"]) == ("replace_by_table", "replacements", "finish_substitute")


def test_d9_the_updater_row_of_sr_23_2_says_what_the_system_gives():
    expr = next(d["expr"] for d in _steps(SR232)["s02e_promo_conditions"]["params"]["derivations"] if d["as"] == "rows_updater")
    assert "Giờ cập nhật cơ cấu: chưa có — hiện giờ tạo CTKM + user cập nhật" in expr
    assert "hệ thống không trả giờ cập nhật cuối" not in expr
    pinned = [v for c in _cases(SR232).values() for v in c["expect"]["decisions"].values()
              if isinstance(v, dict) and v.get("condition") == "Người cập nhật CTKM"]
    assert pinned and {v["actual"] for v in pinned} >= {"Giờ cập nhật cơ cấu: chưa có — hiện giờ tạo CTKM + user cập nhật"}


def test_d9_the_goldens_pin_the_finish_sentence_of_each_workflow():
    for wf_id in THREE:
        notes = [c["expect"]["decisions"].get("outputs.s03d_ticket_text.rows_derived.0.ticket_note", "")
                 for c in _cases(wf_id).values()]
        assert any(f"\n{FINISH_LABEL}: 04/11/2026 10:20:00." in n for n in notes), wf_id
        assert any(f"\n{FINISH_LABEL}: chưa có." in n for n in notes), wf_id


# --------------------------------------------------------------------------- D-2 / T-4: the log status line
def _log_scope(**row) -> dict:
    step = _steps(SR231)["s01e_log_scope"]
    base = {"as_of": "2026-11-05", "code_valid": 1, "created": "2026-11-04T03:00:00.000Z", "date_from": None,
            "date_to": None, "order_code": "ICT-MOCK-0201"}
    import copy

    fixed = copy.deepcopy(step)
    for d in fixed["params"]["derivations"]:
        d["expr"] = d["expr"].replace("${tenant.sr021_log_retention_days}", "7")  # the tenant parameter, as the engine fills it
    import asyncio

    import pandas as pd

    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    out = asyncio.run(derive_column.execute(fixed["params"], pd.DataFrame([base | row]), OpContext(expr=ExprEngine())))
    return out.to_dict("records")[0]


def test_t4_the_log_is_one_status_line_of_three_states_and_none_when_there_was_no_order_to_ask_about():
    handed = _log_scope()
    assert handed["log_note"] == "đã chuyển tra log (lượt riêng, chạy bóng, chưa ghi lên ticket)"
    assert (handed["found"], handed["log_expired"]) == (1, 0)
    expired = _log_scope(as_of="2026-12-01")
    assert expired["log_expired"] == 1 and expired["log_note"].startswith("log đã hết hạn lưu (")
    assert "hạn lưu log 7 ngày" in expired["log_note"]
    missing = _log_scope(order_code="")
    assert missing["found"] == 0 and missing["log_note"].startswith("không chuyển được tra log")
    assert _log_scope(code_valid=0, order_code="")["log_note"] == ""  # no valid code: nothing was asked, nothing to say


def test_t4_the_same_window_rule_as_sr_02_1_one_retention_parameter():
    mine = {d["as"]: d["expr"] for d in _steps(SR231)["s01e_log_scope"]["params"]["derivations"]}
    theirs = {d["as"]: d["expr"] for d in _steps("wf_ams_sr_02_1")["s01i_check_facts"]["params"]["derivations"]}
    for name in ("retention_days", "as_of_eff", "as_of_label", "as_of_text", "window_given", "log_from", "log_age_days",
                 "retention", "log_expired"):
        assert mine[name] == theirs[name], name  # the expiry is ONE rule (a copy only because the step cannot be shared)


def test_t4_the_golden_shows_expired_log_as_a_note_without_a_hand_off_and_without_a_new_conclusion():
    d = _cases()["f_log_expired_is_a_note_not_a_conclusion"]["expect"]["decisions"]
    ok = _cases()["c_complete_ticket_reads_the_order_step_5"]["expect"]["decisions"]
    assert d["outputs.s03f_log_trace_handoff.target_workflow"] == {"$present": False}
    assert ok["outputs.s03f_log_trace_handoff.target_workflow"] == "wf_ams_log_trace"
    key = "outputs.s03a_detect.decisions.0.check_id"
    assert d[key] == ok[key] == "order_read" and d["run.status"] == ok["run.status"] == "succeeded"
    assert "log đã hết hạn lưu" in d["outputs.s03d_ticket_text.rows_derived.0.ticket_note"]


# ------------------------------------------------------------------- goldens: the design's cases (red when removed)
def test_the_golden_covers_every_branch_of_the_design():
    cases = _cases()
    key = "outputs.s03a_detect.decisions.0.check_id"
    by_check = {}
    for cid, c in cases.items():
        by_check.setdefault(c["expect"]["decisions"][key], []).append(cid)
    assert set(by_check) == {"missing_info", "order_not_found", "info_incomplete", "order_read"}
    # no order code → no OMS call (the hard stop), and the question for the requester is in the note
    for cid in ("a_missing_info", "a2_bad_code"):
        assert cases[cid]["expect"]["decisions"]["calls.ict-order-read.getOrderCheckSnapshot"] == 0
    # OMS does not answer → order_not_found
    assert cases["b_order_refused"]["expect"]["decisions"][key] == "order_not_found"
    # a complete ticket → Bước 5 → PL ICT1 → the W1-02 hand-off
    ok = cases["c_complete_ticket_reads_the_order_step_5"]["expect"]["decisions"]
    assert ok["outputs.s03b_conclusion.rows_mapped.0.pl"] == "ICT1" and ok["outputs.s03e_handoff.target_workflow"] == "wf_ams_w1_02"
    # a wiki ticket (`*Mã user thao tác:* 106119`) is complete
    assert cases["c2_wiki_ticket_user_value_is_read"]["expect"]["decisions"][key] == "order_read"
    # each missing item → info_incomplete + the question
    for cid, label in (("d_missing_action_asks_back", M_ACTION), ("d2_missing_user_asks_back", M_USER),
                       ("d3_missing_goal_asks_back", M_GOAL)):
        d = cases[cid]["expect"]["decisions"]
        assert d[key] == "info_incomplete" and d["outputs.s00b_ticket_facts.rows_derived.0.missing"] == [label]
        assert f"Đề nghị Requester bổ sung: {label} (Bước 4.1)." in d["outputs.s03d_ticket_text.rows_derived.0.ticket_note"]
    # an unreadable ticket still reads the order
    e = cases["e_jira_unreadable_still_reads_the_order"]["expect"]["decisions"]
    assert e["calls.ict-order-read.getOrderCheckSnapshot"] == 1 and e[key] == "info_incomplete"


def test_the_note_stays_within_the_cap_of_the_approval_card_even_when_every_item_is_missing():
    note = _cases()["d4_nothing_stated_asks_for_the_three"]["expect"]["decisions"][
        "outputs.s03d_ticket_text.rows_derived.0.ticket_note"]
    assert len(note) <= 4000  # W1-02 cuts ticket_note at 4000 characters
    # the worst case: all items missing + every other sentence at a realistic maximum
    row = {"issue_key": "FADS-99999", "issue_type": "Support Request", "order_code": "ICT-MOCK-0201", "code_valid": 1,
           "missing": [M_ACTION, M_USER, M_GOAL, "chưa đọc được ticket Jira (mã lý do " + "x" * 200 + ")"],
           "order_sentence": "S" * 900, "people_text": "P" * 800, "finish_text": FINISH_LABEL + ": 04/11/2026 10:20:00",
           "log_note": "log đã hết hạn lưu (" + "L" * 200 + ")", "order_found": 1, "check_id": "info_incomplete",
           "reason": "R" * 300, "pl_row": "", "assignee_row": "", "evidence_ref": "", "evidence_filename": "x.png",
           "ticket_unread": 1, "ticket_unread_text": "chưa đọc được ticket Jira (mã lý do " + "x" * 200 + ")"}
    got = _derive(SR231, "s03d_ticket_text", [row])[0]["ticket_note"]
    assert len(got) <= 4000, len(got)


# ------------------------------------------------------------------- chat intent (B5)
def test_b5_the_intent_examples_are_its_own_and_point_the_pure_log_questions_back():
    from services.runtime.capabilities.cards import MAX_NOT_THIS

    mine = next(w for w in _pack()["workflows"] if w["id"] == SR231)["intent"]
    norm = str.casefold
    others = {}
    for path in sorted(PACKS.glob("*.json")):
        for wf in _load(path).get("workflows") or []:
            if wf.get("id") != SR231 and wf.get("intent"):
                others[wf["id"]] = wf["intent"]
    for wf_id, theirs in others.items():  # never the same sentence as another workflow (chat would be ambiguous)
        assert not {norm(t) for t in mine["examples"]} & {norm(t) for t in theirs["examples"]}, wf_id
    assert len(mine["examples"]) >= 8 and all("ticket" in norm(t) for t in mine["examples"])  # it is the TICKET side
    lt = others["wf_ams_log_trace"]["examples"]
    assert set(mine["negative_examples"][:MAX_NOT_THIS]) <= set(lt)  # the card shows these first: the pure log questions go to LT


# ------------------------------------------------------------------------------------ W1 (B3 / B4)
def _w1_table(name: str) -> dict:
    return next(t for t in _load(W1)["tables"] if t["name"] == name)


def test_w1_routes_fields_dispatch_and_keywords_carry_sr_23_1():
    w1 = _load(W1)
    assert {"use_case": "SR-23.1", "workflow_id": SR231, "needs_confirmation": 0} in _w1_table("ams_use_case_routes")["rows"]
    assert {"project": "FADS", "use_case": "SR-23.1", "pl": "", "epic": "", "assignee": "", "monitor_only": True} in \
        _w1_table("ams_use_case_fields")["rows"]
    send = next(s for w in w1["workflows"] if w["id"] == "wf_ams_w1_01" for s in w["definition"]["steps"] if s["id"] == "s07c_action")
    assert SR231 in send["params"]["allowed_targets"]
    assert {t["name"]: t["version"] for t in w1["tables"] if t["name"] in (
        "ams_use_case_routes", "ams_use_case_fields", "ams_use_case_keywords")} == {
        "ams_use_case_routes": "1.6.0", "ams_use_case_fields": "1.10.0", "ams_use_case_keywords": "1.6.0"}
    draft = _load(PACKS / "drafts/ams-w1-ticket-coordination.json")
    assert {"use_case": "SR-23.1", "workflow_id": SR231} in next(
        t for t in draft["tables"] if t["name"] == "ams_use_case_routes")["rows"]


def test_w1_the_three_fads_keyword_rows_moved_from_sr_02_1_and_no_vads_row_was_touched():
    rows = _w1_table("ams_use_case_keywords")["rows"]
    mine = [r for r in rows if r["use_case"] == "SR-23.1"]
    assert sorted(r["all_of"][0] for r in mine) == sorted(
        ["(?i)kiểm\\ tra\\ đơn\\ hàng", "(?i)log\\ thao\\ tác", "(?i)thời\\ gian\\ tạo/hoàn\\ tất"])
    assert {(r["project"], r["weight"]) for r in mine} == {("FADS", 1)}
    assert not [r for r in rows if r["use_case"] == "SR-02.1"]
    assert not [r for r in rows if r["project"] == "VADS"]  # nothing of VADS was added or renamed


LOG_TICKETS = [
    "Nhờ kiểm tra đơn hàng, log thao tác của user trên đơn ICT-0002",
    "Check log thao tác của nhân viên trên đơn 3143000001",
    "Cần xem thời gian tạo/hoàn tất của đơn FPT Shop",
]


@pytest.mark.parametrize("text", LOG_TICKETS)
def test_w1_a_fads_log_ticket_routes_to_sr_23_1_and_reverting_the_three_rows_is_red(text):
    assert _route("FADS-1", text) == "SR-23.1"
    reverted = [dict(r, use_case="SR-02.1") if r["use_case"] == "SR-23.1" else r for r in _w1_table("ams_use_case_keywords")["rows"]]
    assert _route("FADS-1", text, rules=reverted) == "SR-02.1" != "SR-23.1"


def test_w1_the_neighbours_keep_their_routes():
    assert _route("TADS-1", "Nhờ kiểm tra log cấp phát hoá đơn điện tử cho đơn 99001") == "SR-22.3"
    assert _route("TADS-1", "Check log thao tác của user trên đơn hàng, hoá đơn điện tử") == "SR-22.3"  # log words alone never take a TADS ticket
    assert _route("FADS-2", "Kiểm tra giúp CTKM KM123 có áp vào đơn 3143000001 ICT không?") == "SR-23.2"
    assert _route("FADS-2", "Nhờ kiểm tra log cấp phát hoá đơn điện tử của đơn ICT-0003") == "SR-23.3"


@pytest.mark.parametrize("text", [
    "Cấp quyền cho user mới vào Jira project FADS",
    "Phân quyền xem báo cáo cho nhân viên shop",
    "Tạo tài khoản cho nhân viên mới trên RSA",
    "Cấp quyền chức năng huỷ đơn cho user shop",
])
def test_w1_a_permission_ticket_is_not_taken_by_sr_23_1(text):
    without = [r for r in _w1_table("ams_use_case_keywords")["rows"] if r["use_case"] != "SR-23.1"]
    assert _route("FADS-3", text) == _route("FADS-3", text, rules=without) != "SR-23.1"  # the SR-23.1 rows never decide it


def test_w1_only_the_three_rows_score_for_sr_23_1_on_a_fads_log_ticket():
    col = _derived("FADS-2", LOG_TICKETS[0])
    assert {r["use_case"] for r in col["kw_hit_rules"]} == {"SR-23.1"}
