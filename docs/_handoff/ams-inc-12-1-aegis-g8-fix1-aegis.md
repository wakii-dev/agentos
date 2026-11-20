# INC-12.1 G8 fix 1: phía aegis (F-21, F-22, F-25, F-27, F-31; F-26 để E2E T-11)

> 2026-11-19 · aegis nhánh A `feat/ict-pis-read` (`~/Workspaces/work/agentos/aegis`) và nhánh B
> `feat/ict-log-pis-partner-calls` (worktree `~/Workspaces/work/agentos/aegis-wt-pis-partner-calls`, xếp trên !321).
> **Chưa commit / push / issue / MR.** Không gọi API ghi nào. Báo cáo gốc: `ams-inc-12-1-aegis-g8-pass1.md`.

## Bảng F-x

| Finding | Kết quả | Sửa | Test |
|---|---|---|---|
| F-21 (P1) | **BLOCKER, chưa sửa được, P1 vẫn mở** | Không tìm được ref Catalyst thật: session không có Catalyst MCP (`mcp__*catalyst*` không có; `mcps/catalyst` của aegis chỉ gọi được qua Kong AI). RAI: pis-app (`gitlab:2980`) không có `catalog-info.yaml` trong bản index; `search_context_hybrid` chain ICT với "pis-app catalog-info", "ict-pis-app-service-openapi" chỉ ra Jira FI-3289 / FI-3668 / FI-2000 (route Kong), không có entity Catalyst. Grep local các repo agentos: không có `api:ict/ict-pis…`. **Không đoán tên** (các API ICT khác có dạng `api:ict/<service>-openapi`, nhưng tên entity của pis-app chưa xác nhận). Đã viết lại TODO thành BLOCKER trong `api.yaml` (đầu file) và `openapi.yaml` (đầu file): việc cần làm khi line-ict / B đưa ref: thêm `catalyst:`, thay `openapi.yaml` bằng `catalog.get-api-spec` của `GET /api/v3/transaction/{internalReferenceCode}/status` và so | — (`grep '^catalyst:' apis/ict-pis-app-service/api.yaml` hiện rỗng, đúng trạng thái blocker) |
| F-22 (P2) | Giữ không đặt `upstreamErrors`. Ghi đánh đổi + đề xuất, test ghim | Cơ chế aegis chỉ có **một** chế độ `status-only` (`scripts/build.py` lint: "upstreamErrors takes status-only"; Lua thay toàn bộ body bằng `{"error":{"status":n,…}}`). Không có allowlist mã / khoá lỗi. Dùng `status-only` sẽ mất `PISCoreAPI:00404`: mọi lỗi nghiệp vụ pis-core là ABP 403, nên workflow không còn phân biệt «không có giao dịch» với lỗi khác (AD-5). Vì vậy giữ thân lỗi ABP đi qua; mô tả tool đã dặn «không chép câu lỗi»; phía AgentOS chỉ giữ mã / status (F-4). **Đề xuất aegis** (ngoài phạm vi thư mục này, cần issue aegis riêng): chế độ `upstreamErrors: code-only` giữ `error.code` khớp regex allowlist (ví dụ `^[A-Za-z]+:[0-9]{5}$`), bỏ `message` / `details` / `validationErrors`; rồi chuyển API này sang. Ghi trong `api.yaml` | `ict_pis_read_test.py`: `test_the_403_body_reaches_the_caller` (thêm `build.upstream_errors(api) == []`), **mới** `test_no_error_code_allowlist_mode_exists_yet` (lint nhận API hiện tại, lint từ chối `upstreamErrors: code-only`; ngày aegis có chế độ đó thì test đỏ, nhắc chuyển), **mới** `test_the_model_is_told_not_to_copy_the_error_text` |
| F-25 (P2) | Sửa | Mô tả theo đúng 5 kind và contract **bản cuối** của agentos-mcps (`ams-inc-12-1-aegis-g8-fix1-mcps.md` + `servers/ict-log-center/openapi.json` hiện tại). `openapi.yaml`: summary (thêm «HTTP PIS gọi NCC (method, status, path đã che)… không host»), `size` (dòng thuộc một kind), `total` (mô tả mới: số dòng thuộc một kind, cận trên), `path` (mọi dòng che đoạn giống mã / key), `method` («http / partner_http»), `status` (http của PIS Integration / partner_http của NCC), comment PII đầu file. `tools.yaml`: mô tả tool nêu đủ 5 kind có giải nghĩa (thêm `partner_http`), method / status / path cho cả `partner_http`, `size` / `total` theo kind; comment đầu file. Cấu trúc (field, kiểu, enum, required, giới hạn, select) không đổi | `ict_log_pis_partner_calls_test.py` (dưới) + `log_center_multi_chain_test.py` cũ |
| F-27 (P3) | Sửa | Assert URL bằng `assertEqual` đúng nguyên chuỗi `http://kong-ai/ict-pis-app-service/api/v3/transaction/{{replace "+" "%20" (urlquery .args.orderCode)}}/status` (bỏ nhánh `or … in url` luôn đúng) | `test_the_model_fills_the_order_code_only` |
| F-31 (P3) | Sửa bằng snapshot | Quy ước aegis: test không đọc repo khác (docstring các test `*_read_test.py`, `log_center_multi_chain_test.py`). Nên thêm fixture `tests/ict_log_pis_partner_calls_snapshot.json` = operation của `openapi.json` agentos-mcps đã chuẩn hoá (inline `$ref`, bỏ `title`), và test mới `tests/ict_log_pis_partner_calls_test.py` so operation trong `openapi.yaml` aegis với snapshot (operationId, summary, schema request, schema 200, mô tả từng status), server tool = `x-mcp-server`, 5 kind có giải nghĩa trong mô tả tool, select = đúng key hit / answer. Thêm một test so snapshot với file thật khi có `AGENTOS_MCPS_OPENAPI=<agentos-mcps>/servers/ict-log-center/openapi.json`; không có biến thì **skip có lý do**. Cập nhật snapshot: `AGENTOS_MCPS_OPENAPI=… python3 -I tests/ict_log_pis_partner_calls_test.py --write-snapshot`, rồi chép thay đổi vào `openapi.yaml` / `tools.yaml` (cách làm ghi ở docstring) | 5 test; mutation: bỏ giải nghĩa `partner_http` trong mô tả tool ⇒ đỏ; đổi enum `partner_http` ⇒ đỏ; trả mô tả `method` về «Chỉ dòng http» ⇒ đỏ. Lần chạy đầu test đã bắt được 3 mô tả mcps vừa đổi song song (size / total / path) |
| F-26 (P2) | **Không làm trước deliver** | Upstream CI `http://ci-kong.ict.frt.local/ict-pis-app-service` chưa gọi thử, chưa có PROD. Là việc của **E2E T-11**: sau deliver CI gọi 1 mã thật + 1 mã không có (kỳ vọng 403 `PISCoreAPI:00404`) + nếu được 1 ca 5xx, ghi thân lỗi thật (bổ sung cho F-22), ghi ngày vào comment upstream; PROD qua MR go-live riêng (`x-a0.prod`, `timeoutsSource`, `prod-hosts.txt`). Đã ghi trong comment `api.yaml` | `check_gateway` / gọi tool CI ở T-11 |

