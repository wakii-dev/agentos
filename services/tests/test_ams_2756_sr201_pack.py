"""#2756 (spec ams-sr-20-1-software-key R-1…R-6, R-8; AD-3…AD-7) — wf_ams_sr_20_1 1.0.0 «Cung cấp file KEY phần mềm» in the W2 pack.
A hand-written fragment (include_workflows of the W2 overlay): the ticket is read with the jira server, the gate is the W1
``ams_required_fields`` SR-20.1 rows, the order is read ONCE with ``getOrderCheckSnapshot`` as the ticket Monitor
(``item_actor_sso``), every product code is checked on ``lines[]`` (on the order · same quantity · order Completed), and every
conclusion goes through ONE hand-off to WF-W1-02. No write, no approval of its own, no model. The behaviour is scored by the golden
``wf_ams_sr_20_1.jsonl``; this file pins what a golden cannot see: the shape of the pack, both sides of the hand-off
(W1-01 → this workflow → W1-02), the guards and derivations evaluated by the repo's own expression engine.
Red when reverted: a per-code lookup (for_each over the codes), a PL on a failed or not-found ticket, a second hand-off, a Jira
write in the workflow, a hard-coded PL / Epic / sentence in an expression, a key or password field read from any tool.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from services.runtime.specs.guard import eval_guard_tristate
from services.tests._ams_required_check import required_check
from services.tests._golden_fake_engine import _interpret, compiled_definition, load_pack_file, run_and_score

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services/runtime/workforce_seed/packs"
GOLDEN = Path(__file__).parent / "fixtures" / "workflow_golden"
WF, STEM, PACK_FILE = "wf_ams_sr_20_1", "ams-w2-order-payment-investigation", "ams-w2-order-payment-investigation.json"
SKILL = "mcp_ict_order_read_get_order_check_snapshot"
ORDER = "58000000000000000020101"  # synthetic
MONITOR = "monitor.mau20@mock.example"
CONFIRM = [{"author": "nguoi duyet mau", "author_name": "5368", "created": "2026-12-01T09:30:00.000+0700", "body": "Đồng ý"}]
STOPS = ("missing_info", "too_many_skus", "no_monitor", "read_failed")
HANDED = ("all_passed", "all_failed", "mixed", "need_info", "not_on_rsa")
VERDICTS = (*STOPS, *HANDED)
#: what a requester or a project team must never read (a system, protocol or tool word, a run id)
TECHNICAL = re.compile(r"\bAMS\b|aegis|mcp|\bRSA\b|\bOMS\b|https?:|run_[0-9a-f]|getOrder|orderStatus", re.I)
JARGON = re.compile(r"agent|trợ lý|archetype", re.I)  # naming-ignore: the banned display words this test checks for (P4 R-1)


def _load(path: Path) -> dict:
    return json.loads(path.read_text("utf-8"))


def _fragment() -> dict:
    return _load(PACKS / "authoring/fragments/wf_ams_sr_20_1.json")


def _pack() -> dict:
    return _load(PACKS / PACK_FILE)


def _w1() -> dict:
    return _load(PACKS / "ams-w1-ticket-coordination.json")


def _wf(pack: dict | None = None, wf_id: str = WF) -> dict:
    return next(w for w in (pack or _pack())["workflows"] if w["id"] == wf_id)


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in _wf()["definition"]["steps"]}


def _table(pack: dict, name: str) -> dict:
    return next(t for t in pack["tables"] if t["name"] == name)


_COMPILED: dict = {}


def _derive(step_id: str, row: dict) -> dict:
    """The one record of ``step_id`` (a column_derive / rule_table_decision step) on ``row``, by the repo's engine."""
    if not _COMPILED:
        _COMPILED.update({s["id"]: s for s in compiled_definition(load_pack_file(PACK_FILE), WF)["steps"]})
    spec = _COMPILED[step_id]["config"]["skill_spec"]
    out = _interpret(spec, {"facts": [row]} if step_id == "s02a_detect" else {"rows": [row]}, "run_t", step_id)
    frame = next(iter(out.values()))
    return (frame.get("records") or [frame])[0] if isinstance(frame, dict) and "records" in frame else frame


