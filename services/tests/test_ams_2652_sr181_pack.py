"""#2652 (spec ams-sr-18-1 R-1…R-5, R-9) — wf_ams_sr_18_1 2.0.0 «Hỗ trợ cập nhật thông tin khách hàng» in the W5 pack.

A hand-written fragment REPLACES the draft workflow of the same id (the overlay holds the draft back with
``deploy: false``, as SR-15.1 #2655): the ticket is read with jira-requester-read (the owner's secret), the Bước 4 gate is the W1
``ams_required_fields`` SR-18.1 rows (image, lcv_code, tcqg_code, shop_code), the person is read ONCE by the mã LCV as the ticket Monitor
(aegis ``vac-person-lookup`` / ``getVaccinePersonByLcvId``, ``item_actor_sso``), the verdict is a deterministic column, and EVERY conclusion goes through ONE
hand-off to WF-W1-02 (matched ⇒ PL Vaccine; mismatch / no_customer ⇒ ``reply_only``). No ``jira-confluence``, no hand-off to
W1-04, no write, no approval of its own. The behaviour is scored by the golden ``wf_ams_sr_18_1.jsonl``
(``test_s3_w5_golden.py``); this file pins what a golden cannot see: the shape of the pack, both sides of the hand-off, the
guards and derivations evaluated by the repo's own expression engine for every verdict, and the one source of the code patterns.
Red when reverted: the 1.2.7 definition (customer_code + dose_info required, s01_get_customer, jira_add_comment, hand-off to
WF-W1-04) or a W1-04 hand-off added back.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from services.runtime.specs.guard import eval_guard_tristate
from services.tests._golden_fake_engine import _interpret, compiled_definition, load_pack_file

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services/runtime/workforce_seed/packs"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
WF, STEM, PACK_FILE = "wf_ams_sr_18_1", "ams-w5-customer-vaccination-data", "ams-w5-customer-vaccination-data.json"
SERVER, TOOL = "vac-person-lookup", "getVaccinePersonByLcvId"
SKILL = "mcp_vac_person_lookup_get_vaccine_person_by_lcv_id"
STOPS = ("missing_info", "no_monitor", "read_failed")
READ = "s01a_get_person_by_lcv"
VERDICTS = ("matched", "mismatch", "no_customer", *STOPS)
LCV, T1, T2 = "LP900000000000000002", "790000000000001", "790000000000002"
REQ, BOT = "requester.mau", "worker.bot"
#: what a person reading the ticket must never see (AMS, a code, a system or protocol word)
TECHNICAL = re.compile(r"\bAMS\b|aegis|mcp|RSA|https?:|\b[45]\d\d\b|run_[0-9a-f]|LP\d{18}|(?<!\d)\d{15}(?!\d)", re.I)


def _load(path: Path) -> dict:
    return json.loads(path.read_text("utf-8"))


def _fragment() -> dict:
    return _load(PACKS / "authoring/fragments/wf_ams_sr_18_1.json")


def _pack() -> dict:
    return _load(PACKS / PACK_FILE)


def _wf(pack: dict | None = None, wf_id: str = WF) -> dict:
    return next(w for w in (pack or _pack())["workflows"] if w["id"] == wf_id)


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in _wf()["definition"]["steps"]}


def _w1_table(name: str) -> dict:
    return next(t for t in _load(PACKS / "ams-w1-ticket-coordination.json")["tables"] if t["name"] == name)


def _rules() -> list[dict]:
    return [r for r in _w1_table("ams_required_fields")["rows"] if r["use_case"] == "SR-18.1"]


_COMPILED: dict = {}


def _derive(step_id: str, row: dict) -> dict:
    """The one record of ``step_id`` (a column_derive / rule_table_decision step) on ``row``, by the repo's engine."""
    if not _COMPILED:
        _COMPILED.update({s["id"]: s for s in compiled_definition(load_pack_file(PACK_FILE), WF)["steps"]})
    spec = _COMPILED[step_id]["config"]["skill_spec"]
    out = _interpret(spec, {"rows": [row]} if step_id != "s02a_detect" else {"facts": [row]}, "run_t", step_id)
    frame = next(iter(out.values()))
    return (frame.get("records") or [frame])[0] if isinstance(frame, dict) and "records" in frame else frame


def _literal_row(step_id: str) -> dict:
    """The literal (non ``${…}``) part of the step's input row, as the pack ships it."""
    return {k: v for k, v in _steps()[step_id]["inputs"]["rows"][0].items() if not str(v).startswith("${")}


# ── the fragment replaces the draft, and nothing of 1.2.7 is left ───────────────────────────────


def test_the_fragment_replaces_the_draft_and_is_what_the_pack_ships():
    overlay = _load(PACKS / f"authoring/{STEM}.json")
    assert overlay["workflows"][WF] == {"deploy": False}  # the 1.2.7 draft is held back ...
    assert WF in overlay["include_workflows"]  # ... the fragment carries the body
    shipped, frag = _wf(), _fragment()["workflow"]
    for key in ("id", "name", "version", "status", "data_classes", "data_purpose", "golden", "intent"):
        assert shipped[key] == frag[key], key
    assert shipped["version"] == "2.11.1" and shipped["status"] == "published"
    assert shipped["data_classes"] == ["customer_personal_data", "health_data", "ticket", "ticket_attachment"]
    assert shipped["golden"] == "services/tests/fixtures/workflow_golden/wf_ams_sr_18_1.jsonl"
    got = [s["id"] for s in shipped["definition"]["steps"]]
    assert got == [s["id"] for s in frag["definition"]["steps"]]
    assert got == ["s00a_jira_get_issue", "s00r_required_agent_comments", "s00l_comment_history", "s00l_line_values",
                   "s00r_required", "s00v_requester_version", "s00b_ticket_facts", "s00c_image_candidates",
                   "s00d_jira_get_attachment", "s00e_image_ocr", "s00f_image_text", "s00g_image_gate", "s01a_get_person_by_lcv",
                   "s01b_customer_facts", "s02a_detect", "s02c_evidence", "s02d_ticket_text", "s02e_handoff"]
    assert shipped["definition"]["steps"] == frag["definition"]["steps"]  # the finish adds nothing to the steps


def test_the_handoff_only_inputs_are_the_w1_01_list_and_flagged_the_way_the_loader_expects():
    """The rule of test_handoff_only_inputs: flagged ⇔ the widened note; the list is the one SR-15.1 (same W1-01) ships."""
    inputs = _wf()["definition"]["inputs"]
    ref = _load(PACKS / "authoring/fragments/wf_ams_sr_15_1.json")["workflow"]["definition"]["inputs"]
    shared = [i["name"] for i in ref if i.get("handoff_only")]
    got = [i["name"] for i in inputs if i.get("handoff_only")]
    assert set(shared) <= set(got) and set(got) - set(shared) == {"customer_phone", "message_date", "channel", "message_content"}
    for item in inputs:
        assert (item.get("handoff_only") is True) == ("quy trình này không dùng" in str(item.get("note") or "")), item["name"]
        if item.get("handoff_only"):
            assert item["required"] is False and item["advanced"] is True, item["name"]


