"""INC-11.1 2.5.0 (#2848): a ticket WITHOUT «mã phiếu khám» is checked by the order code alone.

Design: handoff/kiro-work/issue-2700-2026-12-08/design-ticketless.md «v2 (review)», decisions 1-4. Measured on CI
2026-12-08: ``getVaccineOrderByTicket`` (RSA ``GET /orders/es/{orderCode}?ticketCode=``) needs the ticket;
``getVaccineOrderByCode`` (``…/es/for-stc/{orderCode}``, aegis MR !515) does not, and ``paymentInfo.depositedAmount`` /
``remainingAmount`` are TICKET-SCOPED (order …0222234: 3885000 by ticket, 0 on for-stc, totalDeposit 3885000), so
without a ticket they are NOT the amount paid and must not exist for the run.

Pinned (each red when its fix is reverted — see the mutators at the bottom):

* ticket code present ⇒ nothing changes: ``s01a`` (by ticket) runs, ``s01a2`` (by code) reads nothing;
* ticket code absent ⇒ ``s00b`` is no stop (go = 1), ``s01a2`` reads the order by code (as the Monitor), ``s01a`` reads nothing;
* the amount paid is NEVER 0 without a ticket: «Đã trả» says «chưa có mã phiếu khám …» whatever the answer carries;
* an order shaped like the real …0222234 (totalDeposit 3885000, two paid codes of type 1 and 2, no depositedAmount) is
  read by code, the typed code is checked, and the order's 3.885.000 is never shown as the amount paid;
* ``s01b`` / ``s02b`` read «by ticket OR by code» (each combination: only A ran, only B ran, neither);
* the image gate («clear») blocks BOTH lookups; an order code that does not exist (403 OMSAPI:00602) is a degrade, no conclusion;
* W1-01 stops asking for the ticket code (``tier = optional``) but still extracts it and hands it over when present.
Offline (the golden fake engine, the pack tables); no database."""
from __future__ import annotations

import copy
import json
import re

import pytest

from services.runtime.ai.eval.workflow_golden_data import load_golden
from services.tests._golden_fake_engine import GoldenEngine, GoldenMocks, compile_workflows
from services.tests._w2_inc032_doubles import doubles as _doubles
from services.tests.test_s3_w2_golden import GOLDEN, _cases, _pack

INC11, TENANT = "wf_ams_inc_11_1", "long_chau"
BY_TICKET, BY_CODE = "s01a_get_vaccine_order_by_ticket", "s01a2_get_vaccine_order_by_code"
FOLD, FACTS, NOTE = "s01b_order_facts", "s02b_payment_facts", "s03e_ticket_text"
NO_TICKET, WITH_TICKET = "no_ticket_code_reads_the_order_by_code", "equal_boundary_is_within_not_an_error"
VAC, PAY = "vac-order-read", "lc-payment-read"
T_TICKET, T_CODE, T_PAY = (f"{VAC}.getVaccineOrderByTicket", f"{VAC}.getVaccineOrderByCode",
                           f"{PAY}.getPaymentHistory")
#: what «Đã trả» says when the run has no ticket code (s01b ``deposited_text``)
NO_TICKET_PAID = "chưa có mã phiếu khám nên chưa đối chiếu số đã trả của đợt"


def _steps(pack: dict | None = None) -> dict[str, dict]:
    wf = next(w for w in (pack or _pack())["workflows"] if w["id"] == INC11)
    return {s["id"]: s for s in wf["definition"]["steps"]}


def _run(monkeypatch, case_id: str = NO_TICKET, *, inputs: dict | None = None, pack: dict | None = None,
         tamper=None):
    """One run of a golden case on the fake engine (OCR / vision doubles as the golden), its trigger inputs
    patched (``None`` removes one); ``tamper(result, tool)`` may rewrite a tool answer (after the contract check)."""
    golden = load_golden(GOLDEN / f"{INC11}.jsonl")
    case = copy.deepcopy(next(c for c in golden.cases if c["id"] == case_id))
    for key, value in (inputs or {}).items():
        if value is None:
            case["trigger"]["inputs"].pop(key, None)
        else:
            case["trigger"]["inputs"][key] = value
    doubles = _doubles(monkeypatch, INC11)
    mocks = GoldenMocks(golden.config["mock_servers"])
    for server, records in case["mock"]["records"].items():
        mocks.state(server).seed_records(records)
    if tamper:
        read = GoldenMocks.run

        def tampered(self, server, tool, arguments, **kw):
            return tamper(read(self, server, tool, arguments, **kw), tool)

        monkeypatch.setattr(GoldenMocks, "run", tampered)
    engine = GoldenEngine(compile_workflows(pack or _pack(), TENANT), mocks, tenant=TENANT, **doubles)
    run_id = engine._start({"workflow_id": f"{INC11}.{TENANT}", "inputs": case["trigger"]["inputs"]},
                           "finance.lead").json()["run_id"]
    return engine.runs[run_id], mocks


