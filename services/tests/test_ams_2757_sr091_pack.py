"""#2757 (spec ams-sr-09-1 R-2…R-7, R-13, R-14) — wf_ams_sr_09_1 2.0.0 «Phân quyền IAM» + wf_ams_sr_09_1_remind 1.0.0 in the W6 pack.
Two hand-written fragments REPLACE the 1.1.7 draft (the overlay holds the draft back with ``deploy: false``): the ticket is read with
jira-requester-read, IAM is read through aegis iam-catalog + iam-user-access as the ticket Monitor, nothing is written to IAM, and
every path ends in AT MOST ONE hand-off (W1-02 for a conclusion / the 2.4 comment, W1-04 for a Monitor note). Assignee = Monitor is
set once by W1 at the scan (``ams_use_case_fields`` monitor_only), so no SR-09.1 hand-off passes ``assignee`` or ``monitor_only``.
The behaviour is scored by the goldens ``wf_ams_sr_09_1*.jsonl``; this file pins the shape of the pack and both sides of each hand-off.
Red when reverted: the 1.1.7 definition (server ``iam``, grant_permission, jira_add_comment), an ``assignee`` / ``monitor_only`` key
added back to a hand-off, a trigger JQL without its label, or a W1 workflow definition edited.
"""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import pytest

from services.runtime.specs.guard import eval_guard_tristate
from services.tests._golden_fake_engine import _interpret, compiled_definition, load_pack_file

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services/runtime/workforce_seed/packs"
PACK_FILE = "ams-w6-access-config-admin.json"
W1_FILE = "ams-w1-ticket-coordination.json"
BASE = "6c62eaafd"  # origin/ci the branch sits on (stage 3 rebase; was 9aeaa03b)
WF, REMIND = "wf_ams_sr_09_1", "wf_ams_sr_09_1_remind"
LBL_PROJECT, LBL_CONFIRM = "ams-sr-09-1-awaiting-project", "ams-sr-09-1-awaiting-confirm"
#: keys W1 sets once at the scan; SR-09.1 never passes them (Assignee = Monitor comes from ams_use_case_fields monitor_only)
SCAN_ONLY = ("assignee", "monitor_only")
OUTCOMES = ("has_role", "granted", "to_project", "ask_requester", "not_found", "cannot_check", "not_granted", "unresolved", "waiting")
TO_W102 = {"has_role", "granted", "to_project", "ask_requester", "not_found"}


def _load(path: Path) -> dict:
    return json.loads(path.read_text("utf-8"))


def _pack() -> dict:
    return _load(PACKS / PACK_FILE)


def _wf(wf_id: str, pack: dict | None = None) -> dict:
    return next(w for w in (pack or _pack())["workflows"] if w["id"] == wf_id)


def _steps(wf_id: str) -> dict[str, dict]:
    return {s["id"]: s for s in _wf(wf_id)["definition"]["steps"]}


def _w1_inputs(wf_id: str) -> set[str]:
    wf = next(w for w in _load(PACKS / W1_FILE)["workflows"] if w["id"] == wf_id)
    inputs = wf["definition"]["inputs"]
    return set(inputs) if isinstance(inputs, dict) else {i["name"] if isinstance(i, dict) else i for i in inputs}


def _handoffs(wf_id: str) -> list[dict]:
    return [s for s in _wf(wf_id)["definition"]["steps"] if s.get("skill_ref", {}).get("skill_id") == "workflow_handoff"]


_COMPILED: dict = {}


def _derive(step_id: str, row: dict) -> dict:
    """The one record of the column_derive ``step_id`` of WF on ``row``, by the repo's own engine."""
    if not _COMPILED:
        _COMPILED.update({s["id"]: s for s in compiled_definition(load_pack_file(PACK_FILE), WF)["steps"]})
    out = _interpret(_COMPILED[step_id]["config"]["skill_spec"], {"rows": [row]}, "run_t", step_id)
    frame = next(iter(out.values()))
    return (frame.get("records") or [frame])[0] if isinstance(frame, dict) and "records" in frame else frame