def test_nothing_of_the_old_definition_is_left():
    definition = _wf()["definition"]
    steps, text = _steps(), json.dumps(definition, ensure_ascii=False)
    assert not {"s01_get_customer", "s02a_jira_add_comment", "s02a_jira_add_comment_notice_approval", "s02b_handoff"} & set(steps)
    assert "mcp_rsa_get_customer" not in text and "rsa-by-project" not in text and "update_customer" not in text
    inputs = {i["name"]: i for i in definition["inputs"]}
    assert inputs["customer_code"]["required"] is False and inputs["customer_code"]["handoff_only"] is True
    assert inputs["dose_info"]["required"] is False and inputs["dose_info"]["handoff_only"] is True
    assert [i["name"] for i in definition["inputs"] if i.get("required")] == ["issue_key", "project_key", "issue_type"]
    assert _wf()["version"] != "1.2.7"


# ── R-1: no jira-confluence, no own approval, no write ──────────────────────────────────────────


def test_the_workflow_never_uses_jira_confluence_writes_or_asks_for_an_approval():
    wf, steps = _wf(), _steps()
    skills = {s["skill_ref"]["skill_id"] for s in steps.values()}
    assert not [s for s in skills if s.startswith("mcp_jira_confluence_")]
    assert {s for s in skills if s.startswith("mcp_")} == {"mcp_jira_requester_read_jira_get_issue", "mcp_jira_files_jira_get_attachment", SKILL}  # #2952: + the reporter's image
    assert "jira-confluence" not in json.dumps(wf["definition"])
    assert not [s for s in steps.values() if s.get("type") in ("approval", "human_task") or "approver_role" in s]
    assert "approver_role" not in wf
    assert not [sid for sid in steps if sid.endswith("_notice_approval")]
    for name in ("jira_add_comment", "jira_transition", "update_customer", "add_attachment"):
        assert name not in json.dumps(wf["definition"])


# ── R-5: ONE hand-off, to W1-02; W1-04 is the W1-02's business ──────────────────────────────────


def test_no_step_hands_off_to_w1_04_and_the_only_hand_off_is_the_w1_02_card():
    definition = _wf()["definition"]
    assert "wf_ams_w1_04" not in json.dumps(definition)
    handoffs = [s for s in definition["steps"] if s["skill_ref"]["skill_id"] == "workflow_handoff"]
    assert [s["id"] for s in handoffs] == ["s02e_handoff"]
    p = handoffs[0]["params"]
    assert handoffs[0]["skill_ref"]["version"] == "1.3.0"
    assert p["target_workflow"] == "wf_ams_w1_02" and p["allowed_targets"] == ["wf_ams_w1_02"]
    assert p["single_card"] is True
    assert p["business_keys"] == ["assignee_team", "pl", "monitor", "reply_cause", "reply_result"]
    assert p["item_key"] == "${issue_key}:conclusion"
    assert p["item_version"] == "${s00v_requester_version.rows_derived.0.version}"
    assert handoffs[0]["guard"] == "s02d_ticket_text.rows_derived.0.verdict in ['matched', 'mismatch', 'no_customer', 'image_mismatch', 'image_missing']"  # #2994
    assert [s["id"] for s in definition["steps"] if "reply_handoff" in s["id"] or "w104" in s["id"]] == []


def test_w1_02_accepts_and_consumes_every_key_the_hand_off_sends():
    """Both sides: the keys of ``handoff_inputs`` (this workflow) ↔ the inputs W1-02 declares and reads (the W1 pack)."""
    sent = _steps()["s02e_handoff"]["params"]["handoff_inputs"]
    w1_02 = _wf(_load(PACKS / "ams-w1-ticket-coordination.json"), "wf_ams_w1_02")
    declared = {i["name"]: i for i in w1_02["definition"]["inputs"]}
    assert set(sent) <= set(declared), sorted(set(sent) - set(declared))
    body = json.dumps(w1_02["definition"]["steps"], ensure_ascii=False)
    for key in sent:  # declared AND read by a step (a key W1-02 declares but never reads would be a silent drop)
        assert re.search(rf"(?<![A-Za-z0-9_.]){key}(?![A-Za-z0-9_])", body), key  # in a ${key?} or in a guard
    assert declared["reply_only"]["type"] == "boolean" and declared["evidence_files"]["type"] == "array"
    for key in _steps()["s02e_handoff"]["params"]["business_keys"]:
        assert key in sent, key  # a business key that is not sent would key the card on nothing
    assert "labels" not in sent  # nothing guessed; Epic is sent on the matched lane only (#2732, see the test below)


@pytest.mark.parametrize("verdict, epic", [("matched", "VADS-998"), ("mismatch", ""), ("no_customer", "")])
def test_epic_vads_998_goes_to_w1_02_on_the_matched_lane_only(verdict, epic):  # #2732
    """s02d derives the Epic per verdict (like pl / assignee_team), s02e passes it by PATH, W1-02 declares ``epic``
    and reads an empty one as «no Epic» (epic_ok needs a non-empty key) — the reply_only lanes never write an Epic."""
    assert _s02d(verdict)["epic"] == epic
    assert _steps()["s02e_handoff"]["params"]["handoff_inputs"]["epic"] == "${s02d_ticket_text.rows_derived.0.epic}"
    w1_02 = _wf(_load(PACKS / "ams-w1-ticket-coordination.json"), "wf_ams_w1_02")
    assert "epic" in {i["name"] for i in w1_02["definition"]["inputs"]}
    transform = next(s for s in w1_02["definition"]["steps"] if s["id"] == "s02e_transform")
    epic_ok = next(d["expr"] for d in transform["params"]["derivations"] if d["as"] == "epic_ok")
    assert epic_ok.startswith("bool(cell_text(col['epic']))")


# ── the read: one tool, as the Monitor ──────────────────────────────────────────────────────────


def test_the_customer_is_read_once_as_the_monitor_by_one_tool_and_the_ticket_by_the_owner():
    pack, definition = _pack(), _wf()["definition"]
    assert definition["mcp_server_strategies"] == {"jira-files": "skill_owner_secret", "jira-requester-read": "skill_owner_secret",
                                                          SERVER: "item_actor_sso"}  # #2952: jira-files = the reporter's images
    server = next(s for s in pack["mcp_servers"] if s["server_key"] == SERVER)
    assert (server["allow_tools"], server["token_strategy"], server["transport"], server["delegation_level"]) == ([TOOL], "user", "aegis", "L0")
    assert server["base_url"].endswith(f"/mcp/{SERVER}")
    read = _steps()["s01a_get_person_by_lcv"]
    assert read["skill_ref"] == {"skill_id": SKILL, "version": "1.0.0"}
    assert read["for_each"] == {"actor_from": "${cust.monitor_email}", "as": "cust", "max_items": 200, "on_item_error": "continue",
                                "over": "${s00b_ticket_facts.rows_derived.0.lookup}"}
    assert read["guard"] == "s00b_ticket_facts.rows_derived.0.ready == 1" and read["params"] == {"lcv_id": "${cust.lcv_id}"}


