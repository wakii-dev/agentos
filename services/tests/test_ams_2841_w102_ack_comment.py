"""#2841 (AMS anh Khải, TADS-68458): W1-02 «gắn Monitor» (lượt fields_only) ghi câu ghi nhận theo use case.

After AMS APPROVES the card of a fields_only run, W1-02 posts the ``ack_comment`` of the use case row of
``ams_use_case_fields`` and moves the ticket to «1. Confirm» (destination status, never backwards, only
from Open / Re-Open). Only TADS · SR-05.1 declares it («Em nhận tin hỗ trợ tạo shop.»); every other
row has ``""`` and its run is the run of before: every new step is skipped by its guard.
Offline (no DB): the shipped pack's own expressions through ``derive_column``; the end-to-end lane
(card approved / rejected, duplicate, not Open, empty) is the W1-02 golden ``ack_*_2841`` cases.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pandas as pd
import pytest

from services.tests._pack_step_params import effective_steps

ROOT = Path(__file__).resolve().parents[2]
PACKS = ROOT / "services/runtime/workforce_seed/packs"
PACK = PACKS / "ams-w1-ticket-coordination.json"
LIB = PACKS / "library-ams-intake.json"
GOLDEN = ROOT / "services/tests/fixtures/workflow_golden/wf_ams_w1_02.jsonl"
ACK = "Em nhận tin hỗ trợ tạo shop."
NEW = ("s06qa_ack_text", "s06qb_jira_add_comment", "s06qd_confirm_target", "s06qe_jira_transition")
#: #2870: the lane reads the transitions through the step of before (its usage is already bound to a
#: Jira connection); a new read of server ``jira`` would be a new owner-credential usage, and the
#: publish hook ``mcp_credential`` refuses the version until someone binds it (1.63.0 on dev EKS).
READ = "s07a_jira_get_transitions"
#: The guard of s07a / s07b in 1.62.2 (the project-team transition lane).
BEFORE_S07A = (
    "s02h_ticket_state.rows_derived.0.status_open and not s00_run_inputs.rows_derived.0.monitor_only_run"
    " and s00_run_inputs.rows_derived.0.confirmed_run and not s00_run_inputs.rows_derived.0.transition_only_run"
    " and not s02h_ticket_state.rows_derived.0.conclusion_lane and not s00_run_inputs.rows_derived.0."
    "assign_only_run and not s00_run_inputs.rows_derived.0.chat_decided_run and not (s00_run_inputs."
    "rows_derived.0.fields_only_run and not s00_run_inputs.rows_derived.0.team_handover)")
WRITES = ("s06qb_jira_add_comment", "s06qe_jira_transition")
#: #3026: the part of the s06qe guard that is not shared with s07c; s07c runs when it is false.
CONFIRMS = ("s06qa_ack_text.rows_derived.0.confirm_go and "
            "s06qd_confirm_target.rows_derived.0.go")


def _pack() -> dict:
    return json.loads(PACK.read_text(encoding="utf-8"))


def _wf(wf_id: str) -> dict:
    return next(w for w in _pack()["workflows"] if w["id"] == wf_id)


def _steps(wf_id: str) -> dict[str, dict]:
    return {s["id"]: s for s in _wf(wf_id)["definition"]["steps"]}


def _table(name: str) -> dict:
    return next(t for t in _pack()["tables"] if t["name"] == name)


def _derive(step_id: str, row: dict, wf_id: str = "wf_ams_w1_02") -> dict:
    from services.runtime.operations import derive_column
    from services.runtime.operations.base import OpContext
    from services.runtime.specs.expr_engine import ExprEngine

    step = _steps(wf_id)[step_id]
    return asyncio.run(derive_column.execute(step["params"], pd.DataFrame([row]),
                                             OpContext(expr=ExprEngine()))).iloc[0].to_dict()


# ── the table ─────────────────────────────────────────────────────────────────────────

def test_the_table_has_the_ack_column_and_only_tads_sr_05_1_fills_it():
    t = _table("ams_use_case_fields")
    assert t["version"] == "1.57.0" and "ack_comment" in t["description"]
    assert {"name": "ack_comment", "type": "string"} in t["columns"]
    filled = {(r["project"], r["use_case"]): r["ack_comment"] for r in t["rows"] if r["ack_comment"]}
    assert filled == {("TADS", "SR-05.1"): ACK}
    assert all(isinstance(r["ack_comment"], str) for r in t["rows"])
    rows = {(r["project"], r["use_case"]): r for r in t["rows"]}
    assert rows[("VADS", "SR-05.1")]["ack_comment"] == ""        # VADS · SR-05.1 is unchanged
    assert len(t["rows"]) == 48                                    # + VADS · SR-16.1 (#3012); + SR-02.3-VAC (#2088); 46 on ci (#2681)


def test_every_other_column_of_every_row_is_the_one_of_before():
    cols = [c["name"] for c in _table("ams_use_case_fields")["columns"]]
    assert cols == ["project", "use_case", "pl", "epic", "assignee", "monitor_only",
                    "monitor_ams_required", "ack_comment", "required_in_use_case",
                    "labels", "final_assign_manual"]  # #2798; #3047
    for r in _table("ams_use_case_fields")["rows"]:
        assert list(r) == cols


# ── the library skill + W1-01 ─────────────────────────────────────────────────────────

def _skill(version: str) -> dict:
    return next(e for e in json.loads(LIB.read_text("utf-8"))["skills"]
                if e["skill_id"] == "ams_ticket_fields_plan" and e["version"] == version)


def _derivations(version: str) -> list[dict]:
    return _skill(version)["spec"]["operations"][0]["params"]["derivations"]


def test_fields_plan_1_4_0_is_1_3_0_plus_the_ack_comment_column():
    new = _derivations("1.4.0")
    assert [d for d in new if d["as"] != "ack_comment"] == _derivations("1.3.0")
    ack = [d for d in new if d["as"] == "ack_comment"]
    assert len(ack) == 1 and "map_value('ack_comment', col['cfg'], '')" in ack[0]["expr"]
    assert json.loads(LIB.read_text("utf-8"))["pack_version"] == "1.14.0"


def _plan(project: str, use_case: str, route: str = "wf_x") -> dict:
    """W1-01 ``s07d_fields`` (the skill it binds) on one ticket, ``${table.*}`` bound to the shipped rows."""
    from services.runtime.specs.expr_engine import evaluate

    step = next(s for s in effective_steps(_wf("wf_ams_w1_01")["definition"]["steps"])
                if s["id"] == "s07d_fields")
    tables = {k: _table(v[len("${table."):-1])["rows"] for k, v in step["inputs"]["rows"][0].items()
              if isinstance(v, str) and v.startswith("${table.")}
    col = {"key": f"{project}-1", "project_key": project, "use_case": use_case, "route": route,
           "ticket_monitor": "39668", "ticket_pl": "", "ticket_assignee": "", "status": "0. OPEN", **tables}
    for d in step["params"]["derivations"]:
        col[d["as"]] = evaluate(d["expr"], {"col": col})
    return col


def test_w1_01_s07d_reads_the_ack_comment_of_the_use_case_row():
    assert _steps("wf_ams_w1_01")["s07d_fields"]["skill_ref"] == {
        "skill_id": "ams_ticket_fields_plan", "version": "1.4.0"}
    assert _plan("TADS", "SR-05.1")["ack_comment"] == ACK


@pytest.mark.parametrize(("project", "use_case", "route"), [
    ("VADS", "SR-05.1", "wf_ams_sr_05_1"),       # the same use case in another project
    ("TADS", "SR-10.1", "wf_ams_sr_10_1"),       # another TADS use case
    ("TADS", "SR-17.1", "wf_ams_sr_17_1"),
    ("TADS", "", ""),                              # ticket without a route
    ("QADS", "SR-05.1", "wf_ams_sr_05_1"),       # project with no row
])
def test_every_other_use_case_gets_an_empty_ack_comment(project, use_case, route):
    assert _plan(project, use_case, route)["ack_comment"] == ""


def test_no_row_other_than_tads_sr_05_1_yields_an_ack_comment():
    got = {(r["project"], r["use_case"]) for r in _table("ams_use_case_fields")["rows"]
           if _plan(r["project"], r["use_case"])["ack_comment"]}
    assert got == {("TADS", "SR-05.1")}


def test_only_the_fields_handoff_carries_the_ack_comment_to_w1_02():
    steps = _steps("wf_ams_w1_01")
    assert steps["s07e_fields_handoff"]["params"]["handoff_inputs"]["ack_comment"] == (
        "${s07d_fields.rows_derived.0.ack_comment || ''}")
    assert [sid for sid, s in steps.items() if "ack_comment" in json.dumps(s, ensure_ascii=False)] == [
        "s07e_fields_handoff"]
    # not part of the single-card identity: the card is the same card whatever the text
    assert "ack_comment" not in steps["s07e_fields_handoff"]["params"]["business_keys"]
    declared = {i["name"] for i in _wf("wf_ams_w1_02")["definition"]["inputs"]}
    assert set(steps["s07e_fields_handoff"]["params"]["handoff_inputs"]) <= declared


def test_the_versions():
    assert (_wf("wf_ams_w1_01")["version"], _wf("wf_ams_w1_02")["version"]) == ("1.127.0", "1.68.0")
    overlay = json.loads((PACKS / "authoring/ams-w1-ticket-coordination.json").read_text("utf-8"))
    assert overlay["workflows"]["wf_ams_w1_02"]["version"] == "1.68.0"
    for doc in (_pack(), overlay):
        assert any(c.startswith("#2841 (2026-12-08, AMS anh Khải, TADS-68458):") for c in doc["_comment"])
        assert any(c.startswith("#2870 (2026-12-08): W1-02 1.63.1") for c in doc["_comment"])
        assert any(c.startswith("#3026 (2026-12-10): W1-02 1.66.1") for c in doc["_comment"])
        assert any(c.startswith("#3068 (2026-12-11, TADS-68634, chị Ngân): W1-02 1.68.0") for c in doc["_comment"])


# ── W1-02 structure ───────────────────────────────────────────────────────────────────

def test_the_input_is_a_handoff_only_optional_string():
    inp = next(i for i in _wf("wf_ams_w1_02")["definition"]["inputs"] if i["name"] == "ack_comment")
    assert (inp["type"], inp["required"], inp["handoff_only"]) == ("string", False, True)
    assert inp["label"] and "default" not in inp


def test_the_steps_follow_the_approval_card_in_the_fields_only_lane():
    steps = _steps("wf_ams_w1_02")
    assert steps["s06qa_ack_text"]["depends_on"] == [
        "s06c_jira_update_issue", "s05_approval", "s02a_jira_get_issue", "s02h_ticket_state"]
    assert steps["s06qb_jira_add_comment"]["depends_on"] == ["s06qa_ack_text"]
    assert steps[READ]["depends_on"] == ["s06c_jira_update_issue", "s06qb_jira_add_comment"]
    assert steps["s06qd_confirm_target"]["depends_on"] == [READ]
    assert steps["s06qd_confirm_target"]["inputs"]["rows"][0]["items"] == "${s07a_jira_get_transitions.items}"
    assert set(steps["s06qe_jira_transition"]["depends_on"]) == {"s06qd_confirm_target", "s06qb_jira_add_comment"}
    assert steps["s06qb_jira_add_comment"]["skill_ref"]["skill_id"] == "mcp_jira_write_jira_add_comment"
    assert steps["s06qe_jira_transition"]["skill_ref"]["skill_id"] == "mcp_jira_write_jira_transition"
    assert steps[READ]["skill_ref"]["skill_id"] == "mcp_jira_jira_get_transitions"


def test_the_lane_adds_no_owner_credential_usage():
    """#2870: every step of the lane calls ``jira-write`` (the Monitor's PAT, ``item_actor_pat``), none
    calls a server that falls back to the owner's credential — so the publish hook needs no new binding."""
    wf = _wf("wf_ams_w1_02")["definition"]
    assert wf["mcp_server_strategies"]["jira-write"] == "item_actor_pat"
    mcp = {sid: s["skill_ref"]["skill_id"] for sid, s in _steps("wf_ams_w1_02").items()
           if sid.startswith("s06q") and s["skill_ref"]["skill_id"].startswith("mcp_")}
    assert set(mcp) == set(WRITES)
    assert all(k.startswith("mcp_jira_write_") for k in mcp.values()), mcp


