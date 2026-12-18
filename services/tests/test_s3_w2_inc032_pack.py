"""INC-03.2 2.0.0 in the W2 pack (spec ams-inc-03-2-aegis, #2064): INC-03.1 + ONE voucher check.
The serial comes FROM THE RSA ORDER and is read on ``lc-voucher-read`` (not the old
``mcp_rsa_get_voucher_state``); isPayment true + voucher used ⇒ PL1.2, isPayment false or voucher
unused ⇒ PL1.1 (rows of ``ams_w2_conclusions`` 1.6.0), an image that does not match ⇒ WF-W1-04,
an order without a voucher (or an unreadable one) ⇒ degraded for AMS, never guessed.
Split from test_s3_w2_pack.py (size budget)."""
from __future__ import annotations

import itertools
import json
from pathlib import Path

from services.tests._golden_fake_engine import compiled_definition
from services.tests.test_s3_w2_pack import _fires, _pack, _steps

INC032 = "wf_ams_inc_03_2"
CONCLUDING = "['paid_voucher_used', 'not_paid', 'paid_voucher_unused', 'mixed', 'partial']"  # #2426
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"


def _cases(workflow: str) -> dict[str, dict]:
    rows = (GOLDEN / f"{workflow}.jsonl").read_text(encoding="utf-8").splitlines()[1:]
    return {c["id"]: c for c in map(json.loads, rows)}


