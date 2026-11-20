# ams-inc-12-1-aegis — Stage 1 — S1-MCPS (T-3, phần REST)

Ngày 2026-11-19. Repo `agentos-mcps`, chỉ sửa `servers/ict-log-center/**`. Chưa commit, chưa push, chưa MR.

> **Bản 2 (theo quyết định orchestrator):** giữ bộ 4 kind của brief, và thêm kind thứ 5 `partner_http` cho dòng "HttpClient Request/Respone". Các mục dưới đây đã cập nhật theo bản 2.

## Nhánh
- Nhánh local mới: `feat/ict-pis-partner-calls`, tách từ `origin/ci` `c77cc82` ("Merge branch 'feat/replace-with-aegis' into 'ci'").
- Lý do chọn nền: `main` chỉ có `8c65901 Initial commit`. Tool INC-09.1 `searchPisCancelErrorLogs` (commit `1ce88f6`, `6a8eb9d`, `0f316da`) đã vào `ci` qua merge `c77cc82`. Nhánh `feat/replace-with-aegis` đã được merge hết vào `ci`, nên nhánh này không cần MR !571 / nhánh INC-09.1 nào khác. MR sau này nhắm vào `ci`.

## File đổi
| File | Đổi |
|---|---|
| `src/ict_log_center/pis_partner.py` (mới) | index theo `LOG_ENV`, query cố định, phân loại `kind`, cắt tên lớp, `to_utc` |
| `src/ict_log_center/schemas.py` | `PisPartnerCallsRequest` (phrase, from, to, size 1–20 mặc định 20), `PisPartnerCallHit`, `PisPartnerCallsAnswer` |
| `src/ict_log_center/app.py` | `PIS_PARTNER_ENDPOINTS` (1 route), thêm vào `ENDPOINTS` |
| `openapi.json` | sinh lại (thêm 1 path, 20 path tổng) |
| `README.md` | mục "Tool INC-12.1", tổng 20 operation, ghi chú keyScope |
| `tests/test_pis_partner.py` (mới) | 58 test |
| `tests/test_aegis_parity.py` | loại tool mới khỏi tập "16 tool aegis" |
| `tests/test_api.py` | 19 → 20 path |

Không đổi: `fixtures/aegis_bodies.json` (sinh từ `tools.yaml` aegis, chỉ cho 16 tool aegis có sẵn; tool INC-09.1 cũng không có trong đó), `chart/values.yaml` (index chọn theo `LOG_ENV` trong code, không có cấu hình index theo chart), keyScope (index mới nằm trong pattern pis-integration đã khai: `logs-ci-ict-pis-integration.search-*` ⊂ `logs-ci-ict-pis-integration*`).

## Contract cuối
`POST /v1/ict/pis-integration/partner-calls/search`, operationId `searchPisPartnerCallLogs`, `x-mcp-server: ict-log-read`, tag `pis-integration`. Auth và mã lỗi giống các route khác (400 `invalid_arguments`, 401/403, 502, 504 `transient`). Route chỉ nhận POST, theo cùng kiểu các route log hiện có.

Request:
```json
{"phrase": "<transactionCode>", "from": "2026-11-18T00:00:00+07:00", "to": "2026-11-19T23:59:59+07:00", "size": 20}
```
- `phrase` bắt buộc, `^[A-Za-z0-9_-]{4,40}$`. `from`/`to` là ISO-8601 có múi giờ, `from ≤ to`. `size` tuỳ chọn, 1–20, mặc định 20 (`null` = mặc định). Thêm khoá lạ ⇒ 400 `unknown_argument`.

