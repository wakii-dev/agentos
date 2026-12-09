"""#2175 — INC-03.1 2.2.1 / INC-03.2 2.1.1 (specs ams-inc-03-1-aegis R-7 / OQ-5 / T-15,
ams-inc-03-2-aegis R-14 / T-12; B 2026-11-17; CI case TADS-67115; the fields arrive with
aegis#305).

The transaction code of a wallet (``getPaymentHistory`` ``eWallets[]`` / ``eWalletsOnline[]``) is
the element's ``transactionId`` and ``referenceId``. ``transactionVendor`` is the wallet's NAME
(MoMo, Zalopay): before, every order paid by a wallet read "mã giao dịch" mismatch (the picture's
real code ≠ "MoMo") and a picture that printed "MoMo" as its code matched. An element without
either field has no code (nothing to match by code, never a silent code match). The other
sources (qr ``txnCode`` / ``referenceId``, transfers, payoo, the order's own ``transactionId``)
are unchanged. #2252 (B chốt 2026-11-18): the code no longer decides whether an order matches
(the amount does); these tests keep pinning which codes are read and shown (``txn_codes``,
``matched_ref``).

Offline, no DB: the pack's own ``s04i_order_facts`` expressions run through ``specs.expr_engine``
(as the ``column_derive`` op runs them), and the golden runs on the shared fake engine. Both
workflows share the step frame, so every test runs on both.

Red when reverted: each test below; the last one runs the golden on a pack whose wallet lists
read ``transactionVendor`` again and expects exactly the new wallet cases to fail.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.workforce_seed import pack_v2
from services.tests._golden_fake_engine import compile_workflows, load_pack_file, run_golden
from services.tests._w2_inc032_doubles import doubles as _doubles
from services.tests.test_ams_2158_inc03_unviewable_order_code import (
    LC1,
    W2,
    W2_OVERLAY,
    WORKFLOWS,
    _facts,
    _img,
    _load,
    _steps,
)

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "tools" / "mcp_mock" / "fixtures"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
PACK_FILE = "ams-w2-order-payment-investigation.json"

WALLET_LISTS = ("eWallets", "eWalletsOnline")
CODE_FIELDS = ("transactionId", "referenceId")
#: the wallet part of ``orders_tx`` after #2175 / before (the only text the revert test swaps)
NEW = ("['eWallets', ['transactionId', 'referenceId'], ['amount', 'realAmount']], "
       "['eWalletsOnline', ['transactionId', 'referenceId'], ['amount', 'realAmount']]")
OLD = ("['eWallets', ['transactionVendor'], ['amount', 'realAmount']], "
       "['eWalletsOnline', ['transactionVendor'], ['amount', 'realAmount']]")
#: the golden cases that pin the wallet codes, per workflow
WALLET_CASES = {
    "wf_ams_inc_03_1": {"paid_ewallet_online_code_is_the_wallet_transaction_id",
                        "ewallet_name_on_the_image_is_not_a_transaction_code"},
    "wf_ams_inc_03_2": {"paid_ewallet_code_is_the_wallet_reference_id",
                        "ewallet_name_on_the_image_is_not_a_transaction_code"},
}


def _wallet(**kw) -> dict:
    """One element of ``eWallets[]`` / ``eWalletsOnline[]`` as aegis answers it (MoMo, 100000)."""
    return {"transactionVendor": "MoMo", "amount": 100000, "realAmount": 100000,
            "typeWalletId": 1, "createdDate": "2026-11-06T10:05:30", **kw}


def _fact(wf: str, history: dict, ref: str, order_txns: list[dict] | None = None,
          **order) -> dict:
    """The order fact of one order whose payment history is ``history``, read against ONE image
    printing ``ref`` as its transaction code (amount 100000). ``order_txns`` = what the order
    read itself carries (none by default: the wallet's order detail has no ``transactionId``);
    ``order`` overrides other fields of the order (``total_bill`` 100000 by default). #2266: the
    image carries the order's own 23-digit code and the order has its detail image (``_facts``),
    so only the code read is under test."""
    order = {"orderCode": LC1, "h": history, "order_txns": order_txns or [], **order}
    return _facts(wf, [order], [_img(LC1, "valid", ref=ref)])[0]


# ── 1. the wallet's codes are transactionId / referenceId ─────────────────────
# #2252 (B chốt 2026-11-18): the code no longer DECIDES (the amount does); these tests keep
# pinning which codes are read (txn_codes) and which one the picture matched (matched_ref),
# what the result line and the evidence image show.

@pytest.mark.parametrize("wf", WORKFLOWS)
@pytest.mark.parametrize("lst", WALLET_LISTS)
@pytest.mark.parametrize("field", CODE_FIELDS)
def test_a_picture_with_the_wallets_transaction_id_or_reference_id_matches(wf, lst, field):
    history = {lst: [_wallet(transactionId="T-1", referenceId="R-1")]}
    ref = history[lst][0][field]
    fact = _fact(wf, history, ref)
    assert (fact["state"], fact["matched_ref"], fact["mismatch_field"]) == ("ok", ref, None)
    assert fact["txn_codes"] == "T-1, R-1"


@pytest.mark.parametrize("wf", WORKFLOWS)
@pytest.mark.parametrize("lst", WALLET_LISTS)
@pytest.mark.parametrize("name", ["MoMo", "Zalopay"])
def test_the_wallet_name_on_a_picture_is_not_a_transaction_code(wf, lst, name):
    history = {lst: [_wallet(transactionVendor=name, transactionId="T-1", referenceId="R-1")]}
    fact = _fact(wf, history, name)
    # #2252: the order matches by amount; the name is still never read as a matched code
    assert (fact["state"], fact["match_rule"], fact["matched_ref"]) == ("ok", "amount", None)
    assert fact["txn_codes"] == "T-1, R-1" and name not in fact["txn_codes"]


@pytest.mark.parametrize("wf", WORKFLOWS)
@pytest.mark.parametrize("lst", WALLET_LISTS)
def test_a_wallet_without_codes_has_none_and_never_matches_its_own_name(wf, lst):
    """aegis before #305 (no code fields): no code ⇒ nothing matched by code, never 'MoMo';
    #2252: the order still matches by amount (was ``txn_missing``)."""
    fact = _fact(wf, {lst: [_wallet()]}, "MoMo")
    assert (fact["state"], fact["txn_codes"], fact["matched_ref"]) == ("ok", None, None)
    # a null code is no code either: the other one still stands
    half = _fact(wf, {lst: [_wallet(transactionId=None, referenceId="R-1")]}, "R-1")
    assert (half["state"], half["txn_codes"], half["matched_ref"]) == ("ok", "R-1", "R-1")


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_a_numeric_wallet_code_is_read_as_its_digits(wf):
    """The upstream type is unverified (string or integer): the picture's text matches either."""
    history = {"eWalletsOnline": [_wallet(transactionId=4900000123, referenceId=None)]}
    fact = _fact(wf, history, "4900000123")
    assert (fact["state"], fact["txn_codes"], fact["matched_ref"]) == (
        "ok", "4900000123", "4900000123")


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_wallet_amount_still_has_to_match_the_picture(wf):
    """The code is found but no amount of the order (total 200000, wallet 200000) is within
    tolerance of the picture's 100000 ⇒ ``amount_mismatch``; the found code is still shown."""
    history = {"eWallets": [_wallet(transactionId="T-1", amount=200000, realAmount=200000)]}
    fact = _fact(wf, history, "T-1", total_bill=200000)
    assert (fact["state"], fact["mismatch_field"], fact["matched_ref"]) == (
        "amount_mismatch", "số tiền", "T-1")


# ── 2. every other source is unchanged, in the same order ─────────────────────

@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_other_sources_keep_their_codes_and_order(wf):
    history = {
        "qr": [{"txnCode": "Q-1", "referenceId": "Q-2", "realAmount": 100000,
                "orgAmount": 100000}],
        "eWallets": [_wallet(transactionId="T-1", referenceId="R-1")],
        "eWalletsOnline": [_wallet(transactionId="T-2", referenceId="R-2")],
        "transfers": [{"transferNum": "F-1", "referenceBanking": "F-2", "amount": 100000,
                       "realAmount": 100000}],
        "payoo": {"referenceId": "P-1", "uniqueNo": "P-2", "orderAmount": 100000}}
    own = [{"code": "O-1", "amounts": [100000]}]
    expected = "O-1, Q-1, Q-2, T-1, R-1, T-2, R-2, F-1, F-2, P-1, P-2"
    for ref in ("O-1", "Q-2", "F-1", "P-2"):
        fact = _fact(wf, history, ref, own)
        assert (fact["state"], fact["txn_codes"]) == ("ok", expected), ref


# ── 3. one expression, no per-wallet branch, overlay = finished pack ───────────

def _wf_steps(path: Path, wf: str) -> dict[str, dict]:
    """Finished pack: ``workflows`` is a list; the authoring overlay keys them by id."""
    if path == W2_OVERLAY:
        steps = _load(path)["workflows"][wf]["steps"]
        return steps if isinstance(steps, dict) else {s["id"]: s for s in steps}
    return _steps(path, wf)


def _orders_tx(path: Path, wf: str) -> str:
    step = _wf_steps(path, wf)["s04i_order_facts"]
    return next(d["expr"] for d in step["params"]["derivations"] if d["as"] == "orders_tx")


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_wallet_lists_read_the_code_fields_in_the_overlay_and_the_finished_pack(wf):
    for path in (W2, W2_OVERLAY):
        expr = _orders_tx(path, wf)
        assert NEW in expr and OLD not in expr, (path.name, wf)
        assert "transactionVendor" not in expr, (path.name, wf)
    # no step reads the wallet's name as a code; #2252 removed the #2217 wallet rule, the only
    # other reader of transactionVendor (s04b orders_full wallets[] — the wallet NAME)
    readers = {sid for sid, s in _steps(W2, wf).items()
               if "transactionVendor" in json.dumps(s, ensure_ascii=False)}
    assert readers == set(), readers


def test_the_versions_and_the_changelog_follow_the_change():
    versions = {w["id"]: w["version"] for w in _load(W2)["workflows"]}
    assert tuple(map(int, versions["wf_ams_inc_03_1"].split("."))) >= (2, 2, 1)  # #2190: 2.2.2
    assert tuple(map(int, versions["wf_ams_inc_03_2"].split("."))) >= (2, 1, 1)  # #2190: 2.1.2
    overlay = _load(W2_OVERLAY)["workflows"]
    assert (overlay["wf_ams_inc_03_1"]["version"], overlay["wf_ams_inc_03_2"]["version"]) == (
        versions["wf_ams_inc_03_1"], versions["wf_ams_inc_03_2"])
    for path in (W2, W2_OVERLAY):
        text = path.read_text(encoding="utf-8")
        assert "#2175 (spec ams-inc-03-1-aegis T-15 + ams-inc-03-2-aegis T-12" in text, path.name


# ── 4. the mock gives the wallet its codes; the order's own detail has none ────

def _doc(server: str) -> dict:
    return json.loads((FIXTURES / f"{server}.json").read_text(encoding="utf-8"))


def _tool(server: str, name: str) -> dict:
    (found,) = [t for t in _doc(server)["tools"] if t["name"] == name]
    return found


def test_the_payment_mock_declares_and_answers_the_wallet_codes():
    tool = _tool("lc-payment-read", "getPaymentHistory")
    props = tool["output_schema"]["properties"]
    for lst in WALLET_LISTS:
        item = props[lst]["items"]
        assert item["additionalProperties"] is False
        for field in ("transactionVendor", *CODE_FIELDS):
            assert "null" in item["properties"][field]["type"], (lst, field)
        assert item["properties"]["transactionId"]["type"] == item["properties"][
            "referenceId"]["type"]
    answers = tool["fixture_overrides"]
    (online,) = answers["PC-MOCK-0305"]["eWalletsOnline"]
    (plain,) = answers["PC-MOCK-0327"]["eWallets"]
    for item in (online, plain):
        assert item["transactionVendor"] == "MoMo"
        assert item["transactionId"] and item["referenceId"]
        assert "MoMo" not in (item["transactionId"], item["referenceId"])
    assert answers["PC-MOCK-0305"]["eWallets"] == answers["PC-MOCK-0327"]["eWalletsOnline"] == []


def test_the_wallet_orders_carry_the_vendor_name_but_no_transaction_id():
    """So the golden proves the new path: the code can only come from the payment history."""
    orders = _tool("lc-rsa-order-read", "getOrderHistory")["fixture_overrides"]
    for code, payment in (("LC-MOCK-0305", "PC-MOCK-0305"), ("LC-MOCK-0327", "PC-MOCK-0327")):
        pay = orders[code]["payment"]
        assert pay["paymentCode"] == payment and pay["isPayment"] is True
        (detail,) = [d for m in pay["methods"] for d in m["details"]]
        assert detail["transactionVendor"] == "MoMo" and "transactionId" not in detail


# ── 5. the golden pins it, and goes red when the change is reverted ────────────

@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_golden_has_the_wallet_cases(wf):
    rows = (GOLDEN / f"{wf}.jsonl").read_text(encoding="utf-8").splitlines()[1:]
    cases = {c["id"]: c for c in map(json.loads, rows)}
    assert WALLET_CASES[wf] <= set(cases)
    matched, named = (cases[i]["expect"]["decisions"] for i in sorted(
        WALLET_CASES[wf], key=lambda i: i.startswith("ewallet_name")))
    assert matched["outputs.s06a_detect.decisions.0.state"] == "ok"
    # #2252: the picture printing the wallet's NAME is paid by its amount; the name is still
    # no code — the case pins the codes read (txn_codes) so the revert below stays red
    assert named["outputs.s06a_detect.decisions.0.state"] == "ok"
    # #2823 R-11: the wallet's name does not match the transaction_ref pattern, so it is no
    # transaction code on the picture either (the wallet still shows as the wallet)
    assert named["outputs.s06a_detect.decisions.0.image_refs"] == {"$present": False}
    assert named["outputs.s04i_order_facts.rows_derived.0.facts.0.match_rule"] == "amount"
    assert "MoMo" not in named["outputs.s04i_order_facts.rows_derived.0.facts.0.txn_codes"]


@pytest.mark.parametrize("wf", WORKFLOWS)
def test_the_golden_is_red_when_the_wallet_codes_read_the_vendor_name_again(
        tmp_path, monkeypatch, wf):
    pack = load_pack_file(PACK_FILE)
    step = next(s for w in pack["workflows"] if w["id"] == wf
                for s in w["definition"]["steps"] if s["id"] == "s04i_order_facts")
    derivation = next(d for d in step["params"]["derivations"] if d["as"] == "orders_tx")
    assert NEW in derivation["expr"]
    derivation["expr"] = derivation["expr"].replace(NEW, OLD)
    tenant = pack_v2.workflow_scope(pack, wf)[0]
    code, scores, _ = run_golden(GOLDEN / f"{wf}.jsonl", tmp_path,
                                 compile_workflows(pack, tenant), tenant=tenant,
                                 **_doubles(monkeypatch, wf))
    failed = {c["id"] for c in scores["cases"] if not c["strict"]}
    assert code == 1
    # the matching picture finds no code (matched_ref), the codes read become the wallet's NAME
    # (txn_codes) — both pinned by the cases
    assert WALLET_CASES[wf] <= failed
