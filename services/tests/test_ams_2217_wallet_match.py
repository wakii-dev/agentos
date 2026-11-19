"""#2217 → #2252 — the wallet rule of INC-03.1 2.3.0 / INC-03.2 2.2.0 (B approve 2026-11-17,
phương án A; specs ams-inc-03-1-aegis R-21, ams-inc-03-2-aegis R-17) is REMOVED by #2252 (B
chốt 2026-11-18: R-21 → R-23 / R-17 → R-19; CI cases TADS-67126 / TADS-67115).

Why: AMS checks INC-03 on the order code (from the ticket) + the amount. The wallet rule asked
for the wallet NAME on the picture to equal the gateway's ``transactionVendor`` and for the
picture's time to be within ``wallet_minutes`` of the wallet transaction — a real MoMo picture
of 184.000đ whose OCR read «Ví MoMo» (the gateway says «MoMo») was a false mismatch. Now an
order matches when a picture is within ``tolerance`` of its total or of one of its
transactions (``test_ams_2252_amount_rule.py``); the wallet name and the wallet time no longer
decide.

What #2217 added and still stands: the OCR's fifth field ``wallet`` (shown data: the ticket
note reads «ví trên ảnh …»), the mock wallet transactions, and no wallet named in any step.

Offline, no DB: the pack's OWN expressions run through ``specs.expr_engine`` step after step
(s02e → s04b → s04i), as the ``column_derive`` op runs them. Both workflows share the step
frame, so every test runs on both.

Red when reverted (the wallet rule back): the data test (s04b ``wallet_minutes`` /
``wallet_lists``, s04g ``wallet_ok``, s04i ``wallet_ok_pairs``), the name / time tests (another
wallet name or a late picture would again be a mismatch).
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.tests._w2_inc031_doubles import detail_screen, transfer_screen
from services.tests.test_ams_2158_inc03_unviewable_order_code import (
    W2,
    W2_OVERLAY,
    WORKFLOWS,
    _derive,
    _steps,
)
from services.tests.test_ams_2175_ewallet_txn_code import _wf_steps

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tools" / "mcp_mock" / "fixtures"
WALLET_LISTS = ("eWallets", "eWalletsOnline")
LC1 = "99001000000000000000335"     # 23 digits: #2266 pairs the detail image by its last 7
#: the derivations of the wallet rule #2252 removed, by step
GONE = {"s04b_match_sides": {"wallet_minutes", "wallet_lists", "pat_wallet_time",
                             "pat_wallet_time_min", "wallet_pairs", "run_wallet"},
        "s04g_pair_window": {"minutes", "wallet_ok"},
        "s04i_order_facts": {"wallet_ok_pairs", "matched_rows"},
        "s06e_order_lines": {"wallet_match_text"}}


def _wallet(**kw) -> dict:
    """One element of ``eWallets[]`` / ``eWalletsOnline[]`` as aegis answers it (aegis#305)."""
    return {"transactionVendor": "MoMo", "transactionId": "EW-1", "referenceId": "EWREF-1",
            "amount": 184000, "realAmount": 184000, "typeWalletId": 1,
            "createdDate": "2026-11-06T10:05:30", **kw}


def _picture(**kw) -> dict:
    """The ``s02d_image_fields`` answer for one TRANSFER picture: the wallet's OWN code (not on
    RSA); #2266: it prints the order's 23-digit code, so no confirmation is needed."""
    return {"order_code": LC1, "amount": "184.000 đ",
            "paid_at": "10:06 06/11/2026", "transaction_ref": "MOMO-MOCK-1", "wallet": "MoMo",
            **kw}


def _order() -> dict:
    """The ``s03b_order_list`` row of one found, paid order with no own transaction code."""
    return {"orderCode": LC1, "found": 1, "not_found": 0, "error_text": "", "order_status": "x",
            "total_bill": 184000, "created_at": "2026-11-06T10:00:00", "payment_code": "PC-1",
            "order_is_payment": True, "order_txns": [], "serials": [], "total_voucher": 0}


def _chain(wf: str, picture: dict, history: dict) -> dict:
    """s02e → s04b → s04i on ONE ticket order with the pack's own expressions (one order: the
    pair steps s04c–s04h do not run). #2266: the ticket also holds the order's detail image
    (its 7-digit suffix, the same amount as the picture), so only the transfer is under test.
    #2304 (R-30): the kind comes from the OCR text, so each picture carries its screen text.
    #2305 (document-image-read R-5): the kind is the read ``doc_type``."""
    steps = _steps(W2, wf)
    detail = {"order_number": LC1[-7:], "amount": picture.get("amount")}
    s02e = _derive(steps["s02e_image_rows"], {
        "read": [{"file": "p0.png", "text": transfer_screen(picture)},
                 {"file": "d0.png", "text": detail_screen(detail)}],
        "ex": [{"extraction": {"data": {"doc_type": "transfer", **picture}}},
               {"extraction": {"data": {"doc_type": "order_detail", **detail}}}],
        "not_read": [], "ocr_unread": [], "fetch_failed": []})
    s04b = _derive(steps["s04b_match_sides"], {
        "orders": [_order()], "hist": [history], "usable": s02e["usable"], "n_codes": 1,
        "pay_items": [{"code": "PC-1", "orderCode": LC1, "monitor_email": "m@mock.example"}]})
    s04i = _derive(steps["s04i_order_facts"], {
        "orders": s04b["orders_full"], "usable": s02e["usable"], "details": s02e["details"],
        "confirmed_codes": [], "unusable": s02e["unusable"],
        "unusable_count": s02e["unusable_count"], "fetch_failed_count": 0,
        "multi": s04b["multi"], "tolerance": s04b["tolerance"],
        "monitor": "m@mock.example", "use_case": "x", "project": "TADS"})
    return {"s02e": s02e, "s04b": s04b, "fact": s04i["facts"][0]}


# ── 1. the wallet rule's data is gone, in the overlay and the finished pack ───

@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_wallet_rule_data_is_gone(wf):
    for path in (W2, W2_OVERLAY):
        steps = _wf_steps(path, wf)
        for sid, names in GONE.items():
            have = {d["as"] for d in steps[sid]["params"]["derivations"]}
            assert not names & have, (path.name, sid, names & have)
        assert "run_wallet" not in steps["s04f_pair_rows"]["guard"], path.name
        assert steps["s04f_pair_rows"]["guard"] == steps["s04c_image_side"]["guard"], path.name
        text = json.dumps({sid: steps[sid] for sid in GONE}, ensure_ascii=False)
        assert "matched_wallet" not in text and "wallet_key" not in text, path.name


# ── 2. the wallet name and the wallet time no longer decide ───────────────────

@pytest.mark.parametrize("wf", WORKFLOWS)
@pytest.mark.parametrize("lst", WALLET_LISTS)
@pytest.mark.parametrize("picture", [
    {"wallet": "Ví MoMo"},                          # TADS-67126: the OCR's wording
    {"wallet": "ZaloPay"},                          # #2217: was 'tên ví'
    {"paid_at": "10:25 06/11/2026"},                # #2217: 19.5 min ⇒ was 'thời gian'
    {"wallet": None},                               # no wallet read at all
])
def test_a_wallet_picture_matches_by_amount_whatever_its_wallet_name_or_time(wf, lst, picture):
    fact = _chain(wf, _picture(**picture), {lst: [_wallet()]})["fact"]
    assert (fact["state"], fact["match_rule"], fact["mismatch_field"]) == ("ok", "amount", None)
    assert (fact["matched_ref"], fact["txn_codes"]) == (None, "EW-1, EWREF-1")


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_amount_alone_still_tells_a_mismatch(wf):
    fact = _chain(wf, _picture(amount="190.000 đ"), {"eWalletsOnline": [_wallet()]})["fact"]
    assert (fact["state"], fact["mismatch_field"]) == ("amount_mismatch", "số tiền")


# ── 3. what #2217 added and still stands ──────────────────────────────────────

@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_ocr_still_reads_the_wallet_name_as_shown_data(wf):
    for path in (W2, W2_OVERLAY):
        fields = _wf_steps(path, wf)["s02d_image_fields"]["params"]["fields"]
        # #2266 (R-26): + order_suffix; #2304 (R-30): image_kind gone; #2305 (document-image-read
        # R-5): read on the image — + doc_type (enum), order_suffix → order_number (code)
        assert [f["name"] for f in fields] == [
            "doc_type", "order_code", "order_number", "amount", "paid_at", "transaction_ref",
            "wallet"], path.name
    got = _chain(wf, _picture(wallet="Mo Mo", transaction_ref=None), {})
    (image,) = [i for i in got["s02e"]["images"] if i["file"] == "p0.png"]
    assert image["wallet"] == "Mo Mo" and "wallet_key" not in image
    assert got["s02e"]["usable_count"] == 1          # #2252: no code needed, the amount is read
    assert got["fact"]["image_wallets"] == "Mo Mo"
    check = "paid" if wf == "wf_ams_inc_03_1" else "paid_voucher_used"
    line = _derive(_steps(W2, wf)["s06e_order_lines"], {
        **got["fact"], "check_id": check, "voucher_text": None})
    assert ("; ví trên ảnh Mo Mo; số tiền trên ảnh chi tiết đơn 184000; isPayment true"
            in line["note_line"])
    assert "khớp theo ví" not in line["conclusion_text"]


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_no_wallet_is_named_in_any_step(wf):
    text = json.dumps(_steps(W2, wf), ensure_ascii=False).lower()
    for name in ("momo", "zalo", "shopee", "vnpay", "viettel"):
        assert name not in text, name


def test_the_mock_wallets_carry_the_name_amount_and_time():
    doc = json.loads((FIXTURES / "lc-payment-read.json").read_text(encoding="utf-8"))
    (tool,) = [t for t in doc["tools"] if t["name"] == "getPaymentHistory"]
    for lst in WALLET_LISTS:
        props = tool["output_schema"]["properties"][lst]["items"]["properties"]
        assert {"transactionVendor", "amount", "realAmount", "createdDate"} <= set(props), lst
    answers = tool["fixture_overrides"]
    (online,) = answers["PC-MOCK-0305"]["eWalletsOnline"]
    (plain,) = answers["PC-MOCK-0327"]["eWallets"]
    assert (online["transactionVendor"], online["amount"]) == ("MoMo", 184000)
    assert (plain["transactionVendor"], plain["amount"]) == ("MoMo", 250000)
