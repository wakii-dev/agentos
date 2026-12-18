"""#3183 (spec ams-inc-02-1-aegis AD-30…AD-33, FADS-53869) — wf_ams_inc_02_1 1.6.1.

* s00c tells an order link / a cart link from a product link: only a product link is a slug for s04b,
  an order link gives the order code, a ticket with only an order code is looked up.
* s07a reads ict-order-read 1.1.0; the block ``ams_order_oms_reconcile`` (``ib_*``) compares the gateway
  ``payments`` with the OMS ``omsPayments`` by ``paymentCode``, tolerance 0. Only ``mismatch`` is a payment
  error; a missing number / a code on one side only is «chưa đối chiếu» (never 0).
* s08a: the 13 rules EXCLUDE each other — exactly one fires on every fact combination, so ``check_id``
  is never «a; b» (``detect`` joins every firing id, s08e / s08f filter with ``in [...]``).

The expressions are the real ones through the real ``column_derive`` / ``conditions_mask`` (as
``test_ams_2321_inc021_monitor``); the end-to-end cases are in the golden (33 cases). Offline, no DB.
Red when reverted: each test names what it pins.
"""
from __future__ import annotations

import copy
import itertools
import json
import sys
from pathlib import Path

import pytest

from services.runtime.workforce_seed import load_pack
from services.tests.test_ams_2321_inc021_monitor import (
    PACK_ID, WF, _derive, _facts_row, _fires, _steps)

PACKS = Path(__file__).resolve().parents[1] / "runtime" / "workforce_seed" / "packs"
BLOCK = json.loads((PACKS / "authoring/blocks/ams_order_oms_reconcile.json").read_text("utf-8"))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
ORDER_CODE = "3029858831796973276429"  # the 22-digit code of FADS-53869
STATES = ("ticket_unreadable", "need_media", "need_input", "no_monitor", "lookup_error", "checked")
RULE_IDS = {"ticket_unreadable", "need_media", "need_input", "no_monitor", "lookup_error",
            "payment_error_logged", "input_unresolved", "promo_not_found",
            "promo_not_loaded_on_web", "promo_condition_mismatch", "config_ok", "web_display_mismatch"}


def _rules() -> list[dict]:
    return _steps()["s08a_detect"]["params"]["rules"]


def _grid():
    for state, pe, im, pu, hp, pf, pl, pc, dm, cr in itertools.product(
            STATES, *[(False, True)] * 9):
        yield {"state": state, "positive_payment_error": pe, "input_missing": im,
               "payment_unverified": pu, "has_promo": hp, "promo_found": pf,
               "promo_loaded_on_web": pl, "promo_condition_ok": pc,
               "display_mismatch": dm, "claim_read_failed": cr}  # #3204: the two display facts


# ── s08a: the rules exclude each other (P1-A) ────────────────────────────────────────────────

def _counts(rules: list[dict], facts: list[dict]) -> list[list[str]]:
    """The ids that fire on each fact row — the whole grid in one frame (``conditions_mask``)."""
    import pandas as pd

    from services.runtime.operations._conditions_vectorised import conditions_mask

    frame = pd.DataFrame(facts)
    masks = [(r["id"], conditions_mask(frame, r["conditions"], r.get("match") or "all")) for r in rules]
    return [[rid for rid, m in masks if bool(m.iloc[i])] for i in range(len(frame))]


def test_exactly_one_rule_fires_on_every_fact_combination():
    """3072 combinations (impossible ones too; 768 before #3204): ``detect`` joins every firing id with «; », and
    s08e / s08f filter ``check_id in [...]`` — a second firing rule silences the hand-off."""
    rules, grid = _rules(), list(_grid())
    assert len(rules) == 17 and len(grid) == 3072  # #3204: 13 → 17 rules, ×4 grid
    fired = _counts(rules, grid)
    assert all(len(f) == 1 for f in fired), next((g, f) for g, f in zip(grid, fired) if len(f) != 1)
    assert not any(";" in f[0] for f in fired)
    assert {f[0] for f in fired} == RULE_IDS


