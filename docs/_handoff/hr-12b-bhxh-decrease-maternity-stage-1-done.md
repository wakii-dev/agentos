# hr-12b-bhxh-decrease-maternity — stage 1 done (T-1…T-4, T-7)

Spec: `docs/specs/hr-12b-bhxh-decrease-maternity.html` (approved 2026-11-02) · Issue #1753 · branch `feat/1753-…`

## Files changed
- `tools/mcp_mock/fixtures/lc-inside-hr.json`: tool `getMaternityLeaveEmployees` (mock, keyed by `fromDate`).
- `services/runtime/workforce_seed/packs/library-inside.json`: skill `mcp_lc_inside_hr_get_maternity_leave_employees@1.0.0`.
- `services/runtime/workforce_seed/packs/hr-bhxh-decrease.json`: pack 2.4.0; 12a 2.3.1 (date inputs); new workflow `wf_hr_bhxh_decrease_maternity` 1.0.0; worker "An Giảm BHXH".
- `docs/specs/_tools/dwf_catalog.py`, `docs/integrations/mcp-tool-contracts.html` (regenerated).
- Tests: `test_hr_bhxh_decrease_pack.py`, `test_hr_bhxh_decrease_maternity_pack.py` (new), `test_mcp_catalog_aegis.py`; goldens `wf_hr_bhxh_decrease_maternity{,_broken}.jsonl`.
- Docs: both user guides, 12a spec out-of-scope note.

## Contract
`getMaternityLeaveEmployees(fromDate, toDate: YYYY-MM-DD)` → `{totalEmployee, data[18 fields, maternityLeaveDate dd/MM/yyyy]}` (aegis 61ba24b).
12b vs 12a: Z/AD = `maternityLeaveDate` (no +1), AA = its month, AG = "2", date-error reason text, labels, `health_data`.
Run form: inputs `type: date` → existing `TypedRunField` → `DatePicker` (no UI code).

## Not yet
T-5 review/MR, T-6 CI (build, catalog refresh — admin, ask first; store template + mapping for 12b in both tenants — ask first; real run).
