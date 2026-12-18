"""#2746 (spec ams-sr-01-2 R-2…R-12) — wf_ams_sr_01_2 2.0.0 «Inactive khách hàng» in the W5 pack (read, check, reply; no RSA write).
A hand-written fragment REPLACES the generated 1.2.7 (overlay ``deploy: false``, as SR-18.1 #2652 and SR-01.1 #2724): the ticket is read
with jira-requester-read, the Bước 4 gate is the W1 ``ams_required_fields`` SR-01.2 rows (image + ONE two-branch customer_code row),
the person is read ONCE, as the ticket Monitor (aegis ``vac-person-lookup`` / ``getVaccinePersonByLcvId``, ``item_actor_sso``), the
verdict is a deterministic column (only ``lcvId`` and ``isActive`` are read), and EVERY conclusion goes through ONE hand-off to
WF-W1-02. No ``update_customer``, no ``jira_add_comment``, no approval of its own, no model. The behaviour is scored by the golden
``wf_ams_sr_01_2.jsonl``; this file pins what a golden cannot see: the shape of the pack, both sides of the hand-off (W1-01 → this
workflow → W1-02), the guards and derivations evaluated by the repo's own expression engine for every verdict.
Red when reverted: the 1.2.7 definition (update_customer, jira_add_comment, s03_approval), the W5 pack without the four inputs that
W1-01 hands over (channel, customer_phone, message_content, message_date), or a name / phone read from RSA.
"""
from __future__ import annotations
import json
import re
from pathlib import Path
import pytest
from services.runtime.specs.guard import eval_guard_tristate
from services.tests._golden_fake_engine import _interpret, compiled_definition, load_pack_file, run_and_score
ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services/runtime/workforce_seed/packs"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
WF, STEM, PACK_FILE = "wf_ams_sr_01_2", "ams-w5-customer-vaccination-data", "ams-w5-customer-vaccination-data.json"
SERVER, TOOL = "vac-person-lookup", "getVaccinePersonByLcvId"
SKILL = "mcp_vac_person_lookup_get_vaccine_person_by_lcv_id"
PHONE_SERVER, PHONE_TOOL = "vac-person-lookup-by-phone", "getVaccinePersonByPhone"
PHONE_SKILL = "mcp_vac_person_lookup_by_phone_get_vaccine_person_by_phone"
SEARCH_SERVER, SEARCH_TOOL = "vac-person-search", "searchVaccinePersonByCode"
SEARCH_SKILL = "mcp_vac_person_search_search_vaccine_person_by_code"
STOPS = ("no_monitor", "read_failed")
VERDICTS = ("matched", "already_inactive", "no_customer", "image_desc_mismatch", "tcqg_mismatch", "name_mismatch", "need_lp", "title_desc_mismatch", "missing_info", *STOPS)
LP, LP_INACTIVE = "LP900000000000000002", "LP900000000000000011"  # synthetic
NAME = "Nguyễn Thị Mẫu"  # invented
MONITOR = "monitor.mau@mock.example"
IMG = [{"id": "10001", "filename": "chung_tu_1.jpg", "mime_type": "image/jpeg"}]
#: what a person reading the ticket must never see (AMS, a code, a system or protocol word)
TECHNICAL = re.compile(r"\bAMS\b|aegis|mcp|RSA|https?:|\b[45]\d\d\b|run_[0-9a-f]|LP\d{7,18}", re.I)
#: words the product does not show to a user (R-1 copy rule)
JARGON = re.compile(r"agent|trợ lý|archetype", re.I)  # naming-ignore: the banned display words this test checks for (P4 R-1)
def _load(path: Path) -> dict:
    return json.loads(path.read_text("utf-8"))
def _fragment() -> dict:
    return _load(PACKS / "authoring/fragments/wf_ams_sr_01_2.json")
def _pack() -> dict:
    return _load(PACKS / PACK_FILE)
def _wf(pack: dict | None = None, wf_id: str = WF) -> dict:
    return next(w for w in (pack or _pack())["workflows"] if w["id"] == wf_id)
def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in _wf()["definition"]["steps"]}
def _w1() -> dict:
    return _load(PACKS / "ams-w1-ticket-coordination.json")
def _rules() -> list[dict]:
    return [r for r in next(t for t in _w1()["tables"] if t["name"] == "ams_required_fields")["rows"] if r["use_case"] == "SR-01.2"]
_COMPILED: dict = {}
def _derive(step_id: str, row: dict) -> dict:
    """The one record of ``step_id`` (a column_derive / rule_table_decision step) on ``row``, by the repo's engine."""
    if not _COMPILED:
        _COMPILED.update({s["id"]: s for s in compiled_definition(load_pack_file(PACK_FILE), WF)["steps"]})
    spec = _COMPILED[step_id]["config"]["skill_spec"]
    out = _interpret(spec, {"rows": [row]} if step_id != "s02a_detect" else {"facts": [row]}, "run_t", step_id)
    frame = next(iter(out.values()))
    return (frame.get("records") or [frame])[0] if isinstance(frame, dict) and "records" in frame else frame
# ── the fragment replaces the generated 1.2.7, and nothing of it is left ────────────────────────
def test_the_fragment_replaces_the_draft_and_is_what_the_pack_ships():
    overlay = _load(PACKS / f"authoring/{STEM}.json")
    assert overlay["workflows"][WF] == {"deploy": False} and WF in overlay["include_workflows"]
    shipped, frag = _wf(), _fragment()["workflow"]
    for key in ("id", "name", "version", "status", "data_classes", "data_purpose", "golden", "intent", "description", "source_ref"):
        assert shipped[key] == frag[key], key
    assert shipped["version"] == "2.4.3" and shipped["status"] == "published"
    assert shipped["data_classes"] == ["customer_personal_data", "health_data", "ticket", "ticket_attachment"]
    assert shipped["golden"] == "services/tests/fixtures/workflow_golden/wf_ams_sr_01_2.jsonl"
    assert "Nghị định 13/2023" in shipped["data_purpose"] and "không ghi RSA" in shipped["data_purpose"]
    got = [s["id"] for s in shipped["definition"]["steps"]]
    assert got == [s["id"] for s in frag["definition"]["steps"]]
    assert got == ["s00a_jira_get_issue", "s00m_monitor_email", "s00r_required_agent_comments", "s00r_required", "s00v_requester_version",
                   "s00b_ticket_facts", "s00p_get_person_by_phone", "s00q_phone_resolved",
                   "s00c_image_candidates", "s00d_jira_get_attachment", "s00e_image_ocr", "s00f_image_check",
                   "s01a_get_person_by_lcv", "s01c_search_person_name", "s01b_customer_facts",
                   "s02a_detect", "s02c_evidence", "s02d_ticket_text", "s02e_handoff"]
    assert shipped["definition"]["steps"] == frag["definition"]["steps"]  # the finish adds nothing to the steps
    assert shipped["definition"]["mcp_server_strategies"] == frag["definition"]["mcp_server_strategies"]
def test_only_the_handoff_only_inputs_differ_between_the_fragment_and_the_pack():
    """The widened inputs are the generator's work on the finished pack (``widen_contracts``), not the fragment's."""
    frag = {i["name"]: i for i in _fragment()["workflow"]["definition"]["inputs"]}
    shipped = {i["name"]: i for i in _wf()["definition"]["inputs"]}
    assert {n for n in shipped if n not in frag} == {"customer_phone", "message_date", "channel", "message_content"}
    assert all(shipped[n] == frag[n] for n in frag)
    for n in ("customer_phone", "message_date", "channel", "message_content"):
        assert shipped[n]["handoff_only"] is True and shipped[n]["required"] is False and shipped[n]["advanced"] is True, n
    for item in shipped.values():
        assert (item.get("handoff_only") is True) == ("quy trình này không dùng" in str(item.get("note") or "")), item["name"]
    assert [i["name"] for i in shipped.values() if i.get("required")] == ["issue_key", "project_key", "issue_type", "monitor"]
    mon = shipped["monitor"]
    assert mon["x-agentos-options-from"] == {"label": "label", "table": "ams_monitors", "value": "username"} and not mon.get("handoff_only")
def test_nothing_of_the_generated_1_2_7_is_left():
    text = json.dumps(_wf()["definition"], ensure_ascii=False)
    steps = _steps()
    assert not {"s01_get_customer", "s02a_get_customer", "s02b_jira_get_attachment", "s02c_compare", "s03_approval",
                "s04_update_customer", "s06a_jira_add_comment", "s06b_handoff"} & set(steps)
    for word in ("update_customer", "jira_add_comment", "jira-confluence", "rsa-vaccine", "wf_ams_w1_04",
                 "mcp_rsa_"):
        assert word not in text, word
