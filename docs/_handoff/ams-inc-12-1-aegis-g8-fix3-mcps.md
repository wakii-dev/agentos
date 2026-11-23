# INC-12.1 G8 fix 3: agentos-mcps, F-83

> 2026-11-20 · #2302. **Chưa commit / push / issue / MR**, không gọi API ghi. Báo cáo gốc:
> `ams-inc-12-1-aegis-g8-pass3.md` (F-83). Luật nền: `ams-inc-12-1-aegis-g8-fix2-mcps-aegis.md` (F-62, N1–N10).
> Spec chỉ đọc, không sửa. Đột biến ghi tạm vào file nguồn rồi chép lại bản đã lưu, `cmp` xác nhận giống hệt.
> Dữ liệu test là mẫu giả. Token chữ được dựng lúc chạy (`random.Random(seed)`, `"bo" * 8`). Không có dãy ≥ 9 chữ số
> (`grep -nE '[0-9]{9,}'` trên 3 file đổi: không ra kết quả).

## Cách sửa

`pis_partner.py`: `_LETTER_SECRET` chỉ còn 2 luật xét cả đoạn: hex / UUID ≥ 16 và nhóm in hoa gạch nối
`XXXXX-XXXXX`. Hai luật «.*[A-Za-z]{16,}.*» và «.*[A-Z]{7,}.*» được thay bằng `_is_letter_token(seg)`. Hàm này tách
đoạn thành từng phần theo `-` / `_`, rồi tách mỗi phần thành từ tại ranh giới CamelCase
(`_CAMEL_WORD = [A-Z]?[a-z]+|[A-Z]+(?![a-z])`: `GetTransactionStatus` → Get, Transaction, Status; `HTTPRequest` →
HTTP, Request; `VNPAYQRCheck` → VNPAYQR, Check). Đoạn bị coi là token nếu một phần bất kỳ có:

1. một từ ≥ 16 chữ (`_TOKEN_WORD`). Luật cũ «≥ 16 chữ liền» giờ áp theo từng từ;
2. một từ in hoa ≥ 8 chữ (`_UPPER_CODE`). Ngưỡng cũ là 7; xem lý do ở mục quyết định;
3. một từ 1 chữ khi phần có > 1 từ (`aBcDeF`, `GetAToken`). Luật này bắt chuỗi trộn hoa / thường không theo dạng
   CamelCase;
4. chỉ với phần ≥ 16 chữ (`_LONG_PART`, vùng trước F-83 bị che hết): > 1 từ in hoa, hoặc một từ không in hoa mà
   không có nguyên âm `aeiouy`, hoặc có 4 phụ âm liền.

`is_static_name` gọi `_is_letter_token` thay cho `_LETTER_SECRET.fullmatch`. `_STATIC_NAME`, `_VERSION`,
`_WORD_DIGIT` và luật phrase không đổi. Docstring module và `README.md` (mục «Che path») mô tả luật mới cùng các giới
hạn.

**Mô tả `path` (schemas.py → openapi.json) không đổi.** Câu «không giống key / token» vẫn đúng. Vì vậy `openapi.json`
sinh lại không lệch và **aegis B không cần sync**.

Probe `mask_segments` (phrase `TXN-TEST-0001`), so với lúc pass 3:

| Path | Pass 3 | Sau fix |
|---|---|---|
| `/api/v1/Transaction/GetTransactionStatus` | `/api/v1/Transaction/{id}` | giữ nguyên |
| `/api/v2/payment/CheckTransactionStatus` | `/api/v2/payment/{id}` | giữ nguyên |
| `/api/CreateTransaction` | `/api/{id}` | giữ nguyên |
| `/api/getTransactionInfo` | `/api/{id}` | giữ nguyên |
| `/VNPAYQR/check` | `/{id}/check` | giữ nguyên |
| `/api/VnpayCheckTransaction`, `/api/SendSmsOtp`, `/api/ZALOPAY/x` | `{id}` | giữ nguyên |
| `/api/v1/users/abcdef1` | giữ nguyên | giữ nguyên (`_WORD_DIGIT`, không đổi, xem ngoại lệ) |
| `/api/MOBIFONE/x`, `/api/iPhone`, `/api/GetQrCodeByOrder`, `/api/GetQRCodeAPIStatus`, `/api/GetEInvoicePdf`, `/api/ActivateSubscription` | `{id}` | vẫn `{id}` (che thừa) |

