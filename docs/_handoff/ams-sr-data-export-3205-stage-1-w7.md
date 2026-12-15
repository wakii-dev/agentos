# ams-sr-data-export #3205 — Stage 1 (W7: T-31 + T-32) done (2026-12-15)

Branch `feat/3205-ams-sr-data-export` (worktree tmp/wt-3205, base origin/ci d7acabd01). Nothing committed.
Option A for email (B 2026-12-15): Inside only (aegis!551), AMS falls back to `monitor_email`, else empty.

## T-31 (R-42, R-43, R-44) ✅ — block `ams_data_export` + 3 finished SR workflows
- `ib_titles`: `titled` / `ranked` / `monitor_titles` carry `email` (`map_value('email', row, '')`).
- `ib_mail`:
  - new input `monitor_email: ${ib_ticket.monitor_email?}`.
  - `body_tpl_b` (new): `**x**` of the TEMPLATE → `\x04x\x05` (regex `\*\*[^*\n]{1,200}\*\*`, so no bold across a line); values strip `\x04` / `\x05`; after escape `\x04`→`<b>`, `\x05`→`</b>`. Subject: `**` stripped.
  - `requester_line` / `confirm_block` (comment) / `ams_line` = name - email - title (code dropped; BOD in title slot; empty parts dropped; AMS email = Inside, else `monitor_email`, else a label that is an email).
  - `link_html` anchor text = escaped `ticket_href` (fallback: the key, unchanged).
  - `mail_body_html`: leading spaces after a newline → `&nbsp;` (indentation shows).
  - Image confirm unchanged (`Ảnh xác nhận đính kèm`, #3206).
- Block ⇄ finished-pack steps checked identical after `{{param}}` substitution (script compare, 0 diffs).

## T-32 (R-45) ✅
- `ams_data_export_chains` 1.4.0 → **1.5.0**: SR-06.1 / 07.1 / 08.1 subject `[Request - Data - ICT|VAC|THUỐC] Hỗ trợ xuất data {export_purpose} - {export_period}`, body = B's layout (`Dear anh/chị,`, «xuất data ICT|VAC|Thuốc sau»). SR-20.1 row unchanged. No new variable.
- Portal values: 3-way merge (#3191) keeps `mail_to` / `mail_cc` (pack unchanged); `mail_subject_template` / `mail_body_template` of the 3 rows are pack-changed ⇒ an older Portal edit of those cells is replaced (merge note). B edits the greeting AFTER deploy.

## Tool contract (D7 of aegis!551)
- `tools/mcp_mock/fixtures/{ict,lc}-employee-title.json`: output schema + description + synthetic `nv-mock-NNNN@mock.example` per row.
- `docs/specs/_tools/dwf_catalog_employee_title.py`: email in both output lines.
- `library-inside.json` NOT changed: the skills declare only `items: array` (no field list) ⇒ no skill bump.

## Versions
pack 1.10.0 → **1.11.0**; wf_ams_sr_06_1 4.0.0 → **5.0.0**; 07_1 / 08_1 3.0.0 → **4.0.0**; mail_result 2.0.0 → **3.0.0**
(reads the changed chains table; dev DB had 4.3.0 / 3.2.0 / 3.2.0 / 2.2.0, so all are above — R-41).
`scripts/check_pack_versions.py --base origin/ci <W7 pack>` ⇒ exit 0. `pack_lint` W7 ⇒ 0 finding.
RAI `docs/governance/rai/ams-w7-data-export.json`: pack_version 1.11.0, signed_at 2026-12-15, revision 8.0, authority
prepared for A to sign on merge (no verbatim owner quote: not seen in this stage).

## Files
packs/ams-w7-data-export.json · authoring/ams-w7-data-export.json · authoring/blocks/ams_data_export.json ·
authoring/fragments/wf_ams_sr_0{6,7,8}_1.json · authoring/fragments/wf_ams_sr_data_export_mail_result.json ·
goldens wf_ams_sr_0{6,7,8}_1.jsonl (subject + confirm_block pins, 14 cases each) · tools/mcp_mock/fixtures/{ict,lc}-employee-title.json ·
docs/specs/_tools/dwf_catalog_employee_title.py · RAI record · spec (R-43, AD-63 = option A; T-31 / T-32 ✅) ·
tests: new test_ams_3205_w7_mail_layout.py (21 cases); pins in test_ams_3133_w7_mail.py, test_ams_3046_mail_layout.py,
test_ams_2613_w7_flow.py, test_ams_2613_golden.py, test_ams_2613_tool_contracts.py, test_s1_w7_pack.py, test_gov_rai_records.py.
`pack_from_template.py --finish/--check` not runnable (workbook not local; W1 overlay `s03r_required_values` finish error, pre-existing) ⇒ finished pack edited in parallel with block/overlay as #3133.

## Tests (EKS, 16 files)
- Branch final `tmp/test-eks/20261215-073528-405675/` (in tmp/wt-3205) ⇒ 881 passed, 31 failed.
- Baseline origin/ci d7acabd01 (worktree tmp/wt-3205-ci) `tmp/test-eks/20261215-072550-389809/` ⇒ 856 passed, 31 failed.
- Failing lists identical (18 tests, 31 ids): new on branch = none, fixed = none. Pre-existing:
  test_ams_2613_w7_flow::{test_lint_user_text_is_clean, test_the_finished_pack_is_the_finish_…} ·
  test_ams_2613_w7_review_fixes::{test_a_refusal_is_no_confirm ×7, test_a_refusal_screenshot_is_no_confirm_image ×4,
  test_the_refusal_is_one_negation_list_times_every_confirm_word} · test_ams_3008_template_text::test_w1_owns_the_only_template_keywords… ·
  test_gov_rai_records::test_cli_default_reads_the_store (W1 «RSA») · test_mcp_mock_catalog::test_every_fixture_tool_is_in_the_catalog ·
  test_s1_w7_pack::test_installs_per_tenant_scope_and_publishes_only_once_bound (+ the rest of the 31 ids are parametrisations of these).

## Open
- T-33 (deploy, E2E mail mock on dev EKS, check the email is not masked by the guard — aegis review note), review, scan, MR: not done here.
- Email stays empty in real runs until aegis!551 merges and is delivered.
