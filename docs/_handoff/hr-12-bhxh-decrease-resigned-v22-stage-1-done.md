# hr-12-bhxh-decrease-resigned v2.2 — Stage 1 · Agent E done (T-18 + T-19 · R-20)

> No commit. No Postgres on this machine: the PG cases (`pg_store`) must run on EKS
> (`scripts/test-eks.sh`) in the verify stage.

## Harness placement (§0)
Tool (`uploaded_table_intake@1.1.0`, library registry) · Context (the upload bridge reads the
saved file / the chosen sheet) · Validation (required columns, text keys, unique key — fail loud
before any lookup) · AgentOps (`workflow_template.used` for data inputs too). Generic: no
HR/BHXH name in production code.

## Files
| File | Change |
|---|---|
| `services/runtime/report_delivery/template_store.py` | Shared rule `choose_for_run(store, *, run_id, tenant_id, input_name, client_supplied) -> (row, source)` (`SOURCE_STORED` / `SOURCE_RUN_UPLOAD`; `(None, None)` = nothing saved ⇒ today's path). `_run_workflow_id` extracted from `for_run` (same SQL, tenant-scoped). `bound_workflow_input(definition, step_id, skill_input)` (whole `${name}` / `${name?}` of that step) and `stored_input_of_step(store, *, run_id, tenant_id, step_id, skill_input)` (definition = the run's pinned version else live, via `workflow_versions.runtime_load.definition_for_activity`; returns the name only if the WORKFLOW input is declared `{"type": "file", "stored": true}`). |
| `services/runtime/report_delivery/template_source.py` | Uses `choose_for_run` (behaviour unchanged; header fingerprint check stays here only). |
| `services/runtime/specs/upload_data.py` | (a) stored data inputs: per upload input, `_stored_choice` → no file ⇒ `_read_stored_frame` (`template_store.read_stored`: tenant-scoped key + sha256, then `excel_sheets.resolve_workbook_sheet` + `csv_io.read_excel_robust`), file ⇒ that file; both audited via `record_use`. No DB (`has_database` false) / no tenant / not bound to a stored input / nothing saved ⇒ exact old path. (b) per-step sheet: `_upload_input_sheets` falls back to `params.sheet` / `sheet_pattern` of the op whose `input_ref` is the upload input (two different sheets ⇒ `OperationError`). (c) `_upload_input_text_dtypes`: the op's `text_columns` are READ with `dtype={col: str}` (a native read turns text `"00791"` into `791` before any op sees it — found by test, see below). |
| `services/runtime/operations/_intake_checks.py` | NEW — `apply(frame, params)`: `required_columns`, `text_columns` (op-time coercion for frames that arrive already materialized: int/float-integral ⇒ `"57013"`, text kept, empty kept), `unique_key` (non-empty values unique after coercion). Messages name `sheet '<params.sheet>'`, the missing columns + the columns found, or the duplicate value. No key declared ⇒ the same frame object. |
| `services/runtime/operations/merge.py` | calls `_intake_checks.apply(result, params)` at the end (all modes; no-op unless declared). |
| `services/runtime/specs/schemas/operation_kinds.schema.json` | `params_merge` + `sheet`, `sheet_pattern`, `required_columns`, `text_columns`, `unique_key`. |
| `services/runtime/workforce_seed/packs/library-table.json` | `pack_version` 1.8.0 → **1.9.0**; NEW `uploaded_table_intake@1.1.0` (1.0.0 byte-identical); `_comment` 1.9.0 line. 1.1.0 has NO `provenance.library_key` (generator keeps `form_upload:file` → 1.0.0). |
| `services/runtime/workforce_seed/packs/trials/library-table.json` | contract case `uploaded_table_intake@1.1.0` (+ 2 refuse cases). |
| `services/tests/test_s2b_library_defs.py`, `services/tests/test_project_role_groups.py` | version asserts → `"1.9.0"`. |
| `services/tests/test_stored_data_inputs.py`, `services/tests/test_uploaded_table_intake_sheet.py` | NEW tests. |

## Pack contract for Agent F (T-20)

### 1. Workflow input (in `definition.inputs`)
```json
{"name": "bhxh_mapping", "label": "File bảng quy đổi BHXH (vùng, chức danh, tỉnh)",
 "type": "file", "required": true, "stored": true, "accept": ".xlsx", "advanced": false}
```
Same rules as `bhxh_template`: `type` exactly `"file"`, `stored` JSON `true`. Saved/replaced on
`/workflows/:id/detail` with the existing stored-template UI/API (a data workbook has no marker
row ⇒ empty fingerprint; save accepts any macro-free `.xlsx`).