## Test (`tests/test_pis_partner.py`, 304 ⇒ 336)

- `test_partner_path_mask_keys_and_codes` có thêm 19 case, cộng `v100` ⇒ `{id}`. Lý do thêm `v100`: đột biến
  `_VERSION` `[vV]\d+` sống trên cả bản trước fix.
  - **Giữ nguyên** (8 case): `GetTransactionStatus`, `CheckTransactionStatus`, `CreateTransaction`,
    `getTransactionInfo`, `GetTopupTransactionByRequestId`, `HTTPRequestHandler`, `/VNPAYQR/check`, `VNPAYQRCheck`.
  - **Che** (10 case): mỗi case chỉ bị đúng một luật bắt. `"bo"*8` và `"Bo"+"bo"*7`: từ dài 16. `ABCDEFGH` và
    `GetABCDEFGHStatus`: từ in hoa 8. `aBcDeF` và `GetAToken`: từ 1 chữ. `KXBolemaKXBolema`: 2 từ in hoa.
    `BolemaTrkBolemaa`: từ không nguyên âm. `BolemaStrkaBolema`: 4 phụ âm liền.
  - **Giữ nguyên** `BolemaTrkBolema` (15 chữ), để ghim ngưỡng `_LONG_PART`.
- `test_letters_only_token_shapes_are_masked` (độ dài 8–40): token dựng lúc chạy. Chuỗi in hoa ngẫu nhiên và chuỗi
  xen kẽ hoa / thường (`aBcD…`) luôn bị che. Từ 16 chữ trở lên, chuỗi chữ thường ngẫu nhiên cũng bị che.
- `test_random_mixed_case_tokens_are_masked`: mỗi độ dài 2000 token trộn hoa / thường ngẫu nhiên (seed cố định).
  Tỉ lệ được giữ phải ≤ cận: 10 chữ 40 %, 15 chữ 30 %, 16 chữ 1,5 %, 20 chữ 0,5 %, 24 chữ 0,2 %, 32 chữ 0.
- 19 case F-62, test F-61 và mọi case che cũ vẫn xanh, kỳ vọng không đổi.

## Đột biến (`pytest tests/test_pis_partner.py`, bản gốc 160 passed)

| # | Đột biến | Kết quả |
|---|---|---|
| N1 | Khôi phục luật trước F-83 (`.*[A-Za-z]{16,}.*`, `.*[A-Z]{7,}.*`, bỏ luật theo từ) | 14 failed |
| N1b | Không allowlist (`is_static_name` luôn True) | 52 failed |
| N2 | `_STATIC_NAME` cho chữ số / dấu chấm | 13 failed |
| N3 | Bỏ giới hạn 40 | 1 failed |
| N4 | Bỏ luật từ ≥ 16 | 2 failed |
| N5 | Bỏ luật từ in hoa (ngưỡng 99) | 5 failed |
| N5a / N5b | Ngưỡng in hoa 7 / 9 | 2 / 3 failed |
| N6 | Bỏ hex | 1 failed |
| N7 | Bỏ nhóm key | 3 failed |
| N8 | Nới `_WORD_DIGIT` (`[A-Za-z]{2,15}\d{1,3}`) | 3 failed |
| N9 / N9b | `_VERSION` `[vV]\d+` / `[A-Za-z]{1,2}\d{1,2}` | 1 / 1 failed (N9 sống trước khi thêm case `v100`) |
| N10 | Bỏ luật phrase | 3 failed |
| M4 (F-61) | `phrase == seg` | 3 failed |
| N13 / N13b | Bỏ luật từ 1 chữ / đổi thành < 3 | 6 / 1 failed |
| N14 | Bỏ luật > 1 từ in hoa | 3 failed |
| N15 | Bỏ luật nguyên âm | 5 failed |
| N16 | Bỏ luật 4 phụ âm | 1 failed |
| N17 / N18 | `_LONG_PART` 99 / 15 | 7 / 1 failed |
| N19 | `_TOKEN_WORD` 17 | 2 failed |
| N20 | Không tách CamelCase (`[A-Za-z]+`) | 12 failed |
| N21 | Không tách theo `-` / `_` | 3 failed |