# ── R-1: reads one tool, writes nothing, asks no approval, runs no model ────────────────────────
def test_the_workflow_uses_only_the_three_read_tools_asks_no_approval_and_runs_no_model():
    pack, wf, steps = _pack(), _wf(), _steps()
    skills = {s["skill_ref"]["skill_id"] for s in steps.values()}
    assert {s for s in skills if s.startswith("mcp_")} == {"mcp_jira_requester_read_jira_get_issue", "mcp_jira_jira_get_user_access", "mcp_jira_files_jira_get_attachment", SKILL, PHONE_SKILL, SEARCH_SKILL}
    assert not [s for s in steps.values() if s.get("type") in ("approval", "human_task") or "approver_role" in s]
    assert "approver_role" not in wf
    server = next(s for s in pack["mcp_servers"] if s["server_key"] == SERVER)
    assert (server["allow_tools"], server["token_strategy"], server["transport"], server["delegation_level"]) == ([TOOL], "user", "aegis", "L0")
    pserver = next(s for s in pack["mcp_servers"] if s["server_key"] == PHONE_SERVER)
    assert (pserver["allow_tools"], pserver["token_strategy"], pserver["transport"], pserver["delegation_level"]) == (
        [PHONE_TOOL], "user", "aegis", "L0")
    sserver = next(s for s in pack["mcp_servers"] if s["server_key"] == SEARCH_SERVER)
    assert (sserver["allow_tools"], sserver["token_strategy"], sserver["transport"], sserver["delegation_level"]) == (
        [SEARCH_TOOL], "user", "aegis", "L0")
    assert wf["definition"]["mcp_server_strategies"] == {
        "jira": "runner_pat", "jira-files": "runner_pat", SERVER: "item_actor_sso", PHONE_SERVER: "item_actor_sso", SEARCH_SERVER: "item_actor_sso"}
    jira_srv = next(s for s in pack["mcp_servers"] if s["server_key"] == "jira-requester-read")
    assert jira_srv["token_strategy"] == "runner_pat"
    compiled = compiled_definition(load_pack_file(PACK_FILE), WF)
    kinds = {op.get("kind") for s in compiled["steps"] for op in ((s.get("config") or {}).get("skill_spec") or {}).get("operations") or []}
    assert not kinds & {"extract", "llm_generate"}  # no model sees the data (R-12)
    called = {(s["skill_ref"]["skill_id"]) for s in steps.values() if s["skill_ref"]["skill_id"].startswith("mcp_")}
    assert called == {"mcp_jira_requester_read_jira_get_issue", "mcp_jira_jira_get_user_access", "mcp_jira_files_jira_get_attachment", SKILL, PHONE_SKILL, SEARCH_SKILL}
def test_the_customer_is_read_once_as_the_monitor_and_only_the_lcv_and_the_active_flag_are_used():
    read = _steps()["s01a_get_person_by_lcv"]
    assert read["skill_ref"] == {"skill_id": SKILL, "version": "1.1.0"}
    assert read["for_each"] == {"actor_from": "${cust.monitor_email}", "as": "cust", "max_items": 10, "on_item_error": "continue",
                                "over": "${s00q_phone_resolved.rows_derived.0.lcv_lookup}"}
    assert read["guard"] == "s00q_phone_resolved.rows_derived.0.lcv_ready == 1" and read["params"] == {"lcv_id": "${cust.lcv_id}"}
    phone_read = _steps()["s00p_get_person_by_phone"]
    assert phone_read["skill_ref"] == {"skill_id": PHONE_SKILL, "version": "1.0.0"}
    assert phone_read["guard"] == "s00b_ticket_facts.rows_derived.0.need_phone_lookup == 1"
    assert phone_read["params"] == {"mobile_phone": "${cust.mobile_phone}"}
    contract = _load(ROOT / "tools/mcp_mock/fixtures/vac-person-lookup.json")["tools"][0]
    top = set(contract["output_schema"]["properties"])
    assert contract["name"] == TOOL and contract["effects"] == "read"
    blob = json.dumps(_steps()["s01b_customer_facts"]["inputs"])
    used = set(re.findall(r"s01a_get_person_by_lcv\.items\.0\.(\w+)", blob))
    assert used == {"personId", "lcvId", "isActive", "status", "nationalVaccineCode"} and used <= top  # no name, phone, birth date
def test_the_inactive_person_of_the_mock_is_inactive_and_has_no_name_or_phone():
    contract = _load(ROOT / "tools/mcp_mock/fixtures/vac-person-lookup.json")["tools"][0]
    person = contract["fixture_overrides"][LP_INACTIVE]
    assert person["lcvId"] == LP_INACTIVE and person["isActive"] is False
    assert contract["fixture_overrides"][LP]["isActive"] is True
    assert not [k for k in contract["output_schema"]["properties"] if re.search(r"name|phone|birth", k, re.I)]
# ── R-5: ONE hand-off, to W1-02, both sides ─────────────────────────────────────────────────────
def test_the_only_hand_off_is_the_w1_02_card():
    definition = _wf()["definition"]
    handoffs = [s for s in definition["steps"] if s["skill_ref"]["skill_id"] == "workflow_handoff"]
    assert [s["id"] for s in handoffs] == ["s02e_handoff"]
    p = handoffs[0]["params"]
    assert handoffs[0]["skill_ref"]["version"] == "1.3.0"
    assert p["allowed_targets"] == ["wf_ams_w1_02"] and p["target_workflow"] == "wf_ams_w1_02" and p["single_card"] is True
    assert p["business_keys"] == ["assignee", "assignee_team", "awaiting_requester", "confirmed", "pl", "monitor", "reply_cause", "reply_result"]
    assert p["item_key"] == "${issue_key}:conclusion"
    assert p["item_version"] == "${s00v_requester_version.rows_derived.0.version}"
    assert handoffs[0]["guard"] == "s02d_ticket_text.rows_derived.0.verdict in ['matched', 'already_inactive', 'no_customer', 'image_desc_mismatch', 'tcqg_mismatch', 'name_mismatch', 'need_lp', 'title_desc_mismatch', 'missing_info']"
def test_w1_02_accepts_and_consumes_every_key_the_hand_off_sends():
    """Both sides: the keys of ``handoff_inputs`` (this workflow) ↔ the inputs W1-02 declares and reads (the W1 pack)."""
    sent = _steps()["s02e_handoff"]["params"]["handoff_inputs"]
    w1_02 = _wf(_w1(), "wf_ams_w1_02")
    declared = {i["name"]: i for i in w1_02["definition"]["inputs"]}
    assert set(sent) <= set(declared), sorted(set(sent) - set(declared))
    body = json.dumps(w1_02["definition"]["steps"], ensure_ascii=False)
    for key in sent:  # declared AND read by a step (a key W1-02 declares but never reads would be a silent drop)
        assert re.search(rf"(?<![A-Za-z0-9_.]){key}(?![A-Za-z0-9_])", body), key
    assert declared["reply_only"]["type"] == "boolean" and declared["evidence_files"]["type"] == "array"
    assert "proof_note" in sent and "proof_note" in declared
    for key in _steps()["s02e_handoff"]["params"]["business_keys"]:
        assert key in sent, key
    assert "epic" in sent and "labels" not in sent  # Epic VADS-35725 on matched lane (as SR-18.1)
    assert sent["issue_type_to"] == "${s02d_ticket_text.rows_derived.0.issue_type_to}"
    assert sent["monitor"] == "${monitor}"  # #2218: pass the chosen AMS Monitor username to W1-02
def _w1_01_handoff_keys() -> list[str]:
    step = next(s for s in _wf(_w1(), "wf_ams_w1_01")["definition"]["steps"] if s["id"] == "s07c_action")
    return sorted(step["params"]["handoff_inputs"])
def _supplied(keys) -> dict:
    required = {"issue_key": "VADS-1", "project_key": "VADS", "issue_type": "Support Request", "monitor": "110803"}
    return {k: required.get(k) for k in keys}
def test_every_key_w1_01_hands_over_is_declared_by_this_workflow(monkeypatch):
    """Both sides: W1-01 ``s07c_action`` sends ONE key set to every target; the platform refuses an undeclared key at run time."""
    from contextlib import nullcontext
    from types import SimpleNamespace
    from services.runtime.tools import table_options
    from services.runtime.triggers.targets import check_declared_inputs
    monitors = next(t for t in _w1()["tables"] if t["name"] == "ams_monitors")["rows"]
    monkeypatch.setattr(table_options, "load_table_choices", lambda _c, raw, **_kw: (
        [SimpleNamespace(value=r["username"]) for r in monitors] if raw.get("table") == "ams_monitors" else []))
    keys = _w1_01_handoff_keys()
    assert {"channel", "customer_phone", "message_content", "message_date"} <= set(keys)
    assert not set(keys) - {i["name"] for i in _wf()["definition"]["inputs"]}
    check_declared_inputs(_wf()["definition"], _supplied(keys), store=SimpleNamespace(_conn=nullcontext), tenant_id="long_chau")  # does not raise
def test_the_check_is_red_when_the_four_widened_inputs_are_removed():
    from services.runtime.triggers.targets import SpawnRefused, check_declared_inputs
    definition = json.loads(json.dumps(_wf()["definition"]))
    gone = {"channel", "customer_phone", "message_content", "message_date"}
    definition["inputs"] = [i for i in definition["inputs"] if i["name"] not in gone]
    with pytest.raises(SpawnRefused) as err:
        check_declared_inputs(definition, _supplied(_w1_01_handoff_keys()))
    assert all(name in str(err.value) for name in gone)