@pytest.mark.parametrize("sid", WRITES)
def test_every_new_write_follows_the_approval_and_runs_as_the_monitor(sid):
    from services.runtime.step_for_each import config_problems
    from services.runtime.tools.mcp_policy import _ancestors

    steps = _steps("wf_ams_w1_02")
    step = steps[sid]
    assert "s05_approval" in _ancestors(list(steps.values()), sid)
    assert step["for_each"] == steps["s06b_jira_add_comment"]["for_each"]    # same actor pattern
    assert config_problems(step) == []
    assert step["params"]["issue_key"] == "${item.key}"


def test_the_first_step_runs_only_in_the_approved_fields_only_lane_with_a_text():
    guard = _steps("wf_ams_w1_02")["s06qa_ack_text"]["guard"]
    # #3047: fires on the use-case ack_comment, OR the missing-info ask — the latter via the SHORT boolean
    # s00_run_inputs.ask_note_present (ticket_note present AND not team_handover), never the raw ticket_note:
    # inlining a 4000+ char note into the guard string overflows the guard length cap and fails it closed.
    assert guard.startswith("(ack_comment or s00_run_inputs.rows_derived.0.ask_note_present)"
                            " and s00_run_inputs.rows_derived.0.fields_only_run")
    for must in ("not s00_run_inputs.rows_derived.0.transition_only_run",
                 "not s02h_ticket_state.rows_derived.0.conclusion_lane",
                 "not s00_run_inputs.rows_derived.0.assign_only_run",
                 "not s00_run_inputs.rows_derived.0.chat_decided_run",
                 "s05_approval.status == 'approved'"):
        assert must in guard


