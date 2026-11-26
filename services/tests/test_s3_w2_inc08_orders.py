"""INC-08.1 v1.7.0 — every order code of a ticket in ONE run (spec ams-inc-08-1-aegis R-15,
AD-50…AD-57). Offline, on the shared golden engine: the golden pins the end-to-end cases; this
file pins where the codes come from (typed codes win, the ticket is read only when none was
typed, the limits say why), that one failed read does not spoil the others, and red-on-revert
of the multi-order pieces (first code only, the priority of the table)."""
from __future__ import annotations

import re

import pytest

from services.tests._golden_fake_engine import GoldenEngine, compile_workflows, run_golden
from services.tests.test_s3_w2_golden import (
    GOLDEN, INC08, INC08_HANDOFF, INC08_ORDERS, INC08_TOP, _cases, _pack, _rows, _ticket,
)

CODES = "s00c_order_codes"
PAID = {"orderCode": "X", "orderStatusName": "Hoàn tất", "totalBill": 700000,
        "payments": [{"paymentCode": "PAY-1", "isPayment": True, "total": 700000,
                      "remainingAmount": 0, "methods": []}],
        "omsPayments": [{"paymentCode": "PAY-1", "total": 700000}]}
UNPAID = {**PAID, "payments": [{**PAID["payments"][0], "isPayment": False,
                                "remainingAmount": 700000}]}


class _ByCode:
    """MCP double: the ticket read answers ``ticket``; an order read answers ``orders[code]``
    (an exception instance is raised, a missing code answers ``{}`` — no order)."""

    def __init__(self, orders: dict, ticket: dict) -> None:
        self.orders, self.ticket, self.asked = orders, ticket, []

    def run(self, _server, tool, arguments, *_a, **_kw) -> dict:
        if tool == "jira_get_issue":
            return self.ticket
        code = arguments["orderCode"]
        self.asked.append(code)
        answer = self.orders.get(code, {})
        if isinstance(answer, Exception):
            raise answer
        return {**answer, "orderCode": code} if answer else {}


def _engine(inputs: dict, orders: dict,
            description: str = "Đơn lỗi (mẫu).") -> tuple[GoldenEngine, _ByCode]:
    ticket = {**_ticket("loi.png"), "description": description}
    double = _ByCode(orders, ticket)
    engine = GoldenEngine(compile_workflows(_pack(), "fptshop"), double, tenant="fptshop")
    engine._start({"workflow_id": f"{INC08}.fptshop", "inputs": {
        "issue_key": "FADS-9202", "issue_type": "Incident", "project_key": "FADS", **inputs}},
        "finance.lead")
    return engine, double


def _run(inputs: dict, orders: dict, description: str = "Đơn lỗi (mẫu).") -> tuple[dict, list]:
    engine, double = _engine(inputs, orders, description)
    (run,) = engine.runs.values()
    return run, double.asked


def _codes(run: dict) -> dict:
    return _rows(run["outputs"][CODES]["rows_derived"])[0]


def test_typed_codes_are_merged_in_order_without_repeats_and_win_over_the_ticket():
    """AD-50: order_codes + order_code, distinct, in order; a code in the ticket is then
    ignored (the person running knows best) — and the ticket text is not even scanned, so a
    description too long to scan does not matter."""
    run, asked = _run({"order_codes": ["A-0001", "B-0002", "A-0001"], "order_code": "C-0003"},
                      {"A-0001": PAID, "B-0002": PAID, "C-0003": PAID},
                      description="99000000000000000000801 " + "x" * 20000)
    assert asked == ["A-0001", "B-0002", "C-0003"]
    row = _codes(run)
    assert (row["codes"], row["source"], row["text_too_long"]) == (
        ["A-0001", "B-0002", "C-0003"], "typed", True)
    assert run["status"] == "succeeded", run["error"]


