# INC-12.1 G8 fix 6: agentos-mcps, F-103

> 2026-11-20 · #2302. **Chưa commit / push / issue / MR**, không gọi API ghi. Báo cáo gốc:
> `ams-inc-12-1-aegis-g8-pass4.md` (F-103). Luật nền: `ams-inc-12-1-aegis-g8-fix3-mcps.md` (F-83, N1–N21, M4).
> Quyết định user: **che, giữ allowlist tên API**. Spec chỉ đọc, không sửa. Đột biến ghi tạm vào file nguồn rồi chép lại
> bản đã lưu, `filecmp` xác nhận giống hệt; bản copy tạm đã xoá. Tên người trong test là tên mẫu giả. Không có dãy
> ≥ 9 chữ số (`grep -nE '[0-9]{9,}'` trên 3 file đổi: không ra kết quả).

## Cách sửa

`pis_partner.py`: thêm luật thứ 5 cho `_is_letter_token`, đặt trong hàm `_has_unknown_word(seg)`. Luật áp cho đoạn có
**≥ 2 từ** (tách theo `-` / `_` rồi theo `_CAMEL_WORD`, gộp mọi phần) **và có ít nhất một chữ in hoa**. Đoạn như vậy
là token (⇒ `{id}`) nếu có một từ ≥ 2 chữ mà dạng chữ thường của nó không thuộc `_KNOWN_WORDS = API_WORDS |
PARTNER_NAMES`.

- So khớp theo chữ thường, nên `getTransactionInfo`, `VnpayCheckTransaction` và `VNPAYQRCheck` đều khớp được.
- Từ 1 chữ không đưa vào so khớp. Luật từ 1 chữ đã có (F-83) lo phần này, nên mỗi luật vẫn bị một test riêng ghim.
- Đoạn chữ thường (`create-transaction`, `fpt-device-protection`, `get_status`) và đoạn 1 từ (`Billing`, `ZALOPAY`,
  `softwarekey`) không bị so với danh sách. Lý do: giữ các tên tĩnh đã có, không che thừa thêm.
- Các luật cũ giữ nguyên và chạy song song: hex / UUID, nhóm in hoa, từ ≥ 16, in hoa ≥ 8, từ 1 chữ, các luật phần
  ≥ 16 chữ, `_STATIC_NAME`, `_VERSION`, `_WORD_DIGIT`, phrase. Một từ có trong danh sách vẫn bị các luật dạng che, vd
  `GetQrCodeByOrder` vẫn bị luật «từ không nguyên âm» che.

Allowlist là dữ liệu: 2 hằng `frozenset` ở đầu module (`API_WORDS`, `PARTNER_NAMES`), viết chữ thường, có chú thích
cách bổ sung. Không literal nào nằm rải trong luật. Docstring module và README (mục «Che path») mô tả luật mới cùng
các giới hạn.

**Mô tả `path` (schemas.py → openapi.json) không đổi.** Câu «chỉ giữ nguyên đoạn là tên tĩnh … không chứa phrase và
không giống key / token» là điều kiện cần. Luật mới chỉ thu hẹp tập được giữ, nên câu này vẫn đúng. `openapi.json` sinh
lại không lệch, vì vậy **aegis B không cần sync**. Đã chạy lại test B để xác nhận.

Probe (`partner_path('/api/<seg>', 'TXN-TEST-0001')`):

