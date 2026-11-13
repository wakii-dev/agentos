# hr-12-bhxh-decrease-resigned v2.2 — Stage 2 · Agent F done (T-20 · R-19)

> No commit. No Postgres on this machine. The PG cases (`pg_store` / `pg_conn`) run on EKS in the verify stage.

## Where this sits in the harness (§0)
- **Context**: the three HR mapping sheets are now read from the stored input `bhxh_mapping` instead of pack tables.
- **Validation**: `uploaded_table_intake@1.1.0` checks each sheet before any lookup (required columns, text columns, unique key).
- **Orchestration**: no schedule trigger.
- Pack DATA only. No production code changed in this stage.

## Files
| File | Change |
|---|---|
| `services/runtime/workforce_seed/packs/hr-bhxh-decrease.json` | Pack, worker and workflow 2.1.0 → **2.2.0**. New input `bhxh_mapping`. Three intake steps added. s02a / s03 / s04 / s05 / s06 / s07 rewired. 3 tables removed. `schedule` trigger removed (`chat` only). `from_date`/`to_date` notes no longer mention the schedule. Description and `_comment` updated. |
| `services/tests/fixtures/workflow_golden/files/hr12-bhxh-mapping-synthetic.xlsx` | NEW. SYNTHETIC workbook with the same 4 sheet names and the same header row 1 as the HR file. |
| `services/tests/fixtures/workflow_golden/wf_hr_bhxh_decrease.jsonl`, `…_broken.jsonl` | Every case gains `"bhxh_mapping": {"fixture_file": "hr12-bhxh-mapping-synthetic.xlsx"}`. `ma_vung` changes from `MQH-MOCK-0N` to `"9900000N"` (reason: the sheet stores Mã QH as an Excel number, the way the HR file does, and it is read as text). `_comment` updated to v2.2. |
| `services/tests/test_hr_bhxh_decrease_pack.py` | Updated, and new tests added (below). |
| `services/tests/test_wf_readiness.py` | HR-12 gap test: the only table gap left is `hr_bhxh_insurance_rate_codes`, and a new `file/business/missing/bhxh_mapping` gap is expected. The input is `provenance: synthetic`, same as `bhxh_template`: the repo file is fake, and HR must save the real one. |
| `docs/guide/user-guide.html` (callout `#workflow-stored-data-file`), `docs/guide/agentops-user-guide.html` (note `#s5-stored-data-file`) | Added after the v2.1 stored-template section. Covers what the file contains (3 sheets and their columns), saving it once on `/workflows/:id/detail`, saving a new version when HR changes it, codes compared as text, the run stopping and naming sheet + column / the duplicated value, the dated region header, and manual runs only. |

`tools/mcp_mock/fixtures/lc-inside-hr.json` was **not** changed. Adding a fixture override would break `test_mcp_catalog_aegis.py`, which pins the 3 override keys and is outside my file list. The mock's store codes stay `SHOP-MOCK-*`. The Excel-number → text proof is therefore done on Mã QH end-to-end and on extra integer store codes 99011/99012 at the intake level (see Golden).

## Inputs (`definition.inputs`)
`from_date`, `to_date` (string, required) · `bhxh_template` (file, required, stored, synthetic) · **`bhxh_mapping`**:

```json
{"name": "bhxh_mapping", "provenance": "synthetic", "owner": "HR QHLĐ", "type": "file",
 "required": true, "stored": true, "accept": ".xlsx", "advanced": false,
 "label": "File quy đổi BHXH (mã kho, chức danh, tỉnh/phường)", "note": "…3 sheet + cột…"}
```

## Final step list
| id | skill@version | key params / bindings |
|---|---|---|
| `s01_list_resigned` | mcp_lc_inside_hr_get_resigned_employees@1.0.0 | unchanged |
| `s02m_store_region_table` | uploaded_table_intake@1.1.0 | `file: ${bhxh_mapping?}`; sheet `Mapping vùng bảo hiểm`; required `[Mã kho, Mã QH, Vùng BHXH -HongVTX check 29/10/2026]`; text `[Mã kho, Mã QH]`; unique `Mã kho`; deps [] |
| `s02j_job_title_table` | uploaded_table_intake@1.1.0 | sheet `Mapping chức danh`; required `[Mã chức danh, Chức danh chuyển đổi]`; text `[Mã chức danh]`; unique `Mã chức danh` |
| `s02t_address_table` | uploaded_table_intake@1.1.0 | sheet `Mapping tỉnh`; required `[Chữ trên Inside, Chữ chuẩn BHXH]`; unique `Chữ trên Inside` |
| `s02a_job_title` | table_lookup@1.0.0 | `reference: ${s02j_job_title_table.rows}`; `jobCode` ↔ `Mã chức danh`; deps + s02j |
| `s02b_rate_code` | table_lookup@1.0.0 | `${table.hr_bhxh_insurance_rate_codes}` (unchanged) |
| `s03_store_region` | table_lookup@1.0.0 | `reference: ${s02m_store_region_table.rows}`; `shopOrganCode` ↔ `Mã kho`; deps + s02m |
| `s04_address` | column_derive@1.1.0 | `replacements: ${s02t_address_table.rows}`; replace_by_table from `Chữ trên Inside` to `Chữ chuẩn BHXH`; deps + s02t |
| `s05_derive` | column_derive@1.0.1 | NEW first derivation `vung_bhxh = col['Vùng BHXH -HongVTX check 29/10/2026']`; `chuc_danh = (col['Chức danh chuyển đổi'] if not_null(…) else jobName) & (', ' & vung_bhxh if not_null(vung_bhxh) else '')` |
| `s06_check` | row_rule_check@1.2.0 | `khong_tra_duoc_ma_kho` checks column `Mã QH` == "" |
| `s06b_store_note` | column_derive@1.0.1 | unchanged |
| `s07_select` | template_columns_select@1.0.1 | `ma_vung` ← field `Mã QH` (17 fields unchanged) |
| `s08_fill` | template_report_fill@1.1.0 | unchanged |
| `s09_approval` | approval (hr.approver) | unchanged |

