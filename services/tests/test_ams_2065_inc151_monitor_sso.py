"""#2065 (spec ams-inc-15-1-monitor-sso) — INC-15.1 looks up aegis as the ticket's Monitor.

E2E TADS-66968 (2026-11-14): the automatic run (W1-01 → hand-off) read the ticket on the
owner's credential (#2057) and then failed on the first aegis lookup — ``token_strategy:
user`` needs the RUNNER's session and an automatic run has none. Same fix as INC-03.1
(ADR-0103), data only (offline, no DB):

* R-1 — W1 ``ams_use_case_fields`` has ``TADS · INC-15.1`` with ``monitor_only``: a ticket
  without a Monitor goes to WF-W1-02 first (the Monitor is picked on its card).
* R-2 — the 4 aegis servers of INC-15.1 are ``item_actor_sso`` in ITS definition only
  (server-level stays ``user`` for INC-08.1 / SR-02.1 / INC-21.1), and every call to them
  is a ``for_each`` whose ``actor_from`` reads the item's ``monitor_email`` — since #2218
  the email of the Monitor CHOSEN by the runner (``s00m_monitor_email``), never the
  ticket's (``test_ams_2218_inc151_monitor_chosen``).
* R-3 — no email for the chosen Monitor ⇒ an empty lookup list (0 calls) and a skipped,
  degrading ``s01b``; the conclusion steps do not run on empty facts (golden
  ``h_monitor_without_jira_email``).

Red when reverted: each test below.
"""
from __future__ import annotations

import json
from pathlib import Path

from services.tests._pack_step_params import effective_steps

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
W1 = PACKS / "ams-w1-ticket-coordination.json"
W2 = PACKS / "ams-w2-order-payment-investigation.json"
WF = "wf_ams_inc_15_1"
LC = ("lc-loyalty-point-read", "lc-rsa-order-customer-read", "lc-rsa-order-read",
      "lc-voucher-read")
HAS = "s00b_ticket_facts.rows_derived.0.has_monitor == 1"


def _load(path: Path) -> dict:
    return json.loads(path.read_text("utf-8"))


def _wf(pack: dict, wf_id: str) -> dict:
    return next(w for w in pack["workflows"] if w["id"] == wf_id)


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in effective_steps(_wf(_load(W2), WF)["definition"]["steps"])}


def _server(step: dict) -> str:
    skill = (step.get("skill_ref") or {}).get("skill_id", "")
    return next((s for s in LC if skill.startswith("mcp_" + s.replace("-", "_") + "_")), "")


def test_w1_gives_an_inc_15_1_ticket_its_monitor_first_like_inc_03_1():
    table = next(t for t in _load(W1)["tables"] if t["name"] == "ams_use_case_fields")
    rows = {(r["project"], r["use_case"]): r for r in table["rows"]}
    # #2218: INC-15.1 differs from INC-03.1 only by requiring an ams_monitors Monitor (OQ-7)
    assert rows[("TADS", "INC-15.1")] == {**rows[("TADS", "INC-03.1")], "use_case": "INC-15.1",
                                          "monitor_ams_required": True}
    assert rows[("TADS", "INC-15.1")]["monitor_only"] is True
    assert tuple(map(int, table["version"].split("."))) >= (1, 4, 0)


