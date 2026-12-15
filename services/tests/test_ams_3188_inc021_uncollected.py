"""#3188 (spec ams-inc-02-1-aegis, FADS-53869) — wf_ams_inc_02_1 1.6.2: a gateway line that has not
collected the money (``isPayment`` false / null) is never a payment error.

The shipped block ``ib_*`` chain runs for real on pandas frames (``column_derive`` → explode →
``reconcile`` → ``column_derive`` → ``aggregate``), then the shipped ``s07c_facts`` / ``s08a_detect`` /
``s08d_ticket_note`` expressions: the text must REACH the ticket note and the reply, not only a
middle variable. Offline, no DB. Red when the 1.6.2 change is reverted: each test names what it pins.
"""
from __future__ import annotations

import asyncio

import pandas as pd
import pytest

from services.runtime.operations import derive_column
from services.runtime.operations.aggregate import execute as aggregate
from services.runtime.operations.base import OpContext
from services.runtime.operations.reconcile import execute as reconcile
from services.runtime.specs.expr_engine import ExprEngine
from services.tests.test_ams_2321_inc021_monitor import _derive, _facts_row, _fires, _steps
from services.tests.test_ams_3183_inc021_order_link import _reply

STEPS = _steps()
CTX = OpContext(expr=ExprEngine())
SAID = "chưa ghi nhận thu tiền"


def _run(step_id: str, frame: pd.DataFrame) -> pd.DataFrame:
    return asyncio.run(derive_column.execute(STEPS[step_id]["params"], frame, CTX))


def _expand(rows: pd.Series) -> pd.DataFrame:
    """``table_unnest``: one row per list element, each key of the element a column."""
    return pd.DataFrame([item for lst in rows for item in lst])


def _chain(payments: list[dict], oms: list[dict], code: str = "O-1"):
    """The block, step by step, on one order. Returns (state rows, summary row)."""
    order = {"orderCode": code, "payments": payments, "omsPayments": oms}
    base = _run("ib_order_rows", pd.DataFrame([{"order": order}]))
    assert base.iloc[0]["oms_known"] == 1
    left, right = _expand(base["gw_rows"]), _expand(base["oms_rows"])
    merged = asyncio.run(reconcile({**{"key": ["orderCode", "paymentCode"], "compare_fields": ["total"],
                                       "tolerance": 0, "on_mismatch": "flag", "key_normalize": ["trim"]}},
                                   {"left": left, "right": right}, CTX))
    state = _run("ib_reconcile_state", merged)
    params = STEPS["ib_reconcile_summary"]["params"]
    summary = asyncio.run(aggregate(params, state, CTX))
    return state, summary


def _records(frame: pd.DataFrame) -> dict:
    return {"records": frame.astype(object).where(frame.notna(), None).to_dict("records")}


def _facts(payments, oms, **over):
    state, summary = _chain(payments, oms)
    order = {"orderCode": "O-1", "orderStatusName": "Confirmed", "payments": payments, "omsPayments": oms}
    row = _derive("s07c_facts", _facts_row(
        has_product=False, has_promo=False, sku_in=None, variant_code=None, has_order_code=True,
        order_code="O-1", order_code_seen="O-1", order_status="1", order_status_name="Confirmed",
        i_order=[order], recon_summary=_records(summary), recon_rows=_records(state), **over))
    return state, row


def _rule_ids(facts: dict) -> list[str]:
    fact = {"has_promo": False, "input_missing": facts["input_missing"], "promo_condition_ok": False,
            "promo_found": False, "promo_loaded_on_web": False, "state": facts["state"],
            "positive_payment_error": facts["positive_payment_error"],
            "payment_unverified": facts["payment_unverified"], "display_mismatch": False,
            "claim_read_failed": False}
    return _fires(STEPS["s08a_detect"]["params"]["rules"], fact)


def _pay(code="PAY-1", total=1764000, is_payment=False):
    line = {"paymentCode": code, "total": total}
    if is_payment != "absent":
        line["isPayment"] = is_payment
    return line


# ── T-W1: the FADS-53869 facts ───────────────────────────────────────────────────────────────

def test_t_w1_the_gateway_has_not_collected_so_it_is_unverified_not_a_payment_error():
    state, facts = _facts([_pay()], [{"paymentCode": "PAY-1", "total": 882000}])
    row = state.iloc[0]
    assert (row["_match"], row["pay_state"], row["uncollected_kind"]) == ("uncollected", "unpaid", "unpaid")
    assert (row["amount_mismatch_row"], row["uncollected_row"]) == (0, 1)
    assert facts["n_uncollected"] == 1 and facts["n_amount_mismatch"] == 0
    assert facts["amount_mismatch"] is False and facts["amount_checked_ok"] is False
    assert facts["payment_error_found"] is False and facts["positive_payment_error"] is False
    assert facts["payment_unverified"] is True
    assert _rule_ids(facts) == ["lookup_error"]  # not payment_error_logged (ICT2.1 «lỗi thanh toán»)


