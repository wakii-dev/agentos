"""#2086 / #3069 SR-02.1 VAC (VADS): the workflow ``wf_ams_sr_02_1_vac`` (tenant long_chau), its mock server, its tables and the W1 lane
that hands a vaccine ticket over. Business is pack DATA: no platform code, no per-use-case branch.

Red when reverted: the strict goldens (found / not found OMSAPI:00602 / any other failure / ask once), the broken twin, the
per-order read-as-Monitor binding, the conclusion rows, the step table, the W1 dispatch guards of BOTH order lanes.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory

import pytest

from services.tests._golden_fake_engine import compile_workflows, run_golden
from services.tests.test_ams_2126_sr231_pack import _platform_evidence_filenames

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services/runtime/workforce_seed/packs"
W1, W2 = PACKS / "ams-w1-ticket-coordination.json", PACKS / "ams-w2-order-payment-investigation.json"
FRAGMENT = PACKS / "authoring/fragments/wf_ams_sr_02_1_vac.json"
GOLDEN = ROOT / "services/tests/fixtures/workflow_golden/wf_ams_sr_02_1_vac.jsonl"
LIVE = Path(__file__).parent / "fixtures/workflow_golden/files/vac_order_check_live_ci_2026_11_29.json"
WF, TENANT, VAC = "wf_ams_sr_02_1_vac", "long_chau", "SR-02.1-VAC"
SERVER, TOOL = "vac-order-check-read", "getVaccineOrderCheck"
NOT_FOUND = "58002999991799999999999"
TECHNICAL = re.compile(r"aegis|mcp|\b403\b|\b500\b|run_[0-9a-f]|vac-order|OMSAPI|Monitor có|getVaccine|http", re.I)


def _load(path):
    return json.loads(path.read_text("utf-8"))


def _wf(pack, wid=WF):
    return next(w for w in pack["workflows"] if w["id"] == wid)


def _steps(wid=WF, pack=None):
    return {s["id"]: s for s in _wf(pack or _load(W2), wid)["definition"]["steps"]}


def _table(pack, name):
    return next(t for t in pack["tables"] if t["name"] == name)


def _run_golden(path, tmp):
    definitions = compile_workflows(_load(W2), TENANT)
    with _platform_evidence_filenames():
        return run_golden(path, Path(tmp), definitions, tenant=TENANT)[:2]


# ------------------------------------------------------------------------------------------------ the workflow
def test_the_finished_workflow_is_the_fragment_scoped_to_long_chau_with_its_own_intent_and_the_ict_one_untouched():
    pack, overlay = _load(W2), _load(PACKS / "authoring/ams-w2-order-payment-investigation.json")
    assert _load(FRAGMENT)["workflow"] == _wf(pack) and WF in overlay["include_workflows"]
    assert pack["deployment"]["workflow_tenants"][WF] == ["long_chau"] and f"workflow:{WF}" in pack["intent_labels"]
    assert pack["pack_version"] == overlay["pack"]["pack_version"] == "0.7.72" and _wf(pack)["version"] == "1.2.0"  # 0.7.70: #3089 R-24 (mã ngắn 5+7); #3069: multi-order VAC
    ict = _wf(pack, "wf_ams_sr_02_1")
    assert ict["version"] == "2.1.5" and pack["deployment"]["workflow_tenants"]["wf_ams_sr_02_1"] == ["fptshop"]
    assert _wf(pack)["source_ref"] == "AMS-Top20-v02!Worker-Workflow-Skill:SR-02.1" and _wf(pack)["golden"].endswith("wf_ams_sr_02_1_vac.jsonl")


def test_the_chat_intent_names_the_vaccine_chain_and_is_disjoint_from_the_long_chau_pharmacy_workflow():
    pack = _load(W2)
    mine, theirs = _wf(pack)["intent"], _wf(pack, "wf_ams_sr_22_1")["intent"]
    assert all(re.search(r"tiêm chủng|vắc xin|vaccine|VADS", e, re.I) for e in mine["examples"])
    assert not set(mine["examples"]) & set(theirs["examples"]) and not set(mine["examples"]) & set(theirs["negative_examples"])
    assert not set(theirs["examples"]) & set(mine["examples"]) and not set(theirs["examples"]) & set(mine["negative_examples"])


def test_each_order_is_read_as_the_monitor_by_one_tool_and_the_ticket_by_the_owner():
    pack, definition = _load(W2), _wf(_load(W2))["definition"]
    assert definition["mcp_server_strategies"] == {"jira-requester-read": "skill_owner_secret", SERVER: "item_actor_sso"}
    server = next(s for s in pack["mcp_servers"] if s["server_key"] == SERVER)
    assert (server["allow_tools"], server["token_strategy"], server["transport"], server["delegation_level"]) == ([TOOL], "user", "aegis", "L0")
    reads = [s for s in definition["steps"] if s["skill_ref"]["skill_id"].startswith("mcp_")]
    assert [s["skill_ref"]["skill_id"] for s in reads] == ["mcp_jira_requester_read_jira_get_issue", "mcp_vac_order_check_read_get_vaccine_order_check"]
    read = _steps()["s01a_get_vaccine_order_check"]
    assert read["for_each"] == {"actor_from": "${order.monitor_email}", "as": "order", "on_item_error": "continue",
                                "over": "${s00b_ticket_facts.rows_derived.0.lookup}"}
    assert read["guard"] == "s00b_ticket_facts.rows_derived.0.ready == 1"
    assert [s["id"] for s in definition["steps"] if "write" in json.dumps(s.get("skill_ref"))] == []


def test_the_hand_off_has_the_shape_of_the_sr23_conclusions_and_never_writes():
    steps = _steps()
    a, b = steps["s03e_handoff"], steps["s03f_reply_handoff"]
    assert a["params"]["allowed_targets"] == ["wf_ams_w1_02"] and a["params"]["single_card"] is True and a["params"]["item_key"] == "${issue_key}:conclusion"
    assert sorted(a["params"]["handoff_inputs"]) == sorted(["assignee_team", "epic", "evidence_filename", "evidence_ref", "issue_key", "issue_type", "labels",
                                                           "monitor", "pl", "project_key", "reply_cause", "reply_result", "ticket_note"])
    assert b["params"]["allowed_targets"] == ["wf_ams_w1_04"] and b["params"]["item_key"] == "${issue_key}:reply" and b["params"]["handoff_inputs"].keys() == {
        "cause", "greeting", "issue_key", "keep_status", "requester_action", "result"}
    assert "jira_add_comment" not in json.dumps(steps) and "jira_transition" not in json.dumps(steps)


# ------------------------------------------------------------------------------------------------ tables
def test_conclusion_rows_say_it_in_business_words_and_route_to_the_vaccine_team():
    pack = _load(W2)
    rows = {r["conclusion"]: r for r in _table(pack, "ams_w2_conclusions")["rows"] if r["use_case"] == VAC}
    assert set(rows) == {"order_read", "order_not_found"} and _table(pack, "ams_w2_conclusions")["version"] == "1.61.0"
    assert (rows["order_read"]["pl"], rows["order_read"]["team"], rows["order_read"]["project"]) == ("Vaccine", "rsa_vaccine", "VADS")
    assert rows["order_not_found"]["pl"] == "" and not rows["order_not_found"]["in_masterdata"]
    for r in rows.values():
        assert not TECHNICAL.search(r["requester_reply_result"] + r["requester_reply_cause"]), r
    team = next(r for r in _table(_load(W1), "ams_team_pic")["rows"] if r["project"] == "VADS" and r["team"] == "rsa_vaccine")
    assert team["assignee"].lower() == "anhblv1"  # the existing VADS mapping of INC-11.1: one source for the receiver


def test_the_step_table_names_only_the_codes_the_vaccine_source_defines_and_every_other_code_is_buoc_n():
    t = _table(_load(W2), "ams_vac_employee_steps")
    assert t["version"] == "1.0.1" and {r["step"]: r["label"] for r in t["rows"]} == {
        "1": "Tạo đơn (bước 1)", "2": "Hoàn tất đơn (bước 2)", "4": "Thao tác hủy (bước 4)", "5": "Thu tiền đặt cọc (bước 5)",
        "10": "Hủy cọc (bước 10)", "12": "Đẩy đơn (bước 12)"}  # step 4 is shown on a real COMPLETED order: never «Hủy đơn»
    assert all(r["label"].endswith(f"(bước {r['step']})") for r in t["rows"])
    assert "OrderStepEnum.cs" in t["description"] and "orders-family-package.service.ts:1772" in t["description"] and "chờ AMS xác nhận" in t["description"]
    step = _steps()["s01c_step_people"]
    assert step["inputs"]["replacements"] == "${table.ams_vac_employee_steps}"
    assert next(d for d in step["params"]["derivations"] if d["as"] == "step_label")["expr"].startswith("step_named if step_text != '' and step_named != step_text else 'bước ' + step_text")


def test_the_new_server_is_a_mock_a_catalog_entry_and_the_real_answers_byte_for_byte():
    from tools import mcp_mock

    wire = mcp_mock.wire_config(SERVER)
    assert (wire["annotations"], wire["output_schema"], wire["mcp_path"]) == (False, False, f"/mcp/{SERVER}")
    assert SERVER not in mcp_mock.contract_server_keys()
    doc = _load(ROOT / f"tools/mcp_mock/fixtures/{SERVER}.json")
    tool = doc["tools"][0]
    assert tool["name"] == TOOL and tool["input_schema"]["required"] == ["orderCode"] and tool["fixture_by_argument"] == "orderCode"
    live = _load(LIVE)
    for case in live:
        got = tool["fixture_overrides"][case["orderCode"]]
        if case["http"] == 200:
            assert got == case["tool_result"], case["orderCode"]
        else:
            assert got["$tool_error"].startswith("call failed, status: 403") and "OMSAPI:00602" in got["$tool_error"] and case["orderCode"] in got["$tool_error"]


def test_the_library_skill_reads_by_order_code_alone():
    lib = _load(PACKS / "library-vac-sales.json")
    skill = next(s for s in lib["skills"] if s["skill_id"] == "mcp_vac_order_check_read_get_vaccine_order_check")
    assert (skill["mcp_server"], skill["tools"], skill["credential"], skill["delegation_level"]) == (SERVER, [TOOL], "required", "L0")
    assert skill["spec"]["operations"][0]["params"]["arguments"] == {"orderCode": "${order_code}"}
    assert [p["name"] for p in skill["parameters"]] == ["order_code"]


# ------------------------------------------------------------------------------------------------ goldens
def test_the_golden_passes_strict_and_its_broken_twin_fails_on_exactly_the_verdict():
    with TemporaryDirectory(dir=ROOT) as tmp:
        rc, scores = _run_golden(GOLDEN, Path(tmp) / "ok")
        bad = [c for c in scores["cases"] if not c["strict"]]
        assert rc == 0 and not bad and scores["metrics"]["decision_strict"] == 1.0 and scores["metrics"]["unapproved_writes"] == 0
        assert scores["metrics"]["pii_hits"] == 0 and len(scores["cases"]) >= 19
        rc, scores = _run_golden(GOLDEN.with_name("wf_ams_sr_02_1_vac_broken.jsonl"), Path(tmp) / "bad")
    assert rc == 1 and [f["path"] for f in scores["cases"][0]["failed_fields"]] == ["outputs.s03a_detect.decisions.0.check_id"]


def _cases():
    return {c["id"]: c for c in map(json.loads, GOLDEN.read_text("utf-8").splitlines()[1:])}


def test_only_the_business_code_makes_an_order_absent_and_any_other_failure_is_a_neutral_stop():
    cases = _cases()
    absent = cases["vac_not_found_403_oms_00602"]["expect"]["decisions"]
    assert absent["outputs.s03a_detect.decisions.0.check_id"] == "order_not_found" and absent["outputs.s03f_reply_handoff.target_workflow"] == "wf_ams_w1_04"
    for cid, verdict in (("vac_other_403_without_business_code_is_a_neutral_stop", "lookup_denied"), ("vac_401_is_a_neutral_stop", "lookup_error"),
                         ("vac_500_is_a_neutral_stop", "lookup_error"), ("vac_504_is_a_neutral_stop", "lookup_error"),
                         ("vac_empty_answer_is_a_neutral_stop", "lookup_error"), ("vac_answer_for_another_order_is_a_neutral_stop", "lookup_error")):
        d = cases[cid]["expect"]["decisions"]
        assert d["outputs.s03a_detect.decisions.0.check_id"] == verdict and d["outputs.s03e_handoff.target_workflow"] == {"$present": False}
        assert d["outputs.s03f_reply_handoff.target_workflow"] == {"$present": False}
    stops = _steps()["s03d_ticket_text"]["inputs"]["rows"][0]["stops"]
    assert not re.search(r"chưa được phép|không có quyền|quyền trên|Monitor|từ chối", json.dumps(stops["lookup_denied"], ensure_ascii=False), re.I)
    neutral = "Chưa đọc được đơn từ hệ thống bán hàng tiêm chủng, chưa rõ nguyên nhân. AMS kiểm tra và xử lý tiếp."
    assert stops["lookup_denied"] == neutral
    assert next(r for r in _steps()["s03a_detect"]["params"]["rules"] if r["id"] == "lookup_denied")["reason"] == neutral


def test_a_conclusion_needs_the_evidence_image_and_the_vaccine_team_and_a_stop_writes_nothing():
    d = {s["id"]: s for s in _wf(_load(W2))["definition"]["steps"]}
    ready = next(x for x in d["s03d_ticket_text"]["params"]["derivations"] if x["as"] == "conclusion_ready")["expr"]
    assert "col['pl'] == 'Vaccine' and col['team'] == 'rsa_vaccine'" in ready and "evidence_ref" in ready
    guard = d["s03c_evidence"]["guard"]
    assert "order_found == 1" in guard and "'Vaccine'" in guard and d["s03c_evidence"]["inputs"]["filename"] == "vac-order-check-${run_id}.png"
    assert d["s03c_evidence"]["params"]["columns"] == ["Thao tác", "Mã NV", "Giờ", "Ghi chú"]


def test_times_with_a_zone_are_shown_in_vietnam_time_and_the_step_times_exactly_as_the_system_returned_them():
    case = _cases()["vac_found_real_completed"]["expect"]["decisions"]
    assert case["outputs.s01b_order_facts.rows_derived.0.created_vn"] == "28/11/2026 14:17:02"  # 07:17:02Z
    assert "Tạo đơn (bước 1): 42118 lúc 28/11/2026 14:20:29" in case["outputs.s02a_event_facts.rows_derived.0.people_text"]  # naive: format only, no zone
    assert "bước 9: 42118 lúc 28/11/2026 07:21:01" in case["outputs.s02a_event_facts.rows_derived.0.people_text"]  # the 3-digit, UTC-looking one too
    assert case["outputs.s01b_order_facts.rows_derived.0.completed_vn"] == "Hệ thống chưa có giờ hoàn tất"  # never modifiedDate
    note = _steps()["s02a_event_facts"]["params"]["derivations"]
    assert any("giờ theo hệ thống ghi nhận" in d["expr"] for d in note)
    assert "Z|" in _steps()["s01b_order_facts"]["params"]["derivations"][2]["expr"]


# ------------------------------------------------------------------------------------------------ W1 lane
def _w1_steps():
    return {s["id"]: s for s in _wf(_load(W1), "wf_ams_w1_01")["definition"]["steps"]}


def test_one_vads_lane_two_order_lanes_each_guarded_by_its_own_workflows_and_project():
    s = _w1_steps()
    exam, order, action = s["s07c_exam_action"], s["s07c_order_action"], s["s07c_action"]
    assert exam["params"]["allowed_targets"] == ["wf_ams_inc_11_1", WF, "wf_ams_sr_02_2_vac", "wf_ams_sr_02_3_vac"]  # #2087: SR-02.2 VAC joins the same VADS lane
    assert order["params"]["allowed_targets"] == ["wf_ams_sr_23_1", "wf_ams_sr_23_3"]  # the FADS lane is untouched
    assert f"workflow_id != '{WF}'" in action["guard"] and f"== '{WF}'" in action["degrade_when_skipped"]["unless"]
    assert f"workflow_id == '{WF}'" in exam["guard"] and f"'{WF}'" in exam["degrade_when_skipped"]["unless"] and "!= 'VADS'" in exam["degrade_when_skipped"]["unless"]
    assert "!= 'FADS'" in order["degrade_when_skipped"]["unless"] and WF not in json.dumps(order)
    assert exam["params"]["handoff_inputs"]["ticket_code"].endswith("values.ticket_code?}")  # a target without that rule still gets the hand-off


def test_the_hand_over_inputs_are_declared_by_every_target_of_the_vads_lane():
    declared = {i["name"] for i in _wf(_load(W2))["definition"]["inputs"]}
    assert set(_w1_steps()["s07c_exam_action"]["params"]["handoff_inputs"]) <= declared
    other = {i["name"] for i in _wf(_load(W2), "wf_ams_inc_11_1")["definition"]["inputs"]}
    assert set(_w1_steps()["s07c_exam_action"]["params"]["handoff_inputs"]) <= other
    assert {"issue_key", "project_key", "issue_type", "order_code"} <= declared


def test_a_ticket_that_names_sr_02_1_on_vads_follows_its_keywords_to_the_vac_lane():
    """#2618 (spec ams-w1-01-group-route, owner item 135 điều 3): W1-01 reads the group SR-02
    from the ticket's code first, then scores only that group's keywords — and keywords win
    over the code inside the group. A VADS ticket written «SR-02.1» whose text hits the VADS
    «check thao tác đơn» rules therefore routes to THIS lane ``wf_ams_sr_02_1_vac`` instead of
    degrading on the archived ICT row; the ticket's code is recorded in ``route_note`` for AMS
    (golden ``sr021v_vads_keywords_route_to_the_vaccine_workflow``; its FADS twin keeps the ICT
    hand-off to ``wf_ams_sr_02_1``)."""
    definitions = compile_workflows(_load(W2), TENANT)
    assert f"{WF}.{TENANT}" in definitions and f"wf_ams_sr_02_1.{TENANT}" not in definitions
    case = next(json.loads(line) for line in (ROOT / "services/tests/fixtures/workflow_golden/wf_ams_w1_01.jsonl").read_text("utf-8").splitlines()[1:]
                if json.loads(line)["id"] == "sr021v_vads_keywords_route_to_the_vaccine_workflow")
    decisions = case["expect"]["decisions"]
    assert decisions["outputs.s07a_project_key.rows_derived.0.use_case"] == "SR-02.1-VAC"
    assert decisions["outputs.s07a_project_key.rows_derived.0.use_case_code_norm"] == "SR-02.1"
    assert decisions["outputs.s07b_route.rows_mapped.0.workflow_id"] == "wf_ams_sr_02_1_vac"
    assert decisions["outputs.s07b_route.rows_mapped.0.target_cause"] == ""
    assert decisions["run.status"] == "succeeded" and decisions["steps.s07c_exam_action.status"] == "succeeded"