def test_with_no_code_typed_the_codes_of_the_ticket_are_read_by_the_pack_pattern():
    """OQ-18: the pattern is pack DATA (20–25 digits as a whole word); a shorter number, or
    digits glued to letters, is not an order code."""
    run, asked = _run({}, {"99000000000000000000801": PAID},
                      description="Đơn 99000000000000000000801, giao dịch 123456, "
                                  "SO99000000000000000000802 và lại 99000000000000000000801.")
    assert asked == ["99000000000000000000801"]
    assert (_codes(run)["codes"], _codes(run)["source"]) == (["99000000000000000000801"],
                                                             "ticket")


@pytest.mark.parametrize(("description", "reason"), [
    ("Không ghi mã đơn nào (mẫu).", "Không tìm thấy mã đơn trên ticket (tiêu đề, mô tả)"),
    ("99000000000000000000801 " + "x" * 10001, "Mô tả ticket dài quá 10.000 ký tự"),
])
def test_no_code_or_a_ticket_too_long_to_read_degrades_before_any_rsa_call(description, reason):
    """A ticket text over the scanning limit is NOT scanned (regex_findall would fail the step):
    the run says so and asks for the codes in chat — resolvable, never a crash or a guess."""
    run, asked = _run({}, {"99000000000000000000801": PAID}, description=description)
    assert asked == []
    assert run["status"] == "degraded" and run["error"].startswith(reason), run["error"]
    assert "ô Các mã đơn hàng" in run["error"] and " · " not in run["error"]


def test_more_than_ten_codes_read_nothing_and_say_how_many():
    run, asked = _run({"order_codes": [f"C-{n:04d}" for n in range(11)]}, {})
    assert asked == [] and run["status"] == "degraded"
    assert run["error"].startswith("Ticket có 11 mã đơn, quá giới hạn 10 mã một lượt")


def test_ten_codes_are_all_read():
    codes = [f"C-{n:04d}" for n in range(10)]
    run, asked = _run({"order_codes": codes}, dict.fromkeys(codes, PAID))
    assert asked == codes and run["status"] == "succeeded", run["error"]
    assert len(_rows(run["outputs"]["s03a_detect"]["decisions"])) == 10


