"""#2055 (spec ams-inc-15-2-aegis) — INC-15.2 2.0.0 concludes from the order's ACTIVE
loyalty-exchange records, on the INC-15.1 1.4.2 frame (offline, no DB).

* R-1 / R-2 — inputs as INC-15.1; the ticket on the owner's Jira credential; every aegis lookup
  (4 lc-* servers incl. the new ``lc-loyalty-exchange-read``) as the ticket's Monitor
  (``item_actor_sso`` in ITS definition only, ``for_each`` + ``actor_from``).
* R-3 — the order is cancelled ⇔ ``orderStatus == 2``; ``totalVoucher`` / ``voucherSerials``
  never stop the flow (real CI: 0 / [] for an order paid with a loyalty voucher).
* R-4 — each record's class comes from the step's DATA (``booked_status`` / ``used_status`` of
  the ``s02b`` input row), not from an expression constant; the totals are ints.
* R-7 — the rule table concludes EXACTLY once on every reachable fact row.
* R-8 — ``ams_w2_conclusions`` 1.8.0 row INC-15.2 · points_booked · PL2.2 (assignee empty);
  every branch hands over to WF-W1-02 with ``monitor`` = the Monitor's code (#2067) and a
  null-safe note (#2068); no WF-W1-04 hand-off.

Red when reverted: each test below (the golden pins the run-level behaviour).
"""
from __future__ import annotations

import asyncio
import itertools
import json
from pathlib import Path

import pandas as pd
import pytest

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
W2 = PACKS / "ams-w2-order-payment-investigation.json"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
WF = "wf_ams_inc_15_2"
NEW = "lc-loyalty-exchange-read"
LC = (NEW, "lc-loyalty-point-read", "lc-rsa-order-customer-read", "lc-rsa-order-read")
TOOLS = {NEW: "getLoyaltyExchangesByOrderCode", "lc-loyalty-point-read": "getPointTransactionsByPhone",
         "lc-rsa-order-customer-read": "getOrderCustomer", "lc-rsa-order-read": "getOrderHistory"}
HAS = "s00b_ticket_facts.rows_derived.0.has_monitor == 1"
STEPS = {
    "s00a_jira_get_issue": ("mcp_jira_jira_get_issue", "1.0.3"),
    "s00b_ticket_facts": ("column_derive", "1.0.1"),
    "s01a_get_order_history": ("mcp_lc_rsa_order_read_get_order_history", "1.0.0"),
    "s01b_order_facts": ("column_derive", "1.0.1"),
    "s02a_get_loyalty_exchanges_by_order_code": (
        "mcp_lc_loyalty_exchange_read_get_loyalty_exchanges_by_order_code", "1.0.0"),
    "s02b_exchange_facts": ("column_derive", "1.0.1"),
    "s02c_exchange_rows": ("column_derive", "1.0.1"),
    "s02d_exchange_evidence": ("table_evidence_image", "1.1.0"),
    "s03a_get_order_customer": ("mcp_lc_rsa_order_customer_read_get_order_customer", "1.0.0"),
    "s03b_get_point_transactions_by_phone": (
        "mcp_lc_loyalty_point_read_get_point_transactions_by_phone", "1.0.0"),
    "s03c_points_ledger": ("table_unnest", "1.0.0"),
    "s03d_points_marks": ("column_derive", "1.0.1"),
    "s03e_points_rows": ("column_derive", "1.0.1"),
    "s03f_points_sorted": ("table_sort", "1.0.1"),
    "s03g_points_window": ("table_row_window", "1.0.0"),
    "s04a_detect": ("rule_table_decision", "1.1.0"),
    "s04b_conclusion": ("table_lookup", "1.0.0"),
    "s04c_points_evidence": ("table_evidence_image", "1.1.0"),
    "s04d_ticket_text": ("column_derive", "1.0.1"),
    "s04e_handoff": ("workflow_handoff", "1.3.0"),  # #2259: single_card + business_keys; #2239: item_version
}


