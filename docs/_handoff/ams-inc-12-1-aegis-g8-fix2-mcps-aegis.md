# INC-12.1 G8 fix 2: agentos-mcps + aegis (A, B), F-60..F-64

> 2026-11-20 · #2302. **Chưa commit / push / issue / MR**, không gọi API ghi. Báo cáo gốc:
> `ams-inc-12-1-aegis-g8-pass2-mcps-aegis.md`. Spec chỉ đọc (AD-5, AD-14, AD-21, AD-46..AD-50), không sửa.
> Đột biến: aegis chạy trên bản copy trong scratchpad (đã xoá). Ở mcps, đột biến ghi tạm vào file nguồn rồi chép lại bản
> đã lưu, `cmp` xác nhận giống hệt.
> Dữ liệu test là mẫu giả: SĐT chia nhóm `090-00-00-001`, phrase `ABCD-EFGH`, token chữ dựng bằng chữ cái. Không
> có dãy ≥ 9 chữ số (`grep -nE '[0-9]{9,}'` không ra kết quả), không thêm host / IP mới.

## Bảng F-60..F-64

| Finding | Repo | Cách sửa | Bằng chứng |
|---|---|---|---|
| F-60 (P2) | aegis A | `test_no_error_code_allowlist_mode_exists_yet` không còn sửa `self.api` dùng chung. Test chạy lint trên `probe = copy.deepcopy(self.api)`. Trước và sau probe đều có `assertNotIn("upstreamErrors", self.api.api)` | Thêm `upstreamErrors: status-only` vào `api.yaml` trên bản copy, rồi chạy cả file theo thứ tự thường: **FAILED (failures=2)** (`test_no_error_code_allowlist_mode_exists_yet` và `test_the_403_body_reaches_the_caller`). Ở pass 2 bản cũ vẫn xanh (8 OK). Bỏ đột biến (xoá bản copy) thì bản thật: 8 OK |
| F-61 (P3) | mcps | Test mới `test_segment_containing_the_phrase_is_masked`. Phrase giả `ABCD-EFGH` không có chữ số. Có 3 path chữ thường: `/x/ref-abcd-efgh`, `/x/abcd-efgh-ref`, `/x/abcd-efgh`, kỳ vọng `/x/{id}`. Cùng path đó với phrase khác thì giữ nguyên | **M4** (`phrase.lower() in seg.lower()` ⇒ `phrase == seg`) cho **3 failed**, trên cả luật cũ (blocklist) lẫn luật mới (allowlist). Revert: pass |
| F-62 (P3) | mcps (+ B sync) | **Chuyển sang allowlist** (lý do ở mục «Quyết định cho spec»). `is_static_name(seg)` giữ nguyên một đoạn trong 3 trường hợp. (1) Tên tĩnh `_STATIC_NAME`: chữ hoa/thường nối bằng `-`/`_`, không chữ số, không `.`, ≤ 40 ký tự. Đoạn khớp `_LETTER_SECRET` (hex/UUID ≥ 16, nhóm in hoa gạch nối `XXXXX-XXXXX`, ≥ 16 chữ cái liền, ≥ 7 chữ in hoa liền) thì vẫn che. (2) `_VERSION` `v1`..`v99`. (3) `_WORD_DIGIT` chữ thường 4–15 chữ cái + 1 chữ số (`oauth2`). `is_id_segment` = chứa phrase **hoặc** không phải tên tĩnh. Bỏ `_ID_SEGMENT` / `_ALNUM` vì luật mới đã bao trọn. Mọi đoạn luật cũ che thì luật mới vẫn che | 19 case mới trong `test_partner_path_mask_keys_and_codes`: `090-00-00-001`, `12-34-56-78-90`, `ABCDEFGHIJKLMNOPQRST`, `abcdefghijklmnop`, `ABCDEFGHIJ`, `nguyen.van.a`, `SN12A`, `AB12`, `a1b2`, `VT50K`, `sha256`, `abcd-efab-cdef-abcd`, 43 ký tự `xyz-…`, `..`, `-` đều ⇒ `{id}`. `Billing/GetBill`, `V2/services/TopupInterface`, `v12/get_status/by-order`, `oauth2/v2/token` giữ nguyên. Đột biến: N1 (khôi phục blocklist cũ) 13 failed; N2 (cho chữ số / dấu chấm) 20; N3 (bỏ giới hạn 40) 1; N4 (bỏ luật ≥ 16 chữ) 1; N5 (bỏ luật ≥ 7 in hoa) 1; N6 (bỏ hex) 1; N7 (bỏ nhóm key) 3; N8 (`_WORD_DIGIT` nới) 3; N9 (`_VERSION` nới) 1; N10 (bỏ luật phrase) 3. **Không đột biến nào sống.** Lần chạy đầu N3 sống vì case `abc-…` bị luật hex che sẵn, nên đã đổi case sang `xyz-…` |
| F-63 (P3, nghi ngờ) | mcps | **Có thêm code.** Nhánh 2 (LoggerMiddleware / HttpClient) thêm `match_phrase` trên `fields.Path` bên cạnh `BodyRequest` / `QueryString`. Grep cho thấy service đã dùng field này: `warranty.py:167` `_phrase("fields.Path", BOLTECH_CONTRACTS_PATH + phrase)` (cùng index PIS Integration, cùng template HttpClient, tool `searchPisCancelErrorLogs`) và `sources.py:64` (`_SERILOG_SEARCH`, `multi_match` phrase). Path trả về vẫn qua `mask_segments` | `test_query` ghim clause mới. Test mới `test_partner_get_with_the_code_in_the_path_only` (GET, mã chỉ ở path ⇒ `partner_http`, path `/api/v1/transactions/{id}/status`, không lộ mã / host). Đột biến N11 (bỏ clause) ⇒ 3 failed. **Ledger (G10): vẫn kiểm ở E2E T-11.** Cần một lời gọi GET NCC có mã chỉ ở path, để xác nhận có dòng như vậy và mapping `fields.Path` khớp được phrase (text). Nếu field là keyword thì clause không khớp nhưng vô hại |
| F-64 (P3) | aegis B (+ mcps) | **mcps:** `PisPartnerCallsRequest` ghi đè `from` / `to` (alias giữ nguyên), mô tả: «ISO-8601 dạng mở rộng YYYY-MM-DDTHH:MM:SS±HH:MM (hoặc đuôi Z, giây lẻ tuỳ chọn); dạng basic (20261118T080000+0700), dấu cách thay T hoặc thiếu múi giờ ⇒ 400». Mô tả này đúng với `EXTENDED_ISO` + `_aware` (F-30) đã đọc trong `schemas.py`. `_Window` của 19 tool khác không đổi. **B:** `tools.yaml` arg `from` / `to` mang cùng nội dung (thêm «⇒ lỗi 400»). Thêm 3 test đọc MCP tool do `build.mcp_servers` sinh ra, tức văn bản model đọc: `test_size_text_matches_the_schema_bounds` (mô tả `size` «(1–20, mặc định 20)» = `minimum` / `maximum` / `default` của snapshot, mô tả tool có «(1–20)»), `test_no_body_no_header_no_host_is_said`, `test_time_args_say_which_form_is_refused` (có đủ các cụm, ví dụ khớp dạng mở rộng, snapshot có «dạng basic») | B (bản copy): **B8** (`size` «1–500») FAILED; **B9** (xoá câu «Không body…») FAILED; B11 (`from` về «ISO-8601 có múi giờ») FAILED; B12 (ví dụ có dấu cách) FAILED; B13 (bỏ «mặc định 20») FAILED. mcps: test mới `test_time_description_names_the_accepted_form` (from / to). Test này kiểm cụm chữ, kiểm ví dụ trong mô tả ⇒ 200, ví dụ basic trong mô tả ⇒ 400 `date_invalid`, ví dụ đổi `T` thành dấu cách ⇒ 400. N12 (mô tả nói basic «cũng được») ⇒ 3 failed |

