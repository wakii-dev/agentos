# ams-sr-data-export #3133 — Stage 1 (W7: T-17 + T-18) done (2026-12-14)

Branch `fix/3133-ams-sr-data-export` (worktree tmp/wt-3133, base origin/ci 9ad814f7f). Nothing committed.
Spec §Tasks T-17 / T-18 not ticked here (orchestrator owns the spec file). W1 files untouched (other agent).

## T-17 (R-31, AD-50) ✅
- `ams_data_export_chains` 1.3.0 → **1.4.0** (overlay + finished pack): SR-06.1 / 07.1 / 08.1 `mail_body_template`
  `Người confirm:\n{confirm_block}` → `Người confirm: {confirm_block}`. SR-20.1 row unchanged.
  The new version resets To/CC entered on Portal; B accepted re-entering them after deploy (noted in `_comment`).
- Shared block `ib_mail.confirm_block` (block + 3 finished workflows):
  - comment ⇒ `<code> - <name> - <title|BOD>` (no `+ `)
  - image ⇒ exactly `Ảnh xác nhận đính kèm` (no file name; the image is still in `mail_attachments`)
  - else ⇒ `confirm_line` text, no `+ `

## T-18 (R-32, AD-51) ✅
- `ib_mail`: input `description_line` removed; `body_text` no longer appends it; `approval_summary` no longer lists it.
- `ib_template.description_line` is still used by `ib_template.template_line` (fallback), so it is kept.

## Versions
pack 1.7.0 → **1.8.0**; wf_ams_sr_06_1 2.7.0 → **2.8.0**; wf_ams_sr_07_1 / wf_ams_sr_08_1 2.5.0 → **2.6.0**
(fragments: version only + `_comment`). `scripts/check_pack_versions.py --base origin/ci <W7 pack>` ⇒ exit 0.
Warning (not blocking): wf_ams_sr_data_export_mail_result reads the changed chains table without a bump. Its rows are
unchanged for it, so I left it as is. Flag for review.
RAI `docs/governance/rai/ams-w7-data-export.json`: pack_version 1.8.0, signed_at 2026-12-14, authority for #3133
(prepared for A to approve in the MR, signs by merging; no verbatim chat quote, because I did not see the owner's message),
revision 5.0.

## Files
packs/ams-w7-data-export.json · authoring/ams-w7-data-export.json · authoring/blocks/ams_data_export.json ·
authoring/fragments/wf_ams_sr_0{6,7,8}_1.json · goldens wf_ams_sr_0{6,7,8}_1.jsonl (+ `ib_mail.confirm_block` pins:
i_pii_bod_comment `NV-MOCK-2692 - Người Mẫu 2692 - BOD`, k2_tbp_comment_ok `NV-MOCK-2601 - Người Mẫu 2601 - Trưởng phòng Kế toán`,
l_confirm_by_image `Ảnh xác nhận đính kèm`) · tests: new test_ams_3133_w7_mail.py; pins in test_s1_w7_pack.py,
test_ams_2613_w7_flow.py, test_ams_3046_mail_layout.py, test_ams_2613_golden.py (asserts absence), test_ams_3008_template_text.py,
test_gov_rai_records.py (signed_at) · RAI record.
Finished pack edited in parallel with the overlay/block: the finish is not runnable (W1 overlay `s03r_required_values`
error, pre-existing on origin/ci).

## Tests (EKS)
Branch `tmp/test-eks/20261214-035257-3442427/`, 10 files (3133_w7_mail, 2613_golden, 2613_w7_flow, 3047_w7_comments,
3046_mail_layout, 3045_sr201_mail, gov_rai_records, s1_w7_pack, 3008_template_text, 2613_w7_review_fixes) ⇒ **337 passed, 4 failed**.
Baseline origin/ci (worktree tmp/wt-3133-ci) `tmp/test-eks/20261214-035257-3442395/` ⇒ the same 4 reds (pre-existing):
- test_ams_2613_w7_flow::test_lint_user_text_is_clean
- test_ams_2613_w7_flow::test_the_finished_pack_is_the_finish_of_draft_overlay_fragments_and_block (W1 overlay finish error)
- test_gov_rai_records::test_cli_default_reads_the_store (W1 pack lint «RSA»; W7 ok)
- test_s1_w7_pack::test_installs_per_tenant_scope_and_publishes_only_once_bound (publish refused by hook mcp_credential)
New test red on origin/ci: checked offline; the old pack has `description_line`, `+ ` and a two-line template.