def _calls(mocks, server: str) -> dict[str, int]:
    return dict(mocks.state(server).stats().get("calls") or {})


def _row(run: dict, step: str) -> dict:
    return run["outputs"][step]["rows_derived"]["records"][0]


def _two_live_codes_stop_and_name_both(run, mocks) -> None:
    """The stop of s02b when the pick has no answer: a degrade that names both codes (reads the by-code lookup in ``unless``)."""
    assert run["status"] == "degraded" and "PC-MOCK-1102, PC-MOCK-1131" in (run["error"] or ""), run["error"]


def _the_order_is_read_by_code_and_concluded(run, mocks) -> None:
    """The property most mutators break: a ticket without a ticket code is read by its code and concluded."""
    assert run["status"] == "succeeded", run["error"]
    assert _calls(mocks, VAC) == {T_CODE: 1}, _calls(mocks, VAC)
    assert _calls(mocks, PAY) == {T_PAY: 1}


# ── ticket code present ⇒ nothing changes ─────────────────────────────────────────────────────────────


def test_a_ticket_with_its_code_is_read_by_ticket_and_the_code_read_is_empty(monkeypatch):
    run, mocks = _run(monkeypatch, WITH_TICKET)
    assert run["status"] == "succeeded", run["error"]
    assert _calls(mocks, VAC) == {T_TICKET: 1}  # the by-code tool is never called
    s00b = _row(run, "s00b_ticket_facts")
    assert (s00b["go"], s00b["has_ticket_code"], s00b["lookup_code"]) == (1, 1, [])
    assert [i["ticket_code"] for i in s00b["lookup"]] == ["TK-MOCK-1101"]
    assert (run["outputs"][BY_TICKET]["count"], run["outputs"][BY_CODE]["count"]) == (1, 0)
    fold = _row(run, FOLD)
    # the ticket-scoped numbers of THIS ticket are read as before (by_ticket path, byte for byte)
    assert (fold["deposited_text"], fold["total_matches_paid"], fold["remaining_rsa"]) == ("0 đ", "Khác nhau", 500000)
    assert (fold["payment_code"], fold["pick"]) == ("PC-MOCK-1101", 1)
    assert _row(run, FACTS)["check_id"] == "payment_not_recorded"
    row = _row(run, NOTE)  # #2927: the short team_comment has no money lines; «Đã trả» / «Tổng tiền đơn» are the evidence image's columns
    assert row["team_comment"].startswith("Dear anh/chị {assignee},\n") and "Đơn VAC-MOCK-1101, mã thanh toán PC-MOCK-1101, trạng thái đơn: " in row["team_comment"]
    assert (row["deposited_text"], row["total_bill_text"], row["ticket_text"]) == ("0 đ", "500.000 đ", "TK-MOCK-1101")


def test_every_golden_case_that_has_a_ticket_code_never_calls_the_by_code_tool(monkeypatch):
    """The by-ticket path is the ONLY read of every golden case that carries a ticket code (#2842 behaviour)."""
    checked = 0
    for cid, case in _cases(INC11).items():
        if not case["trigger"]["inputs"].get("ticket_code"):
            continue
        run, mocks = _run(monkeypatch, cid)
        assert T_CODE not in _calls(mocks, VAC), cid
        assert run["outputs"][BY_CODE]["count"] == 0, cid
        assert _row(run, "s00b_ticket_facts")["lookup_code"] == [], cid
        checked += 1
    assert checked >= 35


# ── ticket code absent ⇒ the order is read by its code ─────────────────────────────────────────────────


def test_without_a_ticket_code_s00b_is_no_stop_and_the_order_is_read_by_code(monkeypatch):
    run, mocks = _run(monkeypatch)
    _the_order_is_read_by_code_and_concluded(run, mocks)
    s00b = _row(run, "s00b_ticket_facts")
    assert (s00b["go"], s00b["has_ticket_code"], s00b["lookup"], s00b["stop_reason"]) == (1, 0, [], "")
    assert s00b["lookup_code"] == [{"order_code": "VAC-MOCK-1101", "monitor_email": "monitor.mau11@mock.example"}]
    assert (run["outputs"][BY_TICKET]["count"], run["outputs"][BY_CODE]["count"]) == (0, 1)
    fold = _row(run, FOLD)
    assert (fold["payment_code"], fold["pick"], fold["status_text"], fold["total_bill_text"]) == (
        "PC-MOCK-1101", 1, "Chờ thanh toán", "500.000 đ")
    # the conclusion is the one the ticket path reaches: it comes from the payment gateway's isPayment, not from the order
    assert _row(run, FACTS)["check_id"] == "payment_not_recorded"
    assert run["outputs"]["s03a_detect"]["decisions"][0]["check_id"] == "amount_unknown"
    assert run["outputs"]["s03c_handoff"]["target_workflow"] == "wf_ams_w1_02"
    assert run["outputs"]["s03b_conclusion"]["rows_mapped"]["records"][0]["pl"] == "Vaccine"