def test_every_condition_of_every_rule_is_needed_for_the_exclusion():
    """Mutation: drop each condition of each rule — the grid must notice."""
    rules, grid, dropped = _rules(), list(_grid()), 0
    for i, rule in enumerate(rules):
        for j in range(len(rule["conditions"])):
            mutant = copy.deepcopy(rules)
            del mutant[i]["conditions"][j]
            dropped += 1
            if not mutant[i]["conditions"]:  # a rule with no condition cannot be built: fails closed
                continue
            assert any(len(f) != 1 for f in _counts(mutant, grid)), (rule["id"], j)
    assert dropped == sum(len(r["conditions"]) for r in rules) >= 40


def test_the_rule_table_reads_the_new_facts_not_the_old_one():
    facts = _steps()["s08a_detect"]["inputs"]["facts"][0]
    assert {"positive_payment_error", "payment_unverified"} <= set(facts)
    assert "payment_error_found" not in facts
    assert "payment_error_found" not in json.dumps(_rules())


# ── s00c: which link is a product (T-1…T-5, T-5b, T-18) ──────────────────────────────────────

def _s00c(**over) -> dict:
    row = {"description": "", "has_media": True, "log_code": "", "monitor": "m@mock.example",
           "promo": "", "ref": "", "summary": "", "ticket_read": True,
           "comments": None, "excluded_indexes": None}   # #3350: the gate now takes the ticket's comments
    row.update(over)
    return _derive("s00c_inputs_extract", row)


ORDER_LINK = f"https://fptshop.com.vn/don-hang/thanh-toan/{ORDER_CODE}"
PRODUCT_LINK = "https://fptshop.com.vn/may-tinh-xach-tay/macbook-pro"


def test_t1_an_order_link_alone_is_an_order_code_not_a_product():
    got = _s00c(description=f"Khách lỗi thanh toán {ORDER_LINK}")
    assert (got["link_kind"], got["ref_text"], got["has_product"]) == ("order", "", False)
    assert got["slug"] is None and got["need_lookup"] is False
    assert got["order_or_payment_code"] == ORDER_CODE and got["has_order_code"] is True
    assert got["has_any_input"] is True and got["lookup_items"][0]["slug"] is None


def test_t2_the_product_link_wins_even_when_the_order_link_comes_first():
    got = _s00c(description=f"{ORDER_LINK} rồi {PRODUCT_LINK}")
    assert (got["link_kind"], got["ref_text"], got["has_product"]) == ("product", PRODUCT_LINK, True)
    assert got["slug"] == "may-tinh-xach-tay/macbook-pro" and got["order_or_payment_code"] == ORDER_CODE


def test_t3_a_typed_order_link_is_not_a_product_ref():
    got = _s00c(ref=ORDER_LINK)
    assert (got["link_kind"], got["ref_text"], got["has_product"]) == ("order", "", False)
    assert got["order_or_payment_code"] == ORDER_CODE


def test_t4_the_sku_input_that_holds_an_order_code_is_an_order_code():
    """W1 hands the ticket's code over in ``sku`` (ref = product_ref || sku)."""
    got = _s00c(ref=ORDER_CODE)
    assert (got["ref_text"], got["has_product"], got["order_or_payment_code"]) == ("", False, ORDER_CODE)
    assert got["has_order_code"] is True and got["need_lookup"] is False


def test_t5_a_cart_link_is_not_a_product_and_gives_no_input():
    got = _s00c(description="Không thanh toán được https://fptshop.com.vn/gio-hang")
    assert (got["link_kind"], got["ref_text"], got["has_product"]) == ("non_product", "", False)
    assert got["has_any_input"] is False and got["lookup"] is False and got["lookup_items"] == []


def test_the_typed_order_code_still_beats_the_code_read_from_the_ref_or_text():
    got = _s00c(log_code="ICT-MOCK-0806", ref=ORDER_CODE, description=ORDER_LINK)
    assert got["order_or_payment_code"] == "ICT-MOCK-0806"


