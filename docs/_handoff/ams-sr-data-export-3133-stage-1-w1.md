# ams-sr-data-export #3133 — Stage 1 (W1: T-15 + T-16) done (2026-12-14)

Branch `fix/3133-ams-sr-data-export` (worktree tmp/wt-3133, base origin/ci 9ad814f7f). Nothing committed.
W7 files untouched (other agent). Spec §Tasks not ticked here (orchestrator owns the spec).

## T-15 (R-29, AD-48) ✅ — W1-02 Epic on the W7 mail-result hand-off
Root: hand-off passes `epic: ""`; `${epic || s00_run_inputs.rows_derived.0.uc_epic || ''}` keeps '' (`||` skips only None).
Finished pack `wf_ams_w1_02`:
- `s00_run_inputs.inputs.rows[0]` + `"epic": "${epic?}"`
- new derivation after `uc_epic`: `epic_in` = `cell_text(map_value('epic', col, '')) or col['uc_epic']`
- `s02e_transform` input `epic` = `${s00_run_inputs.rows_derived.0.epic_in || ''}`

## T-16 (R-30, AD-49) ✅ — export_period pattern (SR-06.1 / 07.1 / 08.1, same string, 150 chars ≤ 200)
`\d\d?/\d{1,4}|\b(thang\s*|tuan\s*|t)\d\d?\b|\b(quy\s*|q)[1-4]\b|\bnam\s*20\d\d\b|thoi\s*gian\s*can\s*xuat[ \t]*:[ \t]*[^\s:]|\bden +het +\d\d?/\d\d?\b`
New: 01/12, 1/12, 12/2026, T12, t12, tháng 12, tháng 12/2026. Every old PERIODS case of test_ams_2937 still passes;
negatives (no time, «Thời gian cần xuất:», «T-shirt», «đơn 12 sản phẩm») still missing.

## Versions
ams_required_fields 1.48.0 → 1.49.0; wf_ams_w1_01 1.141.0 → 1.142.0; wf_ams_w1_02 1.73.1 → 1.74.0 (finished + overlay).
`_comment` #3133 in finished pack + overlay. `scripts/check_pack_versions.py --base origin/ci <W1 pack + overlay>` ⇒ exit 0.

## Files
packs/ams-w1-ticket-coordination.json · authoring/ams-w1-ticket-coordination.json ·
new services/tests/test_ams_3133_w1_02_epic.py (44 cases) · pins: test_ams_2377_sr2401_standard.py (1.49.0 / 1.142.0),
test_ams_2960_inc061_image_type.py (wf_ams_w1_01 1.142.0). W1-02 golden not changed (no case pins epic on an empty hand-off).

## Tests (EKS, 7 files)
Branch `tmp/test-eks/20261214-040719-3468081/` ⇒ 292 passed, 6 failed, 1 xfailed.
Baseline origin/ci + new test `tmp/wt-3133-ci/tmp/test-eks/20261214-040400-3463573/` (worktree removed) ⇒ 266 passed, 32 failed:
the new test red 26/44 on origin/ci; the other 6 identical to the branch (pre-existing):
- test_ams_3047_w1_02_final_assign::test_versions, test_ams_w1_02_conclusion_approval::test_conclusion_card_title (pin 1.73.0, ci 1.73.1)
- test_ams_2960_inc061_image_type::test_required_fields_table_version_bumped (pin 1.46.0)
- test_s1_w1_pack: only_lint_finding_is_the_rai_checklist, monitor_and_field_tables_are_data_usernames_only (SR-03.1), golden_passes_offline[wf_ams_w1_01]
Note: two test-eks.sh runs started in the same second collide on the image tag `dirty-<epoch>`; run baselines sequentially.