def test_the_read_by_code_is_made_as_the_ticket_monitor(monkeypatch):
    """R-13 / ADR-0103: the by-code read is a one-item ``for_each`` whose actor is the item's ``monitor_email``."""
    step = _steps()[BY_CODE]
    assert step["for_each"] == {"over": "${s00d2_gate_all.rows_derived.0.lookup_code}", "as": "lookup", "max_items": 5,  # #3018
                                "actor_from": "${lookup.monitor_email}", "on_item_error": "continue"}
    assert step["params"] == {"order_code": "${lookup.order_code}"}
    assert step["skill_ref"] == {"skill_id": "mcp_vac_order_read_get_vaccine_order_by_code", "version": "1.0.0"}
    assert step["depends_on"] == ["s00b_ticket_facts", "s00d2_gate_all"]


def test_media_and_monitor_are_still_the_only_stops_of_s00b(monkeypatch):
    run, mocks = _run(monkeypatch, "no_monitor_makes_no_aegis_call", inputs={"ticket_code": None})
    s00b = _row(run, "s00b_ticket_facts")
    assert (s00b["go"], s00b["lookup"], s00b["lookup_code"]) == (0, [], [])
    assert s00b["stop_reason"].startswith("Ticket chưa có Monitor")
    assert _calls(mocks, VAC) == {} and _calls(mocks, PAY) == {}
    assert run["status"] == "degraded" and run["error"] == s00b["stop_reason"]
    run, mocks = _run(monkeypatch, "media_no_attachment_stops", inputs={"ticket_code": None})
    assert _row(run, "s00b_ticket_facts")["stop_reason"].startswith("Ticket chưa có ảnh/clip đính kèm")
    assert _calls(mocks, VAC) == {}


def test_the_image_gate_blocks_both_lookups(monkeypatch):
    for ticket in ({}, {"ticket_code": None}):
        run, mocks = _run(monkeypatch, "gate_clear_list_asks_for_error_image", inputs=ticket)
        gate = _row(run, "s00d_image_gate")
        assert gate["verdict"] == "clear" and gate["lookup"] == [] and gate["lookup_code"] == [], ticket
        assert _calls(mocks, VAC) == {} and _calls(mocks, PAY) == {}, ticket


# ── the amount paid is never 0 without a ticket ────────────────────────────────────────────────────────


def _no_zero_paid(run) -> None:
    fold, row = _row(run, FOLD), _row(run, NOTE)
    assert fold["deposited_text"] == NO_TICKET_PAID
    assert fold["total_matches_paid"] == "Chưa đủ số để so sánh"
    assert fold["deposited"] is None and fold["remaining"] is None and fold["remaining_rsa"] is None
    assert _row(run, FACTS)["rem_match"] == "unknown" and _row(run, FACTS)["remaining_rsa_text"] == "chưa có"
    assert row["deposited_text"] == NO_TICKET_PAID and row["ticket_text"] == "chưa có"  # the evidence image's «Đã trả» / «Mã phiếu khám»
    assert "Đã trả" not in row["team_comment"] and not re.search(r"Đã trả 0|Đã trả:? *[0-9]", row["team_comment"])  # #2927: never in the comment


def test_the_amount_paid_says_there_is_no_ticket_code_never_0(monkeypatch):
    run, _mocks = _run(monkeypatch)
    _no_zero_paid(run)
    # the payment gateway's own number of the CHOSEN code is the amount collected (s02b, one rule for both paths)
    assert _row(run, FACTS)["pay_real_text"] == "0 đ"


def _answer_with_the_two_ticket_scoped_numbers_at_zero(result, tool):
    """A for-stc answer that DOES carry depositedAmount / remainingAmount = 0 (what the raw RSA answer of the real order
    …0222234 held) — the aegis select cuts them, but the run must not depend on that."""
    return {**result, "depositedAmount": 0, "remainingAmount": 0} if tool == "getVaccineOrderByCode" else result


def test_a_by_code_answer_that_carries_the_ticket_scoped_numbers_is_never_read_as_paid(monkeypatch):
    run, mocks = _run(monkeypatch, tamper=_answer_with_the_two_ticket_scoped_numbers_at_zero)
    _the_order_is_read_by_code_and_concluded(run, mocks)
    assert run["outputs"][BY_CODE]["items"][0]["depositedAmount"] == 0  # the 0 really reached the run …
    _no_zero_paid(run)  # … and was ignored


