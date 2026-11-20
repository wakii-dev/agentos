"""W6 access card follow-ups (GitLab #1831, owner 2026-11-04) — no database needed.

* the role is PICKED from the chosen project's real roles (``x-agentos-options-from``
  ``arguments``, ``tools/mcp_options.bound_arguments``) — a typed ``User`` that the project
  does not have was the TADS-66326 failure;
* approved but nothing granted ⇒ the requester is told why on the ticket
  (``${_skip_reasons}``, ``specs/run_terminal.skip_reasons_so_far``) instead of silence.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.runtime.specs.run_terminal import SKIP_REASONS_VAR, skip_reasons_so_far
from services.runtime.tools.mcp_options import (ARGUMENTS_KEY, OptionsSourceError,
                                                bound_arguments)
from services.runtime.workforce_seed.data_flow import RUN_VARS

ROOT = Path(__file__).resolve().parents[2]
SOURCE = {ARGUMENTS_KEY: {"project_key": "${jira_project}"}}


def test_arguments_are_read_from_the_current_values():
    assert bound_arguments(SOURCE, {"jira_project": "TADS"}) == ({"project_key": "TADS"}, [])
    assert bound_arguments({ARGUMENTS_KEY: {"k": "${s01.rows.0.code}"}},
                           {"s01": {"rows": [{"code": "X1"}]}}) == ({"k": "X1"}, [])


@pytest.mark.parametrize("values", [{}, {"jira_project": ""}, {"jira_project": None}])
def test_a_missing_value_is_asked_for_never_invented(values):
    assert bound_arguments(SOURCE, values) == ({}, ["jira_project"])


def test_no_arguments_declared_is_a_plain_list():
    assert bound_arguments({"tool": "t"}, {"jira_project": "TADS"}) == ({}, [])


@pytest.mark.parametrize("bad", [["x"], {"k": "literal"}, {"k": "${a} ${b}"}, {"": "${a}"}])
def test_a_malformed_declaration_fails_loud(bad):
    with pytest.raises(OptionsSourceError):
        bound_arguments({ARGUMENTS_KEY: bad}, {"a": "1"})


def test_skip_reasons_so_far_words_the_run_error():
    steps = [{"id": "w", "degrade_when_skipped": {"cases": [
        {"when": "not group", "reason": "chưa chọn group cho space ${space_key}"}]}}]
    out = skip_reasons_so_far(steps, {"w": {"skipped": True}}, {"space_key": "AIN"})
    assert out == "chưa chọn group cho space AIN"
    assert skip_reasons_so_far(steps, {"w": {"status": "ok"}}, {}) == ""
    assert SKIP_REASONS_VAR in RUN_VARS  # the data-flow check knows the engine provides it


def test_skip_reasons_so_far_reads_the_blackboard_when_outputs_is_empty():
    # #2049: a frontier branch passes its OWN (empty) outputs; the skip is only in vars_
    steps = [{"id": "w", "degrade_when_skipped": {"cases": [
        {"when": "not group", "reason": "chưa chọn group cho space ${space_key}"}]}}]
    vars_ = {"w": {"skipped": True}, "space_key": "AIN"}
    expected = "chưa chọn group cho space AIN"
    assert skip_reasons_so_far(steps, {"w": {"skipped": True}}, vars_) == expected
    assert skip_reasons_so_far(steps, {}, vars_) == expected
    assert skip_reasons_so_far(steps, None, vars_) == expected
    # outputs still wins when it has the step's result
    assert skip_reasons_so_far(steps, {"w": {"status": "ok"}}, vars_) == ""


def _sr10() -> dict:
    pack = json.loads((ROOT / "services/runtime/workforce_seed/packs/"
                       "ams-w6-access-config-admin.json").read_text("utf-8"))
    wf = next(w for w in pack["workflows"]
              if (w.get("id") or w.get("workflow_id")) == "wf_ams_access_grant")  # #2167
    return {s["id"]: s for s in wf["definition"]["steps"]}


def test_the_card_picks_the_role_among_the_projects_roles():
    card = _sr10()["s03_approval"]
    role = next(e for e in card["editable_inputs"]
                if isinstance(e, dict) and e["name"] == "jira_role")
    source = role["x-agentos-options-from"]
    assert (source["tool"], source["items"], source["value"]) == (
        "jira_list_project_roles", "/items", "key")
    assert source[ARGUMENTS_KEY] == {"project_key": "${jira_project}"}
    assert role["suggested"] == "${s02b_jira_list_project_roles.items.*.key}"


def test_approved_but_not_granted_comments_the_reason():
    steps = _sr10()
    told, done = steps["s05d_jira_comment_not_granted"], steps["s05a_jira_add_comment"]
    assert told["skill_ref"] == done["skill_ref"]  # same write tool, same approver PAT rule
    # only behind a HUMAN-decided card: the approval's own guard is part of the write's
    # (an approval that auto-skips must never let this comment out — L3 gate)
    gate = steps["s03_approval"]["guard"]
    assert told["guard"] == f"issue_key and ({gate}) and not ({done['guard']})"
    # the card previews the comment before any reason exists ⇒ a fallback, never a blank
    assert "${_skip_reasons || '" in told["params"]["comment_body"]
    assert "degrade_when_skipped" not in told  # telling why never degrades the run again


def test_the_cards_unsaved_edits_drive_a_dependent_list_but_only_editable_ones():
    # TADS-66326: the project typed on the card (not saved yet) must list ITS roles
    from services.api._approval_options import card_edits

    allowed = {"jira_project": ({}, {}), "jira_role": ({}, {})}
    raw = json.dumps({"jira_project": " TADS ", "username": "someone", "jira_role": 3})
    assert card_edits(raw, allowed) == {"jira_project": "TADS"}  # never a non-editable input
    assert card_edits("not json", allowed) == {} and card_edits("[1]", allowed) == {}
