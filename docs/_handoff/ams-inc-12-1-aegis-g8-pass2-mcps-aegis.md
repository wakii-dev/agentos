# INC-12.1 G8 pass 2: agentos-mcps + aegis (A, B)

> 2026-11-20. Chỉ review, không sửa file trong repo nào, không commit / push / issue / MR, không gọi API ghi.
> Phạm vi: agentos-mcps `feat/ict-pis-partner-calls` (tool `searchPisPartnerCallLogs`), aegis A `feat/ict-pis-read`
> (`apis/ict-pis-app-service/`), aegis B `feat/ict-log-pis-partner-calls` (phần thêm so với 2123fccf / !321).
> Mọi đột biến chạy trên bản copy trong scratchpad. 3 checkout trước / sau giống hệt (xem cuối báo cáo).

## Tổng số

| Mức | Số | Finding |
|---|---|---|
| P0 | 0 | — |
| P1 | 0 mới (F-21 vẫn mở, đã biết) | — |
| P2 | 1 | F-60 |
| P3 | 4 | F-61, F-62, F-63 (nghi ngờ), F-64 |

## F-21..F-32

| Finding | Trạng thái | Bằng chứng pass 2 |
|---|---|---|
| F-21 (P1) | **Đã biết, còn mở** (blocker chờ line-ict / B) | `api.yaml` / `openapi.yaml` không có `catalyst:`; đầu file ghi BLOCKER. Lint không bắt |
| F-22 (P2) | **Đã biết, còn mở** (đề xuất `upstreamErrors: code-only` = issue aegis riêng) | Không có `upstreamErrors`. Test ghim đánh đổi này bị vô hiệu bởi F-60 |
| F-23 (P2) | **Đóng** | `mask_segments` áp cho `fields.Path` dòng `http`, mọi `fields.RequestPath`, `partner_path`. Đột biến M1 (path `http` không che), M2 (`request_path` không che) ⇒ đỏ |
| F-24 (P2) | **Đóng**, còn khe nhỏ (F-61, F-62) | Đột biến M3 (bỏ nhóm gạch nối in hoa), M5 (bỏ luật trộn chữ-số), M6 (bỏ luật base64) ⇒ đỏ. M4 (luật «chứa phrase» đổi lại thành «bằng phrase») **sống**: F-61 |
| F-25 (P2) | **Đóng** | `tools.yaml` giải nghĩa đủ 5 kind, có `partner_http`; `openapi.yaml` khớp snapshot. Đột biến B1 (bỏ giải nghĩa `partner_http`), B4 (đổi mô tả `path`) ⇒ đỏ |
| F-26 (P2) | **Đã biết, còn mở** (E2E T-11) | `upstreams` chỉ có `ci`, comment UNVERIFIED |
| F-27 (P3) | **Đóng** | `tests/ict_pis_read_test.py:72-74` dùng `assertEqual` cho cả URL |
| F-28 (P3) | **Đóng** | Đọc `size × 5` dòng (tối đa 100), bỏ dòng không thuộc kind nào rồi mới cắt. Đột biến M7 (cắt trước khi bỏ), M8 / M9 (`total` = tổng ES thô), M10 (`FETCH_FACTOR = 1`) ⇒ đỏ |
| F-29 (P3) | **Đóng** | `urlsplit().hostname`, dải IP nội bộ, luật TLD. Đột biến M11 (không bỏ userinfo), M12 (bỏ dải IP), M13 (bỏ luật TLD), M20 (host không kiểm) ⇒ đỏ. Giới hạn `pis.core` / `pis-core.ict` ⇒ `partner_http` đã ghi trong README |
| F-30 (P3) | **Đóng** | `EXTENDED_ISO` và `strict=True` chỉ áp cho tool này. Đột biến M14 / M15 ⇒ đỏ |
| F-31 (P3) | **Đóng** (có điều kiện) | Snapshot `tests/ict_log_pis_partner_calls_snapshot.json` cộng test so với `openapi.json` thật khi đặt `AGENTOS_MCPS_OPENAPI`. Chạy có biến này: 5 OK. Không đặt biến thì test đó skip, theo quy ước aegis. Phần văn bản trong `tools.yaml` chưa được ghim: F-64 |
| F-32 (P3) | **Đã biết** (tech-debt) | Với `ruff 0.17.0` (frozen) còn 5 file chưa format: `queries.py`, `warranty.py`, `tests/test_aegis_parity.py`, `tests/test_api.py`, `tests/test_warranty.py`. Dòng chưa format không thuộc dòng nhánh này sửa. `pis_partner.py`, `schemas.py`, `app.py`, `test_pis_partner.py` đã format |