def test_t_w1_the_words_reach_the_ticket_note_and_the_reply():
    """P1-4 of the v5 review: the line is read in the note / the reply s08d writes, not only in s07c."""
    _, facts = _facts([_pay()], [{"paymentCode": "PAY-1", "total": 882000}])
    line = ("Mã thanh toán PAY-1: cổng thanh toán ghi 1.764.000đ nhưng chưa ghi nhận thu tiền "
            "(hệ thống đơn hàng ghi 882.000đ)")
    assert facts["uncollected_lines"] == [line] and line in facts["unverified_text"]
    assert SAID in facts["detail"] and SAID in facts["status_label"] + facts["detail"]
    got = _reply("lookup_error", payment_unverified=facts["payment_unverified"],
                 unverified_text=facts["unverified_text"], detail=facts["detail"],
                 status_label=facts["status_label"])
    for text in (got["ticket_note"], got["reply_cause"]):
        assert line in text, text
    assert "chưa đối chiếu được số tiền" in got["reply_result"]
    rule = next(r for r in STEPS["s08a_detect"]["params"]["rules"]
                if r["id"] == "lookup_error"
                and any(c["column"] == "payment_unverified" for c in r["conditions"]))
    assert "cổng thanh toán chưa ghi nhận thu tiền" in rule["reason"]


# ── a collected line that differs from the OMS is still a payment error ──────────────────────

def test_t_w2_a_collected_gateway_line_that_differs_from_the_oms_is_still_a_payment_error():
    state, facts = _facts([_pay(is_payment=True)], [{"paymentCode": "PAY-1", "total": 882000}])
    assert state.iloc[0]["_match"] == "mismatch" and state.iloc[0]["uncollected_row"] == 0
    assert facts["n_amount_mismatch"] == 1 and facts["n_uncollected"] == 0
    assert facts["positive_payment_error"] is True and facts["payment_unverified"] is False
    assert _rule_ids(facts) == ["payment_error_logged"]


def test_a_collected_mismatch_next_to_an_uncollected_one_is_a_payment_error_and_names_only_the_first():
    pays = [_pay("PAY-1", 1000, True), _pay("PAY-2", 2000, False)]
    state, facts = _facts(pays, [{"paymentCode": "PAY-1", "total": 900}, {"paymentCode": "PAY-2", "total": 100}])
    assert sorted(state["_match"]) == ["mismatch", "uncollected"]
    assert facts["positive_payment_error"] is True and _rule_ids(facts) == ["payment_error_logged"]
    assert len(facts["mismatch_lines"]) == 1 and "PAY-1" in facts["mismatch_lines"][0]
    assert len(facts["uncollected_lines"]) == 1 and "PAY-2" in facts["uncollected_lines"][0]


# ── T-W10: isPayment null / absent ⇒ unknown ⇒ uncollected (never a payment error) ────────────

@pytest.mark.parametrize("is_payment", [None, "absent"])
def test_t_w10_an_unknown_collection_state_is_unverified_with_its_own_words(is_payment):
    base = _run("ib_order_rows", pd.DataFrame([{"order": {
        "orderCode": "O-1", "payments": [_pay(is_payment=is_payment)],
        "omsPayments": [{"paymentCode": "PAY-1", "total": 882000}]}}]))
    assert base.iloc[0]["gw_rows"][0]["pay_state"] == "unknown"
    state, facts = _facts([_pay(is_payment=is_payment)], [{"paymentCode": "PAY-1", "total": 882000}])
    assert (state.iloc[0]["_match"], state.iloc[0]["uncollected_kind"]) == ("uncollected", "unknown")
    assert facts["positive_payment_error"] is False and facts["payment_unverified"] is True
    assert "chưa rõ đã thu tiền hay chưa" in facts["unverified_text"] and SAID not in facts["unverified_text"]
    assert _rule_ids(facts) == ["lookup_error"]


def test_pay_state_is_paid_unpaid_or_unknown_by_is_payment():
    order = {"orderCode": "O-1", "payments": [_pay("A", 1, True), _pay("B", 1, False), _pay("C", 1, None)],
             "omsPayments": [{"paymentCode": "A", "total": 1}]}
    got = _run("ib_order_rows", pd.DataFrame([{"order": order}])).iloc[0]["gw_rows"]
    assert [g["pay_state"] for g in got] == ["paid", "unpaid", "unknown"]  # no line is filtered out


# ── the 0805 shape: collected + not collected, both equal to the OMS, plus an OMS-only line ───

def test_an_uncollected_line_that_equals_the_oms_stays_a_match_and_the_oms_only_line_stays_missing_left():
    pays = [_pay("A", 500, True), _pay("B", 700, False)]
    oms = [{"paymentCode": "A", "total": 500}, {"paymentCode": "B", "total": 700},
           {"paymentCode": "C", "total": 9}]
    state, facts = _facts(pays, oms)
    assert dict(zip(state["paymentCode"], state["_match"])) == {"A": "match", "B": "match", "C": "missing_left"}
    assert facts["n_uncollected"] == 0 and facts["n_oms_only"] == 1 and facts["n_amount_mismatch"] == 0
    # the OMS-only row has no pay_state (NaN): it is not an uncollected line
    assert state.set_index("paymentCode").loc["C", "uncollected_row"] == 0


def test_an_uncollected_line_does_not_make_a_clean_order_unverified_when_it_matches():
    state, facts = _facts([_pay("A", 500, True), _pay("B", 700, False)],
                          [{"paymentCode": "A", "total": 500}, {"paymentCode": "B", "total": 700}])
    assert facts["amount_checked_ok"] is True and facts["payment_unverified"] is False
    assert _rule_ids(facts) == ["config_ok"]


def test_the_collected_mismatch_of_1_6_1_still_reads_the_same_words():
    """T-W3-like: a collected 2.590.000 vs 2.500.000 is a mismatch line, not an uncollected one."""
    _, facts = _facts([_pay(total=2590000, is_payment=True)], [{"paymentCode": "PAY-1", "total": 2500000}])
    assert facts["mismatch_lines"] == ["Mã thanh toán PAY-1: cổng thanh toán 2.590.000đ ≠ hệ thống đơn hàng "
                                       "2.500.000đ."]
    assert facts["uncollected_lines"] == []
