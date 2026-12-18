"""#2087 SR-02.2 VAC (VADS): the workflow ``wf_ams_sr_02_2_vac`` 1.0.0 (tenant long_chau), its second mock server, its conclusion rows and the
W1 lane that hands a vaccine promotion ticket over. Business is pack DATA: no platform code, no per-use-case branch.

Red when reverted (each behaviour has its own mutant below, run on the real golden cases): the date compared as a timestamp instead of
a day, the hour bound exclusive, a failed read taken for «not found», a code answered for another code taken for read, a lower-case
code in the tool path, a malformed KM read, the cap of five, codes only on the order driving the verdict, the order's promotions[]
read instead of promotionGroup[], «đạt» when nothing was compared, the W1-04 reply for more than the three allowed cases.
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from services.tests._golden_fake_engine import GoldenEngine, GoldenMocks, compile_workflows, run_golden
from services.tests.test_ams_2126_sr231_pack import _platform_evidence_filenames

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services/runtime/workforce_seed/packs"
W1, W2 = PACKS / "ams-w1-ticket-coordination.json", PACKS / "ams-w2-order-payment-investigation.json"
FRAGMENT = PACKS / "authoring/fragments/wf_ams_sr_02_2_vac.json"
GOLDEN = ROOT / "services/tests/fixtures/workflow_golden/wf_ams_sr_02_2_vac.jsonl"
LIVE = ROOT / "services/tests/fixtures/workflow_golden/files/vac_promotion_live_ci_2026_11_29.json"
WF, TENANT, VAC, VAC21 = "wf_ams_sr_02_2_vac", "long_chau", "SR-02.2-VAC", "SR-02.1-VAC"
ORDER_SERVER, PROMO_SERVER, PROMO_TOOL = "vac-order-check-read", "vac-promotion-read", "getVaccinePromotionByCode"
TECHNICAL = re.compile(r"aegis|mcp|\b[45]0[0-9]\b|run_[0-9a-f]|vac-order|vac-promotion|OMSAPI|Monitor có|getVaccine|http|chưa được phép|không có quyền|từ chối", re.I)
DET = "outputs.s03a_detect.decisions.0.check_id"
#: the only verdicts that go straight to W1-04 (review decision): the order and the requester's own code are not found
REPLY_ONLY = {"order_not_found", "promotion_not_found"}
SUGGESTIONS = {"applied_ok", "applied_config_differs", "not_on_order_reason", "not_on_order_unknown", "no_promo_on_order"}


def _load(path):
    return json.loads(path.read_text("utf-8"))


def _wf(pack, wid=WF):
    return next(w for w in pack["workflows"] if w["id"] == wid)


def _steps(wid=WF):
    return {s["id"]: s for s in _wf(_load(W2), wid)["definition"]["steps"]}


def _table(pack, name):
    return next(t for t in pack["tables"] if t["name"] == name)


def _cases():
    return {c["id"]: c for c in map(json.loads, GOLDEN.read_text("utf-8").splitlines()[1:])}


def _score(path, tmp, pack=None):
    definitions = compile_workflows(pack or _load(W2), TENANT)
    with _platform_evidence_filenames():
        return run_golden(path, Path(tmp), definitions, tenant=TENANT)[:2]


def _failing(pack, ids):
    """Ids of the golden cases that fail strictly on the (mutated) pack."""
    lines = GOLDEN.read_text("utf-8").splitlines()
    picked = [lines[0]] + [ln for ln in lines[1:] if json.loads(ln)["id"] in ids]
    assert len(picked) == len(ids) + 1, ids
    with TemporaryDirectory(dir=ROOT) as tmp:
        path = Path(tmp) / "g.jsonl"
        path.write_text("\n".join(picked) + "\n", "utf-8")
        _rc, scores = _score(path, Path(tmp) / "run", pack)
    return {c["id"] for c in scores["cases"] if not c["strict"]}


def _mutant(step_id, as_, old, new, *, rows_key=None):
    """The pack with ``old`` replaced by ``new`` in one derivation expression (the assert proves the mutation really changes it)."""
    pack = json.loads(W2.read_text("utf-8"))
    step = next(s for s in _wf(pack)["definition"]["steps"] if s["id"] == step_id)
    d = next(x for x in step["params"]["derivations"] if x["as"] == as_)
    assert old in d["expr"], (step_id, as_, old)
    d["expr"] = d["expr"].replace(old, new)
    return pack


# ------------------------------------------------------------------------------------------------ helpers for ticket-fact tests
def _engine_run(issue, order_code, pack=None):
    mocks = GoldenMocks({"jira-requester-read": "http://mcp-mock-jira-requester-read.agentos.svc.cluster.local:8000",
                         ORDER_SERVER: f"http://mcp-mock-{ORDER_SERVER}.agentos.svc.cluster.local:8000",
                         PROMO_SERVER: f"http://mcp-mock-{PROMO_SERVER}.agentos.svc.cluster.local:8000"})
    mocks.state("jira-requester-read").seed_records([{"key": issue["key"], "outputs": {"jira_get_issue": issue}}])
    engine = GoldenEngine(compile_workflows(pack or _load(W2), TENANT), mocks, tenant=TENANT)
    with _platform_evidence_filenames():
        r = engine._start({"workflow_id": f"{WF}.{TENANT}", "inputs": {"issue_key": issue["key"], "issue_type": "Support Request",
                                                                       "order_code": order_code, "project_key": "VADS"}}, "finance.lead")
    assert r.status_code == 200, r.text
    return engine.runs[r.json()["run_id"]]


def facts_of(summary, description, comments=None, pack=None, order="58002613731795850222234"):
    """The row of ``s00b_ticket_facts`` for a ticket (the workflow really runs on the fake engine)."""
    issue = {"attachments": [], "comments": comments or [], "description": description, "issuetype": "Support Request", "key": "VADS-97001", "labels": [],
             "links": [], "reporter": "sangpt19", "reporter_name": "sangpt19", "status": "Open", "summary": summary,
             "monitor": "monitor.mau", "monitor_email": "monitor.mau@mock.example", "monitor_name": "Monitor Mẫu"}
    run = _engine_run(issue, order, pack)
    table = run["outputs"]["s00b_ticket_facts"]["rows_derived"]
    return (table["records"] if isinstance(table, dict) else table)[0]


# ------------------------------------------------------------------------------------------------ the workflow
def test_the_finished_workflow_is_the_fragment_scoped_to_long_chau_and_nothing_else_was_bumped():
    pack, overlay = _load(W2), _load(PACKS / "authoring/ams-w2-order-payment-investigation.json")
    assert _load(FRAGMENT)["workflow"] == _wf(pack) and WF in overlay["include_workflows"]
    assert pack["deployment"]["workflow_tenants"][WF] == ["long_chau"] and f"workflow:{WF}" in pack["intent_labels"]
    assert pack["pack_version"] == overlay["pack"]["pack_version"] == "0.7.72" and _wf(pack)["version"] == "1.2.0"  # 0.7.70: #3089 R-24 (mã ngắn 5+7); #3069: SR-02.1 VAC
    assert _wf(pack)["source_ref"] == "AMS-Top20-v02!Worker-Workflow-Skill:SR-02.2" and _wf(pack)["golden"].endswith("wf_ams_sr_02_2_vac.jsonl")
    # the workflows whose content this change did not touch keep their version (no rerun of concluded tickets)
    assert {w["id"]: w["version"] for w in pack["workflows"] if w["id"] in ("wf_ams_sr_02_1", "wf_ams_sr_02_1_vac", "wf_ams_sr_22_2", "wf_ams_sr_23_3", "wf_ams_inc_11_1", "wf_ams_inc_15_1")} == {
        "wf_ams_sr_02_1": "2.1.5", "wf_ams_sr_02_1_vac": "1.4.0", "wf_ams_sr_22_2": "1.4.0", "wf_ams_sr_23_3": "1.4.0", "wf_ams_inc_11_1": "2.14.0", "wf_ams_inc_15_1": "1.11.8"}
    assert _table(pack, "ams_w2_conclusions")["version"] == "1.67.0"
    assert _wf(pack, "wf_ams_sr_22_2")["id"] and pack["deployment"]["workflow_tenants"]["wf_ams_sr_22_2"] == ["long_chau"]


def test_the_chat_intent_names_the_vaccine_chain_and_is_disjoint_from_the_other_workflows_of_the_same_words():
    pack = _load(W2)
    mine = _wf(pack)["intent"]
    assert len(set(mine["examples"])) >= 8 and all(re.search(r"tiêm chủng|vắc xin|vaccine|VADS", e, re.I) for e in mine["examples"])
    assert not any(re.search(r"đơn thuốc|nhà thuốc", e, re.I) for e in mine["examples"])
    for other in ("wf_ams_sr_22_1", "wf_ams_sr_22_2", "wf_ams_sr_02_1_vac"):  # SR-22.2 shares «Check thông tin khuyến mãi»; 02.1 VAC is the same chain
        theirs = _wf(pack, other)["intent"]
        assert not set(mine["examples"]) & (set(theirs["examples"]) | set(theirs["negative_examples"])), other
        assert not set(theirs["examples"]) & set(mine["negative_examples"]), other
    assert not set(mine["examples"]) & set(mine["negative_examples"])


def test_the_order_is_read_once_then_each_code_as_the_monitor_in_a_loop_capped_at_five():
    pack, definition = _load(W2), _wf(_load(W2))["definition"]
    assert definition["mcp_server_strategies"] == {"jira-requester-read": "skill_owner_secret", ORDER_SERVER: "item_actor_sso", PROMO_SERVER: "item_actor_sso"}
    servers = {s["server_key"]: s for s in pack["mcp_servers"]}
    assert (servers[PROMO_SERVER]["allow_tools"], servers[PROMO_SERVER]["token_strategy"], servers[PROMO_SERVER]["transport"], servers[PROMO_SERVER]["delegation_level"]) == ([PROMO_TOOL], "user", "aegis", "L0")
    reads = [s["skill_ref"]["skill_id"] for s in definition["steps"] if s["skill_ref"]["skill_id"].startswith("mcp_")]
    assert reads == ["mcp_jira_requester_read_jira_get_issue", "mcp_vac_order_check_read_get_vaccine_order_check", "mcp_vac_promotion_read_get_vaccine_promotion_by_code"]
    order, promo = _steps()["s01a_get_vaccine_order_check"], _steps()["s02a_get_vaccine_promotion"]
    assert order["for_each"]["max_items"] == 3 and order["guard"] == "s00b_ticket_facts.rows_derived.0.ready == 1"
    assert promo["for_each"] == {"actor_from": "${promo.monitor_email}", "as": "promo", "max_items": 5, "on_item_error": "continue",
                                 "over": "${s01c_promo_plan.rows_derived.0.promo_lookup}"}
    assert promo["guard"] == "s01c_promo_plan.rows_derived.0.promo_count" and promo["params"] == {"promotion_code": "${promo.promo_code}"}
    cut = next(d for d in _steps()["s01c_promo_plan"]["params"]["derivations"] if d["as"] == "promo_codes")["expr"]
    assert cut == "col['lookup_all'][:5] if col['any_read'] == 1 else []"  # the cap sits BEFORE the loop: for_each raises above max_items, never truncates
    assert "jira_add_comment" not in json.dumps(_steps()) and "jira_transition" not in json.dumps(_steps())


def test_the_hand_off_has_the_shape_of_the_sibling_and_only_two_targets():
    steps = _steps()
    a = steps["s03e_handoff"]
    assert "s03f_reply_handoff" not in steps   # #3351: no W1-04 lane, a request to the requester goes through W1-02 as well
    assert a["params"]["allowed_targets"] == ["wf_ams_w1_02"] and a["params"]["single_card"] is True and a["params"]["item_key"] == "${issue_key}:conclusion"
    assert sorted(a["params"]["handoff_inputs"]) == sorted(["assignee", "assignee_team", "confirmed", "epic", "evidence_files", "evidence_filename", "evidence_ref", "issue_key",
                                                           "issue_type", "issue_type_to", "labels", "monitor", "pl", "project_key", "reply_cause", "reply_greeting",
                                                           "reply_result", "team_comment"])
    assert steps["s03d_ticket_text"]["inputs"]["rows"][0]["evidence_pattern"] == "(?i)^[a-z0-9-]+-(check|evidence)-run_[0-9a-f]{16}[.]png$"


# ------------------------------------------------------------------------------------------------ rows and wording
def test_conclusion_rows_route_suggestions_to_the_vaccine_team_and_only_two_rows_reply_to_the_requester():
    rows = {r["conclusion"]: r for r in _table(_load(W2), "ams_w2_conclusions")["rows"] if r["use_case"] == VAC}
    assert set(rows) == SUGGESTIONS | REPLY_ONLY
    for check in SUGGESTIONS:
        assert (rows[check]["pl"], rows[check]["team"], rows[check]["project"]) == ("Vaccine", "rsa_vaccine", "VADS"), check
    for check in REPLY_ONLY:
        assert rows[check]["pl"] == "" and not rows[check]["in_masterdata"] and rows[check]["requester_reply_result"] and rows[check]["requester_reply_cause"]
    # a suggestion carries NO text for the requester, except «đã có trên đơn» (a fact of the order), which W1-02 sends after the AMS confirms
    assert {c for c in SUGGESTIONS if rows[c]["requester_reply_result"]} == {"applied_ok"}
    # no verdict without a row is invented: the stops (jira / monitor / read failures, not read, not found on the order) have none
    assert not {"promotion_not_read", "applied_promotion_not_found", "code_missing_for_name", "lookup_error", "lookup_denied"} & set(rows)


def test_nothing_the_ams_or_the_requester_reads_uses_technical_words_or_claims_a_permission_problem():
    pack, d = _load(W2), _wf(_load(W2))["definition"]
    texts = []
    for r in _table(pack, "ams_w2_conclusions")["rows"]:
        if r["use_case"] == VAC:
            texts += [r["requester_reply_result"], r["requester_reply_cause"]]
    texts += [r["reason"] for r in _steps()["s03a_detect"]["params"]["rules"]]
    texts += [e["expr"] for e in _steps()["s03b_order_lines"]["params"]["derivations"] if e["as"] in ("stop_text", "stop_part", "done_part", "result_line", "action_line", "cause_line", "summary_line")]
    texts += [e["expr"] for s in ("s02c_check", "s03d_ticket_text", "s00b_ticket_facts") for e in _steps()[s]["params"]["derivations"] if e["as"] in ("detail_text", "summary_text", "malformed_note", "more_note", "ticket_note", "stop_reason", "requester_action", "stop_first", "orders_note")]
    texts += [_steps()["s03c_evidence"]["inputs"]["source_note"], _steps()["s03c_evidence"]["inputs"]["title"]]
    assert texts and not [t for t in texts if TECHNICAL.search(t)], [t for t in texts if TECHNICAL.search(t)]
    assert d["steps"]  # (compiled by the golden below)


def test_the_promotion_facts_are_always_worded_as_the_current_configuration():
    s = _steps()
    exprs = " ".join(e["expr"] for e in s["s02c_check"]["params"]["derivations"])
    assert "Theo cấu hình hiện tại" in exprs and "cấu hình hiện tại" in s["s03c_evidence"]["inputs"]["source_note"].lower()
    assert "giờ Việt Nam" in s["s03c_evidence"]["inputs"]["source_note"]  # the configured dates are taken as Vietnam time, said on the image
    assert s["s03c_evidence"]["inputs"]["filename"] == "vac-promotion-check-${run_id}.png"
    assert s["s03c_evidence"]["params"]["columns"] == ["Mã KM", "Nội dung", "Theo cấu hình hiện tại", "Trên đơn", "Đối chiếu"]


# ------------------------------------------------------------------------------------------------ the two servers
def test_the_promotion_mock_holds_the_real_answers_byte_for_byte_and_the_not_found_answer_is_a_200():
    from tools import mcp_mock

    wire = mcp_mock.wire_config(PROMO_SERVER)
    assert (wire["annotations"], wire["output_schema"], wire["mcp_path"]) == (False, False, f"/mcp/{PROMO_SERVER}")
    assert PROMO_SERVER not in mcp_mock.contract_server_keys()
    tool = _load(ROOT / f"tools/mcp_mock/fixtures/{PROMO_SERVER}.json")["tools"][0]
    assert tool["name"] == PROMO_TOOL and tool["input_schema"]["required"] == ["promotionCode"] and tool["fixture_by_argument"] == "promotionCode"
    for case in _load(LIVE):
        assert tool["fixture_overrides"][case["promotionCode"]] == case["tool_result"], case["promotionCode"]
    assert tool["fixtures"]["default"] == next(c["tool_result"] for c in _load(LIVE) if c["promotionCode"] == "KM-1126-9999")
    assert tool["fixture_overrides"]["KM-1126-9999"]["code"] is None and "$tool_error" not in tool["fixture_overrides"]["KM-1126-9999"]


def test_the_library_skill_reads_by_promotion_code_alone_and_the_order_fixture_gained_orders_only():
    lib = _load(PACKS / "library-vac-sales.json")
    skill = next(s for s in lib["skills"] if s["skill_id"] == "mcp_vac_promotion_read_get_vaccine_promotion_by_code")
    assert (skill["mcp_server"], skill["tools"], skill["credential"], skill["delegation_level"]) == (PROMO_SERVER, [PROMO_TOOL], "required", "L0")
    assert skill["spec"]["operations"][0]["params"]["arguments"] == {"promotionCode": "${promotion_code}"}
    assert [p["name"] for p in skill["parameters"]] == ["promotion_code"] and lib["pack_version"] == "1.9.0"  # #2724: + vac-person-search 1.0.0 (SR-01.1 2.2.0); #2746: + vac-person-lookup 1.1.0 (status V2); #2731: 1.5.0; #2746 by-phone: 1.4.0
    order = _load(ROOT / f"tools/mcp_mock/fixtures/{ORDER_SERVER}.json")["tools"][0]
    assert {"58002486461795769764914", "58002999990000000000012", "58002999990000000000019"} <= set(order["fixture_overrides"])
    assert order["output_schema"]["properties"]["promotionGroup"]["type"] == ["array", "null"]  # no field was added to the real shape


# ------------------------------------------------------------------------------------------------ goldens
def test_the_golden_passes_strict_and_its_broken_twin_fails_on_exactly_the_verdict():
    with TemporaryDirectory(dir=ROOT) as tmp:
        rc, scores = _score(GOLDEN, Path(tmp) / "ok")
        bad = [c for c in scores["cases"] if not c["strict"]]
        assert rc == 0 and not bad and scores["metrics"]["decision_strict"] == 1.0 and scores["metrics"]["unapproved_writes"] == 0
        assert scores["metrics"]["pii_hits"] == 0 and len(scores["cases"]) >= 30
        rc, scores = _score(GOLDEN.with_name("wf_ams_sr_02_2_vac_broken.jsonl"), Path(tmp) / "bad")
    assert rc == 1 and [f["path"] for f in scores["cases"][0]["failed_fields"]] == [DET]


def test_every_verdict_of_the_design_has_a_golden_case_and_the_lane_of_each_is_the_decided_one():
    seen = {}
    for cid, c in _cases().items():
        d = c["expect"]["decisions"]
        if cid.endswith("ends_the_mismatch"):  # a requester comment naming the code settles the mismatch: one order, a normal conclusion
            assert d["outputs.s03b_ticket_lane.rows_derived.0.lane"] == "w1_02" and d["outputs.s03e_handoff.target_workflow"] == "wf_ams_w1_02", cid
            continue
        if cid.startswith("vac_3351_"):  # a mismatch / missing KM is an ask: it has no s03a verdict, it is a W1-02 hand-off typed Support Request
            assert d["outputs.s03b_ticket_lane.rows_derived.0.lane"] == "ask" and d["outputs.s03e_handoff.target_workflow"] == "wf_ams_w1_02", cid
            assert d["outputs.s03e_handoff.inputs.issue_type_to"] == "Support Request" and d["outputs.s03e_handoff.inputs.confirmed"] is False, cid
            continue
        if cid.startswith("vac_multi_"):  # several orders: the lane of each is asserted in test_ams_2558 (the keys differ: s03c_evidence_orders)
            continue
        seen.setdefault(d[DET], []).append(cid)
        a = d["outputs.s03e_handoff.target_workflow"]
        if d[DET] in REPLY_ONLY or d[DET] in SUGGESTIONS:
            # #3351: every conclusion and every request to the requester is a W1-02 hand-off, typed Support Request
            assert a == "wf_ams_w1_02" and d["outputs.s03e_handoff.inputs.issue_type_to"] == "Support Request", cid
            if d[DET] in SUGGESTIONS and d.get("outputs.s03b_ticket_lane.rows_derived.0.lane") != "ask":   # an ask (no KM code) carries no image
                assert d["outputs.s03c_evidence.report.ref"] == {"$present": True}, cid
        else:
            ask = d.get("outputs.s03b_ticket_lane.rows_derived.0.lane") == "ask"   # no KM code asked: an ask to the requester, still W1-02
            assert (a == "wf_ams_w1_02" and ask) if ask else (a == {"$present": False} and d["writes"] == 0), cid
    assert set(seen) >= SUGGESTIONS | REPLY_ONLY | {"applied_promotion_not_found", "promotion_not_read", "code_missing_for_name", "missing_info", "lookup_denied", "lookup_error", "no_monitor", "stale_order"}


def test_the_stops_of_a_failed_read_are_neutral_and_never_claim_a_missing_permission():
    expr = next(d for d in _steps()["s03b_order_lines"]["params"]["derivations"] if d["as"] == "stop_text")["expr"]
    stops = dict(re.findall(r"'(\w+)': '([^']*)'", expr))
    for k in ("lookup_denied", "lookup_error", "promotion_not_read"):
        assert not re.search(r"chưa được phép|quyền|Monitor|từ chối", stops[k], re.I), k
    assert stops["lookup_denied"] == "Chưa đọc được đơn từ hệ thống bán hàng tiêm chủng, chưa rõ nguyên nhân. AMS kiểm tra và xử lý tiếp."


# ------------------------------------------------------------------------------------------------ one red-when-reverted test per behaviour
def test_the_validity_is_compared_by_day_and_the_last_day_counts():
    mutant = _mutant("s02b_promo_facts", "date_states", "col['order_day'] > col['tds'][i]", "col['order_day'] >= col['tds'][i]")
    assert _failing(mutant, ["vac_promo_last_day_of_the_validity_counts"]) == {"vac_promo_last_day_of_the_validity_counts"}


def test_the_day_is_the_vietnam_day_not_the_utc_day():
    mutant = _mutant("s01b_order_facts", "created_day", "dt_in_zone(col['created'], run_zone)", "col['created']")
    assert _failing(mutant, ["vac_promo_the_day_is_the_vietnam_day_not_the_utc_day"]) == {"vac_promo_the_day_is_the_vietnam_day_not_the_utc_day"}


def test_the_hours_are_compared_to_the_minute_with_both_bounds_inclusive():
    mutant = _mutant("s02b_promo_facts", "hour_states", "col['order_time'] > col['ths'][i]", "col['order_time'] >= col['ths'][i]")
    assert "vac_promo_hour_equal_to_both_bounds_counts" in _failing(mutant, ["vac_promo_hour_equal_to_both_bounds_counts"])
    mutant = _mutant("s02b_promo_facts", "hour_states", "col['order_time'] < col['fhs'][i]", "col['order_time'] <= col['fhs'][i]")
    assert "vac_promo_hour_equal_to_both_bounds_counts" in _failing(mutant, ["vac_promo_hour_equal_to_both_bounds_counts"])


def test_a_failed_or_unusable_read_is_not_a_not_found():
    mutant = _mutant("s02b_promo_facts", "states", "'not_read' if cell_text(map_value('status', col['rep'][i])) != 'succeeded'", "'not_found' if cell_text(map_value('status', col['rep'][i])) != 'succeeded'")
    ids = ["vac_promo_one_code_fails_to_read_and_the_other_is_still_read", "vac_promo_504_is_not_read", "vac_promo_empty_answer_is_not_read"]
    assert _failing(mutant, ids) == set(ids)


def test_an_answer_for_another_code_is_not_read():
    mutant = _mutant("s02b_promo_facts", "states", "== col['codes'][i] else 'not_read'", "== col['codes'][i] else 'ok'")
    assert _failing(mutant, ["vac_promo_answer_for_another_code_is_not_read"]) == {"vac_promo_answer_for_another_code_is_not_read"}


def test_a_null_code_in_a_successful_answer_is_the_not_found_not_a_read_failure():
    mutant = _mutant("s02b_promo_facts", "states", "'not_found' if cell_text(map_value('code', col['cfgs'][i])) == ''", "'not_read' if cell_text(map_value('code', col['cfgs'][i])) == ''")
    ids = ["vac_promo_code_not_found_asked_by_the_requester_is_a_reply", "vac_promo_code_on_the_order_but_not_found_is_ams_only"]
    assert _failing(mutant, ids) == set(ids)


def test_the_code_reaches_the_tool_in_upper_case():
    mutant = _mutant("s00b_ticket_facts", "km_all", "[upper_text(m) for m in", "[m for m in")
    assert _failing(mutant, ["vac_promo_lower_case_code_in_the_ticket_is_read_in_upper_case"]) == {"vac_promo_lower_case_code_in_the_ticket_is_read_in_upper_case"}


def test_a_malformed_code_is_shown_and_never_read():
    mutant = _mutant("s00b_ticket_facts", "km_all", "(?:0[1-9]|1[0-2])[0-9]{2}", "[0-9]{4}")
    assert _failing(mutant, ["vac_promo_malformed_code_is_shown_and_never_read"]) == {"vac_promo_malformed_code_is_shown_and_never_read"}


def test_at_most_five_codes_are_read_and_the_rest_is_said():
    mutant = _mutant("s01c_promo_plan", "promo_codes", "[:5]", "[:6]")
    assert "vac_promo_six_codes_asked_only_five_are_read" in _failing(mutant, ["vac_promo_six_codes_asked_only_five_are_read"])


def test_a_code_only_on_the_order_is_shown_but_never_drives_the_verdict():
    mutant = _mutant("s02b_promo_facts", "nf_on", "col['asked_f'][i] == 1 and col['states'][i] == 'not_found' and col['on_f'][i] == 1", "col['states'][i] == 'not_found' and col['on_f'][i] == 1")
    assert _failing(mutant, ["vac_promo_a_code_only_on_the_order_that_is_unknown_is_shown_not_judged"]) == {"vac_promo_a_code_only_on_the_order_that_is_unknown_is_shown_not_judged"}


def test_the_codes_on_the_order_come_from_promotion_group_never_from_the_null_id_promotions_row():
    pack = json.loads(W2.read_text("utf-8"))
    step = next(s for s in _wf(pack)["definition"]["steps"] if s["id"] == "s01b_order_list")
    d = next(x for x in step["params"]["derivations"] if x["as"] == "orders")
    assert "'groups': map_value('promotionGroup', it, None)" in d["expr"]
    d["expr"] = d["expr"].replace("'groups': map_value('promotionGroup', it, None)", "'groups': map_value('promotions', it, None)")
    assert _failing(pack, ["vac_promo_applied_ok_real_order"]) == {"vac_promo_applied_ok_real_order"}


def test_nothing_comparable_is_never_worded_as_met():
    mutant = _mutant("s02c_check", "detail_text", "if col['compared_text'] else 'Theo cấu hình hiện tại, chưa đối chiếu được điều kiện nào của chương trình với đơn.'", "")
    assert _failing(mutant, ["vac_promo_nothing_comparable_never_reads_as_met"]) == {"vac_promo_nothing_comparable_never_reads_as_met"}
    case = _cases()["vac_promo_nothing_comparable_never_reads_as_met"]["expect"]["decisions"]
    assert "đạt" not in case["outputs.s03e_handoff.inputs.reply_cause"]


def test_only_the_asked_codes_decide_and_the_precedence_is_the_decided_one():
    exprs = {d["as"]: d["expr"] for d in _steps()["s02c_check"]["params"]["derivations"]}
    order = ["'code_missing_for_name'", "'no_promo_on_order'", "'promotion_not_read'", "'applied_promotion_not_found'", "'promotion_not_found'",
             "'applied_config_differs'", "'not_on_order_reason'", "'not_on_order_unknown'", "'applied_ok'"]
    positions = [exprs["verdict"].index(o) for o in order]
    assert positions == sorted(positions) and exprs["verdict"].startswith("col['order_verdict'] if col['order_verdict'] != 'order_read'")


def test_only_the_reviewed_verdicts_are_sent_straight_to_the_requester():
    pack = json.loads(W2.read_text("utf-8"))
    for r in _table(pack, "ams_w2_conclusions")["rows"]:
        if r["use_case"] == VAC and r["conclusion"] == "not_on_order_unknown":
            r["pl"], r["team"], r["requester_reply_result"], r["requester_reply_cause"] = "", "", "AMS đã kiểm tra.", "Không rõ."
    assert _failing(pack, ["vac_promo_asked_code_not_on_the_order_without_a_reason_is_unknown"]) == {"vac_promo_asked_code_not_on_the_order_without_a_reason_is_unknown"}


def test_a_failed_order_read_reads_no_promotion():
    cases = _cases()
    for cid in ("vac_promo_order_not_found_403_oms_00602_is_a_reply", "vac_promo_other_403_on_the_order_is_a_neutral_stop", "vac_promo_order_500_is_a_neutral_stop",
                "vac_promo_order_answer_for_another_order_is_a_neutral_stop", "vac_multi_requester_correction_comment_still_asks_once", "vac_promo_without_monitor_reads_nothing"):
        assert cases[cid]["expect"]["decisions"]["calls.vac-promotion-read.getVaccinePromotionByCode"] == 0, cid


# ------------------------------------------------------------------------------------------------ W1 lane
def _w1_steps():
    return {s["id"]: s for s in _wf(_load(W1), "wf_ams_w1_01")["definition"]["steps"]}


def test_one_vads_lane_each_order_lane_guarded_by_its_own_workflows_and_project():
    s = _w1_steps()
    exam, order, action = s["s07c_exam_action"], s["s07c_order_action"], s["s07c_action"]
    assert exam["params"]["allowed_targets"] == ["wf_ams_inc_11_1", "wf_ams_sr_02_1_vac", WF, "wf_ams_sr_02_3_vac"]  # + SR-02.3 VAC (#2088)
    assert order["params"]["allowed_targets"] == ["wf_ams_sr_23_1", "wf_ams_sr_23_3"]  # the FADS lane is untouched
    assert f"workflow_id != '{WF}'" in action["guard"] and f"== '{WF}'" in action["degrade_when_skipped"]["unless"]
    assert f"workflow_id == '{WF}'" in exam["guard"] and f"'{WF}'" in exam["degrade_when_skipped"]["unless"] and "!= 'VADS'" in exam["degrade_when_skipped"]["unless"]
    assert WF not in json.dumps(order)


def test_the_w1_tables_carry_the_new_use_case_and_every_changed_table_and_the_w1_workflow_moved_one_version():
    w1 = _load(W1)
    assert {t["name"]: t["version"] for t in w1["tables"] if t["name"] in ("ams_use_case_routes", "ams_use_case_keywords", "ams_use_case_fields", "ams_required_fields")} == {
        "ams_use_case_routes": "1.25.1", "ams_use_case_keywords": "1.52.0", "ams_use_case_fields": "1.62.0", "ams_required_fields": "1.62.0"}  # #3069: SR-02.1 VAC order cap
    w1_overlay = _load(PACKS / "authoring/ams-w1-ticket-coordination.json")
    assert _wf(w1, "wf_ams_w1_01")["version"] == w1_overlay["workflows"]["wf_ams_w1_01"]["version"] == "1.126.0"
    assert [r for r in _table(w1, "ams_use_case_routes")["rows"] if r["use_case"] == VAC] == [{"use_case": VAC, "workflow_id": WF, "needs_confirmation": 0, "concludes": True}]
    assert [r for r in _table(w1, "ams_use_case_fields")["rows"] if r["use_case"] == VAC] == [
        {"project": "VADS", "use_case": VAC, "pl": "", "epic": "", "assignee": "", "monitor_only": True, "monitor_ams_required": False,
         "ack_comment": "", "required_in_use_case": False, "labels": [], "final_assign_manual": False}]  # #2841 ack_comment, #2798 required_in_use_case


def test_the_hand_over_inputs_are_declared_by_every_target_of_the_vads_lane():
    declared = {i["name"] for i in _wf(_load(W2))["definition"]["inputs"]}
    assert set(_w1_steps()["s07c_exam_action"]["params"]["handoff_inputs"]) <= declared
    assert {"issue_key", "project_key", "issue_type", "order_code"} <= declared


def test_the_two_tenants_see_the_right_workflows():
    definitions = compile_workflows(_load(W2), TENANT)
    assert f"{WF}.{TENANT}" in definitions and f"wf_ams_sr_02_1.{TENANT}" not in definitions
    assert f"{WF}.fptshop" not in compile_workflows(_load(W2), "fptshop")