### 2. One intake step per sheet (bind the input with `?`)
```json
{"id": "s02m_store_region_table", "title": "Đọc bảng vùng bảo hiểm",
 "type": "ai_generated", "depends_on": [],
 "skill_ref": {"skill_id": "uploaded_table_intake", "version": "1.1.0"},
 "inputs": {"file": "${bhxh_mapping?}"},
 "params": {"sheet": "Mapping vùng bảo hiểm",
            "required_columns": ["Mã kho", "Mã QH"],
            "text_columns": ["Mã kho"],
            "unique_key": "Mã kho"}}
```
- `"${bhxh_mapping?}"` (with `?`) is REQUIRED: a run without a file has no `bhxh_mapping` run
  var, and the `ai_generated` branch resolves step inputs fail-loud
  (`workflow_resolve._resolve(fail_loud=True)` ⇒ `UnresolvedReferenceError`) BEFORE the upload
  bridge could pick the saved version. `?` makes it `None`; the bridge then reads the stored
  version; nothing stored + no file ⇒ `upload input 'file': no readable file resolved from None`
  (fail loud, as before).
- The bridge finds the workflow input name from the step binding: the value must be the WHOLE
  `${bhxh_mapping}` / `${bhxh_mapping?}` of THAT step id (the run's `step_id` = definition step
  id). Don't wrap it in text / `||`.
- All four params optional; omit ⇒ 1.0.0 behaviour. `sheet` = exact sheet name. Column names
  are matched EXACTLY against the detected header row (`csv_io` header detection: title rows
  above the header are skipped). The real "Mapping vùng" header is
  `"Vùng BHXH -HongVTX check 29/10/2026"` — only list it in `required_columns` if a later step
  uses it, verbatim.
