"""#2593 — SR-17.1 follows the standard flow UC → W1-02 → W1-04 and calls nothing on ``jira-confluence``.

Same reason as SR-05.1 (#2525): ``jira-confluence`` has no ``credential_system``, so the owner's live
``jira`` connection cannot serve it and the publish gate refuses the pack. The UC writes nothing on Jira
(the template's comment step ``s02a`` is omitted: ``jira-write`` is L3 and the UC has no approval).
The conclusion goes to W1-02 with ``single_card`` + ``business_keys`` and ``reply_only`` (review pass 1,
khuôn INC-02.3 #2575): W1-02 writes no comment of its own, W1-04 writes the ONE ticket comment
(spec ams-sr-17-1-go-live R-1..R-4). Offline: the shipped packs. Red when reverted: each test.
"""
from __future__ import annotations

import itertools
import json

from services.runtime.specs.guard import eval_guard_tristate
from services.runtime.workforce_seed import load_pack
from services.tests.test_dsms_aegis_w6_guards import _workflow

WF = "wf_ams_sr_17_1"
CONCLUSIONS = ("shop_not_found", "region_not_found", "province_unknown",
               "region_contains_province", "region_mismatch")
REPLY_CAUSE = ("'Ticket yêu cầu thay đổi khu vực của shop' + ((' ' + shop_code) if shop_code != '' else '') + "
               "((' sang “' + region_pick + '”') if region_pick != '' else '') + '.'")  # #2812: no «hệ thống chỉ đọc DSMS»  # #2607: shop / region may be missing


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in _workflow(WF)["definition"]["steps"]}


def _w1(wf_id: str) -> dict[str, dict]:
    wf = next(w for w in load_pack("ams-w1-ticket-coordination")["workflows"] if w["id"] == wf_id)
    return {s["id"]: s for s in wf["definition"]["steps"]}


def test_sr_17_1_uses_no_jira_confluence_tool():
    used = {(s.get("skill_ref") or {}).get("skill_id", "") for s in _steps().values()}
    assert not [u for u in used if u.startswith("mcp_jira_confluence_")], used
    assert "jira-confluence" not in json.dumps(_workflow(WF)["definition"])


def test_the_ticket_is_read_once_for_monitor_and_version():
    step = _steps()["s00a_jira_get_issue"]
    assert step["skill_ref"]["skill_id"] == "mcp_jira_requester_read_jira_get_issue"
    assert step["params"] == {"issue_key": "${issue_key}"}


def test_the_uc_writes_nothing_on_jira():
    # jira-write is L3 and SR-17.1 has no approval (read-only UC): the template's comment
    # step (binding SR-17.1#2) is omitted in the overlay, never shipped with guard False
    steps = _steps()
    assert "s02a_jira_add_comment" not in steps
    assert not [s for s in steps.values()
                if "jira_add_comment" in (s.get("skill_ref") or {}).get("skill_id", "")]


def test_the_conclusion_goes_to_w1_02_as_one_card_and_reply_only():
    step = _steps()["s02b_handoff"]
    hand = step["params"]
    assert hand["target_workflow"] == "wf_ams_w1_02" and hand["allowed_targets"] == ["wf_ams_w1_02"]
    assert hand["single_card"] is True
    assert hand["business_keys"] == ["monitor", "reply_cause", "reply_result"]
    assert hand["item_key"] == "${issue_key}:conclusion"
    assert hand["item_version"] == "${s00a_jira_get_issue.updated?}"
    assert hand["handoff_inputs"] == {
        "issue_key": "${issue_key}", "project_key": "${project_key}", "issue_type": "${issue_type}",
        "monitor": "${s00a_jira_get_issue.monitor_name?}",
        "reply_result": "${s01d_region_check.rows_derived.0.reply_result}",
        "reply_cause": "${s01d_region_check.rows_derived.0.reply_cause}",
        "reply_only": True,  # no ticket_note: it repeated reply_result (review pass 1)
        # #2641 1.7.1: a conclusive answer goes to 3. Testing (as SR-04.2 / INC-02.2 / INC-21.1)
        "reply_to_testing": "${s01d_region_check.rows_derived.0.to_testing}",
        # #2812: the whole reply (greeting + plain sentence) goes through W1-04's reply_body
        "reply_text": "${s01d_region_check.rows_derived.0.reply_text}"}
    assert step["skill_ref"]["version"] == "1.6.0"
    assert set(step["depends_on"]) == {"s00a_jira_get_issue", "s01d_region_check"}


