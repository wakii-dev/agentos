"""#2724 (spec ams-sr-01-1 Draft 4 + the AMS table verified 2026-12-09, 2.4.0) — wf_ams_sr_01_1 «Kiểm tra thông tin khách hàng trên hệ thống» in the W5 pack (read, compare, reply; no RSA write).
A hand-written fragment REPLACES the generated 1.x / the 2.0.0-2.1.0 approval + update_customer workflow (overlay ``deploy: false``, as SR-01.2 #2746 and
SR-18.1 #2652): the ticket is read with jira-requester-read, the Bước 2.1 gate is the two W1 ``ams_required_fields`` SR-01.1 rows (``customer_code``: an LP
code OR a 15-digit TCQG code, ``full_name``), the customer is searched ONCE, as the ticket Monitor (aegis ``vac-person-search`` /
``searchVaccinePersonByCode``, ``item_actor_sso``), the verdict is a deterministic column (the code is matched on the profile AND its family members, the
name is compared on the person that holds the code), and EVERY conclusion that has a row goes through ONE hand-off to WF-W1-02. No
``update_customer``, no ``jira_add_comment``, no approval, no model; the name read from RSA feeds the compare column only. The behaviour is scored by
the golden ``wf_ams_sr_01_1.jsonl``; this file pins what a golden cannot see: the shape of the pack, both sides of the hand-off (W1-01 → this workflow
→ W1-02), the two W1 rows run through the REAL required check, and the guards / derivations evaluated by the repo's own expression engine.
2.4.0 (AMS Bước 4.3 + Bước 5): the evidence image exists ONLY for a match and carries the looked-up LC code, name and TCQG of the person that matched
(the name is in the image rows and nowhere else); a match goes to PL Vaccine + Assignee anhblv1 (no team); the LC code is LP… or LCV….
Red when reverted: the 2.1.0 definition (update_customer, s03_approval, two profile reads), the old table (six conclusions), the old four W1 rows, or an
RSA name in a note / reply / hand-off payload.
"""
from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

import pytest

from services.runtime.specs.guard import eval_guard_tristate
from services.tests._golden_fake_engine import (
    _interpret, compile_workflows, compiled_definition, load_pack_file, run_and_score, run_golden,
)

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services/runtime/workforce_seed/packs"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
WF, STEM, PACK_FILE = "wf_ams_sr_01_1", "ams-w5-customer-vaccination-data", "ams-w5-customer-vaccination-data.json"
SERVER, TOOL = "vac-person-search", "searchVaccinePersonByCode"
SKILL = "mcp_vac_person_search_search_vaccine_person_by_code"
TABLE = "ams_w5_tcqg_conclusions"
CONCLUSIONS = ("matched", "mismatch", "title_desc_mismatch", "not_found", "need_info")
STOPS = ("ambiguous", "read_failed", "no_monitor", "out_of_scope")
VERDICTS = (*CONCLUSIONS, *STOPS)
HANDED_OFF = ("matched", "mismatch", "title_desc_mismatch", "not_found", "need_info")
# synthetic codes and invented names (the same ones as tools/mcp_mock/fixtures/vac-person-search.json)
LP, TQ = "LP900000000000000011", "790000000000011"
NAME = "Nguyễn Văn Thử"
TQ_MEMBER, MEMBER_NAME, HOST_NAME = "790000000000023", "Lê Thị Con", "Lê Văn Chủ"
MONITOR = "monitor.mau@mock.example"
#: every person name the mock RSA can answer (and the ticket names of the golden): none may reach a text or a hand-off payload; ONLY the evidence image rows hold one
RSA_NAMES = ("Nguyễn Văn Thử", "Trần Thị Mẫu", "Lê Văn Chủ", "Lê Thị Con", "Võ Văn Trùng", "Phạm Văn Mẫu", "Đặng Thị Lan")
LCV, LCV_TQ, LCV_NAME = "LCV900031", "790000000000031", "Đặng Thị Lan"
ASSIGNEE = "anhblv1"
#: the AMS comment templates (feedback VADS-35362 / VADS-35364, 2026-12-10)
AMS_STEP6 = "Nhờ {assignee} hỗ trợ yêu cầu này giúp AMS ạ."
AMS_MISMATCH = ("check lại thông tin báo lỗi đang không khớp với thông tin check được trên hệ thống. Nếu vẫn tiếp tục có nhu cầu kiểm tra, "
                "Anh/Chị vui lòng update lại mô tả lỗi/ upload lại hình ảnh đính kèm cho chính xác ạ.")
AMS_TITLE_DESC = "Title/Description thông tin Khách hàng không khớp nhau, nhờ {tag} kiểm tra lại."
#: what a person reading the ticket must never see (AMS, a system or protocol word, a code)
TECHNICAL = re.compile(r"\bAMS\b|aegis|mcp|RSA|https?:|\b[45]\d\d\b|run_[0-9a-f]|LP\d{7,18}|\b\d{15}\b", re.I)
#: words the product does not show to a user (R-1 copy rule)
JARGON = re.compile(r"agent|trợ lý|archetype", re.I)  # naming-ignore: the banned display words this test checks for (P4 R-1)


def _load(path: Path) -> dict:
    return json.loads(path.read_text("utf-8"))


def _fragment() -> dict:
    return _load(PACKS / "authoring/fragments/wf_ams_sr_01_1.json")


def _pack() -> dict:
    return _load(PACKS / PACK_FILE)


def _wf(pack: dict | None = None, wf_id: str = WF) -> dict:
    return next(w for w in (pack or _pack())["workflows"] if w["id"] == wf_id)


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in _wf()["definition"]["steps"]}


def _w1() -> dict:
    return _load(PACKS / "ams-w1-ticket-coordination.json")


def _w1_table(name: str) -> dict:
    return next(t for t in _w1()["tables"] if t["name"] == name)


def _rules() -> list[dict]:
    return [r for r in _w1_table("ams_required_fields")["rows"] if r["use_case"] == "SR-01.1"]


def _table() -> dict:
    return next(t for t in _pack()["tables"] if t["name"] == TABLE)


_COMPILED: dict = {}


def _derive(step_id: str, row: dict) -> dict:
    """The one record of ``step_id`` (a column_derive / rule_table_decision step) on ``row``, by the repo's engine."""
    if not _COMPILED:
        _COMPILED.update({s["id"]: s for s in compiled_definition(load_pack_file(PACK_FILE), WF)["steps"]})
    spec = _COMPILED[step_id]["config"]["skill_spec"]
    out = _interpret(spec, {"rows": [row]} if step_id != "s02a_detect" else {"facts": [row]}, "run_t", step_id)
    frame = next(iter(out.values()))
    return (frame.get("records") or [frame])[0] if isinstance(frame, dict) and "records" in frame else frame


# ── the fragment replaces 2.0.0 / 2.1.0, and nothing of it is left ───────────────────────────────────────