# ── R-2 (#2398): ONE source for the code pattern; the facts, by the repo's engine ───────────────
def test_the_w1_gate_rows_are_the_image_and_one_two_branch_customer_code_row():
    rows = {r["field"]: r for r in _rules()}
    assert list(rows) == ["customer_code", "description"]
    assert "|" in rows["customer_code"]["pattern"] and rows["description"]["source"] == "text"
    text = json.dumps(_steps()["s00b_ticket_facts"], ensure_ascii=False)
    assert "s00r_required.rows_derived.0.rules" in text and "lp\\\\d" not in text  # the pattern is read from the gate row, not copied
def _facts(ticket: str, *, typed: str = "", present=(1, 1), complete: int = 1, monitor: str = MONITOR, error: str = "",
           attachments=IMG, attachment_typed: str = "", summary: str = "", description: str = "",
           comments=(), excluded_indexes: str = "") -> dict:
    rules = _rules()
    row = {"attachment_typed": attachment_typed, "attachments": attachments, "cc_typed": typed,
           "comments": list(comments), "description": description, "excluded_indexes": excluded_indexes,
           "gate_complete": complete, "gate_missing": "" if complete else "mô tả lỗi (mục Mô tả)", "key": ticket.lower(),
           "monitor_email_raw": monitor, "present": list(present), "rules": rules, "summary": summary,
           "ticket_error": error, "ticket_raw": ticket}
    return _derive("s00b_ticket_facts", row)
def test_one_lp_code_is_looked_up_with_the_monitor_and_the_name_is_copied_as_written():
    got = _facts(f"||*Mô tả*|{LP.lower()} - {NAME}\nnhờ vô hiệu hóa profile|")
    assert (got["cc"], got["cc_ok"], got["ready"], got["pre_stop"]) == (LP, 1, 1, "")
    assert got["lookup"] == [{"lcv_id": LP, "monitor_email": MONITOR}]
    assert got["ticket_name"] == NAME and got["image_names"] == "chung_tu_1.jpg"
def test_the_name_stops_before_a_digit_so_a_phone_is_never_copied():
    got = _facts(f"||*Mô tả*|{LP} - {NAME} - 091 234 5678 - nhờ khóa profile|")
    assert got["ticket_name"] == NAME and not re.search(r"\d", got["ticket_name"])
    assert _facts(f"||*Mô tả*|Khách {LP} nhờ ngừng hoạt động|")["ticket_name"] == ""  # no «LP… - Họ tên»: no name, and not a stop
    assert _facts(f"||*Mô tả*|Khách {LP} nhờ ngừng hoạt động|")["ready"] == 1
@pytest.mark.parametrize("text, typed, why", [
    ("||*Mô tả*|" + ", ".join(f"LP9000000000000000{i:02d}" for i in range(1, 12)) + " nhờ vô hiệu hóa|", "", "over 10 LP codes"),
    ("||*Mô tả*|0912345678 và 0912345611 nhờ vô hiệu hóa|", "", "two phones without LP"),
    (f"||*Mô tả*|{LP} nhờ vô hiệu hóa|", "BADCODE", "an invalid typed code wins over the ticket's LP"),
])
def test_without_one_lp_or_one_phone_nothing_is_looked_up_and_the_ask_names_the_lp_code(text, typed, why):
    got = _facts(text, typed=typed)
    assert (got["ready"], got["lookup"], got["phone_lookup"], got["pre_stop"], got["complete"]) == (0, [], [], "need_lp", 0), why
    assert "mã LP" in got["missing_text"] and not re.search(r"\d{7}", got["missing_text"]), why
@pytest.mark.parametrize("text, typed, expect_phone", [
    ("||*Mô tả*|091 234 5678 - Nguyễn Thị Mẫu nhờ vô hiệu hóa|", "", "0912345678"),
    ("||*Mô tả*|+84 912 345 678 - Nguyễn Thị Mẫu nhờ vô hiệu hóa|", "", "0912345678"),
    (f"||*Mô tả*|{LP} nhờ vô hiệu hóa|", "0912345678", "0912345678"),
])
def test_a_single_phone_triggers_the_phone_lookup_instead_of_need_lp(text, typed, expect_phone):
    got = _facts(text, typed=typed)
    assert (got["ready"], got["need_phone_lookup"], got["phone"], got["lookup"], got["pre_stop"]) == (
        1, 1, expect_phone, [], "")
    assert got["phone_lookup"] == [{"mobile_phone": expect_phone, "monitor_email": MONITOR}]
def test_s00q_phone_resolved_branches():
    def _q(**kw):
        base = {"cc": "", "monitor_email": MONITOR, "need_phone_lookup": 1, "p_count": 1, "p_failed": 0,
                "p_lcv": LP, "p_members": [{"lcvId": LP}], "p_person": "p-0002", "p_status": "succeeded", "pre_stop": ""}
        return _derive("s00q_phone_resolved", {**base, **kw})
    one = _q()
    assert (one["pre_stop_resolved"], one["resolved_cc"], one["lcv_ready"]) == ("", LP, 1)
    assert one["lcv_lookup"] == [{"lcv_id": LP, "monitor_email": MONITOR}]
    multi = _q(p_members=[{"lcvId": LP}, {"lcvId": LP_INACTIVE}])
    assert (multi["pre_stop_resolved"], multi["lcv_ready"], multi["lcv_lookup"]) == ("need_lp", 0, [])
    empty = _q(p_lcv="", p_members=[], p_person="")
    assert (empty["pre_stop_resolved"], empty["lcv_ready"]) == ("no_customer", 0)
    err = _q(p_failed=1, p_status="failed", p_lcv="", p_members=[], p_person="")
    assert (err["pre_stop_resolved"], err["lcv_ready"]) == ("read_failed", 0)
    direct = _q(need_phone_lookup=0, cc=LP, p_count=0, p_status=None)
    assert (direct["pre_stop_resolved"], direct["resolved_cc"], direct["lcv_ready"]) == ("", LP, 1)
def test_the_gate_still_asks_when_the_customer_code_or_the_image_is_missing_so_it_is_not_need_lp():
    no_code = _facts("||*Mô tả*|khách chưa có mã nhờ vô hiệu hóa|", complete=0, present=(0, 1))
    assert (no_code["pre_stop"], no_code["ready"], no_code["lookup"]) == ("missing_info", 0, [])
    no_desc = _facts(f"|h3. +_*Mã KH*_+|{LP}|\n|h3. +_*Mô tả lỗi (Actual)*_+||", complete=0, present=(1, 0))
    assert (no_desc["pre_stop"], no_desc["ready"], no_desc["lookup"]) == ("missing_info", 0, [])
    # Image is optional: a ticket with LP + description and no attachments is ready
    no_image = _facts(f"||*Mô tả*|{LP} - Tên Khách nhờ vô hiệu hóa|", complete=1, present=(1, 1), attachments=[])
    assert no_image["pre_stop"] == "" and no_image["ready"] == 1
def test_a_typed_lp_code_wins_over_the_ticket():
    got = _facts("||*Mô tả*|khách chưa ghi mã|", typed=LP_INACTIVE.lower())
    assert (got["cc"], got["ready"]) == (LP_INACTIVE, 1)
@pytest.mark.parametrize("kwargs, expect", [({"error": "x"}, "read_failed"), ({"complete": 0, "present": (0, 1)}, "missing_info"),
                                            ({"complete": 0, "present": (1, 0)}, "missing_info"), ({"monitor": ""}, "no_monitor")])
def test_s00b_stops_before_any_lookup(kwargs, expect):
    got = _facts(f"||*Mô tả*|{LP} - {NAME}|", **kwargs)
    assert (got["pre_stop"], got["ready"], got["lookup"]) == (expect, 0, [])
# ── R-3: the verdict, for every case ────────────────────────────────────────────────────────────
def _s01b(*, person="p-0001", lcv=LP, active=True, rsa_status=None, tcqg="790000000000001", ticket_name=NAME, ticket_tcqg="", count=1, failed=0, status="succeeded", pre="", cc=LP) -> dict:
    return _derive("s01b_customer_facts", {"cc": cc, "count": count, "failed": failed, "issue_key": "VADS-1", "pre_stop": pre,
                                           "rsa_active": active, "rsa_lcv": lcv, "rsa_person": person, "rsa_status": rsa_status,
                                           "rsa_tcqg": tcqg, "status": status, "ticket_name": ticket_name, "ticket_tcqg": ticket_tcqg})