# ── the fragment is what the pack ships ─────────────────────────────────────────────────────────────────────────────────
def test_the_fragment_is_included_and_is_what_the_pack_ships():
    overlay = _load(PACKS / f"authoring/{STEM}.json")
    assert WF in overlay["include_workflows"] and WF not in (overlay.get("workflows") or {})
    shipped, frag = _wf(), _fragment()["workflow"]
    assert shipped == frag  # the finish adds nothing: W1-01's hand-over keys are declared by the fragment itself
    assert (shipped["version"], shipped["status"]) == ("1.3.0", "published")  # 1.2.0: #3045 mail to KhoiPD; 1.3.0: #3344 not_on_rsa via W1-04
    assert shipped["golden"] == "services/tests/fixtures/workflow_golden/wf_ams_sr_20_1.jsonl"
    pack = _pack()
    assert pack["deployment"]["workflow_tenants"][WF] == ["fptshop"] and f"workflow:{WF}" in pack["intent_labels"]
    assert _fragment()["external_tables"] == ["ams_required_fields", "ams_reopen_statuses", "ams_confirmers",
                                              "ams_data_export_chains"]  # #3045: the W7 mail row (one table, one pack)
    assert pack["pack_version"] == overlay["pack"]["pack_version"] == "0.7.72"  # 0.7.70: #3089 R-24 (mã ngắn 5+7); 0.7.62: #3045


def test_the_steps_in_order():
    assert list(_steps()) == ["s00a_jira_get_issue", "s00r_required_agent_comments", "s00r_required", "s00v_requester_version",
                              "s00b_ticket_facts", "s01a_get_order_check_snapshot", "s01b_order_facts", "s01c_sku_table",
                              "s02a_detect", "s02b_conclusion", "s02d_ticket_text", "s02e_handoff",
                              "s03a_mail", "s03b_body_ref", "s03c_mail_send"]  # #3045


# ── R-8: reads one order tool once, writes nothing, asks no approval, runs no model, reads no key ─────────────────────────
def test_read_only_no_approval_no_model():
    steps = _steps()
    mcp = {s["skill_ref"]["skill_id"] for s in steps.values() if s["skill_ref"]["skill_id"].startswith("mcp_")}
    assert mcp == {"mcp_jira_jira_get_issue", SKILL}
    assert not [s for s in steps.values() if s.get("type") in ("approval", "human_task") or "approver_role" in s]
    text = json.dumps(_wf()["definition"], ensure_ascii=False)
    for word in ("jira_add_comment", "jira_update_issue", "jira_add_attachment", "jira_transition", "getOrderByOrderCode"):
        assert word not in text, word
    compiled = compiled_definition(load_pack_file(PACK_FILE), WF)
    kinds = {op.get("kind") for s in compiled["steps"] for op in ((s.get("config") or {}).get("skill_spec") or {}).get("operations") or []}
    assert not kinds & {"extract", "llm_generate"}
    server = next(s for s in _pack()["mcp_servers"] if s["server_key"] == "ict-order-read")
    assert "getOrderCheckSnapshot" in server["allow_tools"] and server["delegation_level"] == "L0"
    assert _wf()["definition"]["mcp_server_strategies"] == {"ict-order-read": "item_actor_sso"}


def test_the_order_is_read_once_as_the_monitor_and_only_code_status_and_lines_are_used():
    read = _steps()["s01a_get_order_check_snapshot"]
    assert read["skill_ref"] == {"skill_id": SKILL, "version": "1.0.0"}
    assert read["for_each"]["max_items"] == 1 and read["for_each"]["actor_from"] == "${order.monitor_email}"
    assert read["for_each"]["over"] == "${s00b_ticket_facts.rows_derived.0.lookup}"  # ONE item per ticket, never one per code
    blob = json.dumps(_steps()["s01b_order_facts"]["inputs"])
    used = set(re.findall(r"s01a_get_order_check_snapshot\.items\.0\.(\w+)", blob))
    assert used == {"orderCode", "orderStatus", "lines"}
    whole = json.dumps(_wf()["definition"], ensure_ascii=False).lower()
    assert not re.search(r"(password|mật khẩu|license_?key|keycode|serial)\W*\}", whole)  # no key / password value is ever read