Không có hồi quy: agentos-mcps 279 passed. aegis A và B có cùng danh sách test đỏ với gốc trong báo cáo fix1 (đỏ sẵn do macOS).

## Finding mới

| ID | Mức | Repo + file:line | Mô tả | Kịch bản lỗi | Đề xuất sửa |
|---|---|---|---|---|---|
| F-60 | **P2** | aegis A `kong-routes/tests/ict_pis_read_test.py:94-112` (cùng `:88-92`) | `test_no_error_code_allowlist_mode_exists_yet` sửa `self.api.api` dùng chung cho cả class (đối tượng tạo trong `setUpClass`), rồi `del self.api.api["upstreamErrors"]` trong `finally`. unittest chạy test theo thứ tự chữ cái, nên test này chạy trước `test_the_403_body_reaches_the_caller` và xoá luôn giá trị thật trong `api.yaml`. Assert đầu tiên của nó (lint không báo lỗi `upstreamErrors`) cũng đúng với `status-only` | Đã thử trên bản copy: thêm `upstreamErrors: status-only` vào `api.yaml` thì lint, `ict_pis_read_test` (8 OK) và `data_class_test` đều xanh. Chạy riêng `IctPisRead.test_the_403_body_reaches_the_caller` thì đỏ. Hệ quả: ai bật `status-only` sẽ mất `PISCoreAPI:00404` (AD-5, AD-21) mà test không báo | Trong test F-22, lưu và khôi phục giá trị gốc (`old = self.api.api.get(...)`; `finally`: gán lại `old`, hoặc chỉ `pop` khi trước đó không có), hoặc chạy lint trên `copy.deepcopy(self.api)`. Thêm vào đầu test này `self.assertNotIn("upstreamErrors", self.api.api)` |
| F-61 | P3 | agentos-mcps `servers/ict-log-center/src/ict_log_center/pis_partner.py:215-216`, `tests/test_pis_partner.py:558-585` | Không test nào phân biệt được luật «đoạn **chứa** phrase» (phần sửa F-24). Mọi case dùng phrase `TXN-TEST-0001` (có 4 chữ số liền) nên luật `\d{4}` đã che sẵn | Đột biến M4 (`phrase.lower() in seg.lower()` ⇒ `phrase == seg`): 279 passed. Mã giao dịch có ít hơn 4 chữ số liền (ví dụ `TXNAB12CD`) nằm trong đoạn `ref-TXNAB12CD` sẽ lộ nếu ai sửa lại luật này | Thêm case với phrase không có 4 chữ số liền và không bị luật trộn chữ-số che, ví dụ phrase `ABCD-EFGH`, path `/x/ref-abcd-efgh` ⇒ `/x/{id}` |
| F-62 | P3 (chưa thấy trên log thật) | agentos-mcps `pis_partner.py:94-100`, `:211-225` | Luật che là danh sách chặn. Probe trên bản copy (`partner_path`) cho thấy vẫn giữ nguyên các dạng sau: số chia nhóm ngắn bằng `-` (`/api/x/091-23-45-678`, `/api/x/12-34-56-78-90`), token toàn chữ ≥ 16 ký tự (`/v1/key/ABCDEFGHIJKLMNOPQRST`, `/v1/x/abcdefghijklmnop`), tên có dấu chấm (`/v1/u/nguyen.van.a`), mã ngắn (`SN12A`, `AB12`, `a1b2`, `VT50K`). AD-13 cấm trả SĐT, key, PIN, serial | Chỉ lộ khi một NCC đặt SĐT / key dạng đó vào path. Đo 17–19/11 chưa thấy, nên đây là khe phòng xa | Chuyển sang danh sách cho phép: chỉ giữ đoạn khớp `^[a-z][a-z_-]{0,39}$` hoặc `^v\d{1,2}$` (thêm tên có 1–2 chữ số kiểu `oauth2`, `sha256` nếu cần), mọi đoạn khác ⇒ `{id}`. Nếu giữ danh sách chặn: thêm luật «tổng chữ số ≥ 7 sau khi bỏ `-` `.`» và «token chữ ≥ 16». Thêm case vào `test_partner_path_mask_keys_and_codes` |
| F-63 | P3 (**nghi ngờ**, chưa kiểm trên log) | agentos-mcps `pis_partner.py:166-178` | Nhánh query thứ 2 (LoggerMiddleware / HttpClient) chỉ tìm phrase trong `fields.BodyRequest` hoặc `fields.QueryString`. Dòng HTTP có mã giao dịch chỉ nằm trong `fields.Path` (GET tra trạng thái theo mã ở path, body rỗng) không được trả về | Nếu một NCC (thu hộ / VNPAY chưa thấy trên CI, OQ-10) tra trạng thái bằng `GET /…/{transactionCode}` thì `partner_http` không có hit. W3 ghi «không thấy log gọi NCC trong 7 ngày» (AD-14), trong khi thật ra có gọi | Ở E2E T-11 hoặc bằng một lần đọc Log Center: kiểm có dòng HttpClient nào mang mã giao dịch trong `fields.Path` mà không có trong body / query không. Nếu có: thêm `match_phrase` / `wildcard` trên `fields.Path` vào nhánh 2 (mapping của field cần kiểm trước), cộng test query |
| F-64 | P3 | aegis B `kong-routes/apis/ict-log-center/tools.yaml` (args `from` / `to` / `size` và câu «Không body…» của tool mới); `tests/ict_log_pis_partner_calls_test.py:77-92` | Snapshot chỉ ghim `openapi.yaml`, enum kind, giải nghĩa kind và `select`. Văn bản model đọc trong `tools.yaml` (mô tả arg, câu «Không body, không header, không host») không được ghim. Mô tả `from` / `to` (aegis và `openapi.json`) chỉ ghi «ISO-8601 có múi giờ», không nói từ F-30 dạng basic / dấu cách bị trả 400 | Đột biến B8 (mô tả `size` thành «1–500») và B9 (xoá câu «Không body…») đều **sống**. Model gửi `2026-11-18 08:00:00+07:00` sẽ nhận 400 `date_invalid`. Lỗi này tự sửa được khi model thử lại, nên chỉ là P3 | Thêm vào `ict_log_pis_partner_calls_test.py` assert cho mô tả `size` (có «1–20»), cho câu «Không body», và assert mô tả arg không mâu thuẫn với `minimum` / `maximum` trong snapshot. Thêm «dạng YYYY-MM-DDTHH:MM:SS±HH:MM» vào mô tả `from` / `to` của `PisPartnerCallsRequest` (mcps), rồi chép sang aegis bằng `--write-snapshot` |