def test_the_skill_contract_keys_the_steps_read_exist_in_the_mock_contract_and_the_library():
    contract = _load(ROOT / "tools/mcp_mock/fixtures/vac-person-lookup.json")["tools"][0]
    top = set(contract["output_schema"]["properties"])
    assert contract["name"] == TOOL and top == {"personId", "lcvId", "customerId", "isHost", "isActive", "status", "lastSyncTcqg", "nationalVaccineCode"}
    assert contract["input_schema"]["required"] == ["lcvId"] and contract["fixture_by_argument"] == "lcvId"
    lib = _load(PACKS / "library-vac-sales.json")
    skill = next(s for s in lib["skills"] if s["skill_id"] == SKILL and s["version"] == "1.0.0")
    assert [p["name"] for p in skill["parameters"] if p.get("required")] == ["lcv_id"]
    assert {o["name"] for o in skill["spec"]["outputs"]} <= top
    skill11 = next(s for s in lib["skills"] if s["skill_id"] == SKILL and s["version"] == "1.1.0")
    assert {o["name"] for o in skill11["spec"]["outputs"]} == top
    blob = json.dumps(_steps()["s01b_customer_facts"]["inputs"])
    read = set(re.findall(rf"{READ}\.items\.0\.(\w+)", blob))
    assert read == {"personId", "lcvId", "nationalVaccineCode"} and read <= top
# ── R-2 (#2398): ONE source for the code patterns ───────────────────────────────────────────────


def test_the_w1_gate_rows_are_image_lcv_tcqg_and_shop_four_separate_rows():
    rows = {r["field"]: r for r in _rules()}
    assert list(rows) == ["image", "lcv_code", "tcqg_code", "shop_code"]
    assert rows["image"]["source"] == "image_attachment"
    assert rows["lcv_code"]["pattern"] == "(?<![a-z0-9])(?:lp|lcv)\\d+"  # #2806: LCV = mã LC Vaccine
    assert rows["tcqg_code"]["pattern"] == "(?<!\\d)\\d{15}(?!\\d)"  # digit-boundaried TCQG, no alternation
def _s00b_row(text: str, rules: list[dict] | None = None, **kw) -> dict:
    lit = _literal_row("s00b_ticket_facts")
    return {**lit, "description": text, "key": text.lower(), "ticket_raw": text, "rules": _rules() if rules is None else rules,
            "gate_complete": 1, "gate_missing": "", "monitor_email_raw": "monitor.mau@mock.example", "ticket_error": "",
            "summary": "", "comments": [], "excluded_indexes": "", "reporter": REQ, "reporter_name": "", **kw}
def test_s00b_reads_the_codes_with_the_pattern_of_the_gate_and_not_with_a_copy():
    for step in ("s00b_ticket_facts", "s00l_line_values", "s00r_required"):
        assert "lp\\\\d" not in json.dumps(_steps()[step], ensure_ascii=False), step
    assert "s00r_required.rows_derived.0.rules" in json.dumps(_steps()["s00b_ticket_facts"]["inputs"])
    assert "supplied" not in json.dumps(_steps()["s00b_ticket_facts"], ensure_ascii=False)  # no second source of the codes
    text = f"||*Shop*|58032|\n||*Mô tả*|khách {LCV}, mã TCQG {T1}|"
    got = _derive("s00b_ticket_facts", _s00b_row(text))
    assert (got["lcv_list"], got["tcqg_list"], got["lcv_id"]) == ([LCV.lower()], [T1], LCV)
    no_tcqg_row = [r for r in _rules() if r["field"] != "tcqg_code"]
    assert _derive("s00b_ticket_facts", _s00b_row(text, no_tcqg_row))["tcqg_list"] == []  # change the table row and the facts change: ONE source
@pytest.mark.parametrize("name, text, lcv, tcqg, lcv_id", [
    # the shapes of the sample tickets (synthetic values; spec «5 ticket mẫu»)
    ("34855_lcv_and_tcqg", f"||*Shop*|58032|\n||*Mô tả*|Đẩy LSTC cho khách {LCV}, mã {T1}|", [LCV.lower()], [T1], LCV),
    ("34879_lcv_and_two_tcqg", f"||*Shop*|58032|\n||*Mô tả*|Khách {LCV} có mã trùng, mã cần gỡ {T2}, MTCQG đúng {T1}|",
     [LCV.lower()], [T2, T1], LCV),
    ("34688_two_lcv_and_an_order_code", "||*Shop*|58032|\n||*SO/Chứng từ*|58002613731795850222234|\n"
     f"||*Mô tả*|Cập nhật thông tin khách tiêm sang mã LP900000000000000008, mã TCQG {T1}|\nmã cũ {LCV}",
     ["lp900000000000000008", LCV.lower()], [T1], "LP900000000000000008"),
    ("same_code_twice_counts_once", f"||*Mô tả*|{LCV} {LCV} và {T1} {T1}|", [LCV.lower()], [T1], LCV),
    ("only_a_tcqg_code", f"||*Mô tả*|Giám hộ không hiện đúng, mã tiêm chủng {T2}|", [], [T2], ""),
    ("16_digits_are_not_a_tcqg_code", "||*Mô tả*|mã 7900000000000011|", [], [], ""),
    ("no_code", "||*Mô tả*|nhờ kiểm tra thông tin khách|", [], [], ""),
    # #2824 (VADS-35232): RSA stores the LC Vaccine code as «LCV<số>» (LCV675385) ⇒ it is looked up exactly as written
    ("lcv_code_is_looked_up_as_written", f"||*Mô tả*|Gỡ {T1} ra khỏi LCV675385|", ["lcv675385"], [T1], "LCV675385"),
    ("lcv_and_lp_are_two_codes", f"||*Mô tả*|LCV675385 hay LP2048179, mã {T1}|", ["lcv675385", "lp2048179"], [T1], "LCV675385"),
])
def test_s00b_takes_every_code_on_the_ticket_and_the_lcv_to_look_up_prefers_the_one_of_the_description(name, text, lcv, tcqg, lcv_id):
    got = _derive("s00b_ticket_facts", _s00b_row(text))
    assert (got["lcv_list"], got["tcqg_list"], got["lcv_id"]) == (lcv, tcqg, lcv_id), name
    complete = 1 if lcv_id and tcqg else 0
    assert got["complete"] == complete
    assert got["ready"] == complete  # a lookup needs the mã LCV AND a mã TCQG to compare
    assert got["lookup"] == ([{"lcv_id": c.upper(), "monitor_email": "monitor.mau@mock.example"} for c in lcv] if complete else [])  # #2909: one per LCV
    if not complete:
        assert got["missing_text"] == ("mã LCV" if not lcv_id else "mã TCQG")
def test_s00b_lcv_to_look_up_is_the_first_lcv_of_the_description_then_the_first_lcv_anywhere():
    def pick(description: str, key: str) -> str:
        return _derive("s00b_ticket_facts", _s00b_row(description, ticket_raw=key, key=key.lower()))["lcv_id"]
    other = "LP900000000000000007"
    assert pick(f"mã {LCV} {T1}", f"{other} tiêu đề\nmã {LCV} {T1}") == LCV  # the title's code is not the description's
    assert pick(f"không có mã {T1}", f"{other} tiêu đề\nkhông có mã {T1}") == other  # else the first LCV anywhere
    assert pick("không có mã", f"{T1} tiêu đề\n{T2}") == ""  # a TCQG code is never a mã LCV to look up