def test_the_same_numbers_ARE_read_when_the_ticket_code_is_present(monkeypatch):
    """The rule is «ticket-scoped ⇒ only with a ticket», not «ignore the two fields»: by ticket they are the amount paid."""
    run, _mocks = _run(monkeypatch, WITH_TICKET)
    fold = _row(run, FOLD)
    assert (fold["deposited"], fold["remaining"]) == (0, 500000)
    assert fold["deposited_text"] == "0 đ"  # by ticket, depositedAmount 0 IS the answer of the system for that ticket


# ── an order shaped like the real …0222234 ─────────────────────────────────────────────────────────────


def test_the_real_shape_of_order_0222234_is_read_by_code_typed_code_checked_3885000_never_paid(monkeypatch):
    run, mocks = _run(monkeypatch, inputs={"order_code": "VAC-MOCK-1120", "payment_code": "PC-MOCK-1102"})
    _the_order_is_read_by_code_and_concluded(run, mocks)
    order = run["outputs"][BY_CODE]["items"][0]
    assert order["totalDeposit"] == 3885000 and "depositedAmount" not in order
    assert [(p["paymentType"], p["paymentStatus"]) for p in order["orderPayments"]] == [(1, 4), (2, 4)]
    fold = _row(run, FOLD)
    assert (fold["payment_code"], fold["pick"]) == ("PC-MOCK-1102", 1)  # the typed one of two paid codes
    assert _row(run, FACTS)["check_id"] == "payment_recorded"
    _no_zero_paid(run)
    assert "3.885.000" not in _row(run, NOTE)["team_comment"]  # totalDeposit is not «Đã trả»
    assert _row(run, NOTE)["reply_result"].startswith("Cổng thanh toán đã ghi nhận")  # the comment's «Kết quả» (s03e input from the table)


def test_two_paid_codes_without_a_typed_code_stop_and_list_both_by_code(monkeypatch):
    run, mocks = _run(monkeypatch, inputs={"order_code": "VAC-MOCK-1120"})
    assert run["status"] == "degraded"
    assert "PC-MOCK-1102, PC-MOCK-1131" in run["error"] and "chưa biết mã nào là của đợt này" in run["error"]
    assert _calls(mocks, VAC) == {T_CODE: 1} and _calls(mocks, PAY) == {}
    assert "s03c_handoff" not in run["outputs"]


def test_an_order_with_two_live_codes_stops_like_the_ticket_path_does(monkeypatch):
    ticket, _ = _run(monkeypatch, "two_codes_without_payment_code_lists_both")
    code, mocks = _run(monkeypatch, "two_codes_without_payment_code_lists_both", inputs={"ticket_code": None})
    assert code["status"] == ticket["status"] == "degraded"
    assert "PC-MOCK-1131, PC-MOCK-1132" in code["error"] and code["error"] == ticket["error"]  # one pick rule, no ticket in it
    assert _calls(mocks, VAC) == {T_CODE: 1} and _calls(mocks, PAY) == {}


def test_an_order_code_that_does_not_exist_is_a_degrade_with_no_conclusion(monkeypatch):
    """The by-code read answers 403 + OMSAPI:00602 (not {}): the run reports it was not read and concludes NOTHING."""
    run, mocks = _run(monkeypatch, "order_not_found_degrades", inputs={"ticket_code": None})
    assert run["status"] == "degraded"
    assert run["error"] == "Chưa đọc được đơn Vaccine từ hệ thống bán hàng. AMS kiểm tra và xử lý tiếp."
    assert run["outputs"][BY_CODE]["failed"] == 1 and run["outputs"][BY_TICKET]["count"] == 0
    assert _calls(mocks, PAY) == {} and "s03c_handoff" not in run["outputs"] and "s03f_evidence" not in run["outputs"]


def test_a_by_code_answer_with_no_order_code_says_the_order_was_not_found_without_a_ticket_in_the_sentence(monkeypatch):
    def empty(result, tool):
        return {} if tool == "getVaccineOrderByCode" else result

    run, mocks = _run(monkeypatch, tamper=empty)
    assert run["status"] == "degraded"
    assert run["error"] == ("Không tìm thấy đơn VAC-MOCK-1101 trên RSA VAC tại thời điểm chạy lượt — chưa tra cổng thanh toán, "
                            "chưa kết luận. AMS kiểm tra lại mã đơn trên ticket.")
    assert "phiếu khám" not in run["error"] and _calls(mocks, PAY) == {}


def test_a_by_ticket_not_found_keeps_its_sentence_with_the_ticket(monkeypatch):
    run, _ = _run(monkeypatch, "order_not_found_degrades")
    assert run["error"].startswith("Không tìm thấy đơn VAC-MOCK-1105 với phiếu khám TK-MOCK-1105 trên RSA VAC")


