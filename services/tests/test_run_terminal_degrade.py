"""The terminal run status: ``succeeded`` vs the DECLARED ``degraded`` (gap F-2).

Why these tests exist: before this, a run whose guard skipped the step that was
the whole point ("file the ticket") still ended ``succeeded`` — the API reported
success for work that never happened (rules.md §0 silent-wrong). Each test below
goes RED if the writer, its ``workflow.patched`` gate, the DATA declaration or
the store's terminal-status protection is removed.
"""
from __future__ import annotations

import json
import pathlib

import pytest

from services.runtime.specs.run_terminal import (
    DECLARE_KEY,
    STATUS_DEGRADED,
    STATUS_SUCCEEDED,
    terminal_run_status,
)
from services.runtime.store import _RUN_TERMINAL_STATUSES
from services.runtime.workforce_seed.loader import PackValidationError, load_pack
from services.tests._legacy_leave_pack import LEGACY_LEAVE_PACK_PATH, legacy_leave_pack

PACK_DIR = (pathlib.Path(__file__).resolve().parents[1]
            / "runtime" / "workforce_seed" / "packs")

#: A two-step definition: one plain step, one that declares the degrade meaning.
STEPS = [
    {"id": "check_balance", "type": "activity", "activity": "mcp_call"},
    {"id": "create_ticket", "type": "activity", "activity": "mcp_call",
     "guard": "check_balance.balance_days >= days",
     DECLARE_KEY: {"reason": "Số dư phép không đủ — chưa mở phiếu."}},
]


def test_a_declared_step_that_was_skipped_degrades_the_run():
    status, _outputs, error = terminal_run_status(
        STEPS,
        {"check_balance": {"balance_days": 0}, "create_ticket": {"skipped": True}},
        degrade_enabled=True,
    )
    assert status == STATUS_DEGRADED
    assert error == "Số dư phép không đủ — chưa mở phiếu."


def test_the_happy_path_is_untouched():
    status, _outputs, error = terminal_run_status(
        STEPS,
        {"check_balance": {"balance_days": 12}, "create_ticket": {"ticket_id": "SSC-1"}},
        degrade_enabled=True,
    )
    assert (status, error) == (STATUS_SUCCEEDED, None)


def test_a_skip_nobody_declared_does_not_degrade():
    """Blast radius zero: an existing workflow with guards keeps ending
    ``succeeded``, because the meaning of a skip is DECLARED, never guessed."""
    undeclared = [{"id": "optional_step", "guard": "x > 1"}]
    status, _outputs, error = terminal_run_status(
        undeclared, {"optional_step": {"skipped": True}}, degrade_enabled=True)
    assert (status, error) == (STATUS_SUCCEEDED, None)


def test_the_patch_gate_reproduces_the_pre_patch_decision():
    """An in-flight run replaying pre-patch history must see the OLD command
    (``succeeded``), or Temporal replay is non-deterministic."""
    status, _outputs, error = terminal_run_status(
        STEPS, {"create_ticket": {"skipped": True}}, degrade_enabled=False)
    assert (status, error) == (STATUS_SUCCEEDED, None)


def test_outputs_are_passed_through_unchanged():
    outputs = {"create_ticket": {"skipped": True}}
    _status, passed, _error = terminal_run_status(
        STEPS, outputs, degrade_enabled=True)
    assert passed is outputs


def test_degraded_is_a_terminal_status_in_the_store():
    """Else ``reap_stale_runs`` would later rewrite a degraded run to ``failed``
    and the real outcome would be lost."""
    assert STATUS_DEGRADED in _RUN_TERMINAL_STATUSES


def test_the_shipped_pack_declares_the_degrade_reason():
    """The negative branch of Golden 2 (balance = 0) is DATA, not code."""
    pack = legacy_leave_pack()
    steps = pack["workflow"]["definition"]["steps"]
    declared = [s for s in steps if s.get(DECLARE_KEY)]
    assert len(declared) == 1, "exactly one step should own the degrade meaning"
    assert declared[0]["id"] == "create_ticket"
    assert declared[0][DECLARE_KEY]["reason"].strip()
    assert declared[0].get("guard"), "a declaration without a guard never fires"


@pytest.mark.parametrize("bad,expected", [
    ("not-an-object", "must be an object"),
    ({"reason": "   "}, "non-empty sentence"),
])
def test_the_loader_refuses_a_malformed_declaration(tmp_path, bad, expected):
    """Fail LOUD at the seam where definitions enter the platform: a workflow
    body cannot raise usefully (a non-FailureError retries the task forever)."""
    raw = json.loads(LEGACY_LEAVE_PACK_PATH.read_text())
    for step in raw["workflow"]["definition"]["steps"]:
        if step["id"] == "create_ticket":
            step[DECLARE_KEY] = bad
    target = tmp_path / "broken.json"
    target.write_text(json.dumps(raw, ensure_ascii=False))
    with pytest.raises(PackValidationError) as err:
        load_pack(str(target))
    assert expected in str(err.value)