@pytest.mark.parametrize("pre, expect", [
    ({"ticket_error": "x"}, "read_failed"),
    ({"gate_complete": 0}, "missing_info"),
    ({"monitor_email_raw": ""}, "no_monitor"),
])
def test_s00b_stops_before_any_lookup(pre, expect):
    text = f"||*Mô tả*|khách {LCV}, mã {T1}|"
    got = _derive("s00b_ticket_facts", _s00b_row(text, gate_missing="ảnh đính kèm", **pre))
    assert (got["pre_stop"], got["ready"], got["lookup"]) == (expect, 0, [])
# ── R-3: the verdict, by the repo's engine, for every case ──────────────────────────────────────


def _s01b(*, rsa_person="p-0001", rsa_lcv=LCV, rsa_tcqg=T1, lcv=(LCV.lower(),), tcqg=(T1,), count=None, failed=0, pre="") -> dict:
    """#2909: one RSA answer per LCV of the pairs; the first LCV is paired with the first TCQG, the others are existence-only."""
    pairs = [[c, tcqg[0] if k == 0 and tcqg else ""] for k, c in enumerate(lcv)]
    item = {"lcvId": rsa_lcv, "nationalVaccineCode": rsa_tcqg, "personId": rsa_person} if (rsa_person or rsa_lcv or rsa_tcqg) else {}
    return _derive("s01b_customer_facts", {"count": len(pairs) if count is None else count, "failed": failed, "issue_key": "VADS-1",
                                           "pre_stop": pre, "items": [item], "pairs": pairs})
@pytest.mark.parametrize("kwargs, verdict, bad", [
    ({}, "matched", []),
    ({"rsa_lcv": f" {LCV.lower()} ", "rsa_tcqg": f" {T1[:5]} {T1[5:]}"}, "matched", []),  # case / space insensitive
    ({"tcqg": ("790000000000077", T1)}, "mismatch", ["mã TCQG"]),  # the PAIRED code is compared, not any code of the ticket
    ({"lcv": ("lp900000000000000007", LCV.lower())}, "no_customer", None),  # #2909: every LCV is looked up, one has no answer
    ({"rsa_tcqg": "790000000000099"}, "mismatch", ["mã TCQG"]),  # found, the TCQG code differs ⇒ Bước 8 (sheet)
    ({"rsa_lcv": "LP900000000000000099"}, "no_customer", None),  # the answer is for another code: this LCV has no record
    ({"rsa_person": "", "rsa_lcv": "", "rsa_tcqg": ""}, "no_customer", None),  # an empty answer = no person with this code
    ({"failed": 1, "rsa_person": "", "rsa_lcv": "", "rsa_tcqg": ""}, "read_failed", None),  # a tool error: nothing is concluded
    ({"count": 0, "rsa_person": "", "rsa_lcv": "", "rsa_tcqg": ""}, "read_failed", None),
    ({"rsa_tcqg": ""}, "read_failed", None),  # a person without a TCQG code: nothing to compare, no «sai» reply to the requester
    ({"pre": "missing_info"}, "missing_info", None),
    ({"pre": "no_monitor"}, "no_monitor", None),
    ({"pre": "read_failed"}, "read_failed", None),
])
def test_the_verdict_for_every_case(kwargs, verdict, bad):
    got = _s01b(**kwargs)
    assert got["verdict"] == verdict, got
    if bad is not None:
        assert got["bad_kinds"] == bad
    jobs = got["evidence_job"]
    assert (len(jobs) == 1) == (verdict in ("matched", "mismatch"))  # an image only when a record was read and compared
    if jobs:
        assert jobs[0]["header"] == [{"key": "VADS-1", "overall": "Khớp" if verdict == "matched" else "Không khớp"}]
        assert {tuple(sorted(r)) for r in jobs[0]["rows"]} == {("lcv", "result", "system_tcqg", "ticket_tcqg")}
def test_the_evidence_table_has_only_codes_and_the_result_never_a_name_phone_or_birthday():
    got = _s01b(rsa_tcqg="790000000000099", lcv=(LCV.lower(),), tcqg=(T1,))
    rows = got["evidence_job"][0]["rows"]
    assert rows == [{"lcv": LCV, "ticket_tcqg": T1, "system_tcqg": "790000000000099", "result": "Không khớp"}]  # #2930: one row per customer
    ev = _steps()["s02c_evidence"]
    assert ev["skill_ref"] == {"skill_id": "table_evidence_image", "version": "1.1.0"}
    assert ev["params"]["columns"] == ["Mã LCV", "Mã TCQG trên ticket", "Mã TCQG trên hệ thống", "Kết quả"]
    assert [m["from"] for m in ev["params"]["column_map"]] == ["lcv", "ticket_tcqg", "system_tcqg", "result"]
    # #2930: only the table changes — the title, the Ticket / Kết luận block and the source line stay
    assert ev["inputs"]["title"] == "Kết quả đối chiếu mã khách hàng theo ticket ${job.key}"
    assert [i["label"] for i in ev["params"]["info"]] == ["Ticket", "Kết luận"]
    assert ev["inputs"]["source_note"].endswith("không phải ảnh chụp màn hình")
    assert ev["inputs"]["filename"] == "vac-customer-check-${run_id}.png"
    assert re.match(_steps()["s00v_requester_version"]["params"]["evidence_file_pattern"], "vac-customer-check-run_0123456789abcdef.png")
    assert ev["guard"] == "s01b_customer_facts.rows_derived.0.verdict in ['matched', 'mismatch']"
    assert ev["for_each"]["on_item_error"] == "continue"  # a failed image: no image, the hand-off still goes
    blob = json.dumps({k: ev[k] for k in ("inputs", "params")}, ensure_ascii=False).lower()  # what is drawn (the title only says what is left out)
    assert not re.search(r"họ tên|số điện thoại|ngày sinh|phone|birth|cccd", blob)


def test_the_rule_table_is_exclusive_and_returns_the_verdict_for_every_case():
    rules = _steps()["s02a_detect"]["params"]["rules"]
    assert [r["id"] for r in rules] == ["missing_info", "no_monitor", "read_failed", "no_customer", "image_mismatch", "image_missing", "image_unread", "mismatch", "matched"]
    assert all(len(r["conditions"]) == 1 and r["conditions"][0]["column"] == "verdict" for r in rules)
    assert {r["conditions"][0]["value"] for r in rules} == {*VERDICTS, "image_mismatch", "image_missing", "image_unread"}  # #2952, #2994, #3005
    for verdict in (*VERDICTS, "image_mismatch", "image_missing", "image_unread"):
        decisions = _derive("s02a_detect", {"verdict": verdict})
        assert [d["check_id"] for d in decisions] == [verdict], verdict


# ── R-5: the texts, the hand-off values, the guards — for every verdict ─────────────────────────


