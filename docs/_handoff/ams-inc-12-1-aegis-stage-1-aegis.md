# ams-inc-12-1-aegis — Stage 1 — S1-AEGIS (T-2 + phần aegis của T-3)

> 2026-11-19 · repo aegis · CHƯA commit / push / issue / MR (theo lệnh orchestrator)

## Lệch so với brief (cần orchestrator / B biết)

1. **Tool log không đăng ký được trên `main`.** Mẫu `searchPisCancelErrorLogs` / `searchReturnHomeLogs` chỉ có trên nhánh
   `feat/ict-log-center-agentos-mcps` = **MR !321 (Draft, chưa merge)**: trên `main`, `apis/ict-log-center` vẫn gọi thẳng
   Elasticsearch, không có route REST agentos-mcps. Nên tách **2 nhánh**:
   - A `feat/ict-pis-read` (từ `origin/main` 37ca1252): T-2 `ict-pis-read`, độc lập.
   - B `feat/ict-log-pis-partner-calls` (xếp chồng lên !321 @ 2123fccf, worktree
     `~/Workspaces/work/agentos/aegis-wt-pis-partner-calls`): T-3 phần aegis. Chỉ merge được sau !321.
2. **`ict-log-center-prod` KHÔNG sửa.** Ở !321 lẫn `main`, PROD vẫn gọi thẳng ES (không có upstream agentos-mcps), và
   `searchPisCancelErrorLogs` / `searchReturnHomeLogs` cũng KHÔNG có trên PROD ("PROD (ict-log-center-prod) is unchanged",
   commit !321). Làm "đúng cách" như hai tool mẫu nghĩa là chỉ CI. Thêm `logs-prod-ict-pis-integration*` vào keyScope PROD
   mà không có tool đọc index đó là sai quy ước (keyScope = index của các path). PROD cần một MR riêng chuyển
   `ict-log-center-prod` sang agentos-mcps (sau !321).
3. **`kind` của hit:** coordinator nói 5 giá trị (có `partner_http`), nhưng `servers/ict-log-center/openapi.json` (working
   tree agentos-mcps `feat/ict-pis-partner-calls`, chưa commit) và code chỉ có 4: `controller_request, partner_request,
   partner_response_type, http`; không có `partner_http` ở đâu cả. aegis chép đúng openapi.json (4 giá trị). Nếu S1-MCPS
   thêm giá trị thứ 5 thì sửa enum ở `apis/ict-log-center/openapi.yaml` (select không đổi).

## Nhánh và file đổi

Đề xuất tên khi có issue aegis: `feat/<N>-ict-pis-read`, `feat/<N>-ict-log-pis-partner-calls` (quy ước
`feat/<issue>-<slug>`, ví dụ `feat/341-mcp-proxy-sync-ci-enable`).

A, `git -C aegis status --short`:
```
 M kong-routes/README.md                     # thêm dòng ict-pis-app-service vào bảng "API hiện có"
 M kong-routes/tests/data_class_test.py      # "ict-pis-read": ["pii"], số server pii 21 -> 22
?? kong-routes/apis/ict-pis-app-service/     # api.yaml, openapi.yaml, tools.yaml
?? kong-routes/tests/ict_pis_read_test.py    # 6 test
```
B, `git -C aegis-wt-pis-partner-calls status --short`:
```
 M kong-routes/apis/ict-log-center/api.yaml        # keyScope + logs-ci-ict-pis-integration.search-* (kèm lý do)
 M kong-routes/apis/ict-log-center/openapi.yaml    # operation searchPisPartnerCallLogs + dòng PII ở header
 M kong-routes/apis/ict-log-center/tools.yaml      # tool searchPisPartnerCallLogs, server ict-log-read
 M kong-routes/tests/log_center_multi_chain_test.py  # contract + test không body, size 1–20, x-log-index
```

## T-2: `ict-pis-read`

- Thư mục `kong-routes/apis/ict-pis-app-service/`, owner `group:default/line-ict`, `kind: business`, `auth: lc-sso-user`,
  `tenants: [fsh]`, `ratePerMinute: 60`, server `ict-pis-read`, `dataClass: [pii]` (AD-3).
- Tool `getTransactionStatusByOrderCode` = `GET /api/v3/transaction/{orderCode}/status`, arg `orderCode` (path, bắt buộc).
  URL sinh ra: `http://kong-ai/ict-pis-app-service/api/v3/transaction/{{… urlquery .args.orderCode}}/status`.
