# hr-07a-econtract-import-prep — v10 execution prompt (real Inside contract)

> Spec: `docs/specs/hr-07a-econtract-import-prep.html` v10 (B approved 2026-11-12): §Design "Hợp đồng nguồn — bản chạy với Inside hiện tại", AD-21…AD-24, OQ-T21.
> Previous stages: `…-stage-{1,2,3,4}-done.md`. Ledger: `.superpowers/sdd/hr-07a-econtract-import-prep/progress.md` (section "T-1 check").
> Branch `feat/1997-hr-07a-econtract-import-prep` (AgentOS, uncommitted). aegis repo: `/Users/macbook/Documents/Workspace/AI/aegis` (main 98b2d66).

## TASK
Make wf_hr_07a call the real Inside API that exists today (`get-employee-profile-by-code`, codes "a,b,c"), through a new aegis tool, without per-case code.

## FACTS (probe 2026-11-12, structure only)
- `GET /api/inside/v2/employee-working-info/get-employee-profile-by-code?EmployeeCode=a,b,c` → 200, ONE object with the 19 UC-03 keys in our order (today one profile even for many codes). No code found → 404 `{"error":"EMPLOYEE_NOT_FOUND","message":"Không tìm thấy nhân viên."}`. A bad code mixed in → ignored.
- Dates: longChauStartDate, dateOfBirth `dd/MM/yyyy`; currentContractEndDate `dd/MM/yyyy HH:mm:ss`. idCardIssueDate / idCardAddress / idCardIssuePlace / employeeRecordNumber can be null. hasTwoConsecutiveFixedTermContracts boolean. fptLevel like "2.1N"; jobCode like "00614".
- aegis tools.yaml: query args are strings; `response.select` (GJSON) reshapes the answer. AgentOS hub: bare array ⇒ `{"items": [...]}` (`mcp_wire.hub_view`); `x-agentos-absent-on` in the output schema turns a declared upstream status into the absent answer (`mcp_aegis_result`).

## STAGES (DAG)
### Stage A (parallel; disjoint repos/files)
| Agent | Deliverable | Files |
|---|---|---|
| A1 | AD-21 `x-agentos-list-separator` in `mcp_arg_format.render_arguments` (+ every path that renders args: hub, golden fake engine, trial — confirm) | `services/runtime/tools/mcp_arg_format.py`, `services/tests/test_mcp_arg_format.py` (+ the fake engine only if it does not already call the renderer) |
| A2 | aegis tool `getEmployeeProfilesByCodes` (branch in the aegis repo, not pushed) | `kong-routes/apis/lc-inside-hr/tools.yaml`, `kong-routes/apis/lc-inside-hr/openapi.yaml` (+ whatever the aegis build/tests require) |
- Exit gate: A1 tests green; A2 the aegis repo's own build/validation for kong-routes green.

### Stage B (reads A1)
| Agent | Deliverable | Files |
|---|---|---|
| B1 | AD-22/23: contract (input string + separator, output `{data}`, absent 404, date with time, verified_against), library skill, catalog, contract test; fragment s06a format + V5 check for "2.1N"; regenerate pack + MCP docs; update T-6b tests/golden | `tools/mcp_mock/fixtures/lc-inside-hr.json`, `packs/library-inside.json`, `docs/specs/_tools/dwf_catalog.py`, `services/tests/test_lc_inside_hr_profiles_contract.py`, fragment `wf_hr_07a.json`, finished pack, `docs/integrations/mcp-*`, `services/tests/test_hr_07a_econtract_import_pack*.py`, `services/tests/fixtures/workflow_golden/wf_hr_07a*.jsonl` |
- Exit gate: the 26-module offline set = baseline only; golden exit 0 / broken 1; pack_lint only [rai]; check_pack_versions rc 0; legacy gate rc 0; secret-scan CLEAN; no real value from the probe in any file.

### Then: task reviews → scoped re-reviews → spec/handoff sync (`…-v10-done.md`). No commit, no push.

## CONSTRAINTS
Rules §0/§3/§13 (generic tier, canonical path, no invented symbols), PG-only, size budgets, synthetic data only (R-17: never copy a value from /tmp/hr07a-inside-*.json or the probe output).