def test_the_region_check_keeps_the_five_conclusions_and_a_cause_that_names_no_actor():
    step = _steps()["s01d_region_check"]
    derived = {d["as"]: d["expr"] for d in step["params"]["derivations"]}
    assert "ticket_note" not in derived
    assert derived["reply_result"] == "reply"
    assert derived["reply_cause"] == REPLY_CAUSE  # the sheet says who changes the region nowhere
    for name in CONCLUSIONS + ("no_monitor",):
        assert f"'{name}'" in derived["verdict"], name
    # review pass 2: reply_result reaches the REQUESTER through W1-04 — facts only, no AMS to-do
    assert "AMS" not in derived["reply"], derived["reply"]


def test_dsms_is_read_with_the_ticket_monitors_sso_one_row_lookup():
    """Review pass 2: a scanner run (W1-01 → SR-17.1) has no person behind it, so the ``user``
    token cannot read DSMS; every DSMS read carries the ticket Monitor's SSO (as SR-05.1 R-2)."""
    wf = _workflow(WF)["definition"]
    assert wf["mcp_server_strategies"] == {"dsms-master-data": "item_actor_sso",
                                           "dsms-shop-read": "item_actor_sso"}
    steps = _steps()
    lookup = {d["as"]: d["expr"] for d in steps["s00b_lookup"]["params"]["derivations"]}
    assert steps["s00b_lookup"]["inputs"]["rows"][0]["monitor_email"] == "${s00a_jira_get_issue.monitor_email?}"
    assert "col['has_monitor'] == 1" in lookup["ready"]  # #2607: ready = nothing missing AND a Monitor
    assert lookup["shop_lookup"].endswith("if col['ready'] == 1 else []")  # no Monitor / missing field ⇒ no read
    for sid in ("s01a_find_dsms_shop", "s01b_get_dsms_shop"):
        fe = steps[sid]["for_each"]
        assert fe["over"] == "${s00b_lookup.rows_derived.0.shop_lookup}", sid
        assert fe["actor_from"] == "${item.monitor_email}" and fe["max_items"] == 1, sid
    # #2641: the master lists (Region + Area) are two items of the same Monitor-SSO, ready-only lookup
    fe = steps["s01c_get_dsms_master_data"]["for_each"]
    assert fe["over"] == "${s00b_lookup.rows_derived.0.master_lookup}"
    assert fe["actor_from"] == "${item.monitor_email}" and fe["max_items"] == 2
    assert lookup["master_lookup"].endswith("if col['ready'] == 1 else []")


def test_with_reply_only_w1_02_writes_no_comment_and_w1_04_gets_the_reply():
    """One ticket comment: every W1-02 comment / summary step is OFF for a reply_only hand-off whose
    reply is ready, whatever the other run flags are; exactly one reply hand-off to W1-04 runs."""
    steps = _w1("wf_ams_w1_02")
    comments = [sid for sid, s in steps.items()
                if "jira_add_comment" in (s.get("skill_ref") or {}).get("skill_id", "")]
    narratives = ["s04_narrative", "s04k_conclusion_narrative"]
    assert len(comments) >= 3 and all(sid in steps for sid in narratives)
    flags = ["fields_only_run", "transition_only_run", "assign_only_run", "chat_decided_run",
             "no_conclusion_run"]
    for values in itertools.product([False, True], repeat=len(flags) + 3):
        run = dict(zip(flags, values), reply_ready=True)
        lane, has_note, skip = values[len(flags):]
        vars_ = {"reply_only": True, "skip_narrative": skip,
                 "s00_run_inputs": {"rows_derived": [run]},
                 "s02h_ticket_state": {"rows_derived": [{"conclusion_lane": lane}]},
                 "s02e_transform": {"rows_derived": [{"has_note": has_note}]}}
        for sid in comments + narratives:
            assert eval_guard_tristate(steps[sid]["guard"], vars_) is False, (sid, vars_)
        replies = [sid for sid in ("s08_reply_handoff", "s08k_reply_handoff")
                   if eval_guard_tristate(steps[sid]["guard"], vars_) is True]
        assert len(replies) == 1, (replies, vars_)
        assert steps[replies[0]]["params"]["target_workflow"] == "wf_ams_w1_04"


def test_the_use_case_stays_read_only():
    used = {(s.get("skill_ref") or {}).get("skill_id", "") for s in _steps().values()}
    assert not [u for u in used if "dsms_shop_write" in u or "update_dsms" in u or "create_dsms" in u], used
    assert not [s for s in _steps().values() if s.get("type") == "approval"]