def _s02d(verdict: str, **kw) -> dict:
    row = {"bad_kinds": ["mã TCQG"], "evidence_filename": "vac-customer-check-run_0123456789abcdef.png",
           "evidence_ref": "minio://golden/run_1/vac-customer-check-run_0123456789abcdef.png", "lcv_checked": 1, "tcqg_checked": 1,
           "missing_text": "ảnh đính kèm", "reporter_name": "sangpt19",
           "lcv_pattern": next(r["pattern"] for r in _rules() if r["field"] == "lcv_code"),  # s00b reads it from the gate row (#2398)
           "request_text": f"Khách {LCV}, mã TCQG {T1}, nhờ dự án lấy log thao tác gỡ mã", "ticket_unread": 0, "verdict": verdict}
    return _derive("s02d_ticket_text", {**row, **kw})


@pytest.mark.parametrize("verdict", VERDICTS)
def test_requester_and_project_texts_have_no_ams_no_code_and_no_technical_word(verdict):
    out = _s02d(verdict)
    for key in ("reply_result", "reply_cause", "reply_action", "reply_text", "reply_greeting", "ticket_note", "stop_reason"):
        text = out[key]
        assert not TECHNICAL.search(text), (verdict, key, text)
        if text:
            assert re.search(r"[ạảãàáâấầẩẫậăắằẳẵặéèẻẽẹêếềểễệíìỉĩịóòỏõọôốồổỗộơớờởỡợúùủũụưứừửữựýỳỷỹỵđ]", text), (key, text)  # Vietnamese


def test_matched_goes_to_the_project_team_with_pl_vaccine_the_team_the_image_and_a_note():
    out = _s02d("matched")
    assert (out["pl"], out["assignee_team"], out["reply_only"]) == ("Vaccine", "rsa_vaccine", False)
    assert out["evidence_files"] == [{"ref": "minio://golden/run_1/vac-customer-check-run_0123456789abcdef.png",
                                      "filename": "vac-customer-check-run_0123456789abcdef.png"}]
    # #2824 (AMS anh Minh 08/12): the ticket goes to the project ⇒ no requester reply, one line for the SM, no LLM summary
    assert (out["reply_result"], out["reply_cause"], out["reply_text"]) == ("", "", "")
    assert out["team_comment"] == "Dear anh/chị {assignee}, nhờ anh/chị hỗ trợ cập nhật thông tin khách hàng cho yêu cầu này giúp AMS ạ." and out["skip_narrative"] is True  # #2922: W1-02 tags the SM it assigns
    assert "Bước 4" in out["ticket_note"] and "Yêu cầu theo ticket" in out["ticket_note"]
    assert "(mã trên ticket)" not in out["ticket_note"] and LCV not in out["ticket_note"] and T1 not in out["ticket_note"]
    no_image = _s02d("matched", evidence_ref="")
    assert no_image["evidence_files"] == [] and "Không dựng được ảnh" in no_image["ticket_note"]  # a failed image still hands off
    stuck = _s02d("matched", request_text=f"Khách:{LCV}")  # a code stuck to a word is not replaced token by token ⇒ the line is dropped
    assert LCV not in stuck["ticket_note"] and "Yêu cầu theo ticket" not in stuck["ticket_note"]
    for digits in ("0100000421", "000000000123", "58000000000000000000123"):  # phone-, ID- and order-shaped (synthetic): never re-written
        with_digits = _s02d("matched", request_text=f"Khách {LCV} gọi {digits}, nhờ dự án lấy log")
        assert digits not in with_digits["ticket_note"] and "Yêu cầu theo ticket" not in with_digits["ticket_note"], digits
    assert "Yêu cầu theo ticket" in _s02d("matched", request_text=f"Shop 58032, khách {LCV}")["ticket_note"]  # a shop code stays


# ── #2734: the project note drops the codes and the Jira line breaks (E2E CI 04/12, VADS-35059) ──
_ASK = "Nhờ anh chị hỗ trợ cập nhật thông tin khách tiêm giúp em ạ"
def _request_line(text: str) -> str:
    note = _s02d("matched", request_text=text)["ticket_note"]
    return next((x for x in note.split("\n") if x.startswith("Yêu cầu theo ticket")), "")
def test_the_request_line_has_no_code_no_dash_and_no_jira_line_break():  # the real ticket's shape
    line = _request_line(f"{LCV} - {'7' * 15} \\\\ {_ASK}")
    assert line == f"Yêu cầu theo ticket: {_ASK}."
    assert "\\" not in line and " - " not in line and "(mã trên ticket)" not in line
def test_a_jira_line_break_becomes_a_sentence_break_without_a_double_dot():
    assert _request_line("Dòng một. \\\\ Dòng hai \\\\ Ba.") == "Yêu cầu theo ticket: Dòng một. Dòng hai. Ba."
def test_codes_in_the_middle_of_a_sentence_are_removed_with_their_separators():
    line = _request_line(f"Khách {LCV} - {T1}, nhờ dự án lấy log")
    assert line == "Yêu cầu theo ticket: Khách nhờ dự án lấy log." and LCV not in line and T1 not in line
def test_a_request_of_only_codes_leaves_no_request_line():
    assert _request_line(f"{LCV} - {'7' * 15}") == ""
    assert _request_line(f"{LCV} \\\\ {'7' * 15}") == ""
def test_a_long_digit_run_that_is_not_a_code_still_drops_the_line():  # the #2730 privacy guard stays
    assert _request_line(f"Khách {LCV} gọi 0100000421, nhờ dự án") == ""
@pytest.mark.parametrize("lcv", ["LP5842266", "LP584226611", LCV])
def test_the_ticket_note_masks_the_lcv_with_the_pattern_of_the_gate_row_7_to_18_digits(lcv):  # #2730
    note = _s02d("matched", request_text=f"Khách {lcv}, mã TCQG {T1}, nhờ dự án lấy log")["ticket_note"]
    assert "(mã trên ticket)" not in note and lcv not in note and "Yêu cầu theo ticket" in note
    assert "Yêu cầu theo ticket" not in _s02d("matched", request_text=f"Khách:{lcv}")["ticket_note"]  # stuck to a word ⇒ line dropped
@pytest.mark.parametrize("verdict, kinds, what", [
    ("mismatch", ["mã TCQG"], "mã TCQG"), ("mismatch", ["mã LCV"], "mã LCV"), ("mismatch", ["mã LCV", "mã TCQG"], "mã LCV và mã TCQG"),
])
def test_mismatch_says_which_kind_does_not_match_and_asks_to_check_and_update_with_the_image(verdict, kinds, what):
    out = _s02d(verdict, bad_kinds=kinds)
    assert (out["pl"], out["assignee_team"], out["reply_only"], out["ticket_note"]) == ("", "", True, "")
    # #2922 (sheet AMS v02 «Kịch bản comment»): only «không khớp», no system value shown to the requester
    assert out["reply_text"] == (f"Dear anh/chị [~sangpt19], nhờ anh/chị check lại {what} trên ticket đang không khớp với thông tin check "
                                 f"được trên hệ thống (ảnh kết quả tra đính kèm ticket). Nếu vẫn cần cập nhật, anh/chị vui lòng cập nhật lại mô tả / ảnh đính kèm cho chính xác ạ.")
    assert what in out["reply_result"] and out["reply_greeting"] == "Dear anh/chị [~sangpt19],"
    assert (out["team_comment"], out["skip_narrative"]) == ("", False)
    assert len(out["evidence_files"]) == 1
    anonymous = _s02d(verdict, bad_kinds=kinds, reporter_name="")  # no reporter name ⇒ no «[~…]» mention
    assert anonymous["reply_greeting"] == "Dear anh/chị,"


