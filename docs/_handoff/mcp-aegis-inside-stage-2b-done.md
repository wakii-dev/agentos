# mcp-aegis-inside — Stage 2b done (2026-10-25)

> Spec `docs/specs/mcp-aegis-inside.html` R-8 (FE) · nhánh `feat/v3-mcp-aegis-inside` · chưa commit/stage. Backend (Stage 2a) không đổi.

## Files changed
- `services/ui-v2/src/lib/mcpAdminApi.ts` — `McpServer.transport?: "aegis" | null`; `McpRefreshReport.per_server_errors: {server_key, reason, error}[]` (khớp `contracts/generated/ts/openapi.ts`).
- `services/ui-v2/src/pages/admin/mcp/McpServerCard.tsx` — nhãn chỉ đọc **Qua aegis** (cùng `Badge` + token `bg-card-2 text-muted` như nhãn nguồn), chỉ hiện khi `transport === "aegis"`. Tooltip "Gọi qua cổng AI của công ty (aegis)" đặt trên `<span title>` bọc ngoài, vì `Badge` (`components/ui.tsx`, ngoài phạm vi sửa) không nhận `title`.
- `services/ui-v2/src/pages/admin/mcp/McpServerForm.tsx` — `urlLocked = server?.transport === "aegis"`: ô địa chỉ `disabled` + `readOnly`, `aria-describedby` → dòng gợi ý "Địa chỉ do aegis cấp, chỉ người vận hành đổi được." (máy chủ thường giữ gợi ý cũ, giờ cũng gắn qua `aria-describedby`). PATCH không bao giờ gửi `base_url` khi khoá.
- `services/ui-v2/src/pages/admin/mcp/McpServersPanel.tsx` — `RefreshSummary` liệt kê `per_server_errors` theo đúng kiểu `skipped`/`label_drift` (`text-status-warn`): "Không làm mới được máy chủ <key> (các máy chủ khác vẫn được làm mới): <error>".
- `services/ui-v2/src/pages/admin/mcp/McpServersPanel.test.tsx` — 3 test mới + test làm mới cũ thêm `per_server_errors: []` (trường bắt buộc).
- `docs/guide/user-guide.html#admin-mcp-servers` — thêm mục "Máy chủ đi qua aegis". `docs/guide/agentops-user-guide.html#s7-mcp` — thêm đoạn "Servers reached through aegis".

## Tests (McpServersPanel.test.tsx)
- `chỉ máy chủ qua aegis có nhãn “Qua aegis”`
- `sửa máy chủ aegis: ô địa chỉ khoá và không gửi base_url` — có ép đổi giá trị ô; PATCH phải là `{tenant_id, display_name, reason}`. **Đỏ khi gỡ guard:** bỏ `!urlLocked &&` ⇒ `1 failed | 10 passed`; khôi phục ⇒ xanh.
- `làm mới: máy chủ aegis lỗi được liệt kê, phần còn lại vẫn có tóm tắt`

## Gates (chạy từ services/ui-v2)
- `npx vitest run src/pages/admin/mcp` → `Test Files 1 passed (1) · Tests 11 passed (11)`, exit 0
- `npm run check:ts` → exit 0
- `npx eslint --quiet <5 file đổi>` → exit 0, không output
- `npm run check:tokens` → `[fe-tokens] mode=tree scanned=325 files · violations=0 … failures=0` / `OK`, exit 0 (không cần stash)
- `wc -l`: McpServerCard 100 · McpServerForm 112 · McpServersPanel 141 · McpServersPanel.test 218 (đều ≤ 300; test ≤ 800)

## Còn lại
- T-4 R-6 seed/kind values (đã ở 2a). E2E kind / Playwright cho màn này chưa chạy (thuộc T-6).

---

## OQ-6a — Mở 2 tool aegis mới (2026-10-25, Stage 2b append)

> Staging: `services/runtime/workforce_seed/packs/hr-leave-request.json`, `tools/mcp_mock/fixtures/lc-inside-service.json`, `services/tests/test_mcp_catalog_aegis.py`, `docs/specs/mcp-aegis-inside.html`.

**Đã mở:** `getEmployeeWarehouses` (read, L0) + `getSubstituteEmployees` (read, L0) vào seed pack `allow_tools` (từ 3 → 5 tool). Schema permissive (additionalProperties: true) + TODO comment trỏ OQ-6 verify ở R-7b CI smoke.

**Mock fixture:** thêm 2 tool với fixture default (dữ liệu mẫu warehouses + substitute employees list).

**Test:** cập nhật `test_pack_seeds_the_five_tools_with_their_labels`, assert `allow_tools` = 5 tool sorted.

**Spec:** OQ-6a = CÓ (2026-10-25), OQ-4 = CÓ noted R-7b (rebuild Golden 2 chưa làm, ghi ledger TD-1893 — agentos-mcps repo).

## Verify từ Stage 2b qua Stage 3
- E2E kind (T-6): `/api/mcp-server/manage/refresh` lấy 2 tool mới từ mock, seed `allow_tools` ghi vào DB.
- CI smoke (T-7 R-7b): aegis + nhân viên token thực, gọi 2 tool mới (chưa tại moment này; stage 3 workflow).
- Spec golden rebuild với 3 tool aegis (createLeaveRequest, getLeaveTypes, getLeaveRequests; KHÔNG getEmployeeWarehouses/getSubstituteEmployees cụ thể) là nợ riêng ở repo agentos-mcps.
