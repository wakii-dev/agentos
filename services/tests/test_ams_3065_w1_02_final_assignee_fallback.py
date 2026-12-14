"""#3065 (FADS-53578) — W1-02 final Assignee on the manual card (s05cm, #3047).

AMS typed ``final_assignee = dieppnn`` and ``final_assignee_inside = 110199``; Jira has no user
``dieppnn`` (its usernames are Inside codes), the field write failed with 400 and the comment —
posted BEFORE it — already tagged ``[~dieppnn]``. Now: the account is looked up on Jira
(``s05ca``), else the Inside code (``s05cb``); ``s05cr`` picks the one that exists, puts it in the
fields AND the comment tag; neither ⇒ every write skips and the run says why. Fields are written
before the comment. Offline, the pack's own expressions; red when reverted: each test.
"""
from __future__ import annotations

import pytest

from services.tests.test_ams_3047_w1_02_final_assign import _agree
from services.tests.test_ams_w1_02_conclusion_approval import _derive, _resolve, _steps, _verdicts

MANUAL_WRITES = ("s06kma_jira_add_attachment", "s06kmc_jira_update_issue", "s06kmb_jira_add_comment",
                 "s07kma_jira_get_transitions", "s07kmb_transition", "s07kmc_jira_transition",
                 "s08km_reply_handoff")
PLANNED = {"duedate": "2026-12-24", "labels": ["Oshin"], "assignee": {"name": "dieppnn"},
           "customfield_11114": {"name": "106123"}}
COMMENT = "Dear anh/chị [~dieppnn], nhờ anh chị xử lý tick này giúp em"


def _resolve_row(*, account="dieppnn", inside="110199", account_found=False, inside_found=True):
    """``*_found`` = the lookup answered a user (its ``name``); absent ⇒ ``{}`` ⇒ ''."""
    step = _steps()["s05cr_final_assignee"]
    row = {"account": account, "inside": inside,
           "account_found": account if account_found else "",
           "inside_found": inside if inside_found else "",
           "planned_fields": PLANNED, "planned_comment": COMMENT, "planned_assignee": account}
    return _derive(step, row)


def test_an_unknown_account_falls_back_to_the_inside_code():
    """FADS-53578: ``dieppnn`` is not a Jira user, ``110199`` is."""
    out = _resolve_row(account_found=False, inside_found=True)
    assert (out["assignee_ok"], out["assignee_via"], out["assignee"]) == (True, "inside", "110199")
    assert out["fields"]["assignee"] == {"name": "110199"}
    assert {k: v for k, v in out["fields"].items() if k != "assignee"} == {
        k: v for k, v in PLANNED.items() if k != "assignee"}
    assert out["comment"] == "Dear anh/chị [~110199], nhờ anh chị xử lý tick này giúp em"


def test_a_known_account_is_used_as_typed():
    out = _resolve_row(account="110199", account_found=True, inside_found=True)
    assert (out["assignee_via"], out["assignee"]) == ("account", "110199")


def test_neither_found_writes_nothing_and_says_why():
    out = _resolve_row(account_found=False, inside_found=False)
    assert out["assignee_ok"] is False and out["assignee"] == ""
    assert "dieppnn" in out["problem"] and "110199" in out["problem"]
    vars_ = _agree("FADS", "SR-06.1", final_assignee="dieppnn", final_assignee_inside="110199")
    vars_["s05cr_final_assignee"] = {"rows_derived": [out]}
    assert set(_verdicts(vars_, MANUAL_WRITES).values()) == {False}
    reason = _steps()["s06kmc_jira_update_issue"]["degrade_when_skipped"]["cases"][0]
    assert reason["when"] == "not s05cr_final_assignee.rows_derived.0.assignee_ok"


def test_a_found_assignee_lets_the_writes_through():
    vars_ = _agree("FADS", "SR-06.1", final_assignee="dieppnn", final_assignee_inside="110199")
    vars_["s05cr_final_assignee"] = {"rows_derived": [_resolve_row()]}
    # #3172: the comment moved to W1-04 (s08km) — W1-02 never comments on this lane
    assert _verdicts(vars_, ("s06kmc_jira_update_issue", "s06kmb_jira_add_comment")) == {
        "s06kmc_jira_update_issue": True, "s06kmb_jira_add_comment": False}


def test_the_fields_are_written_before_the_comment():
    steps = _steps()
    assert steps["s06kmc_jira_update_issue"]["depends_on"] == ["s06kma_jira_add_attachment"]
    assert steps["s06kmb_jira_add_comment"]["depends_on"] == ["s06kmc_jira_update_issue"]
    assert steps["s07kma_jira_get_transitions"]["depends_on"] == ["s06kmb_jira_add_comment"]
    assert steps["s06kmc_jira_update_issue"]["params"]["fields"] == (
        "${s05cr_final_assignee.rows_derived.0.fields}")
    assert steps["s06kmb_jira_add_comment"]["params"]["comment_body"] == (
        "${s05cr_final_assignee.rows_derived.0.comment}")


@pytest.mark.parametrize(("sid", "name"), [("s05ca_assignee_account", "${final_assignee}"),
                                           ("s05cb_assignee_inside", "${final_assignee_inside}")])
def test_both_values_are_looked_up_read_only_after_the_card(sid, name):
    step = _steps()[sid]
    assert step["skill_ref"]["skill_id"] == "mcp_jira_jira_get_user_access"
    assert step["params"] == {"username": name}
    assert step["depends_on"] == ["s05cx_jira_get_issue"]  # after the card (s05cx needs it)
    vars_ = _agree("FADS", "SR-06.1", final_assignee="dieppnn", final_assignee_inside="110199")
    assert _verdicts(vars_, (sid,)) == {sid: True}


def test_other_lanes_do_not_look_up():
    vars_ = _agree("FADS", "SR-06.1")  # nothing typed
    vars_["s00_run_inputs"]["rows_derived"][0]["final_assign_manual"] = False
    assert set(_verdicts(vars_, ("s05ca_assignee_account", "s05cb_assignee_inside",
                                 "s05cr_final_assignee")).values()) == {False}


def test_the_resolve_step_reads_the_planned_values():
    row = _steps()["s05cr_final_assignee"]["inputs"]["rows"][0]
    vars_ = {"final_assignee": "dieppnn", "final_assignee_inside": "110199",
             "s05ca_assignee_account": {},  # 404 ⇒ absent (x-agentos-absent-on)
             "s05cb_assignee_inside": {"name": "110199"},
             "s05cz_actor": {"rows_derived": [{"override_fields": None, "override_comment": None}]},
             "s02e_transform": {"rows_derived": [{"fields": PLANNED}]},
             "s04e_comment_text": {"rows_derived": [{"comment_body": COMMENT}]},
             "s02f_assignee_line": {"rows_derived": [{"assignee_written": "dieppnn"}]}}
    out = _derive(_steps()["s05cr_final_assignee"], _resolve(row, vars_))
    assert out["fields"]["assignee"] == {"name": "110199"} and "[~110199]" in out["comment"]
