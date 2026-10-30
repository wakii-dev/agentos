# hr-12-bhxh-decrease-resigned — Stage 2C done (T-5″, T-4, T-6). Not committed.

> Spec: `docs/specs/hr-12-bhxh-decrease-resigned.html` (B 2026-10-30: build a hand-written pack;
> the generated hr-h6 pack stays as it is). Harness components: Tool (the MCP read), Context
> (4 pack tables), Validation (`row_rule_check` reason column), Governance (HR approval at L3).

## Feasibility (checked before building)

- `loader.load_pack` / `pack_files._validate_document` accept a v2 worker pack that has no draft.
  Nothing reads `drafts/` on the install path.
- `test_s1d_finish.py` only walks `authoring/*.json`. A pack with no overlay is never compared to
  a draft.
- **The shipped-pack manifest must list every pack.** `packs/sync/manifest.json` is checked by
  `test_pack_sync_plan.py::test_the_manifest_lists_every_shipped_pack_exactly_once`. I added
  `hr-bhxh-decrease` to `workers`.

## Files

| File | Change |
|---|---|
| `services/runtime/workforce_seed/packs/hr-bhxh-decrease.json` | **new.** v2 pack 1.0.0, worker `wk_hr_bhxh_decrease` "An Báo Giảm BHXH" (L3, owner khoipd, tenant visibility, cluster). `ho_shared` fptshop + long_chau. MCP `inside` allows `[list_resigned_employees]` at L0. Has 4 tables and 1 workflow. |
| `services/tests/fixtures/workflow_golden/wf_hr_bhxh_decrease.jsonl` | **new.** 4 cases. |
| `services/tests/fixtures/workflow_golden/wf_hr_bhxh_decrease_broken.jsonl` | **new.** 1 case that must make the scorer exit 1. |
| `services/tests/test_hr_bhxh_decrease_pack.py` | **new.** 336 LOC, 18 tests: 17 offline and 1 PG. |
| `services/runtime/workforce_seed/packs/authoring/hr-h6-social-insurance.json` | `wf_hr_12` intent narrowed (1 positive reworded, 2 negatives added), plus one `_comment` line. |
| `services/runtime/workforce_seed/packs/hr-h6-social-insurance.json` | Re-merged with `pack_from_template.finished()` from the checked-in drafts (no workbook). The diff is the intent only, +4/−2 lines. Every other finished pack came out byte-identical. |
| `services/runtime/workforce_seed/packs/sync/manifest.json` | + `hr-bhxh-decrease` in `workers`. This is the registry of shipped packs. |
| `docs/integrations/mcp-requirements.{html,xlsx}`, `docs/integrations/mcp-tool-contracts.html` | Regenerated. `list_resigned_employees` now appears in the contracts (7 hits). |
| `docs/specs/hr-12-bhxh-decrease-resigned.html` | Status cells of T-4, T-6 and T-5″ set to 🔄. 9 Autonomous Decisions appended. |

Scratch helpers live outside the repo. Re-running them gives the same bytes.
- `…/scratchpad/stage2c/build_pack.py` writes the pack.
- `…/scratchpad/stage2c/build_golden.py` writes the goldens from verified prototype outputs.
- `…/scratchpad/stage2c/refinish.py [--write]` re-merges every finished pack = draft + overlay.

## Workflow `wf_hr_bhxh_decrease` v1.0.0 "Báo giảm BHXH do nghỉ việc (D02-LT)"

**Inputs:**
- `from_date`, `to_date`: string, `YYYY-MM-DD` pattern, required.
- `bhxh_template`: file, required.

**Triggers:**
- `chat`.
- `schedule` with cron `0 8 1 * *` in Asia/Ho_Chi_Minh. It sets `from_date = {relative: M-2:EOM, format: yyyy-MM-dd}` and `to_date = {relative: D-2, …}`.