def test_pl_epic_come_from_the_conclusion_table_and_sentences_are_step_data():
    step = _steps()["s02d_ticket_text"]
    row = step["inputs"]["rows"][0]
    assert row["cfg"] == {"use_case": "SR-20.1"}
    assert (row["conclusion_pl"], row["conclusion_epic"], row["join_status"]) == (
        "${s02b_conclusion.rows_mapped.0.pl?}", "${s02b_conclusion.rows_mapped.0.epic?}",
        "${s02b_conclusion.rows_mapped.0._join_status?}")
    lookup = _steps()["s02b_conclusion"]
    assert lookup["skill_ref"] == {"skill_id": "table_lookup", "version": "1.0.0"}  # the SR-23.1 s03b_conclusion shape
    assert lookup["inputs"] == {"reference": "${table.ams_w2_conclusions}", "rows": "${s02a_detect.decisions}"}
    assert lookup["params"] == {"left_on": ["use_case", "project", "check_id"], "right_on": ["use_case", "project", "conclusion"]}
    facts = _steps()["s01b_order_facts"]["inputs"]["rows"][0]
    assert (facts["use_case"], facts["project"]) == ("SR-20.1", "${project_key}")  # the keys the lookup joins on
    table = _table(_pack(), "ams_w2_conclusions")
    mine = [r for r in table["rows"] if r["use_case"] == "SR-20.1"]
    assert [(r["project"], r["conclusion"], r["pl"], r["epic"], r["team"], r["assignee"], r["pl_classify_only"]) for r in mine] == [
        ("FADS", "all_passed", "ICT5", "FADS-3347", "", "", False)]  # assignee from W1 ams_assignee_by_pl FADS · ICT5
    overlay = _load(PACKS / f"authoring/{STEM}.json")
    over = next(t for t in overlay["pack"]["tables"] if t["name"] == "ams_w2_conclusions")
    assert table["version"] == over["version"] == "1.59.1"
    assert [r for r in over["rows"] if r["use_case"] == "SR-20.1"] == mine
    assert {"c1", "c2", "c3", "c6", "pos", "need"} <= set(row["texts"])
    exprs = json.dumps(step["params"]["derivations"], ensure_ascii=False)
    for literal in ("ICT5", "FADS-3347", "VanLTB8", "5368", "NhaNT4", "ICT1"):
        assert literal not in exprs, literal
    assert "{assignee}" in row["texts"]["c6"]  # W1-02 tags the person of ams_assignee_by_pl FADS · ICT5
    assert _steps()["s01b_order_facts"]["inputs"]["rows"][0]["ok_status_names"] == ["Completed"]  # AD (OQ-1): data


# ── R-1: the facts, by the repo's engine, on the gate's own text ─────────────────────────────────────────────────────────
def _rules() -> list[dict]:
    return [r for r in _table(_w1(), "ams_required_fields")["rows"] if r["use_case"] == "SR-20.1"]


def _facts(description: str, *, comments=CONFIRM, monitor: str = MONITOR, error: str = "", parent: str = "",
           summary: str = "Cung cấp file KEY phần mềm") -> dict:
    (gate,) = required_check([dict(use_case="SR-20.1", required=_rules(), provided={}, description=description, summary=summary,
                                   comments=comments, attachments=[], agent_comment_times=[])])
    step = _steps()["s00b_ticket_facts"]["inputs"]["rows"][0]
    row = {**{k: v for k, v in step.items() if not str(v).startswith("${")},
           "comments": comments, "confirmers": _table(_w1(), "ams_confirmers")["rows"], "handoff_parent": parent,
           "key": gate["key"], "monitor_email_raw": monitor, "present": gate["present"], "reporter_name": "nvmau20",
           "rules": gate["rules"], "ticket_error": error}
    return _derive("s00b_ticket_facts", row)


def test_codes_and_quantities_are_paired_on_the_same_line_and_the_order_is_looked_up_once():
    got = _facts(f"Mã đơn hàng: {ORDER}\nMã SP: 00920101 - SL: 1\nMã SP: 00920102 - Số lượng key: 2")
    assert got["skus"] == [{"sku": "00920101", "qty": "1"}, {"sku": "00920102", "qty": "2"}]
    assert (got["pre_stop"], got["lookup"]) == ("", [{"order_code": ORDER, "monitor_email": MONITOR}])
    assert got["sku_text"] == "00920101 × 1; 00920102 × 2"