def test_the_fragment_replaces_the_draft_and_is_what_the_pack_ships():
    overlay = _load(PACKS / f"authoring/{STEM}.json")
    assert overlay["workflows"][WF] == {"deploy": False} and WF in overlay["include_workflows"]
    shipped, frag = _wf(), _fragment()["workflow"]
    for key in ("id", "name", "version", "status", "data_classes", "data_purpose", "golden", "intent", "description", "source_ref"):
        assert shipped[key] == frag[key], key
    # CI has 2.1.0 published (Portal bump) and ci #2860 took 2.2.0 for the old definition: 2.3.0 is the read-only check, 2.3.1 (#2724, CI VADS-35267) takes the Monitor
    # from the ticket, 2.4.0 follows the AMS table verified 2026-12-09 (evidence image only on a match, PL Vaccine + Assignee anhblv1, LP… / LCV… codes)
    # 2.5.0 (AMS feedback VADS-35362 / 35364): no name needed with both codes, Title/Description mismatch, AMS comment templates, Start Date
    # 2.5.1 (E2E VADS-35386 / 35387): ask-back conclusions post only the AMS comment (reply_only); a match without a name says «mã LC Vaccine và mã TCQG»
    assert shipped["version"] == "2.5.2" and shipped["status"] == "published"
    assert shipped["data_classes"] == ["customer_personal_data", "health_data", "ticket", "ticket_attachment"]
    assert shipped["golden"] == "services/tests/fixtures/workflow_golden/wf_ams_sr_01_1.jsonl"
    assert "Nghị định 13/2023" in shipped["data_purpose"] and "không ghi" in shipped["data_purpose"].lower()
    # the data purpose says what the image carries (AMS 4.3) and that the name stays in it
    assert "Bước 4.3" in shipped["data_purpose"] and "họ tên" in shipped["data_purpose"] and "LCV" in shipped["data_purpose"]
    assert "không vào ghi chú, phản hồi, bàn giao" in shipped["data_purpose"] and "anhblv1" in shipped["description"] and "Bước 4.3" in shipped["description"]
    got = [s["id"] for s in shipped["definition"]["steps"]]
    assert got == [s["id"] for s in frag["definition"]["steps"]]
    assert got == ["s00a_jira_get_issue", "s00r_required_agent_comments", "s00r_required", "s00v_requester_version",
                   "s00b_ticket_facts", "s01a_search_person", "s01b_compare", "s02a_detect", "s02b_conclusion", "s02c_evidence",
                   "s02d_ticket_text", "s02e_handoff"]
    assert shipped["definition"]["steps"] == frag["definition"]["steps"]  # the finish adds nothing to the steps
    assert shipped["definition"]["mcp_server_strategies"] == frag["definition"]["mcp_server_strategies"]
    assert [s["name"] for s in _pack()["tables"] if s["name"] == TABLE] == [TABLE]
    assert _table() == next(t for t in _fragment()["tables"] if t["name"] == TABLE)
    assert [s["server_key"] for s in _fragment()["mcp_servers"]] == ["jira-requester-read", SERVER]


def test_only_the_widened_inputs_differ_between_the_fragment_and_the_pack():
    """The widened inputs are the generator's work on the finished pack (``widen_contracts``), not the fragment's."""
    frag = {i["name"]: i for i in _fragment()["workflow"]["definition"]["inputs"]}
    shipped = {i["name"]: i for i in _wf()["definition"]["inputs"]}
    widened = {"customer_phone", "message_date", "channel", "message_content", "shop_value"}
    assert {n for n in shipped if n not in frag} == widened
    assert all(shipped[n] == frag[n] for n in frag)
    for n in widened:
        assert shipped[n]["handoff_only"] is True and shipped[n]["required"] is False, n
    assert [i["name"] for i in shipped.values() if i.get("required")] == ["issue_key", "project_key", "issue_type"]
    # a typed customer_code / full_name (chat run) win over the ticket; full_name is an ordinary optional input (not carried to other workflows)
    assert shipped["customer_code"]["required"] is False and shipped["full_name"]["required"] is False
    assert not shipped["full_name"].get("handoff_only") and not shipped["full_name"].get("handoff_carried")


def test_nothing_of_the_2_1_0_approval_and_write_workflow_is_left():
    wf = _wf()
    text = json.dumps(wf["definition"], ensure_ascii=False)
    steps = _steps()
    assert not {"s01a_get_customer", "s01b_get_customer", "s02_detect", "s03_approval", "s04_update_customer", "s05_update_customer",
                "s06_read_back", "s09_handoff", "s01_get_customer"} & set(steps)
    for word in ("update_customer", "rsa-by-project", "rsa-vaccine", "mcp_rsa_", "jira_add_comment", "jira-confluence", "jira_update_issue",
                 "wf_ams_w1_04", "approver_role", "human_task", "llm_generate"):
        assert word not in text, word
    assert "approver_role" not in wf and "approver_role" not in text
    # customer_code_other / tcqg_code stay declared (carried inputs of other workflows, see the spec decisions) but no step reads them
    assert "customer_code_other" not in json.dumps(wf["definition"]["steps"]) and "tcqg_code" not in json.dumps(wf["definition"]["steps"])


# ── read only, ONE RSA read as the Monitor, no model ──────────────────────────────────────────────────


def test_the_workflow_reads_only_asks_no_approval_and_runs_no_model():
    pack, wf, steps = _pack(), _wf(), _steps()
    skills = {s["skill_ref"]["skill_id"] for s in steps.values()}
    assert {s for s in skills if s.startswith("mcp_")} == {"mcp_jira_requester_read_jira_get_issue", SKILL}
    assert not [s for s in steps.values() if s.get("type") in ("approval", "human_task") or "approver_role" in s]
    assert {s.get("type") for s in steps.values()} == {"ai_generated"}
    server = next(s for s in pack["mcp_servers"] if s["server_key"] == SERVER)
    assert (server["allow_tools"], server["token_strategy"], server["transport"], server["delegation_level"]) == ([TOOL], "user", "aegis", "L0")
    assert wf["definition"]["mcp_server_strategies"] == {SERVER: "item_actor_sso"}
    compiled = compiled_definition(load_pack_file(PACK_FILE), WF)
    kinds = {op.get("kind") for s in compiled["steps"] for op in ((s.get("config") or {}).get("skill_spec") or {}).get("operations") or []}
    assert not kinds & {"extract", "llm_generate"}  # no model sees the data
    # the compiled steps call exactly three tools, one of them the RSA search, none of them a write
    tools = [(s.get("config") or {}).get("tool") or (s.get("config") or {}).get("tool_name") for s in compiled["steps"]]
    assert sum(1 for s in steps.values() if s["skill_ref"]["skill_id"] == SKILL) == 1
    assert not [t for t in tools if t and re.search(r"update|create|delete|add_comment|assign|transition", str(t), re.I)]


