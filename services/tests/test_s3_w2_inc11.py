"""INC-11.1 2.0.1 in the W2 pack (spec ams-inc-11-1-aegis T-4, R-4…R-8, R-12, R-13): the
Pay_Core.0090x check of one partial-payment round of a vaccination order, read-only, no model.

* R-13 / ADR-0103 — the order (vac-order-read) and the payment (lc-payment-read) are read as the
  ticket's MONITOR (``item_actor_sso``, a one-item ``for_each`` whose ``actor_from`` names the
  item's ``monitor_email``), the ticket on the OWNER's credential; both tools are L0 reads.
* R-4 / R-7 — five conclusions + ``amount_unknown`` decided on two flags only; equal is NOT an
  error (the condition is ``amount > remaining``); the numbers are exact to the đồng.
* R-5 — every stop is ONE reason and no later call.
* #2097 — ``orderPayments[].paymentStatus`` is the RSA VAC ``PaymentStatus``: 1 = open, 2 = canceled,
  4 = paid. ONE source (the s01b ``status_roles`` derivation): a canceled code is never the round, a
  paid code is not the round either.
* Red-on-revert: no ``go`` guard, no ``actor_from``, ``>`` turned into ``>=``, the 2.0.0 reading of
  the statuses (2 = paid) and each half of the meaning dropped.

The image/clip rule shared with INC-08.1 lives in test_s3_w2_inc08_media.py. Split from
test_s3_w2_pack.py (size budget)."""
from __future__ import annotations

import ast

import pytest

from services.runtime.step_for_each import actor_sub_of
from services.runtime.tools.mcp_gate import mcp_step_levels
from services.tests._golden_fake_engine import compile_workflows, compiled_definition, run_golden
from services.tests.test_s3_w2_golden import GOLDEN, _cases, _pack

INC11, TENANT = "wf_ams_inc_11_1", "long_chau"
MONITOR_SERVERS = {"vac-order-read", "lc-payment-read"}
ORDER, PAYMENT = "s01a_get_vaccine_order_by_ticket", "s02a_get_payment_history"
FOLD, FACTS, DETECT = "s01b_order_facts", "s02b_payment_facts", "s03a_detect"
MONITOR = "monitor.mau11@mock.example"


def _workflow(pack: dict | None = None) -> dict:
    return next(w for w in (pack or _pack())["workflows"] if w["id"] == INC11)


def _steps(pack: dict | None = None) -> dict[str, dict]:
    return {s["id"]: s for s in _workflow(pack)["definition"]["steps"]}


# ── R-13: whose identity a call carries ──────────────────────────────────────────────────────────


def _fixture_tool(server: str, tool: str) -> dict:
    from tools.mcp_mock import load_fixture

    return next(t for t in load_fixture(server)["tools"] if t["name"] == tool)


def _check_every_monitor_read_names_its_actor(definition: dict, items: dict[str, dict]) -> None:
    """R-13 on a COMPILED definition: each call to an ``item_actor_sso`` server is a one-item
    ``for_each`` whose ``actor_from`` reads the item's ``monitor_email`` — and, on the item the
    run really builds, the engine's own reader (``actor_sub_of``) finds the Monitor; a call to
    any other server names no actor."""
    strategies = definition["mcp_server_strategies"]
    calls = {s["id"]: s for s in definition["steps"] if s.get("activity") == "mcp_call"}
    assert {s["inputs"]["server"] for s in calls.values()} == MONITOR_SERVERS | {"jira-requester-read"}
    for sid, step in calls.items():
        each = step.get("for_each") or {}
        if strategies.get(step["inputs"]["server"]) == "item_actor_sso":
            assert each.get("actor_from") == "${%s.monitor_email}" % each.get("as"), sid
            assert each.get("max_items") == 1, sid
            assert actor_sub_of(step, items[sid]) == MONITOR, sid
        else:
            assert not each and sid == "s00a_jira_get_issue", sid


def _the_items_of_a_real_run(tmp_path) -> dict[str, dict]:
    """The item each Monitor read iterates over, as the pack's own steps build them."""
    _code, _scores, engine = run_golden(GOLDEN / f"{INC11}.jsonl", tmp_path,
                                        compile_workflows(_pack(), TENANT), tenant=TENANT)
    index = list(_cases(INC11)).index("equal_boundary_is_within_not_an_error")
    outputs = list(engine.runs.values())[index]["outputs"]
    return {ORDER: outputs["s00b_ticket_facts"]["rows_derived"]["records"][0]["lookup"][0],
            PAYMENT: outputs[FOLD]["rows_derived"]["records"][0]["pay_items"][0]}