# ── s01b / s02b read «by ticket OR by code» (the guards) ──────────────────────────────────────────────


def test_the_fold_and_its_guards_name_both_reads():
    steps = _steps()
    got_a, got_b = f"{BY_TICKET}.items.0.orderCode", f"{BY_CODE}.items.0.orderCode"
    fold = steps[FOLD]
    # #3018: s01a3_order_rows pairs item i of BOTH reads with order i; the fold runs one row per order once every order is found
    rows_step = steps["s01a3_order_rows"]
    assert rows_step["depends_on"] == ["s00b_ticket_facts", BY_TICKET, BY_CODE]
    row = rows_step["inputs"]["rows"][0]
    assert (row["by_ticket"], row["by_code"]) == (f"${{{BY_TICKET}.items?}}", f"${{{BY_CODE}.items?}}")
    assert fold["depends_on"] == ["s01a3_order_rows"] and fold["inputs"]["rows"] == "${s01a3_order_rows.rows_derived.0.orders}"
    found = "s01a3_order_rows.rows_derived.0.n_found == s01a3_order_rows.rows_derived.0.n_orders"
    assert fold["guard"] == f"s00b_ticket_facts.rows_derived.0.go == 1 and {found}"
    assert steps[FACTS]["degrade_when_skipped"]["unless"] == (
        "s00b_ticket_facts.rows_derived.0.go != 1 or s01a3_order_rows.rows_derived.0.n_found != s01a3_order_rows.rows_derived.0.n_orders")
    assert got_a and got_b
    whens = " ".join(c["when"] for c in fold["degrade_when_skipped"]["cases"])
    assert f"({BY_TICKET}.failed > 0 or {BY_CODE}.failed > 0)" in whens
    ders = {d["as"]: d["expr"] for d in fold["params"]["derivations"]}
    assert ders["ord"] == "col['by_ticket'] or col['by_code'] or {}"
    # ONE rule: the two ticket-scoped numbers exist only with a ticket code
    assert ders["deposited"].endswith("if cell_text(col['ticket_code']) != '' else None")
    assert ders["remaining"].endswith("if cell_text(col['ticket_code']) != '' else None")


def test_only_one_of_the_two_reads_ever_runs(monkeypatch):
    by_ticket, _ = _run(monkeypatch, WITH_TICKET)
    by_code, _ = _run(monkeypatch)
    for run, ran, idle in ((by_ticket, BY_TICKET, BY_CODE), (by_code, BY_CODE, BY_TICKET)):
        assert (run["outputs"][ran]["count"], run["outputs"][idle]["count"]) == (1, 0)
        assert run["status"] == "succeeded" and _row(run, FOLD)["pick"] == 1


# ── W1-01: no longer asks for the ticket code, still extracts and hands it over ───────────────────────


def test_w1_stops_asking_for_the_ticket_code_but_the_row_stays_and_still_extracts_it():
    from services.tests.test_ams_2333_required_data import _rows

    rows = [r for r in _rows() if r["use_case"] == "INC-11.1"]
    assert {r["field"]: r["tier"] for r in rows} == {"order_code": "", "media": "", "ticket_code": "optional"}
    ticket = next(r for r in rows if r["field"] == "ticket_code")
    assert "(?P<value>" in ticket["pattern"] and ticket["source"] == "text"  # the row is NOT deleted: values.ticket_code is read
    # `optional` is used by this one row only
    assert [(r["use_case"], r["field"]) for r in _rows() if r["tier"] == "optional"] == [("INC-11.1", "ticket_code")]


def _w1_state(lib, **kw):
    from services.tests.test_ams_2333_required_data import IMG, _run as w1_run

    return w1_run(lib, "INC-11.1", project="VADS", attachments=IMG, **kw)


def _handoff_inputs(state: dict) -> dict:
    from services.runtime.activities.handoff_compile import compile_handoff_step
    from services.runtime.triggers.targets import check_declared_inputs
    from services.runtime.triggers.workflows import handoff_payload
    from services.runtime.workflow_resolve import _resolve
    from services.tests._pack_step_params import resolved_spec
    from services.tests.test_ams_2333_required_data import _steps as w1_steps

    exam = w1_steps()["s07c_exam_action"]
    compiled = compile_handoff_step({**exam, "config": {"skill_spec": resolved_spec(exam)}})
    state["s03v_requester_version"] = {"rows_derived": [{"version": "requester-content"}]}
    state["s07b_route"]["rows_mapped"][0]["concludes"] = True
    payload = handoff_payload(compiled, _resolve(compiled["inputs"], state, fail_loud=True), run_id="offline")
    target = next(w for w in _pack()["workflows"] if w["id"] == INC11)["definition"]
    check_declared_inputs(target, payload["inputs"])  # W2 accepts what W1 hands over
    return payload["inputs"]