def test_no_customer_replies_that_no_customer_has_the_code_and_asks_to_check_without_an_image():
    out = _s02d("no_customer", evidence_ref="")
    assert (out["pl"], out["reply_only"], out["evidence_files"]) == ("", True, [])
    # #2922 (sheet AMS v02 «Kịch bản comment»)
    assert out["reply_text"] == ("Dear anh/chị [~sangpt19], nhờ anh/chị check lại mã khách trên ticket: hệ thống "
                                 "không tìm thấy khách hàng có mã này. Nếu vẫn cần cập nhật, anh/chị vui lòng cập nhật lại mô tả / ảnh đính kèm cho chính xác ạ.")
    assert out["reply_result"] and out["reply_cause"] and out["team_comment"] == ""


@pytest.mark.parametrize("verdict", STOPS)
def test_a_stop_hands_nothing_over_and_says_what_a_person_should_do(verdict):
    out = _s02d(verdict)
    assert out["stop_reason"] and (out["reply_result"], out["reply_cause"], out["reply_text"], out["pl"]) == ("", "", "", "")
    if verdict == "read_failed":
        assert "Jira" in _s02d("read_failed", ticket_unread=1)["stop_reason"] and "hồ sơ khách" in out["stop_reason"]
    if verdict == "missing_info":
        assert "ảnh đính kèm" in out["stop_reason"]


@pytest.mark.parametrize("verdict", VERDICTS)
def test_the_guards_and_the_degraded_case_of_each_verdict(verdict):
    steps = _steps()
    state = {"s01b_customer_facts": {"rows_derived": [{"verdict": verdict}]},
             "s02d_ticket_text": {"rows_derived": [{"verdict": verdict, "stop_reason": _s02d(verdict)["stop_reason"]}]}}
    assert eval_guard_tristate(steps["s02c_evidence"]["guard"], state) is (verdict in ("matched", "mismatch"))
    handoff = steps["s02e_handoff"]
    assert eval_guard_tristate(handoff["guard"], state) is (verdict in ("matched", "mismatch", "no_customer"))
    cases = [c for c in handoff["degrade_when_skipped"]["cases"] if eval_guard_tristate(c["when"], state) is True]
    if verdict in STOPS:  # exactly one review code, and it is the verdict; the reason is the actionable one
        assert [c["review"] for c in cases] == [verdict]
        assert cases[0]["reason"] == "${s02d_ticket_text.rows_derived.0.stop_reason}"
    else:
        assert cases == []  # a conclusion is handed over, not degraded
    assert eval_guard_tristate(steps["s01a_get_person_by_lcv"]["guard"],
                               {"s00b_ticket_facts": {"rows_derived": [{"ready": 1 if verdict not in STOPS[:2] else 0}]}}) is (verdict not in STOPS[:2])


def test_every_stop_review_code_is_declared_once():
    codes = [c["review"] for c in _steps()["s02e_handoff"]["degrade_when_skipped"]["cases"]]
    assert codes == [*STOPS, "image_unread"]  # #3005: the image stop is covered in test_ams_2994_sr181_image_per_code.py


# ── the golden ──────────────────────────────────────────────────────────────────────────────────


def test_the_golden_covers_every_verdict_and_never_calls_jira_confluence_or_writes():
    lines = [json.loads(ln) for ln in (GOLDEN / "wf_ams_sr_18_1.jsonl").read_text("utf-8").splitlines() if ln.strip()]
    config, cases = lines[0]["golden_config"], lines[1:]
    assert config["workflow_id"] == WF and config["pack_id"] == STEM and config["synthetic"] is True
    check = "outputs.s02a_detect.decisions.0.check_id"
    assert {c["expect"]["decisions"][check] for c in cases} == {*VERDICTS, "image_missing", "image_mismatch", "image_unread"}  # #3005: the image cases are golden cases (OCR double)
    for c in cases:
        d = c["expect"]["decisions"]
        assert d["calls.jira-confluence.jira_add_comment"] == 0 and d["calls.rsa-vaccine.update_customer"] == 0, c["id"]
        assert d["writes"] == 0 and d["human_approvals"] == 0 and c["approvals"] == [], c["id"]
        called = d["calls.vac-person-lookup.getVaccinePersonByLcvId"]
        two = c["id"] == "sr181_image_of_one_of_two_codes"  # #3005: a ticket with two codes is read once per code
        assert called == (0 if d[check] in ("missing_info", "no_monitor") else 2 if two else 1), c["id"]
        target = d.get("outputs.s02e_handoff.target_workflow")
        assert target in (None, "wf_ams_w1_02", {"$present": False}), c["id"]
    matched = [c for c in cases if c["expect"]["decisions"][check] == "matched"]
    assert len(matched) >= 3 and all(c["expect"]["decisions"]["outputs.s02e_handoff.inputs.pl"] == "Vaccine" for c in matched)
    assert [json.loads(ln) for ln in (GOLDEN / "wf_ams_sr_18_1_broken.jsonl").read_text("utf-8").splitlines()][1:]


def test_the_broken_golden_expects_what_the_old_definition_did():
    lines = [json.loads(ln) for ln in (GOLDEN / "wf_ams_sr_18_1_broken.jsonl").read_text("utf-8").splitlines() if ln.strip()]
    wanted = {k for c in lines[1:] for k in c["expect"]["decisions"]}
    assert "outputs.s02e_handoff.target_workflow" in wanted and "calls.rsa-vaccine.update_customer" in wanted
    values = [c["expect"]["decisions"].get("outputs.s02e_handoff.target_workflow") for c in lines[1:]]
    assert "wf_ams_w1_04" in values


# ── the W5 pack around it ───────────────────────────────────────────────────────────────────────


def test_the_pack_keeps_the_other_servers_and_the_jira_confluence_entry_other_workflows_use():
    pack = _pack()
    servers = {s["server_key"] for s in pack["mcp_servers"]}
    assert {SERVER, "jira-requester-read", "jira-confluence", "rsa-vaccine"} <= servers  # the pack-level entry stays: other UCs use it
    assert f"workflow:{WF}" in pack["intent_labels"] and pack["pack_version"] == "1.0.1"
    assert [w["version"] for w in pack["workflows"] if w["id"] == WF] == ["2.11.1"]
    for other in ("wf_ams_sr_18_2", "wf_ams_sr_14_1", "wf_ams_sr_04_2", "wf_ams_sr_15_1"):
        assert _wf(pack, other)["id"] == other  # neighbours untouched


def test_the_binding_rows_of_the_template_name_the_new_tool_and_no_jira_confluence():
    rows = _load(ROOT / "docs/specs/_tools/dwf-tool-bindings.json")
    rows = rows.get("rows", rows)
    assert rows["SR-18.1#1"]["tools"] == {SERVER: [TOOL]} and rows["SR-18.1#1"]["verdict_pass1"] == "ok"
    assert rows["SR-18.1#2"]["tools"] == {} and "jira-confluence" not in json.dumps(rows["SR-18.1#2"]["tools"])
    assert "jira-confluence" in json.dumps(rows["SR-18.2#2"])  # the rows of the other use cases are untouched