def test_r13_the_order_and_the_payment_are_read_as_the_monitor_the_ticket_as_the_owner(tmp_path):
    pack = _pack()
    definition = compiled_definition(pack, INC11)
    assert definition["mcp_server_strategies"] == {
        "vac-order-read": "item_actor_sso", "lc-payment-read": "item_actor_sso",
        "jira-requester-read": "skill_owner_secret"}
    servers = {s["server_key"]: s for s in pack["mcp_servers"]}
    # the pack default stays what every other W2 workflow inherits: only INC-11.1 overrides
    assert {servers[k]["token_strategy"] for k in MONITOR_SERVERS} == {"user"}
    assert servers["jira-requester-read"]["token_strategy"] == "runner_pat"
    assert servers["vac-order-read"]["allow_tools"] == ["getVaccineOrderByTicket"]
    others = [w["id"] for w in pack["workflows"] if w["id"] != INC11 and any(
        str(s.get("skill_ref", {}).get("skill_id", "")).startswith("mcp_vac_order_read_")
        for s in w["definition"]["steps"])]
    assert others == []  # nobody else reads the vaccination order
    _check_every_monitor_read_names_its_actor(definition, _the_items_of_a_real_run(tmp_path))


def test_r13_both_monitor_tools_are_read_only_l0_the_only_thing_the_strategy_allows():
    """ADR-0103: ``item_actor_sso`` runs only an L0 READ (``mcp_item_actor_sso.ALLOWED_LEVEL``):
    the mock contract says read + L0 and the engine's level resolver (which the activation gate
    uses) comes out L0 for every call of the workflow."""
    for server, tool in (("vac-order-read", "getVaccineOrderByTicket"),
                         ("lc-payment-read", "getPaymentHistory")):
        decl = _fixture_tool(server, tool)
        assert (decl["effects"], decl["delegation_level"]) == ("read", "L0"), (server, tool)
    definition = compiled_definition(_pack(), INC11)
    levels = mcp_step_levels(definition, tool_lookup=_fixture_tool)
    assert levels == {"s00a_jira_get_issue": "L0", ORDER: "L0", PAYMENT: "L0"}
    assert {s["inputs"]["compiled_effects"] for s in definition["steps"]
            if s.get("activity") == "mcp_call"} == {"read"}
    assert all(s.get("type") != "approval" for s in definition["steps"])  # nothing to approve


@pytest.mark.parametrize("sid", [ORDER, PAYMENT])
def test_r13_red_when_a_monitor_read_loses_its_actor(tmp_path, sid):
    """Red-on-revert: without ``actor_from`` the call would carry nobody's session (the engine
    ends the run with a final error) — the check refuses it."""
    items = _the_items_of_a_real_run(tmp_path)
    definition = compiled_definition(_pack(), INC11)
    step = next(s for s in definition["steps"] if s["id"] == sid)
    del step["for_each"]["actor_from"]
    with pytest.raises(AssertionError):
        _check_every_monitor_read_names_its_actor(definition, items)


# ── R-4 / R-5 / R-7: what the golden pins, kept honest outside the golden ─────────────────────────

D = "outputs.s03a_detect.decisions.0."
F = "outputs.s02b_payment_facts.rows_derived.0."


def _decisions(cid: str) -> dict:
    return _cases(INC11)[cid]["expect"]["decisions"]


