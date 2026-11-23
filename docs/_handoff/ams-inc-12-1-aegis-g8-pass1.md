# ams-inc-12-1-aegis — G8 senior review, pass 1 (#2302)

> 2026-11-19 · CHỈ BÁO CÁO (không sửa file repo, không commit / push, không gọi hệ thống ngoài có ghi).
> Spec `docs/specs/ams-inc-12-1-aegis.html` (Pass 6) + handoff `ams-inc-12-1-aegis-stage-1-done.md`.
> Phạm vi: (1) AgentOS diff đã stage vs `merge-base origin/ci`; (2) agentos-mcps `feat/ict-pis-partner-calls`;
> (3) aegis A `feat/ict-pis-read`; (4) aegis B `feat/ict-log-pis-partner-calls` (trên !321).
> Phần 2–4 do một sub-agent reviewer đọc (kết quả gộp ở dưới, ghi rõ nguồn).

## Tổng số

| Mức | Số | Ghi chú |
|---|---|---|
| P0 | 0 | Không đường ghi ngoài HITL, không rò body / host / secret ra output tool |
| P1 | 2 | F-1 (bằng chứng ghi sai «NCC đã nhận và trả kết quả»), F-21 (aegis A thiếu `catalyst:`) |
| P2 | 13 | 8 AgentOS + 5 aegis / agentos-mcps |
| P3 | 14 | 8 AgentOS + 6 aegis / agentos-mcps |

## Kiểm các điểm đặc biệt (a)–(f)

| # | Điểm | Kết quả | Bằng chứng |
|---|---|---|---|
| a | Mọi đường GHI chỉ qua HITL / handoff, golden writes 0 | ✅ | W3 không có skill ghi; chỉ `workflow_handoff` tới W1-02 / W1-04. Golden 36 case `unapproved_writes 0`. W1-04 `s03b_jira_add_attachment` nằm sau `s03_approval`, có guard `evidence_files and ready == 1`. aegis A chỉ có 1 GET |
| b | Mỗi lượt đúng 1 thẻ chuyển giao | ✅ (kèm ghi chú) | Guard `s06f` / `s06g` loại trừ nhau theo `check_id`; `no_ticket_no_code` ra 0 thẻ. Lượt MANUAL + ticket Open + chưa Monitor thì thêm thẻ W1-02 `fields_only` (R-15 cho phép), xem F-17 |
| c | Ticket đọc lỗi + có mã ⇒ vẫn tra; không mã + không đọc ⇒ degraded, không chuyển giao | ✅ | `c121_ticket_unreadable_typed_code` gọi order / PIS / log, ra W1-04. `c121_ticket_unreadable_no_code_degraded` ra degraded, chỉ gọi `jira_get_issue`, 0 thẻ |
| d | Ảnh đối tác đủ 3 điều kiện | ✅ | `s04e_facts.part_ok = i and ii_ok and iii`; `ii_ok` so với mã ticket ∪ `transactionCode` PIS. Golden có case thiếu (i) / (ii) / (iii), mã GD lệch và mã GD = mã PIS |
| e | Không lộ chữ ticket / tác giả tệp / PII trong output | ⚠️ | `s00b` đặt summary / description / attachments = None (golden `$present: false`). Còn lại: OCR thô (có serial) nằm trong output s02b–s02e (F-5); lỗi tool thô vào comment W1-04 (F-4); dãy ≥ 12 số có thể vào cause (F-6) |
| f | Ảnh hưởng use case khác | ✅ (kèm ghi chú) | Thư viện chỉ THÊM version (đã so từng entry: removed 0, changed 0). Golden W3 khác bằng origin/ci. W1-04 không truyền `evidence_files` thì 3 bước mới bị guard bỏ qua, golden W1-04 strict 1.0. `mcp_servers` W3 bỏ `pim` / `rsa-ecom`, workflow khác không dùng. Rủi ro: trọng số từ khoá INC-12.3 (F-8), test nới cho mọi workflow W3 (F-7) |

## Finding — AgentOS (`wt-inc-12-1`, tự review)

Đường dẫn file tính từ gốc worktree. `W3` = `services/runtime/workforce_seed/packs/ams-w3-finance-reconciliation.json`, workflow `wf_ams_inc_12_1` 2.0.0 (số dòng lấy theo step id, vì JSON đã sinh).

