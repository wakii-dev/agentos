"""#2126 (spec ams-sr-23-ict-order-checks R-8; decisions-sr23 D-2 / D-3 / D-5 / D-9, T-1…T-5) — wf_ams_sr_23_1
«Check log thao tác của user trên đơn hàng», the ticket side of SR-23.1 in the W2 pack beside SR-23.2 / SR-23.3.

Ticket → «đủ thông tin» gate (ONE table ``ams_ticket_required_fields``, the order code a hard stop) → RSA ICT order
(getOrderCheckSnapshot) → user per step + the substitute completion time → ONE conclusion → evidence image →
WF-W1-02 (the only hand-off and the only write path: its approval card). No hand-off to the log worker: the engine has
no soft hand-off, a refused one would fail the run (review !533 F-1, decisions-sr23 T-7; it comes back with #2127).
Each group is red when its fix is removed (measured, see the stage handoff):

* B1 / B2 — the workflow, its rows in the three shared tables (conclusion ``order_read`` → PL ICT1; the sheet's four
  fields; one pattern per field), the gate, the hand-offs;
* D-9 / T-5 — ONE way to write the completion time for SR-23.1 / 23.2 / 23.3, read from the DATA column
  ``ams_oms_employee_steps.finish_substitute``, no step number / label inside an expression;
* D-2 / T-4 / T-7 — the log is one visible status line, never a conclusion, never ``degraded``, never a claim about a
  hand-over; the only hand-off step is s03e (review !533 F-1);
* review !533 F-2 — the retention age counts from the OMS creation time; date_from / date_to (W1-01's «ngày kiểm tra
  tin PTT») are declared, read by nothing;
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
    SR231, SR232, SR233, _derive, _facts, _missing, _pack, _steps, _table, _text_exprs, _ticket)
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
    # #2259: 1.0.3 — the W1-02 hand-off carries item_key + item_version + single_card
    assert got["version"] == "1.0.6" and got["golden"] == f"services/tests/fixtures/workflow_golden/{SR231}.jsonl"  # #2333  # #2334/#2335: patch bump (ams_w2_conclusions 1.25.0, #2066)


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


def test_the_only_write_path_is_the_w1_02_hand_off():
    steps = _steps(SR231)
    hand = steps["s03e_handoff"]
    assert hand["params"]["allowed_targets"] == ["wf_ams_w1_02"] == [hand["params"]["target_workflow"]]
    w1_02 = next(w for w in _load(W1)["workflows"] if w["id"] == "wf_ams_w1_02")
    assert set(hand["params"]["handoff_inputs"]) <= {i["name"] for i in w1_02["definition"]["inputs"]}
    assert hand["guard"] == "s03b_conclusion.rows_mapped.0.check_id"  # every conclusion hands over (D-5: questions too)


def test_f1_no_hand_off_step_but_s03e_and_no_way_to_the_log_worker():
    """Review !533 F-1 / T-7 (A): a hand-off the target refuses fails the run (no soft hand-off in the engine) — so there
    is none to the log worker. Red when ``s03f`` (or any other hand-off, or LT in any ``allowed_targets``) is back."""
    wf = next(w for w in _pack()["workflows"] if w["id"] == SR231)
    steps = wf["definition"]["steps"]
    assert [s["id"] for s in steps if s["skill_ref"]["skill_id"] == "workflow_handoff"] == ["s03e_handoff"]
    assert not [s["id"] for s in steps if "target_workflow" in (s.get("params") or {}) and s["id"] != "s03e_handoff"]
    assert not [s["id"] for s in steps if "allowed_targets" in (s.get("params") or {}) and s["id"] != "s03e_handoff"]
    assert not [s["id"] for s in steps if s["id"].startswith("s03f")]
    assert "wf_ams_log_trace" not in json.dumps(wf, ensure_ascii=False)  # no step, no text, no declaration reaches it
    # the same in the fragment the pack is generated from
    frag = _load(PACKS / "authoring/fragments/wf_ams_sr_23_1.json")["workflow"]
    assert "wf_ams_log_trace" not in json.dumps(frag, ensure_ascii=False)
    # F-5 (only the log worker's own `live` mode wrote to the ticket): no way to it ⇒ the only writer is W1-02's card
    assert not {"window_from", "window_to", "requester_claim", "expected_events"} & set(re.findall(r"\w+", json.dumps(steps)))


def test_f1_no_sentence_of_any_ticket_note_claims_a_hand_over_that_did_not_happen():
    """Every state of the log line, and every note of the golden: nothing says the log was handed over / is running."""
    bad = r"đã chuyển|chạy bóng|lượt riêng|chưa ghi lên ticket|\(bổ sung\)"
    for row in (_log_scope(), _log_scope(as_of="2026-12-01"), _log_scope(order_code=""), _log_scope(code_valid=0, order_code="")):
        assert not re.search(bad, row["log_note"]), row["log_note"]
    notes = [c["expect"]["decisions"].get("outputs.s03d_ticket_text.rows_derived.0.ticket_note", "") for c in _cases().values()]
    assert len([n for n in notes if n]) >= 10  # the golden pins the note of every case that reads a ticket
    for n in notes:
        assert not re.search(bad, n, re.I), n
    # the derivations that write the note carry no such wording either
    derivs = {d["as"]: d["expr"] for sid in ("s01e_log_scope", "s03d_ticket_text") for d in _steps(SR231)[sid]["params"]["derivations"]}
    assert not [k for k, e in derivs.items() if re.search(bad, e, re.I)]


# ------------------------------------------------------------------- shared tables (B2): one pattern per field
def test_required_field_pattern_one_per_field():
    """The same ``field`` of two use cases that ask for the same thing keeps ONE pattern (red when one is edited)."""
    rows = _table("ams_required_fields")["rows"]
    for field in ("user", "goal"):
        pats = {r["pattern"] for r in rows if r["field"] == field}
        assert len(pats) == 1, (field, pats)
        want = {"SR-22.1", "SR-22.2", "SR-23.1", "SR-23.2", "SR-23.3"} - ({"SR-22.2"} if field == "user" else set())
        assert {r["use_case"] for r in rows if r["field"] == field} == want  # + SR-22.2 (#2090), SR-22.1 (#2132); #2488: SR-22.2 bỏ user
    assert [r["field"] for r in rows if r["use_case"] == "SR-23.1"] == ["action", "user", "goal"]  # the sheet's Bước 1


def test_the_conclusion_row_and_the_pl():
    table = _table("ams_w2_conclusions")
    mine = [r for r in table["rows"] if r["use_case"] == "SR-23.1"]
    assert {(r["project"], r["conclusion"], r["pl"], r["assignee"]) for r in mine} == {("FADS", "order_read", "ICT1", "")}
    assert table["version"] == "1.38.0"  # 1.38.0: INC-21.1 cột pl_classify_only, kết luận không lỗi PL Data (#2515); 1.37.0: INC-06.1 carrier_mismatch / carrier_match + PL1.1 team shipment (#2499); 1.36.0: SR-22.1 order_read team rsa_offline (#2485); 1.35.0: INC-19.1 epic TADS-2778 (#2484); 1.34.0: SR-22.1 every conclusion + reply_* (#2132); 1.17.0: + SR-22.1 (#2132); 1.16.0: + SR-22.2 (#2090)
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
           "goal": "kiểm tra user tạo đơn", "required": _table("ams_required_fields")["rows"], "ticket_error": ""}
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
        expr = _text_exprs(wf_id)["text"]  # #2333: the gate s00r_required builds THE ticket text
        pats = re.findall(r"regex_match\([^,]+, '((?:[^'\\]|\\.)*)'\)", expr)
        assert len(pats) == 2 and all(len(p) <= _MAX_REGEX_PATTERN for p in pats), wf_id
        assert pats[1].endswith("\\\\b[^a-z0-9]*$")  # the WHOLE line must be the courtesy (anchored at its end)
        assert "thanks?(?:\\\\s*you)?" in pats[1]


def test_the_three_workflows_read_the_ticket_with_one_expression():
    got = {}
    for wf_id in THREE:
        ds = _text_exprs(wf_id)  # #2333: the gate s00r_required builds THE ticket text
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
    base = {"as_of": "2026-11-05", "code_valid": 1, "created": "2026-11-04T03:00:00.000Z", "order_code": "ICT-MOCK-0201"}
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
    plain = _log_scope()
    assert plain["log_note"] == "dùng Truy vết thao tác nếu cần"  # T-7: nothing was handed over, so nothing is said to be
    assert (plain["found"], plain["log_expired"]) == (1, 0)
    expired = _log_scope(as_of="2026-12-01")
    assert expired["log_expired"] == 1 and expired["log_note"].startswith("log đã hết hạn lưu (đơn tạo ngày 04/11/2026, ")
    assert "hạn lưu log 7 ngày" in expired["log_note"]
    missing = _log_scope(order_code="")
    assert missing["found"] == 0 and missing["log_note"] == "không tra log — chưa đọc được đơn"
    assert _log_scope(code_valid=0, order_code="")["log_note"] == ""  # no valid code: nothing was asked, nothing to say


def test_t4_the_line_in_the_note_is_tra_log_colon_and_one_line_only():
    row = {"issue_key": "FADS-1", "issue_type": "", "order_code": "ICT-MOCK-0201", "code_valid": 1, "missing": [],
           "order_sentence": "", "people_text": "", "finish_text": "", "order_found": 0, "check_id": "order_read",
           "reason": "r", "pl_row": "ICT1", "assignee_row": "", "evidence_ref": "", "evidence_filename": "x.png",
           "ticket_unread": 0, "ticket_unread_text": ""}
    for note, line in (("dùng Truy vết thao tác nếu cần", "Tra log: dùng Truy vết thao tác nếu cần."),
                       ("không tra log — chưa đọc được đơn", "Tra log: không tra log — chưa đọc được đơn.")):
        got = _derive(SR231, "s03d_ticket_text", [row | {"log_note": note}])[0]["ticket_note"].split("\n")
        assert got.count(line) == 1 and len([x for x in got if x.startswith("Tra log")]) == 1, got
    got = _derive(SR231, "s03d_ticket_text", [row | {"log_note": ""}])[0]["ticket_note"]
    assert "Tra log" not in got  # no valid code ⇒ no line


def test_t4_the_retention_rule_is_the_one_of_sr_02_1_the_window_is_not():
    mine = {d["as"]: d["expr"] for d in _steps(SR231)["s01e_log_scope"]["params"]["derivations"]}
    theirs = {d["as"]: d["expr"] for d in _steps("wf_ams_sr_02_1")["s01i_check_facts"]["params"]["derivations"]}
    for name in ("retention_days", "log_age_days", "retention", "log_expired"):
        assert mine[name] == theirs[name], name  # the expiry is ONE rule (a copy only because the step cannot be shared)
    # SR-02.1 reads two chat boxes as the window; SR-23.1 has none (F-2): the names are gone, not just unused
    assert not {"window_given", "as_of_text"} & set(mine)


def test_f2_the_ptt_dates_of_w1_01_are_declared_and_read_by_nothing_the_age_counts_from_the_oms_creation_time():
    """Review !533 F-2: ``date_from`` / ``date_to`` of W1-01 are the «ngày kiểm tra tin PTT», not a log window. They stay
    declared (W1-01 hands over all 44 keys) but nothing reads them; the retention age counts from the order's createdDate."""
    wf = next(w for w in _pack()["workflows"] if w["id"] == SR231)
    declared = {i["name"]: i for i in wf["definition"]["inputs"]}
    for name in ("date_from", "date_to"):
        assert declared[name]["handoff_only"] is True and "không dùng" in declared[name]["note"]
        assert "PTT" in declared[name]["label"] and "KHÔNG phải khoảng xem log" in declared[name]["note"]
        assert name not in json.dumps(wf["definition"]["steps"]), name  # no step reads, maps or hands them over
    scope = _steps(SR231)["s01e_log_scope"]
    assert set(scope["inputs"]["rows"][0]) == {"as_of", "code_valid", "created", "order_code"}
    exprs = {d["as"]: d["expr"] for d in scope["params"]["derivations"]}
    assert "col['created']" in exprs["log_from"] and "date_" not in exprs["log_from"] + exprs["as_of_eff"]
    # the age is the order's, whatever the ticket's PTT dates (the golden case i_ gives dates two months before)
    d = _cases()["i_ptt_check_dates_are_not_the_log_window"]
    assert (d["trigger"]["inputs"]["date_from"], d["trigger"]["inputs"]["date_to"]) == ("2026-09-01", "2026-09-02")
    dec = d["expect"]["decisions"]
    assert dec["outputs.s01e_log_scope.rows_derived.0.log_expired"] == 0
    assert dec["outputs.s01e_log_scope.rows_derived.0.log_note"] == "dùng Truy vết thao tác nếu cần"
    # without as_of the age counts from the creation date itself (the label says it cannot be the real one)
    no_as_of = _log_scope(as_of=None)
    assert no_as_of["log_expired"] == 0 and "chưa tính được hạn lưu log thật" in no_as_of["as_of_label"]