Response (lấy từ dữ liệu CI thật 18/11/2026, giao dịch key phần mềm, đã bỏ id):
```json
{"hits": [
  {"id": "<es _id>", "ts": "2026-11-18T14:56:28.030439Z", "kind": "controller_request", "path": "/api/softwarekey/v1/create"},
  {"id": "<es _id>", "ts": "2026-11-18T14:56:28.071446Z", "kind": "partner_request", "partner_client": "MicrosoftEndpointClient", "path": "/api/softwarekey/v1/create"},
  {"id": "<es _id>", "ts": "2026-11-18T14:56:28.245151Z", "kind": "partner_response_type", "path": "/api/softwarekey/v1/create", "response_type": "MicrosoftResponse+GetSoftwareKeysResponse"},
  {"id": "<es _id>", "ts": "2026-11-18T14:56:28.256197Z", "kind": "http", "path": "/api/softwarekey/v1/create", "method": "POST", "status": 200}
], "total": 4, "partial": false}
```
- `kind` ∈ {`controller_request`, `partner_request`, `partner_response_type`, `http`, `partner_http`}. Trường không có trên dòng log thì bỏ khỏi hit, giống các tool khác.
- `method` và `status` có ở dòng `http` (status của API PIS Integration) và dòng `partner_http` (status NCC trả).
- `partner_http`, ví dụ PROD topup: `{"ts":"2026-11-16T08:02:52.230536Z","kind":"partner_http","path":"/UniGWS.asmx","method":"POST","status":200}`.
  - `path` là path NCC: bỏ query string và `#…`.
  - Đoạn path bị thay bằng `{id}` khi có ≥ 4 chữ số liền, hoặc bằng `phrase` (không phân biệt hoa thường), hoặc là hex/UUID ≥ 16 ký tự. Ví dụ `/policy/v1/contracts/{id}`.
  - Path có ký tự ngoài `[A-Za-z0-9/_.-]` thì bỏ hẳn.
  - Không bao giờ trả host, query, header, body, messageTemplate.
- **Quy tắc nội bộ / NCC (cố định):**
  - Dòng HttpClient có `fields.Host` là `*.svc.cluster.local` hoặc tên một nhãn (không có dấu chấm, có thể kèm scheme/port) ⇒ gọi service FRT trong cluster ⇒ `kind: http`.
  - Host khác ⇒ `partner_http`. Kể cả nhà cung cấp do FRT vận hành (MVNO BSS, FCIAI), vì với PIS Integration đó là NCC.
  - Host thiếu ⇒ `partner_http`.
  - Giới hạn: service nội bộ gọi qua domain công khai (vd Kong có domain) sẽ bị tính là `partner_http`. Đo trên CI và PROD 17–19/11/2026: không có dòng HttpClient nào trỏ host nội bộ cluster.
- `path` = path API của PIS Integration: `fields.Path` ở dòng `http`, `fields.RequestPath` ở các dòng khác. Không có host, không có query string, không phải URL NCC.
- `response_type` = phần tên lớp sau dấu chấm cuối. `partner_client` lấy từ message, nếu không có thì lấy từ `fields.SourceContext`, và chỉ nhận khi tên kết thúc bằng `EndpointClient`.
- Thứ tự: ES sắp mới trước + `size`, service đảo lại thành cũ trước mới sau. Vì vậy khi `total > len(hits)`, các dòng bị cắt là dòng cũ nhất, dòng mới nhất luôn được giữ.

## Query ES (cố định)
Index: CI `logs-ci-ict-pis-integration.search-*`, PROD `logs-prod-ict-pis-integration*`. URL `?size=<size>&allow_partial_search_results=false`.
```json
{"timeout": "10s", "track_total_hits": true, "sort": [{"@timestamp": {"order": "desc"}}],
 "_source": ["@timestamp", "messageTemplate", "fields.Path", "fields.RequestPath", "fields.Method", "fields.StatusCode", "fields.SourceContext", "fields.Host"],
 "query": {"bool": {"filter": [
   {"range": {"@timestamp": {"gte": "<from>", "lte": "<to>"}}},
   {"bool": {"minimum_should_match": 1, "should": [
     {"bool": {"filter": [
       {"bool": {"minimum_should_match": 1, "should": [
         {"match_phrase": {"messageTemplate": "Handeling Controller"}},
         {"match_phrase": {"messageTemplate": "Handeling begin controller"}},
         {"match_phrase": {"messageTemplate": "FetchAsync"}},
         {"match_phrase": {"messageTemplate": "Log response type"}},
         {"match_phrase": {"messageTemplate": "Log created response"}}]}},
       {"match_phrase": {"messageTemplate": "<phrase>"}}]}},
     {"bool": {"filter": [
       {"bool": {"minimum_should_match": 1, "should": [
         {"match_phrase": {"messageTemplate": "LoggerMiddleware"}},
         {"match_phrase": {"messageTemplate": "HttpClient Request/Respone"}}]}},
       {"bool": {"minimum_should_match": 1, "should": [
         {"match_phrase": {"fields.BodyRequest": "<phrase>"}},
         {"match_phrase": {"fields.QueryString": "<phrase>"}}]}}]}}]}}]}}}
```
- Ở các dòng Handeling, FetchAsync và Log response, `messageTemplate` là chuỗi đã nội suy, chứa cả body. Service đọc nó chỉ để phân loại bằng regex neo đầu chuỗi và cắt tên lớp. Nó không bao giờ có trong câu trả lời. `_source` không lấy `BodyRequest`, `BodyResponse`, `RequestHeaders`, `FullPath`, `QueryString`. Riêng `fields.Host` được đọc chỉ để áp quy tắc nội bộ/NCC, không bao giờ trả ra.
- Dòng khớp query nhưng không thuộc 5 kind thì bị bỏ khỏi `hits` (vd "Handeling CreateSoftwareKeyAsync() … Quantity", AUDIT LOG, "Got successful response"). Kiểm trên CI: với 4 giao dịch thật, `total` = số hit (4/4), không mất dòng nào.
- Không dùng `EndpointClient` làm điều kiện query, vì analyzer standard giữ `MicrosoftEndpointClient:` thành một token, nên match_phrase "EndpointClient" ra 0 hit (đã đo). Mẫu chung được bắt bằng phrase "FetchAsync" rồi regex `(?:<Prefix> )?FetchAsync <X>EndpointClient`.