#: The condition of s05_approval: a write repeats it so the loader gate (ERR_MCP_APPROVAL_REQUIRED) sees
#: that the approval always runs before the write (a false approval guard would auto-approve the barrier).
APPROVAL = ("(not s00_run_inputs.rows_derived.0.transition_only_run and not s02h_ticket_state.rows_derived.0."
            "conclusion_lane and not s00_run_inputs.rows_derived.0.assign_only_run and not s00_run_inputs."
            "rows_derived.0.chat_decided_run) and ")


def test_the_write_guards_and_the_transition_chain():
    steps = _steps("wf_ams_w1_02")
    assert steps["s05_approval"]["guard"] == APPROVAL[1:-len(") and ")]
    assert steps["s06qb_jira_add_comment"]["guard"] == APPROVAL + "s06qa_ack_text.rows_derived.0.go"
    assert steps["s06qb_jira_add_comment"]["params"]["comment_body"] == (
        "${s06qa_ack_text.rows_derived.0.body}")
    lane = APPROVAL + "s06qa_ack_text.rows_derived.0.confirm_go"
    assert steps[READ]["guard"] == f"({BEFORE_S07A}) or ({lane})"
    # its entry_by_name follows it on every run it runs (pack_lint follow_up); a pure computation
    assert steps["s07b_transition"]["guard"] == steps[READ]["guard"]
    assert steps["s06qd_confirm_target"]["guard"] == APPROVAL + "s06qa_ack_text.rows_derived.0.confirm_go"
    assert steps["s06qe_jira_transition"]["guard"] == APPROVAL + (
        "s06qa_ack_text.rows_derived.0.confirm_go and s06qd_confirm_target.rows_derived.0.go")
    assert steps["s06qe_jira_transition"]["params"]["transition_id"] == (
        "${s06qd_confirm_target.rows_derived.0.transition_id}")


