# ams-w1-auto-access-monitor — R-13..R-15 (#1942) done (code, offline)

Spec: docs/specs/ams-w1-auto-access-monitor.html (T-13..T-17, Autonomous Decisions #1942). Not committed.

## Files
- Platform: services/runtime/step_for_each.py (`for_each.actor_fallback`, `ACTOR_FALLBACKS`, stamp `_item_actor_fallback`),
  services/runtime/tools/mcp_actor_subject.py (`approver_fallback`), services/runtime/tools/mcp_client_hub.py
  (item_actor_pat branch + `item_actor_fallback` in usage), services/runtime/activities/mcp_call.py,
  services/runtime/tools/mcp_gate.py (reserved input), services/runtime/ai/mcp_step.py (_MCP_INPUT_KEYS),
  services/runtime/approval_assignee.py (approver_from via `directory_subject.subject_of`).
- Packs: library-atlassian-aegis.json (pack 1.7.2; mcp_jira_jira_get_user_access 1.0.1 + output `email`),
  ams-w1-ticket-coordination.json (wf_ams_w1_01 1.21.0: `mcp_server_strategies jira-write=item_actor_pat`,
  new s07f_jira_get_user_access, s05a_ask_text +key/monitor_email, s05 for_each actor_from/actor_fallback,
  s07c monitor = email or username), ams-w6-access-config-admin.json (+drafts) skill_ref 1.0.1, SR-10.1 1.20.2.
- Mock: tools/mcp_mock/fixtures/jira.json (`email` in output schema + fixtures).
- Tests: new services/tests/test_mcp_item_actor_fallback.py (9); test_approval_assigned_sub.py (+2);
  test_s1_w1_pack.py (+1, pins); test_ams_w1_access_confirmation.py, test_atlassian_aegis_library_defs.py,
  test_project_role_groups.py (pins); golden fixtures/workflow_golden/wf_ams_w1_01.jsonl.

## Contracts
- `for_each.actor_fallback: "approver"` (needs actor_from). Blank actor ⇒ call as approver_pat; named actor w/o PAT ⇒ PersonPatMissing (unchanged).
- Reserved step input `_item_actor_fallback` → `mcp_client_hub.call_tool(item_actor_fallback=…)` → usage['item_actor_fallback'].
- `resolve_assignee(..., subject=)`: email ⇒ username, plain passes, no single user ⇒ ApproverMissing.

## Tests
Offline set (16 files): 550 passed / 26 failed / 16 errors; baseline origin/ci: same FAILED/ERROR list (0 new reds).
Golden wf_ams_w1_01 strict 1.0. check_pack_versions --base origin/ci: pass.
PG-only not run: test_mcp_item_actor_pat.py (all), test_approval_assigned_sub.py PG cases, s1/s3 W6 install tests.

## Risks / debt
- authoring/ + drafts/ W1-01 already stale vs shipped pack (not edited; --finish needs local xlsx).
- Fake engine does not model identities: attribution asserted via s05a monitor_email + child_step stamp, not by PAT used.
- PersonPatMissing inside a for_each item with on_item_error "fail": parking path same as W1-03 but not E2E-verified.