def test_every_aegis_lookup_runs_as_the_monitor_and_only_in_inc_15_1():
    pack = _load(W2)
    assert _wf(pack, WF)["definition"]["mcp_server_strategies"] == dict.fromkeys(
        LC, "item_actor_sso")
    as_monitor = {w["id"]: {k for k, v in (w["definition"].get("mcp_server_strategies")
                                           or {}).items() if v == "item_actor_sso"}
                  for w in pack["workflows"]}
    assert {k: v for k, v in as_monitor.items() if v} == {  # nobody else inherits it
        WF: set(LC), "wf_ams_inc_03_1": {"lc-payment-read", "lc-rsa-order-read"},
        # #2064 / #2055: INC-03.2 and INC-15.2 look up as the Monitor too (own test files)
        "wf_ams_inc_03_2": {"lc-payment-read", "lc-rsa-order-read", "lc-voucher-read"},
        "wf_ams_inc_15_2": {"lc-loyalty-exchange-read", *LC[:3]},
        # #2091 / #2077: INC-11.1 and SR-22.3 too (their own test files)
        "wf_ams_inc_11_1": {"lc-payment-read", "vac-order-read"},
        # #2108: SR-22.3 1.2.0 reads the e-invoice buyer as the Monitor too (R-10)
        "wf_ams_sr_22_3": {"lc-rsa-order-invoice-buyer-read", "lc-rsa-order-invoice-read",
                           "lc-rsa-order-read"},
        # #2132: SR-22.1 reads the order as the Monitor (test_ams_2132_sr221_pack)
        "wf_ams_sr_22_1": {"lc-rsa-order-read"},
        # #2171: INC-14.1 2.0.0 reads order + isPayment as the Monitor (test_ams_2171_inc141_aegis)
        "wf_ams_inc_14_1": {"lc-payment-read", "lc-rsa-order-read"},
        # #2349: INC-08.1 1.9.0 reads RSA ICT as the ticket's Monitor (test_ams_2349_inc081_monitor_sso)
        "wf_ams_inc_08_1": {"ict-order-read"},
        # #2395: INC-21.1 1.6.0 reads RSA ICT (In Bom, PIM, tồn kho) as the ticket's Monitor
        "wf_ams_inc_21_1": {"ict-boom-read"},
        # #2451: later aegis ports read as the Monitor too — INC-07.1 (#2177), INC-19.1 (#2219),
        # SR-24.1 (#2377), INC-06.1 (#2025)
        "wf_ams_inc_07_1": {"lc-loyalty-exchange-read", "lc-rsa-order-read"},
        "wf_ams_inc_19_1": {"lc-fund-report-read", "lc-refund-read", "lc-rsa-order-read"},
        "wf_ams_sr_24_1": {"lc-booking-read", "lc-inventory-read"},
        "wf_ams_inc_06_1": {"lc-carrier-status-read", "lc-delivery-read", "lc-rsa-order-read", "lc-shipment-read"},
        "wf_ams_sr_23_1": {"ict-order-read"}, "wf_ams_sr_23_2": {"ict-order-read", "ict-promotion-read"},
        "wf_ams_sr_23_3": {"ict-order-read", "ict-einvoice-read"},
        "wf_ams_sr_02_1_vac": {"vac-order-check-read"},
        "wf_ams_sr_02_2_vac": {"vac-order-check-read", "vac-promotion-read"},
        "wf_ams_sr_02_3_vac": {"vac-order-check-read", "lc-rsa-order-invoice-read"},  # #2088
        "wf_ams_inc_24_1": {"lc-rsa-order-read", "lc-rsa-ecom-assignment-read"},  # #2499: + carrier read
        # #2837: SR-03.1 reads the VAC order + reward rules / transactions as the Monitor
        "wf_ams_sr_03_1": {"vac-order-check-read", "vac-reward-rule-read", "vac-reward-transaction-read"},
        "wf_ams_sr_20_1": {"ict-order-read"}}  # #2756: SR-20.1 reads the ICT order as the Monitor
    servers = {s["server_key"]: s for s in pack["mcp_servers"]}
    assert {servers[k]["token_strategy"] for k in LC} == {"user"}  # INC-08.1, SR-02.1 …
    calls = {sid: s for sid, s in _steps().items() if _server(s)}
    assert set(map(_server, calls.values())) == set(LC)
    for sid, step in calls.items():
        each = step["for_each"]
        assert each["actor_from"] == "${%s.monitor_email}" % each["as"], sid


def test_the_monitor_is_the_chosen_monitor_read_on_the_owner_credential():
    """#2218: the lookups' Monitor is the one CHOSEN by the runner (input ``monitor``), its
    email read from Jira on the owner credential (``s00m``); the ticket's Monitor is unused."""
    steps = _steps()
    facts = steps["s00b_ticket_facts"]
    assert facts["depends_on"] == ["s00m_monitor_email", "s00n_order_codes"]  # #2297
    assert facts["inputs"]["rows"][0]["monitor_email"] == "${s00m_monitor_email.email?}"
    assert steps["s00m_monitor_email"]["params"] == {"username": "${monitor}"}
    lookup = {d["as"]: d["expr"] for d in facts["params"]["derivations"]}["lookup"]
    assert "for c in (col['codes'] or [])]" in lookup and "if col['has_monitor'] == 1 else []" in lookup  # #2297
    # #2297: every order of the ticket is read as the Monitor, each loop over its own per-order list
    over = {"s01a_get_order_history": "${s00b_ticket_facts.rows_derived.0.lookup}",
            "s03a_get_order_customer": "${s01c_order_plan.rows_derived.0.ledger_orders}",
            "s03b_get_point_transactions_by_phone": "${s03b_ledger_items.rows_derived.0.read_items}"}
    for sid, expected in over.items():
        assert (steps[sid]["for_each"]["over"], steps[sid]["for_each"]["max_items"]) == (expected, 5)
        assert steps[sid]["for_each"]["actor_from"] == "${lookup.monitor_email}"
    assert steps["s02a_get_voucher_by_series_code"]["for_each"]["over"] == \
        "${s01c_order_plan.rows_derived.0.serial_items}"