| Đoạn | Fix 3 (F-83) | Fix 6 |
|---|---|---|
| `GetTransactionStatus`, `CheckTransactionStatus`, `CreateTransaction`, `getTransactionInfo`, `GetTopupTransactionByRequestId`, `HTTPRequestHandler`, `VNPAYQR`, `VNPAYQRCheck`, `VnpayCheckTransaction`, `SendSmsOtp`, `GetBill`, `TopupInterface` | giữ | giữ |
| `NguyenThiMinhKhai`, `HoangThiThuHuong`, `LeThiHongNhung`, `TranVanBinh`, `TranVanAn`, `LeThiHoa`, `Nguyen_Thi_Minh_Khai` | giữ | **`{id}`** |
| `GetTransactionNguyen`, `NguyenGetTransaction`, `Get-Transaction-Nguyen` (có 1 từ lạ) | giữ | **`{id}`** |
| `RefundTransaction` (tên API thật nhưng `refund` chưa có trong danh sách) | giữ | `{id}` (che thừa) |
| `Nguyen`, `tranvanan`, `nguyen-thi-minh-khai` | giữ | giữ (giới hạn, xem dưới) |

## Allowlist và nguồn

`API_WORDS` (46 từ):

| Từ | Nguồn |
|---|---|
| get, check, create, transaction, status, info, topup, by, request, id | path trong test F-83 (`GetTransactionStatus`, `CheckTransactionStatus`, `CreateTransaction`, `getTransactionInfo`, `GetTopupTransactionByRequestId`) |
| http, handler | test F-83 `HTTPRequestHandler` |
| bill, billing, service, services, interface | path thật / fixture: `/api/v1/Billing/GetBill`, `/V2/services/TopupInterface`, `ItopupService1.4` (`test_pis_partner.py`, README) |
| software, key, keys, integration, controller, response, async | tên lớp / controller trong fixture CI (`SoftwareKeyIntegrationController`, `CreateSoftwareKeyAsync`, `GetSoftwareKeysResponse`, `PISIntegration`) |
| token | path `/oauth2/v2/token`, `/openid-connect/token` (test) |
| send, sms, otp, qr, code, order, api, invoice, pdf, activate, subscription | ví dụ path ở probe / README F-83 (`SendSmsOtp`, `GetQrCodeByOrder`, `GetQRCodeAPIStatus`, `GetEInvoicePdf`, `ActivateSubscription`) |
| update, cancel, query, search, detail, payment, callback, notify, result, card | từ vựng user chỉ định trong yêu cầu F-103. Có thêm bằng chứng: `/api/v2/payment/…`, `topup-card`, `searchPis…`, `cancel` (INC-11.1) |

`PARTNER_NAMES` (10 tên):

| Tên | Nguồn |
|---|---|
| vnpay, vnpayqr, zalopay, mobifone, vinaphone, payoo, microsoft | `docs/specs/ams-inc-12-1-aegis.html` và fixture / test của service (`VNPAYQR`, `ZALOPAY`, `MOBIFONE`, `VinaphoneEndpointClient`, `PayooEndpointClient`, `MicrosoftEndpointClient`) |
| momo | `docs/specs/ams-inc-03-1-aegis.html`, `ams-inc-03-2`, `ams-inc-19-1` |
| shopeepay | `docs/specs/ams-sr-02-1-aegis.html` |
| itopup | fixture `ItopupService1.4` |

Không đưa vào: `Viettel` (chỉ thấy trong `docs/_archive`, không phải tài liệu NCC của PIS).

Lưu ý: `MOBIFONE` / `VINAPHONE` viết toàn in hoa vẫn bị luật in hoa ≥ 8 che (che thừa, như fix 3). Hai tên này chỉ
được giữ khi viết dạng CamelCase (`MobifoneTopup`).

**Đánh đổi (cách bổ sung):** tên API NCC thật có một từ chưa liệt kê sẽ bị che thừa thành `{id}`. Ví dụ:
`RefundTransaction`, `GetCustomerInfo`, `InquiryBalance`. Chiều này an toàn. Khi E2E / PROD (ledger T-11) cho thấy một
tên API bị che mà cần đọc, thêm từ đó (chữ thường) vào `API_WORDS`, hoặc tên NCC vào `PARTNER_NAMES`. Mỗi lần thêm cần:

- ghi nguồn vào bảng trên;
- thêm 1 case giữ nguyên vào `test_partner_path_mask_keys_and_codes`;
- không thêm âm tiết tên người Việt (Thi, Van, Minh, An, Hoa, Long, …).

`test_word_lists_are_data` kiểm danh sách chỉ gồm chữ thường. `test_unlisted_api_word_is_masked_until_listed` ghim
đúng đánh đổi này (thêm `refund` ⇒ `RefundTransaction` được giữ).

## Test (`tests/test_pis_partner.py`, service 336 ⇒ 353)

- `test_partner_path_mask_keys_and_codes`:
  - **Giữ**: `GetTransactionStatus`, `CheckTransactionStatus`, `CreateTransaction`, `VNPAYQR` / `VNPAYQRCheck` (có từ
    fix 3), thêm `VnpayCheckTransaction`, `GetBill`, `A_Get`, `GetQrCodeStatus`.
  - **Che**: `NguyenThiMinhKhai`, `HoangThiThuHuong`, `TranVanAn`, `LeThiHoa`, `Nguyen_Thi_Minh_Khai`, cùng 3 dạng có 1
    từ lạ: `GetTransactionNguyen`, `NguyenGetTransaction`, `Get-Transaction-Nguyen`.
  - **Ghim giới hạn** (giữ): `nguyen-thi-minh-khai`, `Nguyen`.
  - Case `CHECK-QUERY` ⇒ `{id}`: nhóm in hoa gồm toàn từ API vẫn bị luật nhóm key che. Không có case này thì N7 sống.
- 4 case `Bolema…` của fix 3 bị luật mới che sẵn, nên không còn tách riêng từng luật. Đã thay bằng case chỉ gồm từ
  trong danh sách, mỗi case chỉ bị đúng một luật bắt:

  | Case | Luật duy nhất bắt |
  |---|---|
  | `GetQRCodeAPIStatus` | 2 từ in hoa |
  | `GetQrCodeByOrder` | từ không nguyên âm |
  | `ActivateSubscription` | 4 phụ âm liền |
  | `GetQrCodeStatus` (15 chữ, giữ) | ghim ngưỡng `_LONG_PART` |

  `GetAToken` (Get, Token có trong danh sách) nay ghim riêng luật từ 1 chữ.
- `test_random_mixed_case_tokens_are_masked`: cận thắt lại theo số đo mới (seed cố định, 2000 token mỗi độ dài):

  | Độ dài | Đo được | Cận |
  |---|---|---|
  | 8 | 1,15 % | 2 % |
  | 10 | 0,2 % | 0,5 % |
  | 15, 16, 20, 24, 32 | 0 | 0 |

  Fix 3 đo: 21–34 % ở 8–15 chữ, 0,6 % ở 16. Phần còn lọt là chuỗi đọc như **một** từ ≤ 15 chữ (toàn chữ thường, hoặc
  1 chữ hoa đầu).
- Thêm 2 test: `test_word_lists_are_data`, `test_unlisted_api_word_is_masked_until_listed`.

## Đột biến (`pytest tests/test_pis_partner.py`, bản gốc 177 passed)

Mọi đột biến cũ vẫn đỏ:

| # | Đột biến | Kết quả |
|---|---|---|
| N1 | Khôi phục luật trước F-83 (`.*[A-Za-z]{16,}.*`, `.*[A-Z]{7,}.*`) | 21 failed |
| N1b | `is_static_name` luôn True | 62 failed |
| N2 | `_STATIC_NAME` cho chữ số / dấu chấm | 12 failed |
| N3 | Bỏ giới hạn 40 | 1 failed |
| N4 | Bỏ luật từ ≥ 16 | 2 failed |
| N5 / N5a / N5b | In hoa: ngưỡng 99 / 7 / 9 | 4 / 2 / 2 failed |
| N6 | Bỏ hex | 1 failed |
| N7 | Bỏ nhóm key | 1 failed (sống ở lần chạy đầu, đã thêm case `CHECK-QUERY`) |
| N8 | Nới `_WORD_DIGIT` | 3 failed |
| N9 / N9b | `_VERSION` | 1 / 1 failed |
| N10 | Bỏ luật phrase | 3 failed |
| M4 (F-61) | `phrase == seg` | 3 failed |
| N13 / N13b | Bỏ luật từ 1 chữ / đổi thành < 3 | 1 / 2 failed |
| N14 | Bỏ luật > 1 từ in hoa | 1 failed |
| N15 | Bỏ luật nguyên âm | 1 failed |
| N16 | Bỏ luật 4 phụ âm | 1 failed |
| N17 / N18 | `_LONG_PART` 99 / 15 | 3 / 1 failed |
| N19 | `_TOKEN_WORD` 17 | 2 failed |
| N20 | Không tách CamelCase | 17 failed |
| N21 | Không tách theo `-` / `_` | 4 failed |

Đột biến mới (F-103):

| # | Đột biến | Kết quả |
|---|---|---|
| N22 | Bỏ luật F-103 (trạng thái F-83) | 14 failed |
| N23 | Chỉ xét từ đầu (đề xuất «allowlist động từ» của pass 4) | 3 failed |
| N24 | So phân biệt hoa / thường | 16 failed |
| N25 | Chỉ áp cho đoạn ≥ 16 chữ | 5 failed |
| N26 | Xét theo từng phần `-` / `_` (không gộp) | 2 failed |
| N27 | Bỏ `PARTNER_NAMES` | 2 failed |
| N28 | Bỏ điều kiện «có chữ in hoa» | 7 failed |
| N29 | Xét cả từ 1 chữ | 1 failed |
| N30 | Xét cả đoạn 1 từ | 1 failed |
| N31 | Bỏ 1 từ khỏi danh sách (`by`) | 1 failed |

**Không đột biến nào sống.** Script: `/private/tmp/claude-501/-Users-nguyenduytoai-Workspaces-work-agentos/76939efd-c8dc-4cc1-84bd-894b89679203/scratchpad/mut.py`.

## Gate

```
$ uv run --frozen ruff check servers/ict-log-center && uv run --frozen pytest servers/ict-log-center -q
All checks passed!
353 passed in 7.91s                      (fix3: 336; +17)
$ uv run --frozen ruff format --check …/pis_partner.py …/tests/test_pis_partner.py
2 files already formatted
$ uv run --frozen --package ict-log-center python -m ict_log_center.openapi | diff -q - servers/ict-log-center/openapi.json
rc=0
$ grep -nE '[0-9]{9,}' pis_partner.py test_pis_partner.py README.md
(không kết quả)
```
aegis B (`aegis-wt-pis-partner-calls/kong-routes`): không sửa file nào. Đã chạy lại để xác nhận:
```
$ uv run --no-project --with pyyaml python scripts/build.py lint
lint: 31 API(s), 149 tool(s), 1 existing MCP server(s), ok
$ AGENTOS_MCPS_OPENAPI=…/openapi.json uv run --no-project --with pyyaml python tests/ict_log_pis_partner_calls_test.py
Ran 8 tests … OK
```

## Ngoại lệ còn lại

1. **Lọt (giới hạn, đã ghim bằng test):**
   - Đoạn **1 từ** ≤ 15 chữ: một âm tiết tên (`Nguyen`), tên viết liền toàn chữ thường (`tranvanan`), mã in hoa 7
     chữ. Không phân biệt được với tên API 1 từ (`Billing`, `softwarekey`, `ZALOPAY`). Giới hạn này có từ fix 2.
   - Đoạn **chữ thường nối `-` / `_`** (`nguyen-thi-minh-khai`): không so với danh sách, để giữ `create-transaction`,
     `fpt-device-protection`, `get_status`. Muốn che thì phải đưa mọi tên tĩnh chữ thường vào allowlist, nên che thừa
     rộng hơn nhiều.
   - Chuỗi chữ ngẫu nhiên: chỉ lọt khi đọc như 1 từ ≤ 15 chữ (1,15 % ở 8 chữ, 0 từ 15).