# ── #2738: the code the requester corrects in a comment wins on the re-run (comment > description > title) ──


def _comment(body: str, created: str, author: str = REQ) -> dict:
    return {"author": author, "body": body, "created": created}


def _facts(description: str, comments: list[dict], *, excluded: str = "", summary: str = "") -> dict:
    return _derive("s00b_ticket_facts", _s00b_row(description, comments=comments, excluded_indexes=excluded, summary=summary))


def _verdict(facts: dict, rsa_lcv: str = LCV, rsa_tcqg: str = T1) -> str:
    return _derive("s01b_customer_facts", {"count": len(facts["pairs"]), "failed": 0, "issue_key": "VADS-1", "pre_stop": facts["pre_stop"],
                                           "items": [{"lcvId": rsa_lcv, "nationalVaccineCode": rsa_tcqg, "personId": "p-0001"}],
                                           "pairs": facts["pairs"]})["verdict"]
WRONG_T, WRONG_L = "790000000000099", "LP900000000000000099"


def test_a_correct_tcqg_in_a_requester_comment_wins_over_a_wrong_one_in_the_description():
    got = _facts(f"khách {LCV}, mã TCQG {WRONG_T}", [_comment(f"em gửi lại mã đúng {T1}", "2026-12-04T10:00:00")])
    assert (got["tcqg_pick"], got["tcqg_list"], got["tcqg_show"]) == (T1, [T1], T1)
    assert _verdict(got) == "matched"  # the wrong description code no longer matches by accident, the right comment code does
    assert _verdict(_facts(f"khách {LCV}, mã TCQG {WRONG_T}", [])) == "mismatch"


def test_a_correct_lcv_in_a_requester_comment_is_the_one_to_look_up():
    got = _facts(f"khách {WRONG_L}, mã {T1}", [_comment(f"mã LCV đúng là {LCV}", "2026-12-04T10:00:00")])
    assert (got["lcv_id"], got["lcv_pick"], got["lcv_show"]) == (LCV, LCV.lower(), LCV)
    assert got["lookup"] == [{"lcv_id": LCV, "monitor_email": "monitor.mau@mock.example"}]
    assert _facts(f"khách {WRONG_L}, mã {T1}", [])["lcv_id"] == WRONG_L  # no comment: the description, as before


def test_the_newest_requester_comment_with_a_code_wins():
    comments = [_comment(f"mã {WRONG_T}", "2026-12-04T09:00:00"), _comment(f"mã sửa {T1}", "2026-12-04T11:00:00"),
                _comment("cảm ơn em", "2026-12-04T12:00:00")]  # a newer comment without a code does not hide the code
    got = _facts(f"khách {LCV} mã {T2}", comments)
    assert got["tcqg_pick"] == T1 and got["lcv_pick"] == LCV.lower()  # no LCV in a comment: the description's
    assert _facts(f"khách {LCV}", list(reversed(comments)))["tcqg_pick"] == T1  # the order of the list does not matter, the time does


def test_an_agentos_comment_with_a_code_is_ignored():
    by_author = [_comment(f"mã {WRONG_T} {WRONG_L}", "2026-12-04T11:00:00", BOT)]  # #3087: the author name no longer decides, only the ledger
    got = _facts(f"khách {LCV}, mã {T1}", by_author)
    assert got["tcqg_pick"] == WRONG_T
    by_ledger = [_comment(f"mã {WRONG_T} {WRONG_L}", "2026-12-04T11:00:00", REQ)]  # the ledger (#2403) flags the comment as AgentOS's
    got = _facts(f"khách {LCV}, mã {T1}", by_ledger, excluded="0")
    assert (got["tcqg_pick"], got["lcv_pick"]) == (T1, LCV.lower())


def test_without_a_comment_the_description_then_the_title_as_before():
    got = _facts(f"khách {LCV}, mã {T1}", [])
    assert (got["lcv_list"], got["tcqg_list"], got["lcv_id"]) == ([LCV.lower()], [T1], LCV) and got["ready"] == 1
    got = _facts("không có mã", [], summary=f"{WRONG_L} tiêu đề {T2}")
    assert (got["lcv_id"], got["tcqg_pick"]) == (WRONG_L, T2)


def test_a_wrong_tcqg_only_in_the_comment_wins_over_a_right_description_and_mismatches():
    got = _facts(f"khách {LCV}, mã {T1}", [_comment(f"sửa lại thành {WRONG_T}", "2026-12-04T10:00:00")])
    assert got["tcqg_pick"] == WRONG_T  # documents the priority: the requester's newest word is the one compared
    assert _verdict(got) == "mismatch"