@pytest.mark.parametrize(("over", "want"), [
    ({"ref": "00905860", "promo": "KM-MOCK-01"},
     {"ref_text": "00905860", "has_product": True, "sku": "00905860", "link_kind": ""}),
    ({"ref": "iPhone 15", "promo": "KM-MOCK-01"},
     {"ref_text": "iPhone 15", "has_product": True, "sku": "", "link_kind": ""}),
    ({"ref": "https://fptshop.com.vn/mb/macbook?sku=00905860"},
     {"ref_text": "https://fptshop.com.vn/mb/macbook?sku=00905860", "has_product": True,
      "sku": "00905860", "link_kind": "product"}),
    ({"description": f"xem [{PRODUCT_LINK}|{PRODUCT_LINK}|smart-link] lỗi"},
     {"ref_text": PRODUCT_LINK, "has_product": True, "link_kind": "product"}),
    ({"ref": "https://example.com/sp/1"},
     {"ref_text": "https://example.com/sp/1", "has_product": True, "link_kind": ""}),
    ({"description": "SKU: 00905860 lỗi"}, {"ref_text": "00905860", "has_product": True}),
    ({"description": "mã 00905860 lỗi"}, {"ref_text": "00905860", "has_product": True}),
])
def test_t5b_what_was_a_product_ref_before_stays_one(over, want):
    got = _s00c(**over)
    assert {k: got[k] for k in want} == want


def test_t18_a_ticket_with_only_a_transaction_code_stays_need_input():
    """TXN-only is not a case of this MR (no specification yet): ``has_any_input`` ignores it."""
    got = _s00c(description="mã giao dịch TXN-MOCK-0202")
    assert got["has_txn_code"] is True and got["has_any_input"] is False and got["lookup"] is False


def test_a_ticket_with_only_an_order_code_is_now_looked_up():
    got = _s00c(description="đơn ICT-MOCK-0801")
    assert got["has_order_code"] and got["has_any_input"] and got["lookup"]
    assert got["lookup_items"][0]["order_code"] == "ICT-MOCK-0801"


# ── s07c: what the order says (T-6…T-8, T-12, T-13) ──────────────────────────────────────────

def _recon(*, checked=1, mismatch=0, unknown=0, oms_only=0, gateway_only=0):
    return {"records": [{"orderCode": "O-1", "n_checked_row": checked, "n_amount_mismatch_row": mismatch,
                         "n_amount_unknown_row": unknown, "n_oms_only_row": oms_only,
                         "n_gateway_only_row": gateway_only}]}


def _line(match="mismatch", code="PAY-1", left="1.764.000", right="882.000"):
    return {"records": [{"orderCode": "O-1", "paymentCode": code, "_match": match,
                         "total_left_text": left, "total_right_text": right}]}


def _order_row(order=None, summary=None, lines=None, **over) -> dict:
    order = order if order is not None else {
        "orderCode": "O-1", "orderStatusName": "Confirmed",
        "payments": [{"paymentCode": "PAY-1", "total": 1764000}],
        "omsPayments": [{"paymentCode": "PAY-1", "total": 882000}]}
    row = {"has_product": False, "has_promo": False, "sku_in": None, "variant_code": None,
           "has_order_code": True, "order_code": "O-1", "order_code_seen": "O-1", "order_status": "1",
           "order_status_name": "Confirmed", "i_order": [order], "recon_summary": summary,
           "recon_rows": lines, **over}
    return _derive("s07c_facts", _facts_row(**row))


def _facts_of(got: dict) -> dict:
    keys = ("state", "positive_payment_error", "input_missing", "payment_unverified", "has_promo",
            "promo_found", "promo_loaded_on_web", "promo_condition_ok", "display_mismatch",
            "claim_read_failed")
    return {k: got[k] for k in keys}


