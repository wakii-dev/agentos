# hr-12-bhxh-decrease-resigned v2.3 — Stage 1 · Worker A done (T-21 · R-21..R-23)

> No commit, no push, no deploy. No Postgres on this machine: the PG cases (`pg_store` / `pg_conn`,
> and `self_hosted_llm` for the one install test) run on EKS in the verify stage.

## Harness location (G0)
- **Context**: region + Mã Vùng BHXH now come from the stored HR file by the Inside ward code `wardCode` (R-21).
- **Validation**: unchanged `uploaded_table_intake@1.1.0` checks per sheet; `row_rule_check@1.2.0` reasons.
- One generic op change: `replace_by_table` skips a row blank on BOTH sides (a sheet with two pair tables
  side by side). Nothing in the op knows an address or this use case.

## Files
| File | Change |
|---|---|
| `services/runtime/workforce_seed/packs/hr-bhxh-decrease.json` | 2.2.0 → **2.3.0** (pack, worker, workflow). Steps below. Rate table real. Names. `bhxh_mapping` label/note. `_comment` + a "2026-11-02 v2.3" line. |
| `services/runtime/operations/_replace_by_table.py` | `_blank()` + skip a row whose `from` AND `to` are blank (null / NaN / "" / spaces). One side blank still fails loud as before. Docstring updated. |
| `services/tests/test_derive_replace_by_table.py` | + `test_a_row_blank_on_both_sides_is_not_a_pair` (DataFrame + records; one-side-blank still raises). |
| `services/tests/fixtures/workflow_golden/files/hr12-bhxh-mapping-synthetic.xlsx` | Rebuilt with openpyxl: 3 sheets `Mã Vùng BHXH` / `Chức danh` / `Mapping tỉnh`, same headers as `Mapping-HR-12-chuan.xlsx` (header row 1). All rows FAKE. |
| `services/tests/fixtures/workflow_golden/wf_hr_bhxh_decrease.jsonl`, `…_broken.jsonl` | Expected rows per ward code; new reasons; `_comment` v2.3. Broken still 1 case. |
| `services/tests/test_hr_bhxh_decrease_pack.py` | Updated to v2.3 (762 lines, budget 800). New / changed tests below. |
| `services/tests/test_wf_readiness.py` | HR-12 gap test: no `table` gap left (rate table is `real`); template + mapping file gaps still expected. |
| `services/tests/fixtures/intent_golden/factory_scenario.json` | Regenerated (`python -m services.runtime.ai.eval.intent_golden_run --refresh-factory-scenario`): only the `wf_hr_bhxh_decrease` name + description changed. |
| `docs/integrations/mcp-tool-contracts.html` | Regenerated (`docs/integrations/_tools/build_mcp_tool_contracts.py`): 3 lines (worker + workflow name). |

Not touched: `tools/mcp_mock/fixtures/lc-inside-hr.json`, `docs/specs/*`, `docs/guide/*`.