**Removed tables:** `hr_bhxh_job_title_map`, `hr_bhxh_store_region`, `hr_bhxh_address_normalize`. **Kept:** `hr_bhxh_insurance_rate_codes` (synthetic, OQ-2).

## Golden
- **Synthetic workbook:**
  - `Mapping vùng bảo hiểm` has 12 rows: the 10 `SHOP-MOCK-*`/`PB-MOCK-01` codes the mock returns, minus `SHOP-MOCK-19` (still the missing-store case), plus the Excel integers 99011 and 99012. Mã QH values are the Excel integers 99000001…99000004, and every region value matches `Vùng N`.
  - `Mapping chức danh` has the text codes 00991, 00992 and 09901. The 0213 name differs from the sheet name, so the code wins. JOB-MOCK-98/99 are absent, so the Inside name is kept.
  - `Mapping tỉnh` has 8 pairs, including Đà Nẵng: "Thành phố Đà Nẵng" is already normalised and stays unchanged.
  - `Xã - vùng (HR xem lại)` has a header and one fake row; no step reads it.
- **Real-file overlap** (script run against the HR file, counts only):
  - Mã kho: 0
  - Mã QH: 0
  - Tên kho: 0
  - Địa chỉ: 0
  - Mã chức danh: 2 (00991, 00992 — already in the mock and committed in v2.1; job codes, not personal data)
  - Chữ trên Inside: 7 (public place names, committed in v2.1)
- **Cases:** all 4 existing cases (month rules and error rows, 30/09 → period 10, year boundary BO, rejected) still pass with the `ma_vung` text change. The broken golden is still 1 case and still exits 1.
- **Missing-column case:** no new golden case, because it would need a second tracked xlsx outside my file list. It is covered in pytest instead: an edited copy of the workbook is run through the golden, and the run fails at the intake step with `s08_fill` never reached and the error naming the sheet and column. If B wants it in the kind golden too, add `files/hr12-bhxh-mapping-synthetic-missing-column.xlsx` and a `kind: blocked` case (`run.status: failed`, `steps.s02m_store_region_table.status: failed`).
- **Offline engine:** the fake engine only reads CSV uploads into rows. The test's `_run` therefore binds each intake step's `file` (GoldenEngine `bindings`) to the REAL `materialize_upload_inputs` bridge (sheet + text dtypes) over the uploaded bytes. The real interpreter then runs the step. `_golden_fake_engine.py` was not changed.

## Item 2: does a sync / install of a version with no schedule disarm an already-armed schedule?
**Yes, but not at install time.** The disarm happens at the next publish of the new version, or at the next worker boot.
1. Install 2.2.0 (`loader.py:268-290`): `definition_json` is replaced by the new one, which has no `triggers` key (`loader.py:136-138`, only when armable). A new version re-enters as `tested` (`loader.py:280-281`). The install path itself never calls the trigger reconcile (no caller in `workforce_seed/`).
2. If the install's `set_published` succeeds (`loader.py:334-346`), `_after_commit` → `refresh_published_examples` (`loader.py:466`) → the post-publish hook "triggers" (`arming.py:349-360`) → `resync_triggers`. `_with_triggers` still finds the workflow through its `trg_` rows (`_CANDIDATES_SQL`, `arming.py:228-232`). `sync_workflow_triggers` sees no declared schedule, so `keep` is empty (`arming.py:172`), and every `trg_` row gets `delete_schedule` (Temporal) + `enabled = FALSE` (`arming.py:186-197`).
3. If the publish is refused (stays `tested`) or Temporal is unreachable: the old Temporal schedule stays live until the worker-boot reconcile (`worker.py:427-429` → `reconcile_all_triggers`). That reconcile sees `status != published` → `armed = False` (`arming.py:208`) and disarms all `trg_` rows. A publish or deprecate through the API also resyncs (`_workflows_lifecycle_state.py:284-285`, `_workflow_lifecycle.py:115-116`).
- **Gap (not changed, report only):** between the install and that publish / worker boot, a schedule armed by v2.1 can still fire (cron `0 8 1 * *`). If the worker pod boots before the api pack-sync writes 2.2.0, the boot reconcile still sees the old published definition and keeps it armed. **Not verified:** what a firing does against a `tested` workflow. **On CI, verify after deploy:** `SELECT id, enabled FROM workflow_schedules WHERE workflow_id LIKE 'wf_hr_bhxh_decrease.%'` should show `enabled = false`, and the Temporal schedules `agentos-trg_…` should be gone.