def test_t6_a_payment_amount_that_differs_by_payment_code_is_a_payment_error():
    got = _order_row(summary=_recon(mismatch=1), lines=_line())
    assert got["payment_error_found"] is True and got["positive_payment_error"] is True
    assert got["payment_unverified"] is False and got["status_label"] == "Có lỗi thanh toán"
    assert "1.764.000đ ≠ hệ thống đơn hàng 882.000đ" in got["detail"] and "Confirmed" in got["detail"]
    assert "trạng thái 1" not in got["detail"]
    assert _fires(_rules(), _facts_of(got)) == ["payment_error_logged"]


def test_t7_matching_amounts_say_so_and_pass():
    got = _order_row(summary=_recon(), lines=_line("match", left="882.000"))
    assert got["amount_checked_ok"] is True and got["positive_payment_error"] is False
    assert got["status_label"] == "Số tiền thanh toán của đơn khớp hệ thống đơn hàng"
    assert "khớp" in got["detail"] and "Sản phẩm có trên Web/App" not in got["status_label"]
    assert _fires(_rules(), _facts_of(got)) == ["config_ok"]


@pytest.mark.parametrize(("summary", "reason"), [
    (None, "đơn chưa có giao dịch thanh toán"),  # T-8a: the block was skipped (no omsPayments)
    (_recon(unknown=1), "chưa có số tiền"),  # T-8b: a total is null (never read as 0)
    (_recon(checked=2, gateway_only=1), "chỉ có ở cổng thanh toán"),  # T-12
    (_recon(checked=2, oms_only=1), "chỉ có ở hệ thống đơn hàng"),  # T-12
])
def test_t8_t12_nothing_to_compare_is_unverified_not_an_error(summary, reason):
    order = {"orderCode": "O-1", "payments": [], "omsPayments": None} if summary is None else None
    got = _order_row(order=order, summary=summary)
    assert got["positive_payment_error"] is False and got["payment_unverified"] is True
    assert got["status_label"] == "Chưa đối chiếu được số tiền thanh toán của đơn với hệ thống đơn hàng"
    assert reason in got["unverified_text"] and reason in got["detail"]
    assert _fires(_rules(), _facts_of(got)) == ["lookup_error"]


def test_t8c_an_oms_with_no_payment_code_is_told_apart_from_a_missing_payment():
    order = {"orderCode": "O-1", "payments": [{"paymentCode": "P", "total": 1}], "omsPayments": []}
    got = _order_row(order=order)
    assert got["payment_unverified"] is True and "hệ thống đơn hàng chưa ghi nhận mã thanh toán" in got["unverified_text"]


def test_an_order_that_does_not_exist_is_input_unresolved_not_unverified():
    got = _order_row(order={}, order_code_seen=None, summary=None)
    assert got["input_missing"] is True and got["payment_unverified"] is False
    assert _fires(_rules(), _facts_of(got)) == ["input_unresolved"]


def test_a_ticket_with_a_product_and_an_order_keeps_its_old_answer_without_oms():
    """``payment_unverified`` is for an order that stands alone (the existing hole is a separate issue)."""
    got = _derive("s07c_facts", _facts_row(has_order_code=True, order_code="O-1", order_code_seen="O-1",
                                           order_status="1", i_order=[{"orderCode": "O-1"}]))
    assert got["payment_unchecked"] is True and got["payment_unverified"] is False
    assert _fires(_rules(), _facts_of(got)) == ["config_ok"]


def test_t9_a_failed_promotion_read_does_not_hide_a_payment_error_that_was_read():
    fail = [{"index": 0, "status": "failed", "reason": "not_permitted", "code": "upstream_forbidden"}]
    got = _derive("s07c_facts", _facts_row(
        has_order_code=True, order_code="O-1", order_code_seen="O-1", order_status="1",
        i_order=[{"orderCode": "O-1"}], recon_summary=_recon(mismatch=1), recon_rows=_line(),
        r_promo=fail, promo_code_portal=None, web_promo_code=None))
    assert got["state"] == "lookup_error" and got["positive_payment_error"] is True
    assert _fires(_rules(), _facts_of(got)) == ["payment_error_logged"]
    assert "chưa tra được trên Portal Promotion" in got["detail"]  # not «không có»: it was not read
    assert got["error_lines"]