- Nguồn (RAI, pis-app gitlab:2980 @ 8bed7ea): controller `src/modules/transaction-v2/controllers/transaction-v3.controller.ts:38-49`
  (`@Get(':internalReferenceCode/status')`), service `transaction-v3.service.ts:99-109` (một lần đọc pis-core, không ghi),
  mapper `mapper.service.ts:122-199`, DTO `finish-transaction.dto.ts:70-116`, envelope `TransformInterceptor`
  (`app.module.ts:83`) → `{status, message, data}`.
- A0: `APP_GUARD AuthGuard` bị comment (`app.module.ts:70-73`), controller không có guard ⇒ Kong AI là cổng kiểm duy nhất.
- KHÔNG đặt `upstreamErrors: status-only`: workflow phải đọc `error.code` `PISCoreAPI:00404` từ lỗi tool (AD-5); test ghim.
- Không mở các operation khác của controller v3 (GET theo transactioncodes, GET check/{transactionCode}, mọi POST/PUT
  create/update/finish/adjust/return/filter): lý do ghi ở đầu `openapi.yaml`.
- `catalyst:` chưa có (không tra được Catalyst từ máy này): TODO trước merge. `openapi.yaml` viết từ code, chưa chụp
  Catalyst: TODO trước merge.

Select cuối (đúng AD-4 "Giữ"):
```
{internalReferenceSystem:data.internalReferenceSystem,internalReferenceCode:data.internalReferenceCode,internalReferenceStatus:data.internalReferenceStatus,internalReferenceStatusName:data.internalReferenceStatusName,shopCode:data.shopCode,transactions:data.transactions.#.{type:type,transactionClassification:transactionClassification,transactionCode:transactionCode,transactionStatus:transactionStatus,transactionStatusName:transactionStatusName,lastModificationTime:lastModificationTime,sku:detail.sku,skuName:detail.skuName,providerCode:detail.providerCode,totalPaid:detail.totalPaid,quantity:detail.quantity}}
```
Test ghim không có: customer*, shopName/Address, creationBy*, lastModificationBy*, phoneNumber, contract*, imei, cards,
sims, softwareKeys, bills, dataContracts, disbursement, topUpEWallet, internalEmployee, extraProperties, payments,
vouchers, providerName, totalBillAmount, totalFee, price, url, pin, serial.

### Upstream
- `ci: http://ci-kong.ict.frt.local/ict-pis-app-service` — bằng chứng: Jira ICT FI-3289, FI-3668 (route Kong
  `/ict-pis-app-service` trên CI/UAT/PROD của ICT, ghi là `ci-offline-kong`), host service `ci-pis-app-service.ict.frt.local`
  (pis-app `transaction.http`, WF2-822), Confluence "K8S OFFLINE" (CI Kong = `ci-kong.ict.frt.local`), cùng host CI Kong
  của `ict-be-rsa-v2-service` / `ict-new-payment-gw`. **Chưa gọi thử từ VPN hay Kong AI CI: unverified, kiểm khi deliver.**
- `prod`: **KHÔNG thêm.** Ứng viên `http://aws-ict-kong-dp-proxy.ict.frt.local/ict-pis-app-service` (Kong PROD của các API
  ICT khác) unverified: chưa đọc Catalyst gateway-routes, chưa đo `x-a0.prod`; lint đòi `x-a0.prod` + `timeoutsSource` +
  `prod-hosts.txt` ⇒ chỉ qua MR go-live PROD. Không có IP trong file.

## T-3 (phần aegis): `searchPisPartnerCallLogs`

- Server `ict-log-read` (không phải `ict-log-errors`: không trả câu chữ tự do, AD-13), `POST /v1/ict/pis-integration/partner-calls/search`,
  args body `phrase` (bắt buộc), `from`, `to` (bắt buộc), `size` (tuỳ chọn, 1–20, mặc định 20), `readOnly` như các tool tìm kiếm.
- `x-log-index: logs-ci-ict-pis-integration.search-*` (= `PIS_PARTNER_INDEX[CI]` của agentos-mcps `pis_partner.py`).
- Select: `{hits:hits.#.{id:id,ts:ts,kind:kind,partner_client:partner_client,path:path,method:method,status:status,response_type:response_type},total:total,partial:partial}`
  (= đúng key của `PisPartnerCallsAnswer` / `PisPartnerCallHit`; test ghim select = schema 200 và không có body/header/url/message/detail).
