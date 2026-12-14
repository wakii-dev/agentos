"""INC-11.1 2.1.1 in the W2 pack (spec ams-inc-11-1-aegis T-4, R-4…R-8, R-12, R-13): the
Pay_Core.0090x check of one partial-payment round of a vaccination order, read-only, no model.

* R-13 / ADR-0103 — the order (vac-order-read) and the payment (lc-payment-read) are read as the
  ticket's MONITOR (``item_actor_sso``, a one-item ``for_each`` whose ``actor_from`` names the
  item's ``monitor_email``), the ticket on the OWNER's credential; both tools are L0 reads.
* R-4 / R-7 — the round amount is unknown until VAC confirms its source. The rules still
  compare known amounts using ``amount > remaining`` and keep differences exact to the đồng.
* R-5 — every stop is ONE reason and no later call.
* #2097 — ``orderPayments[].paymentStatus`` is the RSA VAC ``PaymentStatus``: 1 = open, 2 = canceled,
  4 = paid. ONE source (the s01b ``status_roles`` derivation): a canceled code is never the round, a
  sole paid code can be checked.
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
from services.tests._w2_inc032_doubles import doubles as _doubles
from services.tests.test_s3_w2_golden import GOLDEN, _cases, _pack, _run

INC11, TENANT = "wf_ams_inc_11_1", "long_chau"
MONITOR_SERVERS = {"vac-order-read", "lc-payment-read"}
ORDER, PAYMENT = "s01a_get_vaccine_order_by_ticket", "s02a_get_payment_history"
BY_CODE = "s01a2_get_vaccine_order_by_code"  # #2848: the read of a ticket without «mã phiếu khám»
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
    assert {s["inputs"]["server"] for s in calls.values()} == MONITOR_SERVERS | {"jira-requester-read", "jira-files"}
    for sid, step in calls.items():
        each = step.get("for_each") or {}
        if strategies.get(step["inputs"]["server"]) == "item_actor_sso":
            assert each.get("actor_from") == "${%s.monitor_email}" % each.get("as"), sid
            assert 1 <= each.get("max_items") <= 5, sid  # #3018: one item per order (≤ 5), each read as its Monitor
            assert actor_sub_of(step, items[sid]) == MONITOR, sid
        else:
            assert "actor_from" not in each and sid in ("s00a_jira_get_issue", "s02a_jira_get_attachment"), sid


def _the_items_of_a_real_run(tmp_path, monkeypatch) -> dict[str, dict]:
    """The item each Monitor read iterates over, as the pack's own steps build them."""
    _code, _scores, engine = run_golden(GOLDEN / f"{INC11}.jsonl", tmp_path,
                                        compile_workflows(_pack(), TENANT), tenant=TENANT, **_doubles(monkeypatch, INC11))  # #2927: an error picture is read
    index = list(_cases(INC11)).index("equal_boundary_is_within_not_an_error")
    outputs = list(engine.runs.values())[index]["outputs"]
    no_ticket = list(engine.runs.values())[list(_cases(INC11)).index("no_ticket_code_reads_the_order_by_code")]["outputs"]
    return {ORDER: outputs["s00b_ticket_facts"]["rows_derived"]["records"][0]["lookup"][0],
            BY_CODE: no_ticket["s00b_ticket_facts"]["rows_derived"]["records"][0]["lookup_code"][0],
            PAYMENT: outputs[FOLD]["rows_derived"]["records"][0]["pay_items"][0]}


def test_r13_the_order_and_the_payment_are_read_as_the_monitor_the_ticket_as_the_owner(tmp_path, monkeypatch):
    pack = _pack()
    definition = compiled_definition(pack, INC11)
    assert definition["mcp_server_strategies"] == {
        "vac-order-read": "item_actor_sso", "lc-payment-read": "item_actor_sso",
        "jira-requester-read": "skill_owner_secret", "jira-files": "skill_owner_secret"}  # #2700: images read as the owner
    servers = {s["server_key"]: s for s in pack["mcp_servers"]}
    # the pack default stays what every other W2 workflow inherits: only INC-11.1 overrides
    assert {servers[k]["token_strategy"] for k in MONITOR_SERVERS} == {"user"}
    assert servers["jira-requester-read"]["token_strategy"] == "runner_pat"
    assert servers["vac-order-read"]["allow_tools"] == ["getVaccineOrderByCode", "getVaccineOrderByTicket"]  # #2848
    others = [w["id"] for w in pack["workflows"] if w["id"] != INC11 and any(
        str(s.get("skill_ref", {}).get("skill_id", "")).startswith("mcp_vac_order_read_")
        for s in w["definition"]["steps"])]
    assert others == []  # nobody else reads the vaccination order
    _check_every_monitor_read_names_its_actor(definition, _the_items_of_a_real_run(tmp_path, monkeypatch))


