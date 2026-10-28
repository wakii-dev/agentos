# mcp-aegis-jira-confluence — Stage 6 done (T-12 · R-21 "đọc lại để xác nhận sau khi cấp") — SR-10.1 1.6.0

> Spec `docs/specs/mcp-aegis-jira-confluence.html` (R-21; §Design AD-10…AD-13; §Tasks T-12) · branch
> `feat/sr10-jira-group` (on top of the uncommitted stage-5 work) · 2026-10-27 · NOT committed, NOT
> deployed, Playwright NOT run (owner's call). SR-10.1 stays **1.6.0** (not released anywhere).

## What the workflow now does (finished pack, generator ids)

| id | skill | guard | role |
|---|---|---|---|
| s04a…s04d | writes (unchanged) | `X and OK` | grants |
| **s04e_jira_get_project_role** (NEW) | `mcp_jira_jira_get_project_role` · `project_key=${jira_project}`, `role_id=${s02c_role_id.matched.0.id}` | `jira_project and OK` | read the role back |
| **s04f_role_actor** (NEW, library follow-up) | `entry_by_name` · `entries=${s04e….actors}`, `name=${username}` | same as s04e | keep the actor named by the employee code |
| **s04g_jira_get_user_access** (NEW) | `username=${username}` | `jira_group and OK` | read the account back |
| **s04h_confluence_get_user_groups** (NEW) | `username=${username}` | `space_key and OK` | read the Confluence groups back |
| s05a_jira_add_comment | unchanged body | `issue_key and OK and SEEN` · `unless: not issue_key and OK and SEEN` | comment only when every grant was seen |

`SEEN = (not jira_project or s04f_role_actor.matched.0.name) and (not jira_group or jira_group in
s04g….groups) and (not space_key or group in s04h….items)`. Three new `degrade_when_skipped.cases`
(after the 5 existing ones), one sentence per system: *"Đã gửi lệnh cấp quyền nhưng chưa thấy
{vai trò '${jira_role}' của project ${jira_project} | group '${jira_group}' | group '${group}'} trên
{Jira | Confluence}; nhờ AMS kiểm trực tiếp."* — their `when` reads `found`/`name` of the read-back
step itself, so a run that stopped before the approval never raises them. Tailieu: no read-back
(not connected). Approval card + comment body unchanged. Every write AND every read-back still
contains every conjunct of the approval guard (`mcp_gate._enforces`: 9/9 enforced).

## How it was built (stage-2 method, reproduced)

1. `docs/specs/_tools/dwf_catalog.py`: `jira_get_project_role` added to server `jira` (read L0, "chỉ
   đọc lại sau khi cấp"); `test_mcp_mock_catalog.NOT_IN_CATALOG` drops it.
2. `docs/specs/_tools/dwf-tool-bindings.json` SR-10.1#4 gains `jira: [jira_get_project_role,
   jira_get_user_access]`, `confluence: [confluence_get_user_groups]` after `doc-library` (that order
   keeps `_list_to_table` from inserting a select before the follow-up); #2 note updated.
3. Library: `library-atlassian-aegis` **1.1.0** + `mcp_jira_jira_get_project_role` (declares the
   follow-up `entry_by_name` → suffix `role_actor`, `inputs.entries=${@self.actors}`,
   `author_inputs=[name]`); `library-table` **1.6.0** + generic `entry_by_name` (keep rows whose
   `name` == the usage's name; same shape as `entry_link_id`) + its contract case in
   `packs/trials/library-table.json`. Both pass `contract_trial.trial`.
4. Scratch `…/scratchpad/sim_sr10_verify.py` (copy of stage-5 `sim_sr10.py`): real `build_pack` on the
   SR-10.1 rows → `write` spliced the generated steps + `mcp_servers` into the draft; `check` after:
   `steps identical: True | inputs identical: True`. Overlay rewritten by `overlay_sr10_verify.py`
   (adds the 4 verify steps, extends the comment guard/unless/cases, appends a pack `_comment`).
   Finished pack = `_dwf_finish_support._finished()`; cross-pack: **0/14 packs differ from disk**
   after writing W6. `pack_lint`: 0 findings.

## Mock (tools/mcp_mock) — generic, fixture-declared

- A READ tool declares `reflects: [{write: "<server>.<tool>", match: {<read arg>: <write arg>},
  append: {<list field>: <template>}}]`: every write of that tool made under the SAME platform run
  (`X-AgentOS-Run`) whose arguments match is appended (once; an object template matches an existing
  item on its non-null fields) to the list field — on top of ANY base answer (mode/record/override/
  default; the `no_groups` case still sees the granted group); a bare-array answer names its list
  `items`. Ledger: module-level `_RUN_WRITES` per run across servers of the process; a server's
  `/__reset` drops its own entries; bounded (2000 runs). Nothing reflects across runs / without a run.
- A WRITE tool declares `unreflected_modes` (mode `not_reflected` on `jira_add_user_to_group`,
  `jira_add_user_to_project_role`, `confluence_add_user_to_group`): accepted, counted, ledgered with
  `audit_ref` (ledger entry `reflected: false`), never visible to a later read.
- Contract: structural check in `contract.validate_fixture` (`check_reflects` / `check_unreflected_modes`),
  cross-fixture check in `validate_server` (`check_reflect_targets`). 51/51 fixtures validate.
- Fixtures: `jira.json` (`jira_get_user_access` ← add_user_to_group; `jira_get_project_role` ←
  add_user_to_project_role on project_key+role_id), `confluence.json`, `jira-admin.json`,
  `confluence-admin.json` (`not_reflected` modes). `mcp-tool-contracts.html` regenerated (lists the
  new tool section + the modes).

⚠ **kind:** the aegis mocks run as 5 separate pods (`infra/kind/mcp-mocks.yaml`), so a write on
`mcp-mock-jira-admin` is NOT seen by `mcp-mock-jira`; the Playwright happy cases will end `degraded`
until the Jira family (`jira`, `jira-admin`, `jira-write`) and the Confluence family (`confluence`,
`confluence-admin`) share one process (manifest outside this stage's file list — AD-11, decision for
B: point the Services at one `--server all` pod, or add a `--server a,b,c` mode). The fake engine
(one process) proves both branches.

## Golden / tests / Playwright / docs

- `wf_ams_sr_10_1.jsonl`: 13 cases re-counted (`calls.jira.jira_get_project_role` added everywhere,
  user-access / Confluence reads +1 where the read-back runs) + **2 new**:
  `sr10_jira_group_granted_but_not_seen` (mode on the group write ⇒ 1 approval, 1 write, 0 comment,
  `degraded`, the group sentence) and `sr10_role_and_confluence_granted_but_not_seen` (both writes
  unreflected ⇒ 2 writes, 2 sentences joined ` · `). `_broken.jsonl`: key added only.
- Tests: `test_s3_w6_pack` (step list, verify guards/params, SEEN in guard + unless, 8 cases, evaluator
  probes incl. skipped-run), `test_s3_w6_golden` (+4: read-back output visible in the run log,
  actor by name, both not-seen cases), `test_atlassian_aegis_library_defs` (role read only on row #4,
  `entry_by_name`, draft follow-up, lint guard rule), `test_mcp_mock_contract` (+6: cross-server
  reflection, mode-on-top + bare array + two-argument match, `not_reflected`, declaration checks,
  target checks; ledger shape gains `reflected`), `test_mcp_mock_catalog`, `test_s2b_library_defs`
  (1.6.0 pin), **`test_s1d_finish`** (allow_tools pin — outside the stated file list, 1 line, had to
  follow the generated server).
- Playwright `aegis-access-grant.spec.ts`: happy `writes()` expectations unchanged; +1 case "cấp group
  Jira xong nhưng đọc lại chưa thấy" (`mockControl("jira-admin", "/__fixture", {"jira-admin.
  jira_add_user_to_group": "not_reflected"})` → degraded, "Dừng có lý do" + `NOT_SEEN`, writes
  `{role 0, jiraGroup 1, group 0, comment 0}`, 2 user-access reads; `/__reset` in `finally`).
  **`e2e/helpers/guideRun.ts`** (outside the stated list): `mockControl` gains `/__fixture` + body.
- Guide §4b: lane callout, Bước 6–7 ("sau khi cấp, hệ thống đọc lại để xác nhận; Hoàn thành = đã thấy
  quyền trên hệ thống"), message-table row (R-21 sentence), Ca kiểm row, mock-data note; §4 row.
- Spec: §Tasks T-12 (🔄, waiting for Playwright on kind); §Design AD-10 (read-backs use the runner's
  PAT — PAT is per server), AD-11 (mock reflection + kind co-hosting caveat), AD-12 (helper +
  catalog), AD-13 (guard shape). **Orchestrator owns** §Changelog / R-21 row text / tracker.

## Exit gate (real output)

```
$ source tmp/test-env.sh && .venv/bin/python -m pytest -n 0 -q -p no:cacheprovider \
    services/tests/test_s3_w6_golden.py services/tests/test_s3_w6_pack.py services/tests/test_s1_w6_pack.py \
    services/tests/test_s1d_finish.py services/tests/test_mcp_run_readiness.py services/tests/test_mcp_mock_catalog.py \
    services/tests/test_mcp_mock_contract.py services/tests/test_mcp_tool_contracts_doc.py services/tests/test_dwf_pack_lint.py \
    services/tests/test_atlassian_aegis_library_defs.py services/tests/test_s2b_library_defs.py services/tests/test_pack_sync_plan.py
592 passed, 2 skipped in 105.96s          (skips = the two workbook-reproducibility tests)
$ ruff check <10 changed .py> → All checks passed!
$ sim_sr10_verify.py check → steps identical: True | inputs identical: True
$ cross-pack finish: finished packs differing from disk: [] (14 packs) · pack_lint W6: OK (0 findings)
$ cd services/ui-v2 && npx eslint --quiet e2e/aegis-access-grant.spec.ts e2e/helpers/guideRun.ts && npx tsc --noEmit -p tsconfig.e2e.json → ESLINT_OK TSC_OK
$ scripts/secret-scan.sh <changed files> → BLOCK=0 WARN=0 INFO=5 CLEAN
red-when-removed (mutate_r21.py: drop SEEN from comment guard + unless, pack restored byte-identical):
  2 failed (both not-seen cases: comment written, run 'succeeded'), 1 passed
```

`git diff --stat` (mine): 28 files, +1532/−170 — packs (3 W6 + 2 libraries + trials), bindings/catalog,
mock (2 modules + 4 fixtures), golden (2), tests (8), Playwright (spec + helper), guide, spec,
contracts doc. `docs/project/tracker.*` + `TECHDEBT.md` changes in the tree are the orchestrator's.

## Open items

1. **kind co-hosting of the aegis mocks** (AD-11) before `--project=aegis-access-grant`; then re-take
   guide shots (`10d-run-stopped-grant-not-seen` is new).
2. Edge (fail-loud, no silent-wrong): a read-back answering `groups: null` / `items` missing makes the
   comment guard unevaluable ⇒ `GUARD_UNEVALUABLE`, run fails — same family as TD-2119.
3. Real aegis `jira_get_project_role` actor shape (`actors[].name` = username) assumed from the
   T-0-derived fixture; confirm on CI smoke (T-8).
4. `test_s1d_finish.py` and `e2e/helpers/guideRun.ts` were touched beyond the stated file list
   (one pin, one helper extension) — flagged here for the orchestrator.
