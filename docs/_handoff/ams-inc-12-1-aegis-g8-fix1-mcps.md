# INC-12.1 G8 fix 1: phía agentos-mcps (F-23, F-24, F-28, F-29, F-30)

Repo `agentos-mcps`, nhánh `feat/ict-pis-partner-calls`, **chưa commit**. Chỉ sửa trong `servers/ict-log-center/**`
thuộc tool `searchPisPartnerCallLogs`: `src/ict_log_center/pis_partner.py`, `schemas.py`, `app.py` (1 dòng),
`tests/test_pis_partner.py`, `openapi.json`, `README.md`.

## Bảng sửa

| Finding | Sửa | Test |
|---|---|---|
| F-23 | Một hàm che duy nhất `mask_segments(path, phrase)`. `_path(value, phrase)` (dòng `http` LoggerMiddleware `fields.Path` và mọi `fields.RequestPath`) và `partner_path` (cắt query rồi gọi `_path`) đều đi qua hàm này, nên luật không bị nhân đôi | `test_http_and_request_paths_are_masked`: `/api/x/<SĐT>/{TXN}` ⇒ `/api/x/{id}/{id}`, RequestPath có key ⇒ `/api/key/{id}` |
| F-24 | `is_id_segment`: giữ luật cũ (≥4 chữ số liền, hex/UUID ≥16) và thêm: đoạn **chứa** phrase (trước đây phải bằng phrase); nhóm in hoa có gạch nối `[A-Z0-9]{4,6}(-…)+` (key `XXXXX-XXXXX…`, cả loại toàn chữ); ≥3 nhóm gạch nối có chữ số (không phân biệt hoa thường); token base64-ish ≥16 ký tự có chữ số; chữ-số trộn (≥3 chữ số, hoặc ≥8 ký tự đổi chữ/số ≥3 lần) | `test_partner_path_mask_keys_and_codes` (14 case): key tổng hợp `ABCDE-FGHIJ-KLMNO-PQRST-UVWXY`, `ABCDE-FGHIJ`, `XKQ7-PM3Z-ABC9`, `XKQ7PM3Z`, `ORD777`, base64, SĐT, mã đơn `ORD-TEST-0042`, `ref-{TXN}`; tên `v1`, `oauth2`, `topup-card/create-transaction`, `openid-connect` giữ nguyên. `test_partner_path_mask` cũ giữ nguyên, vẫn pass |
| F-28 | ES được hỏi `size × 5` dòng (tối đa `FETCH_MAX` = 100). Dòng `classify` = None bị bỏ **trước** khi cắt `size`. `total` = số dòng khớp thuộc một kind: đúng khi ES đã trả hết số dòng khớp, nếu không là cận trên (`total ES − số dòng bị bỏ trong phần đã đọc`, không nhỏ hơn số dòng giữ được). Không thêm field | `test_unclassified_lines_do_not_take_size` (2 dòng AUDIT mới nhất không chiếm size=2; total = 4), `test_total_upper_bound_when_not_all_read` (total 50 ⇒ 49), `test_only_unclassified_lines` (⇒ `hits: []`, `total: 0`) |
| F-29 | `is_internal_host` lấy host bằng `urlsplit().hostname` (bỏ `user:pw@` và port, hiểu `[IPv6]`; host hỏng ⇒ không phải nội bộ). Nội bộ khi: một nhãn, `localhost`, đuôi `.svc` / `.svc.cluster.local` / `.cluster.local` / `.local` / `.internal`, `service.namespace` có nhãn cuối không thể là TLD công khai (có chữ số hoặc `-`), IP thuộc 10/8, 172.16/12, 192.168/16, 100.64/10, 127/8, 169.254/16, ::1, fc00::/7, fe80::/10. IP công khai ⇒ NCC. Host/userinfo vẫn không bao giờ được trả | `test_host_rule_ip_two_labels_userinfo` (15 case), `test_host_and_userinfo_never_returned` (không có `syn-user`, `syn-pass`, host, IP, `@` trong câu trả lời). `test_httpclient_internal_host_rule` cũ giữ nguyên |
| F-30 | `PisPartnerCallsRequest` thêm validator `EXTENDED_ISO` (`YYYY-MM-DDTHH:MM[:SS[.f{1,9}]](Z\|±HH:MM)`) ⇒ dạng basic, `+0700`, dấu cách thay `T`, tuần ISO bị trả 400 `date_invalid` trước khi gọi ES. `size` đặt `strict=True` ⇒ `true`, `"5"`, `5.0` bị trả 400 | `test_basic_iso_refused_before_es` (6 case, `fake_es.requests == []`), `test_extended_iso_accepted` (2), `test_size_must_be_an_integer` (3) |
| F-32 | **Không sửa**, ngoài phạm vi. Tech-debt: 6 file có sẵn chưa `ruff format`. Phần `schemas.py` mới thêm trên nhánh này đã được format bằng `ruff@0.8.6`, phần cũ không đổi | — |

