"""#2523 (spec ams-use-case-contract R-10) — SR-23.2 reads RSA ICT and Promotion ICT as the ticket's Monitor.

E2E FADS-52699 (2026-11-27, automatic run, Monitor khaidd3): ``s01a_get_order_check_snapshot`` was
refused ("chưa đăng nhập hoặc PAT hết hiệu lực"): ``ict-order-read`` and ``ict-promotion-read`` are
``token_strategy: user`` (the RUNNER's SSO session) and an automatic run has none. Same fix as
INC-08.1 (#2349), SR-22.1 / SR-24.1, data only (offline, no DB):

* both servers are ``item_actor_sso`` in SR-23.2's definition only (server level stays ``user``
  for SR-02.1 and the chat);
* the order read and every CTKM read (both Promotion tools) is a ``for_each`` item that carries the
  ticket's ``monitor_email`` (``s00a_jira_get_issue.monitor_email``) as ``actor_from``;
* no Monitor on the ticket => an empty lookup (0 aegis calls).

Red when reverted: each test.
"""
from __future__ import annotations

import json
from pathlib import Path

from services.runtime.step_for_each import child_step
from services.tests.test_ams_2121_sr23_gapfix import _derive, _pack, _steps

WF = "wf_ams_sr_23_2"
FACTS, ORDER_FACTS = "s00b_ticket_facts", "s01b_order_facts"
ORDER_READ = "s01a_get_order_check_snapshot"
PROMO_READS = ("s02a_get_promotion_by_code", "s02b_get_promotion_rules_by_code")
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden" / f"{WF}.jsonl"
MON = "monitor.mau23@mock.example"


def _wf() -> dict:
    return next(w for w in _pack()["workflows"] if w["id"] == WF)


def test_both_aegis_servers_run_as_the_monitor_in_this_workflow_only():
    assert _wf()["definition"]["mcp_server_strategies"] == {
        "ict-order-read": "item_actor_sso", "ict-promotion-read": "item_actor_sso"}
    servers = {s["server_key"]: s for s in _pack()["mcp_servers"]}
    assert servers["ict-promotion-read"]["token_strategy"] == "user"  # SR-02.1 / chat unchanged
    others = {w["id"] for w in _pack()["workflows"] if w["id"] != WF and
              (w["definition"].get("mcp_server_strategies") or {}).get("ict-promotion-read")}
    assert others == set()


def test_every_aegis_read_is_a_for_each_item_acting_as_the_item_monitor():
    steps = _steps(WF)
    order = steps[ORDER_READ]["for_each"]
    assert order["actor_from"] == "${order.monitor_email}"
    assert order["over"] == f"${{{FACTS}.rows_derived.0.lookup}}"
    assert steps[ORDER_READ]["params"] == {"order_code": "${order.order_code}"}
    for sid in PROMO_READS:
        each = steps[sid]["for_each"]
        assert each["actor_from"] == "${promo.monitor_email}", sid
        assert each["over"] == f"${{{ORDER_FACTS}.rows_derived.0.promo_lookup}}", sid
        assert (each["as"], each["max_items"]) == ("promo", 5), sid
        assert steps[sid]["params"] == {"promotion_code": "${promo.promo_code}"}, sid


def test_the_order_lookup_carries_the_ticket_monitor_and_is_empty_without_one():
    assert _steps(WF)[FACTS]["inputs"]["rows"][0]["monitor_email"] == \
        "${s00a_jira_get_issue.monitor_email?}"
    row = {"code": "ICT-MOCK-0201", "text": "", "key": "", "input_codes": [], "goal": "",
           "req_present": [], "req_rules": [], "ticket_error": "", "monitor_email": MON}
    (got,) = _derive(WF, FACTS, [row])
    assert (got["has_monitor"], got["code_valid"]) == (1, 1)
    assert got["lookup"] == [{"order_code": "ICT-MOCK-0201", "monitor_email": MON}]
    for blank in ("", None):
        (none,) = _derive(WF, FACTS, [{**row, "monitor_email": blank}])
        assert (none["has_monitor"], none["lookup"]) == (0, []), blank


def test_each_read_is_stamped_with_the_monitor_as_the_acting_person():
    """The platform stamp (``child_step`` => ``inputs._item_actor_sub``) the hub's
    ``item_actor_sso`` reads: the Monitor of the item, never the run's owner."""
    steps = _steps(WF)
    order = {**steps[ORDER_READ], "inputs": {"step_id": ORDER_READ}}
    item = {"order_code": "ICT-MOCK-0201", "monitor_email": MON}
    assert child_step(order, 0, item)["inputs"]["_item_actor_sub"] == MON
    (facts,) = _derive(WF, ORDER_FACTS, [_order_facts_row()])
    assert facts["promo_lookup"] == [{"promo_code": "KM-MOCK-01", "monitor_email": MON}]
    for sid in PROMO_READS:
        step = {**steps[sid], "inputs": {"step_id": sid}}
        assert child_step(step, 0, facts["promo_lookup"][0])["inputs"]["_item_actor_sub"] == MON


def _order_facts_row() -> dict:
    return {"lookup": [{"order_code": "ICT-MOCK-0201", "monitor_email": MON}],
            "order_code": "ICT-MOCK-0201", "error": "", "found_code": "ICT-MOCK-0201",
            "order_status": "", "order_status_code": 3, "status_table": [], "created": "",
            "modified": "", "commit": "", "created_by": "", "promotions": [{"promotionCode": "KM-MOCK-01"}],
            "asked": [], "total_bill": 0, "err_labels": [], "source": "", "monitor_email": MON}


def test_every_golden_ticket_but_the_unread_ones_names_its_monitor():
    cases = [json.loads(x) for x in GOLDEN.read_text("utf-8").splitlines()[1:]]
    without = [c["id"] for c in cases for rec in (c["mock"].get("records") or {}).get("jira", [])
               if "monitor_email" not in rec["outputs"]["jira_get_issue"]]
    assert len(without) <= 1, without  # the one ticket the golden leaves without a Monitor
