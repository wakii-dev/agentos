"""SR-02.1 1.3.0 — HĐĐT via the read-only ict-einvoice-read (R-15) and the deterministic promotion
condition table on ict-promotion-read (R-16) — spec ams-sr-02-1-aegis T-11, issue #2061.

Pinned (red when the property is broken):
  * the side-effecting rsa-v2 ``getEInvoiceByOrderCode`` is never called (no step, no golden
    call) and no tenant flag guards the e-invoice any more;
  * the official invoice is read first; the temporary one ONLY when the official read failed or
    has no number — decided on the read's own result (``failed``), never on the gateway's error
    text (#1916); both failing ⇒ "chưa đọc được HĐĐT", never "chưa cấp" stated as a fact;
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
WF, TENANT = "wf_ams_sr_02_1", "fptshop"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden" / f"{WF}.jsonl"
KEYS, INV, TMP = ("s01h_lookup_keys", "s01i_get_einvoice_by_trans_code",
                  "s01j_get_temp_einvoice_by_trans_code")
PRO, DATES, VN = ("s01k_get_promotion_by_code", "s01l_date_rows", "s01m_dates_vn")
COND, TABLE, FACTS = "s01n_promo_conditions", "s01o_promo_table", "s01q_check_facts"
REPLY = f"outputs.{FACTS}.rows_derived.0.reply"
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


def _steps() -> dict[str, dict]:
    wf = next(w for w in _pack()["workflows"] if w["id"] == WF)
    return {s["id"]: s for s in wf["definition"]["steps"]}


def _cases() -> dict[str, dict]:
    return {c["id"]: c for c in load_golden(GOLDEN).cases}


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


def _status(run: dict) -> dict[str, str]:
    return {s["step_id"]: s["status"] for s in run["steps"]}


def test_the_rsa_einvoice_read_and_its_flag_are_gone():
    text = json.dumps(compiled_definition(_pack(), WF))
    assert "getEInvoiceByOrderCode" not in text and "sr021_einvoice_check" not in text
    assert "sr021_einvoice_check" not in _pack()["deployment"]["tenant_params"][TENANT]
    for case in _cases().values():
        assert case["expect"]["decisions"][CALL("ict-order-read", "getEInvoiceByOrderCode")] == 0


def test_the_temporary_invoice_follows_the_official_reads_own_result_not_its_text():
    steps = _steps()
    assert steps[TMP]["guard"] == (f"s01b_get_order_check_snapshot.orderCode and ({INV}.failed "
                                   f"or not {INV}.items.0.numBill)")
    for sid in (INV, TMP):  # one order code, an upstream error is a resolvable item
        assert steps[sid]["for_each"]["on_item_error"] == "continue"
    # #1916: no step reads the gateway's error text
    assert not [s for s in steps.values() if "status:" in json.dumps(s) or "403" in json.dumps(s)]


@pytest.mark.parametrize(("case", "official", "temporary", "said"), [
    ("all_match_sku_promotion_amount", 1, 0,  # a Z invoice date ⇒ VN time
     "HĐĐT: đã phát hành: số 0000201, ký hiệu C26TMK, mẫu 1, loại 01GTKT, ngày 04/11/2026 10:26,"),
    # owner 2026-11-14 (AD-S3-15): an invoice date WITHOUT an offset is UTC ⇒ VN time
    ("einvoice_company_tax_number", 1, 0, "ngày 01/10/2026 09:31, tạo mới, "
                                          "cấp sau, trạng thái 1 / "
                                          "CQT 1 (mã của hệ thống HĐĐT), shop SHOP-MOCK-02, tổng "
                                          "2490000 đ, người mua là doanh nghiệp: MST MST-MOCK-0205, "
                                          "Công ty Mock 0205"),
    ("einvoice_temporary_only_no_promotion", 1, 1,  # +00:00 offset ⇒ 15:05 VN
     "HĐĐT: chỉ có bản tạm, chưa phát hành chính thức: ký hiệu C26TTM, mẫu 1, loại 01GTKT, "
     "ngày 05/11/2026 15:05"),
    ("cancelled_order_nothing_to_compare", 1, 1,
     "HĐĐT: chưa đọc được HĐĐT — có thể chưa có HĐ hoặc lỗi hệ thống HĐĐT (bản chính thức và "
     "bản tạm đều báo lỗi khi đọc: McpCallError: ict-einvoice-read.getEInvoiceByTransCode báo lỗi: "
     "call failed, status: 403"),
    # review P3: an official answer without a number, the temporary read fails
    ("einvoice_official_without_number_temp_error", 1, 1,
     "HĐĐT: chưa đọc được HĐĐT — có thể chưa có HĐ hoặc lỗi hệ thống HĐĐT (bản chính thức chưa "
     "có số hoá đơn, không đọc được bản tạm: McpCallError: "
     "ict-einvoice-read.getTempEInvoiceByTransCode"),
])
def test_each_einvoice_outcome(runs, case, official, temporary, said):
    run = runs[case]
    calls = [sum(1 for r in run["outputs"][sid]["report"] if r["status"] != "skipped")
             for sid in (INV, TMP)]
    assert calls == [official, temporary]
    reply = _records(run["outputs"][FACTS]["rows_derived"])[0]["reply"]
    assert said in reply
    if case != "einvoice_company_tax_number":
        assert "người mua là doanh nghiệp" not in reply  # a personal / unread invoice
    assert "chưa cấp" not in reply.replace("không kết luận HĐ chưa cấp", "")


def test_no_customer_field_reaches_any_output(runs):
    def keys(node):
        if isinstance(node, dict):
            for k, v in node.items():
                yield str(k)
                yield from keys(v)
        elif isinstance(node, list):
            for v in node:
                yield from keys(v)

    for case in ("einvoice_company_tax_number", "einvoice_temporary_only_no_promotion"):
        found = [k for k in keys(runs[case]["outputs"]) if k not in AMOUNT_KEYS
                 and any(p in k.casefold() for p in PII_KEYS)]
        assert found == [], (case, found)


def _lookup(expected: str | None, promotions: list[dict] | None) -> dict:
    from services.runtime.specs.expr_engine import evaluate

    col = {"order_code": "ICT-MOCK-1", "expected": expected, "promotions": promotions}
    for d in _steps()[KEYS]["params"]["derivations"]:
        col[d["as"]] = evaluate(d["expr"], {"col": col, **col})
    return col


def test_the_codes_to_read_are_distinct_bounded_and_counted():
    rows = [{"promotionCode": f"KM-{i}"} for i in range(7)]
    col = _lookup(" KM-3 ", rows + rows[:2])
    assert col["promo_codes"] == ["KM-3", "KM-0", "KM-1", "KM-2", "KM-4"]
    assert (col["promo_count"], col["promo_more"]) == (5, 2)  # the rest is said, not dropped
    assert _lookup(None, None)["promo_codes"] == []
    assert _steps()[PRO]["for_each"]["max_items"] == 5
    assert _steps()[PRO]["guard"] == f"{KEYS}.rows_derived.0.promo_count"


def test_no_code_means_no_promotion_call(runs):
    for case in ("einvoice_temporary_only_no_promotion", "mismatch_sku_not_on_order"):
        d = _cases()[case]["expect"]["decisions"]
        assert d[CALL("ict-promotion-read", "getPromotionByCode")] == 0
        assert _status(runs[case])[TABLE] == "skipped"
        assert "không có mã khuyến mãi để tra cấu hình" in _records(
            runs[case]["outputs"][FACTS]["rows_derived"])[0]["reply"]


@pytest.mark.parametrize("case", list(NOT_MET))
def test_each_promotion_case_fails_exactly_its_condition(runs, case):
    code, condition = NOT_MET[case]
    rows = _records(runs[case]["outputs"][TABLE]["rows_templated"])
    failed = [(r["code"], r["condition"]) for r in rows if r["status"] == "không đạt"]
    assert failed == [(code, condition)]
    assert _cases()[case]["expect"]["decisions"][f"outputs.{TABLE}.rows_templated.0"]
    # the order's own promotion still meets every condition that can be checked
    assert {r["status"] for r in rows if r["code"] == "KM-MOCK-01"} <= {"đạt", "không đối chiếu"}
    reply = _records(runs[case]["outputs"][FACTS]["rows_derived"])[0]["reply"]
    assert f"{code} " in reply and f"không đạt {condition}" in reply


@pytest.mark.parametrize("case", list(NOT_CHECKED))
def test_unchecked_conditions_are_shown_and_never_met(runs, case):
    code, conditions = NOT_CHECKED[case]
    rows = _records(runs[case]["outputs"][TABLE]["rows_templated"])
    got = {r["condition"]: r["status"] for r in rows if r["code"] == code}
    assert {c: got[c] for c in conditions} == dict.fromkeys(conditions, "không đối chiếu")
    reply = _records(runs[case]["outputs"][FACTS]["rows_derived"])[0]["reply"]
    assert all(c in reply.split("chưa đối chiếu: ", 1)[1] for c in conditions)


def test_a_promotion_read_error_names_the_servers_reason(runs):
    (row,) = [r for r in _records(runs["promotion_read_error"]["outputs"][TABLE]["rows_templated"])
              if r["code"] == "KM-MOCK-98"]
    assert (row["condition"], row["status"]) == ("Cấu hình CTKM", "không đối chiếu")
    assert row["actual"].startswith("chưa đọc được cấu hình CTKM: ")
    assert "Mock: not allowed to view promotions" in row["actual"]  # the server's own reason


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


def _date_row(runs, case: str, code: str) -> dict:
    rows = _records(runs[case]["outputs"][TABLE]["rows_templated"])
    (row,) = [r for r in rows if r["code"] == code and r["condition"] == "Ngày giờ hiệu lực"]
    return row


def test_api_times_without_an_offset_are_utc_shown_in_vn(runs):
    """Owner decision 2026-11-14 (AD-S3-15): "giờ ở api là timezone +0 cần quy về +7" — ONE
    reading: an offset-less API time is UTC, shown and compared in VN time."""
    # UTC midnight is 07:00 VN, not the whole VN day
    row = _date_row(runs, "promotion_offsetless_utc_midnight_end", "KM-MOCK-13")
    assert (row["required"], row["status"]) == (
        "từ 01/11/2026 07:00 đến 04/11/2026 07:00", "không đạt")
    # the order time likewise: 2026-11-04T10:00:00 = 17:00 VN, after the 12:00 +07:00 end
    row = _date_row(runs, "order_time_utc_vs_plus7_end", "KM-MOCK-18")
    assert (row["actual"], row["status"]) == ("tạo đơn 04/11/2026 17:00", "không đạt")
    # an explicit +07:00 / Z is exact
    row = _date_row(runs, "order_time_plus7_exact", "KM-MOCK-18")
    assert (row["actual"], row["status"]) == ("tạo đơn 04/11/2026 10:00", "đạt")
    row = _date_row(runs, "promotion_plus7_end_after_order", "KM-MOCK-15")
    assert (row["required"], row["status"]) == ("từ 01/11/2026 00:00 đến 04/11/2026 10:30", "đạt")
    # hours are a UTC window: 09:00–11:00 UTC shown 16:00–18:00 VN; the order is 03:00 UTC
    hour = _condition(runs, "promotion_hours_utc_window", "KM-MOCK-17", "Giờ hiệu lực trong ngày")
    assert (hour["required"], hour["actual"], hour["status"]) == (
        "16:00–18:00 (giờ VN)", "tạo đơn lúc 10:00 giờ VN", "không đạt")
    hour = _condition(runs, "promotion_hour_not_met", "KM-MOCK-06", "Giờ hiệu lực trong ngày")
    assert hour["required"] == "15:00–16:00 (giờ VN)"  # "8:00"–"9:00" UTC


def test_one_reading_only():
    steps = _steps()
    text = json.dumps({k: steps[k] for k in (DATES, VN, COND, FACTS)}, ensure_ascii=False)
    assert "nếu giờ nguồn" not in text and "has_offset" not in text  # no second reading left
    reads = next(d for d in steps[COND]["params"]["derivations"] if d["as"] == "created_reads")
    assert reads["expr"].count("dt_text(") == 2  # [VN date-time, UTC time of day], once
    assert [d["as"] for d in steps[VN]["params"]["derivations"]] == ["vn_a"]
    assert "dt_in_zone(iso, run_zone)" in steps[VN]["params"]["derivations"][0]["expr"]


def _condition(runs, case: str, code: str, condition: str) -> dict:
    rows = _records(runs[case]["outputs"][TABLE]["rows_templated"])
    (row,) = [r for r in rows if r["code"] == code and r["condition"] == condition]
    return row


def test_non_numeric_bounds_and_line_quantities_are_not_checked(runs):
    """Review 3 F3 / P3: num() reads text as 0 — a bound "1.000.000" or a missing line quantity
    must give "không đối chiếu", never "không yêu cầu" / a count of 0."""
    row = _condition(runs, "promotion_unreadable_min_amount", "KM-MOCK-19", "Giá trị hoá đơn")
    assert (row["required"], row["status"]) == ("1.000.000 (không đọc được)", "không đối chiếu")
    row = _condition(runs, "order_line_quantity_missing", "KM-MOCK-01", "Số lượng tối thiểu")
    assert (row["actual"], row["status"]) == ("MOCK-SKU-001: chưa có số lượng", "không đối chiếu")


def test_one_date_column_reads_each_value_by_its_own_offset(runs):
    """Review 2 N1: an offset-less order time, a +07:00 invoice date, offset-less KM-MOCK-16
    dates and Z KM-MOCK-01 dates share ONE ISO-8601 column (s01m) — no value borrows an offset."""
    case = "mixed_offsets_in_one_date_column"
    # KM-MOCK-16 ends 09:30 UTC = 16:30 VN; a leaked +07:00 would end it 09:30 VN, before the order
    row = _date_row(runs, case, "KM-MOCK-16")
    assert (row["required"], row["status"]) == ("từ 01/11/2026 00:00 đến 04/11/2026 16:30", "đạt")
    assert _date_row(runs, case, "KM-MOCK-01")["status"] == "đạt"
    reply = _records(runs[case]["outputs"][FACTS]["rows_derived"])[0]["reply"]
    assert "ngày 04/11/2026 10:26," in reply  # the +07:00 invoice date, exact


def test_the_date_rows_mark_bare_dates():
    steps = _steps()
    rows = next(d for d in steps[DATES]["params"]["derivations"] if d["as"] == "date_rows")
    assert "'bare'" in rows["expr"] and "'^[0-9]{4}-[0-9]{2}-[0-9]{2}$'" in rows["expr"]


def test_a_spaced_offset_is_exact_and_leaks_nowhere(runs):
    """Review 4 N1: invoice date '2026-11-04T10:26:00 +07:00' (blank before the offset)."""
    case = "spaced_offset_in_date_column"
    reply = _records(runs[case]["outputs"][FACTS]["rows_derived"])[0]["reply"]
    assert "ngày 04/11/2026 10:26," in reply
    assert _date_row(runs, case, "KM-MOCK-16")["status"] == "đạt"


def test_bare_dates_are_calendar_days(runs):
    """Review 4 N4: yyyy-MM-dd bounds read 'chỉ có ngày' and compare by VN calendar day; the
    UTC→VN conversion of the order time can move it to the next day (AD-S3-15)."""
    row = _date_row(runs, "promotion_bare_dates_same_order_day", "KM-MOCK-22")
    assert (row["required"], row["status"]) == (
        "từ 01/11/2026 (chỉ có ngày) đến 04/11/2026 (chỉ có ngày)", "đạt")
    row = _date_row(runs, "promotion_bare_date_order_next_vn_day", "KM-MOCK-22")
    assert (row["actual"], row["status"]) == ("tạo đơn 05/11/2026 03:00", "không đạt")


def test_a_listed_shop_without_its_own_window_is_met(runs):
    row = _condition(runs, "promotion_matched_shop_without_window", "KM-MOCK-21", "Shop áp dụng")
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


def test_empty_amount_condition_and_text_total(runs):
    rows = _records(runs["promotion_empty_amount_condition"]["outputs"][TABLE]["rows_templated"])
    (row,) = [r for r in rows if r["code"] == "KM-MOCK-12" and r["condition"] == "Giá trị hoá đơn"]
    assert (row["required"], row["status"]) == ("không yêu cầu", "đạt")
    assert _amount(1000000, 0, total="không rõ") == "không đối chiếu"


def test_valid_and_unknown_promotions(runs):
    rows = _records(runs["all_match_sku_promotion_amount"]["outputs"][TABLE]["rows_templated"])
    assert {r["status"] for r in rows} == {"đạt", "không đối chiếu"}
    assert [r["condition"] for r in rows if r["status"] == "không đối chiếu"] == [
        "Trạng thái CTKM", "Kênh, loại đơn, thanh toán, trả góp"]
    assert "đạt các điều kiện đối chiếu được; chưa đối chiếu: Trạng thái CTKM" in _records(
        runs["all_match_sku_promotion_amount"]["outputs"][FACTS]["rows_derived"])[0]["reply"]
    rows = _records(runs["mismatch_promotion_not_on_order"]["outputs"][TABLE]["rows_templated"])
    assert rows[0] == {"code": "KM-MOCK-99", "condition": "Cấu hình CTKM",
                       "required": "KM-MOCK-99", "actual": "không tìm thấy CTKM",
                       "status": "không tìm thấy"}


def test_every_reply_that_read_a_promotion_says_it_is_todays_configuration(runs):
    assert DISCLAIMER in json.dumps(_steps()[FACTS], ensure_ascii=False)
    read = 0
    for case_id, case in _cases().items():
        d = case["expect"]["decisions"]
        if d[CALL("ict-promotion-read", "getPromotionByCode")] > 0:
            read += 1
            assert DISCLAIMER in d[REPLY], case_id
            assert DISCLAIMER in _records(runs[case_id]["outputs"][FACTS]["rows_derived"])[0][
                "reply"], case_id
    assert read >= len(NOT_MET) + 2


def test_the_result_tables_stay_within_the_chat_cap():
    wf = next(w for w in _pack()["workflows"] if w["id"] == WF)
    result = wf["definition"]["result_steps"]
    assert all(len(r["columns"]) <= CHAT_RESULT_MAX_COLUMNS for r in result)
    table = next(r for r in result if r["step"] == TABLE)
    assert table["columns"] == ["code", "condition", "required", "actual", "status"]
    assert "einvoice_text" in result[0]["columns"]