# ── fragments, overlay, no 1.1.7 remnant ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("wf_id", [WF, REMIND])
def test_fragment_is_the_shipped_workflow(wf_id):
    frag = _load(PACKS / f"authoring/fragments/{wf_id}.json")
    assert frag["workflow"] == _wf(wf_id)


def test_overlay_holds_the_draft_back_and_includes_both_fragments():
    ov = _load(PACKS / f"authoring/{PACK_FILE}")
    assert ov["workflows"][WF] == {"deploy": False}
    assert set(ov["include_workflows"]) == {WF, REMIND}
    assert _wf(WF)["version"] == "2.2.1" and _wf(REMIND)["version"] == "1.1.0"  # 2.0.1 = #2920; 2.2.0 / 1.1.0 = #2926; 2.2.1 = #2984


def test_ticket_is_read_with_the_runner_pat_not_the_owner_secret():
    # #2920: the jira-requester-read override = skill_owner_secret needs a per-step connection of the worker owner
    # nobody has (E2E FADS-53341: tool_error auth). No override => the server default runner_pat (as SR-14.1 #2773).
    pack = _pack()
    strat = _wf(WF, pack)["definition"]["mcp_server_strategies"]
    assert strat == {"iam-catalog": "item_actor_sso", "iam-user-access": "item_actor_sso"}
    jira = next(s for s in pack["mcp_servers"] if s["server_key"] == "jira-requester-read")
    assert jira["token_strategy"] == "runner_pat"
    frag = _load(PACKS / "authoring/fragments/wf_ams_sr_09_1.json")["workflow"]
    assert frag["definition"]["mcp_server_strategies"] == strat




def test_no_remnant_of_the_1_1_7_draft():
    pack = _pack()
    assert "iam" not in {s["server_key"] for s in pack["mcp_servers"]}
    for wf_id in (WF, REMIND):
        text = json.dumps(_wf(wf_id, pack), ensure_ascii=False)
        assert "grant_permission" not in text and "get_user_permissions" not in text
        assert "jira_add_comment" not in text
        assert "jira-confluence" not in {s.get("server") for s in _wf(wf_id, pack)["definition"]["steps"]}
        skills = {s.get("skill_ref", {}).get("skill_id", "") for s in _wf(wf_id, pack)["definition"]["steps"]}
        assert not {"mcp_iam_get_user_permissions", "mcp_iam_grant_permission"} & skills, skills
    servers = {s["server_key"]: s for s in pack["mcp_servers"]}
    assert {"iam-catalog", "iam-user-access", "jira-requester-read"} <= set(servers)


# ── hand-offs: one per path, both sides of the contract ──────────────────────────────────────────────


@pytest.mark.parametrize("wf_id", [WF, REMIND])
def test_every_handoff_key_is_a_declared_input_of_its_target_and_no_scan_only_key(wf_id):
    hos = _handoffs(wf_id)
    assert hos
    for step in hos:
        params = step["params"]
        targets = params["allowed_targets"]
        assert len(targets) == 1 and targets[0] in ("wf_ams_w1_02", "wf_ams_w1_04"), step["id"]
        keys = set(params["handoff_inputs"])
        assert keys <= _w1_inputs(targets[0]), (step["id"], sorted(keys - _w1_inputs(targets[0])))
        assert not keys & set(SCAN_ONLY), (step["id"], sorted(keys & set(SCAN_ONLY)))
        assert not set(params.get("business_keys") or []) & set(SCAN_ONLY), step["id"]


def test_main_handoffs_all_target_w1_02_and_there_is_no_monitor_note():
    steps = _steps(WF)
    # decision 2 (2026-12-07): system errors end degraded with a reason like SR-18.1: no W1-04 Monitor note at all
    assert "s07_monitor_note" not in steps
    assert [s["id"] for s in _handoffs(WF)] == ["s06_handoff", "s06r_handoff"]
    for hid in ("s06_handoff", "s06r_handoff"):
        assert steps[hid]["params"]["allowed_targets"] == ["wf_ams_w1_02"]
        assert steps[hid]["params"]["item_key"].endswith(":conclusion")
    assert "wf_ams_w1_04" not in json.dumps(_wf(WF)["definition"])
    names = {d["as"] for d in steps["s05d_ticket_text"]["params"]["derivations"]}
    assert not names & {"monitor_note", "note_key", "note_result"}
    # the degraded reasons sit on the hand-off step, one case per stop
    cases = {c["review"] for c in steps["s06_handoff"]["degrade_when_skipped"]["cases"]}
    assert cases == {"cannot_check", "not_granted", "unresolved"}