def test_no_new_degraded_reason_for_a_use_case_without_ack_comment():
    for sid in NEW:
        assert "degrade_when_skipped" not in _steps("wf_ams_w1_02")[sid], sid


def test_no_step_of_before_refers_to_the_new_steps():
    for wf_id in ("wf_ams_w1_01", "wf_ams_w1_02", "wf_ams_w1_03", "wf_ams_w1_04"):
        for sid, step in _steps(wf_id).items():
            # #3026: s07c reads s06qd / s06qa so that one run has exactly one transition to 1. Confirm
            if wf_id == "wf_ams_w1_02" and (
                    sid in NEW or sid in (READ, "s07b_transition", "s07c_jira_transition")):
                continue
            assert "s06q" not in json.dumps(step, ensure_ascii=False), (wf_id, sid)


def test_the_steps_after_the_shared_read_keep_their_guard():
    """#2870: only the read and its entry_by_name are widened. #3026: the project-team transition that
    writes keeps the guard of before and yields to s06qe, so one run moves the ticket once."""
    s07c = _steps("wf_ams_w1_02")["s07c_jira_transition"]
    old = ("and not (s00_run_inputs.rows_derived.0.fields_only_run and not "
           "s00_run_inputs.rows_derived.0.team_handover)")
    assert s07c["guard"].endswith(old + f" and not ({CONFIRMS})")
    assert s07c["depends_on"] == ["s07b_transition", "s06qd_confirm_target"]
    assert s07c["degrade_when_skipped"]["unless"].endswith(f" or ({CONFIRMS})")


