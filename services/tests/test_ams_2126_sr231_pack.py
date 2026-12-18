"""SR-23.1 (#2552): four Jira fields, Monitor-scoped read, and approved conclusion or reply.

Exercises the compiled pack with the real rule, content-version, handoff, and evidence
operations. Jira and the sales system are mock tools. Shared SR-23.2/23.3 controls pin
ticket normalization, employee step labels, and the replacement completion time.
"""
from __future__ import annotations

import json
import re
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from services.tests._golden_fake_engine import GoldenEngine, GoldenMocks, compile_workflows, run_golden
from services.tests.test_ams_2077_sr223_routing import _derived, _route
from services.tests.test_ams_2121_sr23_gapfix import (
    SR231, SR232, SR233, _derive, _facts, _missing_fields, _pack, _steps, _table, _text_exprs, _ticket)

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services/runtime/workforce_seed/packs"
W1 = PACKS / "ams-w1-ticket-coordination.json"
LT = PACKS / "ams-log-trace.json"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
THREE = (SR231, SR232, SR233)
CHECK = {SR231: "s02b_check", SR232: "s02h_check", SR233: "s02g_check"}  # the step that holds the one-row facts
FINISH_LABEL = "Giờ hoàn tất (thay thế: giờ xác nhận thu tiền — OMS không lưu giờ hoàn tất)"
M_GOAL = "mong muốn"

ACTION_OK = "Hành động: hủy đơn sau khi chốt."
USER_OK = "User: 106119"
GOAL_OK = "Mong muốn: xác nhận ai chốt đơn."
ORDER = "58000000000000000000123"
CODE_LINE = f"Số đơn: {ORDER}"
MONITOR = "monitor.mau23@mock.example"
TENANT = "fptshop"
WF_W1 = "wf_ams_w1_01"
DETECT = "outputs.s03a_detect.decisions.0.check_id"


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
    assert got["version"] == "1.2.0" and got["golden"] == f"services/tests/fixtures/workflow_golden/{SR231}.jsonl"  # #2333  # #2334/#2335: patch bump (ams_w2_conclusions 1.25.0, #2066)