## File đổi

A (`git -C aegis status --short`, so với handoff stage 1 chỉ đổi nội dung các file chưa track):
```
 M kong-routes/README.md                              (không đổi trong fix này)
 M kong-routes/tests/data_class_test.py               (không đổi trong fix này)
?? kong-routes/apis/ict-pis-app-service/              api.yaml (F-21 blocker, F-22 đánh đổi, F-26), openapi.yaml (F-21)
?? kong-routes/tests/ict_pis_read_test.py             F-27, F-22 (6 → 8 test)
```
B (`git -C aegis-wt-pis-partner-calls status --short`):
```
 M kong-routes/apis/ict-log-center/api.yaml           (không đổi trong fix này)
 M kong-routes/apis/ict-log-center/openapi.yaml       F-25
 M kong-routes/apis/ict-log-center/tools.yaml         F-25
 M kong-routes/tests/log_center_multi_chain_test.py   (không đổi trong fix này)
?? kong-routes/tests/ict_log_pis_partner_calls_test.py      F-31 (mới)
?? kong-routes/tests/ict_log_pis_partner_calls_snapshot.json F-31 (mới, snapshot agentos-mcps 19/11/2026 sau fix1-mcps)
```

## Output gate

Chạy trong `kong-routes` mỗi cây: `uv run --no-project --with pyyaml python scripts/build.py lint`, rồi mọi
`tests/*_test.py` trừ `*_kong_test.py` và `pre_function_test.py` (`uv run --no-project --with pyyaml python -I <test>`).
Gốc so sánh: worktree tạm (scratchpad, đã gỡ) ở `origin/main` 37ca1252 (cho A) và !321 2123fccf (cho B).