- Same pattern for `"Mapping chức danh"` (`required_columns` ["Mã chức danh", "Chức danh chuyển
  đổi"], `text_columns` ["Mã chức danh"], `unique_key` "Mã chức danh") and `"Mapping tỉnh"`
  (`required_columns` ["Chữ trên Inside", "Chữ chuẩn BHXH"], `unique_key` "Chữ trên Inside").
- Output: `rows` (table), as 1.0.0.

### 3. Consumers bind the produced rows (verified against the definitions)
- `table_lookup@1.0.0`: input `reference` is `source: "skill"`, `type: "table"` (accepts a step
  table output). Replace `"${table.hr_bhxh_store_region}"` with
  `"reference": "${s02m_store_region_table.rows}"` and set `params.right_on` to the SHEET header,
  e.g. `{"left_on": ["shopOrganCode"], "right_on": ["Mã kho"]}` (join is `left`,
  `key_normalize: ["trim"]`, `_join_status` added). The reference's columns (`Mã kho`, `Mã QH`,
  …) land on the rows with their sheet names — downstream `template_columns_select` fields must
  use those names (or add a `column_derive` rename). The key comparison is text vs text
  (`text_columns` guarantees `"57013"`); confirm in the golden that the aegis `shopOrganCode`
  arrives as text.
- `column_derive@1.1.0`: input `replacements` is `source: "skill"`, optional table; the op reads
  it from the blackboard via `_rule_rows.table_records` (DataFrame or records both OK). Use
  `"replacements": "${s02t_province_table.rows}"` and derivation
  `{"op": "replace_by_table", "as": "noi_lam_viec", "column": "shopOrganAddress",
  "table": "replacements", "from": "Chữ trên Inside", "to": "Chữ chuẩn BHXH"}`. A blank `from`
  row fails loud there (footer rows are trimmed by `read_excel_robust`; any other blank row in the
  sheet stops the run).
- `depends_on`: the lookup / derive steps must list the intake step they read.

## Run-time behaviour (`specs/upload_data.materialize_upload_inputs`)
1. Value already a frame / table ref / document ⇒ unchanged.
2. Store has a DB + tenant known + the run's step binds the input to a workflow input declared
   stored + a saved version exists:
   - no file ⇒ saved version read (sheet / text dtypes applied), audit `source: "stored"`;
   - file ⇒ that file, audit `source: "run_upload"` (payload = the saved version it overrides).
3. Otherwise ⇒ the pre-R-20 path byte-for-byte (absent key ⇒ left absent; `None` ⇒
   "no readable file" error).
Saved object tampered ⇒ `TemplateChanged` ⇒ `OperationError` naming the version; sheet missing
in the saved file ⇒ `OperationError` "… tệp đã lưu '<name>' (phiên bản N): …".
Run start / run form: verified, no change needed — `_v2_upload_access.require_owned_uploads`
skips an absent file input; `WorkflowRun.tsx` drops `required` for any `isStoredInput` input
with a saved version (`input.stored === true && type === "file"`, generic).

## Tests (this machine, `--noconftest`, `-n0`)
- `.venv/bin/ruff check` on all changed/new .py → `All checks passed!`; `python3 -m json.tool`
  on the 3 JSON files → OK.
- `pytest --noconftest -q test_stored_data_inputs.py test_uploaded_table_intake_sheet.py
  test_s2b_library_defs.py test_project_role_groups.py test_template_store.py
  test_template_marker.py test_upload_data.py test_excel_sheet_run_path.py
  test_object_key_scope.py test_er2_operation_provenance.py test_derive_replace_by_table.py
  test_hr_bhxh_decrease_pack.py test_s2a_library_defs.py test_s2a_cb_recall.py test_wl_gen.py
  test_pack_sync_plan.py test_report_template.py` → **350 passed, 17 errors** (16 ×
  `fixture 'pg_store' not found`, 1 × `fixture 'self_hosted_llm' not found` — conftest fixtures).
- Every contract case of library-table run through `contract_trial_cases.case_trial` → all 14
  pass (incl. `uploaded_table_intake@1.1.0`, gate signature `6d805c41ae9b…`).
- `bash scripts/secret-scan.sh <12 changed files>` → `BLOCK=0 WARN=0 INFO=0 CLEAN`.

New test ids:
`test_uploaded_table_intake_sheet.py::{test_old_version_is_unchanged_and_new_version_without_params_reads_like_it,
test_the_step_sheet_reaches_the_upload_bridge, test_two_ops_naming_different_sheets_for_one_input_fail_loud,
test_reads_the_chosen_sheet_with_its_detected_header_and_number_codes_as_text,
test_another_step_reads_another_sheet_of_the_same_file_keeping_leading_zeros,
test_missing_columns_stop_naming_the_sheet_and_every_missing_column, test_a_sheet_the_file_lacks_stops_the_run,
test_no_declared_check_returns_the_same_table, test_text_columns_turn_numbers_into_codes_and_keep_text_and_gaps,
test_duplicate_key_after_text_coercion_stops_naming_the_value, test_a_key_or_text_column_the_table_lacks_fails_loud}` (11, DB-free);
`test_stored_data_inputs.py::{test_choose_for_run_is_one_rule_for_both_paths,
test_the_report_template_loader_uses_the_shared_rule, test_bound_workflow_input_is_a_whole_input_ref_of_that_step_only,
test_only_an_input_declared_stored_is_looked_up, test_run_without_a_file_reads_the_newest_stored_version_and_audits_it,
test_run_with_its_own_file_uses_that_file_and_audits_the_override, test_nothing_saved_behaves_exactly_as_before,
test_an_input_not_declared_stored_is_never_replaced, test_without_a_database_or_tenant_nothing_is_looked_up,
test_a_stored_version_missing_the_sheet_stops_naming_the_version}` (10, DB-free) +
`{test_pg_saved_data_file_is_read_by_a_run_without_a_file, test_pg_no_saved_version_keeps_todays_path,
test_pg_another_tenants_run_never_reads_the_saved_file}` (PG — EKS).

## Open issues / notes for orchestrator
1. Found while testing (§13.3): text such as `"00791"` read with native dtypes comes back as the
   number `791` (pandas infers it), so op-time coercion alone could not keep leading zeros —
   `text_columns` are therefore applied at READ time (dtype dict) in the upload bridge, and again
   (idempotent) in the op for frames that arrive already materialized (trial / in-process).
   Limitation: a MULTI-ROW header read (`read_excel_robust` two-pass) names columns after the
   read, so the dtype dict cannot apply there — numbers still become text in the op, leading zeros
   of such a sheet would be lost. Not the case for the HR mapping (single header row). Ledger
   candidate (P3).
2. A JSON upload with `text_columns`: `artifact_data.load_download_frame` treats any non-None
   `dtype` as "all columns text" for JSON (not in my file list). Irrelevant for `.xlsx`/CSV.
   Ledger candidate (P3).
3. `"${input?}"` is needed in the step binding (see contract §2). An alternative (resolver treats a
   stored workflow input as optional) would touch `workflow_resolve` / Temporal replay — not done.
4. PG tests not run here (EKS). Spec §Tasks T-18/T-19 status + tracker not touched (orchestrator
   owns the spec); spec §Design draft can now cite `choose_for_run` / `stored_input_of_step`.