def test_the_customer_is_searched_once_as_the_monitor_with_the_code_of_the_ticket():
    read = _steps()["s01a_search_person"]
    assert read["skill_ref"] == {"skill_id": SKILL, "version": "1.0.0"}
    assert read["for_each"] == {"actor_from": "${cust.monitor_email}", "as": "cust", "max_items": 1, "on_item_error": "continue",
                                "over": "${s00b_ticket_facts.rows_derived.0.lookup}"}
    assert read["guard"] == "s00b_ticket_facts.rows_derived.0.ready == 1" and read["params"] == {"keyword": "${cust.keyword}"}
    contract = _load(ROOT / "tools/mcp_mock/fixtures/vac-person-search.json")["tools"][0]
    assert contract["name"] == TOOL and contract["effects"] == "read" and contract["delegation_level"] == "L0"
    props = set(contract["output_schema"]["properties"])
    assert props == {"totalCount", "items"}
    member_keys = set(contract["output_schema"]["properties"]["items"]["items"]["properties"]["members"]["items"]["properties"])
    assert member_keys == {"lcvId", "name", "nationalVaccineCode", "isHost"}
    # only the totalCount and the items are read by the compare step
    blob = json.dumps(_steps()["s01b_compare"]["inputs"])
    assert set(re.findall(r"s01a_search_person\.(?:items\.0\.)?(\w+)", blob)) <= {"items", "totalCount", "count", "failed", "report"}
    for lp in ("lcvId", "name", "nationalVaccineCode", "members"):
        assert lp in contract["output_schema"]["properties"]["items"]["items"]["properties"]


def test_the_mock_covers_one_person_a_member_not_found_two_and_an_error():
    tool = _load(ROOT / "tools/mcp_mock/fixtures/vac-person-search.json")["tools"][0]
    over = tool["fixture_overrides"]
    assert tool["fixture_by_argument"] == "keyword"
    assert over[LP]["items"][0]["name"] == NAME and over[LP]["items"][0]["nationalVaccineCode"] == TQ
    host = over[TQ_MEMBER]["items"][0]
    assert host["name"] == HOST_NAME and [m["name"] for m in host["members"] if not m["isHost"]] == [MEMBER_NAME]
    assert over["LP900000000000000008"] == {"totalCount": 0, "items": []}
    assert over["LP900000000000000007"]["totalCount"] == 2 and len(over["LP900000000000000007"]["items"]) == 2
    assert "$tool_error" in over["LP900000000000000009"]


# ── the conclusion table (MAJOR bump: the 2.1.0 rows are replaced) ───────────────────────────────────────


def test_the_conclusion_table_has_the_four_conclusions_of_the_spec():
    table = _table()
    assert table["version"] == "2.2.0"  # 2.0.0 = the four conclusions; 2.1.0 (AMS 2026-12-09) matched ⇒ Assignee anhblv1, no team; 2.2.0 + title_desc_mismatch
    rows = {r["conclusion"]: r for r in table["rows"]}
    assert list(rows) == list(CONCLUSIONS) and len(table["rows"]) == 5
    assert all(r["use_case"] == "SR-01.1" and r["project"] == "VADS" for r in table["rows"])
    m = rows["matched"]
    # AMS Bước 5: PL Vaccine, Assignee anhblv1 (an explicit assignee, W1-02 writes exactly this person: no team ⇒ no ams_team_pic lookup); Epic VADS-998 stays
    assert (m["pl"], m["team"], m["epic"], m["assignee"], m["pl_classify_only"]) == ("Vaccine", "", "VADS-998", ASSIGNEE, False)
    for c in ("mismatch", "title_desc_mismatch", "not_found", "need_info"):  # ask the requester again: no PL, no team, no Epic
        assert (rows[c]["pl"], rows[c]["team"], rows[c]["epic"], rows[c]["assignee"]) == ("", "", "", ""), c
        assert rows[c]["requester_reply_result"] and rows[c]["requester_reply_cause"], c
    for r in table["rows"]:
        for key in ("requester_reply_result", "requester_reply_cause"):
            assert not TECHNICAL.search(r[key]) and not JARGON.search(r[key]), (r["conclusion"], key)


# ── the W1 rows: customer_code (LP or TCQG) and full_name, through the REAL required check ────────────────


def _fold(text: str) -> str:
    t = unicodedata.normalize("NFD", text.replace("đ", "d").replace("Đ", "D"))
    return "".join(c for c in t if unicodedata.category(c) != "Mn").lower()


def _table_text(mota: str, shop: str = "58064") -> str:
    return f"||*Shop*|{shop}|\n||*Mô tả*|{mota}|\n||*Người báo*|sangpt19|\n||*OA*|1234567890123456789|"


#: the three real shapes of the VADS ticket (all numbers and names invented)
SHAPE_A = _table_text(f"58064 \\\\ {NAME} - {LP} - {TQ} \\\\ Nhờ kiểm tra thông tin khách trên hệ thống")
SHAPE_B = _table_text(f"{NAME}  {LP} - Mã TCQG đúng: {TQ} \\\\ Dạ nhờ anh chị gỡ mã TCQG 790000000000099 ra khỏi profile")
SUMMARY_B = "[58064] Gỡ mã TCQG 790000000000099 ra khỏi profile"
SHAPE_C = _table_text("Họ tên: Trần Thị Mẫu\nMã TCQG: 790000000000012\nNhờ kiểm tra")
#: shape A with an LCV… code (RSA stores the LC code as LP<digits> OR LCV<digits>, any number of digits; SR-18.1 #2824 / VADS-35232)
SHAPE_A_LCV = _table_text(f"58064 \\\\ {LCV_NAME} - {LCV} - {LCV_TQ} \\\\ Nhờ kiểm tra thông tin khách trên hệ thống")
LCV18 = "LCV900000000000000031"


def _check(description: str, *, summary: str = "[58064] Kiểm tra thông tin KH", provided: dict | None = None) -> dict:
    from services.tests._ams_required_check import required_check

    return required_check([{"use_case": "SR-01.1", "required": _rules(), "summary": summary, "description": description, "comments": [],
                            "attachments": [], "provided": provided or {}, "agent_comment_times": []}])[0]


def test_w1_has_exactly_the_customer_code_and_full_name_rows_and_the_versions_are_bumped():
    table = _w1_table("ams_required_fields")
    rows = {r["field"]: r for r in table["rows"] if r["use_case"] == "SR-01.1"}
    assert list(rows) == ["customer_code", "full_name"]  # the image, customer_code_other and tcqg_code rows are gone
    for field, row in rows.items():
        assert row["source"] == "text" and len(row["pattern"]) <= 200, field  # regex_match bound (expr_text)
        assert not re.search(row["pattern"], _fold(row["ask"])), field  # the ask must not satisfy its own row (#2394)
    assert re.compile(rows["customer_code"]["pattern"]).groups == 0  # one match = the code (LP or 15 digits)
    assert re.compile(rows["full_name"]["pattern"]).groups == 2  # (name before LP) | (name after a «họ tên» label)
    assert table["version"] == "1.37.0"  # 1.23.0 = the two rows; 1.24.0 = the LC code may be LP… or LCV… (any number of digits); 1.33.0 a TCQG code passes the name row
    assert next(w for w in _w1()["workflows"] if w["id"] == "wf_ams_w1_01")["version"] == "1.172.1"
    assert rows["customer_code"]["pattern"] == r"(?<![a-z0-9])(?:lp|lcv)\d+|(?<!\d)\d{15}(?!\d)"  # the same LC form as SR-18.1 (#2824)
    assert "lcv" in rows["full_name"]["pattern"]  # the name written before an LCV… code is read like the one before an LP… code
    auth = _load(PACKS / "authoring/ams-w1-ticket-coordination.json")
    assert auth["workflows"]["wf_ams_w1_01"]["version"] == "1.172.1"