def test_w1_hands_a_ticket_without_the_ticket_code_straight_to_w2_and_asks_nothing(lib):
    from services.tests.test_ams_2333_required_data import _guard

    for text in ("Mã đơn hàng: VAc__One-01", "**Mã đơn hàng:** VAc__One-01"):
        state = _w1_state(lib, text=text)
        row = state["s03r_required_values"]["rows_derived"][0]
        assert row["missing_text"] == "" and row["values"]["order_code"] == "VAc__One-01"
        assert row["present"][[r["field"] for r in row["rules"]].index("ticket_code")] == 1  # optional ⇒ never missing
        assert state["s03b_ask_reasons"]["rows_derived"][0]["asks"] == []
        assert _guard("s07c_exam_action", state) is True and _guard("s05_jira_add_comment", state) is False
        inputs = _handoff_inputs(state)
        assert inputs["order_code"] == "VAc__One-01" and not inputs.get("ticket_code")  # '' / absent ⇒ W2 reads by code
        assert inputs["issue_key"] == "VADS-1" and inputs["project_key"] == "VADS"


def test_w1_still_asks_for_the_other_two_fields(lib):
    from services.tests.test_ams_2333_required_data import _guard

    state = _w1_state(lib, text="")
    row = state["s03r_required_values"]["rows_derived"][0]
    assert row["missing_text"] == "mã đơn hàng"
    question = state["s05a_ask_text"]["rows_derived"][0]["body"]
    assert "thiếu Mã đơn hàng" in question and "Mã phiếu khám" not in question
    assert _guard("s07c_exam_action", state) is False and _guard("s05_jira_add_comment", state) is True
    from services.tests.test_ams_2333_required_data import _run as w1_run

    nomedia = w1_run(lib, "INC-11.1", project="VADS", text="Mã đơn hàng: VAc__One-01")
    assert "thiếu hình ảnh báo lỗi" in nomedia["s05a_ask_text"]["rows_derived"][0]["body"]
    assert "Mã phiếu khám" not in nomedia["s05a_ask_text"]["rows_derived"][0]["body"]


def test_w1_still_extracts_the_ticket_code_when_the_ticket_has_one_and_W2_reads_it_by_ticket(lib):
    from services.tests.test_ams_2333_required_data import _guard

    state = _w1_state(lib, text="Mã đơn hàng: VAc__One-01\nMã phiếu khám: KhAm_09")
    row = state["s03r_required_values"]["rows_derived"][0]
    assert row["values"]["ticket_code"] == "KhAm_09" and row["missing_text"] == ""
    assert _guard("s07c_exam_action", state) is True
    assert _handoff_inputs(state) == {"issue_key": "VADS-1", "project_key": "VADS", "issue_type": "Incident",
                                      "order_code": "VAc__One-01", "ticket_code": "KhAm_09", "order_codes": None}  # #3018


def test_two_different_ticket_codes_are_not_guessed_the_run_goes_by_code(lib):
    """values.ticket_code = '' when two codes differ (the existing rule): not blocked any more, and W2 reads by order code."""
    state = _w1_state(lib, text="Mã đơn hàng: VAc__One-01", comments=[
        {"body": "Mã phiếu khám: EXAM-01"}, {"body": "Mã phiếu khám: EXAM-02"}])
    row = state["s03r_required_values"]["rows_derived"][0]
    assert row["values"]["ticket_code"] == "" and row["missing_text"] == ""
    assert not _handoff_inputs(state).get("ticket_code")


# ── red-on-revert: each fix, undone, turns a test red ─────────────────────────────────────────────────


def _mutated(mutate) -> dict:
    pack = _pack()
    mutate(_steps(pack))
    return pack


def _derivation(steps: dict, step: str, name: str) -> dict:
    return next(d for d in steps[step]["params"]["derivations"] if d["as"] == name)


def _replace(step: str, name: str, old: str, new: str):
    def mutate(steps: dict) -> None:
        d = _derivation(steps, step, name)
        assert old in d["expr"], (step, name, old)
        d["expr"] = d["expr"].replace(old, new)
    return mutate


def _go_needs_the_ticket_code(steps: dict) -> None:
    """Reverted: s00b `go` stops without a ticket code again."""
    _replace("s00b_ticket_facts", "go", "col['has_monitor'] == 1 and", "col['has_monitor'] == 1 and col['has_ticket_code'] == 1 and")(steps)


def _no_by_code_lookup(steps: dict) -> None:
    _derivation(steps, "s00b_ticket_facts", "lookup_code")["expr"] = "[]"


def _lookup_without_the_ticket_condition(steps: dict) -> None:
    """Reverted: BOTH lookups run for every ticket."""
    _replace("s00b_ticket_facts", "lookup", " and col['has_ticket_code'] == 1 else []", " else []")(steps)