@pytest.mark.parametrize("kwargs, verdict", [
    ({}, "matched"), ({"active": "true"}, "matched"), ({"lcv": f" {LP.lower()} "}, "matched"),
    ({"active": False}, "already_inactive"), ({"active": "false"}, "already_inactive"),
    # V2 DTO PersonFullOuputDTOV2 on live CI: isActive omitted, EmmPersonStatus in status (0=UnVerify, 1=Verified, 2=Inactive)
    ({"active": None, "rsa_status": 0}, "matched"), ({"active": None, "rsa_status": 1}, "matched"),
    ({"active": None, "rsa_status": 2}, "already_inactive"), ({"active": None, "rsa_status": 99}, "read_failed"),
    ({"person": "", "lcv": "", "active": None}, "no_customer"),  # a successful call with an empty person
    ({"lcv": "LP900000000000000099"}, "read_failed"),  # another customer than the one on the ticket: nothing is concluded
    ({"active": None}, "read_failed"), ({"active": "yes"}, "read_failed"),  # no readable active flag or status
    ({"failed": 1, "status": "failed", "person": "", "lcv": "", "active": None}, "read_failed"),
    ({"status": "failed"}, "read_failed"), ({"count": 0, "person": "", "lcv": "", "active": None}, "read_failed"),
    ({"pre": "missing_info"}, "missing_info"), ({"pre": "no_monitor"}, "no_monitor"), ({"pre": "read_failed"}, "read_failed"),
    ({"ticket_tcqg": "790000000000001"}, "matched"),
    ({"ticket_tcqg": "790000000000999"}, "tcqg_mismatch"),
    ({"tcqg": None, "ticket_tcqg": "790000000000999"}, "tcqg_mismatch"),
])
def test_the_verdict_for_every_case(kwargs, verdict):
    got = _s01b(**kwargs)
    assert got["verdict"] == verdict, got
    assert (len(got["evidence_job"]) == 1) == (verdict in ("matched", "already_inactive", "tcqg_mismatch", "no_customer", "name_mismatch"))
def test_the_evidence_table_has_only_the_lp_code_the_state_and_the_result():
    job = _s01b(active=False, tcqg="790000000000011", ticket_name=NAME)["evidence_job"][0]
    assert job["rows"] == [{"code": LP, "name": NAME, "tcqg": "790000000000011", "state": "Đã inactive", "result": "Có trên hệ thống RSA Vaccine"}]
    assert job["header"] == [{"key": "VADS-1", "overall": "Mã LCV có trên hệ thống, đã inactive"}]
    assert _s01b(active=True)["overall"] == "Mã LCV có trên hệ thống, đang hoạt động"
    no_tcqg_no_name = _s01b(active=True, tcqg=None, ticket_name="")["evidence_job"][0]["rows"][0]
    assert no_tcqg_no_name["tcqg"] == "—" and no_tcqg_no_name["name"] == "—"
    ev = _steps()["s02c_evidence"]
    assert ev["skill_ref"] == {"skill_id": "table_evidence_image", "version": "1.1.0"}
    assert ev["inputs"]["title"] == "Kết quả kiểm tra thông tin KH theo ticket ${job.key}"
    assert "không phải ảnh chụp màn hình" not in ev["inputs"]["source_note"].lower()
    assert ev["params"]["columns"] == ["Mã LCV", "Tên KH", "Mã TCQG", "Trạng thái", "Kết quả"]
    assert ev["guard"] == "s01b_customer_facts.rows_derived.0.verdict in ['matched', 'already_inactive', 'tcqg_mismatch', 'no_customer', 'name_mismatch'] and s01b_customer_facts.rows_derived.0.has_evidence == 1"
    assert re.match(_steps()["s00v_requester_version"]["params"]["evidence_file_pattern"], "vac-customer-check-run_0123456789abcdef.png")
def test_the_rule_table_is_exclusive_and_returns_the_verdict_for_every_case():
    rules = _steps()["s02a_detect"]["params"]["rules"]
    assert [r["id"] for r in rules] == ["missing_info", "need_lp", "title_desc_mismatch", "no_monitor", "read_failed", "no_customer", "image_desc_mismatch", "tcqg_mismatch", "name_mismatch", "already_inactive", "matched"]
    assert all(len(r["conditions"]) == 1 and r["conditions"][0]["column"] == "verdict" for r in rules)
    for verdict in VERDICTS:
        assert [d["check_id"] for d in _derive("s02a_detect", {"verdict": verdict})] == [verdict], verdict
# ── R-4 / R-5: the texts, the hand-off values, the guards — for every verdict ───────────────────
def _s02d(verdict: str, **kw) -> dict:
    row = {"evidence_filename": "vac-customer-check-run_0123456789abcdef.png", "image_names": "chung_tu_1.jpg",
           "evidence_ref": "minio://golden/run_1/vac-customer-check-run_0123456789abcdef.png", "missing_text": "ảnh đính kèm",
           "reporter_name": "sangpt19", "ticket_name": NAME, "ticket_unread": 0, "verdict": verdict}
    return _derive("s02d_ticket_text", {**row, **kw})
@pytest.mark.parametrize("verdict", VERDICTS)
def test_requester_and_project_texts_have_no_ams_no_code_no_name_and_no_technical_word(verdict):
    out = _s02d(verdict)
    tech_team = re.compile(r"\bAMS\b|aegis|mcp|https?:|\b[45]\d\d\b|run_[0-9a-f]|LP\d{7,18}", re.I)
    for key in ("reply_result", "reply_cause", "reply_action", "reply_text", "reply_greeting", "ticket_note", "stop_reason"):
        text = out[key]
        tech_re = tech_team if (verdict == "already_inactive" and key == "reply_text") else TECHNICAL
        assert not tech_re.search(text) and NAME not in text and not JARGON.search(text), (verdict, key, text)
        if text:
            assert re.search(r"[ạảãàáâấầẩẫậăắằẳẵặéèẻẽẹêếềểễệíìỉĩịóòỏõọôốồổỗộơớờởỡợúùủũụưứừửữựýỳỷỹỵđ]", text), (key, text)
    text = out["team_comment"]
    assert not tech_team.search(text) and NAME not in text and not JARGON.search(text), (verdict, "team_comment", text)
    if text:
        assert re.search(r"[ạảãàáâấầẩẫậăắằẳẵặéèẻẽẹêếềểễệíìỉĩịóòỏõọôốồổỗộơớờởỡợúùủũụưứừửữựýỳỷỹỵđ]", text), ("team_comment", text)
def test_matched_goes_to_the_project_team_with_pl_vaccine_the_image_a_note_and_the_ticket_name_for_the_card_only():
    out = _s02d("matched")
    assert (out["pl"], out["assignee_team"], out["reply_only"], out["pl_classify_only"], out["skip_narrative"], out["skip_chain"]) == ("Vaccine", "rsa_vaccine", False, False, True, True)
    assert out["evidence_files"] == [{"ref": "minio://golden/run_1/vac-customer-check-run_0123456789abcdef.png",
                                      "filename": "vac-customer-check-run_0123456789abcdef.png"}]
    # Single merged comment via W1-02 team_comment (no separate W1-04 reply comment)
    assert (out["reply_result"], out["reply_cause"], out["reply_text"]) == ("", "", "")
    assert out["team_comment"] == (
        "Kiểm tra mã LCV của KH trên RSA Vaccine hiện đang hoạt động (Ảnh kết quả kiểm tra đính kèm ticket)\n"
        "Nhờ chị {assignee} hỗ trợ giúp."
    )
    assert "Dear" not in out["team_comment"] and "[~sangpt19]" not in out["team_comment"]
    assert out["proof_note"] == f"Họ tên ghi trên ticket (nguyên văn, do người yêu cầu nhập): {NAME}. Ảnh trên ticket: chung_tu_1.jpg."
    assert out["handoff_proof_note"].startswith("\n\n" + out["proof_note"]) and "đối chiếu" in out["handoff_proof_note"]
    assert NAME not in out["team_comment"] and NAME not in out["ticket_note"]
    assert "SR-01.2" not in out["team_comment"]
    assert "Không dựng được ảnh" in _s02d("matched", evidence_ref="")["team_comment"]  # a failed image still hands off
    assert _s02d("matched", evidence_ref="")["evidence_files"] == []
    no_name = _s02d("matched", ticket_name="")
    assert "Họ tên" not in no_name["proof_note"] and no_name["proof_note"].startswith("Ảnh trên ticket")
@pytest.mark.parametrize("verdict", ("already_inactive", "no_customer"))
def test_already_inactive_and_no_customer_only_reply_to_the_requester(verdict):
    out = _s02d(verdict)
    # Step 8 error/non-matched branches reply to requester without setting PL or Start Date.
    assert (out["reply_only"], out["pl"], out["pl_classify_only"], out["assignee_team"], out["ticket_note"]) == (True, "", False, "", "")
    assert out["reply_result"] and out["reply_cause"] and out["reply_action"]
    assert ("inactive" in out["reply_result"]) == (verdict == "already_inactive")
    if verdict == "already_inactive":
        base = "Hồ sơ khách hàng đã ghi nhận trạng thái inactive trên hệ thống RSA Vaccine"
        assert out["reply_text"] == f"{base} (ảnh kết quả kiểm tra đính kèm). Nhờ [~sangpt19] kiểm tra lại."
        assert _s02d("already_inactive", evidence_ref="")["reply_text"] == f"{base}. Nhờ [~sangpt19] kiểm tra lại."
        assert _s02d("already_inactive", reporter_name="")["reply_text"] == f"{base} (ảnh kết quả kiểm tra đính kèm). Nhờ anh/chị kiểm tra lại."
    else:
        assert out["reply_text"].startswith("Dear anh/chị [~sangpt19],")
def test_image_desc_mismatch_reply_wording():
    base = "Kiểm tra thông tin hình đính kèm và description đang không khớp chung khách hàng, nhờ"
    out = _s02d("image_desc_mismatch")
    assert (out["reply_only"], out["pl"], out["pl_classify_only"], out["assignee_team"], out["epic"], out["reply_text"]) == (True, "", False, "", "", f"{base} [~sangpt19] kiểm tra lại")
    assert _s02d("image_desc_mismatch", reporter_name="")["reply_text"] == f"{base} anh/chị kiểm tra lại"