- **keyScope:** khoá Elasticsearch (`X-Log-Api-Key`, của bên gọi) thuộc API `ict-log-center`, không thuộc từng server, nên
  `ict-log-read` dùng cùng khoá với `ict-log-errors`. CI đã có `logs-ci-ict-pis-integration*` (bao index của tool mới) từ
  !321; thêm dòng `logs-ci-ict-pis-integration.search-*` vì test ghim mỗi `x-log-index` có trong keyScope; lý do ghi trong
  `api.yaml`. PROD: xem lệch 2 (chưa có tool nào trên PROD dùng index pis-integration; `logs-prod-ict-pis-integration*`
  thêm cùng MR chuyển PROD sang agentos-mcps).
- Upstream: như !321 (`http://ci-kong.ict.frt.local/ict-log-center-api`, TODO của !321: ICT DevOps tạo route).

## Exit gate: test kong-routes (README "Thử local": `build.py lint`, build, mọi `tests/*_test.py` trừ `*_kong_test.py`, `pre_function_test.py`)

Python 3.15 + pyyaml 6.0.3 (venv scratchpad), macOS.

| Lần chạy | lint | build ci / prod | file test pass / fail | file đỏ |
|---|---|---|---|---|
| `origin/main` 37ca1252 (baseline) | ok, 31 API, 151 tool | 52 / 48 MCP server | 33 / 3 | deliver_in_cluster, egress_access, proxy_catalog |
| A `feat/ict-pis-read` | ok, 32 API, 152 tool | 53 / 48 | 34 / 3 | cùng 3 file |
| !321 2123fccf (baseline) | ok, 31 API, 148 tool | 50 / 46 | 29 / 2 | deliver_in_cluster, egress_access |
| B `feat/ict-log-pis-partner-calls` | ok, 31 API, 149 tool | 50 / 46 | 29 / 2 | cùng 2 file |

**0 đỏ mới.** Các file đỏ sẵn là do máy macOS: `._scripts` (AppleDouble) trong `deliver_in_cluster_test`, các test gọi
`/usr/bin/bash` (không có trên macOS) trong `egress_access_test` / `proxy_catalog_test`. Test chạm trực tiếp:
`ict_pis_read_test.py` 6 OK, `data_class_test.py` 19 OK, `log_center_multi_chain_test.py` 11 OK, `ict_log_errors_test.py` OK.
(`deploy/ci/smoke_ci_test.py` đỏ hàng loạt trên cả hai nhánh vì môi trường shell; không thuộc kong-routes, không chạm.)

Chạy lại: `~/…/scratchpad/run_kr.sh <kong-routes dir>` (script tạm, cần venv pyyaml), hoặc như README:
`python3 scripts/build.py lint` và vòng `for t in tests/*_test.py …` trên runner `aegis-check`.

## Việc còn lại

1. Issue aegis (1 hoặc 2): "ict-pis-read: trạng thái giao dịch PIS theo mã đơn (AgentOS #2302 T-2)" và "ict-log-read:
   searchPisPartnerCallLogs (T-3, sau !321)". Đổi tên nhánh theo số issue, commit, MR (B duyệt trước khi commit).
2. Người duyệt bên **line-ict** trong MR A: xác nhận route `/ict-pis-app-service` trên `ci-kong.ict.frt.local`, ref
   Catalyst, A0 (không có guard), và không vấn đề khi Kong AI gọi `GET /api/v3/transaction/{orderCode}/status`.
3. Trước merge A: `catalog.get-api-spec` để thêm `catalyst:` và so `openapi.yaml`; sau deliver CI: gọi thử 1 mã thật + 1 mã
   không có (kỳ vọng 403 `PISCoreAPI:00404`), ghi ngày vào comment upstream.
4. MR B chỉ sau khi !321 merge (merge `origin/main` vào trước khi báo sẵn sàng); đồng bộ enum `kind` nếu agentos-mcps đổi.
5. PROD (cả hai): MR go-live riêng (A: upstream prod + x-a0.prod + timeoutsSource; B: chuyển `ict-log-center-prod` sang
   agentos-mcps, thêm `logs-prod-ict-pis-integration*` và tool).
6. Review skill `review-kong-routes` (D1/D2 dataClass) trước merge.
