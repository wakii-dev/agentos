# mcp-aegis-inside — Stage 2a done (2026-10-25)

> Spec `docs/specs/mcp-aegis-inside.html` (R-4, R-5, R-6, R-8 BE) · nhánh `feat/v3-mcp-aegis-inside` · chưa commit.
> Bản này thay bản agent viết trước (ghi sai nguồn gốc file và số test).

## Files changed
- `services/runtime/tools/mcp_catalog_sync.py` — `refresh_catalog`: gateway chỉ khi có `AGENTOS_MCP_GATEWAY_URL`, aegis luôn chạy, cả hai vắng ⇒ `McpCallError(policy)`; `RefreshReport.per_server_errors`; `parse_aegis_tool`; `apply_refresh(..., server_key=)`.
- `services/runtime/tools/mcp_catalog_aegis.py` (mới) — `aegis_servers()`, `refresh_aegis_servers()`; chỉ bắt `McpCallError`.
- `services/runtime/tools/mcp_server_admin.py` — `base_url` của server `transport='aegis'` bị khoá (`base_url_locked`); view trả `transport`.
- `services/runtime/tools/mcp_client_hub.py` + `mcp_wire.py` — AD-3: `x-agentos-error-text` (JSON pointer) trên `output_schema`, `mcp_wire.error_text()`.
- `services/api/config_integrations.py` — `get_mcp_aegis_base_url()` (`AGENTOS_MCP_AEGIS_BASE_URL`).
- `services/runtime/workforce_seed/loader.py` — ghi cột `transport`; `_server_base_url()` (AD-5).
- `services/runtime/workforce_seed/packs/hr-leave-request.json` — server `lc-inside-service` + 3 tool; schema đọc theo Inside v6.0.1 (nullable, AD-4).
- `tools/mcp_mock/fixtures/lc-inside-service.json` — đồng bộ input schema / mô tả / nhãn với pack (đọc L0, trước đó lệch L1).
- `tools/mcp_mock/selftest.py` (mới, tách từ `server.py` vì ngân sách 500 dòng) — sửa 4 lỗi chưa từng chạy: thiếu wrapper bearer, thiếu lifespan + `Accept`, chọn tool đọc crash, `createLeaveRequest` non-200 cho qua.
- `contracts/openapi/agentos-core.yaml` — `McpServer.transport`, `McpRefreshReport.per_server_errors` (required). `contracts/generated/{ts/openapi.ts,python/openapi_models.py}` sinh lại bằng đúng bước TS + Python của `scripts/contracts/gen.sh` + `tsc --noEmit` OK. Rust không đổi: chỉ sinh từ bundle JSON Schema, không đọc OpenAPI.
- Test: `services/tests/test_mcp_catalog_aegis.py` (18), `test_mcp_mock_contract.py` (server lấy từ pack; `output_schema` chỉ so khi `wire` phát), `test_workforce_seed_pack.py` (3 server / 6 tool).

## Hợp đồng
- `McpServer.transport: "aegis" | null`.
- `McpRefreshReport.per_server_errors: [{server_key, reason, error}]`.
- Seed `createLeaveRequest.output_schema`: `{"items":[{"result": const true, "mess": string|null}]}` + `x-agentos-error-text: /items/0/mess` ⇒ Inside từ chối ⇒ `McpCallError(schema)` kèm `mess`.

## Gates (đã chạy, 2026-10-25)
- `pytest services/tests -k "mcp or workforce_seed or seed" -n 0`, conftest thật (PG kind): **611 passed, 0 failed, 10 skipped**.
- `ruff 0.16.0`: sạch. `scripts/lint-guardrails.sh --staged` (file staged thật): ALL CLEAN.
- Mock `selftest` (venv riêng `mcp>=2.3` theo `tools/mcp_mock/requirements.txt`, ngoài `.venv` services): OK 3 server; cố ý làm sai `wire` ⇒ FAIL đúng.

## Còn lại
- Stage 2b: UI ui-v2 (R-8 FE) + guide VN/EN.
- Không chạy được local (B 2026-10-25: skip): build image, E2E kind (`harbor.frt.vn` cần login), smoke CI (R-7b, cần CA — TD-1894).
