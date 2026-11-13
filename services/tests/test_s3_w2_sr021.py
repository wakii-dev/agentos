"""SR-02.1 "Hỗ trợ kiểm tra thông tin đơn hàng" on aegis (spec ams-sr-02-1-aegis T-4 / T-5).

Pinned (red when the property is broken):
  * FADS only (AD-5); every read goes through aegis with the REQUESTER's token (R-12) —
    ict-payment-read.getPaymentByTransCode, ict-order-read.getOrderCheckSnapshot /
    getOrderByOrderCode / getEInvoiceByOrderCode — and nothing reads rsa-by-project (R-1);
  * the golden covers every conclusion of R-8 and the payment-transaction lookup (R-7);
  * the e-invoice read is OFF by tenant DATA (OQ-6): no case calls it, and flipping the data
    (not the code) makes the same run read and report the invoice (R-4);
  * the log retention is DATA (AD-4 / R-5): the same run concludes log_expired once the
    tenant's retention is shorter than the order's age, and then hands nothing off;
  * the hand-off to wf_ams_log_trace passes only inputs that workflow declares, with the
    snapshot's employees as expected_events (R-5), and only when the order exists and its
    log is within retention;
  * the amount check compares totalBill (after vouchers) and names totalBillWithoutVoucher.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from services.runtime.ai.eval.workflow_golden_data import load_golden
from services.tests._golden_fake_engine import (
    compile_workflows, compiled_definition, load_pack_file, run_golden,
)

PACK_FILE = "ams-w2-order-payment-investigation.json"
WF, TENANT = "wf_ams_sr_02_1", "fptshop"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden" / f"{WF}.jsonl"
CONCLUSION = "outputs.s02b_detect.decisions.0"
CONCLUSIONS = {"order_not_found", "mismatch_found", "log_expired", "needs_log_trace",
               "all_match"}
READS = [("ict-payment-read", "getPaymentByTransCode"),
         ("ict-order-read", "getOrderCheckSnapshot"),
         ("ict-order-read", "getOrderByOrderCode"),
         ("ict-order-read", "getEInvoiceByOrderCode")]
EINVOICE, TRACE = "s01h_get_einvoice_by_order_code", "s01k_log_trace_handoff"


def _pack() -> dict:
    return load_pack_file(PACK_FILE)


def _cases() -> dict[str, dict]:
    return {c["id"]: c for c in load_golden(GOLDEN).cases}


def _steps() -> dict[str, dict]:
    wf = next(w for w in _pack()["workflows"] if w["id"] == WF)
    return {s["id"]: s for s in wf["definition"]["steps"]}


def _run_one(tmp_path: Path, case_id: str, pack: dict):
    """One golden case on ``pack`` (possibly with changed tenant data) — the engine."""
    lines = GOLDEN.read_text(encoding="utf-8").splitlines()
    one = tmp_path / "one.jsonl"
    one.write_text("\n".join([lines[0]] + [ln for ln in lines[1:]
                                           if json.loads(ln)["id"] == case_id]) + "\n",
                   encoding="utf-8")
    _, _, engine = run_golden(one, tmp_path / "out", compile_workflows(pack, TENANT),
                              tenant=TENANT)
    (run,) = engine.runs.values()
    return run


def _records(value):
    return value.get("records") if isinstance(value, dict) else value


def _with_tenant_param(name: str, value: str) -> dict:
    pack = copy.deepcopy(_pack())
    pack["deployment"]["tenant_params"][TENANT][name] = value
    return pack


def test_fads_only_and_every_read_is_aegis_with_the_requester_token():
    from services.runtime.tools.mcp_requester_identity import requires_company_identity
    from services.runtime.workforce_seed import pack_v2

    pack = _pack()
    assert pack_v2.workflow_scope(pack, WF) == [TENANT]
    # 1.2.4: + order_created_at in the hand-off to wf_ams_log_trace (multi-chain R-12)
    assert next(w for w in pack["workflows"] if w["id"] == WF)["version"] == "1.2.4"
    calls = [st["inputs"] for st in compiled_definition(pack, WF)["steps"]
             if st.get("activity") == "mcp_call"]
    assert [(c["server"], c["tool"], c["compiled_effects"]) for c in calls] == \
        [(s, t, "read") for s, t in READS]
    servers = {s["server_key"]: s for s in pack["mcp_servers"]}
    for key in {s for s, _ in READS}:
        s = servers[key]
        assert (s["transport"], s["token_strategy"], s["delegation_level"]) == \
            ("aegis", "user", "L0"), key
        assert requires_company_identity(token_strategy=s["token_strategy"],
                                         transport=s["transport"])
    assert "rsa-by-project" not in json.dumps(compiled_definition(pack, WF))


def test_the_golden_covers_every_conclusion_and_the_transaction_lookup():
    cases = _cases()
    got = {c["expect"]["decisions"][CONCLUSION]["check_id"] for c in cases.values()}
    assert got == CONCLUSIONS
    by_txn = [c for c in cases.values() if "payment_trans_code" in c["trigger"]["inputs"]]
    assert {c["expect"]["decisions"][CONCLUSION]["check_id"] for c in by_txn} == \
        {"needs_log_trace", "mismatch_found", "order_not_found"}
    for c in cases.values():
        d = c["expect"]["decisions"]
        assert d["calls.ict-order-read.getEInvoiceByOrderCode"] == 0, c["id"]  # flag off
        assert d["writes"] == 0 and d["outputs.s02b_detect.decisions.1"] == {"$present": False}
        assert "sku" in c["trigger"]["inputs"] or c["id"] != "all_match_sku_promotion_amount"


def test_the_einvoice_read_is_off_by_tenant_data_and_on_by_data_alone(tmp_path):
    step = _steps()[EINVOICE]
    assert step["guard"].startswith("'${tenant.sr021_einvoice_check}' == 'on'")
    assert _pack()["deployment"]["tenant_params"][TENANT]["sr021_einvoice_check"] == "off"
    run = _run_one(tmp_path, "all_match_sku_promotion_amount",
                   _with_tenant_param("sr021_einvoice_check", "on"))
    status = {s["step_id"]: s["status"] for s in run["steps"]}
    assert status[EINVOICE] == "succeeded"
    reply = _records(run["outputs"]["s01j_check_facts"]["rows_derived"])[0]["reply"]
    assert "HĐĐT: đã cấp số 0000201, ký hiệu C26TMK, ngày 04/11/2026 10:26:00." in reply


def test_the_log_retention_is_tenant_data(tmp_path):
    """needs_log_trace at 7 days (the golden); the SAME run with a 1-day retention is
    log_expired and hands nothing to the log-trace worker — no code changed."""
    case = "needs_log_trace_by_payment_trans_code"
    assert _cases()[case]["expect"]["decisions"][CONCLUSION]["check_id"] == "needs_log_trace"
    run = _run_one(tmp_path, case, _with_tenant_param("sr021_log_retention_days", "1"))
    decision = _records(run["outputs"]["s02b_detect"]["decisions"])[0]
    assert (decision["check_id"], decision["retention"], decision["log_age_days"]) == \
        ("log_expired", 1, 2)
    assert {s["step_id"]: s["status"] for s in run["steps"]}[TRACE] == "skipped"


def test_the_log_trace_handoff_carries_the_snapshot_employees():
    trace_wf = load_pack_file("ams-log-trace.json")["workflows"][0]
    declared = {i["name"] for i in trace_wf["definition"]["inputs"]}
    step = _steps()[TRACE]
    params = step["params"]
    assert (params["target_workflow"], params["allowed_targets"]) == \
        (trace_wf["id"], [trace_wf["id"]])
    assert set(params["handoff_inputs"]) <= declared
    assert params["handoff_inputs"]["expected_events"] == \
        "${s01d_expected_events.rows_templated?}"
    assert step["guard"] == ("s01j_check_facts.rows_derived.0.found == 1 and "
                             "s01j_check_facts.rows_derived.0.log_expired == 0")
    columns = [c["as"] for c in _steps()["s01d_expected_events"]["params"]["columns"]]
    assert columns == ["process_step", "employee_code", "ts"]  # wf_ams_log_trace's table
    for c in _cases().values():
        d = c["expect"]["decisions"]
        issued = d["steps.s01k_log_trace_handoff.status"] == "succeeded"
        row = d[CONCLUSION]
        assert issued == (row["found"] == 1 and row["log_expired"] == 0), c["id"]
        if issued:
            assert d["outputs.s01d_expected_events.rows_templated.0"]["ts"].endswith("+07:00")


@pytest.mark.parametrize(("case", "fragment"), [
    ("mismatch_amount_vs_total_bill",
     "requester nêu 5990000, hệ thống ghi totalBill 5680000 đ (trước voucher "
     "totalBillWithoutVoucher 5680000 đ)"),
    ("mismatch_promotion_not_on_order", "requester nêu KM-MOCK-99, hệ thống ghi KM-MOCK-01"),
    ("mismatch_sku_not_on_order", "requester nêu MOCK-SKU-001, hệ thống ghi MOCK-SKU-003"),
    ("mismatch_transaction_of_another_order",
     "requester nêu ICT-MOCK-0201, hệ thống ghi ICT-MOCK-0299"),
])
def test_each_mismatch_names_both_sides(case, fragment):
    row = _cases()[case]["expect"]["decisions"][CONCLUSION]
    assert (row["check_id"], row["mismatches"]) == ("mismatch_found", 1)
    assert fragment in row["mismatch_text"]


def test_the_resolved_handoff_passes_the_log_trace_input_contract(tmp_path, monkeypatch):
    """Review pass 1 (P0): the run-time gate ``check_declared_inputs`` refused the
    ``table`` input ``expected_events`` (a frame envelope on the wire) — every order within
    retention failed at s01k. The REAL resolved hand-off of a golden case must pass it."""
    from services.runtime.activities import handoff
    from services.runtime.triggers.targets import check_declared_inputs

    seen: list[dict] = []
    real = handoff.allowed_target

    def spy(params, target, tenant):
        seen.append(params)
        return real(params, target, tenant)

    monkeypatch.setattr(handoff, "allowed_target", spy)
    _run_one(tmp_path, "all_match_sku_promotion_amount", _pack())
    trace_wf = load_pack_file("ams-log-trace.json")["workflows"][0]
    (params,) = [p for p in seen if p["target_workflow"] == trace_wf["id"]]
    assert _records(params["inputs"]["expected_events"])[0]["process_step"] == 1
    check_declared_inputs(trace_wf["definition"], params["inputs"])


@pytest.mark.parametrize("value", ["tenants/x/rows.csv", [1, 2], {"a": 1}])
def test_a_table_input_takes_rows_only(value):
    from services.runtime.triggers.targets import SpawnRefused, check_declared_inputs

    definition = {"inputs": [{"name": "rows", "type": "table", "required": False}]}
    check_declared_inputs(definition, {"rows": [{"a": 1}]})
    with pytest.raises(SpawnRefused, match="phải là bảng"):
        check_declared_inputs(definition, {"rows": value})


def test_without_a_ticket_date_the_log_age_names_its_real_anchor(tmp_path):
    """A hand-off from W1-01 carries no as_of: the age is then counted from the order's
    own day and the reply must say so, never "ngày nhận ticket" (review pass 1, P2)."""
    lines = GOLDEN.read_text(encoding="utf-8").splitlines()
    case = json.loads(next(ln for ln in lines[1:]
                           if json.loads(ln)["id"] == "all_match_sku_promotion_amount"))
    case["trigger"]["inputs"]["as_of"] = None
    golden = tmp_path / "g.jsonl"
    golden.write_text(lines[0] + "\n" + json.dumps(case, ensure_ascii=False) + "\n",
                      encoding="utf-8")
    _, _, engine = run_golden(golden, tmp_path / "out", compile_workflows(_pack(), TENANT),
                              tenant=TENANT)
    (run,) = engine.runs.values()
    row = _records(run["outputs"]["s01j_check_facts"]["rows_derived"])[0]
    assert "ngày trước ngày nhận ticket" not in row["log_text"]
    assert "lượt không kèm ngày nhận ticket" in row["log_text"]


def test_the_reply_names_the_vendor_and_never_claims_a_transaction_code():
    """#1916, run_7b5505455a864207: ``details[].transactionVendor`` holds the vendor's NAME (real
    order: VNPAY), so "mã giao dịch đối tác: VNPAY" claimed a code the order does not give."""
    wf = next(w for w in _pack()["workflows"] if w["id"] == WF)
    assert "mã giao dịch đối tác" not in json.dumps(wf["definition"]["steps"], ensure_ascii=False)
    reply = _cases()["all_match_sku_promotion_amount"]["expect"]["decisions"][
        "outputs.s01j_check_facts.rows_derived.0.reply"]
    assert "(đối tác: MoMo)" in reply


def _facts(**col) -> dict:
    """The reply step's own derivations, in order, on one row."""
    from services.runtime.specs.expr_engine import evaluate

    wf = next(w for w in _pack()["workflows"] if w["id"] == WF)
    step = next(s for s in wf["definition"]["steps"] if s["id"] == "s01j_check_facts")
    col = {"order_status_code": 1, "order_status": "Confirmed", "promotions": None, **col}
    for d in step["inputs"]["derivations"] if "derivations" in step["inputs"] \
            else step["params"]["derivations"]:
        if d["as"] in ("promo_items", "promo_unique", "promo_text", "completion_text"):
            col[d["as"]] = evaluate(d["expr"], {"col": col, **col})
    return col


