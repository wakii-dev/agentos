# ams-w1-auto-access-monitor — Stage 2, W6 slice done (T-10 + SR-10.1 golden of T-12)

Branch feat/1845-ams-w1-auto-access-monitor (worktree tmp/wt-1845). Not committed.

## Files changed
- `services/runtime/workforce_seed/packs/authoring/ams-w6-access-config-admin.json` (overlay, the source)
- `services/runtime/workforce_seed/packs/ams-w6-access-config-admin.json` (same edits mirrored, see Drift)
- `services/runtime/approval_assignee.py` (+ `_is_optional`) · `services/tests/test_approval_assigned_sub.py` (+3 tests)
- `scripts/_pack_from_template_finish.py`: `approver_from` added to `STEP_KEYS` (one key; without it the overlay cannot author it)
- `services/tests/fixtures/workflow_golden/wf_ams_sr_10_1.jsonl` (+case `sr10_monitor_named`, comment updated)
- `services/tests/test_s3_w6_pack.py` (AUTHOR_KEYS += approver_from) · `services/tests/test_s3_w6_golden.py` (+2 tests)

## Contract / shape
- wf_ams_sr_10_1 **1.20.0**. New optional input `monitor` (string, advanced, max 128) = Jira username = AgentOS sub.
  W1-01 must pass exactly `monitor`.
- `s03_approval.approver_from = "${monitor?}"`. Platform rule (generic): `approver_from` is ONE whole optional
  ref `${x?}` and resolves None/blank ⇒ no assignee, so the `ams.approver` role inbox is used as before. Every
  other form (e.g. `${monitor}`) still fails loud on an empty value (Stage-1 behaviour).
- R-12: the s05a comment uses `||` with a literal fallback `'—'` for every optional part (the Jira group, project,
  role, space, group, doc_group and audit_ref), so no `${` and no empty `''` is ever rendered. `||` chains with
  literal fallbacks are supported by `workflow_resolve._lookup`. The unresolved-reference warning came from
  both alternatives being None (a Confluence-only run).
- R-11: the static `suggested: "${s02e_role_groups.groups}"` is kept. `jira_get_project_role_groups` needs one
  `role_id` per call (s02e runs for_each over the role ids), so one `suggested_from` call cannot recompute groups
  for an edited `jira_project`. **Open Question for the spec:** recompute after a project edit needs a multi-call
  source or a new Jira tool. No tool was invented.
- pack_version stays 1.1.0. Convention: SR-10.1 bumps the wf version only (1.6→1.19 with pack 1.1.0; a test pins 1.1.0).

## Tests (offline, `--noconftest -o addopts=''`)
- New: test_an_optional_approver_left_empty_keeps_the_role_based_inbox[x4], ..._given_is_assigned...,
  test_only_a_whole_optional_ref_is_optional, test_sr10_the_card_goes_to_the_monitor_only_when_one_is_named[x3],
  test_sr10_every_rendered_comment_has_no_unresolved_reference: all green. Pack lint tests green. Broken sets exit ≠ 0 (green).
- The fake engine has no identity, so the assignment is asserted with `with_assignee` on the compiled step and
  in `test_approval_assigned_sub.py`, not in the golden runner.
- PG (not run, no local PG): test_s1_w6_pack::test_installs_in_both_tenants_and_publishes_only_once_bound,
  test_s3_w6_pack::test_installs_per_tenant_and_publishes_only_once_bound, test_approval_assigned_sub
  (create_approval / route_inbox / migration).

## Pre-existing reds (NOT caused by this slice). Baseline = HEAD pack + overlay, same failing list.
Commit 918b1b72 (#1835) hand-edited the shipped pack only: it added step `s00_jira_username` and changed
`s02a` username. That step is not in the overlay or the draft, so pack ≠ draft+overlay (163 diff lines; it was
165 before this slice). As a result these fail on HEAD and still fail: the SR-10.1 golden gate (decision_strict
0.77; calls.jira_get_project_role 5≠4 and others), test_sr10_ships_1_9_0…, test_only_author_data_differs[sr_10_1],
test_sr10_one_suggestion…, reads_use_the_owners…, each_system_declares…, and 8 golden-detail tests. **The exit
gate "SR-10.1 golden green" is blocked by this.** The fix belongs to #1835's owner: move s00 into the overlay
(or the draft generator) and update the golden. This needs a tracker issue.