@pytest.mark.parametrize("verdict", ("matched", "already_inactive", "no_customer", "image_desc_mismatch", "tcqg_mismatch", "name_mismatch", "title_desc_mismatch"))
def test_every_conclusion_hands_pl_vaccine_to_w1_02_and_only_matched_assigns_a_team(verdict):
    out = _s02d(verdict)
    sent = _steps()["s02e_handoff"]["params"]["handoff_inputs"]
    assert sent["pl"] == "${s02d_ticket_text.rows_derived.0.pl}" and sent["pl_classify_only"] == "${s02d_ticket_text.rows_derived.0.pl_classify_only}"
    assert out["pl"] == ("Vaccine" if verdict == "matched" else "")
    assert out["pl_classify_only"] is False and bool(out["assignee_team"]) is (verdict == "matched")
@pytest.mark.parametrize("verdict, epic", [("matched", "VADS-35725"), ("already_inactive", ""), ("no_customer", ""), ("image_desc_mismatch", ""), ("tcqg_mismatch", ""), ("name_mismatch", ""), ("need_lp", ""), ("title_desc_mismatch", "")])
def test_epic_vads_998_goes_to_w1_02_on_the_matched_lane_only(verdict, epic):
    """Same Epic pattern as SR-18.1 (#2732): s02d derives VADS-35725 on matched only, s02e hands it over to W1-02."""
    assert _s02d(verdict)["epic"] == epic
    assert _steps()["s02e_handoff"]["params"]["handoff_inputs"]["epic"] == "${s02d_ticket_text.rows_derived.0.epic}"
    w1_02 = _wf(_w1(), "wf_ams_w1_02")
    assert "epic" in {i["name"] for i in w1_02["definition"]["inputs"]}
    transform = next(s for s in w1_02["definition"]["steps"] if s["id"] == "s02e_transform")
    epic_ok = next(d["expr"] for d in transform["params"]["derivations"] if d["as"] == "epic_ok")
    assert epic_ok.startswith("bool(cell_text(col['epic']))")
def test_a_ticket_with_only_a_phone_or_many_lp_codes_hands_one_w1_02_card_asking_the_requester_for_one_lp_code():
    out = _s02d("need_lp")
    assert (out["handoff_assignee"], out["handoff_confirmed"], out["pl"], out["pl_classify_only"], out["reply_only"],
            out["assignee_team"], out["evidence_files"]) == ("sangpt19", False, "", False, False, "", [])
    assert "mã LP" in out["reply_cause"] and "mã LP" in out["ticket_note"] and out["reply_result"]
    assert not re.search(r"\d{7}", out["reply_result"] + out["reply_cause"] + out["ticket_note"])  # no phone, no code
    assert _s02d("need_lp", reporter_name="")["handoff_assignee"] is None
    for other in ("matched", "already_inactive", "no_customer"):
        assert _s02d(other)["handoff_assignee"] is None and _s02d(other)["handoff_confirmed"] is None, other
    handoff = _steps()["s02e_handoff"]
    sent = handoff["params"]["handoff_inputs"]
    assert sent["assignee"] == "${s02d_ticket_text.rows_derived.0.handoff_assignee?}"
    assert sent["confirmed"] == "${s02d_ticket_text.rows_derived.0.handoff_confirmed?}"
    state = {"s02d_ticket_text": {"rows_derived": [{"verdict": "need_lp"}]}}
    assert eval_guard_tristate(handoff["guard"], state) is True  # the card is sent, the run is not degraded
    assert handoff["params"]["target_workflow"] == "wf_ams_w1_02" and handoff["params"]["allowed_targets"] == ["wf_ams_w1_02"]
@pytest.mark.parametrize("verdict", STOPS)
def test_a_stop_hands_nothing_over_and_says_what_a_person_should_do(verdict):
    out = _s02d(verdict)
    assert out["stop_reason"] and (out["reply_result"], out["reply_cause"], out["reply_text"], out["pl"], out["ticket_note"]) == ("",) * 5
    if verdict == "read_failed":
        assert "Jira" in _s02d("read_failed", ticket_unread=1)["stop_reason"] and "hồ sơ khách" in out["stop_reason"]
def test_missing_info_hands_over_to_w1_02_with_sr221_style_reply_only_comment():
    out = _s02d("missing_info", missing_text="mô tả lỗi (mục Mô tả)")
    assert (out["reply_only"], out["pl"], out["pl_classify_only"], out["assignee_team"], out["epic"], out["stop_reason"]) == (
        True, "", False, "", "", "")
    assert out["reply_text"] == "Dear [~sangpt19], nhờ anh/chị bổ sung thêm thông tin còn thiếu: mô tả lỗi (mục Mô tả)."
    assert _s02d("missing_info", reporter_name="", missing_text="mô tả lỗi (mục Mô tả)")["reply_text"] == (
        "Dear anh/chị, nhờ anh/chị bổ sung thêm thông tin còn thiếu: mô tả lỗi (mục Mô tả).")
@pytest.mark.parametrize("verdict", VERDICTS)
def test_the_guards_and_the_degraded_case_of_each_verdict(verdict):
    steps = _steps()
    state = {"s01b_customer_facts": {"rows_derived": [{"verdict": verdict, "has_evidence": 1}]},
             "s02d_ticket_text": {"rows_derived": [{"verdict": verdict, "stop_reason": _s02d(verdict)["stop_reason"]}]}}
    assert eval_guard_tristate(steps["s02c_evidence"]["guard"], state) is (verdict in ("matched", "already_inactive", "tcqg_mismatch", "no_customer", "name_mismatch"))
    handoff = steps["s02e_handoff"]
    assert eval_guard_tristate(handoff["guard"], state) is (verdict in ("matched", "already_inactive", "no_customer", "image_desc_mismatch", "tcqg_mismatch", "name_mismatch", "need_lp", "title_desc_mismatch", "missing_info"))
    cases = [c for c in handoff["degrade_when_skipped"]["cases"] if eval_guard_tristate(c["when"], state) is True]
    assert [c["review"] for c in cases] == ([verdict] if verdict in STOPS else [])  # a conclusion is handed over, not degraded
    assert [c["review"] for c in handoff["degrade_when_skipped"]["cases"]] == list(STOPS)
    ready = {"s00q_phone_resolved": {"rows_derived": [{"lcv_ready": 0 if verdict in ("missing_info", "no_monitor", "need_lp") else 1}]}}
    assert eval_guard_tristate(steps["s01a_get_person_by_lcv"]["guard"], ready) is (verdict not in ("missing_info", "no_monitor", "need_lp"))
# ── R-1 copy rule: nothing a user reads carries the jargon ──────────────────────────────────────
def test_displayed_text_has_no_banned_v2_jargon_word():
    wf, d = _wf(), _wf()["definition"]
    texts = [wf["name"], wf["description"], d["name"], *wf["intent"]["examples"]]
    for item in d["inputs"]:
        texts += [str(item.get("label") or ""), str(item.get("note") or ""), str(item.get("x-agentos-pattern-reason") or "")]
    for rs in d["result_steps"]:
        assert rs.get("columns_only") is True, rs["step"]  # Playbook: never leak raw technical columns (evidence_filename/run_id)
        texts += [*(rs.get("labels") or {}).values(), *(v for m in (rs.get("value_labels") or {}).values() for v in m.values())]
    texts += [s["title"] for s in d["steps"]]
    assert texts and not [t for t in texts if JARGON.search(t)], [t for t in texts if JARGON.search(t)]
# ── the golden ──────────────────────────────────────────────────────────────────────────────────
def _golden(name: str) -> list[dict]:
    return [json.loads(ln) for ln in (GOLDEN / name).read_text("utf-8").splitlines() if ln.strip()]