@pytest.mark.parametrize("description, summary", [(SHAPE_A, "[58064] Kiểm tra thông tin KH"), (SHAPE_B, SUMMARY_B),
                                                  (SHAPE_C, "[58064] Kiểm tra KH")])
def test_the_gate_accepts_the_three_real_shapes(description, summary):
    got = _check(description, summary=summary)
    assert got["complete"] == 1 and got["missing_list"] == []


def test_the_gate_asks_for_a_name_when_there_is_only_a_code_and_for_a_code_when_there_is_only_a_name():
    no_name = _check(_table_text(f"Khách {LP} nhờ kiểm tra"))
    assert no_name["complete"] == 0 and len(no_name["missing_list"]) == 1 and "họ tên" in no_name["missing_list"][0]
    # 1.33.0 (#2724, VADS-35362): a TCQG code passes the name row at intake; SR-01.1 itself decides (both codes ⇒ no name needed,
    # a TCQG code alone ⇒ SR-01.1 asks for the name with the AMS template, the label written; Start Date is W1-02's, #3343)
    only_tcqg = _check(_table_text(f"Mã TCQG: {TQ} nhờ kiểm tra"))
    assert only_tcqg["complete"] == 1 and only_tcqg["missing_list"] == []
    no_code = _check(_table_text("Họ tên: Trần Thị Mẫu\nNhờ kiểm tra giúp"))
    assert no_code["complete"] == 0 and len(no_code["missing_list"]) == 1 and "mã" in no_code["missing_list"][0]
    nothing = _check(_table_text("nhờ kiểm tra giúp khách"))
    assert nothing["complete"] == 0 and len(nothing["missing_list"]) == 2


def test_a_typed_code_and_name_satisfy_the_gate_for_a_chat_run():
    got = _check(_table_text("khách nhờ kiểm tra"), provided={"customer_code": LP.lower(), "full_name": NAME})
    assert got["complete"] == 1 and got["missing_list"] == []


@pytest.mark.parametrize("code", [LCV, LCV18, "LCV675385", "lcv900031"])
def test_the_gate_accepts_an_lcv_code_like_an_lp_code(code):
    """AMS says «Mã LC Vaccine»; RSA stores LP<digits> or LCV<digits> (digit count not fixed). A name before an LCV… code is read too."""
    got = _check(_table_text(f"58064 \\\\ {LCV_NAME} - {code} - {LCV_TQ} \\\\ nhờ kiểm tra"))
    assert got["complete"] == 1 and got["missing_list"] == [], code
    assert _check(_table_text(f"{LCV_NAME}  {code} nhờ kiểm tra"))["complete"] == 1  # shape B without a TCQG
    assert _check(_table_text(f"Khách {code} nhờ kiểm tra"))["missing_list"] == [_check(_table_text(f"Khách {LP} nhờ kiểm tra"))["missing_list"][0]]  # no name: asked, same as for LP


def test_a_short_lp_code_is_a_code_like_on_the_rsa_vac_ci():
    """#2730: on RSA VAC CI a customer code is LP + 7 digits; PROD tickets carry LP + 18 digits."""
    got = _check(_table_text(f"58064 \\\\ {NAME} - LP5842266 \\\\ nhờ kiểm tra"))
    assert got["complete"] == 1 and got["missing_list"] == []


# ── the facts of the ticket (s00b), by the repo's engine, on the real gate output ────────────────────────


def _facts(description: str, *, summary: str = "[58064] Kiểm tra KH", typed_code: str = "", typed_name: str = "",
           project: str = "VADS", monitor: str = MONITOR, error: str = "") -> dict:
    gate = _check(description, summary=summary, provided={"customer_code": typed_code, "full_name": typed_name})
    row = {"cc_typed": typed_code, "conclusions": _table()["rows"], "fn_typed": typed_name, "key": gate["key"], "monitor_email_raw": monitor,
           "project": project, "rules": gate["rules"], "ticket_error": error}
    return _derive("s00b_ticket_facts", row)


def test_shape_a_reads_the_lp_code_and_the_name_before_it():
    got = _facts(SHAPE_A)
    assert (got["code_kind"], got["code"], got["ticket_name"], got["pre_stop"], got["ready"]) == ("lp", LP, "nguyen van thu", "", 1)
    assert got["tq_ticket"] == TQ and got["lookup"] == [{"keyword": LP, "monitor_email": MONITOR}]


def test_shape_b_the_lp_of_the_description_wins_over_a_tcqg_in_the_summary():
    got = _facts(SHAPE_B, summary=SUMMARY_B)
    assert (got["code_kind"], got["code"], got["ticket_name"], got["pre_stop"], got["ready"]) == ("lp", LP, "nguyen van thu", "", 1)
    assert got["lookup"] == [{"keyword": LP, "monitor_email": MONITOR}]  # never the TCQG of the summary
    assert got["tq_ticket"] == ""  # two different TCQG codes on the ticket: none is compared


def test_shape_c_without_an_lp_the_one_tcqg_code_is_searched_and_the_name_follows_the_label():
    got = _facts(SHAPE_C)
    assert (got["code_kind"], got["code"], got["ticket_name"], got["pre_stop"], got["ready"]) == ("tcqg", "790000000000012", "tran thi mau", "", 1)
    assert got["lookup"] == [{"keyword": "790000000000012", "monitor_email": MONITOR}]


@pytest.mark.parametrize("code, kind_code", [(LCV, LCV), (LCV18, LCV18), ("LCV675385", "LCV675385"), ("lcv900031", "LCV900031"), ("LCV123456789012345", "LCV123456789012345")])
def test_an_lcv_code_is_searched_like_an_lp_code_in_capitals(code, kind_code):
    got = _facts(_table_text(f"58064 \\\\ {LCV_NAME} - {code} - {LCV_TQ} \\\\ nhờ kiểm tra"))
    assert (got["code_kind"], got["code"], got["ticket_name"], got["pre_stop"], got["ready"]) == ("lp", kind_code, "dang thi lan", "", 1), code
    assert got["lookup"] == [{"keyword": kind_code, "monitor_email": MONITOR}] and got["tq_ticket"] == LCV_TQ


