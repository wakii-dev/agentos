"""#2087 fix round 1: a workflow that declares ``jira-requester-read`` in ``mcp_server_strategies`` reads the ticket (every ``jira_get_issue``
step) only through that server. CI run_9018bd9838f74277 (wf_ams_sr_02_1_vac 1.0.1, VADS-34793): s00a used ``mcp_jira_jira_get_issue``
(server ``jira``, copied from the FPT Shop workflow) while the strategies named ``jira-requester-read`` -> ``tool.call.failed reason=auth``.
The mocks answer both servers, so goldens alone never caught it.

Scoped form on purpose: the STRICT form (every MCP step's server is in the workflow's strategies) fails on 21 existing workflows that use the
default strategy (server ``jira`` / ``rsa-by-project`` / ``promotion`` ...), which this change does not touch.

Red when reverted: the mutant below puts the old skill back into the two VAC workflows.
"""
from __future__ import annotations

import copy
import glob
import json
from pathlib import Path

PACKS = Path(__file__).resolve().parents[1] / "runtime/workforce_seed/packs"
REQUESTER_READ = "jira-requester-read"


def _servers():
    out = {}
    for f in glob.glob(str(PACKS / "library-*.json")):
        for s in json.loads(Path(f).read_text("utf-8")).get("skills", []):
            if s.get("mcp_server"):
                out[(s["skill_id"], s["version"])] = s["mcp_server"]
    return out


def _violations(pack):
    servers, bad = _servers(), []
    for w in pack["workflows"]:
        if REQUESTER_READ not in (w["definition"].get("mcp_server_strategies") or {}):
            continue
        for s in w["definition"]["steps"]:
            ref = s.get("skill_ref") or {}
            if ref.get("skill_id", "").endswith("jira_get_issue") and servers.get((ref["skill_id"], ref["version"])) != REQUESTER_READ:
                bad.append((w["id"], s["id"]))
    return bad


def _pack():
    return json.loads((PACKS / "ams-w2-order-payment-investigation.json").read_text("utf-8"))


def test_a_workflow_declaring_the_requester_read_server_reads_the_ticket_only_through_it():
    assert _violations(_pack()) == []


def test_the_guard_sees_the_vac_workflows_and_goes_red_with_the_old_skill():
    pack = _pack()
    declaring = [w["id"] for w in pack["workflows"] if REQUESTER_READ in (w["definition"].get("mcp_server_strategies") or {})]
    assert {"wf_ams_inc_11_1", "wf_ams_sr_02_1_vac", "wf_ams_sr_02_2_vac"} <= set(declaring)
    bad = copy.deepcopy(pack)
    for w in bad["workflows"]:
        if w["id"] in ("wf_ams_sr_02_1_vac", "wf_ams_sr_02_2_vac"):
            w["definition"]["steps"][0]["skill_ref"] = {"skill_id": "mcp_jira_jira_get_issue", "version": "1.1.0"}
    assert _violations(bad) == [("wf_ams_sr_02_1_vac", "s00a_jira_get_issue"), ("wf_ams_sr_02_2_vac", "s00a_jira_get_issue")]


def test_the_vac_ticket_read_is_the_requester_read_skill_of_inc_111_in_its_degrade_variant():
    """INC-11.1 uses 1.0.1 (a failed read fails the step). The VAC workflows keep their «neutral stop when the ticket cannot be read»
    (``tool_error``, read by s00b), which only the degrade variant 1.1.0 of the SAME skill on the SAME server declares."""
    pack = _pack()
    ref = {w["id"]: w["definition"]["steps"][0]["skill_ref"] for w in pack["workflows"] if w["id"] in ("wf_ams_inc_11_1", "wf_ams_sr_02_1_vac", "wf_ams_sr_02_2_vac")}
    assert ref["wf_ams_sr_02_1_vac"] == ref["wf_ams_sr_02_2_vac"] == {"skill_id": "mcp_jira_requester_read_jira_get_issue", "version": "1.1.0"}
    assert ref["wf_ams_inc_11_1"]["skill_id"] == "mcp_jira_requester_read_jira_get_issue"