### Đã soát, không thấy lỗi (có bằng chứng)

- **Rò body / host / secret:** câu trả lời dựng từng field từ tên. `messageTemplate`, `BodyRequest`, `BodyResponse`, `RequestHeaders`, `Host` chỉ đọc trong service. `test_answer_never_carries_body_or_pii` và `test_host_and_userinfo_never_returned` bắt được việc rò. Đột biến M17 (đưa `fields.Host` vào câu trả lời) ⇒ đỏ. Path có `%`, `+`, `@`, `:`, `;` hoặc khoảng trắng bị bỏ hẳn (probe: `/api/phone/+849…` ⇒ không có path).
- **Query cố định:** MCP tool sinh từ aegis B chỉ có 4 arg (`phrase`, `from`, `to`, `size`) và body là `{"phrase":…,"from":…,"to":…,"size":…}` (`toRawJson`). Service dùng `extra="forbid"`, `PHRASE_PATTERN`. Đột biến B10 (thêm arg `query`) bị lint chặn. Đột biến M18 (bỏ phrase khỏi nhánh 2) và M19 (`sort asc`) ⇒ đỏ.
- **Múi giờ:** `to_utc` chuyển cả `+07:00` lẫn `+00:00` về `…Z`. Đột biến M16 ⇒ đỏ. Filter `range` gửi chuỗi có offset cho ES.
- **Contract mcps ↔ aegis:** `openapi.json` ↔ snapshot ↔ `openapi.yaml` khớp (test live OK). `select` = đúng 8 key hit + `total` / `partial`. Server `ict-log-read`, `x-log-index` nằm trong `keyScope`. `openapi.json` đã sinh lại, không lệch (`diff -q` rc=0).
- **Giới hạn size:** `size` 1–20, `strict`. ES được hỏi tối đa 100 dòng, `MAX_BODY_BYTES` áp chung. `allow_partial_search_results=false`.
- **Lỗi upstream (mcps):** `ApiError` trả mã cố định; lỗi khác ⇒ 500 `internal_error`, log chỉ ghi tên kiểu lỗi.
- **aegis A allowlist:** `select` = đúng AD-4 «Giữ». Đột biến A2 (`customerPhone`), A3 (`detail.softwareKeys`), A8 (`totalBillAmount`) ⇒ đỏ. A5 (bỏ `PISCoreAPI:00404` khỏi mô tả), A6 (`dataClass`), A7 (`tenants`) ⇒ đỏ.