| Step | Skill@version | Inputs → outputs |
|---|---|---|
| s01_list_resigned | mcp_inside_list_resigned_employees@1.0.0 | `from_date`, `to_date` → `data`, `totalEmployee` |
| s02a_job_title | table_lookup@1.0.0 | `${s01.data}` ⋈ `hr_bhxh_job_title_map` (jobName = job_name) → +`bhxh_title` |
| s02b_rate_code | table_lookup@1.0.0 | ⋈ `hr_bhxh_insurance_rate_codes` (socialInsuranceRate = rate_code) → +`ty_le` |
| s03a_bo_by_department | table_lookup@1.0.0 | ⋈ `hr_bhxh_bo_workplace` (shopOrganCode = workplace_key) |
| s03b_bo_by_region | table_lookup@1.0.0 | ⋈ the same table (regionCode = workplace_key). pandas suffixes the shared columns: `address_x/_y`, `ward_code_x/_y` (x = department, y = region) |
| s04a_workplace | column_derive@1.0.1 | `noi_lam_viec`: BO → dept address, else region address; FO → shopOrganAddress. `ma_phuong`: same pattern on ward_code, FO → wardCode |
| s04b_ward_region | table_lookup@1.0.0 | ⋈ `hr_bhxh_ward_region` (ma_phuong = ward_code) → +`maqh`, `wage_region` |
| s05_derive | column_derive@1.0.1 | Formats `lastDay` and `dateOfBirth` = `dd/MM/yyyy`. Derives `ket_thuc_dong` (Z), `den_thang` (AA), `ngay_ky_qd` (AD), `ngay_sinh` (D), `nu` (E), `phuong_an` (AB), `chuc_danh` (G), `ly_do` (AG = 1) |
| s06_check | row_rule_check@1.2.0, `reason_column: ghi_chu` | 8 checks (below) → `checked` (all rows, plus `ghi_chu`) and `exceptions` |
| s07_select | template_columns_select@1.0.1 | `${s06.checked}` → the 17 marker fields in D02-LT column order |
| s08_fill | template_report_fill@1.1.0 | `mode: marker`, sheet `Giảm - BHXH`, `template_input: bhxh_template`, filename `d02-lt-bao-giam-bhxh.xlsx` |
| s09_approval | approval `hr.approver` | Comes after the file. The summary gives the window and `totalEmployee`. |

**The 8 checks** each have `severity: error`:
- missing BHXH number;
- missing salary;
- missing CCCD;
- missing or bad `ngay_sinh`;
- `ty_le` empty (rate code not in the table);
- `maqh` empty (ward not found);
- BO and `noi_lam_viec` empty;
- `ket_thuc_dong` empty (lastDay could not be read).

**Field mapping** (`s07_select`, the `as` names = the template markers):
- ma_nv ← employeeCode
- ho_ten ← employeeName
- so_so_bhxh ← socialInsuranceCode
- ngay_sinh
- nu
- cccd ← idCardNumber
- chuc_danh
- noi_lam_viec
- tien_luong ← positionSalary
- ket_thuc_dong
- den_thang
- phuong_an
- ngay_ky_qd
- ty_le
- ly_do
- ma_vung ← maqh
- ghi_chu

## Tables (in the new pack)

| Table | Columns | Rows | Data |
|---|---|---|---|
| hr_bhxh_job_title_map | job_name, bhxh_title | 20 | Real HR sheet (job titles, not PII; OQ-10) |
| hr_bhxh_insurance_rate_codes | rate_code, ty_le (number) | 32PT → 32, 05PT → 0.5 | SYNTHETIC (OQ-2). 99PT is absent, so that row is flagged. |
| hr_bhxh_bo_workplace | workplace_key, key_kind, address, ward_code | PB-MOCK-01 (department, ward 99903), RG-MOCK-01 (region, 99903), RG-MOCK-02 (region, 99904) | SYNTHETIC |
| hr_bhxh_ward_region | ward_code, maqh, wage_region | 99901 → I, 99902 → II, 99903 → I, 99904 → III | SYNTHETIC (OQ-1). 99999 is absent, so that row is flagged. |

## Golden (`wf_hr_bhxh_decrease.jsonl`)

All cases use the template `files/d02lt-decrease-marked-template.xlsx`.

