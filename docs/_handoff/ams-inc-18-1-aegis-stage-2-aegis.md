# ams-inc-18-1-aegis — Stage 2 (phần aegis, T-3): route `ict-pos-order-read`

> Spec: docs/specs/ams-inc-18-1-aegis.html (bản nháp 9) · AD-17, AD-18, AD-20, AD-23, R-5 · Issue AgentOS #2307
> Trạng thái: code xong trong worktree, CHƯA commit / push / issue / MR.

## Worktree / nhánh / base
- Worktree: `~/Workspaces/work/agentos/aegis-wt-pos-order`, nhánh `feat/ict-pos-order-read`.
- Base: `origin/main` @ `19df0a1e` (KHÔNG xếp chồng !321).
  Lý do: cơ chế aegis gọi service agentos-mcps trên !321 chỉ là upstream HTTP tới route Kong CI của ICT
  (`http://ci-kong.ict.frt.local/<service>-api`) + `healthPath` — cả hai đã có trên main (`ci-kong.ict.frt.local` dùng
  ở `ict-new-payment-gw`, `ict-be-rsa-v2-service`…; `healthPath` có trong `build.py`). !321 chỉ đổi thư mục
  `ict-log-center`, route mới độc lập. Chỉ mượn quy ước của !321: owner `group:default/aegis-platform`, không
  `catalyst`, tên route `/<service>-api`.
- Xung đột khi merge (chỉ văn bản): `tests/data_class_test.py` (đếm `("pii",)` 21→22; nhánh `feat/ict-pis-read`
  cũng đổi 21→22 ⇒ ai merge sau sửa thành 23), bảng API trong `kong-routes/README.md`,
  `docs/guide/api/expose-api-as-tool.md` (!321 cũng sửa bảng này).

## File đổi
- Mới `kong-routes/apis/ict-pos-order/api.yaml`: `name/path ict-pos-order`, owner `group:default/aegis-platform`,
  không `catalyst` (theo !321), `kind: business`, `auth: lc-sso-user`, `tenants: [fsh]`, `ratePerMinute: 30`,
  `timeouts.readMs 12000` (2 câu × 5 s trên 1 đích CI), `healthPath: /healthz`.
- Mới `kong-routes/apis/ict-pos-order/openapi.yaml`: 1 operation `GET /v1/ict/pos/orders/{orderCode}/status`
  (`operationId getPosOrderStatus`), `orderCode` `^[A-Za-z0-9]{20,32}$`, query `shop_code` `^[0-9]{5}$`,
  `created_after` date-time; 200 `PosOrderStatus` / `SyncRow` / `PosDocument`; 422, 503. Đầu file ghi PII và A0
  (service không tự kiểm token ⇒ Kong AI lc-sso là kiểm tra danh tính duy nhất, như ict-new-payment-gw).
- Mới `kong-routes/apis/ict-pos-order/tools.yaml`: server `ict-pos-order-read` (`dataClass: [pii]` — quy ước repo:
  server trạng thái đơn khách như `ict-order-read`, `lc-order-read` là pii, chưa chắc ⇒ mức cao), tool
  `getPosOrderStatus`, args `orderCode` (path, bắt buộc), `shop_code`, `created_after` (query, tuỳ chọn). Mô tả
  tiếng Việt: kết quả là trạng thái đồng bộ OMS → POS và trạng thái chứng từ POS; `found:false` = POS chưa có bản
  ghi đồng bộ (chưa nhận HOẶC đồng bộ lỗi, không phân biệt được); bảng 9 mã DocStatus; `pos` rỗng/null = chưa có
  chứng từ.
- Mới `kong-routes/tests/ict_pos_order_read_test.py` (8 test): 1 server / 1 tool / 1 path / chỉ `get`; delegation
  `{readOnly, user-token, business, [pii]}`, auth/tenant/owner, không catalyst; chỉ upstream `ci` đúng URL, không
  `x-a0`; URL template đầy đủ (escape path, 2 query tuỳ chọn); pattern input; select = đúng tập khoá R-5 (`keys()`),
  regex cấm (phone/request/response/card/lictrad/address/imei/employee/docentry/customer/email/tax…); khoá select ==
  thuộc tính schema 200; mô tả nói rõ nghĩa `found false`.
- Sửa `kong-routes/tests/data_class_test.py` (thêm `ict-pos-order-read: [pii]`, đếm pii 22),
  `kong-routes/README.md`, `docs/guide/api/expose-api-as-tool.md` (dòng bảng API).