def _pack() -> dict:
    return json.loads(W2.read_text("utf-8"))


def _wf(pack: dict | None = None) -> dict:
    return next(w for w in (pack or _pack())["workflows"] if w["id"] == WF)


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in _wf()["definition"]["steps"]}


def _derive(step_id: str, row: dict) -> dict:
    """The step's own derivations on ONE input row (the real column_derive op)."""
    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    params = _steps()[step_id]["params"]
    out = asyncio.run(derive_column.execute(params, pd.DataFrame([row]),
                                            OpContext(expr=ExprEngine())))
    return out.iloc[0].to_dict()


def _record(status: int, serial: str = "LCP_T1", **extra) -> dict:
    return {"seriesCode": serial, "status": status, "statusName": f"S{status}", "point": 1000,
            "price": 10000, "voucherName": "PHIẾU", "creationTime": "2026-11-01T02:06:00Z",
            "isDeleted": False, **extra}


def _exchange_facts(items: list[dict], **data) -> dict:
    row = _steps()["s02b_exchange_facts"]["inputs"]["rows"][0]
    return _derive("s02b_exchange_facts", {
        "order_code": "99001000000000000001561", "items": items,
        "booked_status": data.get("booked_status", row["booked_status"]),
        "used_status": data.get("used_status", row["used_status"])})


def test_servers_strategies_and_calls_are_the_monitor_s_on_five_servers():
    from services.runtime.workforce_seed import pack_v2
    from services.tests._golden_fake_engine import compiled_definition

    pack, wf = _pack(), _wf()
    assert pack_v2.workflow_scope(pack, WF) == ["long_chau"] and wf["version"] == "2.2.9"  # #2451: bumped by b179bf5c (INC-15.1/15.2 comment)
    servers = {s["server_key"]: s for s in pack["mcp_servers"]}
    new = servers[NEW]
    assert (new["transport"], new["token_strategy"], new["delegation_level"]) == \
        ("aegis", "user", "L0")
    assert new["allow_tools"] == [TOOLS[NEW]]
    assert new["base_url"] == f"http://mcp-mock-{NEW}.agentos.svc.cluster.local:8000/mcp/{NEW}"
    assert wf["definition"]["mcp_server_strategies"] == dict.fromkeys(LC, "item_actor_sso")
    calls = {(s["inputs"]["server"], s["inputs"]["tool"])
             for s in compiled_definition(pack, WF)["steps"] if s.get("activity") == "mcp_call"}
    assert calls == {*TOOLS.items(), ("jira", "jira_get_issue")}
    assert servers["jira"]["token_strategy"] == "skill_owner_secret"
    assert "outbound-fsell" not in servers  # INC-15.2 was its only reader
    assert not any("promotion" in s["skill_ref"]["skill_id"] for s in _steps().values())
    for sid, step in _steps().items():
        if step["skill_ref"]["skill_id"].startswith("mcp_lc_"):
            each = step["for_each"]
            assert each["actor_from"] == "${%s.monitor_email}" % each["as"], sid
            assert (each["over"], each["max_items"]) == \
                ("${s00b_ticket_facts.rows_derived.0.lookup}", 1), sid


def test_steps_skills_and_inputs():
    steps, wf = _steps(), _wf()
    assert {sid: (s["skill_ref"]["skill_id"], s["skill_ref"]["version"])
            for sid, s in steps.items()} == STEPS
    assert list(steps) == list(STEPS)  # s04f (→ W1-04) omitted
    assert "wf_ams_w1_04" not in json.dumps(wf)
    inputs = {i["name"]: i for i in wf["definition"]["inputs"]}
    assert inputs["issue_key"]["required"] and inputs["order_code"]["required"]
    assert inputs["customer_phone"]["required"] is False
    assert inputs["pl"]["required"] is False and inputs["pl"]["advanced"] is True
    for sid in ("s01b_order_facts", "s04a_detect", "s04b_conclusion"):
        assert steps[sid]["guard"] == HAS, sid
    case = steps["s01b_order_facts"]["degrade_when_skipped"]["cases"][0]
    assert "chưa có Monitor" in case["reason"] and "${order_code}" in case["reason"]