def test_a_failed_read_still_concludes_the_other_orders_but_holds_the_handoff_with_its_note():
    """AD-53: on_item_error = continue — the failed order keeps its line with the error; the
    ticket's conclusion comes from the orders that were read (unresolved ones take no part).
    #2352 (OQ-4 = A): the 503 is a SYSTEM fault, so the hand-off to W1-04 is NOT made and the run
    ends ``failed``; the hand-off is kept as a held write — its target and the very note the
    ticket would have received (redacted), for AMS to finish by hand."""
    from services.runtime.activities.handoff import _business_inputs
    from services.runtime.executor import _resolve_value
    from services.runtime.tools.mcp_client_hub import McpCallError

    engine, double = _engine({"order_codes": ["A-0001", "B-0002"]},
                             {"A-0001": McpCallError("ict-order-read báo lỗi: 503"),
                              "B-0002": UNPAID})
    (run,) = engine.runs.values()
    assert double.asked == ["A-0001", "B-0002"]
    assert run["status"] == "failed" and "SystemFaultHeld" in run["error"], run["error"]
    assert run["error"].startswith(f"{INC08_HANDOFF}: "), run["error"]
    decisions = {r["orderCode"]: r["check_id"]
                 for r in _rows(run["outputs"]["s03a_detect"]["decisions"])}
    assert decisions == {"A-0001": "order_unresolved", "B-0002": "not_paid"}
    top = _rows(run["outputs"][INC08_TOP]["rows_sorted"])[0]
    assert (top["orderCode"], top["check_id"], top["team"]) == ("B-0002", "not_paid", "payment")
    note = _rows(run["outputs"]["s03e_ticket_text"]["rows_derived"])[0]["ticket_note"]
    first, second = note.split("\n")
    # #2335 (R-6): ticket text for the project team — the failed read says so without the
    # system's error (the 503 stays on the run: s03g result table, unresolved_reason)
    assert first == ("Đơn A-0001 — chưa tra được: hệ thống chưa trả lời khi tra đơn, đội hỗ trợ "
                     "sẽ tra lại.")
    assert second.startswith("Đơn B-0002 — ") and second.endswith(
        "Kết luận: chưa được ghi nhận thanh toán.")
    unresolved = {r["orderCode"]: r["unresolved_reason"]
                  for r in _rows(run["outputs"]["s03g_result"]["rows_templated"])}
    assert "503" in unresolved["A-0001"]
    steps = {s["id"]: s for s in compile_workflows(_pack(), "fptshop")[
        f"{INC08}.fptshop"].definition["steps"]}
    would_send = _resolve_value(steps[INC08_HANDOFF]["inputs"], {
        **{k: v for k, v in run["outputs"].items()}, "run_id": run["run_id"],
        "issue_key": "FADS-9202", "issue_type": "Incident", "project_key": "FADS", "pl": None,
    })
    assert would_send["inputs"]["ticket_note"] == note  # ONE hand-off carries every line
    (held,) = engine.faults.held
    assert (held["kind"], held["step_id"], held["run_id"]) == (
        "handoff", INC08_HANDOFF, run["run_id"])
    assert held["target_workflow"] == would_send["target_workflow"]
    held_inputs = held["payload_redacted"]
    assert set(held_inputs) == set(_business_inputs(would_send["inputs"]))
    held_first, held_second = held_inputs["ticket_note"].split("\n")   # redacted, same lines
    # the held text is the REDACTED one (G6): the redactor masks names / codes («NAME_1»), so only
    # what follows the masked code is compared — the same line structure as the note
    # (wording of 5e22e2e7 #2335 R-6: 'Đơn <code> — …', asserted on the note above)
    # With the NER layer on (presidio + spaCy en_core_web_sm, in the EKS test image) PERSON may
    # swallow 'Đơn <code>' whole into one «NAME_n» sentinel — more masking, never less (G6):
    # the line then starts with the sentinel instead. Without the model (offline) it stays 'Đơn '.
    for held_line in (held_first, held_second):
        assert re.match(r"(Đơn |«[A-Z]+(?:_[A-Z]+)*_\d+» — )", held_line), held_line
    assert held_first.split(" — ", 1)[1] == first.split(" — ", 1)[1]
    assert held_second.split(" — ", 1)[1] == second.split(" — ", 1)[1]


def test_one_image_holds_every_order_with_its_code_first():
    run, _asked = _run({"order_codes": ["A-0001", "B-0002"]}, {"A-0001": PAID, "B-0002": UNPAID})
    report = run["outputs"]["s03f_evidence"]["report"]
    assert report["columns"][0] == "Mã đơn" and report["row_count"] == 2
    assert [r["Mã đơn"] for r in report["frame"]] == ["A-0001", "B-0002"]


def _golden_failures(tmp_path, mutate) -> set[str]:
    pack = _pack()
    wf = next(w for w in pack["workflows"] if w["id"] == INC08)
    mutate({s["id"]: s for s in wf["definition"]["steps"]}, pack)
    code, scores, _ = run_golden(GOLDEN / f"{INC08}.jsonl", tmp_path,
                                 compile_workflows(pack, "fptshop"), tenant="fptshop")
    assert code == 1
    return {c["id"] for c in scores["cases"] if not c["strict"]}


def _first_code_only(steps: dict, _pack: dict) -> None:
    """Reverted: the run reads only the first code of the ticket (the bug AMS reported)."""
    for d in steps[CODES]["params"]["derivations"]:
        if d["as"] == "run_codes":
            d["expr"] = "col['codes'][:1] if col['count'] <= col['max_codes'] else []"