V = "outputs.s02a_detect.decisions.0.check_id"
def test_the_golden_covers_every_verdict_and_never_writes_or_asks_an_approval():
    config, cases = _golden("wf_ams_sr_01_2.jsonl")[0]["golden_config"], _golden("wf_ams_sr_01_2.jsonl")[1:]
    assert config["workflow_id"] == WF and config["pack_id"] == STEM and config["synthetic"] is True and len(cases) >= 8
    check = "outputs.s02a_detect.decisions.0.check_id"
    assert {c["expect"]["decisions"][check] for c in cases} == set(VERDICTS)
    for c in cases:
        d = c["expect"]["decisions"]
        assert d["calls.jira-confluence.jira_add_comment"] == 0 and d["calls.rsa-vaccine.update_customer"] == 0, c["id"]
        assert d["writes"] == 0 and d["human_approvals"] == 0 and c["approvals"] == [], c["id"]
        phone_calls = d["calls.vac-person-lookup-by-phone.getVaccinePersonByPhone"]
        lcv_calls = d["calls.vac-person-lookup.getVaccinePersonByLcvId"]
        if phone_calls == 0:
            assert (lcv_calls == 0 if d[check] in ("missing_info", "need_lp", "title_desc_mismatch", "no_monitor") else 1 <= lcv_calls <= 10), c["id"]
        else:
            assert phone_calls == 1 and lcv_calls == (1 if d[check] in ("matched", "already_inactive") else 0), c["id"]
        target = d["outputs.s02e_handoff.target_workflow"]
        assert target == "wf_ams_w1_02" or target == {"$present": False}, c["id"]
        assert (target == "wf_ams_w1_02") == (d[check] in ("matched", "already_inactive", "no_customer", "image_desc_mismatch", "tcqg_mismatch", "name_mismatch", "need_lp", "title_desc_mismatch", "missing_info")), c["id"]  # ONE hand-off per conclusion
    ids = {c["id"] for c in cases}
    phone_multi = [c for c in cases if c["id"] == "sr012_need_lp_phone_only_multi_family_asks_for_lp_code"][0]["expect"]["decisions"]
    assert phone_multi[check] == "need_lp" and phone_multi["outputs.s02e_handoff.target_workflow"] == "wf_ams_w1_02"
    assert phone_multi["outputs.s02e_handoff.inputs.pl"] == "" and phone_multi["outputs.s02e_handoff.inputs.confirmed"] is False
    assert not re.search(r"\d{7}", json.dumps(phone_multi, ensure_ascii=False))  # the phone is not in any expected output
    assert {"sr012_matched_phone_only_single_profile", "sr012_already_inactive_phone_only",
            "sr012_need_lp_phone_only_multi_family_asks_for_lp_code", "sr012_no_customer_phone_only_404",
            "sr012_read_failed_phone_only_500", "sr012_matched_without_a_name_on_the_ticket"} <= ids
    named = [c for c in cases if c["id"] == "sr012_matched_active_with_ticket_name"][0]["expect"]["decisions"]
    assert NAME in named["outputs.s02e_handoff.inputs.proof_note"]  # the name on the card is the ticket's, byte for byte
def test_the_golden_passes_offline_and_the_broken_one_exits_non_zero(tmp_path, monkeypatch):
    from services.tests._w5_sr181_doubles import doubles
    doubles(monkeypatch)
    code, scores = run_and_score(GOLDEN / "wf_ams_sr_01_2.jsonl", tmp_path / "ok", PACK_FILE, tenant="long_chau")
    assert code == 0, json.dumps(scores["cases"], ensure_ascii=False)[:2000]
    m = scores["metrics"]
    assert m["decision_strict"] == 1.0 and m["evidence_rate"] == 1.0 and m["unapproved_writes"] == 0 and m["pii_hits"] == 0
    code, scores = run_and_score(GOLDEN / "wf_ams_sr_01_2_broken.jsonl", tmp_path / "bad", PACK_FILE, tenant="long_chau")
    assert code == 1 and scores["metrics"]["decision_strict"] == 0.0
def test_the_broken_golden_expects_what_the_old_definition_did():
    first = _golden("wf_ams_sr_01_2_broken.jsonl")[1]["expect"]["decisions"]
    assert first["calls.rsa-vaccine.update_customer"] == 1 and first["calls.jira-confluence.jira_add_comment"] == 1
    assert first["outputs.s02e_handoff.target_workflow"] == "wf_ams_w1_04"
    second = _golden("wf_ams_sr_01_2_broken.jsonl")[2]["expect"]["decisions"]
    assert second[V] == "matched" and second["outputs.s01b_customer_facts.rows_derived.0.verdict"] == "matched"  # an inactive profile is not «matched»


@pytest.mark.parametrize("text, expect", [
    (f"||*Mô tả*|{LP} - Nguyễn Thị Mẫu muốn inactive hồ sơ vì trùng|", "Nguyễn Thị Mẫu"),
    (f"||*Mô tả*|{LP} - Trần Văn Bê [~nguoi.dung] cảm ơn|", "Trần Văn Bê"),
    (f"||*Mô tả*|{LP} - Lê Thị Hoa {{note}} #12 nhờ khóa|", "Lê Thị Hoa"),
    (f"||*Mô tả*|{LP} - nhờ khóa profile|", ""),
])
def test_the_name_is_only_the_capitalised_words_after_the_lp_code(text, expect):
    got = _facts(text)["ticket_name"]
    assert got == expect and not re.search(r"[\[\]{}~#]", got) and len(got.split()) <= 6


def test_the_display_text_names_the_error_description_gate():
    wf = _wf()
    steps = {s["id"]: s for s in wf["definition"]["steps"]}
    assert "mô tả lỗi" in wf["description"].lower()
    assert "mô tả lỗi" in steps["s00r_required"]["title"].lower()
    missing_rule = next(r for r in steps["s02a_detect"]["params"]["rules"] if r["id"] == "missing_info")
    assert "mô tả lỗi" in missing_rule["reason"].lower()
    assert "mã khách hàng (mã LP hoặc SĐT" in wf["description"] and "và ảnh" in wf["description"]


def test_skip_chain_omits_digital_space_only_when_enabled():
    w1_02 = _wf(_w1(), "wf_ams_w1_02")
    skip_inp = next(i for i in w1_02["definition"]["inputs"] if i["name"] == "skip_chain")
    assert skip_inp["type"] == "boolean" and skip_inp["default"] is False and skip_inp["handoff_only"] is True
    assert _steps()["s02e_handoff"]["params"]["handoff_inputs"]["skip_chain"] == "${s02d_ticket_text.rows_derived.0.skip_chain}"
    assert _s02d("matched")["skip_chain"] is True

    w1_compiled = {s["id"]: s for s in compiled_definition(load_pack_file("ams-w1-ticket-coordination.json"), "wf_ams_w1_02")["steps"]}
    spec = w1_compiled["s02e_transform"]["config"]["skill_spec"]
    chain_map = next(t for t in _w1()["tables"] if t["name"] == "ams_pl_chain")["rows"]
    edit_fields = [
        {"id": "customfield_10530", "allowed_values": [{"id": "10531", "value": "Vaccine"}]},
        {"id": "customfield_11408", "allowed_values": [{"id": "20401", "value": "Vaccine"}]},
        {"id": "customfield_11114"}, {"id": "customfield_10101"}, {"id": "customfield_10403", "schema_type": "date"},
    ]
    base_row = {
        "assignee": "", "assignee_team": "", "chain_map": chain_map, "created": "2026-12-08T09:00:00.000+0700",
        "duedate_override": "", "edit_fields": edit_fields, "labels": [], "ticket_labels": [],
        "tracking_cfg": [{"label": "Oshin"}], "monitor": "ngannn8", "pl": "Vaccine", "priority": "High",
        "project_key": "VADS", "team_assignee": "", "ticket_note": "", "epic": "VADS-100", "pl_all": "Vaccine",
        "monitor_only": False, "fields_only_run": False, "pl_rows": [{"assignee": "anhblv1"}], "pl_dropped": [],
        "uc_unassigned": False, "ticket_monitor": "ngannn8", "conclusion_lane": True, "status_open": True,
        "run_started": "2026-12-08T09:05:00+07:00", "will_confirm": True, "confirmed_run": True,
        "pl_classify": False, "no_conclusion": False, "nc_reason": "", "issue_type_to": "",
        "issue_type_now": "Support Request", "reply_result": "", "reply_cause": "", "issue_key_in": "VADS-35211",
        "s02a_issue": {"key": "VADS-35211", "status": "Open", "summary": "Test", "created": "2026-12-08T09:00:00.000+0700", "issuetype": "Support Request"},
        "start_on_conclusion": "",
    }
    def _eval(skip_val):
        out = _interpret(spec, {"rows": [{**base_row, "skip_chain": skip_val}]}, "run_t", "s02e_transform")
        return next(iter(out.values()))["records"][0]

    skipped = _eval(True)
    assert skipped["skip_chain_on"] is True and skipped["chain_value"] == "" and skipped["note_chain"] == ""
    assert "customfield_11408" not in skipped["fields"]
    assert skipped["fields"]["customfield_10530"] == [{"id": "10531"}]

    for default_val in (False, None):
        kept = _eval(default_val)
        assert kept["skip_chain_on"] is False and kept["chain_value"] == "Vaccine" and kept["note_chain"] == ""
        assert kept["fields"]["customfield_11408"] == [{"id": "20401"}]


