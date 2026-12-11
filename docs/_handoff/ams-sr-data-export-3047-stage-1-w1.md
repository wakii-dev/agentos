# ams-sr-data-export #3047 — stage 1 (W1: T-10, T-13)

Spec: docs/specs/ams-sr-data-export.html R-24, R-25, R-28 · AD-43, AD-44, AD-47. Not committed.

## Files changed
- `services/runtime/workforce_seed/packs/ams-w1-ticket-coordination.json` (finished pack; `_comment` #3047)
- `services/runtime/workforce_seed/packs/authoring/ams-w1-ticket-coordination.json` (version bump only + `_comment`)
- `scripts/.user-text-baseline.tsv` (+3 rows: s05cm ×2, s08km — copies of existing s05c / s08k rows)
- `services/tests/test_ams_3047_w1_02_final_assign.py` (new, 18 tests)
- pins also updated after EKS run 1: test_2259_w1_pack (s05cx depends on both cards; s05cm in card set), test_ams_2587 (approval fingerprints s05_approval / s05c / + s05cm), test_ams_w1_02_ticket_view, test_s1_w1_pack (s05 editable_inputs show_when). Write-step guards put `and [not] final_assign_manual` right after `conclusion_lane` so `endswith(posted_dup)` pins hold.
- `services/tests/fixtures/workflow_golden/wf_ams_w1_02.jsonl` (+4 cases, 1 title updated: scan_run_keeps_editable_card)
- Version / row pins: W1-02 1.66.0→1.67.0 and ams_use_case_fields 1.55.0→1.56.0 in ~40 test files; full-row
  dict literals in tests gain `"labels": [], "final_assign_manual": False` (test_ams_2613_w1_routing: the 3 rows' real values);
  test_ams_w1_02_conclusion_approval: s05c guard, gating set, `unless` pins.

## Table
`ams_use_case_fields` 1.56.0: + `labels` (array) + `final_assign_manual` (boolean) on every row (table format needs every
column on every row). FADS·SR-06.1, VADS·SR-07.1, TADS·SR-08.1 → `final_assign_manual: true`; TADS·SR-08.1 `labels: ["GORIC"]`.

## W1-02 1.67.0
- New inputs (advanced, not handoff_only so they can be on a card): `final_assignee` (pattern `^[A-Za-z0-9._-]{2,64}$` +
  `x-agentos-pattern-reason`), `final_assignee_inside`.
- `s00_run_inputs` reads `use_case?`, `project_key?`, `${table.ams_use_case_fields}`, `final_assignee?`; new derivations:
  `uc_fill` (handed off, use_case set, no pl, not monitor_only/transition_only/assign_only/fields_only/pl_classify_only/no_conclusion),
  `uc_row`, `uc_epic`, `uc_labels`, `final_assign_manual`, `final_assignee_in` (only in that lane, only if pattern ok), `pl_in`
  (= row pl when uc_fill, else input pl). `pl_list`/`pl_dropped` read `pl_in`; `labels_in` = labels + uc_labels;
  `assignee_in` = `final_assignee_in` first. Row `monitor_only` never read here.
  `card_title` = `<KEY> · Gắn Monitor` when monitor_only_run (R-28).
- `s02e_transform.epic` = `${epic || s00_run_inputs.rows_derived.0.uc_epic || ''}`.
- `s05c_conclusion_approval` guard `conclusion_lane and not final_assign_manual`.
- **`s05cm_conclusion_manual_approval`** (copy of s05c): guard `conclusion_lane and final_assign_manual`; no `auto_approve_allowed`;
  `editable_inputs` `final_assignee` + `final_assignee_inside` (both required); **no `on_reject_steps`** (reject = stop, nothing written).
- `s05cx_jira_get_issue` depends on both cards (a guard-skipped approval counts as done in all engines) → s05cy/s05cz shared.
- Write steps: `mcp_gate._enforces` needs each L3 write's guard to imply its card's guard, so the chain could not be shared.
  `s06ka/kb/kc, s07ka/kb/kc, s08k` get `and not final_assign_manual`; copies `s06kma/kmb/kmc, s07kma/kmb/kmc, s08km` get
  `and final_assign_manual` (same params; degrade `unless` extended so the other branch does not degrade). s05kr*/s05ks/s05kt
  guards get `and not final_assign_manual`.
- `s05_approval` `pl` / `epic`: `show_when: not s00_run_inputs.rows_derived.0.monitor_only_run` (s05_approval is the only W1-02 card with them).

## How the AMS-entered account reaches the run
Approval amendment (`approval_amendments`): `final_assignee` overlays the run inputs; `dependent_steps` re-runs s00 (reads
`${final_assignee?}`) and transitively s02e → s02f → s04e…; so `s02e.fields.assignee = {name: <account>}`,
`s02f.assignee_written = <account>`, `s04e` turns `{assignee}` in team_comment into `[~<account>]`. Bad pattern / empty → 422 on the card.
`final_assignee_inside` stays only in the amendment trail (audit).

## Tests
- Offline (no DB): new test file 18 passed; test_ams_w1_02_conclusion_approval 48 passed; red on origin/ci: 14/18 of the new
  tests (the 4 that pass on ci are the "other runs unchanged" controls).
- Golden (offline fake engine, run_golden): wf_ams_w1_02.jsonl rc 0, all strict, incl. new
  `data_export_agree_manual_final_assign_sr{061,071,081}_3047` (PL / Epic / labels / Assignee = amended account / comment tag;
  s06kc 0, s06kmc 1) and `conclusion_with_use_case_and_pl_keeps_auto_card_3047`.
- `scripts/pack_lint.py` on the W1 pack: OK (0 findings). `check_pack_versions.py --base origin/ci`: rc 0 (warning only: W1-01 reads
  the changed table without a bump — rows it reads unchanged, as #2068).
- EKS: see below.

## Pre-existing reds
- `test_ams_approval_title_rules.py::test_scan_covers_at_least_35_ams_approval_steps` — red on origin/ci worktree (33 < 35),
  unrelated.

## EKS (scripts/test-eks.sh services/tests -k "w1_02 or 2613 or 3047 or show_when or pack" -o addopts='' -n 4)
- Branch (final): tmp/test-eks/20261210-191239-1564394 — 87 failed, 4461 passed, 18 skipped.
- Baseline origin/ci (cb812741c, clean worktree): tmp/test-eks/20261210-183408-1495108 (in the removed base worktree) — 90 failed.
- Failing-list diff: 1 red only on the branch, `test_ams_2756_sr201_pack.py::test_the_fragment_is_included_and_is_what_the_pack_ships`
  (pins W2 pack_version 0.7.53, pack is 0.7.61) — red on this branch's own base a8c618510 too (checked in a HEAD worktree), fixed on newer ci;
  W2 pack untouched here. 4 baseline reds pass on the branch. ⇒ no net-new failure.
- Approval fingerprints changed (`approval_step_policy.step_fingerprint`): s05_approval (show_when) and s05c (guard). An admin
  policy saved on those steps goes `needs_review` after publish — the admin re-saves once (expected for a changed card).

## Pre-existing reds (all in the baseline list above)
e.g. test_ams_approval_title_rules::test_scan_covers_at_least_35_ams_approval_steps, test_pack_lint_user_text (14), test_s3_w2_pack,
test_s1d_finish, test_ams_2587 [uc_unassigned-M1_to_empty], test_ams_2497 sr_22_1 order mismatch, test_ams_2756_sr201_pack (above).