2. **Che thừa (an toàn):** tên API có từ ngoài danh sách (`RefundTransaction`). Thêm vào đó là các mục của fix 3:
   `MOBIFONE` in hoa, `iPhone`, `GetEInvoicePdf`, `GetQrCodeByOrder`, `GetQRCodeAPIStatus`, `ActivateSubscription`.

## Quyết định cho spec (orchestrator ghi, file này không sửa spec)

1. **AD-48 (F-103):** sau câu về luật theo từ CamelCase (fix 3), đề xuất thêm câu sau. Đoạn có ≥ 2 từ và có chữ in hoa
   chỉ được giữ khi mọi từ ≥ 2 chữ thuộc allowlist từ vựng API (`API_WORDS`) hoặc tên NCC / sản phẩm đã biết
   (`PARTNER_NAMES`). Hai danh sách là hằng dữ liệu trong `pis_partner.py`, có nguồn cho từng từ. Mọi đoạn khác ⇒
   `{id}`.
   - Lý do: họ tên viết liền (`NguyenThiMinhKhai`) có cùng dạng với tên API, chỉ phân biệt được bằng từ vựng. Chọn
     chiều «che thừa» của AD-48.
   - Đánh đổi: tên API có từ lạ bị che. Bổ sung từ theo bằng chứng từ log PROD (T-11).
   - Giới hạn còn lại phải ghi vào AD-48: đoạn 1 từ ≤ 15 chữ và đoạn chữ thường nối `-` / `_`.
   - Contract (field, kiểu, mô tả `path`) không đổi; AD-49 / AD-50 không bị ảnh hưởng.
2. **Ledger G10 / E2E T-11:** bổ sung mục (a) của fix 3. Khi lấy mẫu path NCC thật trên PROD, ghi lại các đoạn bị che
   thừa vì có từ ngoài danh sách, kèm đề xuất từ cần thêm.
3. AgentOS mock / golden: path CamelCase có từ ngoài danh sách nay ra `{id}`. Cần soát fixture nào kỳ vọng giữ nguyên
   một tên như vậy. Shape không đổi.

## File đổi

agentos-mcps (`servers/ict-log-center/`):

- `src/ict_log_center/pis_partner.py`: `API_WORDS`, `PARTNER_NAMES`, `_KNOWN_WORDS`, `_has_unknown_word`, 1 dòng trong
  `_is_letter_token`, docstring.
- `tests/test_pis_partner.py`: case mới, 2 test mới, cận tỉ lệ lọt.
- `README.md`: mục «Che path».

aegis B: không đổi.

## `git status --short` (sau fix)

```
## agentos-mcps (pis_partner.py, test_pis_partner.py vốn chưa track; danh sách như fix 3)
 M servers/ict-log-center/README.md
 M servers/ict-log-center/openapi.json
 M servers/ict-log-center/src/ict_log_center/app.py
 M servers/ict-log-center/src/ict_log_center/schemas.py
 M servers/ict-log-center/tests/test_aegis_parity.py
 M servers/ict-log-center/tests/test_api.py
?? servers/ict-log-center/src/ict_log_center/pis_partner.py
?? servers/ict-log-center/tests/test_pis_partner.py
## aegis-wt-pis-partner-calls — không đổi
 M kong-routes/apis/ict-log-center/api.yaml
 M kong-routes/apis/ict-log-center/openapi.yaml
 M kong-routes/apis/ict-log-center/tools.yaml
 M kong-routes/tests/log_center_multi_chain_test.py
?? kong-routes/tests/ict_log_pis_partner_calls_snapshot.json
?? kong-routes/tests/ict_log_pis_partner_calls_test.py
```
