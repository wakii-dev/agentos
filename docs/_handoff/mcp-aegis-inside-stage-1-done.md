# mcp-aegis-inside — Stage 1 done (2026-10-25)

> Spec `docs/specs/mcp-aegis-inside.html` · nhánh `feat/v3-mcp-aegis-inside` · chưa commit.

## Files changed
- T-1 (R-1, R-2, R-3, R-5, R-10): `services/runtime/tools/{mcp_schema_ddl,mcp_policy,mcp_client_hub,mcp_wire}.py`, `services/api/config_integrations.py`, test mới `services/tests/test_mcp_aegis_transport.py` (19 test).
- T-2 (R-7a mock): `tools/mcp_mock/{__init__,server}.py`, fixture `tools/mcp_mock/fixtures/lc-inside-service.json`, `infra/kind/mcp-mocks.yaml`, `services/tests/test_mcp_mock_contract.py`, `services/tests/test_mcp_conformance_checker.py`. Ghi chú chi tiết: `mcp-aegis-inside-stage-1-T2.md`.
- T-5 (R-9): ADR-0061 vòng 5, `docs/specs/mcp-enablement.html`, `docs/techdebt/TECHDEBT.md` (TD-1893, TD-1894, TD-1895).

## Hợp đồng / shape
- `mcp_servers.transport TEXT NULL`, CHECK `transport IS NULL OR transport IN ('aegis')`, thêm idempotent.
- `McpToolPolicy.transport`. `_dial`: `transport == 'aegis'` ⇒ endpoint = `base_url`, tên tool không prefix, cùng vòng retry với `gateway` (đọc retry, ghi 1 lần).
- `mcp_wire.tool_output`: text là mảng JSON ⇒ `{"items": [...]}` (chung mọi transport).
- `AGENTOS_MCP_CA_BUNDLE` (`get_mcp_ca_bundle`): có ⇒ `ssl.create_default_context(cafile=…)`; đường dẫn không tồn tại ⇒ `reason=policy`.
- Mock: fixture có khoá `wire` (`mcp_path`, `annotations`, `output_schema`, `structured_content`); thiếu khoá ⇒ hành vi inside/ssc cũ. `inside.json`, `ssc.json` giữ nguyên HEAD.
- Conformance checker chỉ chạy trên fixture publish annotations (`_contract_keys()`), không nới check nào.

## Gates (đã chạy)
- `pytest services/tests -k mcp -n 0` với conftest thật (PG kind, superuser): **326 passed, 0 failed, 10 skipped**.
- Sau khi sửa checker: 3 file checker + mock contract + aegis transport: **82 passed**.
- `ruff 0.16.0` (bản CI) trên mọi file đổi: sạch.

## Chưa kiểm (không chạy được local, B 2026-10-25: skip)
- `selftest()` mock qua ASGI (chỉ chạy lúc build image `tools/mcp_mock/Dockerfile`; base image `harbor.frt.vn` cần login).
- Context7: không thêm dependency.
