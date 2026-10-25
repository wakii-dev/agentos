# mcp-aegis-inside — Execution Prompt
> Plan: docs/specs/mcp-aegis-inside.html (B duyệt 2026-10-24) · Stages: 3 · Deliverables: R-1..R-10

## TASK
AgentOS gọi Inside (nghỉ phép) qua aegis `/mcp/lc-inside-service`, transport chọn theo từng server; các server khác giữ nguyên agentgateway/legacy_http.

## WORKING DIR
/Users/llg94th/Workplace/agentos, nhánh `feat/v3-mcp-aegis-inside` (tách từ `ci`). Không commit trong stage.

## CONTEXT
- Hub: `services/runtime/tools/mcp_client_hub.py` (`_dial`, `_resolve_token`), wire `mcp_wire.py`, policy `mcp_policy.py`, DDL `mcp_schema_ddl.py`, catalog `mcp_catalog_sync.py`, admin `mcp_server_admin.py`.
- aegis đã probe 2026-10-24: `tools/list` 200, 3 tool không annotation/outputSchema; `getLeaveTypes` → `content[0].text` = JSON `{employeeCode, leaves[]}`; cert tự ký.
- Test PG-only: `AGENTOPS_TEST_PG_URL=postgresql://agentos:agentos@127.0.0.1:5433/agentos` (port-forward `kind-agentos` ns `agentos-infra`).

## QUYẾT ĐỊNH B
Chỉ Inside qua aegis · bỏ `agentos-mcps/inside-leave`, dùng 3 tool aegis · E2E kind mock + smoke CI · không tắt TLS verify (R-10).

## CONSTRAINTS
rules §0, §3, §5, §6 (config chỉ trong `config_*.py`), §13 (đọc trước, không bịa, không vẽ vời). Không đổi hành vi server `transport=NULL`.

## STAGES (DAG)
### Stage 1
| Agent | T | FILES TO WRITE |
|---|---|---|
| A | T-1 (R-1,2,3,5,10) | `mcp_schema_ddl.py`, `mcp_policy.py`, `mcp_client_hub.py`, `mcp_wire.py`, `services/api/config_integrations.py`, `services/tests/test_mcp_aegis_transport.py` |
| B | T-2 (R-7a mock) | `tools/mcp_mock/**`, `infra/kind/mcp-mocks.yaml`, `services/tests/test_mcp_mock_contract.py` |
| C | T-5 (R-9) | `docs/roadmap/decisions/0061-*.md`, `docs/specs/mcp-enablement.html`, `docs/techdebt/TECHDEBT.md` |
- Exit gate: pytest các test MCP (`-k mcp`) xanh trên PG; ruff + `scripts/lint-guardrails.sh --staged`-tương đương trên file đổi.
- Handoff: `docs/_handoff/mcp-aegis-inside-stage-1-done.md`

### Stage 2 — T-3 (R-4, R-8 BE) → T-4 (R-6 seed, R-8 FE, guide)
### Stage 3 — T-6 E2E kind → T-7 smoke CI (cần CA, OQ-5) → T-8 review → scan

## FINAL EXIT
R 100% ✅ (trừ R-7b/R-10 CI nếu thiếu CA: ghi rõ) · E2E kind xanh · review 0 P0–P1 · scan CLEAN · commit chỉ sau khi user test.
