"""#2252 — the amount rule of INC-03.1 2.4.0 / INC-03.2 2.3.0 (specs ams-inc-03-1-aegis R-7 /
R-8 / R-23, ams-inc-03-2-aegis R-19; B chốt 2026-11-18; CI cases TADS-67126, TADS-67115,
TADS-67150). AMS checks INC-03 on the order code (from the ticket) + the amount:

1. A picture is usable when its amount is read. An order matches (state ok) when one of its
   pictures is within ``tolerance`` (5.000đ) of ``total_bill`` or of the amount of one
   transaction of the order — no transaction code is required, for every payment method; the
   code, when the picture shows one of the order, is still written (``matched_ref``,
   ``match_rule`` code). ``txn_missing`` is gone; an amount off ⇒ ``amount_mismatch``.
2. A ticket with several orders: a picture whose code is a transaction of exactly ONE order
   belongs to it (even out of the time window); the others by amount vs the order total + the
   existing [order time, +24h] window; a picture that fits ≥ 2 orders is dropped; an order with
   no picture ⇒ ``no_image`` ⇒ ``order_no_image`` ⇒ the requester is asked.
3. The image's order code: 23 digits or nothing — the shop's 8-digit web code is no code.
4. The ticket's order code is exactly 23 digits: a 20–25 digit run that is not 23 (s00b
   ``bad_code_pattern``, data) ⇒ no order is read, the ticket rule ``order_code_invalid`` ⇒
   WF-W1-04 asks the requester naming the run (keep_status), the run is not degraded.

Offline, no DB: the pack's OWN expressions run through ``specs.expr_engine`` step after step
(s00b, s02e → s04b → s04g → s04i, s06c / s06f), as the ``column_derive`` op runs them (s04g's two
time columns read at its declared ``column_formats``; s04h's per-picture sum of ``ok`` is the
``table_group_summary`` op's), and the goldens run on the shared fake engine. Both workflows
share the step frame, so every test runs on both.

Red when reverted: the unit tests on each rule (each names the clause it pins) and the two
golden tests, which expect exactly the new cases to fail.
"""
from __future__ import annotations

import copy
import datetime as dt
import json
from pathlib import Path

import pytest

from services.runtime.workforce_seed import pack_v2
from services.tests._golden_fake_engine import compile_workflows, load_pack_file, run_golden
from services.tests._w2_inc032_doubles import doubles as _doubles
from services.tests.test_ams_2158_inc03_unviewable_order_code import (
    W2,
    W2_OVERLAY,
    WORKFLOWS,
    _derive,
    _guard,
    _load,
    _route,
    _steps,
)
from services.tests.test_ams_2175_ewallet_txn_code import _wf_steps
from services.tests.test_s3_w2_pack import _fires

GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
PACK_FILE = "ams-w2-order-payment-investigation.json"
MONITOR = "m@mock.example"
#: the s04i clause that makes an order ok by its AMOUNT (total or one transaction)
OK_EXPR = ("'ok': (not_null(x['total_bill']) and abs(num(i['amount']) - num(x['total_bill']))"
           " <= col['tolerance']) or len([a for t in x['txns'] for a in t['amounts'] if "
           "not_null(a) and abs(num(a) - num(i['amount'])) <= col['tolerance']]) > 0}")
#: the same, back to "the picture's code must be a transaction of the order" (before #2252)
CODE_REQUIRED = OK_EXPR.replace(
    "'ok': (", "'ok': i['txn_ref'] != '' and len([t for t in x['txns'] if t['code'] == "
    "i['txn_ref']]) > 0 and ((", 1).replace("> 0}", "> 0)}")
#: the golden cases of #2252, per workflow: matched by amount only / the ticket code rule
AMOUNT_CASES = {
    "wf_ams_inc_03_1": {"paid_transfer_amount_matches_without_txn_code",
                        "ewallet_name_on_the_image_is_not_a_transaction_code",
                        "paid_ewallet_vi_momo_amount_matches",
                        "image_shop_web_order_code_8_digits_paid",
                        "two_orders_matched_by_code_then_by_amount"},
    "wf_ams_inc_03_2": {"paid_transfer_amount_matches_without_txn_code_voucher_used",
                        "ewallet_name_on_the_image_is_not_a_transaction_code",
                        "paid_ewallet_vi_momo_amount_matches_voucher_used"},
}
TICKET_CODE_CASES = {"wf_ams_inc_03_1": "ticket_order_code_22_digits_asks_requester",
                     "wf_ams_inc_03_2": "ticket_order_code_24_digits_asks_requester"}