def _fold_guard_only_by_ticket(steps: dict) -> None:
    steps[FOLD]["guard"] = f"s00b_ticket_facts.rows_derived.0.go == 1 and {BY_TICKET}.items.0.orderCode"


def _fold_reads_only_by_ticket(steps: dict) -> None:
    steps["s01a3_order_rows"]["inputs"]["rows"][0]["by_code"] = None  # #3018: the pairing step reads both
    _derivation(steps, FOLD, "ord")["expr"] = "col['by_ticket'] or {}"


def _ticket_scoped_numbers_without_a_ticket(steps: dict) -> None:
    """Reverted: depositedAmount / remainingAmount are taken from whatever answer came, ticket or not."""
    _replace(FOLD, "deposited", " if cell_text(col['ticket_code']) != '' else None", "")(steps)
    _replace(FOLD, "remaining", " if cell_text(col['ticket_code']) != '' else None", "")(steps)


def _paid_text_without_the_no_ticket_sentence(steps: dict) -> None:
    d = _derivation(steps, FOLD, "deposited_text")
    d["expr"] = d["expr"].split(" else ", 1)[1]


def _facts_unless_only_by_ticket(steps: dict) -> None:
    steps[FACTS]["degrade_when_skipped"]["unless"] = f"s00b_ticket_facts.rows_derived.0.go != 1 or not {BY_TICKET}.items.0.orderCode"


def _gate_ignores_the_code_lookup(steps: dict) -> None:
    _derivation(steps, "s00d2_gate_all", "lookup_code")["expr"] = "col['in_lookup_code']"  # #3018: the gate over all orders


_CONCLUDED = _the_order_is_read_by_code_and_concluded
_TWO_CODES = {"order_code": "VAC-MOCK-1120"}  # two paid codes, no typed one ⇒ the stop of s02b


@pytest.mark.parametrize(("mutate", "inputs", "check"), [
    (_go_needs_the_ticket_code, None, _CONCLUDED),
    (_no_by_code_lookup, None, _CONCLUDED),
    (_fold_guard_only_by_ticket, None, _CONCLUDED),
    (_fold_reads_only_by_ticket, None, _CONCLUDED),
    (_lookup_without_the_ticket_condition, None, _CONCLUDED),
    (_paid_text_without_the_no_ticket_sentence, None, lambda run, mocks: _no_zero_paid(run)),
    (_facts_unless_only_by_ticket, _TWO_CODES, _two_live_codes_stop_and_name_both),
], ids=lambda f: getattr(f, "__name__", None) if callable(f) else None)
def test_red_when_a_fix_of_the_no_ticket_path_is_reverted(monkeypatch, mutate, inputs, check):
    """Every check passes on the shipped pack (the tests above) and is red on the pack with ONE fix undone."""
    check(*_run(monkeypatch, inputs=inputs))  # green on the shipped pack
    run, mocks = _run(monkeypatch, inputs=inputs, pack=_mutated(mutate))
    with pytest.raises(AssertionError):
        check(run, mocks)


def test_red_when_the_ticket_scoped_numbers_are_read_without_a_ticket(monkeypatch):
    run, mocks = _run(monkeypatch, pack=_mutated(_ticket_scoped_numbers_without_a_ticket),
                      tamper=_answer_with_the_two_ticket_scoped_numbers_at_zero)
    with pytest.raises(AssertionError):
        _no_zero_paid(run)
    assert _row(run, FOLD)["deposited"] == 0  # the very 0 the design forbids


def test_red_when_the_image_gate_stops_blocking_the_code_lookup(monkeypatch):
    run, mocks = _run(monkeypatch, "gate_clear_list_asks_for_error_image", inputs={"ticket_code": None},
                      pack=_mutated(_gate_ignores_the_code_lookup))
    assert T_CODE in _calls(mocks, VAC)  # a «clear» picture would be looked up: the by-ticket path has no such leak


def test_red_when_w1_asks_for_the_ticket_code_again(lib, monkeypatch):
    """Reverted: tier '' for the ticket_code row (the 2.4.0 table) ⇒ the ask returns and the hand-off waits."""
    from services.tests import test_ams_2333_required_data as w1
    from services.tests.test_ams_2333_required_data import IMG, _guard

    rows = copy.deepcopy(w1._rows())
    for r in rows:
        if r["use_case"] == "INC-11.1" and r["field"] == "ticket_code":
            r["tier"] = ""
    monkeypatch.setattr(w1, "_rows", lambda: rows)
    state = w1._run(lib, "INC-11.1", project="VADS", text="Mã đơn hàng: VAc__One-01", attachments=IMG)
    assert "thiếu Mã phiếu khám" in state["s05a_ask_text"]["rows_derived"][0]["body"]
    assert _guard("s07c_exam_action", state) is False


