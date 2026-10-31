# hr-12-bhxh-decrease-resigned v2.1 — Stage 2 done (Agent D, T-15: R-15, R-16, R-17, R-18 + wiring R-11)

> Orchestrator: `docs/_handoff/hr-12-bhxh-decrease-resigned-v21.md` · Reads: stage-1a/1b/1c-done · Not committed.
> PG: **not run** (no Postgres on this machine) — the PG test of the pack file runs in stage 3 (`scripts/test-eks.sh`).

## Harness placement
Context (pack tables = HR data: job titles by code, store → Mã QH/vùng, address pairs) + Validation (row checks,
reason in AJ) + Orchestration (step DAG). No code changed; only pack data, mock data, golden, test.

## Files changed (mine only)
| File | Change |
|---|---|
| `services/runtime/workforce_seed/packs/hr-bhxh-decrease.json` | pack_version / worker.version / workflow.version 1.0.0 → **2.1.0**; 4 tables (v2.1); steps s02a…s04b replaced; s06 rules; new s06b; s07 input; s08 sheet; `bhxh_template` `stored: true` + `accept: .xlsx`; `_comment` / description updated |
| `tools/mcp_mock/fixtures/lc-inside-hr.json` | synthetic edits only in `fixture_overrides` (default fixture untouched ⇒ MCP docs unchanged): jobCode `JOB-MOCK-01` → `00992`; 0213 jobCode `00991` + jobName "Điều dưỡng Mock Tên Khác"; 0215 jobCode `JOB-MOCK-98`; addresses with Mapping-tỉnh phrases on Mock streets; BO rows get an office address; `_comment[1]` |
| `services/tests/fixtures/workflow_golden/wf_hr_bhxh_decrease.jsonl` | `mock_servers` → `lc-inside-hr` (own Service URL), `calls.lc-inside-hr.getResignedEmployees`, evidence `lc-inside-hr.getResignedEmployees`, records per v2.1 rules, `_comment` |
| `services/tests/fixtures/workflow_golden/wf_hr_bhxh_decrease_broken.jsonl` | same keys + `_comment` (still exits 1) |
| `services/tests/fixtures/workflow_golden/files/d02lt-decrease-marked-template.xlsx` | sheet renamed "Giảm - BHXH" → **"Giảm BHXH"** (openpyxl load → rename → save, same tool that made it; header rows 1–6 + marker row 7 unchanged, DV `AB7` kept, no data) |
| `services/tests/test_hr_bhxh_decrease_pack.py` | rewritten for v2.1 (474 LOC, budget 800) |

No MCP doc regeneration needed: `test_mcp_tool_contracts_doc` + `test_mcp_requirements_doc` pass offline (the docs read the default fixture + s01, both unchanged).

## Final step list
| id | title | skill@version | key params |
|---|---|---|---|
| s01_list_resigned | Lấy người nghỉ việc trong kỳ từ Inside | mcp_lc_inside_hr_get_resigned_employees@1.0.0 | `from_date`/`to_date` (stage 1a, unchanged) |
| s02a_job_title | Tra chức danh khai BHXH theo mã chức danh | table_lookup@1.0.0 | rows `${s01_list_resigned.data}`, reference `${table.hr_bhxh_job_title_map}`, `left_on [jobCode]` → `right_on [job_code]` |
| s02b_rate_code | Giải mã tỷ lệ đóng | table_lookup@1.0.0 | unchanged (`socialInsuranceRate` → `rate_code`) |
| s03_store_region | Tra Mã QH và vùng BHXH theo mã kho (FO và BO) | table_lookup@1.0.0 | rows `${s02b_rate_code.rows_mapped}`, reference `${table.hr_bhxh_store_region}`, `shopOrganCode` → `store_code` |
| s04_address | Chuẩn hoá địa chỉ nơi làm việc theo bảng | **column_derive@1.1.0** | inputs `rows ${s03_store_region.rows_mapped}`, `replacements ${table.hr_bhxh_address_normalize}`; derivation `{"op":"replace_by_table","as":"noi_lam_viec","column":"shopOrganAddress","table":"replacements","from":"from_text","to":"to_text"}` |
| s05_derive | Tính các cột vàng D02-LT | column_derive@1.0.1 | rows `${s04_address.rows_derived}`; `chuc_danh = (bhxh_title if not_null(bhxh_title) else jobName) & (', ' & vung_bhxh if not_null(vung_bhxh) else '')`; Z/AA/AD/D/E/AB/AG unchanged; `ma_vung` source = `maqh` (s07) |
| s06_check | Kiểm từng dòng, ghi lý do lỗi vào cột Ghi chú | row_rule_check@1.2.0 | `reason_column: ghi_chu`; rules: thieu_so_so_bhxh, thieu_muc_luong, thieu_cccd, thieu_ngay_sinh, ty_le_ngoai_danh_muc, **khong_tra_duoc_ma_kho** (`maqh == ""` ⇒ "Không tra được mã kho trong bảng vùng bảo hiểm"), ngay_nghi_khong_doc_duoc. Dropped: khong_tra_duoc_ma_vung, bo_khong_tra_duoc_noi_lam_viec |
| s06b_store_note (new) | Ghi mã kho không tra được vào lý do lỗi | column_derive@1.0.1 | rows `${s06_check.checked}`; `ghi_chu = text_replace(ghi_chu, 'Không tra được mã kho trong bảng vùng bảo hiểm', 'Không tra được mã kho ' & shopOrganCode & ' trong bảng vùng bảo hiểm')` |
| s07_select | Chọn đúng các trường đánh dấu của mẫu D02-LT | template_columns_select@1.0.1 | rows `${s06b_store_note.rows_derived}`; same 17 columns (16 yellow + AJ), AC absent (R-18) |
| s08_fill | Điền D02-LT vào file mẫu của HR (ô đánh dấu) | template_report_fill@1.1.0 | `template_input bhxh_template`, **`sheet "Giảm BHXH"`**, `mode marker` |
| s09_approval | HR duyệt file D02-LT | approval `hr.approver` | unchanged, depends on s08_fill |

