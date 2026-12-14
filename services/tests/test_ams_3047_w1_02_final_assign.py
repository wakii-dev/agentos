"""#3047 — W1-02 final assignment after the W7 data-export mail agrees (spec ams-sr-data-export
R-24, R-25, R-28; AD-43, AD-44, AD-47).

* R-24: a conclusion hand-off with ``use_case`` and no ``pl`` reads its (project, use case) row of
  ``ams_use_case_fields`` (new columns ``labels`` / ``final_assign_manual``) for PL / Epic / labels
  and takes the conclusion lane, not ``uc_unassigned``; the row's ``monitor_only`` is not applied.
* R-25: ``final_assign_manual`` rows get ``s05cm_conclusion_manual_approval`` (never auto-approved,
  two required fields), mutually exclusive with ``s05c_conclusion_approval``; the account entered
  becomes the Assignee and the ``{assignee}`` tag.
* R-28: on a ``monitor_only`` run the ``pl`` / ``epic`` fields of ``s05_approval`` are hidden and the
  title is «<KEY> · Gắn Monitor».

Offline: the pack's expressions through ``specs.expr_engine``, guards through ``specs.guard``.
Use cases are fixtures here, never in the pack's expressions. Red when reverted: each test.
"""
from __future__ import annotations

import json

import pytest

from services.tests.test_ams_w1_02_conclusion_approval import (
    _derive, _resolve, _run_vars, _steps, _tables, _verdicts, _wf)

AUTO, MANUAL, EDIT = ("s05c_conclusion_approval", "s05cm_conclusion_manual_approval",
                      "s05_approval")
ROWS = {("FADS", "SR-06.1"): ("Data", "FADS-2445", []),
        ("VADS", "SR-07.1"): ("Data", "VADS-597", []),
        ("TADS", "SR-08.1"): ("GORIC", "TADS-6550", ["GORIC"])}
MANUAL_WRITES = ("s06kma_jira_add_attachment", "s06kmb_jira_add_comment",
                 "s06kmc_jira_update_issue", "s07kmc_jira_transition", "s08km_reply_handoff")
AUTO_WRITES = ("s06ka_jira_add_attachment", "s06kb_jira_add_comment", "s06kc_jira_update_issue",
               "s07kc_jira_transition", "s08k_reply_handoff")

def _agree(project: str, use_case: str, **extra) -> dict:
    """The W7 mail-result hand-off: no pl / epic / labels / monitor_only (r05_w102)."""
    return _run_vars(pl="", project_key=project, use_case=use_case, issue_type="Support Request",
                     reply_result="Đồng ý", reply_cause="x", **extra)

def _s00(vars_: dict) -> dict:
    return vars_["s00_run_inputs"]["rows_derived"][0]

def test_table_has_the_two_columns_and_only_the_three_rows_set_them():
    table = next(t for t in json.loads(
        (_wf.__globals__["W1"]).read_text("utf-8"))["tables"] if t["name"] == "ams_use_case_fields")
    assert {"name": "labels", "type": "array"} in table["columns"]
    assert {"name": "final_assign_manual", "type": "boolean"} in table["columns"]
    for row in table["rows"]:
        key = (row["project"], row["use_case"])
        assert row["final_assign_manual"] is (key in ROWS), key
        assert row["labels"] == (ROWS[key][2] if key in ROWS else []), key
        if key in ROWS:
            assert (row["pl"], row["epic"], row["monitor_only"]) == (*ROWS[key][:2], True)

@pytest.mark.parametrize(("project", "use_case"), list(ROWS))
def test_agree_handoff_reads_the_row_and_takes_the_conclusion_lane(project, use_case):
    pl, epic, labels = ROWS[(project, use_case)]
    s00 = _s00(_agree(project, use_case))
    assert (s00["pl_in"], s00["uc_epic"], s00["uc_labels"]) == (pl, epic, labels)
    assert s00["labels_in"] == (labels or None)
    assert s00["conclusion_run"] is True and s00["uc_unassigned"] is False
    assert s00["monitor_only_run"] is False  # the row's monitor_only is W1-01's first pass only
    assert s00["final_assign_manual"] is True

@pytest.mark.parametrize(("project", "use_case"), list(ROWS))
def test_the_manual_card_replaces_the_auto_card(project, use_case):
    vars_ = _agree(project, use_case)
    assert _verdicts(vars_, (AUTO, MANUAL, EDIT)) == {AUTO: False, MANUAL: True, EDIT: False}
    vars_["s05cr_final_assignee"] = {"rows_derived": [{"assignee_ok": True}]}  # #3065: resolved
    assert _verdicts(vars_, MANUAL_WRITES[2:3]) == dict.fromkeys(MANUAL_WRITES[2:3], True)
    assert _verdicts(vars_, AUTO_WRITES[2:3]) == dict.fromkeys(AUTO_WRITES[2:3], False)