## File đổi

**agentos-mcps** (`servers/ict-log-center`):
- `src/ict_log_center/pis_partner.py`: F-62 allowlist, F-63 clause `fields.Path`, docstring.
- `src/ict_log_center/schemas.py`: F-64 mô tả `from` / `to` của `PisPartnerCallsRequest`, F-62 mô tả `PisPartnerCallHit.path`.
- `tests/test_pis_partner.py`: F-61, F-62, F-63, F-64. Một kỳ vọng cũ đổi theo hướng chặt hơn: `/ItopupService1.4/services/TopupInterface` trước giữ nguyên, nay là `/{id}/services/TopupInterface` (đoạn có dấu chấm).
- `openapi.json`: sinh lại, chỉ đổi 3 `description` (`path`, `from`, `to`). Cấu trúc, thứ tự property, kiểu, giới hạn giữ nguyên.
- `README.md`: luật che path (allowlist + giới hạn), query có `fields.Path`.

**aegis A** (`kong-routes`): `tests/ict_pis_read_test.py` (F-60, `import copy`).

**aegis B** (`kong-routes`):
- `tests/ict_log_pis_partner_calls_snapshot.json`: sinh bằng `--write-snapshot`.
- `apis/ict-log-center/openapi.yaml`: mô tả `from` / `to` / `path` chép từ snapshot.
- `apis/ict-log-center/tools.yaml`: mô tả tool (path «chỉ giữ nguyên đoạn là tên tĩnh, đoạn khác thành {id}»), arg `from` / `to`.
- `tests/ict_log_pis_partner_calls_test.py`: F-64, 5 ⇒ 8 test, docstring.