def test_one_run_has_one_transition_to_confirm():
    """#3026: s06qe and s07c exclude each other; the part of the s06qe guard that s07c lacks is
    CONFIRMS, and s07c runs only when it is false."""
    steps = _steps("wf_ams_w1_02")
    assert steps["s06qe_jira_transition"]["guard"].endswith(" and " + CONFIRMS)
    assert f"and not ({CONFIRMS})" in steps["s07c_jira_transition"]["guard"]


def test_the_status_is_chosen_by_destination_like_w1_04():
    mine = _steps("wf_ams_w1_02")["s06qd_confirm_target"]
    w4 = _steps("wf_ams_w1_04")["s05t_target"]
    assert mine["params"]["derivations"] == w4["params"]["derivations"]
    assert mine["inputs"]["rows"][0]["target"] == "1. Confirm"
    assert mine["inputs"]["rows"][0]["start_status"] == "${s02a_jira_get_issue.status}"


# ── s06qa_ack_text: the derivations ───────────────────────────────────────────────────

def _text(ack=ACK, *, note="", team_handover=False, status="approved", fields_only=True,
          comments=None, status_open=True) -> dict:
    return _derive("s06qa_ack_text", {
        "ack_comment": ack, "ticket_note": note, "team_handover": team_handover,
        "fields_only_run": fields_only, "approval_status": status,
        "existing_comments": comments, "status_open": status_open})


def test_approved_fields_only_run_on_an_open_ticket_comments_then_confirms():
    out = _text()
    assert out["body"] == ACK and out["go"] is True and out["confirm_go"] is True


def test_the_text_is_trimmed():
    assert _text("  \n Em nhận tin hỗ trợ tạo shop.  \n")["body"] == ACK


@pytest.mark.parametrize("status", ["rejected", "", "pending", "expired"])
def test_a_card_that_is_not_approved_writes_nothing(status):
    out = _text(status=status)
    assert out["go"] is False and out["confirm_go"] is False


@pytest.mark.parametrize("ack", ["", "   ", "\n", None])
def test_an_empty_ack_comment_writes_nothing(ack):
    out = _text(ack)
    assert out["body"] == "" and out["go"] is False and out["confirm_go"] is False