def test_the_order_is_never_gated_by_total_voucher_or_voucher_serials():
    """R-3 (red on revert of the Draft-1 gate): the real CI shape of a loyalty-voucher order —
    totalVoucher 0, voucherSerials [] — is still checked for exchange records."""
    text = json.dumps(_wf()["definition"], ensure_ascii=False)
    assert "totalVoucher" not in text and "voucherSerials" not in text
    facts = _derive("s01b_order_facts", {
        "order_code": "X", "found_code": "X", "status": 2, "status_name": "Cancelled",
        "timeline": [], "modified": "2026-11-01T03:30:00Z", "reason_cancel": "", "source": "s",
        "monitor_email": "m@x"})
    assert (facts["order_found"], facts["cancelled"], facts["check_exchange"]) == (1, 1, 1)
    guard = _steps()["s02a_get_loyalty_exchanges_by_order_code"]["guard"]
    assert guard == "s01b_order_facts.rows_derived.0.check_exchange == 1"


def test_the_class_of_a_record_is_the_step_s_data_not_an_expression_constant():
    row = _steps()["s02b_exchange_facts"]["inputs"]["rows"][0]
    assert (row["booked_status"], row["used_status"]) == ([2, 5], [1])
    for expr in (d["expr"] for d in _steps()["s02b_exchange_facts"]["params"]["derivations"]):
        assert "in (2" not in expr and "in [2" not in expr and "== 5" not in expr
    items = [_record(2, "A"), _record(5, "B"), _record(1, "C"), _record(3, "D"),
             _record(2, "E", isDeleted=True)]
    got = _exchange_facts(items)
    assert [r["klass"] for r in got["erows"]] == ["booked", "booked", "used", "other", "other"]
    assert {k: got[k] for k in ("n_exchange", "n_booked", "n_used", "n_other")} == \
        {"n_exchange": 5, "n_booked": 2, "n_used": 1, "n_other": 2}
    assert all(type(got[k]) is int for k in ("n_exchange", "n_booked", "n_used", "n_other"))
    changed = _exchange_facts(items, booked_status=[2], used_status=[1, 5])  # data changed
    assert [r["klass"] for r in changed["erows"]] == ["booked", "used", "used", "other", "other"]
    empty = _exchange_facts([])
    assert (empty["n_exchange"], empty["n_booked"], empty["has_exchange"]) == (0, 0, 0)
    assert "không còn voucher đổi điểm nào đang giữ điểm" in empty["exchange_sentence"]
    assert "đã trả điểm" not in empty["exchange_sentence"]


def _fires(rules: list[dict], fact: dict) -> list[str]:
    from services.runtime.operations._conditions_vectorised import conditions_mask

    frame = pd.DataFrame([fact])
    return [r["id"] for r in rules
            if bool(conditions_mask(frame, r["conditions"], r.get("match") or "all").iloc[0])]


