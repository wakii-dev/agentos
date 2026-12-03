# ams-sr-18-1 — rebase onto origin/ci: done (#2652)

New base: `3ae6fafa` (origin/ci). Branch `feat/2652-ams-sr-18-1`, nothing staged, nothing committed. `stash@{0}` (`2652-before-pull`) kept.

## Conflict resolution
- **W1 finished pack**: took the ci file, re-inserted only our SR-18.1 rows with a python json pass. The file is CRLF in the working tree and `json.dumps(indent=2, ensure_ascii=False)` plus a trailing newline round-trips byte-exact, so the same form was written back.
  - keywords: 5 rows inserted before the first SR-18.2 row (after ci's own SR-18.1 «cập nhật mũi tiêm» row).
  - fields: 1 row (VADS · SR-18.1 monitor_only) appended.
  - required_fields: 3 rows (image, shop_code, customer_code) appended.
  - Our `_comment` line re-added at the top with the new numbers; ci's comment lines kept.
- **W1 authoring overlay** (auto-merged): the W1-01 version is now 1.90.0 and our `_comment` line carries the new numbers.
- **W5 finished pack, W5 authoring overlay, W5 drafts, golden `wf_ams_sr_18_1*.jsonl`**: restored to ci (`git checkout HEAD --`). The untracked `authoring/fragments/wf_ams_sr_18_1.json` is untouched.
- **Test files** (all conflicted ones and the auto-merged pin files): started from the ci text. Every line we had changed was re-applied by a line-level merge against da88a330.
  - Lines ci had not touched take our stash text, so the 4 content edits survive (2411 none_of set, 2121 use-case set, 2332 `>= 29`, s1_w1_pack SR-18.1 fields row).
  - Lines ci had also changed take ci's text with the tokens moved to our numbers (W1-01 1.89→1.90.0, required_fields 1.7→1.8.0, keywords 1.31→1.32.0, fields 1.33→1.34.0).
  - Library pin in test_ams_2087 is 1.3.0.
- Also moved to our numbers: `test_ams_2662_w1_sr051_keywords.py` (ci pins 1.31.0 / 1.89.0, not in our stash) and `test_ams_2652_sr181_w1.py::test_versions_follow_the_changed_tables`.
- `git reset` was run, so the tree only shows modifications. `git diff --stat HEAD`: 40 files, +281/−63. Besides tests the files are the xlsx, the two `docs/specs/_tools/` notes files, `infra/eks/mcp-mocks.yaml`, W1 finished pack, W1 overlay and library-vac-sales.

## Final versions
| item | ci | ours |
|---|---|---|
| ams_required_fields | 1.7.0 | **1.8.0** |
| ams_use_case_keywords | 1.31.0 | **1.32.0** |
| ams_use_case_fields | 1.33.0 | **1.34.0** |
| ams_use_case_routes | 1.17.0 | 1.17.0 (unchanged) |
| wf_ams_w1_01 | 1.89.0 | **1.90.0** |
| wf_ams_w1_02 | 1.56.0 | 1.56.0 (unchanged) |
| library-vac-sales | 1.2.0 | **1.3.0** |

## What ci changed that matters for SR-18.1
- ci already has one SR-18.1 keyword row, «cập nhật mũi tiêm» (weight 1, no project). It does not collide with our 5 VADS rows (weight 2).
- Keywords 1.29→1.31 on ci: added 2 SR-05.1 rows («tạo trên inside kéo data», «tạo, (cập nhật) code shop mới») and widened the SR-13.1 row (`nguồn gửi` → `nguồn (gửi|phát sinh)`). Our samples' routing tests pass with these.
- Required fields on ci: INC-11.1 media / ticket_code / order_code rows replaced, SR-15.1 customer_phone added, SR-23.2 user row removed. No SR-18.1 rows on ci before ours.
- ci added fragment wf_ams_sr_15_1 2.0.0 (W5). It is not in the SR-18.1 W1 routing.

## Dropped stage-2 W5 edits
Saved as `d:\Work\agentos\tmp\spec18\stage2-partial.patch` (git diff da88a330..stash for 5 files, 360 KB):
- W5 finished pack (1947 lines changed, wf_ams_sr_18_1 rewritten to 2.0.0).
- W5 authoring overlay (80 lines).
- W5 drafts (136 lines removed).
- golden `wf_ams_sr_18_1.jsonl` (12 new cases `sr181_*`, VADS-91001..91011) and `wf_ams_sr_18_1_broken.jsonl` (broken twin).
The patch is against da88a330, so stage 2 must reapply it on top of ci's wf_ams_sr_04_2 2.5.1 / wf_ams_sr_15_1 2.0.0 / wf_ams_sr_18_1 1.2.7.

## Tests (`--noconftest -o addopts=`, 13 files from the gate)
- First run: 898 passed, 3 failed (941 s). After fixing the 2662 pins: that file 5 passed.
- Remaining failures, both also failing on clean origin/ci (proved in a temporary detached worktree, now removed):
  - `test_ams_2121_sr23_gapfix.py::test_b1_one_table_feeds_both_workflows_and_every_pattern_fits_the_expression_cap`. The expected use-case set lacks ci's SR-15.1 required-fields row. The same single missing item fails on ci. Fix: add "SR-15.1" to the set; not done, it is ci's own gap.
  - `test_ams_2121_sr23_gapfix.py::test_b1_f9_the_two_workflows_and_the_tables_are_byte_equal_to_the_generator` (W2 generator vs pack).
- The 13-file set was not re-run in full after the 2662 fix (only 2662 itself, 5 passed).
- `scripts/check_pack_versions.py --base origin/ci`: rc 0. `scripts/pack_lint.py` on the W1 pack: 0 findings. No UU paths, no conflict markers in services/docs/tools/infra.

## Left
- Stage 2: redo W5 (wf_ams_sr_18_1 2.0.0 and golden) on ci, using stage2-partial.patch.
- Optional: SR-15.1 in the 2121 expected set (ci bug).
- A `tmp/wt-base` worktree (8832289f) exists from someone else; not touched.

## Rebase 2 (467ab71b)
Base moved `3ae6fafa` → `467ab71b` (ff-only). Backup before: `tmp/spec18/backup-2652-b.patch` (`git diff HEAD --binary`, 297 KB) and `tmp/spec18/untracked-b/` (11 untracked files). `stash@{0}` (`2652-before-pull-b`) kept, as are the older stashes. Nothing staged, nothing committed. The 4 ci commits: #2670 W1-01 1.90.0, #2302 INC-12.1/12.3 2.1.7 (W3 pack, golden, tests).
### Conflicts and resolution
- **W1 finished pack**: ci's tables are identical to base (only its `_comment` and W1-01 1.89.0 → 1.90.0 changed). Took ci's file, replaced `tables` with ours (SR-18.1 rows, versions 1.8.0 / 1.32.0 / 1.34.0), set W1-01 to **1.91.0**, put our `_comment` line (numbers updated to 1.91.0) in front of ci's #2670 line. Written back with python json (indent 2, CRLF, trailing newline).
- **W1 authoring overlay** (auto-merged, but would have kept 1.90.0): W1-01 → 1.91.0 and our `_comment` text → 1.91.0.
- **9 test files conflicted** (2087, 2132, 2377, 2394, 2463, 2578, 2607, 2662, sr131): every hunk was ci's table-version line vs ours; kept our side. Then every quoted W1-01 pin `"1.90.0"` in 25 test files moved to `"1.91.0"` (ci's 1.90.0 pins from #2670 and our old pins).
- W5 pack, W5 overlay, goldens `wf_ams_sr_18_1*.jsonl`, library, xlsx, tools notes: auto-merged, untouched by ci.
### Final versions
| item | ci 467ab71b | ours |
|---|---|---|
| wf_ams_w1_01 | 1.90.0 | **1.91.0** |
| ams_required_fields | 1.7.0 | **1.8.0** |
| ams_use_case_keywords | 1.31.0 | **1.32.0** |
| ams_use_case_fields | 1.33.0 | **1.34.0** |
| ams_use_case_routes | 1.17.0 | 1.17.0 |
| wf_ams_w1_02 | 1.56.0 | 1.56.0 |
| library-vac-sales | 1.2.0 | 1.3.0 |
| wf_ams_sr_18_1 (W5) | 1.2.7 | 2.0.0 |
### long_chau binding (#2670, 757ffa3d)
The commit changes only the W1-01 version, the `_comment` and the pins. There is **no static binding in any pack file**: a tenant binds `ams_use_case_keywords` when `wf_ams_w1_01` is published as a new version, taking the table version of the same pack. On CI `long_chau` had 1.89.0 taken by a Portal republish (keywords 1.30.0) and the seed skipped it, so ci bumped to 1.90.0 so that long_chau publishes again and binds 1.31.0. With ours W1-01 1.91.0 is above ci's 1.90.0, so long_chau (VADS) republishes and binds our keywords 1.32.0 with the five SR-18.1 rows. This is how the publish step works as read from 757ffa3d and its comment; I did not read the publish code. Risk: the same Portal republish defect (#2675) can again take 1.91.0 before our seed runs; check long_chau's bound version after deploy.
New test `test_w1_01_republishes_above_ci_so_long_chau_binds_our_keywords_table` (in `test_ams_2652_sr181_w1.py`): W1-01 > 1.90.0, keywords > 1.31.0, overlay == pack version, VADS SR-18.1 rows present. Red if W1-01 is 1.90.0 or keywords 1.31.0. `test_versions_follow_the_changed_tables` pins 1.8.0 / 1.32.0 / 1.34.0 / 1.91.0.
### Gate
- No UU paths, no conflict markers (git grep), `git diff --cached` empty.
- The 8-file gate (`--noconftest -o addopts=`): **262 passed, 1 skipped, 1 error** (137 s). The error is `test_s3_w5_pack.py::test_installs_and_publishes_only_once_bound`: fixture `self_hosted_llm` not found (comes from conftest, which `--noconftest` removes). The same error on clean 467ab71b (temporary worktree `wt-base4`, removed).
- `scripts/check_pack_versions.py --base 467ab71b`: rc 0. `scripts/pack_lint.py` W1 and W5: 0 findings.
### Not done / next
- `origin/ci` has moved again to `266424d8` (INC-12.2 1.0.0, HR-07; touches the W1 pack, W1 overlay and the W3 pack). It was not applied, as asked. Expect another W1-01 bump above ci's number (check whether ci took 1.91.0).
- Stage 2 W5 edits are now in the working tree (W5 pack 2.0.0, goldens), not dropped this time.

## Rebase 4 (c4bb04a1) + aegis !477
Base moved `ee39c33c` -> `c4bb04a1` (ff-only; 39 ci commits, INC-06.1 2.6.0, INC-19.1 2.9.0/2.10.0, SR-04.2, SR-05.1, SR-22.1, DSMS mocks, ...). Backup before: `tmp/spec18/backup-2652-d.patch` (`git diff HEAD --binary`) and `tmp/spec18/untracked-d/` (14 untracked files). `stash@{0}` (`2652-before-pull-d`) kept with the older stashes. Nothing staged, nothing committed. Note: `origin/ci` has moved once more to `dd57c86d` (W1-02 1.57.1, #2705) while this pass ran; it was not applied.
### Conflicts and resolution
- 32 UU paths: `mcp-tool-contracts.html`, W1 finished pack, W1 overlay, 29 test files.
- **W1 finished pack / overlay**: took ci's file, re-inserted our rows with a python json pass (each of our rows goes right after its predecessor in our order; CRLF, indent 2, trailing newline round-trips). Keywords +5 SR-18.1 rows, fields +1, required_fields +4; the table descriptions get our `#2652 ...` tail appended to ci's text; our `_comment` line re-added with the new numbers. W1-01 `definition` and W1-02 are ci's.
- **29 test files**: `git merge-file` (ours, base ee39c33c, ci), every conflict hunk (one per file, always the pin line) taken from ci, then our pin edits re-applied onto ci's line by token position (W1-01 -> 1.93.0, required_fields -> 1.9.0, keywords 1.32.0, fields 1.35.0). Hand edit: `test_ams_2121` expected use-case set re-got `"SR-18.1"`. ci's own `"SR-15.1"` is now in that set on ci.
- `test_ams_2652_sr181_w1.py`: `test_versions_follow_the_changed_tables` and the republish test moved to 1.9.0 / 1.93.0 and ci's 1.92.2.
- Generated docs (`mcp-tool-contracts.html`, `mcp-requirements.html/.xlsx`): taken from ci, regenerated with `build_mcp_tool_contracts.py` / `build_mcp_requirements.py`, not merged by hand.
- W5 pack, W5 overlay, goldens `wf_ams_sr_18_1*.jsonl`, library, xlsx, tools notes, `mcp-mocks.yaml`: auto-merged. ci still has `wf_ams_sr_18_1` 1.2.7 and `library-vac-sales` 1.2.0, so 2.0.0 / 1.3.0 stay.
### Final versions
| item | ci c4bb04a1 | ours |
|---|---|---|
| wf_ams_w1_01 | 1.92.2 | **1.93.0** (pack + overlay) |
| ams_required_fields | 1.8.2 | **1.9.0** |
| ams_use_case_keywords | 1.31.0 | 1.32.0 |
| ams_use_case_fields | 1.34.0 | 1.35.0 |
| ams_use_case_routes | 1.18.0 | 1.18.0 |
| wf_ams_w1_02 | 1.57.0 | 1.57.0 |
| library-vac-sales | 1.2.0 | 1.3.0 |
| wf_ams_sr_18_1 (W5) | 1.2.7 | 2.0.0 |
### Did ci change SR-01.x / SR-11.1 / SR-14.1 / SR-19.1 keywords or required fields?
Keywords table unchanged on ci (1.31.0, no row changed). Required fields: ci rows changed only for SR-22.1, SR-22.2, SR-23.2, INC-06.1 (6 added, 4 removed). No SR-01.x / SR-11.1 / SR-14.1 / SR-19.1 row. The routing tests (`test_ams_2652_sr181_w1.py`, 2578, 2662, 2411) are in the gate below and pass.
### aegis side (MR !477, merged into aegis main 2026-12-03, merge commit 510416c4, aegis issue #494)
- Select on main: `{personId:data.id,lcvId:data.lcvId,customerId:data.customerId,isHost:data.isHost,isActive:data.isActive,lastSyncTcqg:data.lastSyncTcqg,nationalVaccineCode:data.nationalVaccineCode}` (read with `git -C connectors/aegis show origin/main:kong-routes/apis/vac-rsa-be-v2-health/tools.yaml`). Owner `group:default/team-vac`.
- Our `tools/mcp_mock/fixtures/vac-person-lookup.json`: output_schema, default answer and the override answers carry exactly these 7 keys. No code change needed there; only the `_comment` lines (they said «follow-up MR», «UNVERIFIED») now cite !477. `verified_against` stays null: not called with a real employee token yet (spec T-8).
- New test `test_vac_person_lookup_library_defs.py::test_the_fixture_output_keys_equal_the_aegis_select_keys`: 7 keys hard-coded, comment cites !477 / 510416c4.
- Spec `docs/specs/ams-sr-18-1.html`: Changelog «Bản 6.2», R-11 rewritten (aegis part done), R-12, Technology verification row, Mock ↔ aegis row, T-3 ✅, OQ-10, AD-16, T-5 versions. `tmp/spec18/check.py` (tag balance + section order): unclosed none, order OK.
- `ams-sr-18-1-sheet-rework.md` «Aegis follow-up» = done (!477).
### Gate
- 14-file gate (`--noconftest -o addopts=''`): **1024 passed, 1 skipped, 1 error** (390 s). The error is `test_s3_w5_pack.py::test_installs_and_publishes_only_once_bound` (fixture `self_hosted_llm` comes from conftest, removed by `--noconftest`); the same error on clean `c4bb04a1` (detached worktree, 8 passed, 1 skipped, 1 error; the worktree is removed from git, an empty dir `tmp/wt-base7` is left because a process still holds it).
- `scripts/check_pack_versions.py --base origin/ci` rc 0 (origin/ci = dd57c86d at that moment) and `--base c4bb04a1` rc 0. `pack_lint` W1 0 findings, W5 0 findings. `pack_lint` on `library-vac-sales.json` has 1 finding: `$.skills[3].parameters[0].name: 'lcvId' does not match '^[a-z][a-z0-9_]*$'` (our new skill names its parameter `lcvId`; the other three skills use snake_case). Not in the asked gate; not fixed (renaming touches the W5 workflow, golden and tests): decision for B.
- Secret scan (`secret-scan.sh` logic on 64 changed + new files): BLOCK 0, WARN 0, INFO 7 (synthetic numbers), CLEAN. No UU, no conflict markers, `git diff --cached` empty.
- EKS (`scripts/test-eks.sh`, 5 files): NOT run. Blockers on this Windows machine: (1) `aws` on PATH is a broken wrapper (`aws.cmd`: no module `awscli`; the git-bash `aws` is a python script) so the ECR token step failed; worked around with a temp shim calling `...wscli\Scripts\python.exe -m awscli` (kubectl itself works: `agentos-test` namespace reachable); (2) next step stops with `docker-buildx plugin not found`: the script looks for an extensionless `docker-buildx` file, Docker Desktop ships `docker-buildx.exe`. Nothing installed, no local docker/k8s used; `tmp/test-eks` removed.

## Rebase 5 (8b4fb3f2)
Base moved c4bb04a1 -> 8b4fb3f2 (ci: W1-01 1.92.3, ams_required_fields 1.8.3, keywords 1.31.0, fields 1.34.0, W1-02 1.57.1, wf_ams_sr_18_1 1.2.7). Conflicts: W1 finished pack (ci file + our rows re-inserted via python json), W1 overlay (both _comment lines kept, version ours), 29 test files (ci text with quoted pins moved to ours). Our versions stay above ci, no new bump: wf_ams_w1_01 1.93.0, ams_required_fields 1.9.0, ams_use_case_keywords 1.32.0, ams_use_case_fields 1.35.0, library-vac-sales 1.3.0, wf_ams_sr_18_1 2.0.0.

## Rebase 5 (babf9cd3)
Base moved 8b4fb3f2 -> babf9cd3 (45 ci commits; INC-12.4 W1-01 1.93.0, routes 1.19.0, fields 1.36.0). Backup: `tmp/spec18/bk-ad20724e/` (format-patch of ad20724e). Conflicts: W1 finished pack (ci file + our rows re-inserted via python json: keywords +5, fields +1, required_fields +4, table description tails, our `_comment` line), W1 overlay (auto-merged; version and comment updated), 13 test files (one pin hunk each: ci text, then our pin tokens). Generated docs mcp-tool-contracts.html / mcp-requirements.html/.xlsx taken from ci and regenerated; `factory-onboarding-plan.xlsx` ours (ci did not change it).

| item | ci babf9cd3 | ours |
|---|---|---|
| wf_ams_w1_01 | 1.93.0 | **1.94.0** |
| ams_use_case_fields | 1.36.0 | **1.37.0** |
| ams_required_fields | 1.8.3 | 1.9.0 |
| ams_use_case_keywords | 1.31.0 | 1.32.0 |
| ams_use_case_routes | 1.19.0 | 1.19.0 |
| library-vac-sales | 1.2.0 | 1.3.0 |
| wf_ams_sr_18_1 (W5) | 1.2.7 | 2.0.0 |

ci did not change SR-01.x / SR-11.1 / SR-14.1 / SR-19.1 keyword or required rows in this range (checked by the table diff 8b4fb3f2..babf9cd3: keywords unchanged, required_fields unchanged).