def test_the_manual_card_is_never_auto_approved_and_asks_two_required_fields():
    from services.runtime import approval_auto_rules as rules

    definition = _wf()["definition"]
    card = _steps()[MANUAL]
    assert rules.step_refusal(definition, MANUAL) == rules.EDITABLE_INPUTS
    assert rules.ALLOW_FLAG not in card and "on_reject_steps" not in card
    assert card["editable_inputs"] == [{"name": "final_assignee", "required": True},
                                       {"name": "final_assignee_inside", "required": True}]
    spec = next(i for i in definition["inputs"] if i["name"] == "final_assignee")
    assert spec["pattern"] == "^[A-Za-z0-9._-]{2,64}$"

def test_a_bad_account_is_refused_on_the_card():
    from services.runtime.approval_amendments import amendment_problems

    _c, problems = amendment_problems(_wf()["definition"], MANUAL,
                                      {"final_assignee": "nv a@b", "final_assignee_inside": "1"},
                                      current={})
    assert "account Jira" in problems["final_assignee"]  # the input's own pattern reason
    changes, problems = amendment_problems(_wf()["definition"], MANUAL,
                                           {"final_assignee": "nv.data01",
                                            "final_assignee_inside": "100234"}, current={})
    assert problems == {} and changes["final_assignee"] == (None, "nv.data01")
    _c, problems = amendment_problems(_wf()["definition"], MANUAL,
                                      {"final_assignee": "", "final_assignee_inside": "1"},
                                      current={})
    assert "final_assignee" in problems

def test_the_amended_account_becomes_the_assignee_and_the_comment_tag():
    steps = _steps()
    vars_ = _agree("TADS", "SR-08.1", final_assignee="nv.data01")
    assert _s00(vars_)["assignee_in"] == "nv.data01"
    line = _derive(steps["s04e_comment_text"], {
        "assignee": "nv.data01", "assignee_placeholder": "{assignee}",
        "team_comment": "Nhờ anh/chị {assignee} hỗ trợ.", "old_body": "", "uc_note": "",
        "nc_text": "", "no_conclusion": False, "existing_comments": []})
    assert line["comment_body"] == "Nhờ anh/chị [~nv.data01] hỗ trợ."
    # the amendment re-runs s00 (it reads final_assignee), so the downstream reads the new value
    from services.runtime.approval_amendments import dependent_steps

    rerun = [s["id"] for s in dependent_steps(_wf()["definition"]["steps"], MANUAL,
                                              ["final_assignee"])]
    assert rerun[0] == "s00_run_inputs" and "s02e_transform" in rerun

def test_the_account_is_ignored_outside_the_manual_lane():
    s00 = _s00(_run_vars(final_assignee="nv.data01"))
    assert s00["final_assignee_in"] == "" and s00["assignee_in"] != "nv.data01"

def test_another_use_case_keeps_the_auto_card_unchanged():
    vars_ = _run_vars(use_case="SR-20.1", project_key="FADS")  # pl given: no table lookup
    s00 = _s00(vars_)
    assert s00["uc_fill"] is False and s00["final_assign_manual"] is False
    assert s00["pl_in"] == "PL1.2"
    assert _verdicts(vars_, (AUTO, MANUAL)) == {AUTO: True, MANUAL: False}
    assert _verdicts(vars_, AUTO_WRITES[2:3]) == dict.fromkeys(AUTO_WRITES[2:3], True)
    assert _verdicts(vars_, MANUAL_WRITES[2:3]) == dict.fromkeys(MANUAL_WRITES[2:3], False)

def test_each_write_is_gated_by_the_card_that_ran():
    from services.runtime.tools.mcp_gate import enforced_approval_upstream

    steps = list(_steps().values())
    by_id = {s["id"]: s for s in steps}
    for sid in MANUAL_WRITES[:4] + AUTO_WRITES[:4]:
        assert enforced_approval_upstream(steps, by_id[sid]), sid

@pytest.mark.parametrize("monitor_only", [True, False])
def test_pl_epic_hidden_only_on_a_monitor_only_card(monitor_only):
    from services.runtime.approval_show_when import entry_shown

    vars_ = _run_vars(monitor_only=monitor_only, fields_only=True, handoff=False)
    shown = {e["name"]: entry_shown(e, vars_) for e in _steps()[EDIT]["editable_inputs"]}
    assert shown == {"monitor": True, "pl": not monitor_only, "epic": not monitor_only}
    assert all(not e.get("required") for e in _steps()[EDIT]["editable_inputs"]
               if e.get("show_when"))

@pytest.mark.parametrize(("monitor_only", "title"), [
    (True, "TADS-9271 · Gắn Monitor"),
    (False, "TADS-9271 · Gắn Monitor và chuyển team dự án")])
def test_card_title_of_a_monitor_only_run(monitor_only, title):
    s00 = _s00(_run_vars(monitor_only=monitor_only, fields_only=True, handoff=False))
    assert s00["card_title_run"] == title

def test_versions():
    assert _wf()["version"] == "1.75.1"
    assert next(t for t in json.loads((_wf.__globals__["W1"]).read_text("utf-8"))["tables"]
                if t["name"] == "ams_use_case_fields")["version"] == "1.59.0"