def test_the_five_conclusions_and_amount_unknown_are_each_pinned_and_the_boundary_is_not_an_error():
    got = {cid: _decisions(cid)[D + "check_id"] for cid in _cases(INC11)
           if D + "check_id" in _decisions(cid)}
    assert set(got.values()) == {"exceeds_remaining", "within_remaining", "remaining_mismatch",
                                 "remaining_unknown", "amount_unknown"}
    # amount == remaining (500000 = 500000) is NOT the Pay_Core condition (amount > remaining)
    boundary = _decisions("equal_boundary_is_within_not_an_error")
    assert (boundary[F + "amount_rsa"], boundary[F + "remaining_payment"]) == (500000, 500000)
    assert boundary[D + "check_id"] == "within_remaining" and boundary[F + "over"] == "no"
    # the money is exact to the đồng: 500000 − 300000, and the two sides of the remaining
    over = _decisions("exceeds_remaining_by_200000")
    assert over[F + "over_by"] == over[F + "amount_rsa"] - over[F + "remaining_payment"] == 200000
    assert over[F + "remaining_gap"] == 500000 - 300000
    assert _decisions("remaining_differs_between_rsa_and_payment")[F + "remaining_gap"] == -200000
    # the "remaining" the rule uses is remainingAmount; total − real is shown beside it (OQ-4)
    calc = _decisions("within_and_calc_differs_from_remaining")
    assert (calc[F + "remaining_payment"], calc[F + "remaining_payment_calc"]) == (1000000, 1300000)
    # a missing number is unknown, never 0
    assert _decisions("payment_remaining_absent_cannot_compare")[F + "over"] == "unknown"
    assert _decisions("rsa_remaining_absent_is_unknown_not_zero")[F + "rem_match"] == "unknown"
    no_amount = _decisions("payment_amount_absent_names_the_rsa_amount")
    assert no_amount[F + "over"] == "unknown" and "thiếu số tiền của đợt phía RSA" in no_amount["run.error"]
    s01b = "outputs.s01b_order_facts.rows_derived.0."
    assert no_amount[s01b + "deposited_text"] == no_amount[s01b + "amount_rsa_text"] == "chưa có"
    assert _decisions("rsa_remaining_absent_is_unknown_not_zero")[F + "remaining_rsa_text"] == "chưa có"


def test_every_stop_is_one_reason_and_makes_no_call_after_it():
    """R-5 / R-12 / R-13: a stop says ONE sentence (no ' · ' join) and the calls after it are 0;
    a stop before the order read makes no aegis call at all."""
    aegis_free = ("media_no_attachment_stops", "media_only_pdf_and_xlsx_stops",
                  "media_lookalike_names_stop", "no_monitor_makes_no_aegis_call",
                  "no_ticket_code_makes_no_aegis_call", "media_then_monitor_then_code_one_reason_only")
    after_order = ("order_not_found_degrades", "order_without_payment_codes_degrades",
                   "two_codes_without_payment_code_lists_both", "single_code_already_paid_is_not_the_round",
                   "typed_code_of_another_order_degrades", "all_codes_canceled_stops",
                   "canceled_and_paid_names_only_the_paid_code", "code_without_a_status_is_never_picked",
                   "status_outside_the_enum_blocks_the_pick_of_its_sibling",
                   "several_live_codes_list_only_the_live_ones", "typed_canceled_code_stops_with_its_own_reason")
    pay = "calls.lc-payment-read.getPaymentHistory"
    vac = "calls.vac-order-read.getVaccineOrderByTicket"
    for cid in aegis_free + after_order:
        d = _decisions(cid)
        assert d["run.status"] == "degraded" and d["run.error"] and " · " not in d["run.error"], cid
        assert d[pay] == 0, cid
        assert d[vac] == (0 if cid in aegis_free else 1), cid
    assert "PC-MOCK-1131, PC-MOCK-1132" in _decisions("two_codes_without_payment_code_lists_both")["run.error"]
    # a typed code must be a code of THIS order (review P2-2); a code the gateway does not know
    # is its own stop, after the one payment read, not amount_unknown (review P3-4)
    other = _decisions("typed_code_of_another_order_degrades")
    assert other["run.error"] == ("Mã thanh toán PC-MOCK-1109 không thuộc đơn VAC-MOCK-1101 "
                                  "tại thời điểm chạy lượt — AMS kiểm lại mã rồi chạy lại.")
    gateway = _decisions("code_unknown_to_the_payment_gateway_degrades")
    assert gateway[pay] == 1 and gateway["steps.s03a_detect.status"] == "skipped"
    assert gateway["run.error"].startswith("Không tìm thấy mã thanh toán PC-MOCK-1111 trên cổng thanh toán")
    assert " · " not in gateway["run.error"] and "amount_unknown" not in str(gateway)
    # the first missing thing wins: image/clip, then Monitor, then the ticket code (AD-12)
    assert _decisions("media_then_monitor_then_code_one_reason_only")["run.error"].startswith(
        "Ticket chưa có ảnh/clip")


