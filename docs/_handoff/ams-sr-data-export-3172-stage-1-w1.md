# ams-sr-data-export — #3172 stage 1 (W1) done

Spec `docs/specs/ams-sr-data-export.html` R-38, R-41 · AD-58, AD-61 · T-26 (+ W1 part of T-29). No commit.

## Change (W1-02 `wf_ams_w1_02` 1.76.0 → 2.0.0; W1-04 unchanged 1.16.0)

Lane `final_assign_manual` only (rows FADS·SR-06.1, VADS·SR-07.1, TADS·SR-08.1 of `ams_use_case_fields`).
No use-case code in the pack.

| Step | Before | After |
|---|---|---|
| `s06kmb_jira_add_comment` guard | `… and s05cr_final_assignee.rows_derived.0.assignee_ok` | same `+ and not s00_run_inputs.rows_derived.0.final_assign_manual` (step never runs on this lane) |
| `s05cr_final_assignee` inputs | account, inside, *_found, planned_* | `+ existing_comments = ${s02a_jira_get_issue.comments?}` |
| `s05cr_final_assignee` derivations | … `comment`, `problem` | `+ comment_dup`: a ticket comment equal to `comment` after `fold_text` + whitespace collapse (same normalisation as `s04e_comment_text.dup_comment`) |
| `s08km_reply_handoff` guard | `(reply_ready and conclusion_lane and final_assign_manual) and assignee_ok` | `(conclusion_lane and final_assign_manual and assignee_ok) and comment != '' and not comment_dup` |
| `s08km` `handoff_inputs` | issue_key, result, cause, requester_action, greeting, keep_status, reply_body=`${reply_text?}` | issue_key, keep_status, `reply_body = ${s05cr_final_assignee.rows_derived.0.comment}` |
| `s08km` `business_keys` | result, cause, requester_action | reply_body |

Unchanged: `s06kmc` (PL / Epic / labels / Assignee / Due date / Start date), `s07kma/kmb/kmc` («1. Confirm»),
`s06kb`/`s08k`/`s06b`/`s08`. A frozen sha256 of the origin/ci JSON (sort_keys) is in the test.

- **Dedup:** W1-04 has no dedup of its own. `s05cz.posted_dup` only checked the W1-02 sentence (`s06kmb`). A rerun on a ticket that already has the tagged sentence now skips `s08km` (`comment_dup`), so there is no second comment. `single_card` + `business_keys [reply_body]` also keeps one pending W1-04 card per ticket.
- **Author:** W1-02 `s06kmb` posted as `item.monitor_email` from `s05cz_actor`, which is the ticket Monitor re-read after the card. W1-04 `s04_jira_add_comment` posts as `s01c_actor.monitor_email`, which is `s01_jira_get_issue.monitor_email` (the ticket Monitor). Both resolve to the Monitor on the ticket. Checked by reading the code only, not live.
- **W1-04 `s01b_reply_check`:** `reply_body` is set, so `missing = []`. `status_pattern` (`N. Open|Confirm|…`) does not match the real sentence, so `ready = 1` and `reply_text = reply_body` verbatim. `keep_status = true` (no `reply_to_testing`), so no transition. The `s03_approval` card still needs an AMS approval unless auto-approve applies; B agreed to this.
- Comment order: the comment is now posted after «1. Confirm». The content is unchanged.

## Files
- `services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json` (steps above, `_comment`, version)
- `services/runtime/workforce_seed/packs/authoring/ams-w1-ticket-coordination.json` (`_comment`, version only; the overlay carries no s06kmb/s08km)
- `services/tests/fixtures/workflow_golden/wf_ams_w1_02.jsonl`: 3 cases `data_export_agree_manual_final_assign_sr0{61,71,81}_3047` `jira_add_comment` 1 → 0
- New: `services/tests/test_ams_3172_w1_02_single_comment.py` (14 cases; red when reverted: s06kmb guard, s08km inputs / guard / business_keys, comment_dup, real sentence through W1-04, frozen other lanes)
- `test_ams_3065_w1_02_final_assignee_fallback.py`: s06kmb expected False
- W1-02 version pins → 2.0.0: test_2259_w1_pack, test_ams_2054_inc031_followups, test_ams_2771, test_ams_2740, test_ams_2774, test_ams_2841, test_ams_2807, test_ams_3133_w1_02_epic, test_ams_w1_02_conclusion_approval, test_s1_w1_02_pic_evidence, test_2589, test_ams_2317, test_ams_2474, test_ams_2380, test_ams_2373, test_ams_2535, test_ams_2383 (×2), test_ams_2477, test_ams_2570, test_ams_2756, test_ams_2335, test_ams_2360, test_ams_2587, test_ams_3047 (1.73.0 / 1.76.0 pins)

## Gates
- `python3 scripts/check_pack_versions.py --base origin/ci …/ams-w1-ticket-coordination.json`: exit 0
- EKS, 31 files (list in the run dirs):
  - branch `tmp/test-eks/20261214-143447-4090424/`: 32 failed / 1088 passed
  - clean origin/ci 5fbeb4edc (fresh worktree, removed): log `tmp/test-eks-ci-w1-20261214-144113/pytest.log` (job `20261214-144113-4094646`): 43 failed / 1063 passed
  - **branch-only reds: 0.** 11 ci-only reds are stale W1-02 version pins fixed here. The other 32 are pre-existing on ci (test_ams_2474 notes, 2482, 2634 W1-04 target, s1_w1 lint / golden W1-01, 2774, 2054, s1_w1_02_pic_evidence …), not caused by this branch.
- Not done: E2E on dev (one SR-06/07/08.1 ticket ⇒ 1 Jira comment tagging the assignee) needs a deploy after merge.