## `response.select` cuối
```
{found:found,target:target,sync_rows:sync_rows.#.{order_status:order_status,order_status_name:order_status_name,doc_type:doc_type,doc_type_name:doc_type_name,order_channel:order_channel,created_at:created_at},sync_completed_at:sync_completed_at,pos:{doc_status:pos.doc_status,status_label:pos.status_label,doc_type:pos.doc_type,doc_date:pos.doc_date,created_at:pos.created_at,updated_at:pos.updated_at,shop_code:pos.shop_code,source:pos.source},doc_entry_present:doc_entry_present}
```
Lưu ý: `pos: null` của service ra `{}` qua gjson (khoá thiếu bị bỏ); mô tả tool đã dặn model. Thư viện / mock AgentOS
(`ict-pos-order-read.json`) nên chấp nhận cả `{}` và `null` cho `pos` (hoặc mock trả `{}` cho nhánh không chứng từ).
Chưa chạy render gjson thật của Higress (chỉ test văn bản, như các test khác).

## Upstream
- `ci: http://ci-kong.ict.frt.local/ict-pos-order-api` — ĐỀ XUẤT theo mẫu !321 (`/ict-log-center-api`); route do ICT
  DevOps tạo khi service deploy CI (T-3b). TODO trước merge.
- `prod`: không thêm (cần login chỉ đọc prod OQ-20, rồi MR go-live: `x-a0.prod`, `timeoutsSource`, `prod-hosts.txt`).

## Contract
Viết THEO SPEC (R-5, AD-17, AD-18): lúc làm, `agentos-mcps-wt-pos-order/servers/ict-pos-order/` chưa có
`openapi.json` (chỉ có settings/db/metrics/errors, chưa có app/route; thư mục chưa commit). **Cần đồng bộ khi
openapi.json xong**: tên tham số query (`shop_code`, `created_after`), pattern, kiểu từng trường, mã lỗi (422/503),
path `/healthz`. Test `test_the_allowlist_is_the_200_schema_of_the_service` sẽ đỏ nếu schema 200 chép từ service
khác tập khoá select.

## Lint / test (macOS, trong `kong-routes`)
- `uv run --no-project --with pyyaml python scripts/build.py lint` → `lint: 32 API(s), 152 tool(s), 1 existing MCP server(s), ok`
- `build.py build ci` → 32 Kong service, 53 MCP server; `build/ci/mcp/ict-pos-order-read.yaml` có.
- `tests/ict_pos_order_read_test.py` → `Ran 8 tests … OK`; `tests/data_class_test.py` OK.
- Toàn bộ `tests/*_test.py`: base origin/main 33 OK / 6 đỏ; nhánh 34 OK / 6 đỏ — cùng 6 đỏ sẵn trên macOS, không đỏ
  mới: `deliver_in_cluster` (file `._scripts`), `egress_access`, `proxy_catalog` (`/usr/bin/bash` không có),
  `mcp_system_key_kong`, `pre_function`, `service_key_kong` (docker image `harbor.frt.vn/ecc/aegis/kong` không chạy).

## Việc còn lại
1. Issue aegis (GitLab aegis, theo `docs/agents/issue-tracker.md`) cho route `ict-pos-order-read` trước commit/MR.
2. Đồng bộ `openapi.yaml` với `servers/ict-pos-order/openapi.json` khi service sinh xong (ghi commit agentos-mcps).
3. Xác nhận route CI của ICT Kong (`/ict-pos-order-api`) sau T-3b; gọi thử không token (A0) và ghi ngày vào đầu
   openapi.yaml.
4. Catalyst: không áp dụng (service AgentOS sở hữu, như ict-log-center !321) — nếu reviewer aegis đòi entity thì
   ghi BLOCKER như ict-pis-read F-21. Owner `aegis-platform` cũng theo !321; xác nhận với B/aegis nếu muốn owner khác.
5. `x-a0.prod` + upstream prod chỉ ở MR go-live sau OQ-20.
6. Phía AgentOS (T-3 phần còn lại): thư viện `mcp_ict_pos_order_read_get_pos_order_status@1.0.0`, mock
   `ict-pos-order-read.json` (lưu ý `pos` `{}`), `mcp-mocks.yaml`, `dwf_catalog*.py`, `dwf_server_notes.py`.