## Múi giờ: cách xác minh
- Chạy trên Log Center `ict` (CI), chỉ đọc. Lấy 8 giao dịch, so `_source.@timestamp` với `docvalue_fields @timestamp (strict_date_time)`, là giá trị UTC mà ES lưu.
  - pis-integration: `_source` `2026-11-18T08:30:40.0337531+07:00`, ES `2026-11-18T01:30:40.033Z`.
  - pis.core cùng giao dịch: `_source` `2026-11-18T01:30:37.0287241+00:00`, ES `2026-11-18T01:30:37.028Z`.
  - Ở cả 8 giao dịch, pis-integration đi sau pis.core khoảng 0,3–6 s theo UTC.
- `fields.StartDate` của LoggerMiddleware cũng ghi `+07:00` và cách `@timestamp` đúng bằng thời gian thực thi. PROD (`lc-prod`) cũng ghi `+07:00`: `2026-11-13T20:27:23.68+07:00`, ES `13:27:23.685Z`.
- Kết luận: thời điểm ES lưu là đúng. "Lệch +7h" chỉ nằm ở chuỗi giờ địa phương, nên filter range theo `from`/`to` có múi giờ vẫn đúng. Service đổi `ts` sang UTC `YYYY-MM-DDTHH:MM:SS.ffffffZ`. Chuỗi không có offset được coi là UTC, giống cách ES đọc. Chuỗi không đọc được thì bỏ `ts`.
- Test: `test_to_utc` (6 case, gồm qua ngày và không offset), `test_to_utc_rejects`, `test_pis_integration_and_core_line_up_in_utc`, `test_answer_kinds_oldest_first_utc`.

## OQ-10: đóng, đã xác minh trên CI
- Trong 7 ngày trên CI có 398 dòng `FetchAsync`. Lớp client gặp: `FPTBSSEndpointClient` (SIM), `MicrosoftEndpointClient` (key), `PayooEndpointClient` (topup `/api/v1/topup-card/create-transaction`, `/topup-product`), `VietcombankEndpointClient`, và `VinaphoneEndpointClient` có tiền tố ("Vinaphone FetchAsync …"). Tất cả cùng dạng `FetchAsync <X>EndpointClient`.
- Topup Payoo trên CI: dòng controller là "Handeling begin controller create-transaction request …", không phải "Handeling Controller". Dòng response là "Log created response Order […] type [FRTTMO.PISIntegration.Payoo.PayooResponse+PayCode]", không phải "Log response type". Query và regex đã thêm cả hai dạng. Chạy thật ra đủ 4 kind (`partner_client` = `PayooEndpointClient`, `response_type` = `PayooResponse+PayCode`).
- Thu hộ (pay-bill) và VNPAY: trên CI 7 ngày không có dòng FetchAsync nào. Những mẫu này dựa trên mẫu chung và vẫn **unverified**.
- **PROD (phát hiện quan trọng):** `logs-prod-ict-pis-integration-<date>` chỉ ghi LoggerMiddleware, HttpClient Request/Respone và một ít Error. Kiểm 13–19/11/2026: 0 dòng "Handeling Controller", 0 dòng "Log response type", và chỉ 1 dòng FetchAsync (Error, FCIAI). Bản 2 thêm `partner_http`, nên trên PROD tool trả `partner_http` + `http`.
  - Chạy thật bản 2 trên PROD, mỗi giao dịch ra 2 hit:
    - topup: `partner_http` POST 200 `/UniGWS.asmx`, rồi `http` POST 200;
    - pay-bill: `partner_http` POST 200 `/UniGWS.asmx`, rồi `http` POST 200;
    - key phần mềm: `partner_http` GET 200 (path NCC), rồi `http` POST 200.
  - Chạy thật bản 2 trên CI:
    - Microsoft: 4 kind, không có dòng HttpClient mang mã;
    - Payoo: 5 hit gồm `partner_http` POST 200.
  - Không lộ: không có mã, không có dãy ≥ 9 chữ số, không có `?`, không có host nào (so với danh sách host thật) trong câu trả lời.
  - Hệ quả cho AD-14 (W3 nên cân nhắc): trên PROD không có `partner_request`. Tín hiệu "gọi NCC thất bại" nên dựa trên `partner_http` status ≥ 400 hoặc `http` status ≥ 400. Luật "có partner_request mà không có response sau" chỉ áp được trên CI.
