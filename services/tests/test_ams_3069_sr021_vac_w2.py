"""Run the SR-02.1 VAC pack through the golden engine with more than one order."""

import json
from pathlib import Path

import pytest

from services.tests._golden_fake_engine import compile_workflows, run_golden
from services.tests.test_ams_2086_sr021_vac_pack import GOLDEN, TENANT, W1, W2, _cases, _load, _table
from services.tests.test_ams_2126_sr231_pack import _platform_evidence_filenames
from services.tests.test_ams_3069_sr021_vac_w1 import DESCRIPTION_35380, ORDER_A, ORDER_B, SUMMARY_35380

JIRA = "jira-requester-read"
VAC_CALL = "calls.vac-order-check-read.getVaccineOrderCheck"
MISSING = "58002999991799999999999"
WRONG_ANSWER = "58002999990000000000100"
ABSENT = {"$present": False}
PRESENT = {"$present": True}


def _run(tmp_path: Path, orders: list[str], incoming: list[str], decisions: dict,
         *, summary: str = "Nhờ kiểm tra lịch sử thao tác trên đơn tiêm chủng",
         description: str | None = None):
    case = _cases()["vac_found_real_completed"]
    case["id"] = "vaccine_order_batch"
    inputs = case["trigger"]["inputs"]
    inputs["order_code"] = incoming[0] if incoming else ""
    if incoming:
        inputs["order_codes"] = incoming
    ticket = case["mock"]["records"][JIRA][0]["outputs"]["jira_get_issue"]
    ticket["summary"] = summary
    ticket["description"] = description or (
        "||Shop|58002|\n"
        f"||Mô tả|Nhờ kiểm tra thao tác trên các đơn {', '.join(orders)}|"
    )
    sources = ["jira-requester-read.jira_get_issue"]
    if decisions[VAC_CALL]:
        sources.append(VAC_CALL.removeprefix("calls."))
    case["expect"] = {
        "decisions": {**decisions, "writes": 0},
        "evidence": [{"conclusion": "outputs.s03a_detect.decisions.0.check_id", "tools": sources}],
    }
    golden = tmp_path / "batch.jsonl"
    config = GOLDEN.read_text("utf-8").splitlines()[0]
    golden.write_text(config + "\n" + json.dumps(case, ensure_ascii=False) + "\n", "utf-8")
    definitions = compile_workflows(_load(W2), TENANT)
    with _platform_evidence_filenames():
        rc, scores, engine = run_golden(golden, tmp_path / "out", definitions, tenant=TENANT)
    assert rc == 0, scores["cases"][0]["failed_fields"]
    return next(iter(engine.runs.values()))


def test_two_orders_are_read_with_their_own_events_and_produce_one_evidence_and_conclusion(tmp_path):
    run = _run(tmp_path, [ORDER_A, ORDER_B], [ORDER_A, ORDER_B], {
        VAC_CALL: 2,
        "outputs.s01b_order_facts.rows_derived.0.order_code": ORDER_A,
        "outputs.s01b_order_facts.rows_derived.0.created_by_text": "42118",
        "outputs.s01b_order_facts.rows_derived.1.order_code": ORDER_B,
        "outputs.s01b_order_facts.rows_derived.1.created_by_text": "001",
        "outputs.s02a_event_facts.rows_derived.0.step_rows.0.employee": "42118",
        "outputs.s02a_event_facts.rows_derived.1.step_rows.0.employee": "001",
        "outputs.s03a_detect.decisions.0.check_id": "order_read",
        "outputs.s03a_detect.decisions.1.check_id": ABSENT,
        "outputs.s03c_evidence.report.deliverables.0.filename": PRESENT,
        "outputs.s03c_evidence.report.deliverables.1.filename": ABSENT,
        "outputs.s03e_handoff.target_workflow": "wf_ams_w1_02",
        "outputs.s03e_handoff.inputs.reply_result": "",  # #3354: the Step 5 template (team_comment) is the only text, no W1-04 reply
        "outputs.s03e_handoff.inputs.issue_type_to": "Support Request",
        "outputs.s03e_handoff.inputs.team_comment": (
            "Dear {assignee}, Reporter cần kiểm tra thông tin như sau:\nUser cần kiểm tra: ticket không nêu\n"
            f"Mã đơn hàng: {ORDER_A}, {ORDER_B}\nThời gian: ticket không nêu\n"
            "Mong muốn: Nhờ AMS kiểm tra giúp user thao tác hủy trên hai đơn "
            f"{ORDER_A} và {ORDER_B}, phiếu khám TK580020011795775040829."
        ),
    }, summary=SUMMARY_35380, description=DESCRIPTION_35380)
    steps = {s["step_id"]: s["outputs"] for s in run["steps"]}
    events = steps["s02b_event_table"]["rows_templated"]
    if isinstance(events, dict):
        events = events["records"]
    assert [r["action"] for r in events if r["action"].startswith("Đơn 58")] == [
        f"Đơn {ORDER_A}", f"Đơn {ORDER_B}",
    ]


