# ams-w1-auto-access-monitor — R-17 (#1946) done (code, offline)

Spec: docs/specs/ams-w1-auto-access-monitor.html (R-17, T-19, OQ-6 resolved B 2026-11-09). Not committed.

## Files
- services/api/_approval_suggest_fanout.py (new, generic): `fan_out(raw, bound, board, load)` —
  `suggested_from.each` = first call lists entries, `exclude` by label, `derive` via expr_engine
  (`col` = {value, label}; same language as library-table `entry_link_ids`), one call per entry
  (`arguments` bind `${<as>.<field>}` + card inputs through `mcp_options.bound_arguments`), union +
  dedupe (order kept). `max` 1..50 (`MAX_FANOUT`), `FANOUT_TIMEOUT_S` = 30 s wall clock.
  Any failure raises `OptionsSourceError`/`McpCallError` → caller's existing fallback (static
  `suggested` + reason), never a partial list.
- services/api/_approval_options.py: `_suggested` routes to `fan_out` when `each` is declared;
  `_tool_choices` forwards a source's `keep_items` to `mcp_client_hub.call_tool` (hub minimises
  the answer before ledger/audit — options route had no keep_items before).
- Packs: authoring + finished ams-w6-access-config-admin.json — wf_ams_sr_10_1 1.20.3, `jira_group`
  editable entry gets `suggested_from` (jira_list_project_roles(${jira_project}) → each
  jira_get_project_role, keep_items group actors minus jira-administrators, hint "vai trò {role}").
  Finished pack edited in place (regenerating with pack_from_template drifts other packs on origin/ci).
- services/tests/test_approval_suggest_fanout.py (6 tests).

## Contract
API/FE shape unchanged (`items[{value,label,hint,suggested}]`, `reason`); no FE change.

## Verification
- py_compile ✅; check_pack_versions --base origin/ci ✅.
- Offline pytest: new 6 pass; FAILED/ERROR list of test_approval_suggested_options / test_s3_w6_pack /
  test_s1_w6_pack / test_project_role_groups identical to baseline origin/ci (6 F + 4 E pre-existing).
- Not checked: seed-time pack_checks of the `each` tool (call time applies the read-only rule);
  E2E on EKS pending.