def test_a_canceled_code_is_never_the_round_and_the_status_meaning_has_one_source():
    """#2097: VAC-MOCK-1112 = a canceled code (2) + an open one (1) ⇒ the run picks the open one
    untyped and concludes as 1101 does; the meaning of paymentStatus is ONE derivation."""
    s01b = "outputs.s01b_order_facts.rows_derived.0."
    canceled = _decisions("canceled_code_is_never_the_round")
    boundary = _decisions("equal_boundary_is_within_not_an_error")
    assert (canceled[s01b + "pick"], canceled[s01b + "payment_code"]) == (1, "PC-MOCK-1122")
    assert canceled[D + "check_id"] == boundary[D + "check_id"] == "within_remaining"
    assert {k: v for k, v in canceled.items() if k != s01b + "payment_code"} == {
        k: v for k, v in boundary.items() if k != s01b + "payment_code"}
    derivations = [d["as"] for d in _steps()[FOLD]["params"]["derivations"]]
    assert derivations.count("status_roles") == 1 and "paid_status" not in derivations
    roles = next(d for d in _steps()[FOLD]["params"]["derivations"] if d["as"] == "status_roles")
    assert ast.literal_eval(roles["expr"]) == {"1": "open", "2": "canceled", "4": "paid"}


def test_the_pick_never_passes_a_doubt_and_never_lists_a_canceled_code():
    """#2097 round 2: only role ``open`` is auto-picked; a status outside 1/2/4 (3, absent) is a
    live candidate that blocks the pick and is NAMED with its value; a canceled code is never
    listed as a candidate, and a typed canceled code stops with its own reason."""
    s01b = "outputs.s01b_order_facts.rows_derived.0."
    for cid in ("all_codes_canceled_stops", "canceled_and_paid_names_only_the_paid_code",
                "code_without_a_status_is_never_picked", "status_outside_the_enum_blocks_the_pick_of_its_sibling",
                "several_live_codes_list_only_the_live_ones", "typed_canceled_code_stops_with_its_own_reason"):
        d = _decisions(cid)
        assert (d[s01b + "pick"], d[s01b + "pay_items"]) == (0, []), cid
    err = {cid: _decisions(cid)["run.error"] for cid in _cases(INC11)
           if "run.error" in _decisions(cid)}
    assert "tất cả đã huỷ" in err["all_codes_canceled_stops"]
    paid_only = err["canceled_and_paid_names_only_the_paid_code"]
    assert "PC-MOCK-1144" in paid_only and "PC-MOCK-1143" not in paid_only
    assert "PC-MOCK-1145 (không có trạng thái)" in err["code_without_a_status_is_never_picked"]
    sibling = err["status_outside_the_enum_blocks_the_pick_of_its_sibling"]
    assert "PC-MOCK-1147 (3)" in sibling and "không tự chọn mã" in sibling
    live = err["several_live_codes_list_only_the_live_ones"]
    assert "PC-MOCK-1149, PC-MOCK-1150" in live and "PC-MOCK-1148" not in live
    assert err["typed_canceled_code_stops_with_its_own_reason"].startswith(
        "Mã thanh toán PC-MOCK-1121 của đơn VAC-MOCK-1112 đã huỷ")


def test_a_conclusion_without_a_pl_says_so_and_a_pl_hands_over_but_never_amount_unknown():
    no_pl = _decisions("equal_boundary_is_within_not_an_error")
    assert no_pl["steps.s03c_handoff.status"] == "skipped"
    assert no_pl["run.error"].startswith("Chưa có PL cho kết luận within_remaining")
    done = _decisions("handoff_with_pl_succeeds")
    assert (done["run.status"], done["outputs.s03c_handoff.target_workflow"]) == (
        "succeeded", "wf_ams_w1_02")
    unknown = _decisions("amount_unknown_is_never_handed_over_even_with_a_pl")
    assert unknown["steps.s03c_handoff.status"] == "skipped" and unknown["run.status"] == "degraded"
    assert "thiếu số còn lại phía cổng thanh toán" in unknown["run.error"]


# ── red-on-revert of the golden ───────────────────────────────────────────────────────────────────


def _golden_failures(tmp_path, mutate) -> tuple[int, set[str]]:
    pack = _pack()
    mutate(_steps(pack))
    code, scores, _ = run_golden(GOLDEN / f"{INC11}.jsonl", tmp_path,
                                 compile_workflows(pack, TENANT), tenant=TENANT)
    return code, {c["id"] for c in scores["cases"] if not c["strict"]}


def _no_go_guard(steps: dict) -> None:
    """Reverted: the order fold no longer waits for ``go`` and an order."""
    steps[FOLD].pop("guard")