def test_one_missing_order_creates_one_reply_that_names_the_missing_code(tmp_path):
    _run(tmp_path, [ORDER_A, MISSING], [ORDER_A, MISSING], {
        VAC_CALL: 2,
        "outputs.s03a_detect.decisions.0.check_id": "order_not_found",
        "outputs.s03a_detect.decisions.1.check_id": ABSENT,
        "outputs.s03c_evidence.report.ref": ABSENT,
        "outputs.s03e_handoff.target_workflow": "wf_ams_w1_02",  # #3354: the ask goes through W1-02 as a monitor-assigned Support Request
        "outputs.s03e_handoff.inputs.issue_type_to": "Support Request",
        "outputs.s03e_handoff.inputs.team_comment": (
            f"Dear [~sangpt19] check thấy đơn hàng {MISSING} không tồn tại, "
            "nhờ anh/ chị check và chỉnh sửa lại Description cho đúng giúp em"
        ),
    })


@pytest.mark.parametrize(
    ("orders", "incoming", "verdict", "calls"),
    [
        ([ORDER_A, WRONG_ANSWER], [ORDER_A, WRONG_ANSWER], "lookup_error", 2),
        ([ORDER_A, MISSING], [ORDER_A, ORDER_B], "stale_order", 0),
    ],
)
def test_changed_order_set_or_wrong_vendor_order_stops_the_ticket(
    tmp_path, orders, incoming, verdict, calls,
):
    _run(tmp_path, orders, incoming, {
        VAC_CALL: calls,
        "outputs.s03a_detect.decisions.0.check_id": verdict,
        "outputs.s03c_evidence.report.ref": ABSENT,
        "outputs.s03e_handoff.target_workflow": ABSENT,  # a stop (not an ask): nothing is handed over
    })


def test_manual_run_over_the_table_limit_stops_with_the_shared_split_question(tmp_path):
    rules = _table(_load(W1), "ams_required_fields")["rows"]
    rule = next(r for r in rules if r["use_case"] == "SR-02.1-VAC" and r["field"] == "order_code")
    orders = [f"58002{i:018d}" for i in range(int(rule["max_values"]) + 1)]
    _run(tmp_path, orders, [], {
        VAC_CALL: 0,
        "outputs.s03a_detect.decisions.0.check_id": "orders_over_cap",
        "outputs.s03d_ticket_text.rows_derived.0.stop_reason": rule["ask_over"],
        "outputs.s03e_handoff.target_workflow": "wf_ams_w1_02",  # #3354: the split question is one ask by the UC itself
        "outputs.s03e_handoff.inputs.team_comment": f"Dear [~sangpt19], nhờ anh/chị {rule['ask_over']}.",
    })


TEN_FOUND = [ORDER_A, ORDER_B] + [f"580029999900000000000{i}" for i in range(11, 19)]


def _event_facts(multi, orders=1, events=80):
    from services.tests.test_ams_2086_sr021_vac_required import _derive
    wf = next(w for w in _load(W2)["workflows"] if w.get("id") == "wf_ams_sr_02_1_vac")
    step = next(s for s in wf["definition"]["steps"] if s["id"] == "s02a_event_facts")
    people = [{"step_label": f"Bước {j % 8}", "employee_code": f"{j:05d}", "ts_text": f"{j}"} for j in range(events)]
    row = {"payments": [], "order_found": 1, "multi": multi, "people": people, "created_by_text": "1", "created_vn": "t",
           "modified_by_text": "1", "modified_vn": "t", "commit_vn": "t", "completed_vn": "t", "cancel_text": ""}
    return [_derive(step, [row])[0] for _ in range(orders)]


def test_many_orders_keep_one_record_per_step_so_the_image_fits_its_page_limit():
    one, = _event_facts(0)
    assert len(one["step_rows"]) == 80                      # single order: every record, as before
    rows = _event_facts(1, orders=10)
    assert [len(r["step_rows"]) for r in rows] == [8] * 10  # ten orders x 80 events: the last record of each step only
    assert sum(len(r["event_rows"]) for r in rows) <= 10 * 12


def test_ten_orders_are_read_and_produce_one_image_and_one_conclusion(tmp_path):
    _run(tmp_path, TEN_FOUND, TEN_FOUND, {
        VAC_CALL: 10,
        "outputs.s03a_detect.decisions.0.check_id": "order_read",
        "outputs.s03a_detect.decisions.1.check_id": ABSENT,
        "outputs.s03c_evidence.report.deliverables.0.filename": PRESENT,
        "outputs.s03c_evidence.report.deliverables.1.filename": ABSENT,
        "outputs.s03e_handoff.target_workflow": "wf_ams_w1_02",
        "outputs.s03f_reply_handoff.target_workflow": ABSENT,
    }, summary=SUMMARY_35380, description="Nhờ kiểm tra thao tác trên các đơn " + ", ".join(TEN_FOUND))