def test_inc032_pl_follows_the_voucher_and_a_missing_voucher_is_never_guessed():
    """ams-inc-03-2-aegis R-3/R-4/R-6/R-7: isPayment true + voucher used ⇒ PL1.2; isPayment false
    or the voucher unused ⇒ PL1.1; an image that does not match ⇒ W1-04 (never W1-02, even with a
    PL typed); no voucher / no serial / an unknown serial ⇒ degraded for AMS, no PL, no hand-off."""
    cases = _cases(INC032)
    got = {cid: (d["outputs.s06c_ticket_decision.decisions.0.check_id"],
                 d.get("outputs.s06d_conclusion.rows_mapped.0.pl"), d["run.status"])
           for cid, c in cases.items() for d in [c["expect"]["decisions"]]}
    assert got == {
        "paid_voucher_used_pl1_2": ("paid_voucher_used", "PL1.2", "succeeded"),
        "paid_voucher_unused_pl1_1": ("paid_voucher_unused", "PL1.1", "succeeded"),
        "not_paid_never_reads_the_voucher": ("not_paid", "PL1.1", "succeeded"),
        "image_mismatch_goes_to_requester_not_w1_02": ("needs_requester", None, "succeeded"),
        "order_without_voucher_degrades_for_ams": ("no_voucher", None, "degraded"),
        "voucher_amount_without_serial_degrades_for_ams": ("no_voucher", None, "degraded"),
        "unknown_voucher_serial_degrades_never_used": ("lookup_error", None, "degraded"),
        "two_orders_used_and_unused_mixed_pl1_1": ("mixed", "PL1.1", "succeeded"),
        # #2158 (R-13): a foreign order code on the image asks the requester. #2190 (R-15): RSA's
        # 403 = the order does not exist / is hidden ⇒ order_not_found ⇒ asks the requester
        # (was #2158's order_unviewable note for the Monitor); neither reads a voucher
        "order_rsa_403_not_found_asks_requester_no_voucher_read": (
            "needs_requester", None, "succeeded"),
        "image_other_order_code_mismatch_no_voucher_read": ("needs_requester", None, "succeeded"),
        # #2175: a wallet's codes are its transactionId / referenceId, never its NAME;
        # #2252: the picture printing the NAME is paid by its amount (the code no longer decides)
        "paid_ewallet_code_is_the_wallet_reference_id": (
            "paid_voucher_used", "PL1.2", "succeeded"),
        "ewallet_name_on_the_image_is_not_a_transaction_code": (
            "paid_voucher_used", "PL1.2", "succeeded"),
        # #2217 (R-17) → #2252 (R-19): the wallet rule is gone — «Ví MoMo» on the picture is
        # matched by amount; the 'tên ví' / 'thời gian' cases are removed; an amount off still
        # asks the requester (no voucher read)
        "paid_ewallet_vi_momo_amount_matches_voucher_used": (
            "paid_voucher_used", "PL1.2", "succeeded"),
        "ewallet_amount_over_tolerance_needs_requester": ("needs_requester", None, "succeeded"),
        # #2231 (R-18): isConfirm 0 (a number) is read ⇒ matched by the transfer code; a failed
        # payment-history read is lookup_error for the Monitor, never a requester ask
        "paid_transfer_is_confirm_number_0_voucher_used": (
            "paid_voucher_used", "PL1.2", "succeeded"),
        "payment_history_read_failed_is_not_looked_up_no_voucher_read": (
            "lookup_error", None, "degraded"),  # #2352 system fault; #2489: no hand-off left to hold
        # #2252 (R-19): amount without the code ⇒ paid; a 24-digit code on the ticket ⇒ ask
        "paid_transfer_amount_matches_without_txn_code_voucher_used": (
            "paid_voucher_used", "PL1.2", "succeeded"),
        "ticket_order_code_24_digits_asks_requester": (
            "order_code_invalid", None, "succeeded"),
        # #2266 (R-20): a transfer without the order's detail image asks the requester, the
        # voucher is never read (the evidence decides before the voucher)
        "transfer_only_asks_for_the_detail_image_no_voucher_read": (
            "needs_requester", None, "succeeded"),
        # #2305 (document-image-read R-6): the detail number read on the image and by the OCR
        # disagree ⇒ the Monitor looks at the picture (degraded for AMS), no voucher is read
        "detail_number_read_twice_differs_goes_to_the_monitor_no_voucher_read": (
            "read_unconfirmed", None, "degraded"),
        # #2360 (document-image-read R-10): the image read 0000351 ends the ticket code, so the
        # system confirms what the OCR misread ⇒ the order concludes and the voucher is read
        # (the case above now reads a number that ends no ticket code)
        "detail_number_misread_by_ocr_ends_the_ticket_code_voucher_used": (
            "paid_voucher_used", "PL1.2", "succeeded"),
        # #2420 (ams-inc-03-2-aegis R-21): a large picture aegis answers shrunk is read as any
        # other ⇒ the order concludes and the voucher is read; an aegis 422 (image_*) leaves the
        # picture unread ⇒ the requester is asked again, the voucher is never read
        "large_images_shrunk_by_aegis_are_read_paid_voucher_used": (
            "paid_voucher_used", "PL1.2", "succeeded"),
        "image_not_shrinkable_422_asks_the_requester_again": (
            "needs_requester", None, "succeeded"),
        # #2426 (R-3): one order concluded (voucher used) + one order without its detail image
        # ⇒ partial: WF-W1-02 for the concluded order (PL of its conclusion), WF-W1-04 asks
        # for the missing one, in the same run
        "two_orders_voucher_used_and_detail_missing_partial_w1_02_and_w1_04": (
            "partial", "PL1.2", "succeeded")}
    mismatch = cases["image_mismatch_goes_to_requester_not_w1_02"]
    assert mismatch["trigger"]["inputs"]["pl"]
    decisions = mismatch["expect"]["decisions"]
    assert (decisions["steps.s06i_handoff.status"], decisions["steps.s06j_handoff.status"]) == (
        "skipped", "succeeded")
    assert decisions["outputs.s06j_handoff.target_workflow"] == "wf_ams_w1_04"
    voucher_calls = "calls.lc-voucher-read.getVoucherBySeriesCode"
    never_read = {cid for cid, c in cases.items()
                  if c["expect"]["decisions"].get(voucher_calls) == 0}
    assert never_read == {  # read only for an order that matched its image and is paid
        "not_paid_never_reads_the_voucher", "image_mismatch_goes_to_requester_not_w1_02",
        "order_without_voucher_degrades_for_ams",
        "voucher_amount_without_serial_degrades_for_ams",
        "order_rsa_403_not_found_asks_requester_no_voucher_read",
        "image_other_order_code_mismatch_no_voucher_read",
        "ewallet_amount_over_tolerance_needs_requester",
        "payment_history_read_failed_is_not_looked_up_no_voucher_read",
        "ticket_order_code_24_digits_asks_requester",
        "transfer_only_asks_for_the_detail_image_no_voucher_read",
        "detail_number_read_twice_differs_goes_to_the_monitor_no_voucher_read",
        "image_not_shrinkable_422_asks_the_requester_again"}  # #2420 R-21