def _text_row(outcome: str, reason: str = "") -> dict:
    return {"outcome": outcome, "confirm_names": "HuyTN20", "reason": reason, "reread_note": "chưa thấy role Mock Editor",
            "key": "TADS-92001", "project": "TADS", "reporter_name": "nv.mau09", "monitor_name": "monitor.mau09", "code": "90001",
            "title_text": "01096", "system_name": "Mock Billing", "doc_link": "", "app_name": "Mock Billing",
            "roles_now": ["Mock Editor"] if outcome == "has_role" else [], "declared": "Mock Editor", "fields": [],
            "evidence_ref": "", "evidence_filename": "iam-access-check-run_t.png", "ticket_unread": 0}


@pytest.mark.parametrize(("outcome", "reason"), [(o, "") for o in OUTCOMES if o != "cannot_check"]
                         + [("cannot_check", r) for r in ("iam_failed", "no_user", "ticket_unread", "no_monitor", "roles_failed")])
def test_exactly_one_handoff_per_path_at_most(outcome, reason):
    rec = _derive("s05d_ticket_text", _text_row(outcome, reason))
    state = {"s05d_ticket_text": {"rows_derived": [rec]}}
    to_w102 = eval_guard_tristate(_steps(WF)["s06_handoff"]["guard"], state) is True
    assert to_w102 is (outcome in TO_W102)
    if outcome in ("cannot_check", "not_granted", "unresolved"):  # no hand-off: the run is degraded with a clear reason
        assert rec["attention"] == 1 and rec["stop_reason"] and "[~" not in rec["stop_reason"]
    else:
        assert rec["attention"] == 0


def test_remind_hands_off_only_to_w1_04_and_the_fourth_turn_stops_degraded_without_a_note():
    hos = _handoffs(REMIND)
    assert [s["id"] for s in hos] == [f"s05_{i}_remind" for i in range(1, 6)]  # at most 5 tickets per run
    for i, step in enumerate(hos):
        p = step["params"]
        assert p["allowed_targets"] == ["wf_ams_w1_04"] and p["handoff_inputs"]["keep_status"] is True
        assert step["guard"] == f"s04_facts.rows_derived.0.todo.{i}.key"
        assert p["item_key"].endswith(f"todo.{i}.purpose}}")
    exprs = " ".join(d["expr"] for d in _steps(REMIND)["s04_facts"]["params"]["derivations"])
    assert "monitor-note" not in exprs and "p['rem_n'] < 3" in exprs
    stop = _steps(REMIND)["s04b_stop_check"]
    assert stop["guard"] == "s04_facts.rows_derived.0.stopped_count == 0"
    assert stop["degrade_when_skipped"]["reason"] == "Đã nhắc 3 lần, requester chưa phản hồi"


def _s01f_row(roles, ticket_text, role_names=("Mock Viewer", "Mock Editor")):
    return {"count": 1, "failed": 0, "status": "succeeded", "tool_error": "",
            "users": [{"employeeCode": "90001", "roles": list(roles)}], "code": "90001", "codes": ["90001"], "ticket_unread": 0,
            "has_monitor": 1, "app_ok": 1, "apps_read_ok": 1, "app_name": "Mock Billing",
            "iam_roles": [{"name": n} for n in role_names], "rcount": 1, "rfailed": 0, "rstatus": "succeeded", "rtool_error": "",
            "req_text": ticket_text, "conclusion_exists": 0}


@pytest.mark.parametrize(("roles", "text", "state"), [
    (["Mock Editor"], "phan quyen mock billing, can role mock editor", "has_role"),      # named + held
    (["mock  editor"], "can role mock editor", "has_role"),                              # case / space insensitive
    (["Mock Editor"], "phan quyen mock billing cho user nay", "no_role"),                # holds a role, ticket names none
    (["Mock Viewer"], "can role mock editor", "no_role"),                                # holds another role only
    ([], "can role mock editor", "no_role"),                                             # no role at all
])
def test_has_role_only_when_the_ticket_names_the_role_and_the_user_holds_it(roles, text, state):
    assert _derive("s01f_iam_state", _s01f_row(roles, text))["iam_state"] == state