def test_an_lcv_code_of_fifteen_digits_is_a_lc_code_not_a_tcqg_code():
    """The 15 digits inside ``LCV…`` must not be read as a TCQG code (the TCQG form is a lone 15-digit number)."""
    got = _facts(_table_text(f"Họ tên: {LCV_NAME}\nMã: LCV123456789012345\nnhờ kiểm tra"))
    assert (got["code_kind"], got["code"], got["tq_ticket"], got["ready"]) == ("lp", "LCV123456789012345", "", 1)


def test_the_lc_code_wins_over_the_tcqg_code_and_an_lcv_beside_an_lp_is_two_codes():
    both = _facts(_table_text(f"Họ tên: {LCV_NAME}\nMã LC: {LCV}\nMã TCQG: 790000000000099"))
    assert (both["code_kind"], both["code"], both["tq_ticket"]) == ("lp", LCV, "790000000000099")  # the LC code is searched, never the TCQG
    two = _facts(_table_text(f"58064 \\\\ {LCV_NAME} - {LCV} và {LP} \\\\ nhờ"))
    assert (two["ready"], two["lookup"], two["pre_stop"]) == (0, [], "need_info")
    assert "một mã" in two["missing_text"].lower()


def test_a_typed_code_and_name_win_over_the_ticket_and_are_normalised():
    got = _facts(SHAPE_A, typed_code=" lp900000000000000008 ", typed_name="ĐỖ  Văn   Tìm")
    assert (got["code_kind"], got["code"], got["ticket_name"]) == ("lp", "LP900000000000000008", "do van tim")
    assert _facts(_table_text("khách nhờ kiểm tra"), typed_code=TQ, typed_name=NAME)["code_kind"] == "tcqg"
    typed = _facts(_table_text("khách nhờ kiểm tra"), typed_code=" lcv900031 ", typed_name=LCV_NAME)  # a lowercase typed LCV… code, searched in capitals
    assert (typed["code_kind"], typed["code"], typed["ticket_name"]) == ("lp", LCV, "dang thi lan")


@pytest.mark.parametrize("description, why", [
    (_table_text(f"58064 \\\\ {NAME} - {LP} - 790000000000012 và LP900000000000000012 \\\\ nhờ"), "two LP codes"),
    (_table_text("Họ tên: Trần Thị Mẫu\nMã TCQG: 790000000000012 và 790000000000023"), "two TCQG codes and no LP"),
])
def test_two_codes_of_one_kind_are_not_searched_and_the_ask_says_one_code(description, why):
    got = _facts(description)
    assert (got["ready"], got["lookup"], got["pre_stop"]) == (0, [], "need_info"), why
    assert "chỉ một mã" in got["missing_text"].lower() or "một mã" in got["missing_text"].lower(), why


@pytest.mark.parametrize("kwargs, expect", [
    ({"project": "ABC"}, "out_of_scope"), ({"error": "boom"}, "read_failed"), ({"monitor": ""}, "no_monitor"),
])
def test_s00b_stops_before_any_search(kwargs, expect):
    got = _facts(SHAPE_A, **kwargs)
    assert (got["pre_stop"], got["ready"], got["lookup"]) == (expect, 0, [])


def test_a_missing_code_or_name_is_need_info_and_nothing_is_searched():
    for description in (_table_text("Họ tên: Trần Thị Mẫu\nNhờ kiểm tra giúp"), _table_text(f"Khách {LP} nhờ kiểm tra")):
        got = _facts(description)
        assert (got["pre_stop"], got["ready"], got["lookup"]) == ("need_info", 0, [])
    assert "họ tên khách hàng" in _facts(_table_text(f"Khách {LP} nhờ kiểm tra"))["missing_text"]


def test_the_facts_step_fails_loud_when_a_w1_row_is_missing():
    gate = _check(SHAPE_A)
    only_code = [r for r in gate["rules"] if r["field"] == "customer_code"]
    with pytest.raises(Exception):
        _derive("s00b_ticket_facts", {"cc_typed": "", "conclusions": _table()["rows"], "fn_typed": "", "key": gate["key"],
                                      "monitor_email_raw": MONITOR, "project": "VADS", "rules": only_code, "ticket_error": ""})


# ── the compare (s01b): the verdict for every answer of the RSA search ───────────────────────────────────


def _person(lcv=LP, name=NAME, tcqg=TQ, members=()) -> dict:
    return {"lcvId": lcv, "name": name, "nationalVaccineCode": tcqg, "members": list(members)}


def _s01b(*, items=None, total=1, code=LP, kind="lp", ticket_name="nguyen van thu", count=1, failed=0, status="succeeded", pre="", tq=TQ):
    items = [_person()] if items is None else items
    return _derive("s01b_compare", {"code": code, "code_kind": kind, "count": count, "failed": failed, "issue_key": "VADS-1", "pre_stop": pre,
                                    "rsa_items": items, "status": status, "ticket_name": ticket_name, "tq_ticket": tq, "total_raw": total})


_MEMBERS = [{"lcvId": "LP900000000000000020", "name": HOST_NAME, "nationalVaccineCode": "790000000000020", "isHost": True},
            {"lcvId": "LP900000000000000023", "name": MEMBER_NAME, "nationalVaccineCode": TQ_MEMBER, "isHost": False}]
_HOST = _person("LP900000000000000020", HOST_NAME, "790000000000020", _MEMBERS)


@pytest.mark.parametrize("kwargs, verdict", [
    ({}, "matched"),
    ({"items": [_person(lcv=f" {LP.lower()} ")]}, "matched"),  # the code is compared without spaces and case
    ({"items": [_person(name="NGUYỄN   văn  thử")]}, "matched"),  # diacritics, case and spaces do not make a different name
    ({"items": [_person(name="Nguyễn Văn Thư")]}, "matched"),  # the spec normalisation strips diacritics: «Thư» and «Thử» are the same name
    ({"items": [_person(name="Nguyễn Văn Thủy")]}, "mismatch"),
    ({"ticket_name": "pham thi khac"}, "mismatch"),
    ({"code": TQ_MEMBER, "kind": "tcqg", "items": [_HOST], "ticket_name": "le thi con", "tq": ""}, "matched"),  # a member's code answers the host
    ({"code": TQ_MEMBER, "kind": "tcqg", "items": [_HOST], "ticket_name": "le van chu", "tq": ""}, "mismatch"),  # the host's name on a member's code
    ({"code": "790000000000020", "kind": "tcqg", "items": [_HOST], "ticket_name": "le van chu", "tq": ""}, "matched"),  # the host by its own code
    ({"total": 0, "items": []}, "not_found"),
    ({"total": 1, "items": [_person(lcv="LP900000000000000050", tcqg="790000000000050")]}, "not_found"),  # one profile that does not hold the code
    ({"total": 2, "items": [_person(), _person(lcv="LP900000000000000017", tcqg="790000000000017")]}, "ambiguous"),
    ({"total": 5, "items": [_person(), _person()]}, "ambiguous"),
    ({"total": 1, "items": []}, "read_failed"), ({"total": None, "items": []}, "read_failed"),
    ({"count": 1, "failed": 1, "status": "failed", "items": [], "total": None}, "read_failed"),
    ({"count": 0, "items": [], "total": None, "status": None}, "read_failed"),
    ({"pre": "need_info", "items": [], "total": None, "count": 0}, "need_info"),
    ({"pre": "no_monitor", "items": [], "total": None, "count": 0}, "no_monitor"),
    ({"pre": "out_of_scope", "items": [], "total": None, "count": 0}, "out_of_scope"),
    ({"pre": "read_failed", "items": [], "total": None, "count": 0}, "read_failed"),
])
def test_the_verdict_for_every_answer(kwargs, verdict):
    got = _s01b(**kwargs)
    assert got["verdict"] == verdict, got
    assert (len(got["evidence_job"]) == 1) == (got["verdict"] == "matched")  # AMS 4.3 follows a match: no image for mismatch / not_found / stops