def test_a_run_that_is_not_fields_only_writes_nothing():
    assert _text(fields_only=False)["go"] is False


@pytest.mark.parametrize("body", [
    ACK, "em nhận tin hỗ trợ tạo shop.", "Em  nhận tin\nhỗ trợ tạo SHOP.", "EM NHẬN TIN HỖ TRỢ TẠO SHOP."])
def test_a_comment_already_on_the_ticket_is_not_posted_twice(body):
    out = _text(comments=[{"author": "nv.ams", "body": body}])
    assert out["dup_comment"] is True and out["go"] is False and out["confirm_go"] is False


def test_another_comment_is_not_a_duplicate():
    out = _text(comments=[{"author": "a", "body": "Em đã hỗ trợ tạo shop 58900."}, {"author": "b"}, None])
    assert out["dup_comment"] is False and out["go"] is True


def test_a_ticket_that_is_not_open_gets_the_comment_but_keeps_its_status():
    out = _text(status_open=False)
    assert out["go"] is True and out["confirm_go"] is False


# ── #3068 (TADS-68634, chị Ngân): the missing-info ask (ticket_note) is the comment ────────

ASK = "Nhờ anh/chị bổ sung ảnh chụp màn hình trạng thái đơn trên RSA và ảnh cổng vận chuyển giúp em nhé."


def test_a_fields_only_run_with_a_missing_info_ask_comments_that_ask():
    """The monitor-assign handoff (fields_only) carries the ask_text as ticket_note; after the card is
    approved W1-02 posts it — the gap chị Ngân reported (phiếu duyệt xong nhưng không cmt yêu cầu ảnh)."""
    out = _text(ack="", note=ASK)
    assert out["body"] == ASK and out["go"] is True and out["confirm_go"] is True


def test_the_ask_wins_over_the_use_case_ack_comment():
    out = _text(ack=ACK, note=ASK)
    assert out["body"] == ASK and out["go"] is True


def test_the_ask_is_trimmed_like_the_ack_comment():
    assert _text(ack="", note=f"  \n {ASK}  \n")["body"] == ASK


def test_an_empty_ask_falls_back_to_the_ack_comment():
    assert _text(ack=ACK, note="   ")["body"] == ACK and _text(ack=ACK, note="")["body"] == ACK


def test_both_empty_writes_nothing():
    out = _text(ack="", note="")
    assert out["body"] == "" and out["go"] is False and out["confirm_go"] is False


def test_a_rejected_card_writes_no_ask_either():
    assert _text(ack="", note=ASK, status="rejected")["go"] is False


def test_the_ask_on_a_non_open_ticket_comments_but_keeps_status():
    out = _text(ack="", note=ASK, status_open=False)
    assert out["go"] is True and out["confirm_go"] is False


def test_the_same_ask_already_on_the_ticket_is_not_posted_twice():
    out = _text(ack="", note=ASK, comments=[{"author": "nv.ams", "body": ASK}])
    assert out["dup_comment"] is True and out["go"] is False


def test_a_team_handover_note_is_not_posted_by_this_lane():
    """ticket_note on a team_handover run is the W2 result-note appended to the team comment (s06b),
    NOT a monitor-assign ask — this lane must stay out of it (else it double-posts and breaks the
    project-team transition, s1_w1_pack::test_a_long_ticket_note_is_capped_and_says_so)."""
    out = _text(ack="", note="Kết quả kiểm tra đơn mẫu: đã thu đủ.", team_handover=True)
    assert out["body"] == "" and out["go"] is False and out["confirm_go"] is False


def test_a_team_handover_still_posts_the_use_case_ack_comment():
    out = _text(ack=ACK, note="Kết quả kiểm tra (W2).", team_handover=True)
    assert out["body"] == ACK and out["go"] is True


def _run_input(expr_as: str, **col):
    from services.runtime.specs.expr_engine import evaluate

    step = _steps("wf_ams_w1_02")["s00_run_inputs"]
    expr = next(d["expr"] for d in step["params"]["derivations"] if d["as"] == expr_as)
    return evaluate(expr, {"col": col})