```
### base origin/main 37ca1252
lint: 31 API(s), 151 tool(s), 1 existing MCP server(s), ok
== tests pass=33 fail=3 red: deliver_in_cluster_test.py egress_access_test.py proxy_catalog_test.py
### A feat/ict-pis-read (sau fix)
lint: 32 API(s), 152 tool(s), 1 existing MCP server(s), ok
== tests pass=34 fail=3 red: deliver_in_cluster_test.py egress_access_test.py proxy_catalog_test.py
### base !321 2123fccf
lint: 31 API(s), 148 tool(s), 1 existing MCP server(s), ok
== tests pass=29 fail=2 red: deliver_in_cluster_test.py egress_access_test.py
### B feat/ict-log-pis-partner-calls (sau fix)
lint: 31 API(s), 149 tool(s), 1 existing MCP server(s), ok
== tests pass=30 fail=2 red: deliver_in_cluster_test.py egress_access_test.py
```

**0 test đỏ mới** (danh sách đỏ trùng gốc; đỏ sẵn do macOS: `._scripts` AppleDouble, `/usr/bin/bash`, như handoff
stage 1). B thêm 1 file test (29 → 30 pass).

Test chạm:
```
A ict_pis_read_test: Ran 8 tests  OK
A data_class_test: Ran 19 tests  OK
A upstream_errors_test: Ran 5 tests  OK
B ict_log_pis_partner_calls_test: Ran 5 tests  OK (skipped=1)      # không có AGENTOS_MCPS_OPENAPI
B ict_log_pis_partner_calls_test (AGENTOS_MCPS_OPENAPI=…/agentos-mcps/servers/ict-log-center/openapi.json): Ran 5 tests  OK
B log_center_multi_chain_test: Ran 11 tests  OK
B ict_log_errors_test: Ran 5 tests  OK
```

## Việc còn lại

1. F-21: line-ict / B cung cấp ref Catalyst của pis-app ⇒ thêm `catalyst:` + so `openapi.yaml` với `catalog.get-api-spec`. Chưa có thì T-2 chưa merge được.
2. F-22: mở issue aegis cho chế độ `upstreamErrors: code-only` (allowlist mã lỗi); khi có, chuyển `ict-pis-app-service` sang và sửa `test_no_error_code_allowlist_mode_exists_yet`.
3. F-26: E2E T-11 (gọi thử CI, ghi thân lỗi thật).
4. agentos-mcps đổi operation `searchPisPartnerCallLogs` lần nữa ⇒ chạy lại test với `AGENTOS_MCPS_OPENAPI`, `--write-snapshot`, sync `openapi.yaml` / `tools.yaml`.
