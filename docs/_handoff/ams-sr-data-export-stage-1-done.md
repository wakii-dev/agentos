# ams-sr-data-export — stage 1 done (T-1 ∥ T-2 ∥ T-3)

Phase 1, stage 1. Implemented by Kiro sub-agents, verified + collateral fixed by the orchestrator.

## T-1 — job-title tools + mocks
- library-inside 1.5.0 → 1.6.0: + mcp_ict_employee_title_get_employee_title@1.0.0, mcp_lc_employee_title_get_employee_title@1.0.0
  (fetch, L0, input employee_code → arg employeeCode, output items[]; unknown code ⇒ items [] = not found, not an error).
- Mocks: tools/mcp_mock/fixtures/{ict,lc}-employee-title.json (new); infra/eks/mcp-mocks.yaml: one Deployment+Service each (aegis-shaped).
- Mock codes for goldens: ICT only NV-MOCK-2601 Trưởng phòng, 2602 Phó phòng, 2603 Nhân viên, 2604 Kế toán trưởng, 2605 Trưởng nhóm,
  2606 Trưởng bộ phận, 2607 Chuyên viên, 2608 title null; LC only 2611 Nhân viên, 2612 Trưởng phòng, 2613 Phó phòng, 2614 Trưởng ban,
  2615 Trưởng nhóm, 2616 Nhân viên; both sides 2650 (ICT Phó phòng / LC Nhân viên); any other code (e.g. NV-MOCK-2699) ⇒ neither.
- docs/specs/_tools/dwf_catalog.py: 2 rows (file at 500 LOC budget).
- Test: services/tests/test_ams_2613_tool_contracts.py (new).

## T-2 — template header op
- read_ref content_kind "header" (+ operation_kinds.schema.json enum "header"); skill ref_table_header@1.0.0 in library-table
  (+ trials case). Output {"columns": [...], "files": [{"name","columns"}]}; parse failure ⇒ OperationError "[table_unreadable]"
  (map to review template_unreadable in T-4); no data rows returned/logged; no model call.
- library-table pack_version kept 1.30.0 (pinned by 3 tests; bump deferred to T-7).
- Test: services/tests/test_ams_2613_ref_table_header.py (new).

## T-3 — required check / detect
- library-ams-intake 1.6.0 → 1.7.0: + ams_ticket_required_check@1.3.0 (source template_attachment: xlsx/xls/csv/png/jpeg attachment;
  new output column has_template) and ams_use_case_detect@1.1.0 (+ extract field export_rule). Old 1.2.0 / 1.0.0 kept (still pinned).
- trials/library-ams-intake.json: contract cases for the 2 new versions (orchestrator).
- Test: services/tests/test_ams_2613_required_template.py (new).

## Collateral fixed by orchestrator (caused by stage 1)
- test_mcp_mock_catalog.py (+2 aegis-shaped mocks), test_wl_hr_library_defs.py (library-inside 1.6.0),
  test_library_ams_intake.py (VERSION/KEPT).
- Expected red until T-5: test_library_ams_intake::test_baked_params_equal_the_w1_01_step[ams_use_case_detect] (W1-01 pin).
- Expected red until T-7: test_mcp_tool_contracts_doc (generated doc stale).

## Exit gate
See tmp/kiro/stage1-gate.log (EKS run).
1234 passed, 1 failed (expected until T-5: test_baked_params_equal_the_w1_01_step[ams_use_case_detect]), 1 skipped — EKS run tmp/test-eks/20261201-080710-2894843