**Không đột biến nào sống.** Lần chạy đầu N4 và N19 sống vì case `"ab"*8` bị luật hex che sẵn (a, b là chữ hex),
nên đã đổi sang `"bo"*8`. N1 của fix2 (khôi phục blocklist cũ) không dựng lại được vì file chưa có lịch sử git;
N1 / N1b ở bảng trên thay cho nó.

## Gate

```
$ uv run --frozen ruff check servers/ict-log-center && uv run --frozen pytest servers/ict-log-center -q
All checks passed!
336 passed in 8.00s                      (fix2: 304; +32 test)
$ uv run --frozen --package ict-log-center python -m ict_log_center.openapi | diff -q - servers/ict-log-center/openapi.json
rc=0                                     (schemas.py, openapi.json: cmp giống bản trước fix)
$ uv run --frozen ruff format --check …/pis_partner.py …/tests/test_pis_partner.py
2 files already formatted
```
aegis B: không sửa file nào. Đã chạy lại để xác nhận:
```
$ uv run --no-project --with pyyaml python scripts/build.py lint
lint: 31 API(s), 149 tool(s), 1 existing MCP server(s), ok
$ AGENTOS_MCPS_OPENAPI=…/agentos-mcps/servers/ict-log-center/openapi.json uv run --no-project --with pyyaml python tests/ict_log_pis_partner_calls_test.py
Ran 8 tests … OK
```

## Ngoại lệ còn lại

1. **Lọt (rò):**
   - Chuỗi chữ ngẫu nhiên trộn hoa / thường ≥ 16 chữ, tình cờ tách được thành các từ có nguyên âm, ≥ 2 chữ, nhiều
     nhất 1 từ in hoa. Đo được: khoảng 0,6 % ở 16 chữ, 0,15 % ở 20, 0,04 % ở 24, 0 từ 32 (trước F-83: 0 %).
     Nếu chuỗi thiên về chữ thường thì tỉ lệ cao hơn, khoảng 3 % ở 16 chữ.
   - Ngược lại, chuỗi trộn 8–15 chữ nay bị che chặt hơn trước. Tỉ lệ lọt từ khoảng 96 % xuống còn 21–34 %, vì luật
     từ 1 chữ áp cho mọi độ dài. Xét cả dải, mức rò toàn chữ giảm.
   - Token thật thường có chữ số nên đã bị `_STATIC_NAME` chặn. Với base62 16 ký tự, khả năng không có chữ số nào
     khoảng 6 %.
2. **Lọt, không đổi so với fix2:** một từ toàn chữ ≤ 15 chữ (tên người viết liền không dấu, chuỗi chữ thường ngắn).
   Mã in hoa đúng 7 chữ nay cũng lọt (trước bị che), đây là cái giá để giữ `VNPAYQR` / `ZALOPAY`. `_WORD_DIGIT` giữ
   đoạn kiểu `abcdef1` (login nhân viên?): **ghi vào ledger E2E T-11 cùng F-63** theo đề xuất pass 3, code chưa đổi.