## Final step list
| id | skill@version | key params / bindings |
|---|---|---|
| `s01_list_resigned` | mcp_lc_inside_hr_get_resigned_employees@1.0.0 | unchanged |
| `s02m_ward_region_table` (was `s02m_store_region_table`) | uploaded_table_intake@1.1.0 | `file: ${bhxh_mapping?}`; sheet `Mã Vùng BHXH`; required `[wardCode, Mã Vùng BHXH, Vùng BHXH]`; text `[wardCode, Mã Vùng BHXH]`; unique `wardCode` |
| `s02j_job_title_table` | uploaded_table_intake@1.1.0 | sheet `Chức danh` (columns as before) |
| `s02t_address_table` | uploaded_table_intake@1.1.0 | sheet `Mapping tỉnh`; required `[Tỉnh trên Inside, Tên Tỉnh mới, Phường trên inside, Phường mapping]`; no `unique_key` (only one key is possible; `replace_by_table` already fails on one `from` with two `to`) |
| `s02a_job_title` | table_lookup@1.0.0 | unchanged |
| `s02b_rate_code` | table_lookup@1.0.0 | `${table.hr_bhxh_insurance_rate_codes}` |
| `s03_ward_region` (was `s03_store_region`) | table_lookup@1.0.0 | `wardCode` ↔ `wardCode`; reference `${s02m_ward_region_table.rows}` |
| `s04_address` | column_derive@1.1.0 | 2× `replace_by_table` on `replacements`: `shopOrganAddress` → `dia_chi_theo_tinh` (`Tỉnh trên Inside`→`Tên Tỉnh mới`), then `dia_chi_theo_tinh` → `noi_lam_viec` (`Phường trên inside`→`Phường mapping`) |
| `s05_derive` | column_derive@1.0.1 | `vung_bhxh = col['Vùng BHXH']`; `chuc_danh` formula unchanged |
| `s06_check` | row_rule_check@1.2.0 | `ty_le_ngoai_danh_muc` reason → `Tỷ lệ đóng chưa xác định được`; `khong_tra_duoc_ma_kho` → `khong_tra_duoc_ma_phuong` (`Mã Vùng BHXH` == ""; reason `Không tra được mã phường trong bảng vùng bảo hiểm`) |
| `s06b_ward_note` (was `s06b_store_note`) | column_derive@1.0.1 | `text_replace(ghi_chu, '…mã phường trong…', 'Không tra được mã phường ' & ('(trống)' if is_null(wardCode) or wardCode == '' else wardCode) & ' trong bảng vùng bảo hiểm')` (existing functions only) |
| `s07_select` | template_columns_select@1.0.1 | `ma_vung` ← `Mã Vùng BHXH` (17 fields) |
| `s08_fill` | template_report_fill@1.1.0 | unchanged |
| `s09_approval` | approval (hr.approver) | summary starts "Giảm BHXH do nghỉ việc, …" |

Rate table `hr_bhxh_insurance_rate_codes`: `provenance: real`, version `1.1.0`, rows `32PT`→32, `05PT`→0.5, `5PT`→0.5,
description without "SYNTHETIC". Trigger still `chat` only. `bhxh_mapping` still `provenance: synthetic` (T-17).

## Autonomous decisions (for the orchestrator to record in the spec §Design)
1. **Worker persona name** (asked, coordinator answered "A"): `workflows[].name` = `definition.name` =
   **`HR-12a - Giảm BHXH do nghỉ việc`**; `worker.display_name` = **`An Giảm BHXH Nghỉ Việc`**, because the shared
   persona rule `services/runtime/workers/persona_name.py::validate_persona_name` ("An " + 1..6 capitalised words)
   rejects "HR-12a - …" and `load_pack` fails. That file was not changed. `worker.description` starts with
   "Giảm BHXH do nghỉ việc" and has no "(D02-LT)". Pinned by `test_the_name_is_hr_12a_and_the_technical_ids_are_unchanged`.
2. **Intermediate column `dia_chi_theo_tinh`** in `s04_address`: `derive_column` refuses two derivations with the
   same output name, so the province pass writes `dia_chi_theo_tinh` and the ward pass writes `noi_lam_viec`.
   `s07_select` does not keep the intermediate column.
3. **No `unique_key` on `Mapping tỉnh`**: the intake takes one key column, and the sheet holds two tables.
   A conflicting duplicate already fails loud in `replace_by_table`.
4. Steps renamed `s02m_ward_region_table`, `s03_ward_region`, `s06b_ward_note` (the meaning changed). Check
   `khong_tra_duoc_ma_kho` renamed `khong_tra_duoc_ma_phuong`.

## Synthetic workbook (no HR row)
- `Mã Vùng BHXH` (9 headers as the HR file): wardCodes `99901` (Excel NUMBER), `"99902"`, `"99903"`, `"09990"`
  (text, leading zero), `99904` (number); Mã Vùng BHXH `9900000N` mixed number/text; `Vùng 1..4`; place names "Mock".
  No `99999`. Checked against the real file (codes only, nothing printed or copied): 0 of these wardCodes and no
  `99…` Mã Vùng BHXH exist there.
- `Chức danh`: `00991`, `00992`, `09901` (same as v2.2).
- `Mapping tỉnh`: A–B 5 province pairs (Cần Thơ, Đà Nẵng, Hà Nội, Hải Phòng, Tỉnh Mock Cũ), C empty (no header),
  D–E 7 ward pairs (Phường Hoà Bình, Xã Chiêm Hoá + Mock ones). Rows 7–8 have only D–E, like the HR file.