def _priority_ignored(steps: dict, _pack: dict) -> None:
    """Reverted: the ticket follows its first order, not the worst one (AD-56)."""
    steps[INC08_TOP]["params"]["by"] = [{"field": "resolved", "order": "desc"}]


def _no_order_limit(steps: dict, _pack: dict) -> None:
    for d in steps[CODES]["params"]["derivations"]:
        if d["as"] == "max_codes":
            d["expr"] = "100"


@pytest.mark.parametrize(("mutate", "red"), [
    (_first_code_only, {"two_orders_paid_and_mismatch_go_to_ict",
                        "paid_and_not_paid_go_to_payment",
                        "one_order_not_found_one_paid_hands_off",
                        "codes_read_from_the_ticket_when_none_typed"}),
    (_priority_ignored, {"two_orders_paid_and_mismatch_go_to_ict",
                         "paid_and_not_paid_go_to_payment",
                         "codes_read_from_the_ticket_when_none_typed"}),
    (_no_order_limit, {"eleven_codes_degrade_before_any_rsa_call"}),
])
def test_the_golden_is_red_when_a_multi_order_piece_is_reverted(tmp_path, mutate, red):
    failed = _golden_failures(tmp_path, mutate)
    assert red <= failed, failed
    assert failed <= set(INC08_ORDERS), failed - set(INC08_ORDERS)  # v1.6 cases unaffected


def test_every_new_case_names_its_ticket_and_the_codes_it_expects():
    for cid in INC08_ORDERS:
        case = _cases(INC08)[cid]
        (record,) = case["mock"]["records"]["jira-requester-read"]
        assert record["key"] == case["trigger"]["inputs"]["issue_key"], cid


def _chat_tables(run: dict) -> list[dict]:
    """The result tables the chat card carries for ``run`` — the platform's own path
    (``run_result_tables.result_tables`` → ``run_result_chat.chat_results``, the caps of
    spec chat-run-result-tables R-7) over the run's step rows and its definition."""
    from services.runtime.ai.chat_card_run_result import CHAT_RESULT_MAX_ROWS
    from services.runtime.run_result_chat import chat_results
    from services.runtime.run_result_tables import result_tables

    definition = compile_workflows(_pack(), "fptshop")[f"{INC08}.fptshop"].definition
    steps = [{"step_id": s["step_id"], "status": s["status"], "outputs_json": s["outputs"]}
             for s in run["steps"]]
    return chat_results(result_tables(steps, definition, max_rows=CHAT_RESULT_MAX_ROWS))



@pytest.mark.parametrize("codes", [["A-0001", "B-0002", "C-0003"], ["A-0001"]])
def test_the_chat_conclusion_card_lists_every_order(codes):
    """#2024 (UAT 12/11): the chat showed ONE order — the conclusion table carried every
    intermediate column of the facts (52 > the chat cap of 40 columns), so the chat dropped
    it as too large and only the payment tables (orders WITH a payment) were left. The
    conclusion card must fit the chat and hold one line per order, in ticket order — a failed
    read included; one order (v1.6) keeps its card too. #2352: a failed read is a system fault,
    so that run ends ``failed`` with its hand-off held — the card still lists every order."""
    from services.runtime.tools.mcp_client_hub import McpCallError

    orders = {"A-0001": PAID, "B-0002": UNPAID,
              "C-0003": McpCallError("ict-order-read báo lỗi: 503")}
    engine, _double = _engine({"order_codes": codes}, {c: orders[c] for c in codes})
    (run,) = engine.runs.values()
    failed_read = "C-0003" in codes
    assert run["status"] == ("failed" if failed_read else "succeeded"), run["error"]
    assert [h["kind"] for h in engine.faults.held] == (["handoff"] if failed_read else [])
    first = _chat_tables(run)[0]
    assert first["status"] == "succeeded", first["status"]
    assert first["headline_column"] == "reason" and first["row_count"] == len(codes)
    column = first["columns"].index("orderCode")
    assert [row[column] for row in first["rows"]] == codes