def test_ask_note_present_is_the_short_boolean_the_guard_uses():
    """The guard reads this (not the raw note) so a long ticket_note never overflows the guard length."""
    assert _run_input("ask_note_present", ticket_note="Nhờ bổ sung ảnh", team_handover=False) is True
    assert _run_input("ask_note_present", ticket_note="Kết quả kiểm tra (W2)", team_handover=True) is False
    assert _run_input("ask_note_present", ticket_note="", team_handover=False) is False


# ── s06qd_confirm_target: by destination status ───────────────────────────────────────

def _target(items: list[dict], status: str = "0. OPEN") -> dict:
    return _derive("s06qd_confirm_target", {"items": items, "target": "1. Confirm", "start_status": status})


def test_the_confirm_step_is_found_by_its_destination():
    out = _target([{"id": "161", "name": "1. Confirm", "to": "1. Confirm"},
                   {"id": "171", "name": "In Progress", "to": "2. In Progress"}])
    assert out["transition_id"] == "161" and out["go"] is True


def test_a_name_that_says_confirm_but_goes_elsewhere_is_not_picked():
    out = _target([{"id": "81", "name": "1. Confirm", "to": "2. In Progress"}])
    assert out["transition_id"] == "" and out["go"] is False


def test_two_steps_to_confirm_pick_none():
    out = _target([{"id": "161", "name": "a", "to": "1. Confirm"}, {"id": "162", "name": "b", "to": "1. Confirm"}])
    assert out["transition_id"] == "" and out["ambiguous_ids"] == "161, 162" and out["go"] is False


@pytest.mark.parametrize("status", ["1. Confirm", "2. In Progress", "3. Testing", "9. Closed"])
def test_the_status_never_moves_backwards(status):
    assert _target([{"id": "161", "name": "1. Confirm", "to": "1. Confirm"}], status)["go"] is False


@pytest.mark.parametrize("status", ["0. OPEN", "8. Re-Open", "0. Pending"])
def test_open_and_re_open_move_forward(status):
    assert _target([{"id": "161", "name": "1. Confirm", "to": "1. Confirm"}], status)["go"] is True


# ── the golden of the lane ────────────────────────────────────────────────────────────

def test_the_golden_covers_the_whole_lane():
    cases = {c["id"]: c for c in (json.loads(line) for line in GOLDEN.read_text("utf-8").splitlines()[1:]
                                  if line.strip())}
    want = {"ack_fields_only_comments_and_confirms_2841", "ack_fields_only_reopen_confirms_2841",
            "ack_rejected_card_writes_nothing_2841", "ack_already_on_ticket_no_second_comment_2841",
            "ack_empty_use_case_row_no_comment_no_transition_2841",
            "ack_not_open_comments_but_keeps_status_2841"}
    assert want <= set(cases)
    calls = {k: {n: c["expect"]["decisions"][f"calls.jira-write.{n}"] for n in ("jira_add_comment", "jira_transition")}
             for k, c in cases.items() if k in want}
    assert calls == {
        "ack_fields_only_comments_and_confirms_2841": {"jira_add_comment": 1, "jira_transition": 1},
        "ack_fields_only_reopen_confirms_2841": {"jira_add_comment": 1, "jira_transition": 1},
        "ack_rejected_card_writes_nothing_2841": {"jira_add_comment": 0, "jira_transition": 0},
        "ack_already_on_ticket_no_second_comment_2841": {"jira_add_comment": 0, "jira_transition": 0},
        "ack_empty_use_case_row_no_comment_no_transition_2841": {"jira_add_comment": 0, "jira_transition": 0},
        "ack_not_open_comments_but_keeps_status_2841": {"jira_add_comment": 1, "jira_transition": 0}}
    assert cases["ack_fields_only_comments_and_confirms_2841"]["trigger"]["inputs"]["ack_comment"] == ACK