| # | Mức | File : vị trí | Vấn đề | Vì sao | Cách sửa | Cách kiểm |
|---|---|---|---|---|---|---|
| F-1 | **P1** | W3 `s04e_facts` derivation `evidence_rows`: `['Ghi chú log NCC', cell_text(col['log_note']) or 'NCC đã nhận và trả kết quả']` | `log_note` rỗng thì ảnh bằng chứng ghi «NCC đã nhận và trả kết quả», kể cả khi không tra log (PIS 00404, không thấy đơn lẫn PIS, PIS có 0 giao dịch, s04c bị skip) hoặc log chỉ có dòng `http` 200. Đã thấy trong output golden `c121_pis_not_found_403` và `c121_order_and_pis_not_found` | R-8 / R-13: bằng chứng gửi requester phải đúng dữ liệu đọc. AD-14: không hit thì «không thấy log…». Câu này là khẳng định sai, gắn lên ticket qua `evidence_files` | Thêm vào `s04d` cờ `log_checked = len(per) > 0` và `answered_any`. Dùng «NCC đã nhận và trả kết quả» chỉ khi có `partner_response_type` hoặc `partner_http` < 400. 0 giao dịch thì «chưa tra log (không có giao dịch PIS)». Các trường hợp khác thì «không thấy lỗi gọi NCC trong log» | Thêm vào golden `c121_pis_not_found_403` / `c121_order_and_pis_not_found` khẳng định `outputs.s04e_facts.rows_derived.0.evidence_rows` không chứa «NCC đã nhận». Chạy `score121.py`, kiểm `_broken` |
| F-2 | P2 | W3 `s04e_facts.image_asks_all`; input `not_read` bị đặt None mà không dùng | Ticket chỉ có ảnh HEIC / WEBP / > 3 MB thì `readable_count = 0`, `go_images = 0`, s02e bị skip, mất `unusable`. Câu hỏi chỉ còn «thiếu ảnh pending / đối tác», không bảo gửi lại ảnh đúng định dạng | R-11 / Verification: «ảnh HEIC / > 3 MB ⇒ lý do chưa đọc». Golden chỉ có case HEIC đi kèm ảnh đọc được | Trong `image_asks_all` cộng `[cell_text(u['why']) for u in (col['not_read'] or [])]` khi `images` rỗng, và bỏ trùng như hiện tại | Case đối kháng `adv_heic_only` (lệnh 8) hiện ra asks không có `anh-iphone.heic`. Sau khi sửa phải có. Nên thêm case này vào golden |
| F-3 | P2 | golden `wf_ams_inc_12_1.jsonl`; `tools/mcp_mock/fixtures/ict-pis-read.json`, `ict-order-read.json` | Không có case golden nào ra `lookup_error` (0/36). Mock `ict-pis-read.getTransactionStatusByOrderCode` và `ict-order-read.getOrderCheckSnapshot` / `getOrderByOrderCode` không có mode lỗi (`__timeout__`), nên không viết được case | AD-32 là một kết cục có đích (W1-04 cho Monitor) nhưng chưa test. Lỗi tải ảnh, lỗi PIS khác 00404 và lỗi order chưa có test | Thêm mode `__timeout__` (ADD-only) cho 3 tool. Thêm golden: PIS lỗi, order lỗi, tải ảnh lỗi ⇒ `lookup_error`, 1 thẻ W1-04, `keep_status`, 0 W1-02 | `set_mode` báo `has no fixture mode '__timeout__' (have: ['default'])` (lệnh 8) |
| F-4 | P2 | W3 `s03c_order_facts.error_text`, `s04b_pis_facts.error_text` (`report[0].error[:300]`), `s04e.detail`, `s06e.reply_cause` | Ở `lookup_error`, cause gửi W1-04 (comment lên ticket cho requester đọc) chứa nguyên chuỗi lỗi tool. `step_for_each.collect` ghi `str(exc)`, ví dụ `call failed, status: 403, response: {…}`. Thân lỗi upstream đi nguyên vì aegis không đặt `upstreamErrors` (xem F-22) | Security-by-default «No-leak». R-6: không trả PII. Lỗi nội bộ không nên lên comment requester | Chỉ đưa vào cause một nhãn gọn: «tra PIS lỗi (HTTP <status>)» lấy bằng `regex_extract(error, 'status: ([0-9]{3})')`, hoặc «tra đơn RSA lỗi (<tool_error>)». Chuỗi thô chỉ để trong `detail` của result cho AMS | Golden mới ở F-3 kiểm `reply_cause` không chứa `response:` / `{` |
| F-5 | P2 | W3 `s02c_image_text` (`ocr`, `image_texts`, `read_items`), `s02e_image_rows` (`ex`, `fields_raw`, `read`); output `s02b_image_ocr` | Chữ OCR thô và `partner_result` chưa che còn nằm trong output các bước. Golden `c121_partner_result_digits_masked`: chuỗi `serial <dãy 11 chữ số>` còn ở 8 đường output, dù kết quả cuối đã che `***`. Scorer báo `pii 0`, tức scorer không bắt loại này | R-11: «OCR không trích … serial / PIN, key». Ảnh thẻ cào hay key thật có thể lộ PIN / serial trong lượt chạy. Đây là tiền lệ INC-03.1 (cùng cách), nên xếp P2 | s02e: thêm `ex`, `fields_raw`, `read`, `ocr_unread` = None. s02c: thêm `fetch`, `ocr`, `ocr_report`, `image_texts` = None, và che dãy ≥ 9 chữ số trong `read_items.text` trước s02d (extractor không cần các dãy đó). Phần output thô của s02b là giới hạn nền tảng, ghi ledger G10 | Chạy lại `score121.py --dump` và grep dãy ≥ 9 số (khối `LONG DIGITS?`), kỳ vọng chỉ còn `s02b` |
| F-6 | P2 | W3 `s00b_ticket_facts.so_pattern` `[0-9]{5}[A-Za-z0-9_-]{7,35}` | Độ dài tối thiểu 12 ký tự, trong khi spec ghi SO dài 24–32. Mọi dãy thuần số ≥ 12 (CCCD 12 số, số tài khoản, mã GD ngân hàng) bị coi là mã đơn. Khi đó `count > 1` ⇒ `need_code`, và `missing_text` liệt kê nguyên các dãy đó vào cause / result W1-04 (comment Jira) | Spec «Đối chiếu ticket thật»: SO dài 24–32 ký tự. R-1 / AD-10: không đưa dãy ≥ 9 chữ số ra output | Nâng cận dưới lên theo dữ liệu thật, ví dụ `{15,35}` (đủ cho 30298-MOCK-… = 17). Hoặc loại mã thuần số dưới 20 ký tự. Khi liệt kê mã trong `missing`, che dãy ≥ 9 chữ số | Thêm golden: mô tả có SO + một dãy 12 số ⇒ vẫn 1 mã, tra bình thường |
| F-7 | P2 | `services/tests/test_s1_w3_pack.py:48` `AUTHOR_STEP_KEYS` | Thêm `for_each`, `title`, `skill_ref` vào tập khoá bỏ qua khi so với generator, áp cho **mọi** workflow W3 (01_1, 05_1, 16_1, 16_2…), không riêng INC-12.1. Các workflow đó giờ có thể lệch `for_each` / `skill_ref` mà test không bắt | Hỏi «test có bị nới không»: có, nới rộng hơn mức cần | Giữ tập cũ. Chỉ áp tập mở rộng khi `wf["id"] == "wf_ams_inc_12_1"` | Đổi `skill_ref.version` của một bước wf_ams_inc_01_1 trong bản sao ⇒ test phải đỏ (hiện vẫn xanh) |
| F-8 | P2 | `ams-w1-ticket-coordination.json` bảng `ams_use_case_keywords` 1.12.0, 7 dòng INC-12.3 trọng số 2 | Mỗi từ khoá INC-12.1 cộng thêm `30298` thì được 2 điểm, kể cả từ rất chung «Đang xử lý». Ticket đơn online 30298 của use case khác có «Đang xử lý» / «thu hộ» trước đây chỉ cho INC-12.1 1 điểm, nay INC-12.3 được 2 điểm, có thể thắng hoặc hoà với use case đúng | AD-23 chỉ xét lệch giữa 12.1 và 12.3 (vô hại), không xét use case khác (điểm f) | Dùng trọng số 1.05–1.1 cho dòng INC-12.3: vẫn thắng INC-12.1 nhưng không mạnh hơn INC-12.1 đối với use case khác. Hoặc bỏ dòng «Đang xử lý ∧ 30298» | Golden W1-01: thêm 1 ticket 30298 của use case khác có «Đang xử lý», route phải giữ nguyên |
| F-9 | P2 | W3 `s04d_log_rows.checks.http_bad` chỉ xét `kind == 'partner_http'` | AD-14 (bản sửa) ghi «gọi NCC lỗi khi có dòng `partner_http` hoặc `http` status ≥ 400». Code bỏ qua `http` ≥ 400. Trên PROD chỉ có `http` / `partner_http`, nên PIS integration trả 500 thì không có ghi chú | Lệch chữ spec (handoff W3 mục 8 ghi chỉ partner_http, tức spec và code không khớp) | Chọn một bên rồi đồng bộ: thêm `http` ≥ 400 (ghi chú «PIS integration trả HTTP <n>»), hoặc sửa AD-14 thành «chỉ partner_http» kèm lý do (http gồm cả gọi nội bộ) | Golden: log PROD có `http` 500 ⇒ ghi chú đúng theo bên đã chọn |
| F-10 | P3 | W3 `s04e.part_problems` | Câu «mã giao dịch pending trên ảnh đối tác … (<txn>) không trùng» chép nguyên `pending_txn_code` do OCR trích. Nếu OCR lấy nhầm SĐT hay serial thì chuỗi đó lên comment | R-11 (không trích SĐT / serial) mới chỉ dựa vào chỉ dẫn LLM | Che dãy ≥ 9 chữ số trong `txn` trước khi đưa vào câu | Golden mã GD lệch với dãy 11 số ⇒ câu có `***` |
| F-11 | P3 | W3 `s04d.log_lines` | `path` rỗng thì ra `· POST  · HTTP 500` (hai khoảng trắng, thấy ở output `c121_ncc_failed_partner_http_500`) | Rõ ràng | Ghép `method` và `path` bằng `join_text([...] if v != '', ' ')` | Output golden |
| F-12 | P3 | W3 `s04e.evidence_rows` «Kênh bán (PIS)» | Ở `pis_not_found`, cột này ghi «chưa đọc được», trong khi thực tế là PIS không có giao dịch | Rõ ràng R-8 | Dùng «không có giao dịch PIS» khi `pis_not_found == 1` | Output `c121_pis_not_found_403` |
| F-13 | P3 | W3 `s04e.image_asks_all` / `notes` | Câu gửi requester ghi «chưa đọc được ticket (http)». `tool_error` là nhãn nội bộ (`http` / `timeout` / …), requester không hiểu | Rõ ràng | Đổi nhãn sang câu tiếng Việt (bảng nhỏ: http / timeout ⇒ «lỗi kết nối Jira», auth ⇒ «không có quyền đọc», …) | Output `c121_ticket_unreadable_typed_code` |
| F-14 | P3 | W3 `s00b.text_too_long`, `typed_note` | Mô tả trên 10 000 ký tự ⇒ `ticket_codes = []` ⇒ `need_code` «Ticket chưa có mã đơn hàng», sai lý do. Nếu có mã nhập thì `typed_note` còn ghi «không có trong ticket» | Rõ ràng R-1 | Thêm lý do «mô tả ticket quá dài để đọc mã», và bỏ `typed_note` khi `text_too_long == 1` | Golden mô tả > 10 000 ký tự |
| F-15 | P3 | W3 `s06e_ticket_text` | Giữ `reporter`, `reporter_name`, `ticket_error`… trong `rows_derived` (không đặt None). Chỉ cần cho `who` | R-1 «output không chứa tên người báo», trừ greeting mention theo AD-16 | Thêm `reporter`, `reporter_name` = None sau `who` | `$present: false` trong golden |
| F-16 | P3 | W3 `s00b.missing` (nhánh 12.1) | Thiếu ô Shop ⇒ hỏi lại mã shop, dù SO luôn bắt đầu bằng 5 số mã shop | Đúng chữ R-3, nhưng hỏi thừa | Gợi ý (cần B duyệt): `shop = shop or code[:5]` khi có đúng 1 mã | — |
| F-17 | P3 | W3 `ib_fields_handoff` + `s06g_handoff` | Lượt MANUAL + ticket Open + chưa Monitor + ICT5 ⇒ 2 thẻ W1-02 cùng ticket (`issue_key` và `issue_key:conclusion`), có thể chạy song song | R-15 cho phép (tiền lệ INC-15.1). Chỉ ghi để E2E T-11 kiểm thứ tự ghi | Không sửa. Kiểm ở T-11 | E2E |
| F-18 | P3 | W3 `inputs.issue_type` `required: true` + `x-agentos-derive.from_tool jira-requester-read` | Lượt chạy tay R-12 (ticket không đọc được) không suy ra được `issue_type`, người chạy phải tự gõ. Trường này chỉ dùng cho thẻ W1-02, mà ICT5 không xảy ra khi ticket không đọc được | Tiền lệ INC-03.1, nhưng cản R-12 lúc chạy tay | `required: false` (thẻ W1-02 vẫn có, vì ICT5 cần ticket đọc được và derive thành công) | Thử form chat với ticket 404 |