| Case | Window | Asserts |
|---|---|---|
| hbd_month_rules_and_error_rows | 2026-08-31 … 2026-09-29 | All 10 selected rows field by field. `row_count` 10, s08 succeeded, 1 call, 0 writes. |
| hbd_lastday_30_09_is_period_10 | 2026-09-30 … 2026-10-30 | lastDay 30/09 → Z 01/10/2026, AA 10/2026 |
| hbd_year_boundary_bo_workplace | 2026-12-31 … 2027-01-30 | BO row, department address, Z 01/01/2027, AA 01/2027 |
| hbd_rejected_by_hr | 2026-09 window | approval rejected → outcome rejected; the file was still made |
| (broken) broken_hbd_month_expects_no_error_row | 2026-09 window | expects `exceptions` to be empty → scorer exit 1 |

I verified every value of the 10-row case by hand against §Design. In the 10-row case:
- **Month boundary:** 31/08 → 01/09 falls in period 09.
- **Kept job title:** 0212's title is not in the table and is kept (OQ-9).
- **Rate codes:** 05PT → GL; 99PT → error.
- **BO lookup:** the department match is used, with the ward taken from the BO table.
- **Error rows:** these stay in the file with their reason in `ghi_chu`. 0220 has two reasons joined by "; ".
  - empty BHXH number;
  - null salary;
  - ward 99999;
  - null CCCD together with an empty date of birth.

## Decisions (also appended to spec §Design Autonomous Decisions)

1. **Check before select.** The order is `s06_check` → `s07_select`, the reverse of the drawn flow. `reason_column` refuses a column that already exists, and the checks need raw columns. `ghi_chu` is created by the check and kept by the select.
2. **Lookups split into sub-steps (s02a…s04b), 12 steps in total.** All are existing library skills and none is an LLM step.
3. **BO table keyed on one `workplace_key` column, no empty keys.** A pandas left join matches NaN to NaN, so an empty key would multiply rows. `s04a` relies on the merge suffixes `_x` (department) and `_y` (region).
4. **Dates are text** (`dd/MM/yyyy`, `MM/yyyy`). Tables cross step boundaries as JSON (`jsonsafe_outputs` turns a Timestamp into `"2026-09-01 00:00:00"`), so the marker engine only ever sees strings and writes them as text into the date-formatted cells. This needs a decision at T-1 or OQ-7.
5. **`wf_hr_12` intent narrowed via the overlay.** The overlay allows `intent`, not `name`/`description`. I re-merged the pack offline.
6. **The template is a required input.** Until T-11 (stored template), a scheduled firing has no file and fails loud.

## Commands and output

Python: `PYTHONPATH=$PWD uv run --no-project --python 3.12 --with-requirements services/requirements.txt --with pytest --with pytest-xdist python …`.

- `loader.load_pack('hr-bhxh-decrease')` → ok.
- `scripts/pack_lint.py packs/hr-bhxh-decrease.json` → only `[rai]` remains: L3 needs the signed record `docs/governance/rai/hr-bhxh-decrease.json`, which A must sign. The golden finding is gone now that the golden exists.
- Golden on the fake engine (`run_golden`, real ops + real mock contract):
  - main golden: exit 0 in fptshop and in long_chau; decision_strict 1.0, evidence 1.0, pii 0, unapproved writes 0;
  - broken golden: exit 1.
- `pytest --noconftest services/tests/test_hr_bhxh_decrease_pack.py` → **17 passed, 1 error**. The error is the PG fixture `self_hosted_llm`/`pg_store`.
- `pytest --noconftest test_pack_sync_plan.py` → 16 passed, after the manifest edit.
- Brief's list and neighbours: `test_workforce_seed_pack, test_s1d_finish, test_s2_h6_pack, test_s2_h6_golden, test_s2a_library_defs, test_mcp_requirements_doc, test_mcp_tool_contracts_doc, test_workflow_golden_*, test_pack_workflow_version_bump, test_handoff_only_inputs, test_kind_aegis_egress, test_dwf_gate_identity, test_dwf_worker_pack_schema, test_mcp_options, test_dwf_pack_lint, test_gov_rai_records, test_s2c_data, test_intent_examples_seed, test_mcp_mock_*, …`
  - Result: **1041 passed, 3 failed, 45 errors.** All 45 errors are fixtures missing under `--noconftest` (PG, or the h6 `pdf_ocr` monkeypatch below).
  - Failed 1: `test_s1d_finish::test_an_omitted_last_step…`, pre-existing TD-2326.
  - Failed 2: `test_mcp_mock_contract::…[lc-leave-request]`, pre-existing (stage 1B).
  - Failed 3: `test_dwf_gate_identity::test_gateway_policy_admits_the_service_identity_on_owner_targets_only` — **caused by this stage. Open item 1.**