def test_r13_both_monitor_tools_are_read_only_l0_the_only_thing_the_strategy_allows():
    """ADR-0103: ``item_actor_sso`` runs only an L0 READ (``mcp_item_actor_sso.ALLOWED_LEVEL``):
    the mock contract says read + L0 and the engine's level resolver (which the activation gate
    uses) comes out L0 for every call of the workflow."""
    for server, tool in (("vac-order-read", "getVaccineOrderByTicket"), ("vac-order-read", "getVaccineOrderByCode"),
                         ("lc-payment-read", "getPaymentHistory")):
        decl = _fixture_tool(server, tool)
        assert (decl["effects"], decl["delegation_level"]) == ("read", "L0"), (server, tool)
    definition = compiled_definition(_pack(), INC11)
    levels = mcp_step_levels(definition, tool_lookup=_fixture_tool)
    assert levels == {"s00a_jira_get_issue": "L0", "s02a_jira_get_attachment": "L0", ORDER: "L0", BY_CODE: "L0", PAYMENT: "L0"}
    assert {s["inputs"]["compiled_effects"] for s in definition["steps"]
            if s.get("activity") == "mcp_call"} == {"read"}
    assert all(s.get("type") != "approval" for s in definition["steps"])  # nothing to approve


@pytest.mark.parametrize("sid", [ORDER, BY_CODE, PAYMENT])
def test_r13_red_when_a_monitor_read_loses_its_actor(tmp_path, monkeypatch, sid):
    """Red-on-revert: without ``actor_from`` the call would carry nobody's session (the engine
    ends the run with a final error) — the check refuses it."""
    items = _the_items_of_a_real_run(tmp_path, monkeypatch)
    definition = compiled_definition(_pack(), INC11)
    step = next(s for s in definition["steps"] if s["id"] == sid)
    del step["for_each"]["actor_from"]
    with pytest.raises(AssertionError):
        _check_every_monitor_read_names_its_actor(definition, items)


# ── R-4 / R-5 / R-7: what the golden pins, kept honest outside the golden ─────────────────────────

D = "outputs.s03a_detect.decisions.0."
F = "outputs.s02b_payment_facts.rows_derived.0."
PAID_STATUS_CASE = "rsa_payment_status_keeps_amount_unknown"
AMOUNT_CLAUSE = "Số tiền của đợt (hệ thống bán hàng): chưa có"


def _decisions(cid: str) -> dict:
    return _cases(INC11)[cid]["expect"]["decisions"]


def test_unknown_amount_preserves_balance_details():
    got = {cid: _decisions(cid)[D + "check_id"] for cid in _cases(INC11)
           if D + "check_id" in _decisions(cid)}
    assert set(got.values()) == {"amount_unknown"}
    for cid in got:
        decision = _decisions(cid)
        assert (decision[F + "amount_rsa"], decision[F + "over"], decision[F + "over_by"]) == (
            None, "unknown", None)
    assert _decisions("exceeds_remaining_by_200000")[F + "remaining_gap"] == 500000 - 300000
    assert _decisions("remaining_differs_between_rsa_and_payment")[F + "remaining_gap"] == -200000
    # the "remaining" the rule uses is remainingAmount; total − real is shown beside it (OQ-4)
    calc = _decisions("within_and_calc_differs_from_remaining")
    assert (calc[F + "remaining_payment"], calc[F + "remaining_payment_calc"]) == (1000000, 1300000)
    # a missing number is unknown, never 0
    for cid in ("payment_remaining_absent_cannot_compare", "inconclusive_money_check_still_hands_off"):
        assert _decisions(cid)[F + "missing_text"] == (
            "số tiền của đợt phía hệ thống bán hàng và số còn lại phía cổng thanh toán")
    assert _decisions("rsa_remaining_absent_is_unknown_not_zero")[F + "rem_match"] == "unknown"
    no_amount = _decisions("payment_amount_absent_names_the_rsa_amount")
    assert no_amount[F + "over"] == "unknown"
    assert no_amount[F + "missing_text"] == "số tiền của đợt phía hệ thống bán hàng"
    s01b = "outputs.s01b_order_facts.rows_derived.0."
    assert no_amount[s01b + "deposited_text"] == no_amount[s01b + "amount_rsa_text"] == "chưa có"
    assert _decisions("rsa_remaining_absent_is_unknown_not_zero")[F + "remaining_rsa_text"] == "chưa có"