## Finding — agentos-mcps, aegis A / B (sub-agent reviewer, tôi đã đối chiếu tóm tắt)

| # | Mức | Repo / file:line | Vấn đề | Vì sao | Cách sửa | Cách kiểm |
|---|---|---|---|---|---|---|
| F-21 | **P1** | aegis A `kong-routes/apis/ict-pis-app-service/api.yaml:5-6`, `openapi.yaml:1-3` | Chưa có `catalyst:`. `openapi.yaml` tự viết từ source, mới ghi «TODO before merge» | AD-3 bắt buộc ref Catalyst. Các route cùng loại (`ict-new-payment-gw`, `ict-be-rsa-v2-service`) đều có. Lint không bắt | Lấy spec Catalyst, thêm `catalyst: api:ict/<entity>`, so operation và DTO | `grep catalyst:` có kết quả; chạy `ict_pis_read_test`, `build.py lint` |
| F-22 | P2 | aegis A `api.yaml:32-34`, `tools.yaml:7-9` | Không đặt `upstreamErrors` ⇒ **mọi** thân lỗi 4xx / 5xx đi nguyên tới model (lỗi ABP có thể kèm `details` / `validationErrors`). Chưa đo thân lỗi thật | R-6. AD-21 cố ý bỏ `status-only`. Liên quan F-4 | Gọi thử CI một mã không có và một ca 5xx, ghi lại thân lỗi. Nếu có hơn code / message thì cần tính năng aegis kiểu `upstreamErrors: code-message` | Ghi nhận khi gọi CI lần đầu, đưa vào MR |
| F-23 | P2 | agentos-mcps `servers/ict-log-center/src/ict_log_center/pis_partner.py:219-224` (`classify`, LoggerMiddleware) | Path dòng `http` chỉ kiểm regex, **không che id**. `Path="/api/x/09xxxxxxxx"` trả nguyên văn | R-13 / AD-13 | Dùng `partner_path(...)` cho cả dòng `http` và `request_path` | Test: `/api/x/09xxxxxxxx/{TXN}` ⇒ `/api/x/{id}/{id}` |
| F-24 | P2 | agentos-mcps `pis_partner.py:82` `_ID_SEGMENT` | Không che đoạn chỉ có chữ hoặc chữ-số không có 4 chữ số liền, ví dụ `/v1/key/XKQ7-PM3Z-ABC9/x` hay dạng key `XXXXX-XXXXX-…` | AD-13 «không bao giờ … key, PIN, serial» | Che thêm: đoạn ≥ 10 ký tự gồm cả chữ và số, dạng nhóm `[A-Z0-9]{4,6}(-[A-Z0-9]{4,6}){2,}`, đoạn chứa phrase | Thêm case vào `test_partner_path_mask` |
| F-25 | P2 | aegis B `kong-routes/apis/ict-log-center/tools.yaml` (mô tả tool mới), `openapi.yaml` (mô tả path / method / status) | Mô tả còn theo bộ 4 kind, không nhắc `partner_http`. Cấu trúc (field, kiểu, enum 5 giá trị, required, giới hạn) khớp `openapi.json` agentos-mcps | AD-13 / AD-14 | Chép lại mô tả từ `openapi.json` của agentos-mcps | Script so field (lệnh 15 của sub-agent) không còn DIFF |
| F-26 | P2 | aegis A `api.yaml:21` | Upstream CI chưa gọi thử; chưa có PROD | AD-3 / AD-20; chặn T-11 | Probe CI sau deliver; MR go-live riêng với `x-a0.prod` | `check_gateway` / gọi tool CI |
| F-27 | P3 | aegis A `kong-routes/tests/ict_pis_read_test.py:70-72` | Assert `endswith(...) or "/…/transaction/" in url` gần như luôn đúng | Test không giữ cách escape path param | Bỏ `or`, so đúng chuỗi URL | Chạy lại test |
| F-28 | P3 | agentos-mcps `pis_partner.py:257-270` | Dòng `classify` ra None vẫn chiếm `size`; `total` lấy từ ES | Dễ hiểu nhầm | Ghi rõ nghĩa `total`, hoặc đếm lại | Test 1 dòng không phân loại được |
| F-29 | P3 | agentos-mcps `pis_partner.py:81,188-194` | IP literal, `svc.ns` 2 nhãn ⇒ `partner_http`; userinfo `user:pw@host` bị parse nhầm | AD-13 (chỉ ảnh hưởng `kind`, host không lộ) | Dùng `urlsplit().hostname`; thêm IP private, `*.svc` | `test_httpclient_internal_host_rule` |
| F-30 | P3 | agentos-mcps `schemas.py:22-30` | `fromisoformat` nhận dạng basic ISO (ES có thể từ chối ⇒ 5xx thay vì 400); `size: true` ⇒ 1 | Độ bền input (có từ template INC-09.1) | Regex extended ISO; `StrictInt` | Test 400 |
| F-31 | P3 | aegis B ↔ agentos-mcps | Không có test tự động so `openapi.yaml` (aegis) với `openapi.json` (mcps), vì vậy F-25 lọt | Bảo trì | Bước so trong CI, hoặc fixture schema dùng chung | — |
| F-32 | P3 | agentos-mcps | `ruff format --check`: 6 file có sẵn chưa format (`pis_partner.py` đã đúng) | Vệ sinh | Chỉ làm nếu repo bật format check | `ruff format --check` |