Ngoài các file trên, ba checkout giữ nguyên trạng thái của fix1 (xem `git status --short` cuối báo cáo).

## Output gate

agentos-mcps (`agentos-mcps/`):
```
$ uv run --frozen ruff check servers/ict-log-center && uv run --frozen pytest servers/ict-log-center -q
All checks passed!
304 passed in 7.60s                      (gốc pass 2: 279; +25 test)
$ uv run --frozen --package ict-log-center python -m ict_log_center.openapi | diff -q - servers/ict-log-center/openapi.json
rc=0
$ uv run --frozen ruff format --check …/pis_partner.py …/schemas.py …/tests/test_pis_partner.py
3 files already formatted                (5 file F-32 cũ vẫn như trước, không đụng)
```

aegis A (`aegis/kong-routes`, `feat/ict-pis-read`):
```
$ uv run --no-project --with pyyaml python scripts/build.py lint
lint: 32 API(s), 152 tool(s), 1 existing MCP server(s), ok
ict_pis_read_test: Ran 8 tests OK · data_class_test: Ran 19 tests OK · upstream_errors_test: Ran 5 tests OK
mọi tests/*_test.py trừ *_kong_test.py, pre_function_test.py: pass=34 fail=3
  red: deliver_in_cluster_test.py egress_access_test.py proxy_catalog_test.py   (= gốc, đỏ sẵn do macOS)
```

aegis B (`aegis-wt-pis-partner-calls/kong-routes`, `feat/ict-log-pis-partner-calls`):
```
$ uv run --no-project --with pyyaml python scripts/build.py lint
lint: 31 API(s), 149 tool(s), 1 existing MCP server(s), ok
ict_log_pis_partner_calls_test: Ran 8 tests OK (skipped=1)
AGENTOS_MCPS_OPENAPI=/Users/nguyenduytoai/Workspaces/work/agentos/agentos-mcps/servers/ict-log-center/openapi.json \
  ict_log_pis_partner_calls_test: Ran 8 tests OK
log_center_multi_chain_test: Ran 11 tests OK · ict_log_errors_test: Ran 5 tests OK
mọi tests/*_test.py (có AGENTOS_MCPS_OPENAPI) trừ *_kong_test.py, pre_function_test.py: pass=30 fail=2
  red: deliver_in_cluster_test.py egress_access_test.py                         (= gốc)
```
Trước khi sync, test live báo lệch (`test_snapshot_matches_the_service_openapi_json` FAIL). Sau `--write-snapshot`,
`test_openapi_yaml_operation_is_the_service_snapshot` báo lệch cho đến khi `openapi.yaml` được chép theo. Quy trình
ở docstring hoạt động đúng như mô tả.