- Wide sweep (every test touching packs or intent goldens, 78 files) → 1611 passed, 16 failed, 130 errors (fixtures).
  - I re-ran the 13 failures not listed above on a clean `HEAD` worktree. 12 of them are **red on HEAD too**: `test_dwf_pack_from_template` ×2, `test_gov2_llm_guard` ×2, `test_intent_router_golden::test_the_factory_scenario_is_the_packs_text`, `test_intent_router_r2b`, `test_s1_w1_pack` ×3, `test_s1d_gen`, `test_s3i_gen_platform`, `test_wl_config_library_defs`.
  - The 13th, `test_pack_sync_plan`, was mine and is fixed by the manifest edit.
- `test_s2_h6_golden.py` errors on clean HEAD as well: `pdf_ocr` has no `_s3_presign_client`, so it is pre-existing and not in the ledger. As a result the wf_hr_12 golden cannot be scored offline. Its steps did not change.
- `build_mcp_requirements.py` → `{"systems":39,"tools":107,…}`. `build_mcp_tool_contracts.py` → `{"systems":39,"tools":116,"reads":90,…}`.
- `uvx ruff check services/tests/test_hr_bhxh_decrease_pack.py` → All checks passed.
- `bash scripts/secret-scan.sh` over the 10 changed or new files → BLOCK=0 WARN=0, CLEAN.

## NOT run

- **PG tests:**
  - `test_hr_bhxh_decrease_pack::test_installs_in_both_tenants_and_publishes_only_once_bound` (install in both tenants as `tested`, publish refused until bound, 1 MCP binding, then `published`);
  - the PG tests of `test_workforce_seed_pack`, `test_s2a_library_defs`, `test_s2_h6_pack`.
- **Kind E2E (T-7).** It is also blocked by open item 1.
- The wf_hr_12 golden (pre-existing `pdf_ocr` fixture red, see above).

## Open, for the orchestrator or B

1. **Gateway rule (outside my file list, not edited).** `infra/helm/agentos-mcp-gateway/values-local.yaml:100`: the inside per-tool rule for the service identity must add `"list_resigned_employees"` to `mcp.tool.name in [...]`, keeping the list sorted. Without it:
   - `test_dwf_gate_identity` stays red;
   - an unattended or owner-secret call on kind gets `Unknown tool` (T-7).

   The alternative is `transport: "aegis"` on the pack's inside server, per ADR-0095/0099, which needs no gateway rule. That needs B's call.
2. **The RAI record** `docs/governance/rai/hr-bhxh-decrease.json` must be signed by A (L3, §11). Until then `pack_lint` keeps the `rai` finding.
3. **Intent golden (outside my list).** `services/tests/fixtures/intent_golden/factory.jsonl` f-0073 "bao giam bhxh cho nhan vien nghi viec…" is labelled `workflow:wf_hr_12` and should become `workflow:wf_hr_bhxh_decrease`. `factory_scenario.json` (the workflow set of that eval) does not list the new workflow; regenerate it with `--refresh-factory-scenario` after adding it.
4. **Dates are written as text** into date-formatted marker cells (decision 4). Choose between:
   - the T-1 engine coercing an ISO-date string when the marker cell has a date format; or
   - typed columns on the report op.

   Linked to OQ-7.
5. **R-8 summary is partial.** The approval summary shows the window and total. There is no per-GH/GL, per-region or error count, because no aggregate expression exists in the approval payload. The `exceptions` output of s06 lists the error rows.
6. **The schedule needs the stored template (T-11).** Until then a monthly firing fails because the required file input is missing.
7. **Golden BO coverage.** It covers the department path only, since every mock BO row is PB-MOCK-01. The region fallback and the not-found reason are tested in the pack test on a modified table copy. Adding a mock BO row with an unknown department to `tools/mcp_mock/fixtures/inside.json` would let the golden cover them.
8. **Ledger (TECHDEBT, outside my list):** the `test_s2_h6_golden` `pdf_ocr._s3_presign_client` red is pre-existing and not yet ledgered.