- Rà rò rỉ khi chạy thật: không có `phrase`, không có dãy ≥ 9 chữ số, không có body nào trong câu trả lời (4 giao dịch CI và 2 giao dịch PROD).

## Lệch spec / việc cho orchestrator (không tự đổi)
1. **Tên `kind`:** spec AD-13 ghi `kind (request_partner | response | http)`, AD-14 dùng `request_partner`. Brief S1-MCPS ghi `{controller_request, partner_request, partner_response_type, http}` và service theo brief. S1-W3 (mock `ict-log-read.json`, golden) và luật AD-14 phải dùng cùng bộ tên này. Cần sửa AD-13/AD-14 trong spec cho khớp.
2. **Đã xử lý ở bản 2:** thêm kind `partner_http` theo quyết định orchestrator. Spec cần ghi bộ kind 5 giá trị, và mock/golden của S1-W3 phải có dòng `partner_http`.
3. **Không có trường thời điểm mặc định:** `from`/`to` bắt buộc (giống mọi tool log). Workflow phải truyền khoảng ngày của giao dịch, tối đa 7 ngày do retention.
4. **aegis (S1-AEGIS):** tool thuộc `ict-log-read`, còn tool PIS INC-09.1 thuộc `ict-log-errors`. Cần xác nhận key / keyScope mà `ict-log-read` dùng có với tới `logs-ci-ict-pis-integration*` / `logs-prod-ict-pis-integration*`. `tools.yaml`: `operation: POST /v1/ict/pis-integration/partner-calls/search`, args `phrase` (required), `from` (required), `to` (required), `size`, tất cả `in: body`.

## Test đã có (58, `tests/test_pis_partner.py`)
- Bản 2 thêm:
  - dòng `partner_http`: không lộ host, query, header, body, mã giao dịch hay mã đơn; id thành `{id}`;
  - quy tắc host nội bộ/NCC (7 case);
  - che path (9 case: số hợp đồng, phrase, UUID, query string, ký tự lạ, URL có host).
- Contract: path, operationId, server, tập input, tập trường hit, enum kind.
- Query CI/PROD: index, URL params, body đúng nguyên văn; `_source` không có trường body/header/host/query.
- Kind + thứ tự + UTC.
- **Không lộ body/PII:** body giả chứa key/PIN/serial/SĐT/host, kiểm không chuỗi nào lọt ra; không có `messageTemplate`, `https://`; hit không chứa cả `phrase`; không có dãy ≥ 9 chữ số.
- Tên, path, method, status không đúng dạng thì bị bỏ.
- Các mẫu Payoo/Vinaphone, dự phòng bằng SourceContext; các dòng không thuộc kind bị bỏ.
- **Arg sai bị từ chối** (12 case: phrase ngắn/dài/khoảng trắng/`*`/dấu nháy/có dấu tiếng Việt, thiếu phrase, thiếu múi giờ, from > to, size 0/21, khoá lạ). ES không được gọi.
- size null, thiếu credential, rỗng/partial.
- Fixture chỉ dùng mã giả (`TXN-TEST-0001`), không có dãy ≥ 9 chữ số.

## Exit gate (output)
```
$ uv run --frozen ruff check servers/ict-log-center
All checks passed!
$ uv run pytest servers/ict-log-center -q
........................................................................ [ 33%]
........................................................................ [ 66%]
........................................................................ [ 99%]
..                                                                       [100%]
234 passed in 6.98s
$ uv run --package ict-log-center python -m ict_log_center.openapi | diff -q - servers/ict-log-center/openapi.json && echo openapi-in-sync
openapi-in-sync
```
`ruff format --check` chưa sạch trên các file có sẵn ở nền `ci` (vd `queries.py`). CI của repo chỉ chạy `ruff check`. Hai file mới đã được `ruff format`.