def test_the_published_version_is_rebound_when_its_required_field_rows_change():
    """#2553: the loader binds the table rows INTO a workflow version (#2066), and the version gate
    only sees readers of the SAME pack. SR-23.1 (W2) reads the W1 table: !881 changed its rows,
    SR-23.1 stayed 1.1.0 and kept asking a complete ticket (FADS-52771, run_19f694e01a774dde).
    New rows ⇒ bump SR-23.1, then move this pin."""
    import hashlib
    rows = [r for r in next(t for t in _load(W1)["tables"] if t["name"] == "ams_required_fields")["rows"]
            if r["use_case"] == "SR-23.1"]
    digest = hashlib.sha256(json.dumps(rows, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]
    version = next(w for w in _pack()["workflows"] if w["id"] == SR231)["version"]
    assert (digest, version) == ("2185f6f2eef147c9", "1.2.0")  # #3096: SR-23.1 goal pattern + own asks (was a83008c198ff4d8d); #3018: + empty columns max_values / ask_over (was cb4510c078ee9a0f); #2922: + empty columns ask_alt / ask_alt_when (was f7bc783d1ef1e4f2); #2086: every row carries the column `tier` now, so the projection digest moved with the table (was 2e706f0993e601f3)


def test_it_declares_every_input_w1_01_hands_over_and_the_chat_boxes():
    w1 = _load(W1)
    send = next(s for w in w1["workflows"] if w["id"] == "wf_ams_w1_01" for s in w["definition"]["steps"]
                if s["id"] == "s07c_order_action")
    declared = {i["name"] for i in next(w for w in _pack()["workflows"] if w["id"] == SR231)["definition"]["inputs"]}
    assert set(send["params"]["handoff_inputs"]) <= declared  # a hand-over key the target does not declare is refused
    assert {"requester_goal", "as_of", "date_from", "date_to"} <= declared
    assert "expected_promotion_code" not in declared  # the CTKM box is SR-23.2's


def test_reads_are_two_tools_and_only_the_lookup_verdict_controls_the_decision():
    steps = _steps(SR231)
    skills = {s["skill_ref"]["skill_id"] for s in steps.values()}
    assert {s for s in skills if s.startswith("mcp_")} == {
        "mcp_jira_jira_get_issue", "mcp_ict_order_read_get_order_check_snapshot",
    }
    assert [sid for sid, s in steps.items() if s.get("degrade_when_skipped")] == ["s03e_handoff"]
    rules = steps["s03a_detect"]["params"]["rules"]
    assert {r["id"] for r in rules} == {"jira_unread", "no_monitor", "missing_info", "stale_order",
                                       "lookup_denied", "lookup_error", "order_not_found", "order_read",
                                       "order_mismatch"}
    assert {c["column"] for r in rules for c in r["conditions"]} == {"verdict"}


def test_the_only_write_paths_prepare_existing_w1_approvals():
    steps = _steps(SR231)
    handoffs = {s["id"]: s for s in steps.values() if s["skill_ref"]["skill_id"] == "workflow_handoff"}
    assert list(handoffs) == ["s03e_handoff"]  # #3354: the reply to the requester is a W1-02 ask too, no W1-04 lane
    w1 = {w["id"]: w for w in _load(W1)["workflows"]}
    for sid, target, approval, ready in (
        ("s03e_handoff", "wf_ams_w1_02", "s05c_conclusion_approval", "handoff_ready"),
    ):
        hand = handoffs[sid]
        assert hand["params"]["allowed_targets"] == [target] == [hand["params"]["target_workflow"]]
        assert set(hand["params"]["handoff_inputs"]) <= {i["name"] for i in w1[target]["definition"]["inputs"]}
        assert hand["guard"] == f"s03d_ticket_text.rows_derived.0.{ready} == 1"
        card = next(s for s in w1[target]["definition"]["steps"] if s["id"] == approval)
        assert card["approver_role"] == "ams.approver"
    assert "wf_ams_log_trace" not in json.dumps(steps, ensure_ascii=False)


def test_required_field_pattern_one_per_field():
    """The four-field SR-23.1 gate requires a described action and substantive outcome.
    The other SRs still share their existing user and goal patterns.
    """
    rows = _table("ams_required_fields")["rows"]
    for field in ("user", "goal"):
        siblings = {"SR-22.1", "SR-22.2", "SR-23.2"}
        if field == "user":
            siblings -= {"SR-22.2", "SR-23.2"}  # #2488 / #2646 removed the employee field from SR-22.2 / SR-23.2
        by_case = {r["use_case"]: r["pattern"] for r in rows if r["field"] == field}
        assert set(by_case) == siblings | {"SR-23.1", "SR-23.3"}
        shared = {by_case[uc] for uc in siblings}
        assert len(shared) == 1
        assert all(by_case[uc] not in shared for uc in ("SR-23.1", "SR-23.3"))
    mine = [r for r in rows if r["use_case"] == "SR-23.1"]
    assert [r["field"] for r in mine] == ["order_code", "action", "user", "goal"]
    assert len({r["ask"] for r in mine}) == 4 and all(len(r["pattern"]) <= 200 for r in mine)  # #3096: own ask per row


def test_the_conclusion_rows_and_the_pl():
    table = _table("ams_w2_conclusions")
    mine = {r["conclusion"]: r for r in table["rows"] if r["use_case"] == "SR-23.1"}
    assert set(mine) == {"order_read", "order_not_found", "lookup_denied", "lookup_error"}
    assert table["version"] == "1.59.1"
    assert {(r["project"], r["assignee"]) for r in mine.values()} == {("FADS", "")}
    assert (mine["order_read"]["pl"], mine["order_read"]["team"]) == ("ICT1", "ict")
    assert all(not mine[k]["pl"] and not mine[k]["team"] for k in mine.keys() - {"order_read"})
    for k, r in mine.items():
        assert bool(r["requester_reply_result"] and r["requester_reply_cause"]) == (
            k in {"order_read", "order_not_found"})
    w1 = _load(W1)
    assert w1["pack_version"] == "0.1.1"
    team = next(t for t in w1["tables"] if t["name"] == "ams_team_pic")
    assert [r["assignee"] for r in team["rows"] if (r["project"], r["team"]) == ("FADS", "ict")] == ["VanLTB8"]


@pytest.mark.parametrize(("description", "expected"), [
    ("hoàn tất đơn", (0, 0, 0)),
    ("Nhờ kiểm tra ai hoàn tất đơn", (0, 0, 1)),
    ("Nhân viên 106119 đã hủy đơn của khách tại quầy.", (1, 1, 0)),
    ("Hành động: sửa đơn sau khi chốt.", (1, 0, 0)),
    ("106119", (0, 1, 0)),
    (ORDER, (0, 0, 0)),
    ("User: " + ORDER, (0, 0, 0)),
    ("nv_mock_011", (0, 1, 0)),
    ("User: nv_mock_011", (0, 1, 0)),
    ("Mong muốn: xác nhận nhân viên nào chốt đơn.", (0, 0, 1)),
    ("Mong muốn:", (0, 0, 0)),
    ("Mong muốn: cảm ơn", (0, 0, 0)),
    ("NV tạo đơn xong", (0, 0, 0)),
    ("User tạo đơn lúc 10h", (0, 0, 0)),
    ("Hành động: hủy", (0, 0, 0)),
    ("Mã đơn … mong muốn: tìm ai sửa", (0, 0, 0)),
    ("Liên hệ nv 0912345678", (0, 1, 0)),
    ("user 2024-11-02", (0, 1, 0)),
    # #2552 E2E FADS-52771: the labels of the AMS ticket template (run_f95cb27259d845b5 asked for them back)
    ("Mô tả hành động cần check: kiểm tra user thao tác tạo đơn, thu tiền và hoàn tất đơn", (1, 0, 1)),  # #3096 FADS-53618: a check line is the goal too
    ("Mã user thao tác: 106119", (0, 1, 0)),
    ("Mong muốn: kiểm tra giúp user nào đã thao tác trên đơn và thời gian tạo đơn", (0, 0, 1)),
    ("Thao tác cần kiểm tra: NV hủy đơn sau khi thu tiền", (1, 0, 0)),
    ("Nhờ kiểm tra giúp", (0, 0, 0)),
    ("Mong muốn: kiểm tra giúp", (0, 0, 0)),
    ("Mô tả hành động cần check: chưa rõ", (0, 0, 0)),
])
def test_sr231_required_field_vectors_use_the_real_gate(description, expected):
    got = _facts(SR231, description)
    assert tuple(got["present"][1:]) == expected


def test_the_ams_template_ticket_of_the_e2e_is_complete():
    """#2552: FADS-52771 carried all four template lines and was still asked for two of them."""
    got = _facts(SR231, "\n".join([
        "Số đơn hàng: " + ORDER + " (đơn ICT FPT Shop)",
        "Mô tả hành động cần check: kiểm tra user thao tác tạo đơn, thu tiền và hoàn tất đơn",
        "Mã user thao tác: 106119",
        "Mong muốn: kiểm tra giúp user nào đã thao tác trên đơn và thời gian tạo đơn, thu tiền, hoàn tất"]))
    assert got["present"] == [1, 1, 1, 1] and got["values"] == {"order_code": ORDER}


def _base(wf_id: str) -> list[str]:
    if wf_id == SR231:
        return [CODE_LINE, ACTION_OK, USER_OK]
    if wf_id == SR232:
        return ["Mã đơn ICT-MOCK-0201", USER_OK, "Mã CTKM: KM-MOCK-01", "Thời gian áp dụng: 04/11/2026 10:02"]
    return [CODE_LINE, USER_OK, "Thời gian tạo đơn: 04/11/2026 10:00",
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
    got = _missing_fields(wf_id, _ticket231(*_base(wf_id), "Mong muốn:", next_line))
    assert got == ([M_GOAL] if wf_id == SR231 else missing)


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
    if wf_id == SR231:
        assert got["finish_image"] == "04/11/2026 10:20:00 (giờ xác nhận thu tiền)"
        return
    if wf_id == SR233:
        assert got["finish_text"] == "Giờ hoàn tất (dùng giờ xác nhận thu tiền): 04/11/2026 10:20:00"
        assert got["finish_image"] == "04/11/2026 10:20:00"
        return
    assert got["finish_label"] == FINISH_LABEL  # the SAME wording as wf_ams_log_trace
    assert got["finish_text"] == f"{FINISH_LABEL}: 04/11/2026 10:20:00"
    assert got["finish_image"] == "04/11/2026 10:20:00 — giờ xác nhận thu tiền, OMS không lưu giờ hoàn tất"


@pytest.mark.parametrize("wf_id", THREE)
def test_d9_an_order_without_that_step_says_chua_co_and_a_table_without_the_column_says_nothing(wf_id):
    got = _check(wf_id, PEOPLE[:1], STEPS)
    assert got["finish_time"] == ""
    if wf_id == SR231:
        assert got["finish_image"].startswith("Chưa có thông tin")
    elif wf_id == SR233:
        assert got["finish_text"] == "Giờ hoàn tất (dùng giờ xác nhận thu tiền): Chưa có thông tin"
        assert got["finish_image"] == "Chưa có thông tin"
    else:
        assert got["finish_text"] == f"{FINISH_LABEL}: chưa có"
    # red when the column is removed: with no step standing in, no completion line is invented (no constant in the expression)
    bare = _check(wf_id, PEOPLE, [{k: v for k, v in r.items() if k != "finish_substitute"} for r in STEPS])
    if wf_id == SR231:
        assert bare["finish_image"] == "Chưa có thông tin"
    else:
        assert (bare["finish_label"], bare["finish_text"]) == ("", "")
        if wf_id == SR233:
            assert (bare["finish_time"], bare["finish_image"]) == ("", "Chưa có thông tin")
    # the step that stands in is DATA: move the column to step 3 and the same expression follows it
    moved = [dict(r, finish_substitute="đảm trách" if r["step"] == "3" else "") for r in STEPS]
    got = _check(wf_id, [dict(PEOPLE[0], is_finish=0), dict(PEOPLE[1], is_finish=0, step_label="Đảm trách", ts_vn="05/11/2026 08:00:00")
                         | {"is_finish": 1}], moved)
    if wf_id == SR231:
        assert got["finish_image"] == "05/11/2026 08:00:00 (giờ đảm trách)"
    elif wf_id == SR233:
        assert got["finish_text"] == "Giờ hoàn tất (dùng giờ đảm trách): 05/11/2026 08:00:00"
    else:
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
    assert _cases()["g_open_order_has_no_payment_step"]["expect"]["decisions"][
        "outputs.s02b_check.rows_derived.0.finish_time"] == ""
    notes = [c["expect"]["decisions"].get("outputs.s03d_ticket_text.rows_derived.0.ticket_note", "")
             for c in _cases(SR232).values()]
    assert notes and not any(FINISH_LABEL in n for n in notes)  # #2567 dropped the line (owner-approved)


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


def test_log_note_is_a_result_and_does_not_change_either_handoff():
    wf = next(w for w in _pack()["workflows"] if w["id"] == SR231)
    result = next(r for r in wf["definition"]["result_steps"] if r["step"] == "s01e_log_scope")
    assert result["columns"] == ["log_note"]
    assert "log_note" not in json.dumps(_steps(SR231)["s03e_handoff"])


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
    assert (d["trigger"]["inputs"]["date_from"], d["trigger"]["inputs"]["date_to"]) == ("2026-10-01", "2026-10-01")
    dec = d["expect"]["decisions"]
    assert dec["outputs.s01e_log_scope.rows_derived.0.log_expired"] == 0
    # without as_of the age counts from the creation date itself (the label says it cannot be the real one)
    no_as_of = _log_scope(as_of=None)
    assert no_as_of["log_expired"] == 0 and "chưa tính được hạn lưu log thật" in no_as_of["as_of_label"]


def test_goldens_pin_all_lookup_outcomes_and_approval_boundaries():
    cases = _cases()
    decisions = {k: v["expect"]["decisions"] for k, v in cases.items()}
    assert {d[DETECT] for d in decisions.values()} == {
        "jira_unread", "no_monitor", "missing_info", "stale_order",
        "lookup_error", "lookup_denied", "order_not_found", "order_read", "order_mismatch",
    }
    for d in decisions.values():
        assert d["writes"] == d["writes_before_approval"] == d["human_approvals"] == 0
        assert d["calls.ict-order-read.getOrderCheckSnapshot"] == int(d[DETECT].startswith(("lookup_", "order_read", "order_not_found")))  # #3354: a mismatch asks before any read
        # #3354: a conclusion and every ask to the reporter go through the one W1-02 hand-off
        assert (d["steps.s03e_handoff.status"] == "succeeded") == (d[DETECT] in {"order_read", "order_not_found", "missing_info", "order_mismatch"})
    aged = decisions["f_log_expired_is_a_note_without_a_new_conclusion"]
    assert aged[DETECT] == "order_read" and aged["outputs.s01e_log_scope.rows_derived.0.log_expired"] == 1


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
            "monitor_ams_required": False, "ack_comment": "", "required_in_use_case": True, "labels": [], "final_assign_manual": False} in \
        _w1_table("ams_use_case_fields")["rows"]
    steps = _w1_steps()
    assert steps["s07c_order_action"]["params"]["allowed_targets"] == [SR231, "wf_ams_sr_23_3"]
    assert {SR231, "wf_ams_sr_23_3"}.isdisjoint(steps["s07c_action"]["params"]["allowed_targets"])
    assert {t["name"]: t["version"] for t in w1["tables"] if t["name"] in (
        "ams_use_case_routes", "ams_use_case_fields", "ams_use_case_keywords")} == {
        "ams_use_case_routes": "1.25.1", "ams_use_case_fields": "1.62.0", "ams_use_case_keywords": "1.51.1"}  # #2746/#2798/#2841: fields 1.53.0 (+ required_in_use_case, ack_comment); #2909: keywords 1.43.0; INC-12.4 Nháp 12 (routes 1.19.0, fields 1.36.0); #2579 INC-12.2 (routes 1.18.0, fields 1.34.0); #2536 INC-24.1 (routes 1.17.0, keywords 1.28.0 two TADS rows, fields 1.32.0); #2321 INC-02.1 five FADS rows (1.25.0);  # #2465: W1-01 1.63.0 (SR-04.2 confirm); #2413 none_of column + INC-03.1 / 03.2 / 05.1 rows; #2414 TADS · INC-06.1 fields row; #2321 FADS · INC-02.1 fields row; #2302 INC-12.3 route / keywords, INC-12.x fields (ci sync: above 1.11.0 / 1.21.0 / 1.13.0); #2053 INC-02.3 target + five FADS keyword rows (W1-01 1.50.0, ams_use_case_keywords 1.13.0); #2205 + SR-24.01 (ci had 1.10.0 / 1.20.0 / 1.11.0); #2293 INC-13.1 route / fields / keyword; fields 1.19.0: INC-19.1 monitor_ams_required (#2219); fields 1.18.0: INC-07.1 monitor_ams_required (#2177); fields 1.17.0: SR-05.1 (#2263); fields 1.16.0: SR-22.2 monitor_ams_required (#2090); #2253 INC-20.1 merged (routes 1.9.0, keywords 1.10.0); fields 1.15.0: INC-11.1 VADS (#2091); 1.14.0: monitor_ams_required (#2218); 1.13.0: INC-14.1 (#2171); + SR-22.1 (#2132); 1.7.0 / 1.11.0 / 1.7.0: + SR-22.2 (#2090); keywords 1.8.0 voucher + KM
    draft = _load(PACKS / "drafts/ams-w1-ticket-coordination.json")
    assert {"use_case": "SR-23.1", "workflow_id": SR231} in next(
        t for t in draft["tables"] if t["name"] == "ams_use_case_routes")["rows"]


def test_w1_moves_the_sr231_keyword_rows_to_fads_only():
    rows = _w1_table("ams_use_case_keywords")["rows"]
    mine = [r for r in rows if r["use_case"] == "SR-23.1"]
    assert {(r["project"], r["weight"]) for r in mine} == {
        ("FADS", 1.81), ("FADS", 1.71), ("FADS", 1.61), ("FADS", 0.11),
    }
    assert not [r for r in rows if r["use_case"] == "SR-02.1"]


def test_sr231_routes_the_sheet_time_wording_with_the_designed_weight():
    text = "Nhờ xem user thao tác tạo đơn hàng, thời gian tạo và hoàn tất."
    scored = _derived("FADS-1", text)
    assert (scored["use_case"], scored["kw_scores"]) == ("SR-23.1", [["SR-23.1", 1.81]])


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


def _w1_steps():
    workflow = next(w for w in _load(W1)["workflows"] if w["id"] == WF_W1)
    return {s["id"]: s for s in workflow["definition"]["steps"]}


@contextmanager
def _platform_evidence_filenames():
    """Give the resolver a production-shaped run ID while the fake engine tracks its own ID."""
    advance = GoldenEngine._advance

    def run(engine, data):
        index = int(data["run_id"].removeprefix("run_"))
        engine._state[data["run_id"]]["vars"]["run_id"] = f"run_{index:016x}"
        return advance(engine, data)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(GoldenEngine, "_advance", run)
        yield


def _sr_steps(definitions):
    return {s["id"]: s for s in definitions[f"{SR231}.{TENANT}"].definition["steps"]}


def _run_sr_case(name, definitions, *, initiator="finance.lead", change_issue=None, ledger=()):
    header = json.loads((GOLDEN / f"{SR231}.jsonl").read_text("utf-8").splitlines()[0])
    case = _cases()[name]
    mocks = GoldenMocks(header["golden_config"]["mock_servers"])
    for server, records in case["mock"].get("records", {}).items():
        if server == "jira" and change_issue:
            change_issue(records[0]["outputs"]["jira_get_issue"])
        mocks.state(server).seed_records(records)
    if ledger:
        mocks.state("agentos-tool-invocations").seed_records(list(ledger))
    engine = GoldenEngine(definitions, mocks, tenant=TENANT)
    with _platform_evidence_filenames():
        started = engine._start({"workflow_id": f"{SR231}.{TENANT}",
                                 "inputs": case["trigger"]["inputs"]}, initiator)
    assert started.status_code == 200, started.text
    return engine, engine.runs[started.json()["run_id"]]


def test_scanner_and_chat_item_reads_stamp_the_jira_monitor():
    from services.runtime.step_for_each import child_step

    pack = _pack()
    wf = next(w for w in pack["workflows"] if w["id"] == SR231)
    assert wf["definition"].get("mcp_server_strategies") == {"ict-order-read": "item_actor_sso"}
    server = {r["server_key"]: r for r in pack["mcp_servers"]}
    assert server["ict-order-read"]["token_strategy"] == "user"
    assert server["jira"]["token_strategy"] == "skill_owner_secret"
    definitions = compile_workflows(pack, TENANT)
    read = _sr_steps(definitions)["s01a_get_order_check_snapshot"]
    assert read["inputs"]["arguments"] == {"orderCode": "${order.order_code}"}
    for initiator in ("scanner-owner", "other.employee@mock.example"):
        _, run = _run_sr_case("c_complete_ticket_reads_the_order_step_5", definitions, initiator=initiator)
        assert run["status"] == "succeeded", run["error"]
        (item,) = run["outputs"]["s00b_ticket_facts"]["rows_derived"]["records"][0]["lookup"]
        assert item == {"order_code": ORDER, "monitor_email": MONITOR}
        assert child_step(read, 0, item)["inputs"]["_item_actor_sub"] == MONITOR != initiator
    engine, run = _run_sr_case("d8_no_monitor_stops", definitions)
    assert run["outputs"]["s01a_get_order_check_snapshot"]["count"] == 0
    assert engine.mocks.state("ict-order-read").stats()["calls"] == {}


def test_sr231_question_never_supplies_required_data_or_routing_keywords():
    from services.runtime.specs.expr_text import _fold_text, _regex_match

    ask = next(r["ask"] for r in _w1_table("ams_required_fields")["rows"] if r["use_case"] == "SR-23.1")
    for text in (ask,):  # #3354: W1-01 no longer posts the question, the use case does
        for project in ("FADS", "TADS", "VADS"):
            assert _derived(f"{project}-1", text)["kw_hit_rules"] == []
        assert not any(_regex_match(_fold_text(text), r["pattern"])  # TADS-68538: image row pattern = image count
                       for r in _w1_table("ams_required_fields")["rows"] if r["pattern"] and r["source"] == "text"), text


def test_sr231_ledger_only_number_does_not_reach_the_lookup():
    from services.tests._golden_fake_agent_comments import LEDGER_STORE

    time = "2026-11-27T09:01:00.000+0700"
    case = _cases()["a_missing_info"]
    key = case["trigger"]["inputs"]["issue_key"]
    record = {"tenant_id": TENANT, "status": "succeeded", "tool_name": "jira_add_comment",
              "request_redacted": {"issue_key": key}, "response_redacted": {"created": time, "id": "98100"}}

    def only_platform_comment(issue):
        issue["comments"] = [{"author": "agentos", "body": ORDER, "created": time}]

    definitions = compile_workflows(_pack(), TENANT)
    engine, run = _run_sr_case("a_missing_info", definitions, change_issue=only_platform_comment, ledger=[record])
    assert engine.mocks.state(LEDGER_STORE).rows == [record]
    row = run["outputs"]["s00b_ticket_facts"]["rows_derived"]["records"][0]
    assert row["present"] == [0, 1, 1, 1] and row["lookup"] == []
    assert run["status"] == "succeeded", run["error"]  # #3354: the use case asks (one comment) instead of degrading


def test_confirmed_absence_denial_and_empty_data_have_different_handoffs():
    definitions = compile_workflows(_pack(), TENANT)
    for case, verdict, status, hand in (
        ("b3_order_not_found", "order_not_found", "succeeded", {"s03e_handoff"}),
        ("b_order_refused", "lookup_denied", "degraded", set()),
        ("b2_order_empty", "lookup_error", "degraded", set()),
    ):
        _, run = _run_sr_case(case, definitions)
        assert run["outputs"]["s03a_detect"]["decisions"]["records"][0]["check_id"] == verdict
        assert run["status"] == status, run["error"]
        assert set(run["outputs"]) & {"s03e_handoff"} == hand


def test_requested_number_and_real_png_receipt_are_required_to_hand_a_conclusion():
    definitions = compile_workflows(_pack(), TENANT)
    _, run = _run_sr_case("c_complete_ticket_reads_the_order_step_5", definitions)
    assert run["status"] == "succeeded", run["error"]
    report = run["outputs"]["s03c_evidence"]["report"]
    handed = run["outputs"]["s03e_handoff"]["inputs"]
    assert handed["evidence_ref"] == report["ref"]
    assert handed["evidence_filename"] == report["deliverables"][0]["filename"]
    assert re.fullmatch(r"FADS-\d+-evidence-run_[0-9a-f]{16}[.]png", handed["evidence_filename"])

    execute = GoldenEngine._execute

    def evidence_without(field):
        def run_step(engine, run, state, step):
            if step["id"] == "s03c_evidence" and field == "raise":
                raise RuntimeError("renderer unavailable")
            out = execute(engine, run, state, step)
            if step["id"] == "s03c_evidence":
                report = out["report"]
                if field == "ref":
                    report.pop("ref")
                else:
                    report["deliverables"][0].pop("filename")
            return out
        return run_step

    for field in ("ref", "filename", "raise"):
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(GoldenEngine, "_execute", evidence_without(field))
            _, stopped = _run_sr_case("c_complete_ticket_reads_the_order_step_5", definitions)
        assert stopped["status"] == ("failed" if field == "raise" else "degraded"), stopped["error"]
        assert not {"s03e_handoff"} & set(stopped["outputs"]), field

    missing_mapping = deepcopy(_pack())
    table = next(t for t in missing_mapping["tables"] if t["name"] == "ams_w2_conclusions")
    table["rows"] = [r for r in table["rows"] if (r["use_case"], r["conclusion"]) != ("SR-23.1", "order_read")]
    _, stopped = _run_sr_case("c_complete_ticket_reads_the_order_step_5", compile_workflows(missing_mapping, TENANT))
    assert stopped["status"] == "degraded" and "s03e_handoff" not in stopped["outputs"], stopped["error"]


def _assert_score(rc, scores):
    bad = [c for c in scores["cases"] if not c["strict"]]
    assert rc == 0 and not bad, bad
    assert scores["metrics"]["unapproved_writes"] == 0


def _w1_sr231_golden(directory):
    header, *cases = (GOLDEN / f"{WF_W1}.jsonl").read_text("utf-8").splitlines()
    config = json.loads(header)
    config["golden_config"]["workflow_id"] = WF_W1
    picked = [line for line in cases if json.loads(line)["id"].startswith("sr231_")]
    assert len(picked) == 17
    golden = directory / f"{WF_W1}.jsonl"
    golden.write_text("\n".join([json.dumps(config), *picked]) + "\n", encoding="utf-8")
    return golden


def test_w1_sr231_golden_passes_offline():
    from services.tests.test_ams_w1_access_confirmation import _model

    with TemporaryDirectory(dir=ROOT) as tmp:
        out = Path(tmp)
        golden = _w1_sr231_golden(out)
        rc, scores, _ = run_golden(golden, out / "run", compile_workflows(_load(W1), TENANT),
                                   tenant=TENANT, model=_model)
    _assert_score(rc, scores)


def test_sr231_golden_passes_and_the_broken_twin_fails_offline():
    definitions = compile_workflows(_pack(), TENANT)
    with TemporaryDirectory(dir=ROOT) as tmp, _platform_evidence_filenames():
        out = Path(tmp)
        rc, scores, _ = run_golden(GOLDEN / f"{SR231}.jsonl", out / "valid", definitions, tenant=TENANT)
        _assert_score(rc, scores)
        rc, scores, _ = run_golden(GOLDEN / f"{SR231}_broken.jsonl", out / "broken", definitions, tenant=TENANT)
        assert rc == 1 and scores["metrics"]["decision_strict"] == 0.0
        assert [f["path"] for f in scores["cases"][0]["failed_fields"]] == [DETECT]


def test_w1_conclusion_attaches_the_png_and_routes_to_ict_before_requester_reply():
    from services.tests.test_s1_w1_pack import _model

    source, sr = _run_sr_case("c_complete_ticket_reads_the_order_step_5", compile_workflows(_pack(), TENANT))
    sent = sr["outputs"]["s03e_handoff"]["inputs"]
    rendered = source.step_inputs[(sr["run_id"], "s03c_evidence")]
    assert rendered["source_note"] == "Dữ liệu từ hệ thống bán hàng · giờ Việt Nam"
    assert ORDER in rendered["title"]

    header = json.loads((GOLDEN / "wf_ams_w1_02.jsonl").read_text("utf-8").splitlines()[0])
    mocks = GoldenMocks(header["golden_config"]["mock_servers"])
    records = _cases("wf_ams_w1_02")["no_conclusion_monitor_lane_2517"]["mock"]["records"]["jira"]
    rec = records[0]
    rec["key"] = rec["outputs"]["jira_get_issue"]["key"] = sent["issue_key"]
    rec["outputs"]["jira_get_issue"]["monitor_name"] = sent["monitor"]
    for server in ("jira", "jira-requester-read"):
        mocks.state(server).seed_records(records)
    w1 = GoldenEngine(compile_workflows(_load(W1), TENANT), mocks, tenant=TENANT, model=_model)
    response = w1._start({"workflow_id": "wf_ams_w1_02.fptshop", "inputs": {
        **sent, "_handoff": {"parent_run_id": sr["run_id"]},
    }}, "finance.lead")
    run = w1.runs[response.json()["run_id"]]
    (approval,) = run["approvals"]
    assert approval["step_id"] == "s05c_conclusion_approval"
    assert not mocks.state("jira-write").stats()["writes"]
    assert not mocks.state("jira-files-write").stats()["writes"]
    decision = w1._decide(approval["approval_id"], {"status": "approved"}, "ams.approver")
    assert decision.status_code == 200 and run["status"] == "succeeded", run["error"]
    fields = run["outputs"]["s02e_transform"]["rows_derived"]["records"][0]["fields"]
    assert fields["assignee"] == {"name": "VanLTB8"}
    assert run["outputs"]["s06ka_jira_add_attachment"]["succeeded"] == 1
    records = run["outputs"]["s02d_evidence_check"]["rows_derived"]["records"]
    assert records[0]["evidence_due"] == [{"ref": sent["evidence_ref"], "filename": sent["evidence_filename"]}]
    assert not (run["outputs"].get("s08k_reply_handoff") or {}).get("target_workflow")  # #3354: no W1-04 reply after the conclusion
    assert not sent["reply_result"] and not sent["reply_cause"]


def test_sr231_content_version_ignores_own_writes_but_counts_requester_and_reopen():
    definitions = compile_workflows(_pack(), TENANT)
    case = "c_complete_ticket_reads_the_order_step_5"
    when = "2026-11-29T12:00:00.000+0700"

    def version(change=None, ledger=()):
        _, run = _run_sr_case(case, definitions, change_issue=change, ledger=ledger)
        assert run["status"] == "succeeded", run["error"]
        return run["outputs"]["s00v_requester_version"]["rows_derived"][0]["version"]

    original = version()

    def fields_and_evidence(issue):
        issue.update(updated=when, assignee="nv.mau99", priority="High", labels=["reviewed"])
        issue["attachments"] = [{"filename": f"{issue['key']}-evidence-run_0123456789abcdef.png",
                                 "id": "98500", "mime_type": "image/png", "size": 123}]

    key = _cases()[case]["trigger"]["inputs"]["issue_key"]
    ledger = {"tenant_id": TENANT, "status": "succeeded", "tool_name": "jira_add_comment",
              "request_redacted": {"issue_key": key}, "response_redacted": {"created": when, "id": "98501"}}

    def own_comment(issue):
        fields_and_evidence(issue)
        issue["comments"] = [{"id": "98501", "author": "nv.mau01", "body": "Đã đính kèm kết quả.", "created": when}]

    assert version(fields_and_evidence) == original
    assert version(own_comment, [ledger]) == original
    assert version(lambda issue: issue.update(comments=[{"author": "nv.mau02", "body": "Thông tin đã đối chiếu."}])) != original
    assert version(lambda issue: issue.update(status="8. Re-Open", updated=when)) == f"{original}@{when}"
