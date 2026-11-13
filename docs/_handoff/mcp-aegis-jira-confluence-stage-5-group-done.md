# mcp-aegis-jira-confluence — Stage 5 done (T-11 · R-19, R-20) — SR-10.1 1.6.0

> Spec `docs/specs/mcp-aegis-jira-confluence.html` (§Changelog top row, R-19/R-20; §Design AD-6…AD-9;
> §Tasks T-11) · branch `feat/sr10-jira-group` (from `ci` 1446ade2) · 2026-10-27 · NOT committed,
> NOT deployed.

## Scope as finally delivered (owner scope change mid-stage)

The first brief said "replace the project-role path with the group path". The owner then changed it:
**both Jira methods on the same form**. I restored every removed part from git and rebuilt on top:

- **Group path (new, R-19):** optional `jira_group` "Group Jira cần add" → new step
  `s04b_jira_add_user_to_group` (`mcp_jira_admin_jira_add_user_to_group`, params `group=${jira_group}`,
  `username=${username}`, jira-admin, approver PAT). Already in the requested group ⇒ the approval is
  skipped (no phiếu, no write) and the run ends `degraded`: "Tài khoản ${username} đã thuộc group Jira
  '${jira_group}'."
- **Project-role path (unchanged):** `jira_project` + `jira_role`, `s02b_jira_list_project_roles`,
  `s02c_role_id`, `s04a_jira_add_user_to_project_role`, R-16 stops (wrong role / missing role).
- Either, both or neither. Both ⇒ one approval, both writes after it.
- **R-20:** nothing requested (no `jira_group`, `jira_project`, `space_key`, `doc_group`) ⇒ no phiếu,
  `degraded`: "Chưa cấp quyền nào: yêu cầu chưa nêu group Jira, project Jira, space Confluence hay group
  Tailieu."
- R-17/R-18 still hold: `s05b_handoff` omitted, ticket optional, `degrade_when_skipped.unless` on the comment.

## How the draft was regenerated (stage-2 method, reproduced)

The generator source is the bindings row. The overlay can't change structure. Steps:
1. Ran `/private/tmp/claude-501/-Users-huyenduong-Documents-Dev-Git-lab-frt-agent-os-agentos/60a2383b-6da7-4002-87d4-df3a8b5074bd/scratchpad/sim_sr10.py check`
   (the real `_pack_from_template_build.build_pack` on the reconstructed SR-10.1 rows) **before** any
   change: `steps identical: True | inputs identical: True`.