## Golden (both tenants strict 1.0; broken exits 1)
- 99901 ⇒ Vùng 1 / 99000001, 99902 ⇒ Vùng 2, 99903 ⇒ Vùng 3 (BO PB-MOCK-01 rows 0217 and 0232 by their ward).
- 0219 (ward 99999) ⇒ `Không tra được mã phường 99999 trong bảng vùng bảo hiểm`, AI empty, G without region.
- 0216 (BO, ward `''`) ⇒ `Không tra được mã phường (trống) trong bảng vùng bảo hiểm`, AI empty, G without region.
- 0218 (`99PT`) ⇒ AB empty + `Tỷ lệ đóng chưa xác định được`. 0213 (`05PT`) ⇒ GL.
- Behaviour change vs v2.2 caused by the mock's ward codes: 0215 and 0231 are now Vùng 1 (ward 99901), 0216 is now
  a flagged row (6 flagged rows of 10 instead of 5).

New / changed tests in `test_hr_bhxh_decrease_pack.py`: `test_the_name_is_hr_12a_and_the_technical_ids_are_unchanged`,
`test_a_ward_missing_from_the_sheet_is_a_reason_for_fo_and_bo_alike` (99903 removed from the sheet),
`test_the_region_follows_the_ward_code_not_the_store`, `test_the_address_follows_the_hr_sheet_not_code` (province
added in a free A–B row + a ward pair appended), `test_a_mapped_rate_outside_32_and_0_5_is_a_reason_not_a_blank_plan`
(new reason; unmapped code; 5PT = 05PT = 0,5), `test_number_codes_of_the_sheet_are_read_as_text_and_codes_keep_their_zeros`,
`test_a_missing_column_stops_the_run_naming_the_sheet_and_the_column` (×6 incl. wardCode, Tên Tỉnh mới, Phường mapping),
`test_a_duplicated_ward_code_stops_the_run_naming_the_value`,
`test_a_pair_blank_on_one_side_of_the_province_sheet_stops_the_address_step`, fixture-shape test rewritten.

Red-when-reverted check: with `_replace_by_table.py` at HEAD, `test_derive_replace_by_table.py` + the golden test
give **3 failed** (the blank province rows of `Mapping tỉnh` fail the run). Restored afterwards.

## Exit gate results (this machine)
```
$ .venv/bin/python -m pytest --noconftest -q -p no:cacheprovider -o addopts='' \
    services/tests/test_hr_bhxh_decrease_pack.py services/tests/test_wf_readiness.py \
    services/tests/test_derive_replace_by_table.py services/tests/test_mcp_tool_contracts_doc.py \
    services/tests/test_mcp_catalog_aegis.py services/tests/test_dwf_pack_lint.py services/tests/test_pack_sync_plan.py
196 passed, 17 errors in 17.29s
```
- 0 failed. The 17 errors are all missing conftest fixtures: `pg_conn` (11), `pg_store` (5), and
  `self_hosted_llm` (1, `test_installs_in_both_tenants_and_publishes_without_an_owner_credential`, which also needs `pg_store`).
- Golden: `[score] PASS decision_strict=1.0` for fptshop and long_chau; broken: `[score] FAIL decision_strict=0.0` (exit 1).
- Also green: `test_intent_router_golden.py`, `test_stored_data_inputs.py`, `test_uploaded_table_intake_sheet.py`,
  `test_workflow_golden_fakes.py` (36 passed, 5 PG errors).
- `ruff check` (4 changed .py): **All checks passed!** The venv has no ruff; it was run with `uvx ruff` and the repo `pyproject.toml`.
- `bash scripts/secret-scan.sh` on the 10 changed files: BLOCK=0 WARN=0 INFO=1 (existing dev DSN placeholder in
  test_wf_readiness.py:710), **CLEAN**. The unzipped xlsx XML (sharedStrings + sheets): BLOCK=0 WARN=0 INFO=0, CLEAN.

## Open for orchestrator / B
1. Record decision 1 (persona name) in spec §Design. Worker B's spec text may say the worker's display name is "HR-12a …";
   that needs correcting.
2. Docs that still name the old step ids / sheet names are owned by Worker B (`docs/specs`, `docs/guide`). A grep outside `docs/`
   finds none.
3. On CI with the real file, check: a FO and a BO row get AI + ", Vùng N"; `90105` (OQ-17) gives the ward reason.