3. **Che thừa (an toàn):** tên in hoa ≥ 8 (`MOBIFONE`, `VINAPHONE`). Từ 1 chữ (`iPhone`, `GetEInvoicePdf`). Trong
   phần ≥ 16 chữ: từ không nguyên âm (`GetQrCodeByOrder`, `Sms` / `Xml` / `Pdf`), 4 phụ âm liền
   (`ActivateSubscription`, `Strength`), 2 từ in hoa (`GetQRCodeAPIStatus`).

## Quyết định cho spec (orchestrator ghi, file này không sửa spec)

1. **AD-48 (F-83):** câu «không có dạng key / token toàn chữ (hex ≥ 16, nhóm in hoa gạch nối, ≥ 16 chữ liền, ≥ 7 in
   hoa liền)» đề xuất ghi lại như sau. Dạng key / token toàn chữ gồm hex ≥ 16 và nhóm in hoa gạch nối. Ngoài ra xét
   **từng từ CamelCase** của mỗi phần tách bởi `-` / `_`: là token nếu có từ ≥ 16 chữ, từ in hoa ≥ 8, từ 1 chữ giữa
   các từ khác, hoặc nếu phần ≥ 16 chữ không đọc được như CamelCase (> 1 từ in hoa, từ không nguyên âm, 4 phụ âm
   liền). Lý do: giữ được «PIS gọi API nào của NCC» (`GetTransactionStatus`, `VNPAYQR`) mà vẫn che chuỗi ngẫu nhiên.
   - **Ngưỡng in hoa 8 thay vì 16:** chọn hướng an toàn. Key / mã in hoa ngắn hay gặp là 8–12 chữ; tên sản phẩm 5–7
     chữ được giữ.
   - Lệch duy nhất khỏi «chiều an toàn: che thừa» là phần rò xác suất nhỏ ở ngoại lệ 1, cần ghi vào AD-48 như một
     giới hạn đã đo.
   - Contract (field, kiểu, mô tả `path`) không đổi; AD-49 / AD-50 không bị ảnh hưởng.
2. **Ledger G10 / E2E T-11:** thêm (a) mẫu path NCC thật trên PROD, để xác nhận tên API dài được giữ và không có
   đoạn token toàn chữ nào lọt; (b) `_WORD_DIGIT` với login nhân viên (pass 3). Hai mục này đi cùng F-63.
3. AgentOS mock / golden: nếu fixture có path CamelCase dài mà kỳ vọng `{id}` thì nay giá trị này giữ nguyên, cần
   đổi kỳ vọng. Shape không đổi.

## File đổi

agentos-mcps (`servers/ict-log-center/`): `src/ict_log_center/pis_partner.py` (luật + docstring),
`tests/test_pis_partner.py` (case + 2 test mới), `README.md` (mục «Che path»). aegis B: không đổi.

## `git status --short` (sau fix)

```
## agentos-mcps (feat/ict-pis-partner-calls) — như fix2 (pis_partner.py, test_pis_partner.py vốn chưa track)
 M servers/ict-log-center/README.md
 M servers/ict-log-center/openapi.json
 M servers/ict-log-center/src/ict_log_center/app.py
 M servers/ict-log-center/src/ict_log_center/schemas.py
 M servers/ict-log-center/tests/test_aegis_parity.py
 M servers/ict-log-center/tests/test_api.py
?? servers/ict-log-center/src/ict_log_center/pis_partner.py
?? servers/ict-log-center/tests/test_pis_partner.py
## aegis-wt-pis-partner-calls (feat/ict-log-pis-partner-calls) — không đổi
 M kong-routes/apis/ict-log-center/api.yaml
 M kong-routes/apis/ict-log-center/openapi.yaml
 M kong-routes/apis/ict-log-center/tools.yaml
 M kong-routes/tests/log_center_multi_chain_test.py
?? kong-routes/tests/ict_log_pis_partner_calls_snapshot.json
?? kong-routes/tests/ict_log_pis_partner_calls_test.py
```