def _workflow() -> dict:
    return next(w for w in _pack()["workflows"] if w["id"] == INC032)


def test_the_w1_02_hand_off_takes_the_tables_pl_by_the_ticket_conclusion():
    wf = _workflow()
    assert wf["version"] == "2.21.0"  # #3144 detail-number candidates;  # 2.19.0: #3089 B1; 2.18.1: #2823 R-5b source; 2.18.0: #2823 T-13; 2.17.0: #2823 T-5c; 2.16.0: #2823; 2.15.1: #2500; 2.14.0: #2489; 2.13.0: #2426; 2.12.0: (detail re-read, partial); #2420 (as INC-03.1 2.13.0: aegis image shrink); 2.11.0: #2415 (as INC-03.1 2.12.0: near code ⇒ Monitor, other picture named, reply template); 2.10.0: #2383 (as INC-03.1 2.11.0: code by its 23-digit shape, epic TADS-18205, team comment template + Voucher line); 2.9.0: #2368 (code from the picture's OCR text, as INC-03.1 2.10.0); 2.8.0: #2360; 2.7.0: #2354 (picture usable by its read, as INC-03.1 2.8.0); 2.6.1: #2323 (cross_text bound, as INC-03.1 2.7.1); 2.6.0: #2305 (pictures read on the image + double read, as INC-03.1 2.7.0); 2.5.0: #2304 (image kind by rule, as INC-03.1 2.6.0); 2.4.0: #2266 (evidence per order); 2.3.1: #2259 (s06i/s06j single_card); 2.0.1: one payment_proof_attachment_id input; 2.1.0: #2158; 2.1.1: #2175; 2.1.2: #2190; 2.1.3: #2212; 2.2.0: #2217 (wallet rule); 2.2.1: #2231; 2.3.0: #2252 (amount rule)
    hand = next(s for s in wf["definition"]["steps"] if s["id"].endswith("_handoff")
                and "wf_ams_w1_02" in s["params"]["allowed_targets"])
    assert hand["id"] == "s06i_handoff"
    assert hand["params"]["handoff_inputs"]["pl"] == "${pl || s06d_conclusion.rows_mapped.0.pl}"
    assert hand["guard"] == (
        f"s06c_ticket_decision.decisions.0.check_id in {CONCLUDING} "
        "and (pl or s06d_conclusion.rows_mapped.0.pl)")
    assert hand["degrade_when_skipped"]["reason"]
    reply = next(s for s in wf["definition"]["steps"] if s["id"] == "s06j_handoff")
    assert "wf_ams_w1_04" in reply["params"]["allowed_targets"]
    assert reply["guard"] == (
        "s06c_ticket_decision.decisions.0.check_id in "
        "['needs_requester', 'no_order_code', 'order_code_invalid', 'partial']")  # #2426; #2489
    # W1-04 replies only from real conclusion fields (#2054 mục 6): result / cause / action;
    # #2158: every reply keeps the ticket's status (a question / a note, not a conclusion);
    # #2266 (R-29): + the greeting of the reporter (empty for a note to the Monitor)
    assert set(reply["params"]["handoff_inputs"]) == {
        "issue_key", "result", "cause", "requester_action", "keep_status", "greeting"}
    assert reply["params"]["handoff_inputs"]["greeting"] == \
        "${s06f_ticket_text.rows_derived.0.reply_greeting}"
    assert reply["params"]["handoff_inputs"]["keep_status"] is True