## Quyết định cho spec (để orchestrator ghi, file này không sửa spec)

1. **AD-48 (F-62):** câu «is_id_segment giữ luật cũ … thêm …» không còn đúng. Đề xuất ghi lại như sau. Che path là
   **allowlist**: đoạn chỉ giữ nguyên khi là tên tĩnh (chữ, `-`, `_`, không chữ số, không `.`, ≤ 40; `vN`; chữ
   thường + 1 chữ số như `oauth2`), không chứa phrase, không có dạng key / token toàn chữ (hex ≥ 16, nhóm in hoa gạch
   nối, ≥ 16 chữ liền, ≥ 7 in hoa liền). Đoạn khác ⇒ `{id}`. Lý do chọn allowlist thay vì mở rộng blocklist:
   allowlist che **ít nhất mọi đoạn luật cũ che**, nên không phá AD-48 «chiều an toàn: che thừa». Cấu trúc contract
   (field, kiểu) không đổi, chỉ mô tả `path` đổi (AD-49 / AD-50 không bị ảnh hưởng). Cái mất là khả năng đọc đoạn có
   chữ số / dấu chấm (`ItopupService1.4`, `sha256`). Giới hạn còn lại: một từ toàn chữ ngắn (vd tên người viết liền
   không dấu) vẫn giữ nguyên.
2. **AD-50 / F-30 (F-64):** mô tả `from` / `to` của tool này nêu rõ dạng mở rộng và dạng bị 400. Ghi kèm vào AD-47 /
   AD-50.
3. **AD-14 / F-63:** nhánh 2 của query nay tìm phrase trong cả `fields.Path`. Ledger G10: kiểm ở **E2E T-11**
   (GET NCC có mã chỉ ở path; mapping `fields.Path`).
4. **AD-46 (F-60):** test ghim F-22 không còn sửa object dùng chung. Không đổi quyết định.
5. AgentOS mock / golden: shape không đổi. Path trong fixture có thể cần đổi nếu fixture chứa đoạn có chữ số hoặc dấu
   chấm ngoài `vN` / `oauth2` (nay là `{id}`).

## `git status --short` (sau fix)

```
## agentos-mcps (feat/ict-pis-partner-calls)
 M servers/ict-log-center/README.md
 M servers/ict-log-center/openapi.json
 M servers/ict-log-center/src/ict_log_center/app.py
 M servers/ict-log-center/src/ict_log_center/schemas.py
 M servers/ict-log-center/tests/test_aegis_parity.py
 M servers/ict-log-center/tests/test_api.py
?? servers/ict-log-center/src/ict_log_center/pis_partner.py
?? servers/ict-log-center/tests/test_pis_partner.py
## aegis (feat/ict-pis-read)
 M kong-routes/README.md
 M kong-routes/tests/data_class_test.py
?? kong-routes/apis/ict-pis-app-service/
?? kong-routes/tests/ict_pis_read_test.py
## aegis-wt-pis-partner-calls (feat/ict-log-pis-partner-calls)
 M kong-routes/apis/ict-log-center/api.yaml
 M kong-routes/apis/ict-log-center/openapi.yaml
 M kong-routes/apis/ict-log-center/tools.yaml
 M kong-routes/tests/log_center_multi_chain_test.py
?? kong-routes/tests/ict_log_pis_partner_calls_snapshot.json
?? kong-routes/tests/ict_log_pis_partner_calls_test.py
```
