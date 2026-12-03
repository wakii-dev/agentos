"""SR-02.1's former HĐĐT read via the read-only ict-einvoice-read (R-15, spec ams-sr-02-1-aegis T-11,
#2061) and its deterministic promotion condition table (R-16) — both MOVED out of SR-02.1 (spec
ams-sr-23-ict-order-checks AD-2, one source): the promotion check to SR-23.2 (``wf_ams_sr_23_2``,
#2084), the HĐĐT to SR-23.3 (``wf_ams_sr_23_3``, #2085). The tests below run those goldens, whose
``p_<case>`` cases are the SR-02.1 cases carried over (answering to their SR-02.1 names).

Pinned (red when the property is broken):
  * the side-effecting rsa-v2 ``getEInvoiceByOrderCode`` is never called (no step, no golden
    call) and no tenant flag guards the e-invoice any more;
  * the official invoice is read first; the temporary one ONLY when the official read failed or
    has no number — decided on the read's own result (``failed``), never on the gateway's error
    text; both failing ⇒ "chưa đọc được
    HĐĐT", never "chưa cấp" stated as a fact;
  * a company invoice shows the buyer's MST + company name, a personal one shows neither; no
    customer field reaches any output of the run;
  * promotion codes = the requester's + those applied on the order, distinct, at most 5 (the
    rest counted, never silently dropped); none ⇒ no promotion call at all;
  * the condition table is deterministic: each R-16 golden case fails exactly the condition it
    was built for; every reply that read a promotion says it is today's configuration;
  * result tables stay within the chat cap.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.ai.chat_card_run_result import CHAT_RESULT_MAX_COLUMNS
from services.runtime.ai.eval.workflow_golden_data import load_golden
from services.tests._golden_fake_engine import (
    compile_workflows, compiled_definition, load_pack_file, run_golden,
)

PACK_FILE = "ams-w2-order-payment-investigation.json"
WF, PWF, EWF, TENANT = "wf_ams_sr_02_1", "wf_ams_sr_23_2", "wf_ams_sr_23_3", "fptshop"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden" / f"{WF}.jsonl"
PGOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden" / f"{PWF}.jsonl"
EGOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden" / f"{EWF}.jsonl"
FACTS = "s01i_check_facts"  # SR-02.1 2.1.0 reply
# SR-23.3 (the moved HĐĐT read)
INV, TMP = "s02a_get_einvoice_by_trans_code", "s02b_get_temp_einvoice_by_trans_code"
EFACTS = "s02e_einvoice_facts"
# SR-23.2 (the moved promotion check)
KEYS, PRO, DATES, VN = ("s01b_order_facts", "s02a_get_promotion_by_code", "s02c_date_rows",
                        "s02d_dates_vn")
COND, TABLE, NOTE = "s02e_promo_conditions", "s02f_promo_table", "s03d_ticket_text"
NOTE_KEY = f"outputs.{NOTE}.rows_derived.0.ticket_note"
DISCLAIMER = "theo cấu hình CTKM hiện tại, không phải lúc tạo đơn"
CALL = "calls.{}.{}".format
#: R-16 golden case → the ONE condition of the requester's code that is not met.
NOT_MET = {"promotion_ended_before_order": ("KM-MOCK-02", "Ngày giờ hiệu lực"),
           "promotion_other_shop": ("KM-MOCK-03", "Shop áp dụng"),
           "promotion_sku_not_in_program": ("KM-MOCK-04", "Sản phẩm áp dụng / loại trừ"),
           "promotion_below_minimum_bill": ("KM-MOCK-05", "Giá trị hoá đơn"),
           # review pass 1: hours ("8:00" normalised), quantity, the shop of the payment
           # transaction, a Z end the same day, a local (no offset = UTC) end the same day
           "promotion_hour_not_met": ("KM-MOCK-06", "Giờ hiệu lực trong ngày"),
           "promotion_quantity_not_met": ("KM-MOCK-07", "Số lượng tối thiểu"),
           "promotion_shop_from_payment_transaction": ("KM-MOCK-03", "Shop áp dụng"),
           "promotion_utc_dates_end_same_day": ("KM-MOCK-08", "Ngày giờ hiệu lực"),
           "promotion_local_end_same_day": ("KM-MOCK-09", "Ngày giờ hiệu lực"),
           # review 2 N2: an explicit +07:00 is converted exactly (ends 09:59, order 10:00)
           "promotion_plus7_end_before_order": ("KM-MOCK-14", "Ngày giờ hiệu lực"),
           # owner 2026-11-14 (AD-S3-15): API times without an offset are UTC
           "promotion_offsetless_utc_midnight_end": ("KM-MOCK-13", "Ngày giờ hiệu lực"),
           "promotion_hours_utc_window": ("KM-MOCK-17", "Giờ hiệu lực trong ngày"),
           "order_time_utc_vs_plus7_end": ("KM-MOCK-18", "Ngày giờ hiệu lực"),
           "promotion_bare_date_order_next_vn_day": ("KM-MOCK-22", "Ngày giờ hiệu lực")}
#: Conditions checked on nothing (no order-side data): always "không đối chiếu", never đạt.
NOT_CHECKED = {"promotion_unreadable_date": ("KM-MOCK-10", {"Ngày giờ hiệu lực"}),
               "promotion_shop_unknown": ("KM-MOCK-03", {"Shop áp dụng"}),
               "promotion_region_quota_category": (
                   "KM-MOCK-11", {"Vùng áp dụng", "Quota (số suất)",
                                  "Sản phẩm áp dụng / loại trừ"})}
#: Customer fields that must never appear as a key anywhere in a run's outputs (R-11).
PII_KEYS = ("customer", "phone", "mobile", "email", "address", "passport", "idcard",
            "receivername", "buyername")
#: Amounts named after the customer (getOrderByOrderCode allowlist, INC-08.1 AD-20) — not PII.
AMOUNT_KEYS = {"totalCustomerDeposit", "totalCustomerDepositedAndPaid"}


def _pack() -> dict:
    return load_pack_file(PACK_FILE)


def _steps(wf_id: str = PWF) -> dict[str, dict]:
    wf = next(w for w in _pack()["workflows"] if w["id"] == wf_id)
    return {s["id"]: s for s in wf["definition"]["steps"]}


def _cases(golden: Path = GOLDEN) -> dict[str, dict]:
    return {c["id"]: c for c in load_golden(golden).cases}


def _records(value):
    return value.get("records") if isinstance(value, dict) else value


@pytest.fixture(scope="module")
def runs(tmp_path_factory) -> dict[str, dict]:
    """Every golden case run once on the fake engine (the real compiled workflow)."""
    out = tmp_path_factory.mktemp("sr021")
    _, _, engine = run_golden(GOLDEN, out / "o", compile_workflows(_pack(), TENANT),
                              tenant=TENANT)
    ids = [c["id"] for c in load_golden(GOLDEN).cases]
    return dict(zip(ids, engine.runs.values(), strict=True))


@pytest.fixture(scope="module")
def pruns(tmp_path_factory) -> dict[str, dict]:
    """Every SR-23.2 golden case run once; a carried-over case answers to its SR-02.1 name."""
    out = tmp_path_factory.mktemp("sr232")
    _, _, engine = run_golden(PGOLDEN, out / "o", compile_workflows(_pack(), TENANT),
                              tenant=TENANT)
    ids = [c["id"].removeprefix("p_") for c in load_golden(PGOLDEN).cases]
    return dict(zip(ids, engine.runs.values(), strict=True))


@pytest.fixture(scope="module")
def eruns(tmp_path_factory) -> dict[str, dict]:
    """Every SR-23.3 golden case run once; a carried-over case answers to its SR-02.1 name."""
    from services.tests.test_ams_2126_sr231_pack import _platform_evidence_filenames

    out = tmp_path_factory.mktemp("sr233")
    with _platform_evidence_filenames():
        _, _, engine = run_golden(EGOLDEN, out / "o", compile_workflows(_pack(), TENANT),
                                   tenant=TENANT)
    ids = [c["id"].removeprefix("p_") for c in load_golden(EGOLDEN).cases]
    return dict(zip(ids, engine.runs.values(), strict=True))


def _einvoice_text(run: dict) -> str:
    return _records(run["outputs"][EFACTS]["rows_derived"])[0]["einvoice_text"]


def _note(run: dict) -> str:
    return _records(run["outputs"][NOTE]["rows_derived"])[0]["ticket_note"]


def _status(run: dict) -> dict[str, str]:
    return {s["step_id"]: s["status"] for s in run["steps"]}


def test_the_rsa_einvoice_read_and_its_flag_are_gone():
    text = json.dumps(compiled_definition(_pack(), WF)) + json.dumps(compiled_definition(_pack(), EWF))
    assert "getEInvoiceByOrderCode" not in text and "sr021_einvoice_check" not in text
    assert "ict-einvoice-read" not in json.dumps(compiled_definition(_pack(), WF))  # moved, #2085
    assert "sr021_einvoice_check" not in _pack()["deployment"]["tenant_params"][TENANT]
    for case in _cases().values():
        assert case["expect"]["decisions"][CALL("ict-order-read", "getEInvoiceByOrderCode")] == 0


def test_the_temporary_invoice_follows_the_official_reads_own_result_not_its_text():
    steps = _steps(EWF)
    assert steps[TMP]["guard"] == ("s01b_order_facts.rows_derived.0.order_found == 1 and "
                                   f"({INV}.failed or not {INV}.items.0.numBill)")
    for sid in (INV, TMP):  # one order code, an upstream error is a resolvable item
        assert steps[sid]["for_each"]["on_item_error"] == "continue"
    # Order classification and invoice selection use structured outcomes.
    readers = {(sid, d["as"]) for sid, s in steps.items()
               for d in (s.get("params") or {}).get("derivations") or [] if "status:" in d.get("expr", "")}
    assert not readers
    state = next(d for d in steps[EFACTS]["params"]["derivations"] if d["as"] == "einvoice_state")
    assert "err" not in state["expr"]


@pytest.mark.parametrize(("case", "official", "temporary", "said"), [
    ("all_match_sku_promotion_amount", 1, 0,  # a Z invoice date ⇒ VN time
     "Đã phát hành: số 0000201, ký hiệu C26TMK, mẫu 1, loại 01GTKT, ngày 04/11/2026 10:26,"),
    # owner 2026-11-14 (AD-S3-15): an invoice date WITHOUT an offset is UTC ⇒ VN time
    ("einvoice_company_tax_number", 1, 0, "ngày 01/10/2026 09:31, tạo mới, "
                                          "cấp sau, Cửa hàng SHOP-MOCK-02, tổng "
                                          "2490000 đ, người mua là doanh nghiệp: MST MST-MOCK-0205, "
                                          "Công ty Mock 0205"),
    # +00:00 offset ⇒ 15:05 VN; the official read FAILED here (FIS 403), so the text says so (#2085 F-5)
    ("einvoice_temporary_only_no_promotion", 1, 1,
     "Đã đọc bản tạm: ký hiệu C26TTM, mẫu 1, loại 01GTKT, ngày 05/11/2026 15:05"),
    # Refused invoice reads leave the issuance state unconfirmed.
    ("cancelled_order_nothing_to_compare", 1, 1,
     "Chưa đọc được thông tin hóa đơn điện tử."),
    # review P3: an official answer without a number, the temporary read fails
    ("einvoice_official_without_number_temp_error", 1, 1,
     "Chưa đọc được thông tin hóa đơn điện tử."),
])
def test_each_einvoice_outcome(eruns, case, official, temporary, said):
    run = eruns[case]
    calls = [sum(1 for r in run["outputs"][sid]["report"] if r["status"] != "skipped")
             for sid in (INV, TMP)]
    assert calls == [official, temporary]
    shown = _einvoice_text(run)
    evidence = json.dumps(run["outputs"]["s03c_evidence"]["report"]["frame"], ensure_ascii=False)
    handoff = json.dumps(run["outputs"]["s03e_handoff"]["inputs"], ensure_ascii=False)
    assert said in shown and said in evidence
    assert "chưa cấp" not in shown
    for text in (shown, evidence, handoff):
        if case != "einvoice_company_tax_number":
            for company_detail in ("người mua là doanh nghiệp", "MST-MOCK-0205", "Công ty Mock 0205"):
                assert company_detail not in text
        assert "chưa cấp" not in text.replace("không kết luận HĐ chưa cấp", "")
        assert "chưa thấy trên hệ thống" not in text  # requester narrative
        assert "monitor.mau23@mock.example" not in text
        assert "MST-MOCK-SELLER" not in text
        assert "status: 403" not in text


def test_no_customer_field_reaches_any_output(eruns, pruns):
    def keys(node):
        if isinstance(node, dict):
            for k, v in node.items():
                yield str(k)
                yield from keys(v)
        elif isinstance(node, list):
            for v in node:
                yield from keys(v)

    for case, run in [(c, eruns[c]) for c in ("einvoice_company_tax_number",
                                             "einvoice_temporary_only_no_promotion")] + list(
            pruns.items()):
        outputs = {k: v for k, v in run["outputs"].items()  # the ticket's staff Monitor: no
                   if k != "s00a_jira_get_issue"}                 # customer field
        staff_identity = {"monitor_email", "monitor_email_raw"}
        found = [k for k in keys(outputs) if k not in AMOUNT_KEYS | staff_identity
                 and any(p in k.casefold() for p in PII_KEYS)]
        assert found == [], (case, found)


def _lookup(expected: str | None, promotions: list[dict] | None) -> dict:
    from services.runtime.specs.expr_engine import evaluate

    col = dict.fromkeys(("error", "order_status", "created", "modified", "commit", "created_by",
                         "total_bill"))
    col.update({"lookup": [{"order_code": "ICT-MOCK-1"}], "order_code": "ICT-MOCK-1",
                "found_code": "ICT-MOCK-1", "order_status_code": 4, "err_labels": [],
                "asked": [expected.strip()] if expected else [], "promotions": promotions,
                "status_table": next(t for t in _pack()["tables"]
                                     if t["name"] == "ams_oms_order_status")["rows"]})
    for d in _steps()[KEYS]["params"]["derivations"]:
        col[d["as"]] = evaluate(d["expr"], {"col": col, **col})
    return col


def test_the_codes_to_read_are_distinct_bounded_and_counted():
    rows = [{"promotionCode": f"KM-{i}"} for i in range(7)]
    col = _lookup(" KM-3 ", rows + rows[:2])
    assert col["promo_codes"] == ["KM-3", "KM-0", "KM-1", "KM-2", "KM-4"]
    assert (col["promo_count"], col["promo_more"]) == (5, 2)  # the rest is said, not dropped
    assert col["asked_missing"] == 0 and _lookup("KM-9", rows)["asked_missing"] == 1
    assert _lookup(None, None)["promo_codes"] == []
    assert _steps()[PRO]["for_each"]["max_items"] == 5
    assert _steps()[PRO]["guard"] == f"{KEYS}.rows_derived.0.promo_count"


def test_no_code_means_no_promotion_call(runs, pruns):
    for case in ("einvoice_temporary_only_no_promotion", "mismatch_sku_not_on_order"):
        d = _cases()[case]["expect"]["decisions"]  # SR-02.1
        assert CALL("ict-promotion-read", "getPromotionByCode") not in d  # SR-02.1 reads none
        assert "ict-promotion-read" not in _records(
            runs[case]["outputs"][FACTS]["rows_derived"])[0]["reply"]
    d = _cases(PGOLDEN)["f_no_code_no_promotion"]["expect"]["decisions"]
    assert d[CALL("ict-promotion-read", "getPromotionByCode")] == 0
    assert _status(pruns["f_no_code_no_promotion"])[TABLE] == "skipped"
    assert "Khuyến mãi —" not in _note(pruns["f_no_code_no_promotion"])


@pytest.mark.parametrize("case", list(NOT_MET))
def test_each_promotion_case_fails_exactly_its_condition(pruns, case):
    code, condition = NOT_MET[case]
    rows = _records(pruns[case]["outputs"][TABLE]["rows_templated"])
    failed = [(r["code"], r["condition"]) for r in rows if r["status"] == "không đạt"]
    assert failed == [(code, condition)]
    assert _cases(PGOLDEN)["p_" + case]["expect"]["decisions"][f"outputs.{TABLE}.rows_templated.0"]
    # the order's own promotion still meets every condition that can be checked
    assert {r["status"] for r in rows if r["code"] == "KM-MOCK-01"} <= {"đạt", "không đối chiếu"}
    reply = _note(pruns[case])
    assert f"{code} " in reply and f"không đạt {condition}" in reply


@pytest.mark.parametrize("case", list(NOT_CHECKED))
def test_unchecked_conditions_are_shown_and_never_met(pruns, case):
    code, conditions = NOT_CHECKED[case]
    rows = _records(pruns[case]["outputs"][TABLE]["rows_templated"])
    got = {r["condition"]: r["status"] for r in rows if r["code"] == code}
    assert {c: got[c] for c in conditions} == dict.fromkeys(conditions, "không đối chiếu")
    reply = _note(pruns[case])
    assert all(c in reply.split("chưa đối chiếu: ", 1)[1] for c in conditions)


def test_a_promotion_read_error_names_the_servers_reason(pruns):
    (row,) = [r for r in _records(pruns["promotion_read_error"]["outputs"][TABLE]["rows_templated"])
              if r["code"] == "KM-MOCK-98"]
    assert (row["condition"], row["status"]) == ("Cấu hình CTKM", "không đối chiếu")
    # the server's 403 as a short reason for the ticket / image (Kiro P2-3); raw text: run page
    assert row["actual"] == "chưa đọc được cấu hình CTKM: tài khoản chạy chưa có quyền xem dữ liệu này"


def test_vendor_dates_go_through_the_declared_iso8601_column_not_the_expression():
    steps = _steps()
    assert steps[VN]["params"]["column_formats"] == {"iso": "ISO8601"}
    assert steps[VN]["inputs"]["rows"] == f"${{{DATES}.rows_derived.0.date_rows}}"
    # the order's own creation time is the first date row (never all-unreadable)
    assert next(d for d in steps[DATES]["params"]["derivations"]
                if d["as"] == "texts")["expr"].startswith("[cell_text(v) for v in [col['created']]")
    assert "dt_of(" not in json.dumps(steps, ensure_ascii=False)


def _amount(min_amount, max_amount, total=5680000) -> str:
    from services.runtime.specs.expr_engine import evaluate

    d = next(d for d in _steps()[COND]["params"]["derivations"] if d["as"] == "rows_amount")
    promo = {"i": 0, "code": "K", "found": 1,
             "p": {"amountCondition": {"type": "1", "minAmount": min_amount,
                                       "maxAmount": max_amount}}}
    col = {"promos": [promo], "total_bill": total}
    (row,) = evaluate(d["expr"], {"col": col, **col})
    return row["status"]


def test_a_zero_amount_bound_is_no_bound():
    assert _amount(0, 0) == "đạt"
    assert _amount(10000000, 0) == "không đạt"
    assert _amount(0, 5000000) == "không đạt"
    assert _amount(1000000, 9000000) == "đạt"


def _date_row(pruns, case: str, code: str) -> dict:
    rows = _records(pruns[case]["outputs"][TABLE]["rows_templated"])
    (row,) = [r for r in rows if r["code"] == code and r["condition"] == "Ngày giờ hiệu lực"]
    return row


def test_api_times_without_an_offset_are_utc_shown_in_vn(pruns):
    """Owner decision 2026-11-14 (AD-S3-15): "giờ ở api là timezone +0 cần quy về +7" — ONE
    reading: an offset-less API time is UTC, shown and compared in VN time."""
    # UTC midnight is 07:00 VN, not the whole VN day
    row = _date_row(pruns, "promotion_offsetless_utc_midnight_end", "KM-MOCK-13")
    assert (row["required"], row["status"]) == (
        "từ 01/11/2026 07:00 đến 04/11/2026 07:00", "không đạt")
    # the order time likewise: 2026-11-04T10:00:00 = 17:00 VN, after the 12:00 +07:00 end
    row = _date_row(pruns, "order_time_utc_vs_plus7_end", "KM-MOCK-18")
    assert (row["actual"], row["status"]) == ("tạo đơn 04/11/2026 17:00", "không đạt")
    # an explicit +07:00 / Z is exact
    row = _date_row(pruns, "order_time_plus7_exact", "KM-MOCK-18")
    assert (row["actual"], row["status"]) == ("tạo đơn 04/11/2026 10:00", "đạt")
    row = _date_row(pruns, "promotion_plus7_end_after_order", "KM-MOCK-15")
    assert (row["required"], row["status"]) == ("từ 01/11/2026 00:00 đến 04/11/2026 10:30", "đạt")
    # hours are a UTC window: 09:00–11:00 UTC shown 16:00–18:00 VN; the order is 03:00 UTC
    hour = _condition(pruns, "promotion_hours_utc_window", "KM-MOCK-17", "Giờ hiệu lực trong ngày")
    assert (hour["required"], hour["actual"], hour["status"]) == (
        "16:00–18:00 (giờ VN)", "tạo đơn lúc 10:00 giờ VN", "không đạt")
    hour = _condition(pruns, "promotion_hour_not_met", "KM-MOCK-06", "Giờ hiệu lực trong ngày")
    assert hour["required"] == "15:00–16:00 (giờ VN)"  # "8:00"–"9:00" UTC


def test_one_reading_only():
    steps = _steps()
    text = json.dumps({k: steps[k] for k in (DATES, VN, COND, NOTE)}, ensure_ascii=False)
    assert "nếu giờ nguồn" not in text and "has_offset" not in text  # no second reading left
    reads = next(d for d in steps[COND]["params"]["derivations"] if d["as"] == "created_reads")
    assert reads["expr"].count("dt_text(") == 2  # [VN date-time, UTC time of day], once
    assert [d["as"] for d in steps[VN]["params"]["derivations"]] == ["vn_a"]
    assert "dt_in_zone(iso, run_zone)" in steps[VN]["params"]["derivations"][0]["expr"]


def _condition(pruns, case: str, code: str, condition: str) -> dict:
    rows = _records(pruns[case]["outputs"][TABLE]["rows_templated"])
    (row,) = [r for r in rows if r["code"] == code and r["condition"] == condition]
    return row


def test_non_numeric_bounds_and_line_quantities_are_not_checked(pruns):
    """Review 3 F3 / P3: num() reads text as 0 — a bound "1.000.000" or a missing line quantity
    must give "không đối chiếu", never "không yêu cầu" / a count of 0."""
    row = _condition(pruns, "promotion_unreadable_min_amount", "KM-MOCK-19", "Giá trị hoá đơn")
    assert (row["required"], row["status"]) == ("1.000.000 (không đọc được)", "không đối chiếu")
    row = _condition(pruns, "order_line_quantity_missing", "KM-MOCK-01", "Số lượng tối thiểu")
    assert (row["actual"], row["status"]) == ("MOCK-SKU-001: chưa có số lượng", "không đối chiếu")


def test_one_date_column_reads_each_value_by_its_own_offset(eruns, pruns):
    """Review 2 N1: an offset-less order time, a +07:00 invoice date, offset-less KM-MOCK-16
    dates and Z KM-MOCK-01 dates share ONE ISO-8601 column (s01m) — no value borrows an offset."""
    case = "mixed_offsets_in_one_date_column"
    # KM-MOCK-16 ends 09:30 UTC = 16:30 VN; a leaked +07:00 would end it 09:30 VN, before the order
    row = _date_row(pruns, case, "KM-MOCK-16")
    assert (row["required"], row["status"]) == ("từ 01/11/2026 00:00 đến 04/11/2026 16:30", "đạt")
    assert _date_row(pruns, case, "KM-MOCK-01")["status"] == "đạt"
    assert "ngày 04/11/2026 10:26," in _einvoice_text(eruns[case])  # +07:00 invoice date (SR-23.3)


def test_the_date_rows_mark_bare_dates():
    steps = _steps()
    rows = next(d for d in steps[DATES]["params"]["derivations"] if d["as"] == "date_rows")
    assert "'bare'" in rows["expr"] and "'^[0-9]{4}-[0-9]{2}-[0-9]{2}$'" in rows["expr"]


def test_a_spaced_offset_is_exact_and_leaks_nowhere(eruns, pruns):
    """Review 4 N1: invoice date '2026-11-04T10:26:00 +07:00' (blank before the offset)."""
    case = "spaced_offset_in_date_column"
    assert "ngày 04/11/2026 10:26," in _einvoice_text(eruns[case])
    assert _date_row(pruns, case, "KM-MOCK-16")["status"] == "đạt"


def test_bare_dates_are_calendar_days(pruns):
    """Review 4 N4: yyyy-MM-dd bounds read 'chỉ có ngày' and compare by VN calendar day; the
    UTC→VN conversion of the order time can move it to the next day (AD-S3-15)."""
    row = _date_row(pruns, "promotion_bare_dates_same_order_day", "KM-MOCK-22")
    assert (row["required"], row["status"]) == (
        "từ 01/11/2026 (chỉ có ngày) đến 04/11/2026 (chỉ có ngày)", "đạt")
    row = _date_row(pruns, "promotion_bare_date_order_next_vn_day", "KM-MOCK-22")
    assert (row["actual"], row["status"]) == ("tạo đơn 05/11/2026 03:00", "không đạt")


def test_a_listed_shop_without_its_own_window_is_met(pruns):
    row = _condition(pruns, "promotion_matched_shop_without_window", "KM-MOCK-21", "Shop áp dụng")
    assert (row["required"], row["status"]) == ("SHOP-MOCK-01", "đạt")
    # met even when the order time cannot be read: a window-less shop condition needs no time
    from services.runtime.specs.expr_engine import evaluate

    d = next(d for d in _steps()[COND]["params"]["derivations"] if d["as"] == "rows_shop")
    promo = {"i": 0, "code": "K", "found": 1, "p": {"shopConditions": [{"shopCode": "S1"}]}}
    col = {"promos": [promo], "order_shop": "S1", "shop_source": "", "created_reads": [],
           "date_a": {}, "day_only": {}}
    (row,) = evaluate(d["expr"], {"col": col, **col})
    assert row["status"] == "đạt"


def test_an_unreadable_order_time_says_so():
    """Review 4 N2: a createdDate that is present but unreadable is not 'chưa có'."""
    from services.runtime.specs.expr_engine import evaluate

    der = {d["as"]: d for d in _steps()[COND]["params"]["derivations"]}
    for raw, said in (("04/11/2026 10:00", "04/11/2026 10:00 (không đọc được)"), (None, "chưa có")):
        col = {"created_raw": raw, "created_reads": []}
        assert evaluate(der["created_text"]["expr"], {"col": col, **col}) == said


def _qty(items, lines) -> str:
    from services.runtime.specs.expr_engine import evaluate

    d = next(d for d in _steps()[COND]["params"]["derivations"] if d["as"] == "rows_qty")
    promo = {"i": 0, "code": "K", "found": 1, "skus": [i["itemCode"] for i in items],
             "p": {"itemInputs": items}}
    col = {"promos": [promo], "line_rows": lines}
    (row,) = evaluate(d["expr"], {"col": col, **col})
    return row["status"]


def test_every_matched_line_must_meet_its_quantity():
    lines = [{"itemCode": "A", "quantity": 1}, {"itemCode": "B", "quantity": 1}]
    assert _qty([{"itemCode": "A", "quantity": 1}], lines) == "đạt"
    assert _qty([{"itemCode": "A", "quantity": 1}, {"itemCode": "B", "quantity": 2}],
                lines) == "không đạt"
    assert _qty([{"itemCode": "A", "quantity": "x"}], lines) == "không đối chiếu"


def test_empty_amount_condition_and_text_total(pruns):
    rows = _records(pruns["promotion_empty_amount_condition"]["outputs"][TABLE]["rows_templated"])
    (row,) = [r for r in rows if r["code"] == "KM-MOCK-12" and r["condition"] == "Giá trị hoá đơn"]
    assert (row["required"], row["status"]) == ("không yêu cầu", "đạt")
    assert _amount(1000000, 0, total="không rõ") == "không đối chiếu"


def test_valid_and_unknown_promotions(pruns):
    rows = _records(pruns["all_match_sku_promotion_amount"]["outputs"][TABLE]["rows_templated"])
    assert {r["status"] for r in rows} == {"đạt", "không đối chiếu"}
    assert [r["condition"] for r in rows if r["status"] == "không đối chiếu"] == [
        "Trạng thái CTKM", "Kênh, loại đơn, thanh toán, trả góp", "Điều kiện đầu ra",
        "Người cập nhật CTKM"]
    assert "đạt các điều kiện đối chiếu được; chưa đối chiếu: Trạng thái CTKM" in _note(
        pruns["all_match_sku_promotion_amount"])
    rows = _records(pruns["mismatch_promotion_not_on_order"]["outputs"][TABLE]["rows_templated"])
    assert rows[0] == {"code": "KM-MOCK-99", "condition": "Cấu hình CTKM",
                       "required": "KM-MOCK-99", "actual": "không tìm thấy CTKM",
                       "status": "không tìm thấy"}


def test_every_reply_that_read_a_promotion_says_it_is_todays_configuration(pruns):
    assert DISCLAIMER in json.dumps(_steps()[NOTE], ensure_ascii=False)
    read = 0
    for case_id, case in _cases(PGOLDEN).items():
        d = case["expect"]["decisions"]
        run = pruns[case_id.removeprefix("p_")]
        actual = run["outputs"].get(PRO, {}).get("count", 0)
        key = CALL("ict-promotion-read", "getPromotionByCode")
        if key in d:
            assert actual == d[key], case_id
        if actual > 0:
            read += 1
            if key in d or NOTE_KEY in d:
                assert DISCLAIMER in d[NOTE_KEY], case_id
            assert DISCLAIMER in _note(run), case_id
    assert read >= len(NOT_MET) + 2


def test_the_result_tables_stay_within_the_chat_cap():
    for wf_id in (WF, PWF, EWF):
        wf = next(w for w in _pack()["workflows"] if w["id"] == wf_id)
        result = wf["definition"]["result_steps"]
        assert all(len(r["columns"]) <= CHAT_RESULT_MAX_COLUMNS for r in result)
    sr021 = next(w for w in _pack()["workflows"] if w["id"] == WF)["definition"]["result_steps"]
    assert "einvoice_text" not in sr021[0]["columns"]  # moved to SR-23.3 (#2085)
    assert TABLE not in {r if isinstance(r, str) else r["step"] for r in sr021}  # moved
    assert _steps()[TABLE]["params"]["columns"] == [
        {"as": c, "field": c} for c in ("code", "condition", "required", "actual", "status")]