def test_every_stop_is_one_reason_and_makes_no_call_after_it():
    """R-5 / R-12 / R-13: a stop says ONE sentence (no ' · ' join) and the calls after it are 0;
    a stop before the order read makes no aegis call at all."""
    aegis_free = ("media_no_attachment_stops", "media_only_pdf_and_xlsx_stops",
                  "media_lookalike_names_stop", "no_monitor_makes_no_aegis_call",
                  "media_then_monitor_then_code_one_reason_only")  # #2848: no ticket code is no stop (reads by code)
    after_order = ("order_not_found_degrades", "order_without_payment_codes_degrades",
                   "two_codes_without_payment_code_lists_both",
                   "typed_code_of_another_order_degrades", "all_codes_canceled_stops",
                   "code_without_a_status_is_never_picked",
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
    # the first missing thing wins: image/clip, then Monitor (AD-12; #2848: the ticket code is no longer a stop)
    assert _decisions("media_then_monitor_then_code_one_reason_only")["run.error"].startswith(
        "Ticket chưa có ảnh/clip")


def test_a_canceled_code_is_never_the_round_and_the_status_meaning_has_one_source():
    """#2097: VAC-MOCK-1112 = a canceled code (2) + an open one (1) ⇒ the run picks the open one
    untyped and concludes as 1101 does; the meaning of paymentStatus is ONE derivation."""
    s01b = "outputs.s01b_order_facts.rows_derived.0."
    canceled = _decisions("canceled_code_is_never_the_round")
    boundary = _decisions("equal_boundary_is_within_not_an_error")
    assert (canceled[s01b + "pick"], canceled[s01b + "payment_code"]) == (1, "PC-MOCK-1122")
    assert canceled[D + "check_id"] == boundary[D + "check_id"] == "amount_unknown"
    assert canceled[F + "check_id"] == boundary[F + "check_id"] == "payment_not_recorded"
    derivations = [d["as"] for d in _steps()[FOLD]["params"]["derivations"]]
    assert derivations.count("status_roles") == 1 and "paid_status" not in derivations
    roles = next(d for d in _steps()[FOLD]["params"]["derivations"] if d["as"] == "status_roles")
    assert ast.literal_eval(roles["expr"]) == {"1": "open", "2": "canceled", "4": "paid"}


def test_the_pick_never_passes_a_doubt_and_never_lists_a_canceled_code():
    """#2097 round 2: one known, active code is auto-picked; a status outside 1/2/4 (3, absent) is a
    live candidate that blocks the pick and is NAMED with its value; a canceled code is never
    listed as a candidate, and a typed canceled code stops with its own reason."""
    s01b = "outputs.s01b_order_facts.rows_derived.0."
    for cid in ("all_codes_canceled_stops",
                "code_without_a_status_is_never_picked", "status_outside_the_enum_blocks_the_pick_of_its_sibling",
                "several_live_codes_list_only_the_live_ones", "typed_canceled_code_stops_with_its_own_reason"):
        d = _decisions(cid)
        assert (d[s01b + "pick"], d[s01b + "pay_items"]) == (0, []), cid
    err = {cid: _decisions(cid)["run.error"] for cid in _cases(INC11)
           if "run.error" in _decisions(cid)}
    assert "tất cả đã huỷ" in err["all_codes_canceled_stops"]
    paid_only = _decisions("canceled_code_leaves_the_paid_code_to_check")
    assert (paid_only[s01b + "pick"], paid_only[s01b + "payment_code"]) == (1, "PC-MOCK-1144")
    assert "PC-MOCK-1145 (không có trạng thái)" in err["code_without_a_status_is_never_picked"]
    sibling = err["status_outside_the_enum_blocks_the_pick_of_its_sibling"]
    assert "PC-MOCK-1147 (3)" in sibling and "không tự chọn mã" in sibling
    live = err["several_live_codes_list_only_the_live_ones"]
    assert "PC-MOCK-1149, PC-MOCK-1150" in live and "PC-MOCK-1148" not in live
    assert err["typed_canceled_code_stops_with_its_own_reason"].startswith(
        "Mã thanh toán PC-MOCK-1121 của đơn VAC-MOCK-1112 đã huỷ")


def test_vaccine_conclusion_hands_off_with_or_without_money_comparison():
    for cid in ("vaccine_conclusion_without_manual_pl", "inconclusive_money_check_still_hands_off"):
        decision = _decisions(cid)
        assert decision["run.status"] == "succeeded"
        assert decision["outputs.s03b_conclusion.rows_mapped.0.pl"] == "Vaccine"
        assert decision["outputs.s03c_handoff.target_workflow"] == "wf_ams_w1_02"
        assert decision["outputs.s03f_evidence.report.ref"] == {"$present": True}
    unknown = _decisions("inconclusive_money_check_still_hands_off")
    assert unknown[D + "check_id"] == "amount_unknown"
    assert unknown[F + "check_id"] == "payment_not_recorded"
    assert "Chưa đủ số" not in unknown["outputs.s03c_handoff.inputs.team_comment"]  # #2927: the short comment has no «Đối chiếu thêm»


# ── red-on-revert of the golden ───────────────────────────────────────────────────────────────────


def _golden_failures(tmp_path, monkeypatch, mutate) -> tuple[int, set[str]]:
    pack = _pack()
    mutate(_steps(pack))
    code, scores, _ = run_golden(GOLDEN / f"{INC11}.jsonl", tmp_path,
                                 compile_workflows(pack, TENANT), tenant=TENANT, **_doubles(monkeypatch, INC11))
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


def _compare_amount(pack, amount, gateway_remaining, rsa_remaining):
    """Supply a known amount directly to the shipped derive and decision skills."""
    from services.tests._golden_fake_engine import _interpret

    steps = {s["id"]: s for s in compiled_definition(pack, INC11)["steps"]}
    row = {
        "payment_code": "PC-MOCK-1101", "pay_found": "PC-MOCK-1101", "is_payment": False,
        "amount_rsa": amount, "amount_rsa_text": f"{amount} đ", "remaining_payment": gateway_remaining,
        "remaining_rsa": rsa_remaining,
        "remaining_rsa_text": "chưa có" if rsa_remaining is None else f"{rsa_remaining} đ",
        "pay_total": 1500000, "pay_real": 200000,
        # #3018: s02b reads one row per order from s02b0_pay_rows, which carries the order keys
        "use_case": "INC-11.1", "project": "VADS", "order_code": "VAC-MOCK-1101", "ticket_code": "",
    }
    facts, = _interpret(steps[FACTS]["config"]["skill_spec"], {"rows": [row]}, "rule-test", FACTS)[
        "rows_derived"]["records"]
    decision, = _interpret(steps[DETECT]["config"]["skill_spec"], {"facts": [facts]}, "rule-test", DETECT)[
        "decisions"]
    return decision["check_id"], facts["over_by"], facts["remaining_gap"]


EQUALITY_AMOUNTS = (500000, 1000000)


@pytest.mark.parametrize(("amount", "gateway_remaining", "rsa_remaining", "expected"), [
    (500000, 300000, 500000, ("exceeds_remaining", 200000, 200000)),
    (400000, 500000, 500000, ("within_remaining", None, 0)),
    (500000, 700000, 500000, ("remaining_mismatch", None, -200000)),
    (500000, 500000, None, ("remaining_unknown", None, None)),
    (500000, None, 500000, ("amount_unknown", None, None)),
])
def test_known_amount_runs_through_shipped_derive_and_rules(amount, gateway_remaining, rsa_remaining, expected):
    assert _compare_amount(_pack(), amount, gateway_remaining, rsa_remaining) == expected


@pytest.mark.parametrize("amount", EQUALITY_AMOUNTS)
def test_equal_amount_is_within_remaining(amount):
    assert _compare_amount(_pack(), amount, amount, amount) == ("within_remaining", None, 0)


@pytest.mark.parametrize("amount", EQUALITY_AMOUNTS)
def test_equal_amount_turns_red_when_comparison_is_inclusive(amount):
    pack = _pack()
    _greater_or_equal(_steps(pack))
    assert _compare_amount(pack, amount, amount, amount) == ("exceeds_remaining", 0, 0)


def _payment_status_used_as_amount(steps: dict) -> None:
    step = steps[FOLD]  # #3018: the fold reads one order row (``ord``) per order
    next(d for d in step["params"]["derivations"] if d["as"] == "amount_rsa")["expr"] = "map_value('payment', col['ord'])"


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
#: a typed canceled code accepted · the several-codes stop listing
#: the canceled ones · the unknown-status stop gone
_unknown_is_open = _replace_in("pay_rows", "'unknown')", "'open')")
_no_all_canceled_stop = _replace_in("pick_reason", "len(col['live_codes']) == 0", "1 == 0")
_typed_canceled_accepted = _replace_in("typed_ok", " and col['typed_code'] not in col['canceled_codes']", "")
_several_stop_lists_all = _replace_in("pick_reason", "' mã thanh toán (' + col['live_text']",
                                      "' mã thanh toán (' + col['codes_text']")
_no_unknown_stop = _replace_in("pick_reason", "col['unknown_text'] != ''", "1 == 0")

#: the 2.0.0 reading (2 = paid, no canceled) and each half of the real meaning dropped
_was_two_is_paid = _status_roles("{'1': 'open', '2': 'paid'}")
_canceled_unknown = _status_roles("{'1': 'open', '4': 'paid'}")
_paid_unknown = _status_roles("{'1': 'open', '2': 'canceled'}")


@pytest.mark.parametrize(("mutate", "red"), [
    (_no_go_guard, {"media_no_attachment_stops", "no_monitor_makes_no_aegis_call"}),
    (_payment_status_used_as_amount, {PAID_STATUS_CASE}),
    (_typed_code_unchecked, {"typed_code_of_another_order_degrades"}),
    (_no_pick_check, {"two_codes_without_payment_code_lists_both", "all_codes_canceled_stops"}),
    (_was_two_is_paid, {"canceled_code_is_never_the_round", "single_paid_code_is_checked"}),
    (_canceled_unknown, {"canceled_code_is_never_the_round"}),
    (_paid_unknown, {"single_paid_code_is_checked"}),
    (_unknown_is_open, {"code_without_a_status_is_never_picked",
                        "status_outside_the_enum_blocks_the_pick_of_its_sibling"}),
    (_no_all_canceled_stop, {"all_codes_canceled_stops"}),
    (_typed_canceled_accepted, {"typed_canceled_code_stops_with_its_own_reason"}),
    (_several_stop_lists_all, {"several_live_codes_list_only_the_live_ones"}),
    (_no_unknown_stop, {"code_without_a_status_is_never_picked",
                        "status_outside_the_enum_blocks_the_pick_of_its_sibling"}),
])
def test_the_golden_is_red_when_a_guard_or_amount_binding_is_reverted(tmp_path, monkeypatch, mutate, red):
    code, failed = _golden_failures(tmp_path, monkeypatch, mutate)
    assert code == 1
    assert red <= failed, failed


def test_vaccine_conclusions_are_keyed_by_the_payment_flag():
    import json

    from services.runtime.specs.guard import eval_guard_tristate
    from services.tests.test_ams_2333_required_data import W2

    table = next(t for t in _pack()["tables"] if t["name"] == "ams_w2_conclusions")
    assert {(r["project"], r["conclusion"], r["pl"], r["team"]) for r in table["rows"]
            if r["use_case"] == "INC-11.1"} == {
        ("VADS", "payment_recorded", "Vaccine", "rsa_vaccine"),
        ("VADS", "payment_not_recorded", "Vaccine", "rsa_vaccine"),
    }
    overlay = json.loads((W2.parent / "authoring" / W2.name).read_text())
    authored = overlay["workflows"][INC11]
    assert authored["version"] == _workflow()["version"] == "2.12.0"
    assert authored["result_steps"] == _workflow()["definition"]["result_steps"]
    steps = _steps()
    assert all(value == steps[sid][key] for sid, step in authored["steps"].items()
               for key, value in step.items())
    lookup = steps["s03b_conclusion"]
    assert lookup["inputs"]["rows"] == "${s02b_payment_facts.rows_derived}"
    assert lookup["params"]["left_on"] == ["use_case", "project", "check_id"]
    handoff = steps["s03c_handoff"]
    inputs = handoff["params"]["handoff_inputs"]
    assert "confirmed" not in inputs and all(p.startswith("${") and p.endswith("}") for k, p in inputs.items() if k != "skip_narrative")
    assert inputs["evidence_ref"] == "${s03f_evidence.report.ref}"
    assert handoff["params"]["item_version"] == "${s00a_jira_get_issue.updated?}"
    state = {
        FACTS: {"rows_derived": [{"check_id": "payment_not_recorded", "over": "unknown"}]},
        "s03b_conclusion": {"rows_mapped": [{"pl": "Vaccine", "team": "rsa_vaccine"}]},
        "s03f_evidence": {"report": {"ref": "minio://evidence", "deliverables": [{"filename": "evidence.png"}]}},
        "s02c_payment_all": {"rows_derived": [{"all_ready": 1, "all_decided": 1}]},  # #3018: all orders decided
        "s03e2_ticket_comment": {"rows_derived": [{"all_concluded": 1}]},
    }
    assert eval_guard_tristate(handoff["guard"], state) is True
    del state["s03f_evidence"]["report"]["ref"]
    assert eval_guard_tristate(handoff["guard"], state) is False
    state[FACTS] = {"skipped": True}
    state["s02c_payment_all"] = {"skipped": True}
    state["s03e2_ticket_comment"] = {"skipped": True}
    for sid in ("s03b_conclusion", "s03e_ticket_text", "s03e2_ticket_comment", "s03f_evidence", "s03c_handoff"):
        assert eval_guard_tristate(steps[sid]["guard"], state) is False


def _run_vaccine_case(case_id, monkeypatch):
    from services.runtime.ai.eval.workflow_golden_data import load_golden
    from services.tests._golden_fake_engine import GoldenEngine, GoldenMocks

    golden = load_golden(GOLDEN / f"{INC11}.jsonl")
    case = next(c for c in golden.cases if c["id"] == case_id)
    mocks = GoldenMocks(golden.config["mock_servers"])
    for server, records in case["mock"]["records"].items():
        mocks.state(server).seed_records(records)
    engine = GoldenEngine(compile_workflows(_pack(), TENANT), mocks, tenant=TENANT, **_doubles(monkeypatch, INC11))  # #2927: an error picture is read
    run_id = engine._start({"workflow_id": f"{INC11}.{TENANT}", "inputs": case["trigger"]["inputs"]},
                           "finance.lead").json()["run_id"]
    return engine.runs[run_id]


@pytest.mark.parametrize(("case_id", "payment_status", "selected_code", "is_paid", "payment_check"), [
    (PAID_STATUS_CASE, 4, "PC-MOCK-1102", True, "payment_recorded"),
    ("equal_boundary_is_within_not_an_error", 1, "PC-MOCK-1101", False, "payment_not_recorded"),
], ids=["paid", "pending"])
def test_rsa_payment_status_keeps_amount_unknown(monkeypatch, case_id, payment_status, selected_code,
                                                 is_paid, payment_check):
    from services.tests._golden_fake_engine import GoldenMocks

    if payment_status == 1:
        read = GoldenMocks.run

        def pending_order(self, server, tool, arguments, **kw):
            result = read(self, server, tool, arguments, **kw)
            return {**result, "payment": 1} if tool == "getVaccineOrderByTicket" else result

        monkeypatch.setattr(GoldenMocks, "run", pending_order)

    run = _run_vaccine_case(case_id, monkeypatch)
    assert run["status"] == "succeeded", run["error"]
    outputs = run["outputs"]
    order, = outputs[ORDER]["items"]
    assert order["payment"] == order["orderPayments"][0]["paymentStatus"] == payment_status
    fold, = outputs[FOLD]["rows_derived"]["records"]
    assert fold["payment_code"] == selected_code
    facts, = outputs[FACTS]["rows_derived"]["records"]
    assert facts["is_payment"] is is_paid and facts["check_id"] == payment_check
    assert facts["amount_rsa"] is None and facts["over_by"] is None and facts["over"] == "unknown"
    decision, = outputs[DETECT]["decisions"]
    assert decision["check_id"] == "amount_unknown"
    assert outputs["s03f_evidence"]["report"]["ref"]
    handoff = outputs["s03c_handoff"]
    assert handoff["target_workflow"] == "wf_ams_w1_02"
    money = facts["money_text"]  # #2927: the money clause is on the AgentOS card (s02b), never in the short Jira comment
    amount_clause = money.split("Số tiền của đợt", 1)[1].split(";", 1)[0]
    assert f"{payment_status} đ" not in amount_clause
    assert "vượt" not in money and AMOUNT_CLAUSE in money
    assert "Số tiền" not in handoff["inputs"]["team_comment"]


def test_vaccine_handles_an_order_read_error_and_an_inconclusive_gateway(monkeypatch):
    from services.runtime.tools.mcp_client_hub import McpCallError
    from services.tests._golden_fake_engine import GoldenMocks

    read = GoldenMocks.run
    case_id = "equal_boundary_is_within_not_an_error"
    for value in ("order_read_error", None, "false"):
        def answer(self, server, tool, arguments, **kw):
            if value == "order_read_error" and tool == "getVaccineOrderByTicket":
                raise McpCallError("Không đọc được đơn")
            result = read(self, server, tool, arguments, **kw)
            return {**result, "isPayment": value} if tool == "getPaymentHistory" else result

        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(GoldenMocks, "run", answer)
            run = _run_vaccine_case(case_id, monkeypatch)
        assert run["status"] == "degraded", run["error"]
        assert "s03f_evidence" not in run["outputs"] and "s03c_handoff" not in run["outputs"]
        if value == "order_read_error":
            assert run["outputs"][ORDER]["failed"] == 1
            assert run["error"] == "Chưa đọc được đơn Vaccine từ hệ thống bán hàng. AMS kiểm tra và xử lý tiếp."
        else:
            facts = run["outputs"][FACTS]["rows_derived"]["records"][0]
            assert facts["check_id"] == "" and facts["is_payment_text"] == "Chưa rõ"


def test_vaccine_handoff_requires_a_saved_image(monkeypatch):
    from services.tests import _golden_fake_engine as fe

    stand_in = fe._stand_in_refs

    def without_image_ref(outputs, run_id, step_id, tenant):
        if step_id != "s03f_evidence":
            stand_in(outputs, run_id, step_id, tenant)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(fe, "_stand_in_refs", without_image_ref)
        run = _run_vaccine_case("equal_boundary_is_within_not_an_error", monkeypatch)
    assert run["status"] == "degraded"
    assert run["error"] == "Chưa lưu được ảnh kết quả kiểm tra thanh toán đơn Vaccine. AMS kiểm tra và xử lý tiếp."
    assert "s03c_handoff" not in run["outputs"]


def test_vaccine_checks_the_paid_code_when_the_other_code_is_canceled(monkeypatch):
    from services.tests._golden_fake_engine import GoldenMocks

    read = GoldenMocks.run

    def paid_answer(self, server, tool, arguments, **kw):
        if tool == "getPaymentHistory":
            assert arguments["paymentCode"] == "PC-MOCK-1144"
            return {"paymentCode": "PC-MOCK-1144", "isPayment": True, "remainingAmount": 0}
        return read(self, server, tool, arguments, **kw)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(GoldenMocks, "run", paid_answer)
        run = _run_vaccine_case("canceled_code_leaves_the_paid_code_to_check", monkeypatch)
    assert run["status"] == "succeeded", run["error"]
    assert "\nKết quả: Cổng thanh toán đã ghi nhận" in run["outputs"]["s03c_handoff"]["inputs"]["team_comment"]


def test_vaccine_evidence_and_one_comment_reach_the_existing_jira_workflow(monkeypatch):
    import copy
    import json

    from services.runtime.triggers.targets import check_declared_inputs
    from services.tests import test_s1_w1_pack as w1
    from services.tests._golden_fake_engine import GoldenEngine, GoldenMocks

    uc = _run_vaccine_case(PAID_STATUS_CASE, monkeypatch)
    assert uc["status"] == "succeeded", uc["error"]
    handoff = uc["outputs"]["s03c_handoff"]
    sent = handoff["inputs"]
    report = uc["outputs"]["s03f_evidence"]["report"]
    assert sent["evidence_ref"] == report["ref"]
    assert sent["evidence_filename"] == report["deliverables"][0]["filename"]
    assert sent["team_comment"] == _decisions(PAID_STATUS_CASE)["outputs.s03c_handoff.inputs.team_comment"]
    assert sent["issue_type_to"] == "Incident" and sent["skip_narrative"] is True
    assert not {"ticket_note", "reply_result", "reply_cause"} & set(sent)  # #2927: ONE comment, no W1-04 reply
    w1_02, w1_04 = f"wf_ams_w1_02.{TENANT}", f"wf_ams_w1_04.{TENANT}"
    definitions = compile_workflows(w1._pack(), TENANT)
    check_declared_inputs(definitions[w1_02].definition, sent)

    config, *cases = map(json.loads, (GOLDEN / "wf_ams_w1_02.jsonl").read_text().splitlines())
    case = next(c for c in cases if c["id"] == "no_conclusion_monitor_lane_2517")
    records = copy.deepcopy(case["mock"]["records"]["jira"])
    record = records[0]
    issue = record["outputs"]["jira_get_issue"]
    record["key"] = issue["key"] = sent["issue_key"]
    issue["issuetype"] = "Support Request"  # VADS-35295 / 35296: the requester logged a Support Request
    mocks = GoldenMocks(config["golden_config"]["mock_servers"])
    for server in ("jira", "jira-requester-read"):
        mocks.state(server).seed_records(records)
    engine = GoldenEngine(definitions, mocks, tenant=TENANT, model=w1._model)
    run_id = engine._start({"workflow_id": w1_02, "inputs": {
        **sent, "_handoff": {"parent_run_id": uc["run_id"]},
    }}, "finance.lead").json()["run_id"]
    run = engine.runs[run_id]
    (approval,) = run["approvals"]
    assert approval["step_id"] == "s05c_conclusion_approval"
    response = engine._decide(approval["approval_id"], {"status": "approved"}, "ams.approver")
    assert response.status_code == 200, response.text
    assert run["status"] == "succeeded", run["error"]
    comment, = [write["arguments"]["comment_body"] for write in mocks.state("jira-write").stats()["writes"]
                if write["tool"] == "jira-write.jira_add_comment"]
    assert comment == sent["team_comment"].replace("{assignee}", "[~AnhBLV1]")  # verbatim, ONE mention of the person W1-02 assigns
    assert comment.startswith("Dear anh/chị [~AnhBLV1],\nNhờ team dự án của anh/chị kiểm tra và xử lý giúp AMS case này ạ.\n")
    assert "Đối chiếu thêm" not in comment and AMOUNT_CLAUSE not in comment and "vượt" not in comment
    fields = run["outputs"]["s02e_transform"]["rows_derived"]["records"][0]["fields"]
    assert fields["issuetype"] == {"name": "Incident"}  # part A: Support Request → Incident, written by W1-02 after the approval
    assert fields["customfield_10530"] == [{"id": "31020"}] and fields["assignee"] == {"name": "AnhBLV1"}
    assert run["outputs"]["s06ka_jira_add_attachment"]["succeeded"] == 1
    attachment = run["outputs"]["s02d_evidence_check"]["rows_derived"]["records"][0]
    assert attachment["evidence_due"] == [{"ref": sent["evidence_ref"], "filename": sent["evidence_filename"]}]
    assert run["outputs"].get("s08k_reply_handoff") in (None, {}) or not run["outputs"]["s08k_reply_handoff"].get("succeeded")  # no W1-04 hand-off
    assert run["outputs"]["s07kc_jira_transition"]["succeeded"] == 1


def test_the_broken_golden_fails_only_on_the_verdict(tmp_path, monkeypatch):
    """#2701: the deliberately broken case is red for ONE reason, the verdict, never another field."""
    code, scores = _run(tmp_path, GOLDEN / f"{INC11}_broken.jsonl", TENANT,
                        **_doubles(monkeypatch, INC11))
    assert code == 1
    case, = scores["cases"]
    assert case["error"] is None
    assert [field["path"] for field in case["failed_fields"]] == [
        "outputs.s03a_detect.decisions.0.check_id"]