def _order(code: str, total: int, created: str = "2026-11-04T09:00:00", pc: str = "",
           txns: tuple = ()) -> dict:
    """The ``s03b_order_list`` row of one found, paid order."""
    return {"orderCode": code, "found": 1, "not_found": 0, "error_text": "",
            "order_status": "x", "total_bill": total, "created_at": created,
            "payment_code": pc or f"PC-{code}", "order_is_payment": True,
            "order_txns": list(txns), "serials": [], "total_voucher": 0}


def _pic(file: str, amount: str, paid_at: str = "09:04 04/11/2026", ref: str | None = None,
         code: str | None = None) -> dict:
    """The ``s02d_image_fields`` answer of one picture (+ its file name)."""
    return {"file": file, "order_code": code, "amount": amount, "paid_at": paid_at,
            "transaction_ref": ref, "wallet": None}


def _parsed(step: dict, row: dict) -> dict:
    """The derive op's boundary: each column of the step's ``column_formats`` read at ITS
    declared format; the pack's format, not ours."""
    out = dict(row)
    for column, fmt in step["params"]["column_formats"].items():
        if out.get(column):
            out[column] = dt.datetime.strptime(out[column], fmt)
    return out


def _run(wf: str, orders: list[dict], pictures: list[dict], hists: list[dict],
         steps: dict | None = None) -> dict:
    """s02e → s04b → (s04g + s04h when the pair steps run) → s04i, the pack's own expressions;
    ``hists`` = the payment history of each order, in order; ``steps`` = a modified copy."""
    steps = steps or _steps(W2, wf)
    s02e = _derive(steps["s02e_image_rows"], {
        "read": [{"file": p["file"], "text": "x"} for p in pictures],
        "ex": [{"extraction": {"data": {k: v for k, v in p.items() if k != "file"}}}
               for p in pictures],
        "not_read": [], "ocr_unread": [], "fetch_failed": []})
    pay = [{"code": o["payment_code"], "orderCode": o["orderCode"], "monitor_email": MONITOR}
           for o in orders]
    s04b = _derive(steps["s04b_match_sides"], {
        "orders": orders, "hist": hists, "usable": s02e["usable"], "n_codes": len(orders),
        "pay_items": pay})
    windows = amb = None
    if s04b["run_match"] == 1:          # the s04c–s04h guard
        window = steps["s04g_pair_window"]
        windows = [_derive(window, _parsed(window, r)) for r in s04b["pairs_all"]]
        files = list(dict.fromkeys(w["file"] for w in windows))
        amb = [{"file": f, "n_orders_ok": sum(w["ok"] for w in windows if w["file"] == f)}
               for f in files]
    s04i = _derive(steps["s04i_order_facts"], {
        "orders": s04b["orders_full"], "usable": s02e["usable"],
        "unusable_count": s02e["unusable_count"], "fetch_failed_count": 0, "windows": windows,
        "amb_rows": amb, "multi": s04b["multi"], "tolerance": s04b["tolerance"],
        "monitor": MONITOR, "use_case": "x", "project": "TADS"})
    return {"s02e": s02e, "s04b": s04b, "s04i": s04i,
            "facts": {f["orderCode"]: f for f in s04i["facts"]}}


def _one(wf: str, picture: dict, history: dict, total: int = 700000,
         steps: dict | None = None) -> dict:
    return _run(wf, [_order("LC-1", total)], [picture], [history], steps)["facts"]["LC-1"]


def _with(wf: str, sid: str, name: str, old: str, new: str) -> dict:
    """A copy of the workflow's steps with ``old`` → ``new`` in one derivation (a revert)."""
    steps = copy.deepcopy(_steps(W2, wf))
    d = next(d for d in steps[sid]["params"]["derivations"] if d["as"] == name)
    assert old in d["expr"], (sid, name)
    d["expr"] = d["expr"].replace(old, new)
    return steps


# ── 1. one order: the amount decides, for every payment method ───────────────