def test_t10_the_same_failed_read_with_matching_amounts_stays_a_system_lookup_error():
    fail = [{"index": 0, "status": "failed", "reason": "not_permitted", "code": "upstream_forbidden"}]
    got = _derive("s07c_facts", _facts_row(
        has_order_code=True, order_code="O-1", order_code_seen="O-1", order_status="1",
        i_order=[{"orderCode": "O-1"}], recon_summary=_recon(), recon_rows=_line("match"),
        r_promo=fail, promo_code_portal=None, web_promo_code=None))
    assert got["positive_payment_error"] is False
    assert _fires(_rules(), _facts_of(got)) == ["lookup_error"]


def _reply(check_id, **over):
    row = {"check_id": check_id, "reason": "r", "detail": "d", "status_label": "s", "sku": "1",
           "has_promo": False, "missing_lines": [], "error_lines": ["Lỗi hệ thống khi đọc x."],
           "evidence_ref": "", "project_key": "FADS", "pl_in": "", "conclusions_cfg": [],
           "summary": "", "description": "", "epic_rules": [], "reporter": "NV",
           "reporter_name": "nv.mau01", "payment_unverified": False, "unverified_text": "",
           "link_kind": "", "other_read_failed": False, "display_label": "", "display_detail": "", "display_mismatch": False, "display_has_image": False, "display_seen": False, "display_flag": False, "claim_read_failed": False, "lookup_failed": False}
    return _derive("s08d_ticket_note", {**row, **over}, _steps()["s08d_ticket_note"]["params"])


def test_p2_1_a_ticket_with_only_a_transaction_code_is_not_told_it_lacks_one():
    """TXN-only stays need_input (§4.8) with NO new wording: the words must not claim the ticket
    lacks a transaction code it has."""
    txn = _s00c(description="mã giao dịch TXN-MOCK-0202")
    assert txn["has_any_input"] is False
    need = _reply("need_input")
    rule = next(r for r in _rules() if r["id"] == "need_input")
    for text in (need["reply_cause"], need["reply_action"], rule["reason"]):
        assert "giao dịch" not in text, text
    assert "mã đơn" in need["reply_cause"] and "mã đơn" in need["reply_action"]


def test_p2_3_a_payment_error_read_while_another_read_failed_tells_the_monitor():
    """T-9: the lookup failure no longer turns the answer into lookup_error, so the comment says
    that another read failed (neutral: no system name, no instruction — R-6)."""
    fail = [{"index": 0, "status": "failed", "reason": "not_permitted", "code": "upstream_forbidden"}]
    got = _derive("s07c_facts", _facts_row(
        has_order_code=True, order_code="O-1", order_code_seen="O-1", order_status="1",
        i_order=[{"orderCode": "O-1"}], recon_summary=_recon(mismatch=1), recon_rows=_line(),
        r_promo=fail, promo_code_portal=None, web_promo_code=None))
    assert got["other_read_failed"] is True and got["promo_read_failed"] is True
    note = _reply("payment_error_logged", other_read_failed=got["other_read_failed"])["ticket_note"]
    assert "Có lần đọc dữ liệu khác bị lỗi" in note and "quyền" in note
    clean = _reply("payment_error_logged", other_read_failed=False)["ticket_note"]
    assert "Có lần đọc dữ liệu khác bị lỗi" not in clean
    assert "Có lần đọc dữ liệu khác bị lỗi" not in _reply("config_ok", other_read_failed=True)["ticket_note"]
    # the failing order read alone is not «another» read: there is no payment error to report then
    order_fail = _derive("s07c_facts", _facts_row(r_order=fail, has_order_code=True, order_code="O-1"))
    assert order_fail["other_read_failed"] is False and order_fail["lookup_failed"] is True