Sub-agent xác nhận OK: query ES cố định (`match_phrase`, không `query_string`); `_source` không lấy Body / Header / FullPath / QueryString; ts về UTC; validate phrase / from / to / size đúng; mutation lộ host, lộ body, đảo thứ tự, bỏ UTC, query_string đều làm test đỏ. aegis A: chỉ 1 GET; render `response.select` bằng gjson v1.18.0 thật ra đúng allowlist AD-4 phẳng (cards / sims / softwareKeys / customer* / phone / contract / deviceImei / payments / vouchers / providerName không lọt); `dataClass [pii]`, `auth lc-sso-user`, `tenants [fsh]`. aegis B: tool thuộc `ict-log-read`, keyScope có `logs-ci-ict-pis-integration.search-*`, request khớp field-by-field. Boundary AgentOS: `orderCode ← ${order_code}`, output thư viện khớp shape gjson; mock 403 `PISCoreAPI:00404` khớp với `regex_match` của W3.

## Scope (theo spec §Tasks)

| Deliverable | Trạng thái |
|---|---|
| T-2 route `ict-pis-read` | ❌ chưa merge được: thiếu `catalyst:` (F-21), upstream chưa kiểm (F-26) |
| T-3 tool log | ✅ code + test; ⚠️ mô tả aegis B (F-25), che path (F-23 / F-24) |
| T-4 thư viện + mock | ✅ chỉ thêm version; ⚠️ mock thiếu mode lỗi (F-3) |
| T-5 W1-04 1.11.0 | ✅ (golden W1-04 strict 1.0 theo handoff; cấu trúc đúng AD-18 / AD-26) |
| T-7 / T-9 W3 2.0.0 + golden | ✅ golden 36/36; ⚠️ F-1 (P1), F-2, F-3 |
| T-8 W1-01 | ✅; ⚠️ F-8 |
| T-11 E2E | ⬜ (ngoài pass này) |