## Tests (this machine, `--noconftest`)
- `ruff check` on test_hr_bhxh_decrease_pack.py and test_wf_readiness.py: All checks passed.
- `json.tool` on the pack: OK. Both goldens parse line by line.
- Exit-gate command (`test_hr_bhxh_decrease_pack.py test_wf_readiness.py test_stored_data_inputs.py test_uploaded_table_intake_sheet.py`): **100 passed, 5 errors**. All 5 errors are `pg_store` fixture not found (PG/EKS).
  - The golden passes in both tenants (strict 1.0, evidence 1.0, 0 unapproved writes, 0 PII hits).
  - The broken golden exits 1 (strict 0.0).
- Regression run (`test_pack_sync_plan.py`, `test_s2b_library_defs.py`, `test_wl_gen.py`, `test_mcp_catalog_aegis.py`, `test_dwf_pack_lint.py`, `test_workflow_golden_fakes.py`): 116 passed, 16 errors (all `pg_conn` / `pg_store`).
- New / renamed tests in test_hr_bhxh_decrease_pack.py:
  - `test_the_pack_keeps_only_the_rate_table_and_reads_the_rest_from_the_mapping_file`
  - `test_one_intake_step_per_sheet_reads_the_stored_mapping_input`
  - `test_the_mapping_fixture_has_the_hr_sheets_and_headers_and_no_real_row`
  - `test_no_schedule_trigger_manual_runs_only` (replaces the 4 schedule-window cases)
  - `test_number_codes_of_the_sheet_are_read_as_text_and_job_codes_keep_their_zeros`
  - `test_a_missing_column_stops_the_run_naming_the_sheet_and_the_column` (×4: Mã QH, the region header, Chức danh chuyển đổi, Chữ chuẩn BHXH; asserts the op error and the golden run failing at that step)
  - `test_a_duplicated_store_code_stops_the_run_naming_the_value` (text "99011" duplicates Excel 99011)
  - `test_a_store_missing_from_the_sheet_is_a_reason_for_fo_and_bo_alike` (PB-MOCK-01 row deleted from the sheet)
  - `test_the_address_follows_the_hr_sheet_not_code` (a pair appended to the sheet)
  - The stored-input test now expects `["bhxh_template", "bhxh_mapping"]`.
- `scripts/secret-scan.sh` on the 8 changed files, plus the unzipped xlsx XML: BLOCK=0 WARN=0, CLEAN. The 1 INFO is an existing dev DSN placeholder in test_wf_readiness.py.

## Open issues for orchestrator / B
1. **Dated region header.** `Vùng BHXH -HongVTX check 29/10/2026` carries a date and a person tag. The generic capability cannot alias or pattern-match columns: `uploaded_table_intake` matches `required_columns` exactly, `table_lookup` has no rename, and expressions use `col['…']`. So the header is required verbatim. It appears in exactly 2 places in the pack: `s02m.params.required_columns` and the first `s05_derive` derivation (pinned by test). If HR renames it, the run stops with "sheet 'Mapping vùng bảo hiểm' thiếu cột …", and the pack needs a version bump. Options for B:
   - (a) ask HR to rename the column to a stable name, e.g. `Vùng BHXH`, then change those 2 places; or
   - (b) a generic column-alias / prefix param on the intake (new capability, would need a spec change).
2. **`shopOrganCode` type on real aegis.** Not verifiable on the mock (`SHOP-MOCK-*` strings). The intake gives `"57013"` text. If aegis sends a number, the `trim` normalization of `table_lookup` must equalise it. Verify on CI with the real file (period 09: AI and ", Vùng N" filled).
3. **Mã QH output.** AI is now text (`"99000001"`) because Mã QH is a `text_column`. The v2.1 table also held text. Confirm that HR / the BHXH software accepts AI as text.
4. **Schedule gap** (item 2): a v2.1 schedule may stay armed until the 2.2.0 publish or the next worker boot. Check `workflow_schedules` on CI after deploy.
5. Spec §Tasks T-20 status and the tracker were not touched; the orchestrator owns them. Mark T-20 ✅ after CI verification with the real file.