def test_the_loader_refuses_a_declaration_with_no_guard(tmp_path):
    raw = json.loads(LEGACY_LEAVE_PACK_PATH.read_text())
    for step in raw["workflow"]["definition"]["steps"]:
        if step["id"] == "create_ticket":
            step.pop("guard", None)
    target = tmp_path / "noguard.json"
    target.write_text(json.dumps(raw, ensure_ascii=False))
    with pytest.raises(PackValidationError) as err:
        load_pack(str(target))
    assert "guard" in str(err.value)


# ── mcp-aegis-jira-confluence R-5/R-16: the declaration says WHICH precondition failed ──

CASE_STEPS = [
    {"id": "who", "type": "activity", "activity": "mcp_call"},
    {"id": "roles", "type": "activity", "activity": "mcp_call"},
    {"id": "grant", "type": "activity", "activity": "mcp_call", "guard": "who.name",
     DECLARE_KEY: {"reason": "Chưa cấp quyền nào.", "cases": [
         {"when": "project and not who.name",
          "reason": "Không tìm thấy tài khoản ${username} trên Jira."},
         {"when": "project and who.name and not role_id",
          "reason": "Project ${project} không có vai trò '${role}'. "
                    "Các vai trò có sẵn: ${roles.items.*.key}."}]}},
]


def _blackboard(**extra):
    return {"username": "90099", "project": "TADS", "role": "Dev",
            "roles": {"items": [{"key": "Users"}, {"key": "Developers"}]},
            "grant": {"skipped": True}, **extra}


def test_a_matching_case_names_the_failed_precondition_with_its_values():
    vars_ = _blackboard(who={})
    status, _, error = terminal_run_status(CASE_STEPS, vars_, degrade_enabled=True,
                                           vars_=vars_)
    assert (status, error) == (STATUS_DEGRADED, "Không tìm thấy tài khoản 90099 trên Jira.")


def test_a_list_reference_renders_as_a_readable_list():
    vars_ = _blackboard(who={"name": "90099"})
    _, _, error = terminal_run_status(CASE_STEPS, vars_, degrade_enabled=True, vars_=vars_)
    assert error == ("Project TADS không có vai trò 'Dev'. "
                     "Các vai trò có sẵn: Users, Developers.")


def test_no_matching_case_falls_back_to_the_plain_reason():
    vars_ = _blackboard(who={"name": "x"}, role_id="1")
    _, _, error = terminal_run_status(CASE_STEPS, vars_, degrade_enabled=True, vars_=vars_)
    assert error == "Chưa cấp quyền nào."
    # without the blackboard (a caller that has none) only the plain reason is used
    _, _, error = terminal_run_status(CASE_STEPS, vars_, degrade_enabled=True)
    assert error == "Chưa cấp quyền nào."


def test_a_malformed_case_is_refused_where_definitions_enter():
    from services.runtime.workforce_seed.pack_checks import check_degrade_declaration

    step = {"id": "grant", "guard": "x", DECLARE_KEY: {"reason": "r", "cases": [
        {"when": "x and", "reason": "r"}]}}
    with pytest.raises(ValueError, match="do not parse"):
        check_degrade_declaration(step)
    step[DECLARE_KEY]["cases"] = [{"when": "x"}]
    with pytest.raises(ValueError, match="cases"):
        check_degrade_declaration(step)


def test_an_approval_card_reads_lists_as_text_and_keeps_full_match_values():
    from services.runtime.specs.text_render import resolve_display
    from services.runtime.workflow_resolve import _resolve

    vars_ = {"who": {"name": "90001", "groups": ["jira-users", "tads"]}, "u": "90001"}
    out = resolve_display({"why": "Người được cấp ${u} — nhóm hiện có: ${who.groups?}; "
                                  "Tailieu: ${doc_group || 'không yêu cầu'}.",
                           "raw": "${who.groups}", "n": 3}, {**vars_, "doc_group": ""}, _resolve)
    assert out == {"why": "Người được cấp 90001 — nhóm hiện có: jira-users, tads; "
                          "Tailieu: không yêu cầu.",
                   "raw": ["jira-users", "tads"], "n": 3}


# ── mcp-aegis-jira-confluence R-18: an EXPECTED skip (no ticket to comment on) ──

UNLESS_STEPS = [
    {"id": "comment", "type": "activity", "activity": "mcp_call",
     "guard": "issue_key and who.name",
     DECLARE_KEY: {"reason": "Chưa cấp quyền nào.", "unless": "not issue_key and who.name",
                   "cases": [{"when": "not who.name",
                              "reason": "Không tìm thấy tài khoản ${username} trên Jira."}]}},
]


def test_an_unless_that_holds_makes_the_skip_expected():
    vars_ = {"username": "90001", "who": {"name": "90001"}, "comment": {"skipped": True}}
    status, _, error = terminal_run_status(UNLESS_STEPS, vars_, degrade_enabled=True,
                                           vars_=vars_)
    assert (status, error) == (STATUS_SUCCEEDED, None)