def test_the_promotions_are_stated_without_being_asked_bounded_and_unique():
    rows = [{"promotionCode": f"KM-{i}", "promotionName": f"Tên {i}", "discount": 0} for i in range(7)]
    text = _facts(promotions=rows + rows[:1])["promo_text"]  # discount 0 is real data
    assert text == "KM-0 (Tên 0); KM-1 (Tên 1); KM-2 (Tên 2); KM-3 (Tên 3); KM-4 (Tên 4) và 2 mục khác"
    assert _facts(promotions=[{"promotionCode": "KM-9"}])["promo_text"] == "KM-9"
    for none in (None, []):
        assert _facts(promotions=none)["promo_text"] == "đơn không áp khuyến mãi"


@pytest.mark.parametrize(("code", "name", "said"), [
    (4, "Completed", "đã hoàn tất (trạng thái Completed), hệ thống không lưu giờ hoàn tất riêng"),
    (6, "FinishDeposit", "chưa hoàn tất (trạng thái FinishDeposit)"),
    (1, "Confirmed", "chưa hoàn tất (trạng thái Confirmed)"),
    (2, "Cancel", "trạng thái Cancel, hệ thống không lưu giờ hoàn tất riêng"),
])
def test_no_field_is_passed_off_as_the_completion_time(code, name, said):
    """OMS has no completion timestamp; commitTime is set when a POS order is created (spec #1916)."""
    assert said in _facts(order_status_code=code, order_status=name, promotions=None)["completion_text"]
    wf = next(w for w in _pack()["workflows"] if w["id"] == WF)
    step = next(s for s in wf["definition"]["steps"] if s["id"] == "s01j_check_facts")
    assert "commitTime" not in json.dumps(step, ensure_ascii=False)


def test_the_einvoice_line_says_the_api_is_off_and_where_the_issuance_log_is():
    cases = _cases()
    reply = cases["all_match_sku_promotion_amount"]["expect"]["decisions"][
        "outputs.s01j_check_facts.rows_derived.0.reply"]
    assert "API HĐĐT tạm tắt" in reply and "kết quả Truy vết thao tác (nguồn einvoice)" in reply
    expired = cases["log_expired_old_order"]["expect"]["decisions"][
        "outputs.s01j_check_facts.rows_derived.0.reply"]
    assert "log xuất HĐĐT đã quá hạn lưu" in expired and "nguồn einvoice" not in expired