def test_p2_2_no_ratchet_row_is_needed_the_read_flags_carry_no_system_name():
    """The lint follows every column a note reads; `lookup_failed` reads `read_failed` (booleans),
    not `fails` (whose labels name a system) — so W4 INC-02.1 needs no baseline row."""
    import _pack_lint_ticket_note as note
    import _pack_lint_user_text as text

    pack = load_pack(PACK_ID)
    listed = {note: note.load_baseline(), text: text.load_baseline(text.BASELINE)}
    for mod, rows in listed.items():
        assert not [h for h in mod.pack_hits(pack) - rows if h[1] == WF]
        # …and no RSA row was added to the ratchet for this workflow
        assert (PACK_ID, WF, "s08e_handoff", "RSA") not in rows
    wf = next(w for w in pack["workflows"] if w["id"] == WF)
    assert ("s08e_handoff", "RSA") not in note.note_hits(wf)


def test_t13_the_texts_for_the_requester_and_the_monitor():
    reply = _reply

    unverified = reply("lookup_error", payment_unverified=True, unverified_text="hệ thống đơn hàng chưa ghi nhận")
    assert "chưa đối chiếu được số tiền" in unverified["reply_result"]
    assert "hệ thống đơn hàng chưa ghi nhận" in unverified["reply_cause"]
    assert "quyền, phiên đăng nhập" not in unverified["reply_action"]
    system = reply("lookup_error")
    assert "quyền, phiên đăng nhập" in system["reply_action"] and "Lỗi hệ thống" in system["reply_cause"]
    cart = reply("need_input", link_kind="non_product")
    assert "mã đơn" in cart["reply_cause"] and "không phải trang sản phẩm" in cart["reply_cause"]
    assert "mã đơn" in cart["reply_action"]
    assert "không phải trang sản phẩm" not in reply("need_input")["reply_cause"]


# ── the block: every step guarded, the money read as text (P2-2, T-8b) ───────────────────────

def _block_step(step_id: str) -> dict:
    return next(s for s in BLOCK["steps"] if s["id"] == step_id)


def test_every_block_step_is_guarded_and_reads_one_order():
    steps = BLOCK["steps"]
    assert [s["id"] for s in steps] == ["ib_order_rows", "ib_gateway_rows", "ib_oms_rows", "ib_oms_columns",
                                        "ib_reconcile", "ib_reconcile_state", "ib_reconcile_summary"]
    assert steps[0]["guard"] == ("s00c_inputs_extract.rows_derived.0.lookup and "
                                 "s00c_inputs_extract.rows_derived.0.has_order_code")
    for step in steps[1:]:
        assert step["guard"] == "ib_order_rows.rows_derived.0.oms_known", step["id"]
    assert BLOCK["exit_step"] == "ib_reconcile_summary" and BLOCK["requires_steps"] == ["s07a_get_order"]
    assert _block_step("ib_reconcile")["params"] == {
        "keys": ["orderCode", "paymentCode"], "compare_fields": ["total"], "tolerance": 0}
    assert "tables" not in BLOCK and "mcp_servers" not in BLOCK  # no MCP call, no table


@pytest.mark.parametrize(("omspay", "known"), [
    (None, 0), ([], 0), ([{"paymentCode": "P", "total": 1}], 1)])
def test_t8c_oms_known_only_when_the_oms_gave_at_least_one_payment_code(omspay, known):
    order = {"orderCode": "O-1", "payments": [{"paymentCode": "P", "total": 1}], "omsPayments": omspay}
    got = _derive("ib_order_rows", {"order": order}, _block_step("ib_order_rows")["params"])
    assert got["resolved"] == 1 and got["oms_known"] == known
    assert len(got["gw_rows"]) == known and len(got["oms_rows"]) == known


def test_an_order_without_a_gateway_payment_is_not_resolved():
    got = _derive("ib_order_rows", {"order": {"orderCode": "O-1", "payments": [], "omsPayments": None}},
                  _block_step("ib_order_rows")["params"])
    assert got["resolved"] == 0 and got["oms_known"] == 0