def test_the_rules_conclude_exactly_once_on_every_reachable_fact_row():
    rules = _steps()["s04a_detect"]["params"]["rules"]
    seen = set()
    for found, cancelled, n_ex, n_booked in itertools.product((0, 1), (0, 1), range(4), range(4)):
        if n_booked > n_ex or (not (found and cancelled) and n_ex):
            continue  # the exchange is read only for a cancelled order (s02a guard)
        fact = {"order_found": found, "cancelled": cancelled if found else 0,
                "n_exchange": n_ex, "n_booked": n_booked}
        fired = _fires(rules, fact)
        assert len(fired) == 1, (fact, fired)
        seen.update(fired)
        if found and cancelled:
            want = ("points_booked" if n_booked else
                    "exchange_other" if n_ex else "no_active_exchange")
            assert fired == [want], fact
    assert seen == {r["id"] for r in rules} == {
        "order_not_found", "order_not_cancelled", "no_active_exchange", "points_booked",
        "exchange_other"}
    reason = {r["id"]: r["reason"] for r in rules}
    assert reason["points_booked"].startswith("Bước 5")
    assert reason["no_active_exchange"].startswith("Bước 8")
    assert "đã hoàn điểm" not in reason["no_active_exchange"]  # never claims points returned


def test_the_conclusion_row_and_the_hand_off_to_w1_02():
    table = next(t for t in _pack()["tables"] if t["name"] == "ams_w2_conclusions")
    assert table["version"] == "1.54.0"  # 1.48.0: INC-24.1 assigned_after_push (#2536); 1.38.0: INC-21.1 cột pl_classify_only, kết luận không lỗi PL Data (#2515); 1.37.0: INC-06.1 carrier_mismatch / carrier_match + PL1.1 team shipment (#2499); 1.36.0: SR-22.1 order_read team rsa_offline (#2485); 1.35.0: INC-19.1 epic TADS-2778 (#2484); 1.34.0: SR-22.1 every conclusion + reply_* (#2132); 1.17.0: + SR-22.1 order_read (#2132); 1.16.0: + SR-22.2 (#2090); 1.15.0: + SR-23.1 order_read (#2126); 1.10.0 added this row; 1.11.0 SR-22.3 R-12 (#2108); 1.12.0 + SR-23.3 (#2085); 1.13.0: + einvoice_not_compared, einvoice_issued_unchecked (review F-3 / F-4); 1.14.0: INC-21.1 not_in_boom_data / price_not_positive → PL Data, no team (#2120)
    assert [r for r in table["rows"] if r["use_case"] == "INC-15.2"] == [{
        "use_case": "INC-15.2", "project": "TADS", "conclusion": "points_booked", "pl": "PL2.2",
        "in_masterdata": True, "labels": [], "team": "loyalty", "priority": None, "assignee": "",
        "epic": "", "requester_reply_result": "", "requester_reply_cause": "",
        "pl_classify_only": False}]  # #2334 columns; #2515 pl_classify_only
    # #2451: team "loyalty" since #2138 (127f93f2); assignee_team #2297 (be614c3e),
    # team_comment b179bf5c
    hand = _steps()["s04e_handoff"]
    assert hand["params"]["target_workflow"] == "wf_ams_w1_02"
    assert hand["params"]["handoff_inputs"] == {
        "issue_key": "${issue_key}", "issue_type": "${issue_type}",
        "project_key": "${project_key}",
        "ticket_note": "${s04d_ticket_text.rows_derived.0.ticket_note}",
        "evidence_files": "${s04d_ticket_text.rows_derived.0.evidence_files}",
        "pl": "${s04d_ticket_text.rows_derived.0.handoff_pl?}",
        "assignee": "${s04d_ticket_text.rows_derived.0.handoff_assignee?}",
        "assignee_team": "${s04b_conclusion.rows_mapped.0.team?}",
        "team_comment": "${s04d_ticket_text.rows_derived.0.ticket_note}",
        "monitor": "${s00a_jira_get_issue.monitor_name?}"}  # the code, not the name (#2067)