def test_vads_35239_start_date_is_written_and_title_desc_mismatch_uses_exact_comment():
    # 1) Start Date & awaiting_requester (#3158): only matched writes Start Date / Due date; Step 8 sets awaiting_requester=True
    sent = _steps()["s02e_handoff"]["params"]["handoff_inputs"]
    assert sent["start_on_conclusion"] == "${s02d_ticket_text.rows_derived.0.start_on_conclusion}" and sent["awaiting_requester"] == "${s02d_ticket_text.rows_derived.0.awaiting_requester}"
    for v in ("matched", "already_inactive", "no_customer", "image_desc_mismatch", "tcqg_mismatch", "name_mismatch", "need_lp", "title_desc_mismatch", "missing_info"):
        d = _s02d(v)
        assert (d["start_on_conclusion"], d["awaiting_requester"], d["issue_type_to"]) == ("today" if v == "matched" else "", v != "matched", "Support Request"), v
    for v in STOPS:
        assert (_s02d(v)["start_on_conclusion"], _s02d(v)["awaiting_requester"]) == ("", False), v

    w1_compiled = {s["id"]: s for s in compiled_definition(load_pack_file("ams-w1-ticket-coordination.json"), "wf_ams_w1_02")["steps"]}
    spec = w1_compiled["s02e_transform"]["config"]["skill_spec"]
    chain_map = next(t for t in _w1()["tables"] if t["name"] == "ams_pl_chain")["rows"]
    edit_fields = [
        {"id": "customfield_10530", "allowed_values": [{"id": "10531", "value": "Vaccine"}]},
        {"id": "customfield_11408", "allowed_values": [{"id": "20401", "value": "Vaccine"}]},
        {"id": "customfield_11114"}, {"id": "customfield_10101"}, {"id": "customfield_10403", "schema_type": "date"},
    ]
    row = {
        "assignee": "", "assignee_team": "", "chain_map": chain_map, "created": "2026-12-08T09:00:00.000+0700",
        "duedate_override": "", "edit_fields": edit_fields, "labels": [], "ticket_labels": [],
        "tracking_cfg": [{"label": "Oshin"}], "monitor": "ngannn8", "pl": "Vaccine", "priority": "High",
        "project_key": "VADS", "team_assignee": "", "ticket_note": "", "epic": "", "pl_all": "Vaccine",
        "monitor_only": False, "fields_only_run": False, "pl_rows": [{"assignee": "anhblv1"}], "pl_dropped": [],
        "uc_unassigned": False, "ticket_monitor": "ngannn8", "conclusion_lane": True, "status_open": False,
        "run_started": "2026-12-08T09:05:00+07:00", "will_confirm": False, "confirmed_run": False,
        "pl_classify": True, "no_conclusion": False, "nc_reason": "", "issue_type_to": "",
        "issue_type_now": "Support Request", "reply_result": "", "reply_cause": "", "issue_key_in": "VADS-35239",
        "s02a_issue": {"key": "VADS-35239", "status": "1. Confirm", "summary": "Test", "created": "2026-12-08T09:00:00.000+0700", "issuetype": "Support Request"},
        "skip_chain": True, "start_on_conclusion": "today",
    }
    w1_out = next(iter(_interpret(spec, {"rows": [{**row, "awaiting_requester": False}]}, "run_t", "s02e_transform").values()))["records"][0]
    assert w1_out["fields"]["customfield_10403"] == "2026-12-08" and w1_out["fields"]["customfield_10530"] == [{"id": "10531"}]
    assert w1_out["fields"].get("duedate") and "customfield_11408" not in w1_out["fields"]
    w1_err = next(iter(_interpret(spec, {"rows": [{**row, "pl": "", "pl_all": "", "pl_classify": False, "start_on_conclusion": "", "awaiting_requester": True}]}, "run_e", "s02e_transform").values()))["records"][0]
    assert not ({"duedate", "customfield_10403", "customfield_10530", "customfield_11408"} & set(w1_err["fields"]))

    # 2) Title vs Description mismatch detection (LP vs LP, Phone vs Phone, Name vs Name, and cross Phone vs LP)
    # Must fire EVEN WHEN WF-W1-01 hands over an LLM-extracted customer_code (VADS-35266: never fall through to no_customer)
    s_lp = f"[58032] Inactive KH {LP}"
    d_lp = f"||*Mô tả*|{LP_INACTIVE} - {NAME} nhờ vô hiệu hóa|"
    for typed_code in ("", LP, LP_INACTIVE, "LP900000000000000008"):
        f_lp = _facts(s_lp + "\n" + d_lp, typed=typed_code, summary=s_lp, description=d_lp)
        assert f_lp["title_desc_mismatch"] == 1 and f_lp["pre_stop"] == "title_desc_mismatch" and f_lp["ready"] == 0, typed_code

    s_ph = "[58032] Inactive KH 0100000202"
    d_ph = "||*Mô tả*|0100000211 nhờ vô hiệu hóa|"
    for typed_code in ("", "0100000202"):
        f_ph = _facts(s_ph + "\n" + d_ph, typed=typed_code, summary=s_ph, description=d_ph)
        assert f_ph["title_desc_mismatch"] == 1 and f_ph["pre_stop"] == "title_desc_mismatch", typed_code

    s_nm = f"[58032] Inactive KH {LP} - Nguyễn Thị Mẫu"
    d_nm = f"||*Mô tả*|{LP} - Trần Văn Bê nhờ vô hiệu hóa|"
    f_nm = _facts(s_nm + "\n" + d_nm, typed=LP, summary=s_nm, description=d_nm)
    assert f_nm["title_desc_mismatch"] == 1 and f_nm["pre_stop"] == "title_desc_mismatch"

    # Same LP + same name => not a mismatch
    f_ok = _facts(s_nm + "\n" + f"||*Mô tả*|{LP} - Nguyễn Thị Mẫu nhờ vô hiệu hóa|",
                  summary=s_nm, description=f"||*Mô tả*|{LP} - Nguyễn Thị Mẫu nhờ vô hiệu hóa|")
    assert f_ok["title_desc_mismatch"] == 0 and f_ok["pre_stop"] == "" and f_ok["ready"] == 1

    # Cross check: phone in Title, LP in Description — even when W1-01 passes phone or LP as customer_code
    s_x = "[58032] Inactive KH 0100000211"
    d_x = f"||*Mô tả*|{LP} nhờ vô hiệu hóa|"
    for typed_code in ("", LP, "0100000211"):
        f_x = _facts(s_x + "\n" + d_x, typed=typed_code, summary=s_x, description=d_x)
        assert f_x["cross_check"] == 1 and f_x["cross_lp"] == LP and f_x["need_phone_lookup"] == 1
        assert f_x["phone_lookup"] == [{"mobile_phone": "0100000211", "monitor_email": MONITOR}]
    q_mismatch = _derive("s00q_phone_resolved", {
        "cc": "", "cross_check": 1, "cross_lp": LP, "monitor_email": MONITOR, "need_phone_lookup": 1, "p_count": 1, "p_failed": 0,
        "p_lcv": LP_INACTIVE, "p_members": [{"lcvId": LP_INACTIVE}], "p_person": "p-0011", "p_status": "succeeded", "pre_stop": "",
    })
    assert q_mismatch["pre_stop_resolved"] == "title_desc_mismatch" and q_mismatch["lcv_ready"] == 0
    q_match = _derive("s00q_phone_resolved", {
        "cc": "", "cross_check": 1, "cross_lp": LP, "monitor_email": MONITOR, "need_phone_lookup": 1, "p_count": 1, "p_failed": 0,
        "p_lcv": LP, "p_members": [{"lcvId": LP}], "p_person": "p-0002", "p_status": "succeeded", "pre_stop": "",
    })
    assert q_match["pre_stop_resolved"] == "" and q_match["resolved_cc"] == LP and q_match["lcv_ready"] == 1

    # 3) Exact comment text & handoff shape
    out = _s02d("title_desc_mismatch", reporter_name="baobtg")
    assert (out["pl"], out["pl_classify_only"], out["reply_only"], out["assignee_team"], out["epic"], out["start_on_conclusion"]) == (
        "", False, True, "", "", "")
    assert out["reply_text"] == "Title và Description thông tin Khách hàng cần hỗ trợ đang không khớp, nhờ [~baobtg] kiểm tra lại"
    assert _s02d("title_desc_mismatch", reporter_name="")["reply_text"] == (
        "Title và Description thông tin Khách hàng cần hỗ trợ đang không khớp, nhờ anh/chị kiểm tra lại")