#: the order (total 700000) paid in two parts, 300000 + 400000, on each history list
SPLIT = {
    "transfers": {"transfers": [
        {"transferNum": "TF-1", "referenceBanking": "RB-1", "amount": 300000,
         "realAmount": 300000},
        {"transferNum": "TF-2", "referenceBanking": "RB-2", "amount": 400000,
         "realAmount": 400000}]},
    "qr": {"qr": [{"txnCode": "Q-1", "referenceId": None, "realAmount": 300000,
                   "orgAmount": 300000},
                  {"txnCode": "Q-2", "referenceId": None, "realAmount": 400000,
                   "orgAmount": 400000}]},
    "eWallets": {"eWallets": [
        {"transactionVendor": "MoMo", "transactionId": "EW-1", "referenceId": None,
         "amount": 300000, "realAmount": 300000},
        {"transactionVendor": "MoMo", "transactionId": "EW-2", "referenceId": None,
         "amount": 400000, "realAmount": 400000}]},
    "eWalletsOnline": {"eWalletsOnline": [
        {"transactionVendor": "Zalopay", "transactionId": "EO-1", "referenceId": None,
         "amount": 300000, "realAmount": 300000},
        {"transactionVendor": "Zalopay", "transactionId": "EO-2", "referenceId": None,
         "amount": 400000, "realAmount": 400000}]},
    "payoo": {"payoo": {"referenceId": "P-1", "uniqueNo": "P-2", "orderAmount": 400000}},
}


@pytest.mark.parametrize("wf", WORKFLOWS)
@pytest.mark.parametrize("method", list(SPLIT))
@pytest.mark.parametrize(("amount", "state"), [
    ("700.000 đ", "ok"),           # the order's total
    ("400.000 đ", "ok"),           # one transaction of the order
    ("404.999 đ", "ok"), ("405.000 đ", "ok"),          # ≤ 5.000đ off, inclusive
    ("405.001 đ", "amount_mismatch"),                  # 5.001đ off every amount
    ("550.000 đ", "amount_mismatch"),
])
def test_an_order_matches_by_amount_without_any_transaction_code(wf, method, amount, state):
    fact = _one(wf, _pic("p.png", amount, ref="CODE-NOT-ON-RSA"), SPLIT[method])
    assert fact["state"] == state, (method, amount)
    if state == "ok":
        assert (fact["match_rule"], fact["matched_ref"], fact["mismatch_field"]) == (
            "amount", None, None)
    else:
        assert (fact["mismatch_field"], fact["match_rule"]) == ("số tiền", None)


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_code_is_still_written_but_never_required(wf):
    # the picture's code IS a transaction of the order: written, the rule says so
    by_code = _one(wf, _pic("p.png", "400.000 đ", ref="TF-2"), SPLIT["transfers"])
    assert (by_code["state"], by_code["match_rule"], by_code["matched_ref"]) == (
        "ok", "code", "TF-2")
    assert by_code["image_refs"] == "TF-2"
    assert by_code["txn_codes"] == "TF-1, RB-1, TF-2, RB-2"
    # the order's own code with a wrong amount is still a mismatch, the code still shown
    off = _one(wf, _pic("p.png", "410.000 đ", ref="TF-2"), SPLIT["transfers"])
    assert (off["state"], off["mismatch_field"], off["matched_ref"]) == (
        "amount_mismatch", "số tiền", "TF-2")
    # no code on the picture at all (the shop's screen of the order): usable, matched
    bare = _one(wf, _pic("p.png", "700.000 đ"), {})
    assert (bare["state"], bare["match_rule"], bare["image_refs"]) == ("ok", "amount", "")


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_amount_match_is_red_when_the_code_is_required_again(wf):
    steps = _with(wf, "s04i_order_facts", "checks", OK_EXPR, CODE_REQUIRED)
    reverted = _one(wf, _pic("p.png", "400.000 đ", ref="CODE-NOT-ON-RSA"), SPLIT["transfers"],
                    steps=steps)
    assert reverted["state"] == "amount_mismatch"   # the TADS-67126 false mismatch is back


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_a_null_total_is_never_read_as_zero(wf):
    """``num(None)`` is 0: a small picture must not match an order whose total is unknown."""
    fact = _one(wf, _pic("p.png", "3.000 đ"), {}, total=None)
    assert fact["state"] == "amount_mismatch"


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_a_picture_is_usable_when_its_amount_is_read(wf):
    got = _run(wf, [_order("LC-1", 700000)],
               [_pic("a.png", "700.000 đ"), _pic("b.png", "", ref="TF-1")], [{}])
    assert [i["file"] for i in got["s02e"]["usable"]] == ["a.png"]
    assert got["s02e"]["unusable_text"] == "b.png: không đọc được số tiền trên ảnh"


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_txn_missing_and_the_image_code_invalid_are_off_the_decision_path(wf):
    for path in (W2, W2_OVERLAY):
        steps = _wf_steps(path, wf)
        text = json.dumps({sid: steps[sid] for sid in (
            "s02e_image_rows", "s04i_order_facts", "s06a_detect", "s06e_order_lines")},
            ensure_ascii=False)
        assert "txn_missing" not in text and "code_invalid" not in text, path.name
        rules = {r["id"]: r for r in steps["s06a_detect"]["params"]["rules"]}
        assert rules["image_mismatch"]["conditions"] == [
            {"column": "state", "op": "==", "value": "amount_mismatch"}], path.name


