"""#2731 (spec ams-sr-14-1 R-1…R-6) — wf_ams_sr_14_1 2.0.0 «Hỗ trợ check lịch hẹn tiêm» in the W5 pack.

A hand-written fragment REPLACES the 1.1.6 draft (``deploy: false`` in the overlay, as SR-18.1 #2652): the ticket is read with
jira-requester-read, the Bước 4 gate is the W1 ``ams_required_fields`` SR-14.1 row (mã LC), each customer on the ticket is read as
the ticket Monitor through aegis ``vac-rsa-be-v2-health`` (person, open appointments, doses), the verdict is deterministic and EVERY
conclusion goes through ONE hand-off to WF-W1-02. The behaviour is scored by the golden ``wf_ams_sr_14_1.jsonl``
(``test_s3_w5_golden.py``); this file pins the shape, the per-customer rules by the repo's own expression engine, and the W1 rows.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from services.tests._golden_fake_engine import _interpret, compiled_definition, load_pack_file

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services/runtime/workforce_seed/packs"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
WF, STEM, PACK_FILE = "wf_ams_sr_14_1", "ams-w5-customer-vaccination-data", "ams-w5-customer-vaccination-data.json"
STEPS = ["s00a_jira_get_issue", "s00r_required_agent_comments", "s00l_comment_history", "s00l_line_values", "s00r_required",
         "s00v_requester_version", "s00b_ticket_facts", "s01a_get_person_by_lcv", "s01b_get_schedules", "s01c_person_facts",
         "s01d_get_history", "s01e_customer_facts", "s02a_detect", "s02c_evidence", "s02d_ticket_text", "s02e_handoff"]
VERDICTS = ("answered", "no_appointment", "missing_info", "no_monitor", "read_failed")
TECHNICAL = re.compile(r"\bAMS\b|aegis|mcp|RSA|https?:|run_[0-9a-f]|LP\d{7,18}", re.I)


def _load(path: Path) -> dict:
    return json.loads(path.read_text("utf-8"))


def _wf() -> dict:
    return next(w for w in _load(PACKS / PACK_FILE)["workflows"] if w["id"] == WF)


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in _wf()["definition"]["steps"]}


def _w1_rows(name: str, use_case: str = "SR-14.1") -> list[dict]:
    table = next(t for t in _load(PACKS / "ams-w1-ticket-coordination.json")["tables"] if t["name"] == name)
    return [r for r in table["rows"] if r["use_case"] == use_case]


_COMPILED: dict = {}


def _derive(step_id: str, row: dict) -> dict:
    if not _COMPILED:
        _COMPILED.update({s["id"]: s for s in compiled_definition(load_pack_file(PACK_FILE), WF)["steps"]})
    spec = _COMPILED[step_id]["config"]["skill_spec"]
    out = _interpret(spec, {"rows": [row]}, "run_t", step_id)
    frame = next(iter(out.values()))
    return (frame.get("records") or [frame])[0] if isinstance(frame, dict) and "records" in frame else frame


def test_the_fragment_replaces_the_draft_and_is_what_the_pack_ships():
    overlay = _load(PACKS / f"authoring/{STEM}.json")
    assert overlay["workflows"][WF] == {"deploy": False} and WF in overlay["include_workflows"]
    shipped, frag = _wf(), _load(PACKS / "authoring/fragments/wf_ams_sr_14_1.json")["workflow"]
    for key in ("id", "name", "version", "status", "data_classes", "data_purpose", "golden", "intent"):
        assert shipped[key] == frag[key], key
    assert shipped["version"] == "2.2.0"  # #2773: jira-requester-read runner_pat and shipped["status"] == "published"
    assert [s["id"] for s in shipped["definition"]["steps"]] == STEPS
    assert shipped["definition"]["steps"] == frag["definition"]["steps"]


def test_read_only_no_llm_no_approval_one_hand_off_to_w1_02():
    steps, text = _steps(), json.dumps(_wf()["definition"], ensure_ascii=False)
    assert "jira-confluence" not in text and "rsa-vaccine" not in text and "update_customer" not in text
    assert not [s for s in steps.values() if s["type"] in ("approval", "human_task")]
    hand = [s for s in steps.values() if s["skill_ref"]["skill_id"] == "workflow_handoff"]
    assert [s["id"] for s in hand] == ["s02e_handoff"]
    assert hand[0]["params"]["allowed_targets"] == ["wf_ams_w1_02"] and hand[0]["params"]["single_card"] is True


def test_every_customer_read_is_as_the_monitor_with_the_three_aegis_tools():
    steps = _steps()
    strat = _wf()["definition"]["mcp_server_strategies"]
    # #2773: the ticket is read with the runner's PAT (server default runner_pat, as SR-01.2 #2746 / SR-22.1)
    assert strat == {"vac-person-lookup": "item_actor_sso", "vac-injection-history-read": "item_actor_sso"}
    pack = json.loads((PACKS / "ams-w5-customer-vaccination-data.json").read_text("utf-8"))
    jira = next(s for s in pack["mcp_servers"] if s["server_key"] == "jira-requester-read")
    assert jira["token_strategy"] == "runner_pat"
    for sid, skill in (("s01a_get_person_by_lcv", "mcp_vac_person_lookup_get_vaccine_person_by_lcv_id"),
                       ("s01b_get_schedules", "mcp_vac_injection_history_read_get_injection_schedules"),
                       ("s01d_get_history", "mcp_vac_injection_history_read_list_injection_history")):
        s = steps[sid]
        assert s["skill_ref"]["skill_id"] == skill
        assert s["for_each"]["actor_from"] == "${cust.monitor_email}" and s["for_each"]["max_items"] == 10
        assert s["for_each"]["on_item_error"] == "continue"


def test_the_library_skills_match_the_mock_contract():
    from tools.mcp_mock import load_fixture

    lib = {s["skill_id"]: s for s in _load(PACKS / "library-vac-sales.json")["skills"]}
    tools = {t["name"]: t for t in load_fixture("vac-injection-history-read")["tools"]}
    for sid, tool, args in (("mcp_vac_injection_history_read_get_injection_schedules", "getInjectionSchedules", {"lcvId"}),
                            ("mcp_vac_injection_history_read_list_injection_history", "listInjectionHistory", {"personId", "lcvId"})):
        skill = lib[sid]
        assert skill["mcp_server"] == "vac-injection-history-read" and skill["tools"] == [tool]
        assert skill["delegation_level"] == "L0" and skill["credential"] == "required"
        assert set(skill["spec"]["operations"][0]["params"]["arguments"]) == args
        assert set(tools[tool]["input_schema"]["required"]) == args and tools[tool]["effects"] == "read"
        assert set(tools[tool]["output_schema"]["properties"]) == {"items"}


def test_the_w1_rows():
    gate = _w1_rows("ams_required_fields")
    assert [r["field"] for r in gate] == ["lcv_code"]
    assert gate[0]["pattern"] == next(r for r in _w1_rows("ams_required_fields", "SR-18.1") if r["field"] == "lcv_code")["pattern"]
    assert _w1_rows("ams_use_case_fields") == [{"project": "VADS", "use_case": "SR-14.1", "pl": "", "epic": "", "assignee": "",
                                               "monitor_only": True, "monitor_ams_required": False}]
    vads = [r for r in _w1_rows("ams_use_case_keywords") if r["project"] == "VADS"]
    assert len(vads) == 5 and all(r["weight"] == 3 for r in vads)
    for title in ("CL 5041323 - HỖ TRỢ CHECK LỊCH HẸN TIÊM", "[Calllog 5009981] Kiểm tra lịch hẹn tiêm của KH",
                  "KH phản ánh không nhận được lịch nhắc tiêm", "có thao tác xóa lịch hẹn không"):
        assert any(all(re.search(p, title) for p in r["all_of"]) and not any(re.search(p, title) for p in r["none_of"])
                   for r in vads), title


RULES = [{"use_case": "SR-14.1", "field": "lcv_code", "pattern": "(?<![a-z0-9])lp\\d{7,18}(?!\\d)"}]


def _s00b(text: str, monitor: str = "m.mau@mock.example") -> dict:
    return _derive("s00b_ticket_facts", {"gate_complete": 1, "gate_missing": "", "monitor_email_raw": monitor, "rules": RULES,
                                         "ticket_error": "", "ticket_raw": text})


def test_s00b_splits_the_ticket_per_customer_with_its_vaccine_and_date():
    text = ("HỖ TRỢ CHECK LỊCH HẸN TIÊM\n*1, KH A*\n * Mã LC: LP900000000000000002\n * Vaccine: Zona\n * Ngày hẹn: 21/11/2026\n"
            "*2, KH B*\n Mã LCV LP900000000000000003\n * Vaccine: Phế cầu, 6 trong 1\n * Ngày hẹn: 5/1/2027\nEm cảm ơn")
    got = _s00b(text)
    assert got["customers"] == [
        {"lcv_id": "LP900000000000000002", "ticket_date": "2026-11-21", "ticket_vaccine": "Zona"},
        {"lcv_id": "LP900000000000000003", "ticket_date": "2027-01-05", "ticket_vaccine": "Phế cầu, 6 trong 1"}]
    assert got["ready"] == 1 and [x["lcv_id"] for x in got["lookup"]] == ["LP900000000000000002", "LP900000000000000003"]


def test_s00b_stops_without_a_code_or_a_monitor_and_keeps_ten_customers():
    assert _s00b("không có mã")["pre_stop"] == "missing_info"
    assert _s00b("Mã LC: LP900000000000000002", monitor="")["pre_stop"] == "no_monitor"
    many = "\n".join(f"Mã LC: LP9000000000000001{i:02d}" for i in range(12))
    got = _s00b(many)
    assert len(got["customers"]) == 10 and got["over_limit"] == 1


def _s01e(checks_in: list[dict]) -> dict:
    """checks_in: per customer {date, state, opens: [dates], doses: [dates]}"""
    customers = [{"lcv_id": f"LP90000000000000000{i}", "ticket_date": c["date"], "ticket_vaccine": "Zona"} for i, c in enumerate(checks_in)]
    persons = [{"lcv_id": cu["lcv_id"], "person_id": "p" if c["state"] == "found" else "", "state": c["state"]}
               for cu, c in zip(customers, checks_in)]
    jobs = [{"lcv_id": p["lcv_id"], "person_id": "p", "monitor_email": "m"} for p in persons if p["state"] == "found"]
    s_items = [None if c.get("s_fail") else {"items": [{"appointmentDate": d + "T09:00:00+07:00", "vaccineName": "Zona", "shopName": "LC",
                                                         "isPaid": True} for d in c["opens"]]} for c in checks_in]
    s_report = [{"status": "failed" if c.get("s_fail") else "succeeded"} for c in checks_in]
    h_items = [{"items": [{"vaccinatedDate": d + "T09:00:00+07:00", "vaccineName": "Zona", "shopName": "LC"} for d in c["doses"]]}
               for c in checks_in if c["state"] == "found"]
    return _derive("s01e_customer_facts", {"customers": customers, "issue_key": "VADS-1", "persons": persons, "jobs": jobs,
                                           "s_items": s_items, "s_report": s_report, "h_items": h_items,
                                           "h_report": [{"status": "succeeded"}] * len(h_items), "pre_stop": ""})


@pytest.mark.parametrize("case, check, verdict", [
    ({"date": "2026-11-21", "state": "found", "opens": ["2026-11-21"], "doses": []}, "appointment_match", "answered"),
    ({"date": "2026-11-21", "state": "found", "opens": ["2026-12-15"], "doses": []}, "appointment_other_date", "answered"),
    ({"date": "", "state": "found", "opens": ["2026-12-15"], "doses": []}, "appointment_open", "answered"),
    ({"date": "2026-11-21", "state": "found", "opens": [], "doses": ["2026-11-22"]}, "already_injected", "answered"),
    ({"date": "2026-11-21", "state": "found", "opens": [], "doses": ["2026-11-20"]}, "no_appointment", "no_appointment"),
    ({"date": "2026-11-21", "state": "not_found", "opens": [], "doses": []}, "person_not_found", "answered"),
    ({"date": "2026-11-21", "state": "failed", "opens": [], "doses": []}, "read_failed", "read_failed"),
    ({"date": "2026-11-21", "state": "found", "opens": [], "doses": [], "s_fail": True}, "read_failed", "read_failed"),
])
def test_the_verdict_of_one_customer(case, check, verdict):
    got = _s01e([case])
    assert got["checks"] == [check] and got["verdict"] == verdict
    assert not TECHNICAL.search("\n".join(got["lines"])), got["lines"]


def test_one_customer_without_appointment_sends_the_ticket_to_the_project():
    got = _s01e([{"date": "2026-11-21", "state": "found", "opens": ["2026-11-21"], "doses": []},
                 {"date": "2026-11-21", "state": "found", "opens": [], "doses": []}])
    assert got["checks"] == ["appointment_match", "no_appointment"] and got["verdict"] == "no_appointment"
    assert got["project_masked"] == "LP90…0001"


@pytest.mark.parametrize("verdict", VERDICTS)
def test_texts_have_no_ams_code_or_technical_word(verdict):
    got = _derive("s02d_ticket_text", {"evidence_filename": "x.png", "evidence_ref": "r", "lines": ["- KH LP90…0002, vaccine Zona: có lịch hẹn."],
                                       "missing_text": "mã LC", "over_limit": 0, "project_masked": "LP90…0002",
                                       "reporter_name": "sangpt19", "ticket_unread": 0, "verdict": verdict})
    for key in ("reply_text", "ticket_note", "reply_result", "reply_cause", "stop_reason"):
        assert not TECHNICAL.search(str(got[key] or "")), (key, got[key])
    assert (got["pl"], got["reply_only"]) == {"no_appointment": ("Vaccine", False), "answered": ("", True)}.get(verdict, ("", False))
    assert bool(got["stop_reason"]) == (verdict in ("missing_info", "no_monitor", "read_failed"))


def test_the_golden_covers_every_ticket_verdict_and_never_writes():
    cases = [json.loads(line) for line in (GOLDEN / f"{WF}.jsonl").read_text("utf-8").splitlines()[1:]]
    assert {c["kind"] for c in cases} == set(VERDICTS)
    for c in cases:
        d = c["expect"]["decisions"]
        assert d["writes"] == 0 and d["human_approvals"] == 0 and d["calls.jira-confluence.jira_add_comment"] == 0


def test_two_customers_no_longer_mask_to_the_same_string():
    """#3174 — tìm ra từ E2E VADS-35595.

    Che 4+4 làm hai mã khác nhau cùng ra một chuỗi (vd «LP58…0835»); comment
    ghi «nhờ dự án lấy log thao tác lịch hẹn của khách LP58…0835» nên dự án không biết tra
    khách nào. Mã LP luôn mở đầu «LP58» (LP + 2 số đầu mã shop) nên chỉ còn 4 số cuối để
    phân biệt.
    """
    from services.runtime.specs.expr_engine import evaluate

    a, b = "LP999000111222333444", "LP999000111222555444"  # tổng hợp, cùng dạng mã thật
    wf = next(w for w in _pack()["workflows"] if w["id"] == "wf_ams_sr_14_1")
    step = next(s for s in wf["definition"]["steps"] if s["id"] == "s01e_customer_facts")
    expr = next(d["expr"] for d in step["params"]["derivations"] if d["as"] == "masked")
    masked = evaluate(expr, {"col": {"customers": [{"lcv_id": a}, {"lcv_id": b}]}})
    assert masked == ["LP9990…333444", "LP9990…555444"]
    assert masked[0] != masked[1]
    assert a not in masked[0] and b not in masked[1]      # vẫn che
    # mã ngắn thì giữ nguyên, không cắt thành vô nghĩa
    assert evaluate(expr, {"col": {"customers": [{"lcv_id": "LP12345"}]}}) == ["LP12345"]