def test_one_code_and_one_quantity_on_two_lines_are_paired():
    got = _facts(f"Mã đơn hàng: {ORDER}\nMã sản phẩm: 00920101\nSố lượng: 3")
    assert got["skus"] == [{"sku": "00920101", "qty": "3"}] and got["pre_stop"] == ""


def test_the_newest_order_code_wins_and_the_other_is_named():
    older = "58000000000000000020999"
    got = _facts(f"Mã đơn hàng: {older}\nMã SP: 00920101 - SL: 1",
                 comments=[*CONFIRM, {"author": "nv", "author_name": "nvmau20", "created": "2026-12-01T10:00:00.000+0700",
                                      "body": f"Em sửa mã đơn đúng: {ORDER}"}])
    assert (got["order_code"], got["other_orders"]) == (ORDER, [older])


def test_two_codes_with_one_quantity_elsewhere_are_not_guessed():
    got = _facts(f"Mã đơn hàng: {ORDER}\nMã SP: 00920101\nMã SP: 00920102\nSL: 1")
    assert (got["pre_stop"], got["lookup"], got["need_text"]) == ("need_info", [], "số lượng key của mã 00920101, 00920102")


@pytest.mark.parametrize("kwargs, expect", [
    ({"description": "Mã SP: 00920101 - SL: 1"}, "missing_info"),
    ({"description": f"Mã đơn hàng: {ORDER}\nMã SP: 00920101 - SL: 1", "comments": []}, "missing_info"),
    ({"description": f"Mã đơn hàng: {ORDER}\nMã SP: 00920101 - SL: 1", "monitor": ""}, "no_monitor"),
    ({"description": f"Mã đơn hàng: {ORDER}\nMã SP: 00920101 - SL: 1", "error": "x"}, "read_failed"),
    ({"description": f"Mã đơn hàng: {ORDER}\n" + "\n".join(f"Mã SP: 009201{i:02d} - SL: 1" for i in range(11))}, "too_many_skus"),
])
def test_s00b_stops_before_any_lookup(kwargs, expect):
    got = _facts(**kwargs)
    assert (got["pre_stop"], got["ready"], got["lookup"]) == (expect, 0, [])


def test_a_hand_over_from_w1_01_counts_as_confirmed_because_w1_01_checked_it():
    got = _facts(f"Mã đơn hàng: {ORDER}\nMã SP: 00920101 - SL: 1", comments=[], parent="run_parent")
    assert (got["confirm_ok"], got["pre_stop"]) == (1, "")


@pytest.mark.parametrize("body", ["Không đồng ý", "ko duyệt", "Từ chối"])
def test_a_refusal_by_the_listed_approver_is_no_confirmation(body):
    got = _facts(f"Mã đơn hàng: {ORDER}\nMã SP: 00920101 - SL: 1",
                 comments=[{"author": "nguoi duyet mau", "author_name": "5368", "created": "2026-12-01T09:30:00.000+0700", "body": body}])
    assert (got["confirm_ok"], got["pre_stop"]) == (0, "missing_info")


# ── R-2 / R-3: the verdict per code and per ticket ───────────────────────────────────────────────────────────────────────
LINES = [{"itemCode": "00920101", "quantity": 1}, {"itemCode": "00920102", "quantity": 2}]


def _s01b(skus, *, status=4, lines=LINES, count=1, failed=0, report="succeeded", upstream="", found=ORDER, pre="") -> dict:
    row = {**{k: v for k, v in _steps()["s01b_order_facts"]["inputs"]["rows"][0].items() if not str(v).startswith("${")},
           "code": ORDER, "count": count, "failed": failed, "found_code": found, "lines": lines, "order_status_code": status,
           "pre_stop": pre, "reason": "", "skus": skus, "status": report, "upstream_code": upstream,
           "status_table": _table(_pack(), "ams_oms_order_status")["rows"]}
    return _derive("s01b_order_facts", row)


def test_every_code_passes():
    got = _s01b([{"sku": "00920101", "qty": "1"}, {"sku": "00920102", "qty": "2"}])
    assert got["verdict"] == "all_passed" and [r["result"] for r in got["table_rows"]] == ["Đạt", "Đạt"]