Test cũ: không nới test nào. 3 assert về tham số `size` gửi cho ES đổi sang giá trị đúng mới: `"20"` ⇒ `"100"`
(`test_query`, `test_null_size_is_default`), `"5"` ⇒ `"25"` (`test_size_is_sent`). Mọi assert khác giữ nguyên.

Giới hạn còn lại (đã ghi trong README): `service.namespace` có namespace toàn chữ (vd `pis.core`) không phân biệt
được với tên miền công khai nên vẫn tính là `partner_http`. Luật che có thể che thừa một số tên thật có chữ-số trộn
(vd `sha256`, đoạn ≥16 ký tự có chữ số). Đây là chiều an toàn.

F-30 chỉ áp cho tool này. `_Window._aware` dùng chung cho 19 tool khác **không đổi**. Nếu muốn áp cho cả service
thì cần một finding riêng, vì nó đụng parity aegis.

## Contract

**Không đổi cấu trúc**: field, kiểu, enum, required và giới hạn của request/answer giữ nguyên. Chỉ đổi 3 `description`
trong `openapi.json` (`PisPartnerCallHit.path`, `PisPartnerCallsAnswer.total` mới có description,
`PisPartnerCallsRequest.size`). Hành vi mới: `from`/`to` dạng basic và `size` không phải số nguyên JSON ⇒ 400.
aegis B nên chép lại 3 mô tả này (đi cùng F-25). AgentOS mock không cần đổi shape, chỉ cần đổi nếu mock dựa vào
`total` = tổng ES thô.

```
PisPartnerCallHit.path.description:
- "... path NCC đã bỏ query string, đoạn giống mã (≥4 chữ số liền, bằng phrase, hex dài) thành {id}. Không có host"
+ "... path NCC đã bỏ query string. Mọi dòng: đoạn giống mã hoặc key (≥4 chữ số liền, chứa phrase, hex dài, trộn
   chữ-số, nhóm gạch nối kiểu key, token base64 dài) thành {id}. Không có host"
PisPartnerCallsAnswer.total.description (mới):
+ "Số dòng khớp thuộc một kind (dòng không thuộc kind nào không tính): đúng khi số dòng khớp ≤ số dòng đã đọc
   (size × 5, tối đa 100), nếu không là cận trên"
PisPartnerCallsRequest.size.description:
- "Số dòng log tối đa trả về (1–20, mặc định 20): các dòng mới nhất, xếp cũ trước"
+ "Số dòng log tối đa trả về (1–20, mặc định 20): các dòng mới nhất thuộc một kind (dòng không thuộc kind nào bị
   bỏ trước khi cắt), xếp cũ trước"
```

## Output gate (chạy từ `agentos-mcps/`)

```
$ uv run --frozen ruff check servers/ict-log-center
All checks passed!
$ uv run pytest servers/ict-log-center -q
279 passed in 7.45s
$ uv run --package ict-log-center python -m ict_log_center.openapi | diff -q - servers/ict-log-center/openapi.json
(không có output, rc=0)
$ uvx ruff@0.8.6 format --check servers/ict-log-center/src/ict_log_center/pis_partner.py servers/ict-log-center/tests/test_pis_partner.py
2 files already formatted
$ grep -nE '[0-9]{9,}' servers/ict-log-center/tests/test_pis_partner.py
(không có): SĐT tổng hợp dựng bằng "09" + "0" * 7 + "1"
$ grep host nội bộ trong test: chỉ có svc-a.example-ns(.svc)(.svc.cluster.local); IP mẫu 10.0.12.7, 192.168.1.20,
  127.0.0.1, fd00::1, 203.0.113.10 (TEST-NET-3); không có host FRT thật
```

Trước khi sửa: 234 test. Sau khi sửa: 279 test (thêm 45).