Why s06b (autonomous decision): `row_rule_check` reasons are fixed text (`_detect_partition.partition`, no templating) and
`shopOrganCode` is not an output column, so without s06b HR could not tell which store to add. s06b rewrites only that
one reason, in data, with existing ops (no code change). If B prefers a fixed reason, drop s06b and point s07 back at
`${s06_check.checked}`.

Workflow input `bhxh_template` (1c contract): `{"name","provenance":"synthetic","owner","type":"file","required":true,"stored":true,"accept":".xlsx","advanced":false,"label":"File mẫu D02-LT đã đánh dấu (sheet Giảm BHXH)","note"}`. `provenance: synthetic` kept on purpose (readiness reports the template gap until HR saves the real one).

## Tables
| name | columns | rows | provenance |
|---|---|---|---|
| hr_bhxh_job_title_map @2.0.0 | job_code, job_name, bhxh_title | 20, from sheet "Mapping chức danh" (codes as text, leading zeros, e.g. "00791"; source strings already NFC + trimmed, checked) | real (job titles) |
| hr_bhxh_insurance_rate_codes @1.0.0 | rate_code, ty_le | 2 (32PT, 05PT), unchanged | synthetic (OQ-2) |
| hr_bhxh_store_region @1.0.0 (new) | store_code, maqh, vung_bhxh | 10 synthetic (SHOP-MOCK-11…18/20/21/31, PB-MOCK-01; `MQH-MOCK-0x`; "Vùng 1"…"Vùng 4"); SHOP-MOCK-19 left out on purpose. Real 3,321 rows NOT read into the repo; description points at `POST /admin/pack-tables/hr_bhxh_store_region/versions` (OQ-12), store_code as text | synthetic |
| hr_bhxh_address_normalize @1.0.0 (new) | from_text, to_text | **17** from sheet "Mapping tỉnh": 4 provinces (Cần Thơ, Đà Nẵng, Hà Nội, Hải Phòng → "Thành phố …") + 13 wards/communes (Hoà→Hòa, Thuỷ→Thủy, M’Drắk→M'Drắk) | real (place names) |
Removed: `hr_bhxh_bo_workplace`, `hr_bhxh_ward_region`.

## Golden cases (`wf_hr_bhxh_decrease.jsonl`, all synthetic)
| case | covers |
|---|---|
| hbd_month_rules_and_error_rows (2026-08-31…09-29, 10 rows) | job code in table (00992; 0213 code 00991 with a different Inside name ⇒ map title), code not in table ⇒ Inside name kept, no reason (0212 JOB-MOCK-99; 0215 JOB-MOCK-98 whose NAME is in the table); store in table for FO + BO (PB-MOCK-01 ⇒ "…, Vùng 3", MQH-MOCK-03); SHOP-MOCK-19 not in table ⇒ row kept, AI null, no region, AJ "Không tra được mã kho SHOP-MOCK-19 trong bảng vùng bảo hiểm"; address pairs (Cần Thơ, Hải Phòng, Hà Nội, Phường Hoà Bình, Xã Chiêm Hoá), already-new "Thành phố Đà Nẵng" kept, "Toà" not touched; GH/GL/99PT; empty book no, null salary, null CCCD + empty DOB; month boundary 31/08 ⇒ 01/09 |
| hbd_lastday_30_09_is_period_10 | 30/09 ⇒ kỳ 10 |
| hbd_year_boundary_bo_workplace | 31/12/2026 ⇒ 01/01/2027, BO through the store table |
| hbd_rejected_by_hr | approval rejected |
| broken_hbd_month_expects_no_error_row (`_broken`) | must exit 1 |
Every value was checked by hand against the v2.1 rules before it was written.

## Tests (`test_hr_bhxh_decrease_pack.py`)
New: `test_the_store_region_table_in_the_repo_is_synthetic_only`, `test_the_address_pairs_are_the_hr_sheet_and_every_pair_changes_text`,
`test_the_template_is_a_stored_input_with_a_header_on_the_real_sheet_name`, `test_the_job_title_is_keyed_by_code_and_an_unknown_code_keeps_the_inside_name`,
`test_a_store_missing_from_the_table_is_a_reason_for_fo_and_bo_alike`, `test_the_address_follows_the_pairs_table_not_code`.
Changed: STEPS, pack_version 2.1.0, SHEET, `test_the_reference_tables_line_up_with_the_mock_contract` (v2.1 tables, mock keys in / not in),
`test_the_selected_fields_are_exactly_the_template_markers` (s06b → s07, AC absent, 17 fields), `test_every_flagged_row_stays_in_the_filled_file_with_its_reason` (G, L, AC, store reason).
Removed: `test_bo_workplace_falls_back_to_the_region_then_to_a_reason` (rule gone in v2.1).

## Checks run (output)
- `.venv/bin/ruff check services/tests/test_hr_bhxh_decrease_pack.py` → All checks passed!
- `python3 -m json.tool` pack + lc-inside-hr.json → ok; both `.jsonl` parse line by line → ok
- `bash scripts/secret-scan.sh <6 files>` → `BLOCK=0 WARN=0 INFO=0 CLEAN`
- `.venv/bin/python -m pytest --noconftest -q services/tests/test_hr_bhxh_decrease_pack.py` → **24 passed, 1 error** (the error = `test_installs_in_both_tenants_and_publishes_without_an_owner_credential`, needs PG/conftest fixtures — expected). Includes `test_the_golden_passes_every_r8_gate_in_both_tenants[fptshop]` and `[long_chau]` → PASS (decision_strict 1.0, evidence 1.0, writes 0, pii 0); broken → exit 1.
- `scripts/pack_lint.py packs/hr-bhxh-decrease.json` → only the existing `[rai]` finding (A signs).
- Neighbours offline (`--noconftest`): test_mcp_catalog_aegis, test_mcp_mock_contract, test_mcp_mock_catalog, test_mcp_tool_contracts_doc, test_mcp_requirements_doc, test_mcp_conformance_checker, test_workflow_golden_run, test_wf_readiness → 943 passed, 17 PG-fixture errors, **1 failed (see open issue 1)**; test_dwf_pack_lint 40, test_intent_golden_fixture 34, test_mcp_mock_multi_server 23 (+8 skip), test_pack_sync_plan 16, test_workforce_seed_pack 11 passed (rest PG errors).

## Open issues (for orchestrator)
1. **Red test outside my file list:** `services/tests/test_wf_readiness.py:512-513` still expects synthetic tables
   `{"hr_bhxh_insurance_rate_codes", "hr_bhxh_bo_workplace", "hr_bhxh_ward_region"}` → change to
   `{"hr_bhxh_insurance_rate_codes", "hr_bhxh_store_region"}` (docstring "3 synthetic" → "2"); optionally also assert
   `hr_bhxh_address_normalize` is `ok`, like the job-title map.
2. **"Hồ Chí Minh" pair left out (17 of 18 rows).** The pack-table guard `pack_tables.person_like` (the redactor's
   Vietnamese-name recogniser) refuses "Hồ Chí Minh" and "Thành phố Hồ Chí Minh" as a person name, so the pack would not
   install. The admin table-version route probably applies the same check (not verified). Generic fix outside my files:
   add the place to the non-PII gazetteer `services/runtime/ai/redactor_non_pii_entities.json` (whole-span, ≥ MIN_ENTITY_WORDS),
   then add the pair back to the table at version 1.1.0. Until then, "… Hồ Chí Minh" addresses keep the Inside text
   (nothing is lost, it just isn't expanded). The stage-1b idempotency rule covers the pair once it is allowed.
3. s06b is an autonomous decision (see above). B may prefer a fixed reason.
4. An empty `shopOrganAddress` gives an empty L with no reason: v2.1 dropped the BO-workplace rule and the spec adds no
   other rule. Ask B whether "Thiếu địa chỉ nơi làm việc" should be a check.
5. Real CI data (spec §v2.1): `wardCode` is no longer used anywhere; real `socialInsuranceRate = "0PT"` / `positionSalary = null`
   become error rows (99PT-style + missing salary), which is correct until OQ-2 / OQ-3 close. Inside CI addresses use the old
   boundaries ("P. …, Q. 3, TP. Hồ Chí Minh"), and "Mapping tỉnh" does not map old wards to new ones (OQ-13).
6. Spec text to sync (orchestrator's file): §Design table of steps (s02a…s06b list above, s06b new), sheet name in the
   marker contract snippet ("Giảm - BHXH" → "Giảm BHXH"), R-17 note about the HCM pair, §Tasks T-15 status.
7. PG test `test_installs_in_both_tenants_and_publishes_without_an_owner_credential` + `test_hr_bhxh_decrease_pack.py` as a
   whole, plus `test_wf_readiness.py`, must run on EKS (stage 3). A tenant that already has `hr_bhxh_job_title_map@1.0.0` (not checked on CI)
   (name-keyed) gets `@2.0.0`, so the version moves forward (no "older version" refusal). Removed tables stay
   installed and unused (seed has no table removal).