@pytest.mark.parametrize("skus, status, verdict, field, value", [
    ([{"sku": "00920199", "qty": "1"}], 4, "all_failed", "not_on_order", "00920199"),
    ([{"sku": "00920102", "qty": "1"}], 4, "all_failed", "qty_diff", "00920102 (ticket ghi 1, đơn có 2)"),
    ([{"sku": "00920101", "qty": "1"}], 1, "all_failed", "not_done", 1),
    ([{"sku": "00920101", "qty": "1"}], 5, "all_failed", "not_done", 1),  # PartialReturn is not «hoàn tất» (OQ-1)
    ([{"sku": "00920101", "qty": "1"}, {"sku": "00920199", "qty": "1"}], 4, "mixed", "fail_skus", "00920199"),
])
def test_a_failing_code(skus, status, verdict, field, value):
    got = _s01b(skus, status=status)
    assert (got["verdict"], got[field]) == (verdict, value)


def test_quantities_of_two_lines_of_the_same_code_add_up():
    got = _s01b([{"sku": "00920101", "qty": "3"}], lines=[{"itemCode": "00920101", "quantity": 1}, {"itemCode": " 00920101 ", "quantity": 2}])
    assert got["verdict"] == "all_passed"


@pytest.mark.parametrize("kwargs, verdict", [
    ({"count": 1, "failed": 1, "report": "failed", "upstream": "OMSAPI:00602", "found": ""}, "not_on_rsa"),
    ({"found": "", "lines": None, "status": None}, "not_on_rsa"),  # {}: the system has no such order
    ({"count": 1, "failed": 1, "report": "failed", "upstream": "OMSAPI:00403", "found": ""}, "read_failed"),
    ({"found": "58000000000000000099999"}, "read_failed"),  # another order than the ticket's: no conclusion
    ({"count": 0, "report": None, "found": ""}, "read_failed"),
    ({"pre": "need_info", "count": None, "report": None, "found": ""}, "need_info"),
])
def test_the_order_state(kwargs, verdict):
    assert _s01b([{"sku": "00920101", "qty": "1"}], **kwargs)["verdict"] == verdict


def test_the_rule_table_is_exclusive_and_returns_the_verdict():
    rules = _steps()["s02a_detect"]["params"]["rules"]
    assert sorted(r["id"] for r in rules) == sorted(VERDICTS)
    for verdict in VERDICTS:
        assert [d["check_id"] for d in _derive("s02a_detect", {"verdict": verdict})] == [verdict], verdict


# ── R-2 / R-4 / R-5: texts and hand-off values for every verdict ─────────────────────────────────────────────────────────
def _s02d(verdict: str, **kw) -> dict:
    row = {**{k: v for k, v in _steps()["s02d_ticket_text"]["inputs"]["rows"][0].items() if not str(v).startswith("${")},
           "fail_skus": "00920199", "missing_text": "Mã đơn hàng", "need_text": "số lượng key của mã 00920101", "not_done": 0,
           "conclusion_pl": "ICT5" if verdict == "all_passed" else "", "conclusion_epic": "FADS-3347" if verdict == "all_passed" else "",
           "join_status": "both" if verdict == "all_passed" else "left_only",
           "not_on_order": "00920199", "order_code": ORDER, "other_orders": [], "pass_skus": "00920101", "qty_diff": "",
           "reporter_name": "nvmau20", "sku_text": "00920101 × 1", "ticket_unread": 0, "verdict": verdict}
    return _derive("s02d_ticket_text", {**row, **kw})


@pytest.mark.parametrize("verdict", VERDICTS)
def test_requester_and_project_texts_have_no_technical_word(verdict):
    out = _s02d(verdict)
    for key in ("reply_text", "ticket_note", "team_comment", "stop_reason"):
        assert not TECHNICAL.search(out[key]) and not JARGON.search(out[key]), (verdict, key, out[key])


def test_all_passed_hands_ict5_the_epic_the_export_comment_and_the_rejection_sentence_key():
    out = _s02d("all_passed")
    assert (out["pl"], out["epic"], out["use_case"], out["reject_ask"], out["reply_only"]) == ("ICT5", "FADS-3347", "SR-20.1", True, False)
    assert out["team_comment"].startswith("Dear anh/chị {assignee},") and ORDER in out["team_comment"]
    assert "00920101 × 1" in out["team_comment"] and out["reply_text"] == "" and out["ticket_note"] == ""
    assert "KhoiPD" in out["proof_note"] and out["proof_note"].startswith("\n\n")