# ── 2. several orders: by code first, then by amount + time ──────────────────

def _two(wf: str, pictures: list[dict], second_total: int = 198000,
         steps: dict | None = None) -> dict:
    """LC-A 700000 (created 04/11 09:00, transfer TF-A) and LC-B (created 01/11 12:05)."""
    orders = [_order("LC-A", 700000, "2026-11-04T09:00:00"),
              _order("LC-B", second_total, "2026-11-01T12:05:00")]
    hists = [{"transfers": [{"transferNum": "TF-A", "referenceBanking": None,
                             "amount": 700000, "realAmount": 700000}]},
             {"qr": [{"txnCode": "Q-B", "referenceId": None, "realAmount": second_total,
                      "orgAmount": second_total}]}]
    return _run(wf, orders, pictures, hists, steps)


LATE_BY_CODE = _pic("a.png", "700.000 đ", "09:04 06/11/2026", ref="TF-A")   # 48 h late
B_BY_AMOUNT = _pic("b.png", "198.000 đ", "12:06 01/11/2026", ref="NOT-ON-RSA")


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_a_picture_with_one_orders_code_belongs_to_it_even_out_of_the_window(wf):
    got = _two(wf, [LATE_BY_CODE, B_BY_AMOUNT])
    assert got["s04b"]["run_match"] == 1
    assert got["s04i"]["code_hits"] == [["LC-A"], []]
    assert got["s04i"]["pairs"] == [{"file": "a.png", "orderCode": "LC-A"},
                                    {"file": "b.png", "orderCode": "LC-B"}]
    a, b = got["facts"]["LC-A"], got["facts"]["LC-B"]
    assert (a["state"], a["match_rule"], a["image_files"]) == ("ok", "code", "a.png")
    assert (b["state"], b["match_rule"], b["image_files"]) == ("ok", "amount", "b.png")


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_code_pairing_is_red_when_removed(wf):
    old = ("[[x['orderCode'] for x in col['orders_tx'] if x['found'] == 1 and i['txn_ref'] "
           "!= '' and len([t for t in x['txns'] if t['code'] == i['txn_ref']]) > 0] for i in "
           "(col['usable'] or [])]")
    steps = _with(wf, "s04i_order_facts", "code_hits", old, "[[] for i in (col['usable'] or [])]")
    got = _two(wf, [LATE_BY_CODE, B_BY_AMOUNT], steps=steps)
    assert got["facts"]["LC-A"]["state"] == "no_image"   # the late picture finds no order


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_a_picture_fitting_two_orders_by_amount_is_dropped_and_each_order_asks(wf):
    both = _pic("c.png", "700.000 đ", "10:30 04/11/2026", ref="NOT-ON-RSA")
    orders = [_order("LC-A", 700000, "2026-11-04T09:00:00"),
              _order("LC-C", 700000, "2026-11-04T10:00:00")]
    got = _run(wf, orders, [both], [{}, {}])
    assert got["s04i"]["amb"] == ["c.png"] and got["s04i"]["pairs"] == []
    assert {c: f["state"] for c, f in got["facts"].items()} == {
        "LC-A": "no_image", "LC-C": "no_image"}
    # the same picture with LC-A's transaction code is LC-A's, the other order still asks
    coded = _run(wf, orders, [{**both, "transaction_ref": "TF-A"}],
                 [{"transfers": [{"transferNum": "TF-A", "amount": 700000}]}, {}])
    assert {c: f["state"] for c, f in coded["facts"].items()} == {
        "LC-A": "ok", "LC-C": "no_image"}


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_a_code_held_by_two_orders_pairs_neither(wf):
    pic = _pic("d.png", "700.000 đ", "09:04 06/11/2026", ref="TF-X")       # out of the window
    orders = [_order("LC-A", 700000, txns=({"code": "TF-X", "amounts": [700000]},)),
              _order("LC-C", 700000, txns=({"code": "TF-X", "amounts": [700000]},))]
    got = _run(wf, orders, [pic], [{}, {}])
    assert got["s04i"]["code_hits"] == [["LC-A", "LC-C"]] and got["s04i"]["pairs"] == []
    assert {f["state"] for f in got["facts"].values()} == {"no_image"}


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_an_order_without_a_picture_asks_the_requester(wf):
    got = _two(wf, [LATE_BY_CODE])
    assert got["facts"]["LC-B"]["state"] == "no_image"
    rules = _steps(W2, wf)["s06a_detect"]["params"]["rules"]
    fact = {"state": "no_image", "pay_flag": "yes", "voucher_state": "not_checked"}
    assert _fires(rules, fact) == ["order_no_image"]
    problem = next(d["expr"] for d in _steps(W2, wf)["s06b_ticket_facts"]["params"][
        "derivations"] if d["as"] == "n_problem")
    assert "'order_no_image'" in problem