def test_red_when_the_present_derivation_ignores_the_optional_tier(lib, monkeypatch):
    from services.tests import test_ams_2333_required_data as w1
    from services.tests.test_ams_2333_required_data import IMG

    steps = copy.deepcopy(w1._steps())
    d = next(x for x in steps["s03r_required_values"]["params"]["derivations"] if x["as"] == "present")
    assert d["expr"].startswith("[1 if cell_text(map_value('tier', r, '')) == 'optional' else (")
    d["expr"] = ("[(1 if col['values'][r['field']] else 0) if col['patterns'][i] else col['initial_present'][i] "
                 "for i, r in enumerate(col['rules'])]")
    monkeypatch.setattr(w1, "_steps", lambda: steps)
    state = w1._run(lib, "INC-11.1", project="VADS", text="Mã đơn hàng: VAc__One-01", attachments=IMG)
    assert state["s03r_required_values"]["rows_derived"][0]["missing_text"] == "mã phiếu khám"


@pytest.fixture(scope="module")
def lib():
    from services.tests.test_ams_2333_required_data import _library

    return _library()


# ── versions / files named by the brief ───────────────────────────────────────────────────────────────


def test_versions_and_the_tool_is_allowed_on_the_server():
    import services.tests.test_ams_2333_required_data as w1

    pack = _pack()
    wf = next(w for w in pack["workflows"] if w["id"] == INC11)
    overlay = json.loads((w1.W2.parent / "authoring" / w1.W2.name).read_text("utf-8"))
    assert (wf["version"], overlay["workflows"][INC11]["version"], pack["pack_version"], overlay["pack"]["pack_version"]) == (
        "2.14.0", "2.14.0", "0.7.113", "0.7.113")  # 0.7.70: #3089 R-24 (mã ngắn 5+7); 0.7.59: many orders (#3018)
    assert overlay["pack"]["_comment"][0] == pack["_comment"][0] and any(c.startswith("#2848") for c in pack["_comment"])  # MR sau chèn dòng mới lên đầu (#2807)
    server = next(s for s in pack["mcp_servers"] if s["server_key"] == VAC)
    assert server["allow_tools"] == ["getVaccineOrderByCode", "getVaccineOrderByTicket"]
    table = next(t for t in pack["tables"] if t["name"] == "ams_w2_conclusions")
    assert table["version"] == "1.68.0"  # no new conclusion row: check_id still follows isPayment
    w1_pack = json.loads(w1.W1.read_text("utf-8"))
    assert next(w for w in w1_pack["workflows"] if w["id"] == "wf_ams_w1_01")["version"] == "1.172.1"
    assert next(t for t in w1_pack["tables"] if t["name"] == "ams_required_fields")["version"] == "1.41.0"
    assert wf["definition"]["mcp_server_strategies"][VAC] == "item_actor_sso"
    ticket = next(i for i in wf["definition"]["inputs"] if i["name"] == "ticket_code")
    assert ticket["required"] is False and "x-agentos-chat-required" not in ticket


def test_the_new_step_and_its_authored_values_are_the_same_in_the_overlay_and_the_finished_pack():
    import services.tests.test_ams_2333_required_data as w1

    overlay = json.loads((w1.W2.parent / "authoring" / w1.W2.name).read_text("utf-8"))["workflows"][INC11]
    steps = _steps()
    assert BY_CODE in overlay["steps"]
    assert all(value == steps[sid][key] for sid, step in overlay["steps"].items() for key, value in step.items())
    draft = json.loads((w1.W2.parent / "drafts" / w1.W2.name).read_text("utf-8"))
    draft_steps = [s["id"] for w in draft["workflows"] if w["id"] == INC11 for s in w["definition"]["steps"]]
    assert draft_steps.index(BY_CODE) == draft_steps.index(BY_TICKET) + 1  # the overlay can only edit a step of the draft
    # the finished step order is the draft's
    assert list(steps).index(BY_CODE) == list(steps).index(BY_TICKET) + 1


def _gateway_answer_without_its_amount(result, tool):
    """The payment gateway answer of the chosen code with no totalRealAmount (the gateway gave no number)."""
    return {k: v for k, v in result.items() if k != "totalRealAmount"} if tool == T_PAY.split(".")[-1] else result


def test_no_gateway_amount_is_chua_co_and_never_a_collected_clause_in_the_comment(monkeypatch):
    run, mocks = _run(monkeypatch, tamper=_gateway_answer_without_its_amount)
    comment = _row(run, NOTE)["team_comment"]
    assert _row(run, FACTS)["pay_real_text"] == "chưa có"  # the gateway gave no number: «chưa có», never 0
    assert "đã thu" not in comment and "chưa có cho mã" not in comment, comment  # #2927: the short comment has no money clause at all
    assert "Đối chiếu thêm" not in comment
