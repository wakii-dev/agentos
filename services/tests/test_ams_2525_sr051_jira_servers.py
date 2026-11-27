"""#2525 — SR-05.1 calls nothing on the old combined ``jira-confluence`` server.

``jira-confluence`` has no ``credential_system``, so the owner's live ``jira`` connection (connection
group ``jira``) cannot serve it and the publish gate refused 1.5.0 on CI (expired old credential,
2026-11-27). The attachment is read on ``jira-files`` (group ``jira``, INC-03.1 / INC-02.2); the
never-running comment step moved to ``jira-write``; the ONE ticket comment stays with WF-W1-04
(playbook standard flow UC → W1-02 → W1-04). Offline: the shipped pack.
"""
from __future__ import annotations

import json

from services.tests.test_dsms_aegis_w6_guards import _workflow

PACK = "services/runtime/workforce_seed/packs/ams-w6-access-config-admin.json"


def _servers() -> dict[str, dict]:
    with open(PACK, encoding="utf-8") as fh:
        return {m["server_key"]: m for m in json.load(fh)["mcp_servers"]}


def _steps() -> dict[str, dict]:
    return {s["id"]: s for s in _workflow("wf_ams_sr_05_1")["definition"]["steps"]}


def test_sr_05_1_uses_no_jira_confluence_tool():
    used = {(s.get("skill_ref") or {}).get("skill_id", "") for s in _steps().values()}
    assert not [u for u in used if u.startswith("mcp_jira_confluence_")], used
    assert "jira-confluence" not in json.dumps(_workflow("wf_ams_sr_05_1")["definition"])


def test_the_attachment_is_read_on_jira_files_in_the_jira_connection_group():
    step = _steps()["s01b_jira_get_attachment"]
    assert step["skill_ref"]["skill_id"] == "mcp_jira_files_jira_get_attachment"
    assert step["params"] == {"attachment_id": "${s01a_jira_get_issue.attachments.0.id}"}
    files = _servers()["jira-files"]
    assert (files["credential_system"], files["allow_tools"]) == ("jira", ["jira_get_attachment"])
    # the same person as the ticket read (jira-requester-read), never an owner secret
    assert files["token_strategy"] == _servers()["jira-requester-read"]["token_strategy"] == "runner_pat"


def test_the_ticket_comment_stays_with_w1_04():
    steps = _steps()
    assert steps["s08a_jira_add_comment"]["guard"] == "False"
    assert steps["s08a_jira_add_comment"]["skill_ref"]["skill_id"] == "mcp_jira_write_jira_add_comment"
    hand = steps["s08b_handoff"]["params"]
    assert hand["target_workflow"] == "wf_ams_w1_02" and hand["single_card"] is True
    assert steps["s08b_handoff"]["skill_ref"]["version"] == "1.6.0"  # the reviewed pin, unchanged
