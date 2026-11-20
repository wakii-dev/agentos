"""#1978 — Jira first sign-in (lastLoginTime) + the SR-10.1 result comment. No database.

E2E TADS-66736: account 42113 exists in Jira (AD-synced, active) but ``lastLoginTime`` is
empty — never signed in; W1-01 only checked "user not found", so it opened the card and
SR-10.1 granted a group. Now aegis answers ``last_login`` and W1-01 refuses the hand-over
when it is PRESENT and EMPTY (absent = unknown ⇒ no block: never guess a refusal).
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"


def _step(pack: str, wid: str, sid: str) -> dict:
    data = json.loads((PACKS / f"{pack}.json").read_text(encoding="utf-8"))
    wf = next(w for w in data["workflows"] if w["id"] == wid)
    return next(s for s in wf.get("definition", wf)["steps"] if s["id"] == sid)


def _derive(step: dict, row: dict) -> dict:
    from services.runtime.specs.expr_engine import evaluate

    col = dict(row)
    for d in step["params"]["derivations"]:
        col[d["as"]] = evaluate(d["expr"], {"col": col})
    return col


@pytest.mark.parametrize("name,last_login,expected", [
    ("42113", "", 1),                          # found, never signed in ⇒ block
    ("39668", "2026-11-10T16:00:34+0700", 0),  # signed in
    ("42113", None, 0),                        # aegis without last_login ⇒ unknown, no block
    ("", "", 0),                               # not found ⇒ the older check owns it
])
def test_never_logged_in_only_when_present_and_empty(name, last_login, expected):
    step = _step("ams-w1-ticket-coordination", "wf_ams_w1_01", "s08h_jira_login_state")
    assert _derive(step, {"name": name, "last_login": last_login})["never_logged_in"] == expected


def test_w1_01_check_blocks_on_never_logged_in():
    from services.runtime.operations._conditions import compose_conditions
    from services.runtime.specs.expr_engine import evaluate

    ev = _step("ams-w1-ticket-coordination", "wf_ams_w1_01", "s03_evaluator")
    check = next(c for c in ev["params"]["checks"] if c["id"] == "access_user_never_logged_in")
    expr = compose_conditions(check["conditions"], check["match"])
    row = {"route_workflow": "wf_ams_sr_10_1", "target_username": "42113", "any_system_ready": 0}
    assert evaluate(expr, {**row, "jira_state": "never"}) is True
    assert evaluate(expr, {**row, "jira_state": "ok"}) is False
    # #2006: another requested system is ready ⇒ hand over, W6 skips Jira with its reason
    assert evaluate(expr, {**row, "jira_state": "never", "any_system_ready": 1}) is False
    assert "jira_state" in ev["inputs"]["facts"][0]
    assert "s08j_access_login_state" in ev["depends_on"]


def _comment(**row) -> str:
    base = {"reporter": "110199", "username": "42113", "jira_project": "", "jira_group_added": "",
            "jira_role_added": "", "space_key": "", "conf_done": None, "conf_ops": None,
            "doc_group": "", "doc_audit": "", "system": "jira"}
    # #2167: the comment is composed by the per-system child; Confluence = user space rights
    step = _step("ams-w6-access-config-admin", "wf_ams_access_grant", "s05a0_comment_text")
    return _derive(step, {**base, **row})["body"]


def test_comment_tads_66736_jira_group_only():
    body = _comment(jira_project="TADS", jira_group_added="DX all team")
    assert body == ("Dear Anh/chị [~110199]\n"
                    "Em đã hỗ trợ phân quyền cho User 42113 vào Jira rồi nhé\n"
                    "Jira: group DX all team — project TADS")


def test_comment_jira_and_confluence():
    body = _comment(jira_project="TADS", jira_group_added="DX all team", jira_role_added="BO_User",
                    conf_done=True, conf_ops=["space.read"], space_key="AIX")
    lines = body.split("\n")
    assert lines[1].endswith("vào Jira/Confluence rồi nhé")
    assert lines[2] == "Jira: group DX all team, vai trò BO_User — project TADS"
    assert lines[3] == "Confluence: quyền space space.read cho đúng tài khoản — space AIX"


def test_comment_confluence_line_only_when_the_grant_ran():
    body = _comment(jira_group_added="DX all team", conf_ops=["space.read"], space_key="AIX")
    # planned, not verified (conf_done unset) ⇒ no Confluence line
    assert "Confluence" not in body


def test_sr_10_1_posts_the_composed_text():
    step = _step("ams-w6-access-config-admin", "wf_ams_access_grant", "s05a_jira_add_comment")
    assert step["params"]["comment_body"] == "${s05a0_comment_text.rows_derived.0.body}"
    assert "s05a0_comment_text" in step["depends_on"]