@pytest.mark.parametrize(("pl_in", "pl"), [(None, "PL2.2"), ("PL2.1", "PL2.1")])
def test_an_empty_assignee_hands_over_the_pl_without_a_conclusion_line(pl_in, pl):
    """#2068: the table's assignee is "" ⇒ no assignee handed over; the PL still goes to
    the handoff, but the ticket note carries no conclusion line (BU expect, cell_text null-safe)."""
    note = _derive("s04d_ticket_text", {
        "issue_key": "TADS-1", "issue_type": "Incident", "order_code": "X",
        "check_id": "points_booked", "reason": "Bước 5: điểm bị book", "pl_row": "PL2.2",
        "assignee_row": "", "pl_in": pl_in, "order_sentence": "Đơn X.",
        "exchange_sentence": "Bản ghi.", "points_sentence": None, "exchange_ref": "minio://a",
        "points_ref": None, "exchange_filename": "exchange-evidence-r.png",
        "points_filename": "points-evidence-r.png"})
    assert note["handoff_pl"] == pl and note["handoff_assignee"] is None
    assert "Kết luận" not in note["ticket_note"] and "Chuyển PL" not in note["ticket_note"]
    assert note["evidence_files"] == [{"ref": "minio://a", "filename": "exchange-evidence-r.png"}]


def test_the_golden_is_red_when_booked_records_are_no_longer_booked(tmp_path):
    """Red on revert of the class data: with ``booked_status`` emptied, the booked cases no
    longer conclude points_booked (the golden exits 1)."""
    from services.tests._golden_fake_engine import compile_workflows, run_golden

    pack = _pack()
    step = next(s for s in _wf(pack)["definition"]["steps"] if s["id"] == "s02b_exchange_facts")
    step["inputs"]["rows"][0]["booked_status"] = []
    code, scores, _ = run_golden(GOLDEN / f"{WF}.jsonl", tmp_path,
                                 compile_workflows(pack, "long_chau"), tenant="long_chau")
    assert code == 1
    assert {"c_booked_unused", "g_booked_status5_empty_ledger"} <= {
        c["id"] for c in scores["cases"] if not c["strict"]}


def _ledger_vars(rows: int, total: int | None = None) -> dict:
    """A blackboard where the order has an exchange and the customer's ledger has ``rows`` lines
    (SYNTHETIC; the shape of getPointTransactionsByPhone: totalCount + items, each row with details)."""
    line = {"transactionCode": "T0000", "transactionDate": "2026-11-12T09:06:00+07:00",
            "transactionType": 1, "transactionSubType": 2, "transactionCodeType": 3,
            "transactionPoint": 100, "actualPoint": 100, "transactionAmount": 10000,
            "description": "Tích điểm đơn hàng mẫu", "shopCode": "99001", "fromSystem": "RSA",
            "actualExpiredDate": "2027-11-12", "details": [{"k": "v"}, {"k": "w"}]}
    return {"customer_phone": None,
            "s02b_exchange_facts": {"rows_derived": [{"has_exchange": 1}]},
            "s03a_get_order_customer": {"items": [{"phone": "090****171"}]},
            "s03b_get_point_transactions_by_phone": {"items": [{
                "totalCount": rows if total is None else total, "items": [dict(line)] * rows}]}}


def test_ledger_guards_stay_short_on_a_large_ledger_2109():
    """#2109: a guard inlines the value it names. Naming the ledger LIST made a 237-row CI ledger a
    184836-char expression (> MAX_EXPRESSION_LENGTH) ⇒ GUARD_UNEVALUABLE (run_464e59f088774923).
    Every ledger guard must evaluate (True) on a large ledger and be False on an empty one."""
    from services.runtime.specs.guard import guard_verdict

    ledger = {sid: s["guard"] for sid, s in _steps().items()
              if "s03b_get_point_transactions_by_phone" in str(s.get("guard") or "")}
    assert set(ledger) >= {"s03c_points_ledger", "s03d_points_marks", "s03f_points_sorted",
                           "s03g_points_window", "s04c_points_evidence"}, ledger
    for sid, guard in ledger.items():
        assert not guard.rstrip().endswith(".items"), (sid, guard)
        assert guard_verdict(guard, _ledger_vars(300)) == (True, None), sid
        assert guard_verdict(guard, _ledger_vars(0))[0] is False, sid