def test_the_ticket_tcqg_against_the_rsa_one_is_a_note_not_a_conclusion():
    assert _s01b()["tcqg_rel"] == "same"
    assert _s01b(tq="790000000000099")["tcqg_rel"] == "diff" and _s01b(tq="790000000000099")["verdict"] == "matched"
    assert _s01b(items=[_person(tcqg=None)])["tcqg_rel"] == "empty"
    assert _s01b(tq="")["tcqg_rel"] == ""  # a ticket without a (single) TCQG: nothing to compare
    assert _s01b(code=TQ, kind="tcqg")["tcqg_rel"] == ""  # searched by the TCQG itself: nothing to compare


def test_the_compare_derives_flags_and_text_but_never_a_name():
    """The name from RSA is an INPUT column of the compare step (as every RSA step record holds its answer); no derived column holds it,
    except the evidence rows (AMS 4.3: the image shows the looked-up name) and only on a match."""
    for kwargs in ({}, {"items": [_person(name="Nguyễn Văn Thủy")]}, {"code": TQ_MEMBER, "kind": "tcqg", "items": [_HOST], "ticket_name": "le thi con", "tq": ""},
                   {"total": 2, "items": [_person(), _person()]}):
        got = _s01b(**kwargs)
        derived = {k: v for k, v in got.items() if k not in ("rsa_items", "ticket_name", "evidence_rows", "evidence_job")}  # the evidence rows are THE place of the name
        dump = json.dumps(derived, ensure_ascii=False)
        assert not [n for n in RSA_NAMES if n in dump] and not [n for n in RSA_NAMES if _fold(n) in _fold(dump)], kwargs


def _row(**kw) -> dict:
    return {"lcv": LP, "name": NAME, "tcqg": TQ, "result": "Khớp thông tin trên hệ thống", **kw}


def test_the_evidence_image_is_only_for_a_match_and_shows_the_looked_up_lc_code_name_and_tcqg():
    """AMS 4.3: «Auto chụp hình ảnh các thông tin đã tra cứu được tại bước 4.1»: Họ tên, Mã LC Vaccine, Mã TCQG of the person that matched, nothing else."""
    got = _s01b()
    assert got["evidence_job"] == [{"rows": [_row()], "header": [{"key": "VADS-1", "overall": "Khớp thông tin trên hệ thống"}], "key": "VADS-1"}]
    assert got["evidence_rows"] == [_row()]
    # a family member that matched: the member's own LC code / name / TCQG (not the host's)
    member = _s01b(code=TQ_MEMBER, kind="tcqg", items=[_HOST], ticket_name="le thi con", tq="")["evidence_rows"]
    assert member == [_row(lcv="LP900000000000000023", name=MEMBER_NAME, tcqg=TQ_MEMBER)]
    host = _s01b(code="790000000000020", kind="tcqg", items=[_HOST], ticket_name="le van chu", tq="")["evidence_rows"]
    assert host == [_row(lcv="LP900000000000000020", name=HOST_NAME, tcqg="790000000000020")]
    # the name is shown as RSA has it, the LC code in capitals without spaces, an empty TCQG is «chưa có»
    raw = _s01b(items=[_person(lcv=f" {LP.lower()} ", name="NGUYỄN   văn  thử", tcqg=None)], tq="")["evidence_rows"]
    assert raw == [_row(name="NGUYỄN   văn  thử", tcqg="chưa có")]
    lcv = _s01b(items=[_person(lcv=LCV, name=LCV_NAME, tcqg=LCV_TQ)], code=LCV, ticket_name="dang thi lan", tq=LCV_TQ)["evidence_rows"]
    assert lcv == [_row(lcv=LCV, name=LCV_NAME, tcqg=LCV_TQ)]
    # no image for anything but a match (AMS: a mismatch / not found goes straight to Bước 8)
    for kwargs in ({"ticket_name": "pham thi khac"}, {"total": 0, "items": []}, {"total": 2, "items": [_person(), _person()]}, {"total": 1, "items": []},
                   {"pre": "need_info", "items": [], "total": None, "count": 0}):
        none = _s01b(**kwargs)
        assert none["evidence_job"] == [] and none["evidence_rows"] == [], kwargs
    # only these four fields: no phone, birthday, address, guardian, family list
    assert set(_row()) == {"lcv", "name", "tcqg", "result"}
    ev = _steps()["s02c_evidence"]
    assert ev["skill_ref"] == {"skill_id": "table_evidence_image", "version": "1.1.0"}
    assert ev["params"]["columns"] == ["Mã LC Vaccine", "Họ tên", "Mã TCQG", "Kết quả"]
    assert ev["params"]["column_map"] == [{"as": "Mã LC Vaccine", "from": "lcv"}, {"as": "Họ tên", "from": "name"}, {"as": "Mã TCQG", "from": "tcqg"},
                                          {"as": "Kết quả", "from": "result"}]
    assert ev["guard"] == "s01b_compare.rows_derived.0.verdict == 'matched'"
    assert not re.search(r"phone|điện thoại|sinh|địa chỉ|giám hộ", json.dumps(ev["params"], ensure_ascii=False), re.I)
    assert "không phải ảnh chụp màn hình" in ev["inputs"]["source_note"]


# ── the rule table and the texts, for every verdict ───────────────────────────────────────────────────


def test_the_rule_table_is_exclusive_and_returns_the_verdict_for_every_case():
    rules = _steps()["s02a_detect"]["params"]["rules"]
    assert sorted(r["id"] for r in rules) == sorted(VERDICTS)
    assert all(len(r["conditions"]) == 1 and r["conditions"][0]["column"] == "verdict" for r in rules)
    for verdict in VERDICTS:
        assert [d["check_id"] for d in _derive("s02a_detect", {"verdict": verdict})] == [verdict], verdict