def test_no_monitor_degrades_and_never_concludes_on_empty_facts():
    steps = _steps()
    # #2297 review: the conclusion also waits until no order lookup failed (s01c n_lookup_failed)
    held = ("(s00c_requester_info.rows_derived.0.requester_ok == 0 or "
            "s01c_order_plan.rows_derived.0.n_lookup_failed == 0)")
    for sid in ("s04a_detect", "s04b_conclusion"):
        assert steps[sid]["guard"] == f"{HAS} and {held}", sid
    # #2213: the order facts also wait for the requester's four items (Bước 2.1 stop)
    assert steps["s01b_order_facts"]["guard"] == \
        f"s00c_requester_info.rows_derived.0.requester_ok == 1 and {HAS}"
    case = steps["s01b_order_facts"]["degrade_when_skipped"]["cases"][0]
    assert case["when"] == "s00b_ticket_facts.rows_derived.0.has_monitor != 1"
    assert "${monitor}" in case["reason"] and "${s00n_order_codes.rows_derived.0.codes_text}" in case["reason"]  # #2218, #2297
    assert "không có email" in case["reason"]


def test_w1_01_sends_a_monitorless_inc_15_1_ticket_to_w1_02_not_to_the_use_case():
    """R-1 on the routing itself (not only the table row): ``s07d_fields`` on the TADS ·
    INC-15.1 row ⇒ no Monitor ⇒ W1-02 (Monitor only, no PL/Assignee), never INC-15.1;
    a ticket that already has a Monitor goes straight to INC-15.1 (as INC-03.1, #2000)."""
    from services.tests.test_ams_w1_inc031_monitor_first import _fields, _guard
    from services.tests.test_ams_w1_inc031_monitor_first import _steps as _w1_steps

    steps = _w1_steps()
    route = "wf_ams_inc_15_1"
    nomon = _fields(use_case="INC-15.1", route=route, ticket_monitor="")
    assert (nomon["applies"], nomon["monitor"], nomon["monitor_only"]) == (1, "", True)
    assert (nomon["pl"], nomon["assignee"], nomon["assignee_from_monitor"]) == ("", "", False)
    vars_ = {"s07d_fields": {"rows_derived": [nomon]},
             "s07b_route": {"rows_mapped": [{"workflow_id": route}]},
             "s03_evaluator": {"verdict": {"blocked": 0}}}
    assert _guard(steps["s07e_fields_handoff"]["guard"], vars_) is True   # W1-02 first
    assert _guard(steps["s07c_action"]["guard"], vars_) is False          # not INC-15.1 yet
    # #2218 (OQ-7): a Monitor goes straight to INC-15.1 only when it is in ams_monitors
    team = [{"username": "monitor.mau15", "label": "monitor.mau15 - Mau"}]
    vars_["s07d_fields"] = {"rows_derived": [
        _fields(use_case="INC-15.1", route=route, ticket_monitor="monitor.mau15",
                ams_team=team, status="0. OPEN")]}  # #3260 R-15: an Open ticket
    # #2993 R-13: AMS Monitor + empty Assignee ⇒ W1-02 also sets Assignee = Monitor (was False)
    assert _guard(steps["s07e_fields_handoff"]["guard"], vars_) is True
    assert _guard(steps["s07c_action"]["guard"], vars_) is True


def test_the_hand_off_carries_the_chosen_monitor():
    """W1-02's card requires a Monitor: hand it the Monitor chosen for this run (#2218) — its
    username (W1-02 s04b calls jira_get_user_access with it), which W1-02 writes on the ticket."""
    handoff = _steps()["s04e_handoff"]["params"]["handoff_inputs"]
    assert handoff["monitor"] == "${monitor}"