def test_an_unless_that_fails_or_cannot_be_read_still_degrades():
    vars_ = {"username": "90099", "who": {}, "comment": {"skipped": True}}
    _, _, error = terminal_run_status(UNLESS_STEPS, vars_, degrade_enabled=True, vars_=vars_)
    assert error == "Không tìm thấy tài khoản 90099 trên Jira."
    # no blackboard ⇒ the unless cannot be TRUE ⇒ the skip is not excused (fail-loud)
    status, _, _ = terminal_run_status(UNLESS_STEPS, vars_, degrade_enabled=True)
    assert status == STATUS_DEGRADED


def test_a_malformed_unless_is_refused_where_definitions_enter():
    from services.runtime.workforce_seed.pack_checks import check_degrade_declaration

    step = {"id": "c", "guard": "x", DECLARE_KEY: {"reason": "r", "unless": "x and"}}
    with pytest.raises(ValueError, match="unless"):
        check_degrade_declaration(step)


# ── GitLab #1828: each degrade sentence says whether the person can fix it themselves ──

RECHECK_STEPS = [
    {"id": "who", "type": "activity", "activity": "mcp_call"},
    {"id": "grant", "type": "activity", "activity": "mcp_call", "guard": "who.name and pl",
     DECLARE_KEY: {"reason": "Template chưa nêu PL — AMS khai PL rồi chuyển tiếp.", "cases": [
         {"when": "not who.name", "recheck": True,
          "reason": "Không tìm thấy tài khoản ${username} — đăng nhập một lần rồi kiểm lại."}]}},
]


def test_degrade_causes_carry_each_sentences_recheck_flag():
    """The SAME rule as the engine's reason, plus the flag (RED when the flag is dropped
    or a case's flag leaks to the plain reason)."""
    from services.runtime.specs.run_terminal import degrade_causes, join_reasons

    login = {"username": "90099", "who": {}, "grant": {"skipped": True}}
    causes = degrade_causes(RECHECK_STEPS, login, vars_=login)
    assert causes == [("Không tìm thấy tài khoản 90099 — đăng nhập một lần rồi kiểm lại.",
                       True)]
    assert join_reasons(causes) == terminal_run_status(
        RECHECK_STEPS, login, degrade_enabled=True, vars_=login)[2]
    business = {"username": "90001", "who": {"name": "90001"}, "pl": "",
                "grant": {"skipped": True}}
    assert degrade_causes(RECHECK_STEPS, business, vars_=business) == [
        ("Template chưa nêu PL — AMS khai PL rồi chuyển tiếp.", False)]


def test_a_non_boolean_recheck_is_refused_where_definitions_enter():
    from services.runtime.workforce_seed.pack_checks import check_degrade_declaration

    check_degrade_declaration(RECHECK_STEPS[1])                      # the valid shape loads
    step = {"id": "g", "guard": "x", DECLARE_KEY: {"reason": "r", "recheck": "yes"}}
    with pytest.raises(ValueError, match="recheck"):
        check_degrade_declaration(step)
    step[DECLARE_KEY] = {"reason": "r", "cases": [{"when": "x", "reason": "r", "recheck": 1}]}
    with pytest.raises(ValueError, match="cases"):
        check_degrade_declaration(step)


def test_the_shipped_sign_in_cases_are_the_only_recheck_ones():
    """W6 SR-10.1: only "account not found — sign in once" lets the person fix it; every
    other shipped degrade sentence is a business stop (no «kiểm lại» chip, #1828)."""
    flagged = []
    for path in sorted(PACK_DIR.glob("*.json")):
        def walk(node, stem=path.stem):
            if isinstance(node, dict):
                declared = node.get(DECLARE_KEY)
                if isinstance(declared, dict):
                    if declared.get("recheck") is True:
                        flagged.append((stem, node.get("id"), "reason"))
                    flagged.extend((stem, node.get("id"), c["when"])
                                   for c in declared.get("cases") or ()
                                   if c.get("recheck") is True)
                for value in node.values():
                    walk(value)
            elif isinstance(node, list):
                for value in node:
                    walk(value)
        walk(json.loads(path.read_text(encoding="utf-8")))
    # 77e2204b (#2053): W4 INC-02.3 stops on the Monitor's expired FPTShop SSO session;
    # a85afb45 (#2167) split SR-10.1 Jira/Confluence turns + aa69bb2d (#1994) first sign-in
    assert flagged == [
        ("ams-w4-channel-integration-check", "s03a_detect", "reason"),
        ("ams-w4-channel-integration-check", "s03a_detect",
         "s02b_facts.rows_derived.0.lookup_blocked"),
        ("ams-w6-access-config-admin", "s04a_jira_add_user_to_project_role",
         "(system == 'jira' and (jira_group or jira_project))"
         " and not s02a_jira_get_user_access.name"),
        ("ams-w6-access-config-admin", "s04c_confluence_grant_space",
         "space_key and not s02f_confluence_get_user.found"),
        ("ams-w6-access-config-admin", "s04c_confluence_grant_space",
         "space_key and s02f_confluence_get_user.found"
         " and not s02h_confluence_find_user.size"),
    ]