def test_the_conclusion_rows_of_inc_03_2():
    table = next(t for t in _pack()["tables"] if t["name"] == "ams_w2_conclusions")
    assert table["version"] == "1.59.0"  # 1.48.0: INC-24.1 assigned_after_push (#2536); 1.38.0: INC-21.1 cột pl_classify_only, kết luận không lỗi PL Data (#2515); 1.37.0: INC-06.1 carrier_mismatch / carrier_match + PL1.1 team shipment (#2499); 1.36.0: SR-22.1 order_read team rsa_offline (#2485); 1.35.0: INC-19.1 epic (#2484); 1.27.0: INC-03.x epic TADS-18205 (#2383); 1.26.0: ci (#2395); 1.25.0: + column epic (#2334); 1.24.0: + INC-06.1 rsa_shipment_mismatch / shipment_missing (#2025); 1.23.0: + SR-24.01 (#2205; ci has 1.22.0 = SR-13.1 #2172); 1.22.0: + SR-13.1 not_sent (#2172); 1.21.0: + INC-13.1 ready / data_mismatch / missing_fields (#2293); 1.20.0: + INC-19.1 no_refund_line (#2219); 1.19.0: + INC-14.1 paid (#2171); 1.18.0: INC-15.x team loyalty (#2138); 1.17.0: + SR-22.1 order_read (#2132); 1.16.0: + SR-22.2 (#2090); 1.15.0: + SR-23.1 order_read (#2126); 1.10.0: + INC-15.2 (#2055); 1.11.0: SR-22.3 R-12 (#2108); 1.12.0: + SR-23.3 (#2085); 1.13.0: + einvoice_not_compared, einvoice_issued_unchecked (review F-3 / F-4); 1.14.0: INC-21.1 not_in_boom_data / price_not_positive → PL Data, no team (#2120)
    rows = [r for r in table["rows"] if r["use_case"] == "INC-03.2"]
    assert {r["conclusion"]: (r["pl"], r["team"]) for r in rows} == {
        "paid_voucher_used": ("PL1.2", "rsa_ecom_be"), "not_paid": ("PL1.1", "payment"),
        "paid_voucher_unused": ("PL1.1", "payment"), "mixed": ("PL1.1", "payment")}
    assert all(r["project"] == "TADS" and r["in_masterdata"] and r["labels"] == []
               and r["priority"] is None and r["assignee"] is None for r in rows)
    # the INC-03.1 rows are untouched
    assert {r["conclusion"] for r in table["rows"] if r["use_case"] == "INC-03.1"} == {
        "paid", "not_paid", "mixed"}


def test_the_reads_carry_the_monitors_own_sso_and_jira_the_owners_credential():
    """As INC-03.1 (ADR-0103, #2054): the three Long Châu reads (order, payment, voucher) carry
    the Monitor's SSO; the ticket and its images are read with the owner's Jira credential, never
    the runner's session. The servers' own default stays the pack's (runner_pat / user)."""
    assert _workflow()["definition"]["mcp_server_strategies"] == {
        "jira-files": "skill_owner_secret", "jira-requester-read": "skill_owner_secret",
        "lc-payment-read": "item_actor_sso", "lc-rsa-order-read": "item_actor_sso",
        "lc-voucher-read": "item_actor_sso"}
    servers = {s["server_key"]: s for s in _pack()["mcp_servers"]}
    for key in ("jira-files", "jira-requester-read"):
        assert servers[key]["token_strategy"] == "runner_pat"   # pack default unchanged
        assert servers[key]["credential_headers"] == ["X-Jira-Token"]
    assert servers["lc-voucher-read"]["token_strategy"] == "user"  # INC-15.1 keeps the runner's
    calls = _compiled_calls()
    assert calls["s00a_jira_get_issue"]["inputs"]["server"] == "jira-requester-read"
    assert calls["s02a_jira_get_attachment"]["inputs"]["server"] == "jira-files"


def _compiled_calls() -> dict[str, dict]:
    return {s["id"]: s for s in compiled_definition(_pack(), INC032)["steps"]
            if s.get("activity") == "mcp_call"}


def test_every_workflow_of_the_pack_declares_each_input_name_once():
    """A duplicated generated input (INC-03.2's draft once carried ``payment_proof_attachment_id``
    twice: one stayed required beside the overlay's advanced one) is a contract the run form and
    the hand-off cannot honour — each name appears once, in every workflow of the finished pack."""
    twice = {w["id"]: sorted({n for n in names if names.count(n) > 1})
             for w in _pack()["workflows"]
             for names in [[i["name"] for i in w["definition"]["inputs"]]]
             if len(names) != len(set(names))}
    assert twice == {}
    inputs = {i["name"]: i for i in _workflow()["definition"]["inputs"]}
    assert inputs["payment_proof_attachment_id"]["required"] is False  # as INC-03.1's
    assert inputs["payment_proof_attachment_id"].get("advanced") is True