def test_header_and_latest_human_comment_priority_matches_sr_22_1():
    # 1) Matched Title & Description LP beats stale LP in older human comment (and stale typed code from W1-01)
    s_ok = f"[58032] Inactive KH {LP}"
    d_ok = f"||*Mô tả*|{LP} - {NAME} nhờ vô hiệu hóa|"
    old_cmts = [{"body": f"Trước đó ghi nhầm {LP_INACTIVE}"}]
    for typed_code in ("", LP_INACTIVE):
        got = _facts(f"{s_ok}\n{d_ok}\n{old_cmts[0]['body']}", typed=typed_code,
                     summary=s_ok, description=d_ok, comments=old_cmts)
        assert (got["header_lp"], got["cc"], got["cc_ok"], got["pre_stop"], got["ready"]) == (LP.lower(), LP, 1, "", 1), typed_code

    # 2) Single-sided Description LP beats stale LP in older comment
    s_none = "[58032] Inactive KH"
    got_single = _facts(f"{s_none}\n{d_ok}\n{old_cmts[0]['body']}", summary=s_none, description=d_ok, comments=old_cmts)
    assert (got_single["header_lp"], got_single["cc"], got_single["cc_ok"], got_single["pre_stop"], got_single["ready"]) == (
        LP.lower(), LP, 1, "", 1)

    # 3) Neither Title nor Description has LP => latest human comment LP wins (skipping excluded bot comment)
    d_none = "||*Mô tả*|Nhờ vô hiệu hóa profile khách hàng|"
    cmts = [
        {"body": f"Dear baobtg, kiểm tra {LP_INACTIVE} không tìm thấy"},  # index 0: excluded bot comment
        {"body": f"Nhờ kiểm tra mã {LP_INACTIVE}"},                       # index 1: older human comment
        {"body": f"Sửa lại mã đúng là {LP}"},                             # index 2: latest human comment
    ]
    got_cmt = _facts(f"{s_none}\n{d_none}\n{LP_INACTIVE}\n{LP}",
                     summary=s_none, description=d_none, comments=cmts, excluded_indexes="0")
    assert (got_cmt["header_lp"], got_cmt["latest_comment_lp"], got_cmt["cc"], got_cmt["pre_stop"], got_cmt["ready"]) == (
        "", LP.lower(), LP, "", 1)

    # 4) Phone-only tickets: matched/single-sided header phone beats stale comment phone (and stale comment LP)
    s_ph = "[58032] Inactive KH 0100000202"
    d_ph = "||*Mô tả*|0100000202 nhờ vô hiệu hóa|"
    ph_cmts = [{"body": f"Bình luận cũ 0100000211 và {LP_INACTIVE}"}]
    got_hph = _facts(f"{s_ph}\n{d_ph}\n0100000211\n{LP_INACTIVE}",
                     summary=s_ph, description=d_ph, comments=ph_cmts)
    assert (got_hph["header_phone"], got_hph["phone"], got_hph["cc"], got_hph["need_phone_lookup"], got_hph["pre_stop"]) == (
        "0100000202", "0100000202", "", 1, "")

    # Latest human comment phone wins when neither Title nor Description has LP/phone
    ph_only_cmts = [
        {"body": "SĐT cũ 0100000211"},
        {"body": "SĐT đúng 0100000202"},
    ]
    got_cph = _facts(f"{s_none}\n{d_none}\n0100000211\n0100000202",
                     summary=s_none, description=d_none, comments=ph_only_cmts)
    assert (got_cph["latest_comment_phone"], got_cph["phone"], got_cph["need_phone_lookup"], got_cph["pre_stop"]) == (
        "0100000202", "0100000202", 1, "")

    # 5) Two LPs in same Description or same latest comment are both looked up (up to 10 LCVs)
    d_two = f"||*Mô tả*|{LP} và {LP_INACTIVE} nhờ vô hiệu hóa|"
    got_two_desc = _facts(f"{s_none}\n{d_two}", summary=s_none, description=d_two)
    assert (got_two_desc["pre_stop"], got_two_desc["ready"], len(got_two_desc["lookup"])) == ("", 1, 2)

    two_in_latest = [{"body": f"Cũ {LP}"}, {"body": f"Mới {LP} và {LP_INACTIVE}"}]
    got_two_cmt = _facts(f"{s_none}\n{d_none}\n{LP}\n{LP_INACTIVE}",
                         summary=s_none, description=d_none, comments=two_in_latest)
    assert (got_two_cmt["pre_stop"], got_two_cmt["ready"], len(got_two_cmt["lookup"])) == ("", 1, 2)


def test_name_mismatch_via_vac_person_search_matches_vads_35307():
    def _s01b_with_name(*, ticket_name, items, total=1, status="succeeded", failed=0, count=1, active=True):
        return _derive("s01b_customer_facts", {
            "cc": LP, "count": 1, "failed": 0, "issue_key": "VADS-35307", "pre_stop": "",
            "rsa_active": active, "rsa_lcv": LP, "rsa_person": "p-0002", "rsa_status": None, "rsa_tcqg": "790000000000002",
            "status": "succeeded", "ticket_name": ticket_name,
            "name_search_count": count, "name_search_failed": failed, "name_search_status": status,
            "name_search_total": total, "name_search_items": items,
        })

    # 1) Ticket name disagrees with RSA name => name_mismatch (with 0-PII evidence table)
    mis = _s01b_with_name(ticket_name="Nguyễn Văn A", items=[{"lcvId": LP, "name": NAME, "members": []}])
    assert (mis["name_checked"], mis["name_ok"], mis["name_mismatch"], mis["verdict"], len(mis["evidence_job"])) == (
        1, 0, 1, "name_mismatch", 1)

    # 2) Accent / case / extra-space tolerant match => matched
    ok = _s01b_with_name(ticket_name="NGUYEN  THI  MAU", items=[{"lcvId": LP, "name": NAME, "members": []}])
    assert (ok["name_checked"], ok["name_ok"], ok["name_mismatch"], ok["verdict"]) == (1, 1, 0, "matched")

    # 3) Family member profile in members[] matches => matched
    fam = _s01b_with_name(ticket_name=NAME, items=[{
        "lcvId": "LP900000000000000020", "name": "Lê Văn Chủ",
        "members": [{"lcvId": LP, "name": NAME, "isHost": False}],
    }])
    assert (fam["name_checked"], fam["name_ok"], fam["name_mismatch"], fam["verdict"]) == (1, 1, 0, "matched")

    # 4) Search tool error => safe fallback (does not falsely report name_mismatch)
    err = _s01b_with_name(ticket_name="Nguyễn Văn A", items=[], total=0, status="failed", failed=1)
    assert (err["name_checked"], err["name_mismatch"], err["verdict"]) == (0, 0, "matched")

    # 5) Exact comment text & handoff shape for name_mismatch
    out = _s02d("name_mismatch", reporter_name="baobtg")
    assert (out["pl"], out["pl_classify_only"], out["reply_only"], out["assignee_team"], out["epic"],
            out["start_on_conclusion"], out["issue_type_to"]) == ("", False, True, "", "", "", "Support Request")
    assert out["reply_text"] == "Tên KH không trùng khớp LCV, nhờ [~baobtg] kiểm tra lại."
    assert _s02d("name_mismatch", reporter_name="")["reply_text"] == "Tên KH không trùng khớp LCV, nhờ anh/chị kiểm tra lại."


def test_vads_35458_tcqg_mismatch_and_name_before_lp():
    # Exact VADS-35458 shape: "<Name> - <LP> - <wrong 15-digit TCQG>" with 19-digit OA row
    desc = (
        f"||*Shop*|58005|\n"
        f"||*Mô tả*|Nguyễn Thị Mẫu - {LP} - 790000000000123\n"
        f"Khách hàng cần inactive profile trên RSA Vaccine|\n"
        f"||*Người báo*|baobtg|\n"
        f"||*OA*|1234567890123456789|"
    )
    summary = f"[AI-TEST] Hỗ trợ inactive profile khách hàng {LP}"
    facts = _facts(desc, summary=summary, description=desc)
    assert facts["cc"] == LP
    assert facts["ticket_name"] == "Nguyễn Thị Mẫu"
    assert facts["ticket_tcqg"] == "790000000000123"  # 19-digit OA ignored
    assert facts["title_desc_mismatch"] == 0

    # RSA has 790000000000001 != 790000000000123 => tcqg_mismatch (never matched/SM)
    cmp_bad = _s01b(tcqg="790000000000001", ticket_tcqg=facts["ticket_tcqg"], ticket_name=facts["ticket_name"])
    assert cmp_bad["tcqg_mismatch"] == 1 and cmp_bad["verdict"] == "tcqg_mismatch"
    assert len(cmp_bad["evidence_job"]) == 1
    assert cmp_bad["evidence_job"][0]["rows"][0]["result"] == "Mã TCQG không khớp"
    assert cmp_bad["evidence_job"][0]["rows"][0]["name"] == "Nguyễn Thị Mẫu"

    # Exact handoff shape: reply_only + pl_classify_only, NO SM team / Epic
    out = _s02d("tcqg_mismatch", reporter_name="baobtg")
    assert (out["pl"], out["pl_classify_only"], out["reply_only"], out["assignee_team"], out["epic"],
            out["start_on_conclusion"], out["issue_type_to"]) == ("", False, True, "", "", "", "Support Request")
    assert len(out["evidence_files"]) == 1
    assert "mã TCQG" in out["reply_text"] and "[~baobtg]" in out["reply_text"]

    # Human comment supplying the corrected TCQG overrides the wrong Description TCQG
    cmts = [{"author": "baobtg", "body": "em gửi lại mã TCQG: 790000000000001"}]
    fixed = _facts(desc, summary=summary, description=desc, comments=cmts)
    assert fixed["ticket_tcqg"] == "790000000000001"
    assert _s01b(tcqg="790000000000001", ticket_tcqg=fixed["ticket_tcqg"])["verdict"] == "matched"

    # Title TCQG vs Description TCQG disagreement => title_desc_mismatch
    s_other = f"[AI-TEST] Hỗ trợ inactive profile KH {LP} - 790000000000999"
    td = _facts(desc, summary=s_other, description=desc)
    assert td["title_desc_mismatch"] == 1 and td["pre_stop"] == "title_desc_mismatch"

    # Name-before-LP supports "KH: ..." prefix and rejects form label stop-words
    kh_desc = f"||*Mô tả*|KH: Trần Văn Bê - {LP} - 790000000000001|"
    assert _facts(kh_desc, summary=summary, description=kh_desc)["ticket_name"] == "Trần Văn Bê"
    stop_desc = f"||*Mô tả*|Mô tả - {LP}|"
    assert _facts(stop_desc, summary=summary, description=stop_desc)["ticket_name"] == ""