@pytest.mark.parametrize("verdict", ("all_failed", "mixed", "need_info"))
def test_a_failure_is_one_reply_to_the_requester_and_no_pl(verdict):
    out = _s02d(verdict)
    assert (out["pl"], out["epic"], out["reply_only"], out["reject_ask"], out["team_comment"]) == ("", "", True, False, "")
    assert out["reply_text"].startswith("Dear anh/chị [~nvmau20],") and out["reply_text"].count("Dear") == 1


def test_mixed_lists_the_passed_and_the_failed_codes():
    text = _s02d("mixed")["reply_text"]
    assert "mã đạt: 00920101" in text and "00920199" in text


def test_problems_of_three_kinds_are_one_sentence():
    text = _s02d("all_failed", qty_diff="00920102 (ticket ghi 1, đơn có 2)", not_done=1)["reply_text"]
    assert text.count("Nhờ anh/chị") == 1 and text.count(";") == 2


def test_not_on_rsa_is_a_card_without_pl_and_a_pos_note():
    out = _s02d("not_on_rsa")
    assert (out["pl"], out["reply_only"], out["team_comment"]) == ("", True, "")  # #3344 R-9: W1-04 posts it
    assert out["reply_text"] == (f"Dear anh/chị [~nvmau20], em chưa tìm thấy đơn hàng {ORDER} trên hệ thống bán hàng ICT, "
                                 "nhờ anh chị kiểm tra lại mã đơn giúp em.")
    assert "POS ICT" in out["ticket_note"] and ORDER in out["ticket_note"]
    assert "ICT1" in out["proof_note"]  # AMS attaches ICT1 by hand once the order is found on POS (AD-6)


@pytest.mark.parametrize("verdict", STOPS)
def test_a_stop_hands_nothing_over_and_says_why(verdict):
    out = _s02d(verdict)
    assert out["stop_reason"] and (out["reply_text"], out["pl"], out["ticket_note"], out["team_comment"]) == ("", "", "", "")


@pytest.mark.parametrize("verdict", VERDICTS)
def test_the_guards_and_the_degraded_case_of_each_verdict(verdict):
    handoff = _steps()["s02e_handoff"]
    out = _s02d(verdict)
    state = {"s02d_ticket_text": {"rows_derived": [{"verdict": verdict, "pl": out["pl"], "stop_reason": out["stop_reason"]}]}}
    assert eval_guard_tristate(handoff["guard"], state) is (verdict in HANDED and verdict != "all_passed")  # #3045: passed ⇒ mail
    assert eval_guard_tristate(handoff["degrade_when_skipped"]["unless"], state) is (verdict == "all_passed")
    cases = [c for c in handoff["degrade_when_skipped"]["cases"] if eval_guard_tristate(c["when"], state) is True]
    assert [c["review"] for c in cases] == ([verdict] if verdict in STOPS else [])


def test_all_passed_goes_to_the_mail_and_never_to_a_w1_02_card():
    # #3045 (AD-9): PL / Epic / comment of an agreed mail come from the chain row (agree_*), not from this run
    out = _s02d("all_passed", conclusion_pl="", conclusion_epic="", join_status="left_only")
    assert out["stop_reason"] == "" and out["mail_rule"] == f"mã đơn hàng {ORDER}; mã sản phẩm × số lượng key: 00920101 × 1"
    assert out["mail_confirm"] and _s02d("all_failed")["mail_rule"] == ""
    state = {"s02d_ticket_text": {"rows_derived": [{"verdict": "all_passed", "pl": "", "stop_reason": ""}]}}
    assert eval_guard_tristate(_steps()["s02e_handoff"]["guard"], state) is False
    for sid in ("s03a_mail", "s03b_body_ref", "s03c_mail_send"):
        assert _steps()[sid]["guard"].startswith("s02d_ticket_text.rows_derived.0.verdict == 'all_passed'"), sid