2. Changed `docs/specs/_tools/dwf-tool-bindings.json` SR-10.1#4: `jira-admin: [jira_add_user_to_project_role,
   jira_add_user_to_group]` (and notes of #2/#4). `sim_sr10.py write` spliced the new SR-10.1 steps + recomputed
   `mcp_servers` into `drafts/ams-w6-access-config-admin.json`. Re-check after: identical.
3. The overlay was rewritten by
   `/private/tmp/claude-501/-Users-huyenduong-Documents-Dev-Git-lab-frt-agent-os-agentos/60a2383b-6da7-4002-87d4-df3a8b5074bd/scratchpad/overlay_sr10_group.py`.
   The finished pack is `_dwf_finish_support._finished()["ams-w6-access-config-admin"]`. Cross-pack finish:
   **only `ams-w6-access-config-admin` differs** (re-checked at the end: 0 packs differ from disk).
4. `dwf_catalog.py` unchanged: all three jira-admin/jira tools were already catalogued. So
   `NOT_IN_CATALOG` is unchanged. `docs/integrations/mcp-tool-contracts.html` was regenerated
   (`build_mcp_tool_contracts.py`): `jira_add_user_to_group` now shows its SR-10.1 usage.

## SR-10.1 1.6.0 steps (generator ids; ⚠ two grant ids shifted)

| id | skill | guard |
|---|---|---|
| s01_jira_get_issue | jira_get_issue | `issue_key` |
| s02a_jira_get_user_access | jira_get_user_access | `(jira_group or jira_project)` |
| s02b_jira_list_project_roles / s02c_role_id | unchanged | `jira_project` |
| s02d_confluence_get_user_groups / s02e_get_user_access | unchanged | `space_key` / `doc_group` |
| s03_approval | finance.approver | `OK` |
| s04a_jira_add_user_to_project_role | unchanged params | `jira_project and OK` |
| **s04b_jira_add_user_to_group** (NEW) | group=`${jira_group}` | `jira_group and OK` |
| s04c_confluence_add_user_to_group (was s04b) | unchanged params | `space_key and OK` |
| s04d_grant_user_access (was s04c) | unchanged params | `doc_group and OK` |
| s05a_jira_add_comment | comment names group + project/role; audit ref `s04d…` | `issue_key and OK`, `unless: not issue_key and OK` |

`OK = (jira_group or jira_project or space_key or doc_group) and (not (jira_group or jira_project) or
s02a.name) and (not space_key or s02d.found) and (not jira_project or s02c_role_id.matched.0.id) and
(not jira_group or not s02a.name or jira_group not in s02a.groups)`. Every write and the comment contain
every conjunct of the approval guard (checked with `guard_algebra.guard_conjuncts`). `pack_lint`: 0 findings.

Approval card `why`: "Jira theo group: ${jira_group || 'không yêu cầu'}; Jira theo project: ${jira_project ||
'không yêu cầu'}, vai trò …; Confluence …; Tailieu …" + current Jira groups + Confluence groups.
Degrade cases, in order: Jira account missing (now `(jira_group or jira_project) and not s02a.name`) ·
Confluence account missing · wrong role · missing role · **already in group**.

## Inputs

New: `jira_group` (optional, max 255, label "Group Jira cần add", note says broad: e.g. the DX group that
covers every internal project). Inserted before `jira_project`. `jira_project`'s note now says "per
project". Everything else is unchanged. `pack_version` stays 1.1.0, workflow 1.6.0.

## Golden `wf_ams_sr_10_1.jsonl` — 13 cases (both tenants)

All 9 earlier cases are kept. Changes to them: ids renamed (s04b→s04c, s04c→s04d), plus the
`calls.jira-admin.jira_add_user_to_group: 0` counter. New cases:
`sr10_jira_group` (90002, `dx-members`: 1 phiếu, 1 group write, 1 comment, role step skipped) ·
`sr10_jira_group_and_project_role` (90001: 1 phiếu, group write + role write + comment = 3 writes) ·
`sr10_already_in_jira_group` (90002, `tads-members`: 0 phiếu, degraded with the sentence) ·
`sr10_nothing_requested` (0 phiếu, degraded with the R-20 sentence). The `_broken` set got the new counter.
Mock data unchanged: 90001–90004 are in `jira-software-users` + `tads-members`, and the add-group mock
answer is fixed. So `test_s3_w6_golden` pins the write ARGUMENTS from the mock's write log.

## Tests changed (assertions express R-19/R-20; nothing loosened)

- `test_s3_w6_pack.py`: the guard strings for approval, every write, the comment and `unless`; the R-20
  default reason; the order of degrade cases incl. already-in-group; `L3_WRITES` + `jira_add_user_to_group`.
  Evaluator checks: group-only ⇒ only the group write; project-only ⇒ only the role write; member ⇒ no
  phiếu and no write; nothing ⇒ approval False.
- `test_s3_w6_golden.py`: + `test_sr10_adds_the_person_to_the_requested_jira_group`,
  + `test_sr10_group_and_project_role_on_one_form_are_both_granted_after_one_approval`; precondition-stop test
  + already-in-group + nothing-requested.
- Restored unchanged (the role path is kept): `test_atlassian_aegis_library_defs.py`, `test_s1d_finish.py`.
- `services/ui-v2/e2e/aegis-access-grant.spec.ts`: role cases kept. `writes()` gains
  `jiraGroup` (jira_add_user_to_group); all 12 existing expectations now say `jiraGroup: 0`. New cases: "Jira theo group"
  (`dx-members` ⇒ jiraGroup 1 + comment 1), "đã thuộc group" (`tads-members` ⇒ 0 phiếu, sentence, shot
  `10b-…`), "không xin hệ thống nào" (0 phiếu, sentence, shot `10c-…`). `npm run check:e2e` + eslint clean.
  **Not run** (orchestrator runs it on kind after deploy + publishing 1.6.0).

Red-when-removed (mutation on the finished pack, then restored byte-identical): with the "something
requested" conjunct dropped from the approval, 3 golden tests fail (`sr10_nothing_requested` gets a
phiếu). With the "not already in group" conjunct dropped everywhere, 3 fail (`sr10_already_in_jira_group`
parks for an approval).

## Docs

- Guide `docs/guide/digital-worker-team-test-guide.html`: SR-10.1 row in §4 + §4b (version 1.6.0, the two Jira
  methods, form row "Group Jira cần add", the "đã thuộc group" and new R-20 sentences in the message table,
  the cases "Jira theo group" / "group + project" / "Đã thuộc group Jira" / "Không xin gì", mock data, CI
  checklist + safety).
- Spec: AD-6…AD-9, T-11 🔄 (waiting for Playwright on kind). The orchestrator owns §Changelog/R-rows: **R-19's
  text in the Requirements still says "Bỏ ô Project/Vai trò cần cấp"** — it must be updated to the "both
  methods" decision, and R-20's sentence must name "project Jira".

## Exit gate (real output)

```
$ .venv/bin/python -m pytest -n 0 -q -p no:cacheprovider services/tests/test_s3_w6_pack.py \
   services/tests/test_s1_w6_pack.py services/tests/test_s3_w6_golden.py services/tests/test_s1d_finish.py \
   services/tests/test_dwf_pack_lint.py services/tests/test_mcp_run_readiness.py \
   services/tests/test_mcp_mock_catalog.py services/tests/test_mcp_mock_contract.py \
   services/tests/test_mcp_tool_contracts_doc.py services/tests/test_atlassian_aegis_library_defs.py \
   services/tests/test_pack_sync_plan.py services/tests/test_mcp_requirements_doc.py