def test_t8b_a_null_total_is_unknown_never_zero_and_the_amounts_are_formatted():
    params = _block_step("ib_reconcile_state")["params"]
    unknown = _derive("ib_reconcile_state", {"_match": "match", "total_left": 5, "total_right": None, "pay_state": "paid"}, params)
    assert unknown["_match"] == "amount_unknown" and unknown["amount_mismatch_row"] == 0
    assert unknown["amount_unknown_row"] == 1
    diff = _derive("ib_reconcile_state", {"_match": "mismatch", "total_left": 1764000.0,
                                          "total_right": 882000, "pay_state": "paid"}, params)
    assert diff["amount_mismatch_row"] == 1
    assert (diff["total_left_text"], diff["total_right_text"]) == ("1.764.000", "882.000")
    assert _derive("ib_reconcile_state", {"_match": "missing_left", "total_left": None, "total_right": 7, "pay_state": None},
                   params)["oms_only_row"] == 1


# ── pins: the skill, the overlay ↔ the shipped pack, the other use cases ─────────────────────

def test_t14_s07a_pins_the_order_skill_that_returns_oms_payments():
    lib = json.loads((PACKS / "library-ict-sales.json").read_text("utf-8"))
    skill = next(s for s in lib["skills"] if s["skill_id"] == "mcp_ict_order_read_get_order_by_order_code"
                 and s["version"] == "1.1.0")
    outputs = {o["name"] for o in skill["spec"]["outputs"]}
    assert {"omsPayments", "orderStatusName", "payments", "orderCode"} <= outputs  # T-14b
    for sub in ("authoring", "."):  # T-14a: the overlay AND the shipped pack
        pack = json.loads((PACKS / sub / f"{PACK_ID}.json").read_text("utf-8"))
        if sub == "authoring":
            ref = pack["workflows"][WF]["steps"]["s07a_get_order"]["skill_ref"]
        else:
            ref = _steps(pack)["s07a_get_order"]["skill_ref"]
        assert ref == {"skill_id": "mcp_ict_order_read_get_order_by_order_code", "version": "1.1.0"}


def test_t16_only_inc021_runs_the_block_and_reads_the_new_pin():
    pack = load_pack(PACK_ID)
    for wf in pack["workflows"]:
        text = json.dumps(wf["definition"]["steps"])
        if wf["id"] == WF:
            assert "ib_order_rows" in text
            continue
        assert "ib_reconcile" not in text and "mcp_ict_order_read_get_order_by_order_code" not in text, wf["id"]
    tables = {t["name"]: t for t in pack["tables"]}
    assert {"ams_w4_conclusions", "ams_w4_inc_02_epic_rules"} <= set(tables)


def test_t17_version_and_the_overlay_still_builds_what_the_pack_ships():
    """No xlsx needed: draft + overlay (+ block) = the shipped workflow, but the ``title`` that
    ``derive_dispatch`` writes (s08f_handoff)."""
    from _pack_from_template_blocks import insert_blocks
    from _pack_from_template_finish import _apply_steps

    draft, overlay, built = (json.loads((PACKS / sub / f"{PACK_ID}.json").read_text("utf-8"))
                             for sub in ("drafts", "authoring", "."))
    wf = copy.deepcopy(next(w for w in draft["workflows"] if w["id"] == WF))
    authored = overlay["workflows"][WF]
    _apply_steps(wf["definition"]["steps"], authored["steps"], WF)
    insert_blocks(copy.deepcopy(built), wf, authored["include_blocks"], WF)
    shipped = next(w for w in built["workflows"] if w["id"] == WF)
    steps = wf["definition"]["steps"]
    for step in steps:  # the dispatch title is written by the finisher, not by the overlay
        if step["id"] == "s08f_handoff":
            step["title"] = next(s for s in shipped["definition"]["steps"] if s["id"] == step["id"])["title"]
    assert steps == shipped["definition"]["steps"]
    assert authored["version"] == shipped["version"] == "1.7.3"  # T-17a (#3204: 1.6.2 → 1.7.0 → 1.7.1 cờ → 1.7.2 cờ ở s00b → 1.7.3 cờ chặn s00h; #3188: 1.6.1 → 1.6.2)
    assert [e["block"] for e in authored["include_blocks"]] == ["ams_order_oms_reconcile"]