def test_the_voucher_is_read_from_the_orders_serial_on_lc_voucher_read():
    calls = {(s["inputs"]["server"], s["inputs"]["tool"])
             for s in compiled_definition(_pack(), INC032)["steps"]
             if s.get("activity") == "mcp_call"}
    assert ("lc-voucher-read", "getVoucherBySeriesCode") in calls
    assert ("lc-rsa-order-read", "getOrderHistory") in calls
    assert not [c for c in calls if c[0] in ("rsa-ecom", "rsa-by-project")]  # the old mock reads
    steps = _steps(INC032)
    ids = list(steps)
    assert ids[ids.index("s04j_fact_rows"):ids.index("s06a_detect") + 1] == [
        "s04j_fact_rows", "s05a_get_voucher_by_series_code", "s05b_voucher_facts",
        "s05c_fact_rows", "s06a_detect"]
    voucher = steps["s05a_get_voucher_by_series_code"]
    assert voucher["skill_ref"]["skill_id"] == "mcp_lc_voucher_read_get_voucher_by_series_code"
    assert voucher["params"]["series_code"] == "${v.code}"
    expected = {"over": "${s04i_order_facts.rows_derived.0.voucher_items}", "as": "v",
                "actor_from": "${v.monitor_email}", "max_items": 30, "on_item_error": "continue"}
    assert {k: voucher["for_each"].get(k) for k in expected} == expected
    # no voucher serial to read ⇒ the step is skipped, and the facts + rules still run
    assert voucher["guard"].endswith("(s04i_order_facts.rows_derived.0.n_voucher_items or 0) > 0")
    assert steps["s06a_detect"]["inputs"]["facts"] == "${s05c_fact_rows.rows_unnested}"


def test_the_voucher_serials_are_only_those_of_a_matched_paid_order():
    """G0 inv. 4: the voucher items are derived from the facts (state ok AND isPayment yes),
    capped (30), so an order that did not match its image, or is not paid, never reaches
    lc-voucher-read."""
    derive = {d["as"]: d["expr"] for d in
              _steps(INC032)["s04i_order_facts"]["params"]["derivations"]}
    expr = derive["voucher_items"]
    assert "f['state'] == 'ok' and f['pay_flag'] == 'yes'" in expr
    assert "x['serials']" in expr and expr.endswith("[:30]")


def _order_fact(state: str, pay_flag: str, voucher_state: str) -> dict:
    return {"state": state, "pay_flag": pay_flag, "voucher_state": voucher_state}


def test_inc032_order_rules_conclude_exactly_once_on_every_reachable_fact_row():
    rules = _steps(INC032)["s06a_detect"]["params"]["rules"]
    # #2190: no unviewable; #2252: no txn_missing, no code_invalid; #2266 (R-24…R-28): the
    # evidence states replace no_image / unreadable; #2305 (document-image-read R-6): a key field
    # whose double read disagrees is read_unconfirmed (to the Monitor)
    states = ("lookup_error", "fetch_failed", "not_found", "read_unconfirmed", "unclear",
              "transfer_missing",
              "transfer_unconfirmed", "detail_missing", "detail_code_mismatch",
              "detail_amount_mismatch", "amount_mismatch", "code_mismatch", "ok")
    seen: set[str] = set()
    for state, pay, voucher in itertools.product(
            states, ("yes", "no", "unknown"),
            ("not_checked", "none", "no_serial", "unknown", "unused", "used")):
        paid_and_matched = state == "ok" and pay == "yes"
        if (voucher != "not_checked") != paid_and_matched:
            continue  # the voucher is read for a matched, paid order only (s05b)
        fired = _fires(rules, _order_fact(state, pay, voucher))
        assert len(fired) == 1, (state, pay, voucher, fired)
        seen.update(fired)
    assert seen == {r["id"] for r in rules}
    verdict = {(s, p, v): _fires(rules, _order_fact(s, p, v))[0] for s, p, v in [
        ("ok", "yes", "used"), ("ok", "yes", "unused"), ("ok", "no", "not_checked"),
        ("ok", "yes", "none"), ("ok", "yes", "no_serial"), ("ok", "yes", "unknown"),
        ("amount_mismatch", "yes", "not_checked")]}
    assert verdict == {
        ("ok", "yes", "used"): "paid_voucher_used",
        ("ok", "yes", "unused"): "paid_voucher_unused",
        ("ok", "no", "not_checked"): "not_paid",  # isPayment false: PL1.1 whatever the voucher
        ("ok", "yes", "none"): "no_voucher", ("ok", "yes", "no_serial"): "no_voucher",
        ("ok", "yes", "unknown"): "voucher_unknown",
        ("amount_mismatch", "yes", "not_checked"): "image_mismatch"}