# ── 3. the image's order code: 23 digits or none ─────────────────────────────

@pytest.mark.parametrize("wf", WORKFLOWS)
@pytest.mark.parametrize(("raw", "state"), [
    ("82492925", "none"),                          # the shop's web code (TADS-67150)
    ("9900100000000000000033", "none"), ("990010000000000000003310", "none"),
    ("99001000000000000000331", "valid"),
])
def test_the_image_order_code_is_23_digits_or_none(wf, raw, state):
    got = _run(wf, [_order("LC-1", 700000)], [_pic("p.png", "700.000 đ", code=raw)], [{}])
    (image,) = got["s02e"]["images"]
    assert image["code_state"] == state
    if state == "none":     # a picture with a short code is the order's like any other
        assert got["facts"]["LC-1"]["state"] == "ok"


# ── 4. the ticket's order code: exactly 23 digits ────────────────────────────

def _ticket_facts(wf: str, description: str, typed=None, steps: dict | None = None) -> dict:
    steps = steps or _steps(W2, wf)
    return _derive(steps["s00b_ticket_facts"], {
        "attachments": [{"id": "1", "filename": "a.png", "mime_type": "image/png",
                         "size": 2048}],
        "comments": [], "description": description, "monitor_email": MONITOR,
        "reporter": "nv.mau", "single": None, "typed": typed})


CODE23 = "99001000000000000000331"


@pytest.mark.parametrize("wf", WORKFLOWS)
@pytest.mark.parametrize(("run", "bad"), [
    ("9" * 20, True), ("9900100000000000000033", True), ("990010000000000000003310", True),
    ("9" * 25, True),
    (CODE23, False), ("9" * 19, False), ("9" * 26, False),   # out of the 20–25 data range
    ("82492925", False),
])
def test_a_ticket_digit_run_of_the_wrong_length_is_an_invalid_order_code(wf, run, bad):
    got = _ticket_facts(wf, f"Khách chuyển khoản đơn {run} nhưng đơn không đẩy về shop.")
    if bad:
        assert (got["bad_codes"], got["n_bad_codes"], got["bad_codes_text"]) == ([run], 1, run)
        assert (got["codes"], got["count"], got["go"]) == ([], 0, 0)   # no order is read
    else:
        assert got["n_bad_codes"] == 0
        assert got["codes"] == ([CODE23] if run == CODE23 else [])


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_a_wrong_code_holds_the_whole_ticket_and_typed_codes_skip_the_check(wf):
    text = f"Đơn {CODE23} và đơn 9900100000000000000033."
    got = _ticket_facts(wf, text)
    assert (got["codes"], got["bad_codes"]) == ([], ["9900100000000000000033"])
    typed = _ticket_facts(wf, text, typed=["LC-MOCK-0301"])
    assert (typed["codes"], typed["n_bad_codes"]) == (["LC-MOCK-0301"], 0)
    # red when the hold is removed: the valid code alone would be read
    steps = _with(wf, "s00b_ticket_facts", "codes", " or col['n_bad_codes'] > 0", "")
    assert _ticket_facts(wf, text, steps=steps)["codes"] == [CODE23]


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_pattern_is_data_beside_the_23_digit_one(wf):
    for path in (W2, W2_OVERLAY):
        sides = {d["as"]: d["expr"] for d in
                 _wf_steps(path, wf)["s00b_ticket_facts"]["params"]["derivations"]}
        assert sides["code_pattern"] == "'(?<![0-9])[0-9]{23}(?![0-9])'", path.name
        assert sides["bad_code_pattern"] == "'(?<![0-9])[0-9]{20,25}(?![0-9])'", path.name
        assert "col['bad_code_pattern']" in sides["bad_codes"], path.name


