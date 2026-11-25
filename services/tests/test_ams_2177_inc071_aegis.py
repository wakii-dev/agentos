"""#2177 (spec ams-inc-07-1-aegis) — INC-07.1 2.0.0: lỗi hoàn tất "Đơn hàng của bạn có đính kèm
danh sách voucher", checked ORDER BY ORDER (AMS sheet: hệ thống kiểm tra lần lượt), offline, no DB.

* Long Châu only, read-only; the ticket on the owner's Jira credential; every aegis lookup
  (``lc-rsa-order-read``, ``lc-loyalty-exchange-read``) as the ticket's Monitor
  (``item_actor_sso`` + ``for_each.actor_from``), up to 10 orders, an item error never stops the run.
* The order codes are read from the typed field AND the ticket text (23 digits, first-seen order,
  de-duplicated, capped by the step's data).
* A record's class comes from the step's DATA (``pending_status`` / ``used_status``), not from an
  expression constant; the rule table concludes EXACTLY once per reachable order fact.
* The ticket's PL is the first conclusion with a PL in the step's ``pl_rank`` (data), a typed PL
  wins; every branch hands over to WF-W1-02 (no WF-W1-04 step).

Red when reverted: each test below (the golden pins the run-level behaviour).
"""
from __future__ import annotations

import asyncio
import itertools
import json
import re
from pathlib import Path