def _ticket(**counts: int) -> dict:
    fact = {"n_codes": 1, "text_too_long": 0, "codes_over": 0, "n_images": 1, "images_over": 0,
            "has_monitor": 1, "ready": 1, "n_lookup": 0, "n_fetch": 0, "n_bad_codes": 0,
            "n_problem": 0, "n_no_voucher": 0, "n_used": 0, "n_unused": 0, "n_not_paid": 0,
            "n_unconfirmed": 0}
    fact.update(counts)
    kinds = [fact["n_used"], fact["n_unused"], fact["n_not_paid"]]
    fact["n_kinds"] = sum(1 for n in kinds if n > 0)
    # #2426: s06b partial = a concluded order + an order for the requester, no no_voucher
    fact["partial"] = 1 if (fact["n_problem"] > 0 and sum(kinds) > 0
                            and fact["n_no_voucher"] == 0) else 0
    fact["n_orders"] = sum(fact[k] for k in ("n_lookup", "n_fetch", "n_problem",
                                              "n_no_voucher", "n_used", "n_unused", "n_not_paid",
                                              "n_unconfirmed"))
    return fact


def test_inc032_ticket_rules_conclude_exactly_once_and_route_as_the_owner_decided():
    rules = _steps(INC032)["s06c_ticket_decision"]["params"]["rules"]
    names = ("n_lookup", "n_fetch", "n_problem", "n_no_voucher", "n_used",
             "n_unused", "n_not_paid", "n_unconfirmed")   # #2190: n_unviewable is gone; #2305
    seen: set[str] = set()
    for values in itertools.product((0, 1), repeat=len(names)):
        fired = _fires(rules, _ticket(**dict(zip(names, values, strict=True))))
        assert len(fired) == 1, (dict(zip(names, values, strict=True)), fired)
        seen.update(fired)
    not_ready = [
        _ticket(n_codes=0, ready=0), _ticket(n_codes=0, text_too_long=1, ready=0),
        _ticket(codes_over=1, ready=0), _ticket(n_images=0, ready=0),
        _ticket(images_over=1, ready=0), _ticket(has_monitor=0, ready=0),
        _ticket(n_codes=0, n_bad_codes=1, ready=0)]   # #2252: order_code_invalid
    for fact in not_ready:
        fired = _fires(rules, fact)
        assert len(fired) == 1, (fact, fired)
        seen.update(fired)
    assert seen == {r["id"] for r in rules}
    route = {  # ticket-level conclusion for the owner's cases
        "paid_voucher_used": _ticket(n_used=2),
        "not_paid": _ticket(n_not_paid=1),
        "paid_voucher_unused": _ticket(n_unused=1),
        "mixed": _ticket(n_used=1, n_unused=1),
        "needs_requester": _ticket(n_problem=1),            # an image problem, nothing concluded
        # #2426 (R-3): a concluded order beside an order for the requester ⇒ partial (both
        # hand-offs); with a no_voucher order the ticket still asks the requester as before
        "partial": _ticket(n_used=1, n_problem=1),
        "no_voucher": _ticket(n_used=1, n_no_voucher=1),    # degrade for AMS, no PL guessed
        "lookup_error": _ticket(n_used=1, n_lookup=1),      # voucher_unknown counts as a lookup
        # #2305: a picture read twice that disagrees goes to the Monitor before the requester
        "read_unconfirmed": _ticket(n_used=1, n_problem=1, n_unconfirmed=1)}
    assert {name: _fires(rules, fact) for name, fact in route.items()} == {
        name: [name] for name in route}