def _s02d(verdict: str, **kw) -> dict:
    row = next((r for r in _table()["rows"] if r["conclusion"] == verdict), {})
    base = {"epic_row": row.get("epic", ""), "evidence_filename": "vac-customer-check-run_0123456789abcdef.png",
            "evidence_ref": "minio://golden/run_1/vac-customer-check-run_0123456789abcdef.png", "need_text": "họ tên khách hàng",
            "assignee_row": row.get("assignee", ""), "pl_row": row.get("pl", ""), "reply_cause_row": row.get("requester_reply_cause", ""),
            "reply_result_row": row.get("requester_reply_result", ""), "reporter_name": "sangpt19", "tcqg_rel": "", "team_row": row.get("team", ""), "name_free": 0,
            "ticket_unread": 0, "verdict": verdict}
    return _derive("s02d_ticket_text", {**base, **kw})


@pytest.mark.parametrize("verdict", VERDICTS)
def test_requester_and_team_texts_have_no_ams_no_code_no_name_and_no_technical_word(verdict):
    out = _s02d(verdict)
    for key in ("reply_result", "reply_cause", "reply_text", "reply_greeting", "ticket_note", "team_comment", "stop_reason"):
        text = out[key].replace(AMS_STEP6, "")  # the AMS Bước 6 template names AMS on purpose (feedback VADS-35362)
        assert not TECHNICAL.search(text) and not JARGON.search(text), (verdict, key, text)
        assert not [n for n in RSA_NAMES if n in text], (verdict, key, text)
        if text:
            assert re.search(r"[ạảãàáâấầẩẫậăắằẳẵặéèẻẽẹêếềểễệíìỉĩịóòỏõọôốồổỗộơớờởỡợúùủũụưứừửữựýỳỷỹỵđ]", text), (key, text)


def test_matched_goes_to_anhblv1_with_pl_vaccine_the_image_and_a_comment_without_a_name():
    out = _s02d("matched")
    # AMS Bước 5: PL Vaccine, Assignee anhblv1 (explicit assignee, no team ⇒ W1-02 writes exactly this person)
    assert (out["pl"], out["assignee_team"], out["epic"], out["pl_classify_only"], out["skip_narrative"], out["skip_chain"]) == (
        "Vaccine", "", "VADS-998", False, True, True)
    assert (out["handoff_assignee"], out["handoff_confirmed"]) == (ASSIGNEE, None)
    assert out["evidence_files"] == [{"ref": "minio://golden/run_1/vac-customer-check-run_0123456789abcdef.png",
                                      "filename": "vac-customer-check-run_0123456789abcdef.png"}]
    assert out["team_comment"] == AMS_STEP6  # AMS Bước 6, word for word; W1-02 puts the assignee tag in place of {assignee}
    assert out["ticket_note"] == "Thông tin khách hàng (mã và họ tên) trên ticket khớp với dữ liệu trên hệ thống."
    assert "Mã TCQG trên ticket trùng" in _s02d("matched", tcqg_rel="same")["ticket_note"]
    assert "Mã TCQG trên ticket khác" in _s02d("matched", tcqg_rel="diff")["team_comment"]
    assert "chưa có mã TCQG" in _s02d("matched", tcqg_rel="empty")["ticket_note"]
    assert "SR-01" not in out["team_comment"] and "SR-01" not in out["ticket_note"]


@pytest.mark.parametrize("verdict", ("mismatch", "title_desc_mismatch", "not_found", "need_info"))
def test_a_conclusion_without_a_match_asks_the_requester_with_one_card_and_no_pl(verdict):
    out = _s02d(verdict)
    assert (out["pl"], out["assignee_team"], out["epic"], out["pl_classify_only"], out["team_comment"]) == ("", "", "", False, "")
    assert (out["handoff_assignee"], out["handoff_confirmed"]) == ("sangpt19", False)  # assignee = the requester, not confirmed
    assert out["reply_result"] and out["reply_cause"] and out["ticket_note"]
    assert out["evidence_files"] == []  # no image for anything but a match, even if a stale ref were given
    # the AMS Bước 8 templates, word for word, with the reporter tagged
    assert out["reply_text"] == {"mismatch": "Nhờ [~sangpt19] " + AMS_MISMATCH, "not_found": "Nhờ [~sangpt19] " + AMS_MISMATCH,
                                 "title_desc_mismatch": AMS_TITLE_DESC.format(tag="[~sangpt19]"),
                                 "need_info": "Nhờ [~sangpt19] cung cấp thêm thông tin họ tên khách hàng cho yêu cầu này trước khi thực hiện trên hệ thống."}[verdict]
    assert "[~" not in _s02d(verdict, reporter_name="")["reply_text"] and "anh/chị" in _s02d(verdict, reporter_name="")["reply_text"]
    assert "start_on_conclusion" not in out  # #3343: no Start Date column — W1-02 writes it when it moves the ticket
    assert out["reply_only"] is True  # 2.5.1 (VADS-35387): W1-02 adds no summary / note comment, the ticket carries only the AMS comment
    assert _s02d(verdict, reporter_name="")["handoff_assignee"] is None
    if verdict == "need_info":
        assert "họ tên khách hàng" in out["ticket_note"] and out["reply_cause"].startswith("Còn thiếu: họ tên khách hàng")


@pytest.mark.parametrize("verdict", STOPS)
def test_a_stop_hands_nothing_over_and_says_what_a_person_should_do(verdict):
    out = _s02d(verdict)
    assert out["stop_reason"] and (out["reply_result"], out["reply_cause"], out["reply_text"], out["pl"], out["ticket_note"]) == ("",) * 5
    if verdict == "read_failed":
        assert "Jira" in _s02d("read_failed", ticket_unread=1)["stop_reason"] and "hồ sơ khách" in out["stop_reason"]
    if verdict == "ambiguous":
        assert "từ 2 hồ sơ" in out["stop_reason"] and "Không tự chọn" in out["stop_reason"]


# ── ONE hand-off, to W1-02, both sides ────────────────────────────────────────────────────────────────


def test_the_only_hand_off_is_the_w1_02_card():
    definition = _wf()["definition"]
    handoffs = [s for s in definition["steps"] if s["skill_ref"]["skill_id"] == "workflow_handoff"]
    assert [s["id"] for s in handoffs] == ["s02e_handoff"]
    p = handoffs[0]["params"]
    assert handoffs[0]["skill_ref"]["version"] == "1.3.0"
    assert p["allowed_targets"] == ["wf_ams_w1_02"] and p["target_workflow"] == "wf_ams_w1_02" and p["single_card"] is True
    assert p["business_keys"] == ["assignee", "assignee_team", "confirmed", "pl", "monitor", "reply_cause", "reply_result"]
    assert p["item_key"] == "${issue_key}:conclusion"
    assert p["item_version"] == "${s00v_requester_version.rows_derived.0.version}"
    assert handoffs[0]["guard"] == "s02d_ticket_text.rows_derived.0.verdict in ['matched', 'mismatch', 'not_found', 'need_info', 'title_desc_mismatch']"
    sent = p["handoff_inputs"]
    assert sent["reply_only"] == "${s02d_ticket_text.rows_derived.0.reply_only}"  # 2.5.1: ask-back ⇒ only the AMS comment
    assert not {"proof_note", "labels"} & set(sent) and sent["monitor"] == "${s00a_jira_get_issue.monitor_name?}"
    assert sent["epic"] == "${s02d_ticket_text.rows_derived.0.epic}"
    assert sent["assignee"] == "${s02d_ticket_text.rows_derived.0.handoff_assignee?}"
    assert sent["confirmed"] == "${s02d_ticket_text.rows_derived.0.handoff_confirmed?}"
    assert "start_on_conclusion" not in sent  # #3343: W1-02 writes Start Date after its own transition (#2704 passed it)