def _greater_or_equal(steps: dict) -> None:
    """Reverted: the Pay_Core condition ``amount > remaining`` read as ``>=``."""
    for d in steps[FACTS]["params"]["derivations"]:
        if d["as"] == "over":
            assert "col['amount_rsa'] > col['remaining_payment']" in d["expr"]
            d["expr"] = d["expr"].replace("col['amount_rsa'] > col['remaining_payment']",
                                          "col['amount_rsa'] >= col['remaining_payment']")


def _typed_code_unchecked(steps: dict) -> None:
    """Reverted: a typed payment_code is taken whatever the order says."""
    for d in steps[FOLD]["params"]["derivations"]:
        if d["as"] == "typed_ok":
            d["expr"] = "1 if col['typed_code'] != '' else 0"


def _no_pick_check(steps: dict) -> None:
    """Reverted: the payment read no longer waits for a chosen code."""
    steps[FACTS].pop("guard")


def _status_roles(expr: str):
    def mutate(steps: dict) -> None:
        for d in steps[FOLD]["params"]["derivations"]:
            if d["as"] == "status_roles":
                d["expr"] = expr
    return mutate


def _replace_in(derivation: str, old: str, new: str):
    def mutate(steps: dict) -> None:
        for d in steps[FOLD]["params"]["derivations"]:
            if d["as"] == derivation:
                assert old in d["expr"], (derivation, old)
                d["expr"] = d["expr"].replace(old, new)
    return mutate


#: each branch of the pick broken once: an unknown status read as open · the all-canceled stop gone ·
#: the paid stop naming every code · a typed canceled code accepted · the several-codes stop listing
#: the canceled ones · the unknown-status stop gone
_unknown_is_open = _replace_in("pay_rows", "'unknown')", "'open')")
_no_all_canceled_stop = _replace_in("pick_reason", "len(col['live_codes']) == 0", "1 == 0")
_paid_stop_names_all = _replace_in("pick_reason", "' chỉ có mã thanh toán ' + col['live_text']",
                                   "' chỉ có mã thanh toán ' + col['codes_text']")
_typed_canceled_accepted = _replace_in("typed_ok", " and col['typed_code'] not in col['canceled_codes']", "")
_several_stop_lists_all = _replace_in("pick_reason", "' mã thanh toán (' + col['live_text']",
                                      "' mã thanh toán (' + col['codes_text']")
_no_unknown_stop = _replace_in("pick_reason", "col['unknown_text'] != ''", "1 == 0")

#: the 2.0.0 reading (2 = paid, no canceled) and each half of the real meaning dropped
_was_two_is_paid = _status_roles("{'1': 'open', '2': 'paid'}")
_canceled_unknown = _status_roles("{'1': 'open', '4': 'paid'}")
_paid_unknown = _status_roles("{'1': 'open', '2': 'canceled'}")


@pytest.mark.parametrize(("mutate", "red"), [
    (_no_go_guard, {"media_no_attachment_stops", "no_monitor_makes_no_aegis_call",
                    "no_ticket_code_makes_no_aegis_call"}),
    (_greater_or_equal, {"equal_boundary_is_within_not_an_error", "within_and_calc_differs_from_remaining"}),
    (_typed_code_unchecked, {"typed_code_of_another_order_degrades"}),
    (_no_pick_check, {"two_codes_without_payment_code_lists_both",
                      "single_code_already_paid_is_not_the_round"}),
    (_was_two_is_paid, {"canceled_code_is_never_the_round", "single_code_already_paid_is_not_the_round"}),
    (_canceled_unknown, {"canceled_code_is_never_the_round"}),
    (_paid_unknown, {"single_code_already_paid_is_not_the_round"}),
    (_unknown_is_open, {"code_without_a_status_is_never_picked",
                        "status_outside_the_enum_blocks_the_pick_of_its_sibling"}),
    (_no_all_canceled_stop, {"all_codes_canceled_stops"}),
    (_paid_stop_names_all, {"canceled_and_paid_names_only_the_paid_code"}),
    (_typed_canceled_accepted, {"typed_canceled_code_stops_with_its_own_reason"}),
    (_several_stop_lists_all, {"several_live_codes_list_only_the_live_ones"}),
    (_no_unknown_stop, {"code_without_a_status_is_never_picked",
                        "status_outside_the_enum_blocks_the_pick_of_its_sibling"}),
])
def test_the_golden_is_red_when_a_guard_or_the_comparison_is_reverted(tmp_path, mutate, red):
    code, failed = _golden_failures(tmp_path, mutate)
    assert code == 1
    assert red <= failed, failed