# ── R-6: ONE hand-off to W1-02, both sides ───────────────────────────────────────────────────────────────────────────────
def test_the_only_hand_off_is_one_w1_02_card_keyed_by_its_comments():
    handoffs = [s for s in _wf()["definition"]["steps"] if s["skill_ref"]["skill_id"] == "workflow_handoff"]
    assert [s["id"] for s in handoffs] == ["s02e_handoff", "s03c_mail_send"]  # #3045: + the mail of all_passed
    p = handoffs[0]["params"]
    assert p["allowed_targets"] == ["wf_ams_w1_02"] and p["target_workflow"] == "wf_ams_w1_02" and p["single_card"] is True
    assert p["business_keys"] == ["pl", "monitor", "reply_text", "team_comment", "ticket_note"]
    assert p["item_key"] == "${issue_key}:conclusion" and p["item_version"] == "${s00v_requester_version.rows_derived.0.version}"
    assert all(k in p["handoff_inputs"] for k in p["business_keys"])


def test_w1_02_declares_and_reads_every_key_the_hand_off_sends():
    sent = _steps()["s02e_handoff"]["params"]["handoff_inputs"]
    w1_02 = _wf(_w1(), "wf_ams_w1_02")
    declared = {i["name"]: i for i in w1_02["definition"]["inputs"]}
    assert set(sent) <= set(declared), sorted(set(sent) - set(declared))
    body = json.dumps(w1_02["definition"]["steps"], ensure_ascii=False)
    for key in sent:
        assert re.search(rf"(?<![A-Za-z0-9_.]){key}(?![A-Za-z0-9_])", body), key
    assert declared["reject_asks_reporter"]["type"] == "boolean" and declared["skip_narrative"]["type"] == "boolean"


def test_every_key_w1_01_hands_over_is_declared_by_this_workflow():
    from services.runtime.triggers.targets import check_declared_inputs
    step = next(s for s in _wf(_w1(), "wf_ams_w1_01")["definition"]["steps"] if s["id"] == "s07c_action")
    assert WF in step["params"]["allowed_targets"]
    keys = sorted(step["params"]["handoff_inputs"])
    assert not set(keys) - {i["name"] for i in _wf()["definition"]["inputs"]}
    required = {"issue_key": "FADS-1", "project_key": "FADS", "issue_type": "Service Request"}
    check_declared_inputs(_wf()["definition"], {k: required.get(k) for k in keys})
    assert [i["name"] for i in _wf()["definition"]["inputs"] if i.get("required")] == ["issue_key", "project_key", "issue_type"]


def test_displayed_text_has_no_banned_jargon_word():
    wf, d = _wf(), _wf()["definition"]
    texts = [wf["name"], wf["description"], d["name"], *wf["intent"]["examples"], *(s["title"] for s in d["steps"])]
    for rs in d["result_steps"]:
        texts += [*(rs.get("labels") or {}).values(), *(v for m in (rs.get("value_labels") or {}).values() for v in m.values())]
    assert not [t for t in texts if JARGON.search(t)]


# ── the golden ──────────────────────────────────────────────────────────────────────────────────────────────────────────
def _golden(name: str) -> list[dict]:
    return [json.loads(ln) for ln in (GOLDEN / name).read_text("utf-8").splitlines() if ln.strip()]


V = "outputs.s02a_detect.decisions.0.check_id"


def test_the_golden_covers_the_spec_cases_and_never_writes():
    config, cases = _golden("wf_ams_sr_20_1.jsonl")[0]["golden_config"], _golden("wf_ams_sr_20_1.jsonl")[1:]
    assert config["workflow_id"] == WF and config["pack_id"] == STEM and config["synthetic"] is True
    assert {c["expect"]["decisions"][V] for c in cases} >= {"all_passed", "missing_info", "all_failed", "mixed", "need_info",
                                                           "not_on_rsa", "read_failed", "no_monitor"}
    for c in cases:
        d = c["expect"]["decisions"]
        assert d["writes"] == 0 and d["human_approvals"] == 0 and c["approvals"] == [], c["id"]
        assert d["calls.ict-order-read.getOrderCheckSnapshot"] in (0, 1), c["id"]  # once per ticket at most
    text = json.dumps(cases, ensure_ascii=False).lower()
    assert "password" not in text and "mật khẩu" not in text


