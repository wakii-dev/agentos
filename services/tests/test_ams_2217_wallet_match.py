"""#2217 — the wallet rule of INC-03.1 2.3.0 / INC-03.2 2.2.0 (specs ams-inc-03-1-aegis R-21 /
AD-18 / T-23, ams-inc-03-2-aegis R-17 / AD-12 / T-16; B approve 2026-11-17, phương án A; CI case
TADS-67115).

The Long Châu payment gateway does not keep the wallet's own transaction code a customer's
picture shows (MoMo ``4904635771``), so the code rule (#2175) can never match an order paid by a
wallet. A picture now also matches a WALLET transaction of its order (``getPaymentHistory``
``eWallets[]`` / ``eWalletsOnline[]``) when all three hold:

1. the wallet name read on the picture (OCR field ``wallet``) equals the transaction's
   ``transactionVendor`` — both lower-cased, without diacritics, spaces, ``-``, ``.``, ``_``;
2. the picture's amount is within ``tolerance`` of the transaction's ``amount`` / ``realAmount``;
3. ``|picture time − createdDate| ≤ wallet_minutes`` — DATA of ``s04b_match_sides`` beside
   ``tolerance`` / ``window_hours`` (default 15), compared at the declared column format.

The code rule is unchanged and still wins. A wallet match says so in the result line, the ticket
note and the evidence image ("khớp theo ví + số tiền + thời gian (không đối chiếu được mã giao
dịch ví)"); a wallet miss names its field (tên ví / thời gian / số tiền). No branch on a wallet's
name.

Offline, no DB: the pack's OWN expressions run through ``specs.expr_engine`` step after step
(s02e → s04b → s04g → s04i → s06e) — s04g's two time columns read at its declared
``column_formats``, as the ``column_derive`` op's boundary does — and the golden runs on the
shared fake engine. Both workflows share the step frame, so every test runs on both.

Red when reverted: the unit tests on the rule (``'ok': co`` without the wallet match, X as data,
the field named); the last test runs the golden on a pack whose ``wallet_lists`` is empty and
expects exactly the four new wallet cases to fail.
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
    _steps,
)
from services.tests.test_ams_2175_ewallet_txn_code import _wf_steps

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tools" / "mcp_mock" / "fixtures"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
PACK_FILE = "ams-w2-order-payment-investigation.json"

WALLET_LISTS = ("eWallets", "eWalletsOnline")
WALLET_TEXT = "khớp theo ví + số tiền + thời gian (không đối chiếu được mã giao dịch ví)"
#: the steps #2217 changes (overlay = finished pack)
CHANGED = ("s02d_image_fields", "s02e_image_rows", "s04b_match_sides", "s04f_pair_rows",
           "s04g_pair_window", "s04i_order_facts", "s06e_order_lines")
#: the golden cases of #2217, the same ids in both workflows: id → (order state, field named)
WALLET_CASES = {
    "paid_ewallet_matched_by_wallet_amount_and_time": ("ok", None),
    "ewallet_wrong_wallet_name_needs_requester": ("txn_missing", "tên ví"),
    "ewallet_time_over_window_needs_requester": ("txn_missing", "thời gian"),
    "ewallet_amount_over_tolerance_needs_requester": ("amount_mismatch", "số tiền"),
}
LC1 = "LC-1"
#: the wallet transaction's time; the picture's default time is 30 s later
CREATED = "2026-11-06T10:05:30"


def _wallet(**kw) -> dict:
    """One element of ``eWallets[]`` / ``eWalletsOnline[]`` as aegis answers it (aegis#305)."""
    return {"transactionVendor": "MoMo", "transactionId": "EW-1", "referenceId": "EWREF-1",
            "amount": 184000, "realAmount": 184000, "typeWalletId": 1, "createdDate": CREATED,
            **kw}


def _picture(**kw) -> dict:
    """The ``s02d_image_fields`` answer for one picture: the wallet's OWN code (not on RSA)."""
    return {"order_code": None, "amount": "184.000 đ", "paid_at": "10:06 06/11/2026",
            "transaction_ref": "MOMO-MOCK-1", "wallet": "MoMo", **kw}


def _order(**kw) -> dict:
    """The ``s03b_order_list`` row of one found, paid order with no own transaction code
    (the wallet's order detail has none, as TADS-67115)."""
    return {"orderCode": LC1, "found": 1, "not_found": 0, "error_text": "", "order_status": "x",
            "total_bill": 184000, "created_at": "2026-11-06T10:00:00", "payment_code": "PC-1",
            "order_is_payment": True, "order_txns": [], "serials": [], "total_voucher": 0, **kw}


def _parsed(step: dict, row: dict) -> dict:
    """The derive op's boundary: each column of the step's ``column_formats`` read at ITS
    declared format (``_derive_dates.prepare_date_columns``); the pack's format, not ours."""
    out = dict(row)
    for column, fmt in step["params"]["column_formats"].items():
        if out.get(column):
            out[column] = dt.datetime.strptime(out[column], fmt)
    return out


def _chain(wf: str, pictures: list[dict], history: dict, steps: dict | None = None) -> dict:
    """s02e → s04b → (s04g when its guard runs) → s04i on ONE ticket order, with the pack's
    own expressions; ``steps`` = a modified copy for a revert test."""
    steps = steps or _steps(W2, wf)
    s02e = _derive(steps["s02e_image_rows"], {
        "read": [{"file": f"p{k}.png", "text": "x"} for k in range(len(pictures))],
        "ex": [{"extraction": {"data": p}} for p in pictures],
        "not_read": [], "ocr_unread": [], "fetch_failed": []})
    s04b = _derive(steps["s04b_match_sides"], {
        "orders": [_order()], "hist": [history], "usable": s02e["usable"], "n_codes": 1,
        "pay_items": [{"code": "PC-1", "orderCode": LC1, "monitor_email": "m@mock.example"}]})
    vars_ = {"s00b_ticket_facts": {"rows_derived": [{"go": 1}]},
             "s04b_match_sides": {"rows_derived": [
                 {"run_match": s04b["run_match"], "run_wallet": s04b["run_wallet"]}]}}
    window = steps["s04g_pair_window"]
    windows = ([_derive(window, _parsed(window, r)) for r in s04b["pairs_all"]]
               if _guard(window["guard"], vars_) is True else None)
    s04i = _derive(steps["s04i_order_facts"], {
        "orders": s04b["orders_full"], "usable": s02e["usable"],
        "unusable_count": s02e["unusable_count"], "fetch_failed_count": 0, "matched": None,
        "windows": windows, "amb_rows": None, "multi": s04b["multi"],
        "tolerance": s04b["tolerance"], "monitor": "m@mock.example", "use_case": "x",
        "project": "TADS"})
    return {"s02e": s02e, "s04b": s04b, "windows": windows, "fact": s04i["facts"][0]}


def _fact(wf: str, picture: dict | None = None, *, lst: str = "eWalletsOnline",
          wallets: list[dict] | None = None, steps: dict | None = None) -> dict:
    history = {lst: [_wallet()] if wallets is None else wallets}
    return _chain(wf, [picture or _picture()], history, steps)["fact"]


# ── 1. the wallet rule: name + amount + time ──────────────────────────────────

@pytest.mark.parametrize("wf", WORKFLOWS)
@pytest.mark.parametrize("lst", WALLET_LISTS)
def test_a_picture_matches_the_wallet_transaction_by_name_amount_and_time(wf, lst):
    got = _chain(wf, [_picture()], {lst: [_wallet()]})
    fact = got["fact"]
    assert (fact["state"], fact["match_rule"], fact["mismatch_field"]) == ("ok", "wallet", None)
    assert (fact["matched_ref"], fact["matched_wallet"], fact["image_wallets"]) == (
        None, "MoMo", "MoMo")          # no RSA code matched: the line never names one
    assert fact["txn_codes"] == "EW-1, EWREF-1"
    assert got["s04b"]["run_wallet"] == 1
    wallet_rows = [r for r in got["windows"] if r["kind"] == "wallet"]
    assert wallet_rows and all(
        (r["wallet_ok"], r["ok"], r["minutes"]) == (1, 0, 0.5) for r in wallet_rows)
    # the order pair keeps its own flag, never the wallet one (s04h counts ``ok``)
    assert all(r["wallet_ok"] == 0 for r in got["windows"] if r["kind"] == "order")


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_a_wallet_without_any_code_still_matches_tads_67115(wf):
    """The gateway keeps no wallet code at all (aegis before #305): the code rule finds
    nothing, the wallet rule still concludes."""
    fact = _fact(wf, wallets=[_wallet(transactionId=None, referenceId=None)])
    assert (fact["state"], fact["match_rule"], fact["txn_codes"]) == ("ok", "wallet", None)


@pytest.mark.parametrize("wf", WORKFLOWS)
@pytest.mark.parametrize(("on_picture", "vendor"), [
    ("MoMo", "MoMo"), ("ZaloPay", "Zalopay"), ("Mo Mo", "MoMo"), ("MOMO", "momo"),
    ("Viettel-Pay", "ViettelPay"), ("Ví Việt", "VI VIET"), ("Shopee_Pay", "shopee.pay")])
def test_the_wallet_names_compare_lower_case_without_diacritics_and_spaces(
        wf, on_picture, vendor):
    fact = _fact(wf, _picture(wallet=on_picture), wallets=[_wallet(transactionVendor=vendor)])
    assert (fact["state"], fact["match_rule"]) == ("ok", "wallet"), (on_picture, vendor)


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_another_wallet_name_is_a_wallet_name_mismatch(wf):
    got = _chain(wf, [_picture(wallet="ZaloPay")], {"eWalletsOnline": [_wallet()]})
    fact = got["fact"]
    assert (fact["state"], fact["mismatch_field"], fact["match_rule"]) == (
        "txn_missing", "tên ví", None)
    assert (got["s04b"]["run_wallet"], got["windows"]) == (0, None)   # no pair to time


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_without_a_wallet_on_either_side_the_code_rule_alone_names_the_code(wf):
    # the picture names no wallet (the #2175 shape): the code is what is missing
    assert _fact(wf, _picture(wallet=None))["mismatch_field"] == "mã giao dịch"
    # the order was paid by transfer, not a wallet: the wallet rule does not apply
    transfer = {"transfers": [{"transferNum": "TF-1", "referenceBanking": "R-1",
                               "amount": 184000, "realAmount": 184000}]}
    fact = _chain(wf, [_picture()], transfer)["fact"]
    assert (fact["state"], fact["mismatch_field"]) == ("txn_missing", "mã giao dịch")


@pytest.mark.parametrize("wf", WORKFLOWS)
@pytest.mark.parametrize(("paid_at", "state"), [
    ("10:20 06/11/2026", "ok"),             # 14.5 min after
    ("10:20:30 06/11/2026", "ok"),          # exactly 15 min: within
    ("10:21 06/11/2026", "txn_missing"),    # 15.5 min after
    ("09:51 06/11/2026", "ok"),             # 14.5 min BEFORE (|Δ|)
    ("09:50 06/11/2026", "txn_missing"),    # 15.5 min before
])
def test_the_picture_time_is_within_x_minutes_of_the_wallet_transaction(wf, paid_at, state):
    fact = _fact(wf, _picture(paid_at=paid_at))
    assert fact["state"] == state, paid_at
    if state != "ok":
        assert fact["mismatch_field"] == "thời gian"


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_x_is_pack_data_an_author_changes_without_code(wf):
    late = _picture(paid_at="10:25 06/11/2026")          # 19.5 min after
    assert _fact(wf, late)["state"] == "txn_missing"
    steps = copy.deepcopy(_steps(W2, wf))
    x = next(d for d in steps["s04b_match_sides"]["params"]["derivations"]
             if d["as"] == "wallet_minutes")
    x["expr"] = "30"
    assert _fact(wf, late, steps=steps)["state"] == "ok"


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_amount_is_within_tolerance_of_amount_or_real_amount(wf):
    assert _fact(wf, _picture(amount="189.000 đ"))["state"] == "ok"          # 5.000 off
    off = _fact(wf, _picture(amount="189.001 đ"))                             # 5.001 off
    assert (off["state"], off["mismatch_field"]) == ("amount_mismatch", "số tiền")
    either = _fact(wf, wallets=[_wallet(amount=200000, realAmount=184000)])
    assert (either["state"], either["match_rule"]) == ("ok", "wallet")


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_code_rule_is_unchanged_and_wins(wf):
    """A picture with the wallet's RSA code matches by code even with another wallet name."""
    fact = _fact(wf, _picture(transaction_ref="EW-1", wallet="ZaloPay"))
    assert (fact["state"], fact["match_rule"], fact["matched_ref"]) == ("ok", "code", "EW-1")
    assert fact["matched_wallet"] is None


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_wallet_match_is_red_when_the_rule_is_removed(wf):
    steps = copy.deepcopy(_steps(W2, wf))
    checks = next(d for d in steps["s04i_order_facts"]["params"]["derivations"]
                  if d["as"] == "checks")
    assert "'ok': co or wo" in checks["expr"]
    checks["expr"] = checks["expr"].replace("'ok': co or wo", "'ok': co")
    assert _fact(wf, steps=steps)["state"] == "txn_missing"


# ── 2. OCR: the fifth field ───────────────────────────────────────────────────

@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_ocr_reads_the_wallet_name_and_a_wallet_picture_needs_no_code(wf):
    for path in (W2, W2_OVERLAY):
        fields = _wf_steps(path, wf)["s02d_image_fields"]["params"]["fields"]
        assert [f["name"] for f in fields] == [
            "order_code", "amount", "paid_at", "transaction_ref", "wallet"], path.name
    image = _chain(wf, [_picture(wallet="Mo Mo")], {})["s02e"]["images"][0]
    assert (image["wallet"], image["wallet_key"]) == ("Mo Mo", "momo")
    no_code = _chain(wf, [_picture(transaction_ref=None)], {"eWallets": [_wallet()]})
    assert no_code["s02e"]["usable_count"] == 1
    assert (no_code["fact"]["state"], no_code["fact"]["match_rule"]) == ("ok", "wallet")
    neither = _chain(wf, [_picture(transaction_ref=None, wallet=None)], {})["s02e"]
    assert neither["usable_count"] == 0 and "mã giao dịch" in neither["unusable_text"]


# ── 3. the line, the note, the evidence image ─────────────────────────────────

def _line(wf: str, **kw) -> dict:
    check = "paid" if wf == "wf_ams_inc_03_1" else "paid_voucher_used"
    row = {"orderCode": LC1, "check_id": check, "image_amounts": "184000",
           "image_refs": "MOMO-MOCK-1", "matched_ref": None, "is_payment": "true",
           "total_bill": 184000, "error_text": None, "mismatch_field": None,
           "voucher_text": None, "image_wallets": "MoMo", "matched_wallet": "MoMo"}
    return _derive(_steps(W2, wf)["s06e_order_lines"], {**row, **kw})


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_a_wallet_match_says_so_in_the_line_the_note_and_the_evidence_image(wf):
    wallet = _line(wf, match_rule="wallet")
    assert wallet["conclusion_text"].endswith(" — " + WALLET_TEXT)
    assert WALLET_TEXT in wallet["note_line"] and WALLET_TEXT in wallet["image_line"]
    assert "; ví trên ảnh MoMo; ví khớp trên RSA MoMo; isPayment true" in wallet["note_line"]
    code = _line(wf, match_rule="code", matched_ref="EW-1", image_wallets=None,
                 matched_wallet=None)
    assert WALLET_TEXT not in code["note_line"] and "ví khớp" not in code["note_line"]
    # the evidence image's «Kết luận» column and its source note read these columns
    evidence = _steps(W2, wf)["s06g_evidence"]
    assert {"as": "Kết luận", "from": "conclusion_text"} in evidence["params"]["column_map"]
    assert "image_note" in evidence["inputs"]["source_note"]


@pytest.mark.parametrize("wf", WORKFLOWS)
@pytest.mark.parametrize("field", ["tên ví", "thời gian", "số tiền", "mã giao dịch"])
def test_a_wallet_miss_asks_the_requester_naming_the_field(wf, field):
    line = _line(wf, check_id="image_mismatch", mismatch_field=field, matched_wallet=None)
    assert line["requester_field"] == field
    assert line["requester_line"] == (
        f"Đơn {LC1}: {field} trên ảnh không khớp với giao dịch của đơn trên hệ thống")


# ── 4. data, no per-wallet branch, overlay = finished pack, versions ──────────

@pytest.mark.parametrize("wf", WORKFLOWS)
def test_x_sits_beside_tolerance_as_data_in_the_overlay_and_the_finished_pack(wf):
    for path in (W2, W2_OVERLAY):
        steps = _wf_steps(path, wf)
        sides = {d["as"]: d["expr"] for d in steps["s04b_match_sides"]["params"]["derivations"]}
        assert (sides["tolerance"], sides["window_hours"], sides["wallet_minutes"]) == (
            "5000", "24", "15"), path.name
        assert sides["wallet_lists"] == "['eWallets', 'eWalletsOnline']"
        window = {d["as"]: d["expr"] for d in steps["s04g_pair_window"]["params"]["derivations"]}
        assert "num(col['wallet_minutes'])" in window["wallet_ok"]
        assert "15" not in window["wallet_ok"]   # never a literal beside the data
        assert "run_wallet == 1" in steps["s04f_pair_rows"]["guard"]
        assert steps["s04f_pair_rows"]["guard"] == steps["s04g_pair_window"]["guard"]


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_no_wallet_is_named_in_any_step(wf):
    text = json.dumps(_steps(W2, wf), ensure_ascii=False).lower()
    for name in ("momo", "zalo", "shopee", "vnpay", "viettel"):
        assert name not in text, name


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_overlay_and_the_finished_pack_carry_the_same_change(wf):
    overlay = _load(W2_OVERLAY)["workflows"][wf]["steps"]
    finished = _steps(W2, wf)
    for sid in CHANGED:
        for part in ("params", "inputs"):
            for key, value in (overlay[sid].get(part) or {}).items():
                assert finished[sid][part][key] == value, (wf, sid, part, key)
        for key in ("guard", "title"):
            if key in overlay[sid]:
                assert finished[sid][key] == overlay[sid][key], (wf, sid, key)


def test_the_versions_and_the_changelog_follow_the_change():
    w2 = {w["id"]: w["version"] for w in _load(W2)["workflows"]}
    assert (w2["wf_ams_inc_03_1"], w2["wf_ams_inc_03_2"]) == ("2.3.1", "2.2.1")  # 2.3.1/2.2.1: #2231
    overlay = _load(W2_OVERLAY)
    assert (overlay["workflows"]["wf_ams_inc_03_1"]["version"],
            overlay["workflows"]["wf_ams_inc_03_2"]["version"]) == ("2.3.1", "2.2.1")
    assert overlay["pack"]["pack_version"] == _load(W2)["pack_version"] == "0.4.0"
    for path in (W2, W2_OVERLAY):
        text = path.read_text(encoding="utf-8")
        assert "#2217 (spec ams-inc-03-1-aegis R-21 + ams-inc-03-2-aegis R-17" in text, path.name


# ── 5. the mock and the golden ────────────────────────────────────────────────

def test_the_mock_wallets_carry_the_name_amount_and_time_the_goldens_read():
    doc = json.loads((FIXTURES / "lc-payment-read.json").read_text(encoding="utf-8"))
    (tool,) = [t for t in doc["tools"] if t["name"] == "getPaymentHistory"]
    for lst in WALLET_LISTS:
        props = tool["output_schema"]["properties"][lst]["items"]["properties"]
        assert {"transactionVendor", "amount", "realAmount", "createdDate"} <= set(props), lst
    answers = tool["fixture_overrides"]
    (online,) = answers["PC-MOCK-0305"]["eWalletsOnline"]
    (plain,) = answers["PC-MOCK-0327"]["eWallets"]
    assert (online["transactionVendor"], online["amount"], online["createdDate"]) == (
        "MoMo", 184000, "2026-11-06T10:05:30")
    assert (plain["transactionVendor"], plain["amount"], plain["createdDate"]) == (
        "MoMo", 250000, "2026-11-06T11:03:00")


def _cases(wf: str) -> dict[str, dict]:
    rows = (GOLDEN / f"{wf}.jsonl").read_text(encoding="utf-8").splitlines()[1:]
    return {c["id"]: c for c in map(json.loads, rows)}


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_golden_has_the_four_wallet_cases(wf):
    cases = _cases(wf)
    for cid, (state, field) in WALLET_CASES.items():
        decisions = cases[cid]["expect"]["decisions"]
        assert decisions["outputs.s06a_detect.decisions.0.state"] == state, cid
        if field:
            assert decisions["outputs.s06a_detect.decisions.0.mismatch_field"] == field, cid
            assert decisions["outputs.s06j_handoff.target_workflow"] == "wf_ams_w1_04", cid
    paid = cases["paid_ewallet_matched_by_wallet_amount_and_time"]["expect"]["decisions"]
    assert paid["outputs.s06e_order_lines.rows_derived.0.conclusion_text"].endswith(WALLET_TEXT)
    assert paid["outputs.s04i_order_facts.rows_derived.0.facts.0.match_rule"] == "wallet"
    assert paid["outputs.s06i_handoff.target_workflow"] == "wf_ams_w1_02"


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_golden_is_red_when_the_wallet_rule_is_removed(tmp_path, monkeypatch, wf):
    pack = load_pack_file(PACK_FILE)
    step = next(s for w in pack["workflows"] if w["id"] == wf
                for s in w["definition"]["steps"] if s["id"] == "s04b_match_sides")
    lists = next(d for d in step["params"]["derivations"] if d["as"] == "wallet_lists")
    lists["expr"] = "[]"     # no wallet transaction is ever read ⇒ the rule is gone
    tenant = pack_v2.workflow_scope(pack, wf)[0]
    code, scores, _ = run_golden(GOLDEN / f"{wf}.jsonl", tmp_path,
                                 compile_workflows(pack, tenant), tenant=tenant,
                                 **_doubles(monkeypatch, wf))
    failed = {c["id"] for c in scores["cases"] if not c["strict"]}
    assert code == 1
    assert failed == set(WALLET_CASES)   # exactly the new cases; every other case unchanged