def test_w1_02_accepts_and_consumes_every_key_the_hand_off_sends():
    """Both sides: the keys of ``handoff_inputs`` (this workflow) ↔ the inputs W1-02 declares and reads (the W1 pack)."""
    sent = _steps()["s02e_handoff"]["params"]["handoff_inputs"]
    w1_02 = _wf(_w1(), "wf_ams_w1_02")
    declared = {i["name"]: i for i in w1_02["definition"]["inputs"]}
    assert set(sent) <= set(declared), sorted(set(sent) - set(declared))
    body = json.dumps(w1_02["definition"]["steps"], ensure_ascii=False)
    for key in sent:  # declared AND read by a step (a key W1-02 declares but never reads would be a silent drop)
        assert re.search(rf"(?<![A-Za-z0-9_.]){key}(?![A-Za-z0-9_])", body), key
    for key in _steps()["s02e_handoff"]["params"]["business_keys"]:
        assert key in sent, key


def _w1_01_handoff_keys() -> list[str]:
    step = next(s for s in _wf(_w1(), "wf_ams_w1_01")["definition"]["steps"] if s["id"] == "s07c_action")
    return sorted(step["params"]["handoff_inputs"])


def _supplied(keys) -> dict:
    required = {"issue_key": "VADS-1", "project_key": "VADS", "issue_type": "Support Request", "monitor": MONITOR}
    return {k: required.get(k) for k in keys}


def test_every_key_w1_01_hands_over_is_declared_by_this_workflow():
    """Both sides: W1-01 ``s07c_action`` sends ONE key set to every target; the platform refuses an undeclared key at run time."""
    from services.runtime.triggers.targets import check_declared_inputs

    keys = _w1_01_handoff_keys()
    assert not set(keys) - {i["name"] for i in _wf()["definition"]["inputs"]}
    check_declared_inputs(_wf()["definition"], _supplied(keys), store=None, tenant_id="long_chau")  # does not raise


def test_the_monitor_is_the_ticket_monitor_w1_01_hands_over_not_a_pick_from_ams_monitors():
    """#2724 / CI VADS-35267: 2.3.0 asked for an ``ams_monitors`` username, W1-01 hands over the ticket Monitor's email, so the
    hand-off died with HandoffInputInvalid. Same model as SR-18.1: a carried, optional input; the Monitor is read from the ticket."""
    from services.runtime.triggers.targets import SpawnRefused, check_declared_inputs

    definition = _wf()["definition"]
    monitor = next(i for i in definition["inputs"] if i["name"] == "monitor")
    assert "x-agentos-options-from" not in monitor and "pattern" not in monitor
    assert monitor["required"] is False and monitor["handoff_only"] is True and monitor["advanced"] is True
    assert monitor == next(i for i in _wf(wf_id="wf_ams_sr_18_1")["definition"]["inputs"] if i["name"] == "monitor")
    handed = {"issue_key": "VADS-1", "project_key": "VADS", "issue_type": "Support Request", "monitor": "someone@fpt.com"}
    check_declared_inputs(definition, handed, store=None, tenant_id="long_chau")  # does not raise
    check_declared_inputs(definition, {k: v for k, v in handed.items() if k != "monitor"}, store=None, tenant_id="long_chau")
    # red on 2.3.0: the table-sourced, required monitor refuses the email (store=None ⇒ the table cannot be read ⇒ fail-closed)
    old = json.loads(json.dumps(definition))
    for i in old["inputs"]:
        if i["name"] == "monitor":
            i.pop("handoff_only", None)
            i.update({"required": True, "x-agentos-options-from": {"label": "label", "table": "ams_monitors", "value": "username"}})
    with pytest.raises(SpawnRefused) as err:
        check_declared_inputs(old, handed, store=None, tenant_id="long_chau")
    assert err.value.code == "HandoffInputInvalid"
    # the Monitor comes from the ticket read, with no get_user_access step
    steps = _steps()
    assert "s00m_monitor_email" not in steps
    assert not [s for s in steps.values() if "get_user_access" in s["skill_ref"]["skill_id"]]
    facts = steps["s00b_ticket_facts"]
    assert facts["inputs"]["rows"][0]["monitor_email_raw"] == "${s00a_jira_get_issue.monitor_email?}"
    assert "s00m_monitor_email" not in json.dumps(_wf()["definition"])


def test_the_check_is_red_when_the_widened_inputs_are_removed():
    from services.runtime.triggers.targets import SpawnRefused, check_declared_inputs

    definition = json.loads(json.dumps(_wf()["definition"]))
    gone = {"channel", "customer_phone", "message_content", "message_date"}
    definition["inputs"] = [i for i in definition["inputs"] if i["name"] not in gone]
    with pytest.raises(SpawnRefused) as err:
        check_declared_inputs(definition, _supplied(_w1_01_handoff_keys()))
    assert all(name in str(err.value) for name in gone)


@pytest.mark.parametrize("verdict", VERDICTS)
def test_the_guards_and_the_degraded_case_of_each_verdict(verdict):
    steps = _steps()
    state = {"s01b_compare": {"rows_derived": [{"verdict": verdict}]},
             "s02d_ticket_text": {"rows_derived": [{"verdict": verdict, "stop_reason": _s02d(verdict)["stop_reason"]}]}}
    assert eval_guard_tristate(steps["s02c_evidence"]["guard"], state) is (verdict == "matched")
    handoff = steps["s02e_handoff"]
    assert eval_guard_tristate(handoff["guard"], state) is (verdict in HANDED_OFF)
    cases = [c for c in handoff["degrade_when_skipped"]["cases"] if eval_guard_tristate(c["when"], state) is True]
    assert len(cases) == (1 if verdict in STOPS else 0)  # a conclusion is handed over, not degraded
    assert [c.get("review") for c in handoff["degrade_when_skipped"]["cases"]] == [None, "no_monitor", "ambiguous", "read_failed"]
    ready = {"s00b_ticket_facts": {"rows_derived": [{"ready": 0 if verdict in ("need_info", "no_monitor", "out_of_scope") else 1}]}}
    assert eval_guard_tristate(steps["s01a_search_person"]["guard"], ready) is (verdict not in ("need_info", "no_monitor", "out_of_scope"))


# ── R-1 copy rule: nothing a user reads carries the jargon ────────────────────────────────────────────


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