def test_the_roles_read_failing_is_cannot_check_only_when_the_user_has_roles():
    bad = {**_s01f_row(["Mock Editor"], "can role mock editor"), "rcount": 0, "rfailed": 1, "rstatus": "failed"}
    assert _derive("s01f_iam_state", bad)["reason"] == "roles_failed"
    none = {**_s01f_row([], "can role mock editor"), "rcount": 0, "rfailed": 1, "rstatus": "failed"}
    assert _derive("s01f_iam_state", none)["iam_state"] == "no_role"


# ── triggers, tables, cards ─────────────────────────────────────────────────────────────────────────


def test_both_trigger_jqls_filter_on_their_label():
    ticket = [t for t in _wf(WF)["triggers"] if t["kind"] == "ticket"]
    assert len(ticket) == 1
    assert f'labels = "{LBL_PROJECT}"' in ticket[0]["query"] and 'status = "1. Confirm"' in ticket[0]["query"]
    assert [t["kind"] for t in _wf(REMIND)["triggers"]] == ["chat", "schedule"]
    jql = _steps(REMIND)["s01_jira_search"]["params"]["jql"]
    assert f'labels = "{LBL_CONFIRM}"' in jql and 'status = "0. OPEN"' in jql


def test_owner_table_is_in_the_w6_pack_not_in_w1():
    table = next(t for t in _pack()["tables"] if t["name"] == "ams_system_owners")
    assert table["version"] == "1.0.0" and table["rows"]
    assert {c["name"] for c in table["columns"]} == {"chain", "project", "system", "match", "owner", "pic", "doc_link", "active"}
    assert "ams_system_owners" not in {t["name"] for t in _load(PACKS / W1_FILE)["tables"]}
    for row in table["rows"]:
        assert re.fullmatch(r"[A-Za-z0-9._-]{2,64}", row["pic"]), row


def test_exactly_two_confirm_cards_and_their_fields():
    steps = _steps(WF)
    cards = {sid for sid, st in steps.items() if st["type"] == "approval" and sid.startswith("s02")}
    assert cards == {"s02c_confirm_approval", "s02b_received_approval"}  # a rejection of s02b opens no second card
    ask = steps["s02c_confirm_approval"]
    assert ask["approver_role"] == "ams.approver" and ask["guard"] == "s02a_confirm_facts.rows_derived.0.need_ask == 1"
    fields = {f["name"]: f for f in ask["editable_inputs"]}
    assert set(fields) == {"confirmers"} and fields["confirmers"]["required"] is True and fields["confirmers"]["prefill"] is True
    assert fields["confirmers"]["suggested"] == "${s02a_confirm_facts.rows_derived.0.pic_suggest}"
    assert "s02d_ask_approval_r" not in steps
    recv = steps["s02b_received_approval"]
    assert recv["guard"] == "s02a_confirm_facts.rows_derived.0.need_received == 1"
    assert not recv.get("editable_inputs")  # no field: only the name + quote (or the image)
    assert "recv_title" in recv["payload"]["title"] and "recv_summary" in recv["payload"]["summary"]
    assert set(recv["on_reject_steps"]) == {"s05ar_outcome", "s05dr_ticket_text", "s06r_handoff"}
    assert not any(steps[s]["type"] == "approval" for s in recv["on_reject_steps"])
    assert "confirm_state" not in json.dumps(_wf(WF)["definition"])


def test_grant_card_6_1_requires_the_granted_role():
    card = _steps(WF)["s04_grant_approval"]
    assert card["type"] == "approval" and card["approver_role"] == "ams.approver"
    fields = {f["name"]: f for f in card["editable_inputs"]}
    assert set(fields) == {"granted_roles"} and fields["granted_roles"]["required"] is True
    assert fields["granted_roles"]["multiple"] is True

# ── #2926: câu comment Jira theo «Kịch bản comment» của sheet AMS v02 ─────────────────────────────────
EVID = " (Ảnh kết quả đính kèm ticket.)"