# ── #2909: every LCV is paired with the TCQG code it holds NOW (synthetic copies of the VADS ticket shapes) ──
_A, _B, _C, _D = "LP580000000000000001", "LP580000000000000002", "LP580000000000000003", "LP580000000000000004"
_T = ["70100000000000" + str(i) for i in range(1, 10)]  # 15 digits, synthetic
_PAIR_CASES = {
    # form «Shop / Mô tả»: «Tên - LP… - TCQG» (VADS-35247, the dash glued to the code)
    "one_line": ("[58068] Gỡ mã TCQG ra khỏi profile", f"||*Shop*|58068|\n||*Mô tả*|KH: Khách A - {_A}- {_T[0]} \\\\ Nhờ anh chị gỡ mã TCQG ra khỏi profile|",
                 {_A: _T[0]}),
    # two customers, one per line (VADS-35185)
    "two_lines": ("[58212] Gỡ mã TCQG ra khỏi profile", f"||*Mô tả*|KH1 : Khách A - {_A} - {_T[0]} \\\\ KH2: Khách B - {_B} - {_T[1]} \\\\ Nhờ anh chị gỡ mã TCQG|",
                  {_A: _T[0], _B: _T[1]}),
    # «Mã TCQG đúng: X» is the NEW code (VADS-33804)
    "ma_dung_is_new": (f"Cập nhật mã TCQG {_T[1]} vào profile KH {_A}", f"||*Mô tả*|KH: Khách A - {_A} - {_T[0]} \\\\ Mã TCQG đúng: {_T[1]} \\\\ Nhờ anh chị cập nhật mã TCQG đúng {_T[1]} vào profile {_A}|",
                       {_A: _T[0]}),
    # «gỡ X ra khỏi LP» names the code on the profile (VADS-33810, VADS-35244 in the title)
    "go_ra_khoi": (f"Gỡ mã TCQG {_T[0]} ra khỏi profile KH {_A}", f"||*Mô tả*|Khách A {_A} - Mã đúng: {_T[1]} \\\\ nhờ anh chị gỡ mã TCQG {_T[0]} ra khỏi profile giúp em|",
                   {_A: _T[0]}),
    # h3 form, the TCQG row holds the current code, the description the new one (VADS-4455)
    "h3_form_new_in_text": (f"Cập nhật mã TCQG {_T[1]} vào profile KH {_A}", f"|h3. +_*Mã shop*_+|58005|\n|h3. +_*Mã KH*_+|{_A} - Khách A|\n|h3. +_*Mã TCQG*_+|{_T[0]} (mã TCQG sai)|\n"
                            f"|h3. +_*Mô tả lỗi (Actual)*_+|Cập nhật mã TCQG đúng {_T[1]} vào profile KHLC {_A} giúp em.|", {_A: _T[0]}),
    # the KH row names the current code, the MTCQG row the one to attach (VADS-26633)
    "gan_vao": (f"Cập nhật MTCQG {_T[1]} vào profile {_A}", f"|h3. +_*KH*_+|KH: {_A} - Khách A  - {_T[0]}|\n|h3. +_*MTCQG *_+|{_T[1]}|\n|h3. +_*Mô tả lỗi (Actual)*_+|Nhờ anh chị gắn MTCQG {_T[1]} vào profile {_A}|",
                {_A: _T[0]}),
    # a second customer only in the title, written «LP…/TCQG» (VADS-4213): content + title
    "title_pairs": (f"Cập nhật thông tin mũi tiêm của mã {_B}/{_T[1]} qua mã {_A}/{_T[0]} giúp em và xoá mã {_B}/{_T[1]}",
                    f"|h3. *_+Mã KH+_*|{_A}|\n|h3. +_*Mã TCQG*_+|{_T[0]}|\n|h3. +_*Mô tả lỗi (Actual)*_+|Bạn này đang có 2 mã TCQG , 1 mã {_T[0]} , 1 mã {_T[1]} ( mã sai )|",
                    {_A: _T[0], _B: _T[1]}),
    # two LCV and one TCQG: the first LCV is paired, the other only has to exist (VADS-4572, VADS-15056)
    "two_lcv_one_tcqg": ("Cập nhật lịch sử tiêm", f"|h3. +_*Mã KH*_+|{_A}|\n|h3. +_*Mã TCQG*_+|{_T[0]}|\n|h3. +_*Mô tả lỗi (Actual)*_+|ra 2 mã KHLC: {_A} và {_B}. Nhờ anh chị gộp lại|",
                         {_A: _T[0], _B: ""}),
    # «gỡ mã TCGQ X khỏi mã LP» (typo TCGQ) names the profile, not the LCV next to it (VADS-19465)
    "go_khoi_typo": ("Xoá mã TCGQ tạo trùng", f"|h3. +_*Mô tả lỗi (Actual)*_+|Cập nhật mũi tiêm từ mã {_A} sang mã {_B} và gỡ mã TCGQ {_T[0]} khỏi mã {_A} để shop inactive|",
                     {_A: _T[0], _B: ""}),
    # several customers in free text, one code moved from one profile to another (VADS-5801)
    "many_customers": ("Cập nhật thông tin mã TCQG", f"{_A} - {_T[0]} (mã TCQG đúng) {_B} - {_T[1]} (mã ecom)\n\nGỡ mã TCQG {_T[0]} ra khỏi profile {_A}. Và cập nhật {_T[0]} vào profile {_B}\n\n"
                       f"Mã TCQG: {_T[2]}\n\n{_C} (Ecom đẩy)\n\n{_D}\n\nnhờ anh chị gỡ mã TCQG trên profile {_D}", {_A: _T[0], _B: _T[1], _C: _T[2], _D: ""}),
    # only the NEW code is written: nothing to compare, the profile only has to exist
    "only_new": (f"Cập nhật mã TCQG {_T[1]} vào profile KH {_A}", f"||*Mô tả*|Nhờ anh chị cập nhật mã TCQG {_T[1]} vào profile {_A} giúp em|", {_A: ""}),
    "new_before_old": ("Cập nhật mã TCQG", f"||*Mô tả*|KH {_A} mã đúng {_T[1]}, mã hiện tại {_T[0]}|", {_A: _T[0]}),
}


@pytest.mark.parametrize("name", sorted(_PAIR_CASES))
def test_every_lcv_is_paired_with_the_tcqg_it_holds_now_and_looked_up_once(name):
    title, desc, want = _PAIR_CASES[name]
    got = _derive("s00b_ticket_facts", _s00b_row(desc, summary=title))
    assert {p[0].upper(): p[1] for p in got["pairs"]} == want, (name, got["pairs"])
    assert [x["lcv_id"] for x in got["lookup"]] == list(want), name  # one RSA lookup per LCV (for_each, max 200)


def test_a_mismatch_on_any_pair_is_a_mismatch_and_a_missing_profile_is_no_customer():
    pairs = [[_A.lower(), _T[0]], [_B.lower(), _T[1]], [_C.lower(), ""]]
    rsa = [{"lcvId": _A, "nationalVaccineCode": _T[0]}, {"lcvId": _B, "nationalVaccineCode": _T[1]}, {"lcvId": _C, "nationalVaccineCode": _T[5]}]
    def run(items):
        return _derive("s01b_customer_facts", {"count": 3, "failed": 0, "issue_key": "VADS-1", "pre_stop": "", "items": items, "pairs": pairs})
    ok = run(rsa)
    assert ok["verdict"] == "matched" and len(ok["evidence_job"][0]["rows"]) == 3  # #2930: one row per LCV ↔ TCQG pair
    assert run([rsa[0], {"lcvId": _B, "nationalVaccineCode": _T[3]}, rsa[2]])["verdict"] == "mismatch"
    assert run([rsa[0], rsa[1], {}])["verdict"] == "no_customer"  # the existence-only LCV has no record


def test_the_evidence_has_one_row_per_pair_and_a_blank_tcqg_when_the_ticket_writes_none():  # #2930
    pairs = [[_A.lower(), _T[0]], [_B.lower(), _T[1]], [_C.lower(), ""]]
    rsa = [{"lcvId": _A, "nationalVaccineCode": _T[0]}, {"lcvId": _B, "nationalVaccineCode": _T[3]}, {"lcvId": _C, "nationalVaccineCode": _T[5]}]
    got = _derive("s01b_customer_facts", {"count": 3, "failed": 0, "issue_key": "VADS-1", "pre_stop": "", "items": rsa, "pairs": pairs})
    assert got["evidence_job"][0]["rows"] == [
        {"lcv": _A, "ticket_tcqg": _T[0], "system_tcqg": _T[0], "result": "Khớp"},
        {"lcv": _B, "ticket_tcqg": _T[1], "system_tcqg": _T[3], "result": "Không khớp"},
        {"lcv": _C, "ticket_tcqg": "", "system_tcqg": "", "result": "Khớp"},  # no TCQG on the ticket ⇒ both TCQG cells blank, not «chưa có»
    ]
    gone = _derive("s01b_customer_facts", {"count": 2, "failed": 0, "issue_key": "VADS-1", "pre_stop": "", "items": [rsa[0], {}], "pairs": pairs[:2]})
    assert gone["evidence_rows"][1] == {"lcv": f"{_B} (không có trên RSA)", "ticket_tcqg": _T[1], "system_tcqg": "chưa có", "result": "Không khớp"}


def test_image_download_sends_max_bytes_so_the_gateway_returns_a_shrunk_image():
    # #3209: without max_bytes / max_px aegis returns the whole image as base64 and answers HTTP 500 above ~440 KB.
    for wf in (_fragment()["workflow"], _wf()):
        step = next(s for s in wf["definition"]["steps"] if s["id"] == "s00d_jira_get_attachment")
        assert step["params"]["max_bytes"] == 300000 and step["params"]["max_px"] == 1600