def _ticket_row(**kw) -> dict:
    """One ``s06b_ticket_facts`` row (every column a rule of either workflow reads)."""
    row = {"n_codes": 1, "text_too_long": 0, "codes_over": 0, "n_images": 1, "images_over": 0,
           "has_monitor": 1, "ready": 1, "n_lookup": 0, "n_fetch": 0, "n_problem": 0,
           "n_paid": 1, "n_not_paid": 0, "n_orders": 1, "n_bad_codes": 0, "n_no_voucher": 0,
           "n_used": 1, "n_unused": 0, "n_kinds": 1}
    row.update(kw)
    return row


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_ticket_rule_order_code_invalid_concludes_alone(wf):
    rules = _steps(W2, wf)["s06c_ticket_decision"]["params"]["rules"]
    idle = {"n_codes": 0, "ready": 0, "n_orders": 0, "n_paid": 0, "n_used": 0, "n_kinds": 0}
    assert _fires(rules, _ticket_row(**idle, n_bad_codes=1)) == ["order_code_invalid"]
    assert _fires(rules, _ticket_row(**idle)) == ["no_order_code"]
    assert _fires(rules, _ticket_row(**idle, n_bad_codes=1, text_too_long=1)) == [
        "text_too_long"]


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_order_code_invalid_asks_the_requester_through_w1_04_and_is_no_stop(wf):
    got = _route(wf, "order_code_invalid", has_monitor=1)
    assert got["ran"] == {"s06i_handoff": False, "s06j_handoff": True}
    assert got["degraded"] is False and got["text"]["stop_to_monitor"] == 0
    text = _derive(_steps(W2, wf)["s06f_ticket_text"], {
        "note_lines": None, "image_lines": None, "fields": None,
        "decision": "order_code_invalid", "decision_reason": "r", "reporter_name": "nv.mau",
        "reporter": "nv.mau", "unusable_text": "", "fetch_failed_text": "",
        "requester_lines": None, "asks": None, "codes_phrase": "ticket",
        "bad_codes_text": "9900100000000000000033", "has_monitor": 1})
    assert (text["reply_result"], text["reply_cause"], text["reply_action"]) == (
        "Chưa kiểm tra được thanh toán vì mã đơn hàng trên ticket không hợp lệ.",
        "Mã đơn hàng trên ticket (9900100000000000000033) không hợp lệ: mã đơn Long Châu gồm "
        "đúng 23 chữ số.",
        "Nhờ [~nv.mau] kiểm tra lại và ghi đúng mã đơn hàng (23 chữ số) vào ticket.")
    vars_ = {"s06c_ticket_decision": {"decisions": [{"check_id": "order_code_invalid"}]},
             "s06f_ticket_text": {"rows_derived": [text]}}
    hand = _steps(W2, wf)["s06j_handoff"]
    assert _guard(hand["guard"], vars_) is True
    assert hand["params"]["handoff_inputs"]["keep_status"] is True


# ── 5. one expression each, overlay = finished pack, versions ────────────────

CHANGED = ("s00b_ticket_facts", "s02e_image_rows", "s04b_match_sides", "s04f_pair_rows",
           "s04g_pair_window", "s04i_order_facts", "s06a_detect", "s06b_ticket_facts",
           "s06c_ticket_decision", "s06e_order_lines", "s06f_ticket_text", "s06j_handoff")


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_overlay_and_the_finished_pack_carry_the_same_change(wf):
    from services.runtime.specs.expr_engine import MAX_EXPRESSION_LENGTH

    overlay = _load(W2_OVERLAY)["workflows"][wf]["steps"]
    finished = _steps(W2, wf)
    for sid in CHANGED:
        for part in ("params", "inputs"):
            for key, value in (overlay[sid].get(part) or {}).items():
                assert finished[sid][part][key] == value, (wf, sid, part, key)
        for key in ("guard", "title"):
            if key in overlay[sid]:
                assert finished[sid][key] == overlay[sid][key], (wf, sid, key)
        for d in (finished[sid].get("params") or {}).get("derivations") or []:
            assert len(d["expr"]) < MAX_EXPRESSION_LENGTH, (wf, sid, d["as"])
    assert "matched" not in finished["s04i_order_facts"]["inputs"]["rows"][0]