def _say(outcome: str, **over) -> dict:
    return _derive("s05d_ticket_text", {**_text_row(outcome), "evidence_ref": "ref-1", **over})


def test_ask_requester_comment_follows_the_sheet_with_and_without_a_pic():
    rec = _say("ask_requester")
    assert rec["reply_text"] == ("Nhờ [~nv.mau09] cung cấp thêm confirm của trưởng bộ phận hoặc owner hệ thống (HuyTN20) cho yêu cầu "
                                 "phân quyền này trước khi AMS thực hiện trên hệ thống ạ.\ncc [~monitor.mau09]")
    rec = _say("ask_requester", confirm_names="")  # không có PIC: bỏ «(X)»
    assert "owner hệ thống cho yêu cầu" in rec["reply_text"] and "()" not in rec["reply_text"]
    rec = _say("ask_requester", reporter_name="", monitor_name="")  # không có mention: «anh/chị», không dòng cc
    assert rec["reply_text"].startswith("Nhờ anh/chị cung cấp thêm confirm") and "cc" not in rec["reply_text"]


def test_project_note_asks_the_project_without_tagging_the_assignee():
    note = _say("to_project", confirm_names="HuyTN20", doc_link="https://x.example/doc", title_text="chức danh 01096")["ticket_note"]
    assert note.splitlines()[0] == "Nhờ team dự án hỗ trợ cập nhật tài liệu phân quyền cho yêu cầu này giúp AMS ạ."
    assert note.splitlines()[1:] == ["Người dùng: mã Inside 90001, chức danh 01096.", "Hệ thống: Mock Billing.",
                                     "Người confirm: HuyTN20.", "Tài liệu phân quyền: https://x.example/doc"]
    assert "@" not in note and "[~" not in note


def test_conclusion_comments_follow_the_sheet_and_has_role_no_longer_claims_a_grant():
    granted = _say("granted", roles_now=[], declared="Mock Editor")["reply_text"]
    assert granted == ("Yêu cầu phân quyền đã được hỗ trợ hoàn tất: người dùng mã Inside 90001 đã có role Mock Editor trên Mock Billing. "
                       "Nhờ [~nv.mau09] kiểm tra lại giúp em nhé." + EVID)
    has_role = _say("has_role")["reply_text"]
    assert has_role == ("Kiểm tra trên IAM thấy người dùng mã Inside 90001 đã có sẵn role Mock Editor trên Mock Billing nên không cần cấp thêm. "
                        "Nhờ [~nv.mau09] kiểm tra lại giúp em nhé." + EVID)
    assert "Em đã hỗ trợ" not in has_role  # câu cũ sai sự thật khi chưa cấp gì
    assert _say("has_role", evidence_ref="")["reply_text"].endswith("giúp em nhé.")  # không có ảnh: bỏ câu ảnh


def test_not_found_comment_is_only_for_an_answer_from_iam_and_goes_to_the_requester():
    rec = _derive("s05d_ticket_text", _text_row("not_found", "no_user"))
    assert rec["reply_text"] == ("Nhờ [~nv.mau09] check lại thông tin mã Inside 90001 đang không khớp với thông tin AMS kiểm tra được trên IAM. "
                                 "Nếu vẫn cần phân quyền, anh/chị vui lòng cập nhật lại mô tả / ảnh đính kèm cho chính xác ạ.")
    assert (rec["reply_only"], rec["pl_classify_only"], rec["reply_to_testing"], rec["labels"], rec["to_w102"], rec["attention"]) == (
        True, True, False, [], 1, 0)
    # lỗi IAM / thiếu quyền vẫn là dừng có lý do cho Monitor, không comment đổ lỗi cho requester
    for reason in ("iam_failed", "apps_failed", "roles_failed", "no_app"):
        rec = _derive("s05d_ticket_text", _text_row("cannot_check", reason))
        assert rec["to_w102"] == 0 and rec["attention"] == 1 and rec["reply_text"] == ""
    s05a = {d["as"]: d["expr"] for d in _steps(WF)["s05a_outcome"]["params"]["derivations"]}["outcome"]
    assert "'not_found' if col['reason'] == 'no_user' and col['conclusion_exists'] == 0" in s05a