import pandas as pd

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
W2 = PACKS / "ams-w2-order-payment-investigation.json"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
WF = "wf_ams_inc_07_1"
ORG_ID = "99001000000000000001"
STEPS = {
    "s00a_jira_get_issue": ("mcp_jira_jira_get_issue", "1.0.3"),
    "s00m_monitor_email": ("mcp_jira_jira_get_user_access", "1.0.2"),  # #2177 monitor chosen (#2218 pattern)
    "s00b_ticket_facts": ("column_derive", "1.0.1"),
    "s01a_get_order_history": ("mcp_lc_rsa_order_read_get_order_history", "1.0.0"),
    "s01b_order_facts": ("column_derive", "1.0.1"),
    "s02a_get_loyalty_exchanges_by_order_code": (
        "mcp_lc_loyalty_exchange_read_get_loyalty_exchanges_by_order_code", "1.0.0"),
    "s02b_exchange_facts": ("column_derive", "1.0.1"),
    "s02c_exchange_rows": ("column_derive", "1.0.1"),
    "s02d_exchange_evidence": ("table_evidence_image", "1.1.0"),
    "s03a_detect": ("rule_table_decision", "1.1.0"),
    "s03b_conclusion": ("table_lookup", "1.0.0"),
    "s03c_ticket_text": ("column_derive", "1.0.1"),
    "s03d_handoff": ("workflow_handoff", "1.3.0"),  # #2259: single_card + business_keys; #2239: item_version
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


def _fires(rules: list[dict], fact: dict) -> list[str]:
    from services.runtime.operations._conditions_vectorised import conditions_mask

    frame = pd.DataFrame([fact])
    return [r["id"] for r in rules
            if bool(conditions_mask(frame, r["conditions"], r.get("match") or "all").iloc[0])]


def test_long_chau_only_read_only_and_every_lookup_is_the_monitor_s():
    from services.runtime.workforce_seed import pack_v2

    pack = _pack()
    wf = _wf(pack)
    assert wf["version"] == "2.1.5" and wf["status"] == "published"  # 2.1.5: bỏ câu báo HOT (#2433); 2.1.4: team loyalty + gọn comment (#2427); 2.1.2: + voucher_code (handoff_only, #2414); #2177 monitor chosen; #2259 (single_card); #2239  # #2334/#2335: patch bump (ams_w2_conclusions 1.25.0, #2066)
    assert pack_v2.workflow_scope(pack, WF) == ["long_chau"]
    assert wf["definition"]["mcp_server_strategies"] == {
        "lc-loyalty-exchange-read": "item_actor_sso", "lc-rsa-order-read": "item_actor_sso"}
    steps = _steps()
    assert {sid: (s["skill_ref"]["skill_id"], s["skill_ref"]["version"]) for sid, s in steps.items()} == STEPS
    for sid in ("s01a_get_order_history", "s02a_get_loyalty_exchanges_by_order_code"):
        fe = steps[sid]["for_each"]
        assert fe["actor_from"] == "${lookup.monitor_email}", sid
        assert fe["max_items"] == 10 and fe["on_item_error"] == "continue", sid
    body = json.dumps(wf, ensure_ascii=False)
    for old in ("mcp_rsa_get_order", "mcp_promotion_get_voucher_status", "jira_get_attachment", "wf_ams_w1_04"):
        assert old not in body, old


def test_the_order_codes_are_read_in_turn_from_the_field_and_the_ticket():
    facts = _derive("s00b_ticket_facts", {
        "order_code": f"{ORG_ID}561, {ORG_ID}564", "order_codes_in": None, "summary": "Ticket mẫu", "monitor_email": "m@mock.example",
        "description": f"Các đơn: {ORG_ID}562; {ORG_ID}564 (trùng). Đơn {ORG_ID}5650 sai độ dài. Voucher lcp_mock1 lỗi",
        "max_orders": 2})
    assert facts["order_codes"] == [f"{ORG_ID}561", f"{ORG_ID}564"]  # first-seen order, capped by data
    assert facts["n_dropped"] == 1  # …562 is past the cap; the 24-digit token is not a code
    assert facts["voucher_codes"] == ["LCP_MOCK1"]
    assert facts["lookup"] == [{"order_code": c, "monitor_email": "m@mock.example"} for c in facts["order_codes"]]
    none = _derive("s00b_ticket_facts", {"order_code": "chưa có", "order_codes_in": None, "summary": "", "description": None,
                                         "monitor_email": "", "max_orders": 10})
    assert none["order_codes"] == [] and none["lookup"] == [] and none["has_monitor"] == 0


def test_the_class_of_a_voucher_is_the_step_s_data():
    row = _steps()["s02b_exchange_facts"]["inputs"]["rows"][0]
    assert row["pending_status"] == [2, 5] and row["used_status"] == [1] and row["incident_min"] == 3
    rec = {"seriesCode": "LCP_T", "status": 2, "statusName": "Unused", "isDeleted": False}
    base = {"orders": [{"order_code": "X", "found": 1, "failed": 0, "status": "4", "status_name": "Completed"}],
            "found_codes": ["X"], "ex_items": [{"items": [rec]}], "ex_report": [{"status": "succeeded"}],
            "incident_min": 3, "use_case": "INC-07.1", "project": "TADS"}
    pending = _derive("s02b_exchange_facts", {**base, "pending_status": [2, 5], "used_status": [1]})
    assert (pending["facts"][0]["n_pending"], pending["facts"][0]["n_used"]) == (1, 0)
    moved = _derive("s02b_exchange_facts", {**base, "pending_status": [5], "used_status": [1, 2]})
    assert (moved["facts"][0]["n_pending"], moved["facts"][0]["n_used"]) == (0, 1)


def test_the_rules_conclude_exactly_once_on_every_reachable_order_fact():
    rules = _steps()["s03a_detect"]["params"]["rules"]
    seen = set()
    for failed, found, n_ex, n_pend, n_used in itertools.product((0, 1), (0, 1), range(3), range(3), range(3)):
        if n_pend + n_used > n_ex or (not found and n_ex):
            continue
        fact = {"read_failed": failed, "order_found": found, "n_exchange": n_ex,
                "n_pending": n_pend, "n_used": n_used}
        fired = _fires(rules, fact)
        assert len(fired) == 1, (fact, fired)
        seen.update(fired)
    assert seen == {r["id"] for r in rules} == {
        "order_read_failed", "order_not_found", "pl_pl2_2", "pl_pl1", "no_active_exchange", "exchange_other"}
    reason = {r["id"]: r["reason"] for r in rules}
    assert reason["pl_pl2_2"].startswith("Bước 5") and reason["pl_pl1"].startswith("Bước 5")
    assert reason["order_not_found"].startswith("Bước 8") and reason["no_active_exchange"].startswith("Bước 8")


def _step_data() -> dict:
    """The constant data s03c carries in its own inputs (#2427: team / ask / group labels)."""
    row = _steps()["s03c_ticket_text"]["inputs"]["rows"][0]
    return {k: row[k] for k in ("team_by_pl", "team_names", "ask_by_conclusion", "group_labels")}


def test_the_table_rows_are_the_template_s_and_the_ticket_pl_follows_the_rank():
    table = next(t for t in _pack()["tables"] if t["name"] == "ams_w2_conclusions")
    assert {(r["conclusion"], r["pl"]) for r in table["rows"] if r["use_case"] == "INC-07.1"} == {
        ("pl_pl1", "PL1"), ("pl_pl2_2", "PL2.2")}
    assert _steps()["s03c_ticket_text"]["inputs"]["rows"][0]["pl_rank"] == ["pl_pl2_2", "pl_pl1"]
    mapped = [{"order_code": "A", "check_id": "pl_pl1", "pl": "PL1", "reason": "Bước 5: đã dùng"},
              {"order_code": "B", "check_id": "pl_pl2_2", "pl": "PL2.2", "reason": "Bước 5: treo"}]
    row = {"issue_key": "TADS-1", "issue_type": "Incident", "mapped": mapped, "n_orders": 2, "n_dropped": 0,
           "voucher_codes": [], "facts": [], "incident": 0, "n_voucher_orders": 2,
           "pl_rank": ["pl_pl2_2", "pl_pl1"], "pl_in": None, "evidence_ref": None,
           "evidence_filename": "voucher-evidence-r.png", **_step_data()}
    assert _derive("s03c_ticket_text", row)["handoff_pl"] == "PL2.2"
    assert _derive("s03c_ticket_text", {**row, "pl_in": "PL2.1"})["handoff_pl"] == "PL2.1"
    none = _derive("s03c_ticket_text", {**row, "mapped": [], "n_orders": 0})
    assert none["handoff_pl"] is None and none["ticket_note"].endswith("bị lỗi hoàn tất.")


# #2451: #2436 (941dd06d) renamed O -> ORG_ID but missed these uses (NameError)
def _ops_case(**over) -> dict:
    """TADS-67496 (vận hành 23/11): 2 đơn treo, 1 đã dùng, 1 không còn voucher, 3 đơn vướng."""
    codes = [f"{ORG_ID}{n}" for n in (601, 602, 603, 604)]
    ids = ["pl_pl2_2", "pl_pl2_2", "pl_pl1", "no_active_exchange"]
    pls = ["PL2.2", "PL2.2", "PL1", ""]
    vouchers = ["LCP_A đang treo (Unused)", "LCP_B đang treo (Unused)", "LCP_C đã dùng (Used)", ""]
    row = {"issue_key": "TADS-1", "issue_type": "Incident", "n_orders": 4, "n_dropped": 0, "voucher_codes": [],
           "mapped": [{"order_code": c, "check_id": i, "pl": p, "reason": "Bước 5: lý do dài"}
                      for c, i, p in zip(codes, ids, pls)],
           "facts": [{"order_code": c, "order_found": 1, "read_failed": 0, "vouchers": v}
                     for c, v in zip(codes, vouchers)],
           "incident": 1, "n_voucher_orders": 3, "pl_rank": ["pl_pl2_2", "pl_pl1"], "pl_in": None,
           "evidence_ref": None, "evidence_filename": "voucher-evidence-r.png", **_step_data()}
    return _derive("s03c_ticket_text", {**row, **over})


def test_pl2_2_hands_the_loyalty_team_so_w1_02_assigns_its_owner():
    """#2427: PL2.2 có 4 người phụ trách trong ams_assignee_by_pl ⇒ W1-02 chỉ gán khi biết đội;
    trước đây đội rỗng ⇒ Assignee giữ Monitor. Đỏ khi hoàn lại: handoff_team None."""
    out = _ops_case()
    assert (out["handoff_pl"], out["handoff_team"]) == ("PL2.2", "loyalty")
    assert _ops_case(pl_in="PL1.1")["handoff_team"] is None  # AMS đổi PL tay ⇒ không ép đội loyalty
    assert _ops_case(pl_in="PL2.2")["handoff_team"] == "loyalty"
    assert _ops_case(mapped=[])["handoff_team"] is None


def test_the_comment_is_one_line_per_result_and_one_ask():
    """#2427 (vận hành: comment đặc quá): gom đơn theo kết quả, không lặp «Bước 5: …» từng đơn."""
    lines = _ops_case()["ticket_note"].split("\n")
    assert lines == [
        "Kiểm 4 đơn:",
        f"- Voucher đổi điểm đang treo: {ORG_ID}601 (LCP_A), {ORG_ID}602 (LCP_B).",
        f"- Voucher đổi điểm đã dùng: {ORG_ID}603 (LCP_C).",
        f"- Không còn voucher đổi điểm: {ORG_ID}604.",
        "Chuyển PL2.2 — team Loyalty: nhờ clear voucher + hoàn điểm cho đơn có voucher đang treo."]
    assert "Bước 5" not in "\n".join(lines)
    assert "báo HOT" not in "\n".join(lines)  # #2433: vận hành bỏ câu nghi sự cố khỏi comment


def test_every_branch_hands_over_to_w1_02():
    hand = _steps()["s03d_handoff"]
    assert hand["params"]["target_workflow"] == "wf_ams_w1_02"
    assert hand["params"]["handoff_inputs"] == {
        "issue_key": "${issue_key}", "issue_type": "${s00a_jira_get_issue.issuetype || issue_type}",
        "project_key": "${project_key}",
        "ticket_note": "${s03c_ticket_text.rows_derived.0.ticket_note}",
        "evidence_files": "${s03c_ticket_text.rows_derived.0.evidence_files}",
        "pl": "${s03c_ticket_text.rows_derived.0.handoff_pl?}",
        "assignee": "${s03c_ticket_text.rows_derived.0.handoff_assignee?}",
        "assignee_team": "${s03c_ticket_text.rows_derived.0.handoff_team?}",
        "monitor": "${monitor}"}  # #2177: the Monitor the runner chose, not the ticket's
    assert hand["params"]["item_key"] == "${issue_key}:conclusion"


def test_the_golden_is_red_when_pending_vouchers_are_no_longer_pending(tmp_path):
    from services.tests._golden_fake_engine import compile_workflows, run_golden

    pack = _pack()
    step = next(s for s in _wf(pack)["definition"]["steps"] if s["id"] == "s02b_exchange_facts")
    step["inputs"]["rows"][0]["pending_status"] = []
    code, scores, _ = run_golden(GOLDEN / f"{WF}.jsonl", tmp_path,
                                 compile_workflows(pack, "long_chau"), tenant="long_chau")
    assert code == 1
    assert {"a_pending", "c_multi_lan_luot", "i_code_in_ticket"} <= {
        c["id"] for c in scores["cases"] if not c["strict"]}


def test_the_golden_cases_conclude_from_the_template_table():
    """Per order: pending voucher ⇒ pl_pl2_2, used ⇒ pl_pl1; only the manual-PL case types a PL
    (moved from test_s3_w2_golden.py, which keeps INC-07.1 1.x out)."""
    cases = [json.loads(line) for line in (GOLDEN / f"{WF}.jsonl").read_text("utf-8").splitlines()[1:]]
    got = {c["id"]: c["expect"]["decisions"].get("outputs.s03a_detect.decisions.0.check_id") for c in cases}
    assert got["a_pending"] == "pl_pl2_2" and got["b_used"] == "pl_pl1"
    assert got["c_multi_lan_luot"] == "pl_pl2_2" and got["h_manual_pl"] == "pl_pl1"
    assert [c["id"] for c in cases if "pl" in c["trigger"]["inputs"]] == ["h_manual_pl"]


def test_the_hand_off_sends_jira_s_issue_type_not_the_typed_text():
    """2.0.1: W1-02 takes issue_type from an enum (Incident / Support Request, case-sensitive); a person typing
    «INCIDENT» in the chat form broke the hand-off — Jira's own issuetype goes first."""
    from services.runtime.workforce_seed import pack_v2  # noqa: F401  (pack loads)

    pack = _pack()
    w102 = next(w for w in pack_w1()["workflows"] if w["id"] == "wf_ams_w1_02")
    enum = next(i for i in w102["definition"]["inputs"] if i["name"] == "issue_type")["values"]
    assert enum == ["Incident", "Support Request"]
    hand = _steps()["s03d_handoff"]["params"]["handoff_inputs"]
    assert hand["issue_type"] == "${s00a_jira_get_issue.issuetype || issue_type}"


def test_the_manual_pl_is_a_short_code_never_a_sentence():
    """2.0.1: the chat filled «PL (AMS chọn tay)» with the quoted error sentence; a typed PL wins over the table's,
    so the field only takes a short ASCII code."""
    pl = next(i for i in _wf()["definition"]["inputs"] if i["name"] == "pl")
    rx = re.compile(pl["pattern"])
    for ok in ("PL1", "PL1.1", "PL2.2", "ICT1", "PL1 : Payment", "Data"):
        assert rx.match(ok), ok
    for bad in ("Đơn hàng của bạn có đính kèm danh sách voucher", "PL2.2 vì voucher đang treo của đơn hàng"):
        assert not rx.match(bad), bad
    assert pl["x-agentos-pattern-reason"]


def pack_w1() -> dict:
    return json.loads((PACKS / "ams-w1-ticket-coordination.json").read_text("utf-8"))


def test_several_orders_come_from_the_list_field_the_single_field_and_the_ticket():
    """2.0.3: the chat form's order_code takes ONE code (generator pattern); several orders go in the list field
    order_codes (as INC-03.1 / INC-08.1). s00b merges single field + list + ticket text, first-seen order, no dupes."""
    ins = {i["name"]: i for i in _wf()["definition"]["inputs"]}
    assert ins["order_code"]["required"] is False
    assert ins["order_codes"]["type"] == "array" and ins["order_codes"]["required"] is False
    assert ins["order_codes"]["items"]["pattern"] == ins["order_code"]["pattern"]
    facts = _derive("s00b_ticket_facts", {
        "order_code": f"{ORG_ID}564", "order_codes_in": [f"{ORG_ID}561", f"{ORG_ID}564"], "summary": "Ticket mẫu",
        "description": f"Đơn {ORG_ID}562", "monitor_email": "m@mock.example", "max_orders": 10})
    assert facts["order_codes"] == [f"{ORG_ID}564", f"{ORG_ID}561", f"{ORG_ID}562"]
    empty = _derive("s00b_ticket_facts", {"order_code": None, "order_codes_in": None, "summary": "",
                                         "description": f"{ORG_ID}565", "monitor_email": "m@mock.example", "max_orders": 10})
    assert empty["order_codes"] == [f"{ORG_ID}565"]