def test_t4_the_golden_shows_expired_log_as_a_note_without_a_new_conclusion():
    d = _cases()["f_log_expired_is_a_note_not_a_conclusion"]["expect"]["decisions"]
    ok = _cases()["c_complete_ticket_reads_the_order_step_5"]["expect"]["decisions"]
    key = "outputs.s03a_detect.decisions.0.check_id"
    assert d[key] == ok[key] == "order_read" and d["run.status"] == ok["run.status"] == "succeeded"
    assert d["outputs.s03e_handoff.target_workflow"] == ok["outputs.s03e_handoff.target_workflow"] == "wf_ams_w1_02"
    assert "Tra log: log đã hết hạn lưu (" in d["outputs.s03d_ticket_text.rows_derived.0.ticket_note"]
    assert "Tra log: dùng Truy vết thao tác nếu cần." in ok["outputs.s03d_ticket_text.rows_derived.0.ticket_note"]
    # no golden case expects a step of the log worker any more
    assert not [k for c in _cases().values() for k in c["expect"]["decisions"] if k.startswith("outputs.s03f")]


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
    assert {"use_case": "SR-23.1", "workflow_id": SR231, "needs_confirmation": 0, "concludes": True} in _w1_table("ams_use_case_routes")["rows"]
    assert {"project": "FADS", "use_case": "SR-23.1", "pl": "", "epic": "", "assignee": "", "monitor_only": True,
            "monitor_ams_required": False} in \
        _w1_table("ams_use_case_fields")["rows"]
    send = next(s for w in w1["workflows"] if w["id"] == "wf_ams_w1_01" for s in w["definition"]["steps"] if s["id"] == "s07c_action")
    assert SR231 in send["params"]["allowed_targets"]
    assert {t["name"]: t["version"] for t in w1["tables"] if t["name"] in (
        "ams_use_case_routes", "ams_use_case_fields", "ams_use_case_keywords")} == {
        "ams_use_case_routes": "1.14.0", "ams_use_case_fields": "1.28.0", "ams_use_case_keywords": "1.17.0"}  # #2465: W1-01 1.63.0 (SR-04.2 confirm); #2413 none_of column + INC-03.1 / 03.2 / 05.1 rows; #2414 TADS · INC-06.1 fields row; #2321 FADS · INC-02.1 fields row; #2302 INC-12.3 route / keywords, INC-12.x fields (ci sync: above 1.11.0 / 1.21.0 / 1.13.0); #2053 INC-02.3 target + five FADS keyword rows (W1-01 1.50.0, ams_use_case_keywords 1.13.0); #2205 + SR-24.01 (ci had 1.10.0 / 1.20.0 / 1.11.0); #2293 INC-13.1 route / fields / keyword; fields 1.19.0: INC-19.1 monitor_ams_required (#2219); fields 1.18.0: INC-07.1 monitor_ams_required (#2177); fields 1.17.0: SR-05.1 (#2263); fields 1.16.0: SR-22.2 monitor_ams_required (#2090); #2253 INC-20.1 merged (routes 1.9.0, keywords 1.10.0); fields 1.15.0: INC-11.1 VADS (#2091); 1.14.0: monitor_ams_required (#2218); 1.13.0: INC-14.1 (#2171); + SR-22.1 (#2132); 1.7.0 / 1.11.0 / 1.7.0: + SR-22.2 (#2090); keywords 1.8.0 voucher + KM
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
    # #2132: «log thao tác» on TADS is SR-22.1's row ⇒ a ticket asking log AND HĐĐT ties ⇒ no route, AMS confirms
    assert _route("TADS-1", "Check log thao tác của user trên đơn hàng, hoá đơn điện tử") == ""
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