## Lệnh đã chạy

Trạng thái trước / sau (cả 3 checkout): `git branch --show-current && git status --short && git diff --stat`, lưu ra
scratchpad rồi `diff` ⇒ **giống hệt**. Hash bổ sung (`git diff | shasum`, `git status --short --untracked-files=all | shasum`):
agentos-mcps 05199a2714e1 / ec25d2561890; aegis 31078bafc2e2 / 2a474c7d4596; aegis-wt 93525c521593 / fea1120f08ac.

agentos-mcps (`agentos-mcps/`):
```
$ uv run --frozen ruff check servers/ict-log-center
All checks passed!
$ uv run --frozen pytest servers/ict-log-center -q
279 passed in 7.43s
$ uv run --frozen --package ict-log-center python -m ict_log_center.openapi | diff -q - servers/ict-log-center/openapi.json
(rc=0)
$ uv run --frozen ruff format --check --output-format concise servers/ict-log-center
5 files would be reformatted, 15 files already formatted   (F-32)
```
Đột biến (bản copy `scratchpad/mcps`, `uv sync --frozen --all-packages`, 279 passed trước khi đột biến): 20 đột biến
M1–M20, 19 bị bắt, **M4 sống** (F-61). Probe che path / host / UTC bằng `uv run --frozen python probe1.py` trên bản copy (F-62).

aegis A (`aegis/kong-routes`):
```
$ uv run --no-project --with pyyaml python scripts/build.py lint
lint: 32 API(s), 152 tool(s), 1 existing MCP server(s), ok
$ uv run --no-project --with pyyaml python -I tests/ict_pis_read_test.py      Ran 8 tests OK
$ … tests/data_class_test.py                                                  Ran 19 tests OK
$ … tests/upstream_errors_test.py                                             Ran 5 tests OK
mọi tests/*_test.py trừ *_kong_test.py, pre_function_test.py: pass=34 fail=3
  red: deliver_in_cluster_test.py egress_access_test.py proxy_catalog_test.py   (= gốc 37ca1252 trong fix1)
```
Đột biến trên bản copy `scratchpad/kongA`: A2–A8 bị bắt. **`upstreamErrors: status-only` sống** qua lint, `ict_pis_read_test` và `data_class_test`.
Chạy riêng `IctPisRead.test_the_403_body_reaches_the_caller` thì FAILED (F-60).

aegis B (`aegis-wt-pis-partner-calls/kong-routes`):
```
$ uv run --no-project --with pyyaml python scripts/build.py lint
lint: 31 API(s), 149 tool(s), 1 existing MCP server(s), ok
$ … tests/ict_log_pis_partner_calls_test.py                                   Ran 5 tests OK (skipped=1)
$ AGENTOS_MCPS_OPENAPI=/Users/nguyenduytoai/Workspaces/work/agentos/agentos-mcps/servers/ict-log-center/openapi.json \
  … tests/ict_log_pis_partner_calls_test.py                                   Ran 5 tests OK
$ … tests/log_center_multi_chain_test.py                                      Ran 11 tests OK
$ … tests/ict_log_errors_test.py                                              Ran 5 tests OK
mọi tests/*_test.py trừ *_kong_test.py, pre_function_test.py: pass=30 fail=2
  red: deliver_in_cluster_test.py egress_access_test.py                       (= gốc 2123fccf trong fix1)
```
Đột biến trên bản copy `scratchpad/kongB`: B1–B7, B10 bị bắt. **B8, B9 sống** (F-64). Dump MCP tool sinh ra
(`build.mcp_servers`) để kiểm args / body template.

## Kết luận G8

0 P0, 0 P1 mới. F-21 (P1) vẫn chặn merge T-2. Muốn tới 0 P0–P3 thì cần sửa F-60 (P2, một test aegis A) và
F-61 / F-64 (bổ sung test). F-62 / F-63 sửa được hoặc ghi ledger G10. F-63 cần một lần đọc log để xác nhận.