569 passed, 2 skipped in 97.56s     (skips = the two workbook-reproducibility tests; workbooks not here)
neighbours (earlier, same branch state of these modules): test_wl_config_library_defs, test_s1d_handoff_contract,
  test_dwf_notice_approval, test_dwf_s1b_gen, test_s1c_route_handoff, test_dwf_s1_library_defs, test_gov_rai_records,
  test_mcp_catalog_aegis, test_s2b_library_defs, test_s3_h2_follow_up, test_s3i_gen_platform → 171 passed
$ .venv/bin/ruff check services/tests/test_s3_w6_pack.py services/tests/test_s3_w6_golden.py → All checks passed!
$ scripts/pack_lint.py packs/ams-w6-access-config-admin.json → OK (0 finding(s))
finished packs differing from the cross-pack finish: []   ·   sim_sr10.py check: steps/inputs identical: True
$ scripts/secret-scan.sh <changed files> → BLOCK=0 WARN=0 INFO=4 CLEAN

$ git diff --stat
 docs/guide/digital-worker-team-test-guide.html     | 34 ++++++----
 docs/integrations/mcp-tool-contracts.html          | 21 +++---
 docs/specs/_tools/dwf-tool-bindings.json           |  7 +-
 docs/specs/mcp-aegis-jira-confluence.html          |  8 +++   (+ orchestrator's own Changelog/R rows)
 .../packs/ams-w6-access-config-admin.json          | 77 +++++++++++++++------
 .../authoring/ams-w6-access-config-admin.json      | 53 ++++++++++-----
 .../packs/drafts/ams-w6-access-config-admin.json   | 30 +++++++--
 .../fixtures/workflow_golden/wf_ams_sr_10_1.jsonl  | 24 ++++---
 .../workflow_golden/wf_ams_sr_10_1_broken.jsonl    |  2 +-
 services/tests/test_s3_w6_golden.py                | 28 +++++++-
 services/tests/test_s3_w6_pack.py                  | 69 +++++++++++++------
 services/ui-v2/e2e/aegis-access-grant.spec.ts      | 78 +++++++++++++++++-----
```

## Open items

1. Orchestrator: update R-19/R-20 text in the spec to the "both methods" decision (see Docs).
2. Playwright on kind: deploy, publish SR-10.1 1.6.0 to fptshop, then run `--project=aegis-access-grant`.
   Then re-take the guide screenshots with `E2E_GUIDE_SHOTS=1` (04-form / 06-approval still show 1.4.0), and
   add figures for `10b`/`10c` once they exist.
3. Mixed request where the person is already in the Jira group and also asks for Confluence/role: the whole
   request stops (same rule as a missing account, AD-7). B decides if only the Jira-group part should be dropped.
4. "Already in" is an exact string match on the group name. Jira group names are normally lower-case. A
   case-variant name would get a phiếu and a no-op add upstream.
5. W1 hand-off still does not carry `space_key`/`jira_project`/`jira_role`/`doc_group`, and now not
   `jira_group` either (pre-existing, open for B).