def test_the_versions_and_the_changelog_follow_the_change():
    w2 = {w["id"]: w["version"] for w in _load(W2)["workflows"]}
    # #2259: 2.4.2 / 2.3.1 — s06i/s06j single_card + business_keys (spec ams-w1-02-single-card D-5);
    # 2.4.1 = #2253 intent (INC-20.1 merged) on ci, so INC-03.1 takes 2.4.2
    assert (w2["wf_ams_inc_03_1"], w2["wf_ams_inc_03_2"]) == ("2.4.2", "2.3.1")
    overlay = _load(W2_OVERLAY)
    assert (overlay["workflows"]["wf_ams_inc_03_1"]["version"],
            overlay["workflows"]["wf_ams_inc_03_2"]["version"]) == ("2.4.2", "2.3.1")
    assert overlay["pack"]["pack_version"] == _load(W2)["pack_version"] == "0.5.0"  # 0.4.1: #2253; 0.5.0: #2219
    for path in (W2, W2_OVERLAY):
        text = path.read_text(encoding="utf-8")
        assert "#2252 (specs ams-inc-03-1-aegis R-7 / R-8 / R-23" in text, path.name


# ── 6. the goldens ────────────────────────────────────────────────────────────

def _cases(wf: str) -> dict[str, dict]:
    rows = (GOLDEN / f"{wf}.jsonl").read_text(encoding="utf-8").splitlines()[1:]
    return {c["id"]: c for c in map(json.loads, rows)}


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_golden_has_the_2252_cases(wf):
    cases = _cases(wf)
    for cid in AMOUNT_CASES[wf]:
        decisions = cases[cid]["expect"]["decisions"]
        assert decisions["outputs.s06i_handoff.target_workflow"] == "wf_ams_w1_02", cid
    bad = cases[TICKET_CODE_CASES[wf]]["expect"]["decisions"]
    assert bad["outputs.s06c_ticket_decision.decisions.0.check_id"] == "order_code_invalid"
    assert bad["outputs.s06j_handoff.target_workflow"] == "wf_ams_w1_04"
    assert bad["calls.lc-rsa-order-read.getOrderHistory"] == 0
    assert bad["run.status"] == "succeeded"
    gone = {"ewallet_wrong_wallet_name_needs_requester",
            "ewallet_time_over_window_needs_requester", "image_partial_order_code_invalid",
            "paid_ewallet_matched_by_wallet_amount_and_time", "txn_mismatch_needs_requester"}
    assert not gone & set(cases)


def _failed(tmp_path, monkeypatch, wf: str, pack: dict) -> set[str]:
    tenant = pack_v2.workflow_scope(pack, wf)[0]
    code, scores, _ = run_golden(GOLDEN / f"{wf}.jsonl", tmp_path,
                                 compile_workflows(pack, tenant), tenant=tenant,
                                 **_doubles(monkeypatch, wf))
    failed = {c["id"] for c in scores["cases"] if not c["strict"]}
    assert (code == 0) == (not failed)
    return failed


def _derivation(pack: dict, wf: str, sid: str, name: str) -> dict:
    step = next(s for w in pack["workflows"] if w["id"] == wf
                for s in w["definition"]["steps"] if s["id"] == sid)
    return next(d for d in step["params"]["derivations"] if d["as"] == name)


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_golden_is_red_when_the_code_is_required_again(tmp_path, monkeypatch, wf):
    pack = load_pack_file(PACK_FILE)
    checks = _derivation(pack, wf, "s04i_order_facts", "checks")
    assert OK_EXPR in checks["expr"]
    checks["expr"] = checks["expr"].replace(OK_EXPR, CODE_REQUIRED)
    assert _failed(tmp_path, monkeypatch, wf, pack) == AMOUNT_CASES[wf]


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_golden_is_red_when_the_ticket_code_check_is_removed(tmp_path, monkeypatch, wf):
    pack = load_pack_file(PACK_FILE)
    _derivation(pack, wf, "s00b_ticket_facts", "bad_codes")["expr"] = "[]"
    assert _failed(tmp_path, monkeypatch, wf, pack) == {TICKET_CODE_CASES[wf]}