## Lệnh đã chạy (AgentOS, tự chạy)

1. `sed -n 265,330p .kiro/steering/rules.md`; `cat docs/_handoff/ams-inc-12-1-aegis-stage-1-done.md`, `…-stage-1-w3.md`; chuyển spec HTML sang text (python, ra scratchpad) rồi đọc R-1..R-16, AD-1..AD-38, Verification.
2. `git status --short`; `git diff --cached --stat $(git merge-base origin/ci HEAD)`: 55 file, +8263 / −711.
3. `jq '.workflows[]|select(.id=="wf_ams_inc_12_1")'` của W3, rồi đọc từng bước (inputs, s00a…s06g).
4. So với template INC-03.1 (`ams-w2-order-payment-investigation.json`): bước nào đặt None, `data_classes`, `issue_type`, `s06f` / `s06j`.
5. Đọc `services/runtime/tools/mcp_soft_read.py` (`tool_error` = nhãn bounded) và `services/runtime/step_for_each.py:290-330` (items giữ vị trí None; `report.error = str(exc)`).
6. `~/.cache/ams-usecase-aegis/venv/bin/python scratchpad/score121.py services/tests/fixtures/workflow_golden/wf_ams_inc_12_1.jsonl scratchpad/g8_out --dump` ⇒ exit 0, 36 PASS, strict 1.0, evidence 1.0, writes 0, pii 0; **LONG DIGITS? c121_partner_result_digits_masked** (F-5).
7. Python đọc `g8_out/results.jsonl`: evidence_rows / reply_* của `c121_pis_not_found_403`, `c121_order_and_pis_not_found`, `c121_ticket_unreadable_typed_code`, `c121_ncc_failed_partner_http_500`, `c121_log_tool_error_still_ict5` (F-1, F-11, F-12, F-13).
8. Golden đối kháng `scratchpad/adv.jsonl` (chép case sẵn có rồi đổi): `adv_heic_only` ⇒ need_info, asks không có tệp HEIC (F-2); `adv_pis_timeout` / `adv_order_timeout` ⇒ `MockFixtureError … has no fixture mode '__timeout__' (have: ['default'])` (F-3).
9. Đếm `check_id` trong golden: ict5 14 · need_info 12 · not_matched 4 · need_code 4 · pis_not_found 1 · no_ticket_no_code 1 · **lookup_error 0**.
10. `git show origin/ci:<pack>` rồi so JSON: W1 (đổi wf_ams_w1_01 1.46.2 chỉ version, wf_ams_w1_04 1.11.0, 3 bảng); diff W1-04 (3 bước mới, `mcp_server_strategies.jira-files-write`, `s04` thêm phụ thuộc `s03b`); diff bảng routes / keywords / fields.
11. So 3 thư viện với origin/ci theo (skill_id, version): removed 0, changed 0, added đúng 1 mỗi file.
12. So W3 với origin/ci: `mcp_servers` (+ict-log-read / ict-order-read / ict-pis-read / jira-files, −pim / rsa-ecom), chỉ `wf_ams_inc_12_1` đổi, bảng ams_w3_conclusions 1.1.0 + 3 bảng mới.
13. `git diff --cached … -- services/tests/*.py | grep skip|xfail|assert|version`: không có skip / xfail mới; phát hiện `AUTHOR_STEP_KEYS` nới cho mọi workflow (F-7).
14. `plainrun.py` (skill `ams-usecase-aegis`): `test_s1_w3_golden` 19 passed (các dòng ✗ là case đột biến, cố ý đỏ); `test_s1_w3_pack` 1 passed, 2 cần conftest; `test_ict_pis_read_library_defs` 8 passed; `test_ict_log_library_defs` 26 passed; `test_mcp_mock_catalog` 340 passed; `test_s1_w1_pack` 37 passed / 4 failed (đúng 4 đỏ có sẵn trên ci theo handoff: W1-03 golden, bảng monitor, lint rai, cấu trúc generator; pass này không chạy lại trên ci).

Lệnh của sub-agent (agentos-mcps / aegis): `uv run pytest servers/ict-log-center -q` (234 passed), `ruff check` (sạch), script đối kháng offline với `partner_path` / `classify` / `PisPartnerCallsRequest`, mutation trên bản sao trong scratchpad, `tests/{ict_pis_read,data_class,upstream_errors,mcp_tool,log_center_multi_chain}_test.py` (OK), `build.py lint` (A: 32 API / 152 tool; B: 31 / 149), render gjson v1.18.0, so field openapi hai bên.

## Ghi chú quy trình

- Pass này không sửa file repo nào. File tạm nằm trong scratchpad của phiên (`g8_out/`, `adv.jsonl`, `adv_out/`, `g8_*.json`). Lưu ý: `wf.json` và `spec.txt` trong scratchpad dùng chung đã bị ghi đè bằng bản trích của reviewer. Cả hai là bản sinh lại được, không phải script tái tạo.
- G8 yêu cầu lặp tới 0 P0–P3: cần pass 2 sau khi sửa F-1, F-21 và các P2 (hoặc ghi ledger G10 cho P2 / P3 để lại).