def test_the_golden_passes_offline_and_the_broken_one_exits_non_zero(tmp_path):
    code, scores = run_and_score(GOLDEN / "wf_ams_sr_20_1.jsonl", tmp_path / "ok", PACK_FILE, tenant="fptshop")
    assert code == 0, json.dumps(scores["cases"], ensure_ascii=False)[:2000]
    m = scores["metrics"]
    assert m["decision_strict"] == 1.0 and m["unapproved_writes"] == 0 and m["pii_hits"] == 0
    code, scores = run_and_score(GOLDEN / "wf_ams_sr_20_1_broken.jsonl", tmp_path / "bad", PACK_FILE, tenant="fptshop")
    assert code == 1 and scores["metrics"]["decision_strict"] == 0.0


# ── #3045 (T-9, AD-8): all_passed ⇒ the W7 mail, same expressions, recipients from the chain row ────────────────────────
def _block_step(sid: str) -> dict:
    return next(s for s in _load(PACKS / "authoring/blocks/ams_data_export.json")["steps"] if s["id"] == sid)


def test_the_mail_is_composed_by_the_w7_expressions_from_the_sr_20_1_chain_row():
    mine, w7 = _steps()["s03a_mail"], _block_step("ib_mail")
    want = json.loads(json.dumps(w7["params"]).replace("{{use_case}}", "SR-20.1"))
    assert mine["params"] == want and mine["skill_ref"] == w7["skill_ref"]  # one composer, no second copy of the rule
    row = mine["inputs"]["rows"][0]
    assert row["chains"] == "${table.ams_data_export_chains}" and row["attachments"] == [] and row["self"] == "${s00a_jira_get_issue.self?}"
    assert _steps()["s00a_jira_get_issue"]["skill_ref"]["version"] == "1.2.0"  # the version that returns self (link)
    w7_pack = _load(PACKS / "ams-w7-data-export.json")
    chain = [r for r in _table(w7_pack, "ams_data_export_chains")["rows"] if r["use_case"] == "SR-20.1"]
    assert [(r["project"], r["mail_to"], r["mail_cc"], r["agree_pl"], r["agree_epic"]) for r in chain] == [
        ("FADS", [], [], "ICT5", "FADS-3347")]  # accounts are entered on the Portal, never in the repo
    assert "{assignee}" in chain[0]["agree_team_comment"]


def test_the_mail_hand_off_is_the_w7_contract_and_its_result_comes_back_to_the_one_result_flow():
    mine, w7 = _steps()["s03c_mail_send"]["params"], _block_step("ib_mail_send")["params"]
    assert (mine["target_workflow"], mine["allowed_targets"], mine["item_key"]) == ("wf_mail_send", ["wf_mail_send"], "${issue_key}")
    a, b = mine["handoff_inputs"]["mail"], w7["handoff_inputs"]["mail"]
    assert set(a) == set(b) and "request_id" not in a
    for key in ("wait_for_reply", "reply_timeout_seconds", "result_target", "correlation_id"):
        assert a[key] == b[key], key
    assert a["approver"] == "${s00a_jira_get_issue.monitor_name?}"  # the ticket Monitor approves the one send
    send = _wf(_load(PACKS / "mail-worker.json"), "wf_mail_send")["definition"]["steps"][1]
    assert a["result_target"] in send["inputs"]["allowed_targets"]


@pytest.mark.parametrize("state,review", [("mail-config-missing", "mail_config_missing"),
                                          ("mail-template-invalid", "mail_template_invalid"), ("ready", None)])
def test_a_mail_that_cannot_be_sent_is_needs_review_and_never_sent(state, review):
    step = _steps()["s03c_mail_send"]
    vars_ = {"s02d_ticket_text": {"rows_derived": [{"verdict": "all_passed"}]},
             "s03a_mail": {"rows_derived": [{"mail_state": state, "bad_vars_line": "{x}"}]}}
    assert eval_guard_tristate(step["guard"], vars_) is (state == "ready")
    cases = [c["review"] for c in step["degrade_when_skipped"]["cases"] if eval_guard_tristate(c["when"], vars_) is True]
    assert cases == ([review] if review else [])
    other = {"s02d_ticket_text": {"rows_derived": [{"verdict": "mixed"}]}}
    assert eval_guard_tristate(step["degrade_when_skipped"]["unless"], other) is True  # only all_passed can miss its mail
