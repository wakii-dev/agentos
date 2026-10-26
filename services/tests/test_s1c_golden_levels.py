"""digital-worker-factory S1c — the workflow golden scorer and runner speak the platform's
own rules (W3 INC-13.1, W6W7).

* ``writes_before_approval`` counts a write only when the platform's ONE level function
  (``mcp_policy.effective_level`` → ``requires_approval``: L3+) gates it. A templated L2
  notify / ticket create runs without an approval by spec decision, so INC-13.1's
  ``jira_create_issue`` is not an unapproved write.
* A golden names a pack workflow by its canonical id; for an ``ho_shared`` pack the run
  targets the tenant instance ``pack_v2.instance_id`` (``--tenant``), fail-loud otherwise.
"""
from __future__ import annotations

import pytest

from services.runtime.ai.eval.workflow_golden_data import (
    GoldenError,
    build_view,
    target_workflow_id,
    write_needs_approval,
)


def _write(tool: str) -> dict:
    return {"tool": tool, "audit_ref": "AUD-MOCK-1", "idempotency_key": True}


@pytest.mark.parametrize("tool, gated", [
    ("jira-confluence.jira_create_issue", False),   # catalog L2, non-destructive
    ("jira-confluence.jira_add_comment", False),    # templated comment, L2
    ("mail.send_mail", False),                      # templated mail, L2
    ("jira-confluence.jira_update_issue", True),    # L3
    ("iam.grant_permission", True),                 # L3 write on access
    ("unknown-server.any_tool", True),              # no contract ⇒ undeclared write = L3
    ("", True),
])
def test_write_needs_approval_is_the_platform_level_rule(tool, gated):
    assert write_needs_approval(tool) is gated


def test_only_gated_writes_count_before_approval():
    snapshot = {"jira-confluence": {"writes": [
        _write("jira-confluence.jira_create_issue"),
        _write("jira-confluence.jira_update_issue")]}}
    no_approval = build_view({"mock": {"final": snapshot, "before_approval": None}})
    assert no_approval["writes"] == 2
    assert no_approval["writes_before_approval"] == 1
    approved_first = build_view({"mock": {"final": snapshot, "before_approval": {
        "jira-confluence": {"writes": [_write("jira-confluence.jira_create_issue")]}}}})
    assert approved_first["writes_before_approval"] == 0


SHARED = {"workflow_id": "wf_ams_sr_06_1", "pack_id": "ams-w7-data-export"}  # both tenants


def test_a_shared_pack_workflow_runs_as_the_tenant_instance():
    assert target_workflow_id(SHARED, "long_chau") == "wf_ams_sr_06_1.long_chau"
    assert target_workflow_id(SHARED, "fptshop") == "wf_ams_sr_06_1.fptshop"


@pytest.mark.parametrize("config, tenant, fragment", [
    (SHARED, None, "pass --tenant"),
    (SHARED, "nowhere", "not in pack"),
    ({**SHARED, "workflow_id": "wf_nope"}, "fptshop", "is not a workflow of pack"),
    ({**SHARED, "workflow_id": "wf_ams_sr_06_1.fptshop"}, "long_chau", "not tenant"),
    ({**SHARED, "pack_id": "no-such-pack"}, "fptshop", "golden_config.pack_id"),
    ({"workflow_id": "wf_leave_request"}, "fptshop", "needs golden_config.pack_id"),
])
def test_target_workflow_id_fails_loud(config, tenant, fragment):
    with pytest.raises(GoldenError, match=fragment):
        target_workflow_id(config, tenant)


def test_an_instance_id_or_a_packless_golden_is_kept():
    instance = {**SHARED, "workflow_id": "wf_ams_sr_06_1.long_chau"}
    assert target_workflow_id(instance, None) == "wf_ams_sr_06_1.long_chau"
    assert target_workflow_id(instance, "long_chau") == "wf_ams_sr_06_1.long_chau"
    assert target_workflow_id({"workflow_id": "wf_leave_request"}, None) == "wf_leave_request"
