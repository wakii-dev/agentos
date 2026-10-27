# leave-request-aegis — Stage 3 done (2026-10-26)

T-6 done by the orchestrator (the sub-agent produced no file after ~65 min and was stopped).

## Files
- Pack `services/runtime/workforce_seed/packs/hr-leave-request.json` → **1.3.0**: one server `lc-inside-service` (aegis, token `user`); `createLeaveRequest` **L2**, annotations `{readOnlyHint:false, destructiveHint:false, idempotentHint:false, openWorldHint:true}`; `startDate`/`endDate` `format: date` + `x-agentos-date-format: dd/MM/yyyy`; `leaveTypeCode` `x-agentos-options-from` → `getLeaveTypes /leaves leaveTypeCode/leaveTypeName`; Vietnamese `title`s on read outputs. Workflow `wf_leave_request` 1.3.0: inputs `leave_type` (options from tool), `start_date`, `end_date`, `reason`; steps `create_leave` (action/tool_call createLeaveRequest) → `list_leaves` (fetch getLeaveRequests). No approval step (ADR-0096). Chips: `workflow:wf_leave_request`, `action:mcp:lc-inside-service.getLeaveRequests`, `action:mcp:lc-inside-service.getLeaveTypes`. Servers `inside`/`ssc` + `manager_overrides` removed (OQ-4).
- Mock contract `tools/mcp_mock/fixtures/lc-inside-service.json`: tools mirror the pack (levels, schemas, annotations).
- Generic fix `tools/mcp_catalog_sync.py::_upsert_tool`: a seeded row keeps its annotations when the upstream publishes none (else L2 → L3 after the first aegis refresh).
- Contract `contracts/schemas/worker-pack.schema.json`: `WorkerPackMcpTool.annotations`; regenerated `contracts/generated/{python,ts,rust}/schemas.*` (Rust via `cargo-typify 0.8.0` in a `rust:1` container; banners/clippy allows as `gen.sh`).
- `docs/specs/_tools/dwf_catalog.py`: server `lc-inside-service` (5 tools), `PACK_TOOL_USE` updated.
- Tests: new `test_leave_pack_aegis.py` (5); `test_mcp_catalog_aegis.py` (ADR-0096 + hint-keep test, red when fix removed); `test_mcp_mock_catalog.py` (aegis-shaped servers: declared labels checked, wire hints skipped); loader tests read the frozen `services/tests/fixtures/packs/hr-leave-request-1.2.0.json` via `services/tests/_legacy_leave_pack.py` (assertions unchanged).
- Docs: user guide VN/EN `#cowork-leave-request`; runbook `docs/devops-deployment/ci-leave-request-aegis-steps.md`; TD-2084/2085/2086.

## Gate (PG test container 127.0.0.1:5433)
- 53 files touching the pack/fixture: **1707 passed, 0 failed** (baseline on clean `ci` for the 11 previously red files: 318/318).
- Catalog/contract suites (`test_mcp_mock_catalog`, `test_mcp_mock_contract`, `test_dwf_pack_lint`, `test_mcp_catalog_aegis`, conformance): **575 passed**.
- `test_leave_pack_aegis.py`: **5 passed**.
- Full `pytest services`: still running at push time, interim **671 F** — NOT yet compared with a clean-`ci` baseline on the same environment (no kind/LLM here). Comparison pending.
- `scripts/contracts/verify-python.py`: ok. ruff: clean.

## Follow-up 2026-10-27 — aegis split servers
aegis `kong-routes f59d436` serves the leave tools as `lc-leave` (reads) + `lc-leave-request` (write + substitute lookups). Pack servers, mock fixtures (`tools/mcp_mock/fixtures/lc-leave{,-request}.json`, old `lc-inside-service.json` removed), `infra/kind/mcp-mocks.yaml` (2 Deployments/Services), `dwf_catalog`, option source `server: lc-leave`, chips `action:mcp:lc-leave.*`, runbook. v2-conversion test helpers now drop `transport='aegis'` servers (same rule as `_dwf_lib_support`); contracts-doc test skips aegis-delivered servers (aegis-shaped mocks).
Gate: 95 related files — remaining failures all reproduce on clean `origin/ci` (`test_mcp_external_chart` 34, `test_ext_t10_infra_wiring` 2, `test_mcp_tool_contracts_doc::test_build_is_deterministic_and_committed_file_is_current` 1).
