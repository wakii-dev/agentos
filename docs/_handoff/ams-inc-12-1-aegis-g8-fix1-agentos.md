# ams-inc-12-1-aegis — G8 fix 1, phía AgentOS (#2302)

> 2026-11-19 · Sửa F-1..F-18 của `ams-inc-12-1-aegis-g8-pass1.md` (báo cáo không có F-19 / F-20;
> F-21..F-32 thuộc aegis / agentos-mcps, không làm ở đây). Không commit / push, không sửa spec.
> Mọi sửa pack W3 đi qua script chạy lại được của stage 1 (`~/.cache/ams-usecase-aegis/inc-12-1-scripts/`:
> `t7_overlay.py` → `finish_one` → `t9_golden.py`, qua `rebuild.sh`; mock qua `t4_mocks.py`, dữ liệu
> chung `cases121.py`; pack W1 qua `w1_inc12_patch.py`). Không sửa tay pack thành phẩm.

## Bảng F-x → cách sửa → bằng chứng

| # | Cách sửa (tầng) | Bằng chứng |
|---|---|---|
| F-1 (P1) | `s04d_log_rows`: thêm `log_checked` (có tra log hay không), `ok_notes` (câu xác nhận theo hit thật: có `partner_response_type` ⇒ «NCC đã trả kết quả cho giao dịch X (log có dòng phản hồi của NCC)»; chỉ `partner_http` < 400 ⇒ «NCC trả HTTP n cho giao dịch X»; chỉ dòng `http` ⇒ «log giao dịch X không có lỗi gọi NCC (chỉ có dòng HTTP của PIS integration)»), `log_summary` = ghi chú lỗi của giao dịch nếu có, không thì câu xác nhận; không tra (chưa có `transactionCode`: PIS 00404, 0 giao dịch, lỗi PIS) ⇒ «chưa kiểm log NCC (không có mã giao dịch PIS)». Lỗi tool vẫn «chưa đọc được log…», 0 hit vẫn «không thấy log gọi NCC … trong 7 ngày». `s04e` dòng «Ghi chú log NCC» = `log_summary` (bỏ câu cố định «NCC đã nhận và trả kết quả») | Golden ghim `outputs.s04e_facts.rows_derived.0.log_summary` ở từng nhánh: `c121_pis_not_found_403`, `c121_order_and_pis_not_found`, `c121_pis_zero_transactions` (mới), `c121_pis_lookup_error` (mới) = chưa kiểm; `c121_order_status_outside_table` = 0 hit; `c121_log_tool_error_still_ict5` = lỗi tool; `c121_ict5_table_star` = có phản hồi; `c121_order_done_ncc_done_prod_log` = HTTP 200. Test `test_inc121_the_log_note_on_the_evidence_says_what_was_read` (dòng ảnh bằng chứng = `log_summary`; «NCC đã trả kết quả» ⇔ có hit `partner_response_type`; không lượt nào còn chữ «NCC đã nhận và trả kết quả») |
| F-2 | `s04e.image_asks_all` cộng thêm lý do `image_not_read` của cổng (bỏ trùng như cũ) — ticket chỉ có ảnh HEIC / WEBP / > 3 MB (s02e bị skip) vẫn bảo gửi lại đúng tệp | Golden `c121_heic_only_asks_resend` (mới): asks có «gửi lại ảnh pending.heic …», «… doi-tac.webp …» |
| F-3 | Mock (ADD-only, theo cơ chế mode có sẵn như `ict-log-read.__timeout__`): `ict-pis-read.getTransactionStatusByOrderCode`, `ict-order-read.getOrderCheckSnapshot`, `ict-order-read.getOrderByOrderCode` thêm mode `__timeout__` (`$tool_error` HTTP 504); tải ảnh lỗi dùng `jira-files.__server_error__` có sẵn | Golden `lookup_error` (trước 0/36, nay 4): `c121_pis_lookup_error`, `c121_order_lookup_error`, `c123_online_order_lookup_error`, `c121_image_download_error` — mỗi case 1 thẻ W1-04 (`keep_status`, có ảnh bằng chứng), 0 W1-02. `test_the_pis_mock_answers_the_golden_orders_and_the_00404_refusal` kiểm 3 mode |
| F-4 | `s03c` / `s04b`: lỗi tra thành **nhãn cố định** — mã upstream đã biết (`mã PISCoreAPI:nnnnn`), không thì `HTTP <status>`, không thì lý do bounded (`report[].reason` / `tool_error` ⇒ câu tiếng Việt). Câu: «tra đơn trên RSA ICT lỗi (…)», «tra đơn trên RSA Ecom / OMS lỗi (…)», «tra giao dịch PIS lỗi (…)». Chuỗi lỗi thô chỉ đọc inline trong biểu thức, không thành cột (cột `snap_error` input đặt None; bỏ derivation `oms_error` / `error_raw`) | Golden ghim `reply_cause` chính xác ở 4 case lookup_error (vd «tra giao dịch PIS lỗi (HTTP 504)»); `NO_TEXT` mọi case: `s03c.error_raw/oms_error/snap_error/oms_reason`, `s04b.error_raw/pis_reason` `$present: false` |
| F-5 | `s02c`: chữ OCR không còn cột riêng (tính inline); `read_items.text` (thứ extractor đọc) che **dãy ≥ 9 chữ số đứng riêng** (không dính chữ / `-` / `_`, trừ mã ticket ghi) thành `***` trước `s02d`; input `ocr`, `fetch`, `ocr_report` = None. `s02e`: bỏ `fields_raw` (inline), input `ex`, `read`, `ocr_unread` = None. Double extractor được grounded như thật (giá trị mà văn bản đã bị che thì trả bản che) | `c121_partner_result_digits_masked` ghim `s02c…read_items.1.text` có `***`; `NO_TEXT` mọi case ghim 8 cột trên `$present: false`. `score121.py` (đã thêm tên bước): `LONG DIGITS? … in ['s02b_image_ocr']` — chỉ còn bước OCR nền tảng. Test `test_inc121_no_run_of_nine_digits_outside_the_ocr_step` |
| F-6 | `so_pattern` = 5 số shop + 17–27 ký tự (SO 22–32 ký tự). Mã đơn mock đổi sang `<shop>-MOCK-ORDER-<7 số>` (24 ký tự, như SO thật, vẫn không có dãy ≥ 9 số) trong `cases121.py`, doubles, mock, golden, test | Test `test_inc121_an_id_account_or_phone_number_is_not_an_order_code`: mô tả ticket thêm CCCD 12 số + STK 14 số + SĐT 10 số (dựng lúc chạy) ⇒ case vẫn strict (1 mã, ICT5), mọi bước dẫn xuất không có dãy ≥ 9 số; pattern cũ `{7,35}` ⇒ đỏ |
| F-7 | `test_s1_w3_pack.py`: `AUTHOR_STEP_KEYS` về bộ cũ; bộ mở rộng `for_each` / `title` / `skill_ref` chỉ ở `AUTHOR_STEP_KEYS_BY_WF["wf_ams_inc_12_1"]` | Test mới `test_only_inc_12_1_may_author_for_each_titles_and_skill_versions`: đổi `skill_ref.version` một bước ở mỗi workflow W3 khác ⇒ phép so lệch (bắt được) |
| F-8 | Bảng `ams_use_case_keywords` (W1, vẫn 1.12.0 chưa publish): dòng INC-12.3 = từ khoá INC-12.1 ∧ **dấu hiệu 30298** (mã shop 30298 sau «shop» / «mã shop» / «cửa hàng», tiền tố tiêu đề `[30298]`, hoặc SO 22–32 ký tự bắt đầu 30298), **trọng số 1** như INC-12.1; dòng INC-12.1 thêm điều kiện KHÔNG có dấu hiệu ⇒ ticket có dấu hiệu chuyển nguyên điểm INC-12.1 sang INC-12.3, so điểm với mọi use case khác như trước #2302 | Golden W1-01 thêm `route_other_use_case_with_30298_number_keeps_its_route` (INC-03.1 có «Đang xử lý» + `PC-30298-0001` — bản stage 1 ra hoà INC-03.1 / INC-12.3) và `route_inc12_1_number_with_30298_is_not_the_online_shop`; `test_inc12_3_routes_by_30298_to_the_inc_12_1_workflow` ghim hình dạng dòng + câu khác use case ra đúng route như khi INC-12.x chỉ có dòng gốc. Quét 616 ticket trong mọi golden: route đổi so với `origin/ci` chỉ INC-12.1 → INC-12.3 (cùng workflow) |
| F-9 | `s04d.checks.http_bad` gồm `partner_http` **và** `http` status ≥ 400 (đúng chữ AD-14); ghi chú «gọi NCC lỗi ở giao dịch X (NCC trả HTTP …; PIS integration trả HTTP …)» | Golden `c121_pis_integration_http_500` (mới, log PROD `partner_http` 200 + `http` 500): `log_failed` 1, log_note «… (PIS integration trả HTTP 500)» |
| F-10 | `s04e.part_problems`: mã GD trên ảnh đối tác che dãy ≥ 9 chữ số trước khi vào câu | Golden `c121_partner_txn_is_a_serial_masked` (mới, ảnh đối tác có «mã GD» là dãy 11 số dựng lúc chạy): asks = «… doi-tac-ma-la-serial.png (***) không trùng …» (che ở OCR trước extractor; câu còn che lần hai cho dãy dính chữ) |
| F-11 | `s04d.log_lines`: ghép `method` + `path` bỏ phần rỗng | `c121_ncc_failed_partner_http_500` ghim `log_lines.0` = «… · partner_http · POST · HTTP 500» |
| F-12 | Ảnh bằng chứng «Kênh bán (PIS)» = «không có giao dịch PIS» khi PIS 00404; «Trạng thái NCC» / `mismatch_text` cũng vậy khi PIS có đơn mà 0 giao dịch | `c121_pis_not_found_403` ghim `evidence_rows.3`; `c121_pis_zero_transactions` ghim `mismatch_text` |
| F-13 | `s00b.ticket_error_text`: nhãn `tool_error` ⇒ câu tiếng Việt (http ⇒ «Jira trả lỗi khi đọc ticket», timeout, auth / not_permitted, sso_*, policy / ssrf, schema); dùng trong asks, notes, lý do degraded của `s06f` | `c121_ticket_unreadable_typed_code` ghim `asks` = «chưa đọc được ticket (Jira trả lỗi khi đọc ticket) …» |
| F-14 | Mô tả > 10 000 ký tự: `missing` ghi «mã đơn hàng (mô tả ticket dài hơn 10.000 ký tự nên quy trình chưa đọc mã từ mô tả — ghi mã đơn ngắn gọn ở đầu mô tả)»; `typed_note` tắt khi `text_too_long` | Golden `c121_text_too_long_no_code` (need_code, câu đúng) và `c121_text_too_long_typed_code` (ICT5, `typed_note` rỗng) |
| F-15 | `s06e`: `reporter`, `reporter_name` = None sau `who` | `NO_TEXT` mọi case ghim `$present: false` |
| F-16 | **Không đổi** (phương án an toàn): R-3 viết rõ nhánh 12.1 thiếu mã shop ⇒ hỏi lại; tự lấy `code[:5]` là đổi luật, cần B duyệt | Ghi vào «Quyết định cho spec» |
| F-17 | Không đổi hành vi (đúng R-14 / R-15): lượt MANUAL có tối đa 1 thẻ kết luận (s06f xor s06g) + thẻ `fields_only` của khối tiếp nhận (item `issue_key`, `confirmed: false`, `ticket_note: ""`, không phải kết luận) | Golden `c121_manual_open_without_monitor_field_card` (ib_fields_handoff succeeded + s06g succeeded + s06f skipped) + test `test_inc121_every_looked_up_run_hands_off_exactly_once` + test mới `test_inc121_a_manual_run_sends_at_most_one_conclusion_card` (ghim 3 bước handoff, item key khác nhau, thẻ khối là fields_only) |
| F-18 | Overlay input `issue_type` `required: false` (giữ `x-agentos-derive` từ `jira_get_issue`) | Test `test_inc121_issue_type_is_derived_not_required` |

Tổng golden W3: 36 → 46 case (thêm 10: zero transactions, PIS integration 500, chỉ HEIC/WEBP, 4 lookup_error,
2 mô tả quá dài, mã GD là serial); `check_id` lookup_error 0 → 4.

## File đổi (so với bản đã stage của stage 1)

- Pack / overlay (sinh lại): `services/runtime/workforce_seed/packs/ams-w3-finance-reconciliation.json`,
  `…/authoring/ams-w3-finance-reconciliation.json`, `…/ams-w1-ticket-coordination.json` (bảng keywords).
- Mock: `tools/mcp_mock/fixtures/ict-pis-read.json`, `ict-order-read.json`, `ict-log-read.json`.
- Golden: `wf_ams_inc_12_1.jsonl`, `wf_ams_inc_12_1_broken.jsonl`, `wf_ams_w1_01.jsonl`.
- Test: `services/tests/_w3_inc121_doubles.py`, `test_s1_w3_golden.py`, `test_s1_w3_pack.py`,
  `test_s1_w1_pack.py`, `test_ict_pis_read_library_defs.py`.
- Script ngoài repo: `t7_overlay.py`, `t9_golden.py`, `t4_mocks.py`, `cases121.py`, `score121.py`
  (in tên bước có dãy số dài), `w1_inc12_patch.py`.

## Quyết định cho spec (orchestrator đưa vào Autonomous Decisions / Changelog)

1. **AD-14 / AD-35 (F-1, F-9)**: «gọi NCC lỗi» = dòng `partner_http` hoặc `http` status ≥ 400, hoặc
   `partner_request` không kèm `partner_response_type`. Ảnh bằng chứng luôn có dòng «Ghi chú log NCC» nói
   đúng trạng thái: chưa kiểm (không có `transactionCode`) / không thấy log 7 ngày / chưa đọc được log /
   lỗi gọi NCC / xác nhận theo hit thật. Cột kết quả `log_note` vẫn chỉ ghi lỗi (rỗng khi không lỗi).
2. **R-1 / AD-10 (F-6)**: regex SO = 5 số shop + 17–27 ký tự `[A-Za-z0-9_-]` (22–32 ký tự; spec ghi
   24–32, lấy 22 để có biên an toàn). Mã mock đổi `<shop>-MOCK-ORDER-<7 số>` (24 ký tự). Pattern ô nhập
   `order_code` giữ nguyên (9–64) — mã nhập tay vẫn thắng.
3. **R-11 / R-6 (F-5)**: trước extractor, chữ OCR che dãy ≥ 9 chữ số **đứng riêng** (không dính chữ, `-`,
   `_`; giữ mã ticket ghi). Lý do không che mọi dãy ≥ 9 số: mã giao dịch PIS / SO thật có thể chứa dãy dài
   dính chữ, che sẽ làm hỏng điều kiện (ii) ảnh đối tác. Rủi ro còn lại: serial dính chữ (vd `SN…`) vẫn tới
   extractor — kết quả đối tác vẫn bị che toàn phần ở s02e như cũ. Chữ OCR thô chỉ còn ở output bước
   `s02b_image_ocr` (bước nền tảng, `document_text_extract`) — giới hạn nền tảng, đề nghị ghi issue
   `kind::tech-debt` (cơ chế ẩn output của bước MCP / OCR).
4. **R-6 / security (F-4)**: lỗi tra lên W1-04 chỉ là nhãn cố định (mã upstream đã biết / HTTP status /
   lý do bounded); chuỗi lỗi tool không thành cột nào. Thân lỗi đầy đủ vẫn ở `report` của bước tool
   (nền tảng) cho AMS xem trong lượt chạy.
5. **AD-23 (F-8)**: thay «trọng số 2, `(?<![0-9])30298` bất kỳ đâu» bằng dấu hiệu shop / SO + trọng số
   bằng INC-12.1 + dòng INC-12.1 có điều kiện phủ định. Lý do: trọng số 2 làm «Đang xử lý» / «thu hộ» +
   một số chứa 30298 cướp / hoà route use case khác; cách mới không đổi so điểm với use case nào khác.
   Ticket chỉ ghi SO ngắn (< 22 ký tự) mà không ghi shop ⇒ ở lại INC-12.1 — vô hại, workflow tự rẽ nhánh.
6. **F-13**: bảng nhãn lý do đọc ticket → câu tiếng Việt (trong overlay, `TICKET_REASONS`).
7. **F-14**: mô tả > 10 000 ký tự ⇒ need_code với câu riêng (không đọc mã từ mô tả), mã nhập vẫn chạy.
8. **F-16 (để B quyết)**: chưa tự lấy mã shop từ 5 số đầu SO — R-3 hiện yêu cầu hỏi lại mã shop ở nhánh
   12.1. Nếu B đồng ý thì sửa R-3 rồi thêm `shop = shop or code[:5]` khi có đúng 1 mã.
9. **F-17**: ghi rõ ở R-14 / R-15: «một lượt tối đa 1 thẻ kết luận (W1-02 ICT5 hoặc W1-04); thẻ W1-02
   `fields_only` của khối tiếp nhận (lượt MANUAL, ticket Open, chưa Monitor AMS) không phải kết luận».
10. **F-18**: input `issue_type` không bắt buộc (vẫn tự suy từ ticket).
11. **F-3 / AD-10**: mock `ict-pis-read` / `ict-order-read` có mode `__timeout__` (HTTP 504) cho nhánh
    `lookup_error`; §Verification thêm 4 case lookup_error + 6 case mới khác (46 case).

## Output gate (chạy lại toàn bộ sau sửa cuối)

Chạy trên worktree `wt-inc-12-1`, `PY=~/.cache/ams-usecase-aegis/venv/bin/python`, sau `rebuild.sh` cuối.

```
$ PY scripts/pack_lint.py …/ams-w3-finance-reconciliation.json
OK   services/runtime/workforce_seed/packs/ams-w3-finance-reconciliation.json (0 finding(s))
$ PY scripts/pack_lint.py …/ams-w1-ticket-coordination.json      # đúng 4 finding có sẵn trên ci
FAIL … (4 finding(s))  voucher_code → wf_ams_inc_07_1 / 14_1 / 19_1; wf_ams_sr_05_1 thiếu shop_value
$ PY scripts/check_pack_versions.py --base <merge-base 1317fce>
rc=0
$ PY scripts/check_pack_versions.py --base origin/ci              # origin/ci = ed5017e, ĐÃ ĐI TRƯỚC
rc=1: ams-w1 table ams_use_case_routes v1.11.0 / ams_use_case_keywords v1.12.0 / ams_use_case_fields v1.21.0
      (xem «Việc còn lại» — va version với MR khác đã merge, không do fix này)
$ PY score121.py wf_ams_inc_12_1.jsonl out
scorer exit 0 | passed True
metrics {"case_errors": 0, "cases_not_run": 0, "decision_lenient": 1.0, "decision_strict": 1.0,
         "evidence_rate": 1.0, "http_5xx": 0, "pii_hits": 0, "unapproved_writes": 0}   (46 case)
LONG DIGITS? c121_partner_txn_is_a_serial_masked ['12…'] in ['s02b_image_ocr']
LONG DIGITS? c121_partner_result_digits_masked ['12…'] in ['s02b_image_ocr']      # chỉ còn bước OCR nền tảng
$ PY score121.py wf_ams_inc_12_1_broken.jsonl out
exit=1
$ test_s1_w1_pack.test_golden_passes_offline (W1-01, W1-04)
PASS golden wf_ams_w1_01   (44 dòng, +2 case F-8)
PASS golden wf_ams_w1_04
$ bash compare_tests.sh test_ict_pis_read_library_defs test_s1_w1_pack test_s1_w3_pack test_s1_w3_golden
    test_s1e_conclusions test_s1d_finish test_s1c_data_flow test_mcp_mock_catalog test_ict_log_library_defs
    test_ict_sales_library_defs test_2259_w1_pack test_ams_2077_sr223_routing test_ams_2085_sr233_routing
    test_ams_2084_sr232_routing test_ams_2090_sr222_routing test_ams_2275_intake_block
    test_ams_w1_inc031_monitor_first test_ams_log_trace_golden test_ams_2132_sr221_pack test_ams_2126_sr231_pack
== đỏ MỚI trên nhánh (không có trên ci):
== đỏ có sẵn trên ci, nhánh đã hết:
test_s1_w3_pack: FAIL services.tests.test_s1_w3_pack test_the_pack_only_fills_the_generated_draft
$ uvx ruff@0.8.6 check <5 file py đổi>
All checks passed!
$ git add -A && git diff --cached $(git merge-base origin/ci HEAD) | grep '^+' | grep -cE '(^|[^0-9])[0-9]{9,}([^0-9]|$)'
0
$ bash scripts/secret-scan.sh
BLOCK=0  WARN=0  INFO=0
CLEAN
```

Ghi chú gate:
- Lần quét đầu secret-scan BLOCK 1 + grep 2 dòng: nằm trong `docs/_handoff/ams-inc-12-1-aegis-g8-pass1.md`
  (báo cáo review, chưa track: một path ví dụ dạng SĐT và dãy 11 số của case golden). Đã thay bằng
  `09xxxxxxxx` / `<dãy 11 chữ số>` (chỉ đổi chữ ví dụ, nội dung finding giữ nguyên). Không có trong file code.
- `git add -A` đã stage cả các handoff chưa track của agent khác (`…-g8-fix1-aegis.md`, `…-g8-fix1-mcps.md`,
  `…-g8-pass1.md`) theo đúng lệnh gate.
- Test PG (`test_installs_tested_…` cần `pg_store`) chưa chạy (chỉ chạy được trên EKS).

## Việc còn lại cho orchestrator

1. **origin/ci đã đi trước (ed5017e)**: MR SR-24.01 (#2205) / #2317 đã merge W1 với `ams_use_case_routes`
   1.11.0, `ams_use_case_keywords` 1.12.0, `ams_use_case_fields` 1.21.0, W1-01 1.47.0, W1-02 1.29.1 —
   trùng số version nhánh này dùng ⇒ `check_pack_versions --base origin/ci` rc 1. Cần merge `origin/ci`
   (skill §7, `jmerge.py`) rồi nâng version các bảng W1 + W1-01 (vd 1.12.0 / 1.13.0 / 1.22.0, W1-01 1.47.1)
   trong `w1_inc12_patch.py` (BASE, assert version) rồi chạy lại toàn gate. Không làm ở fix này (đổi base
   nhánh, ngoài phạm vi).
2. Sửa spec theo «Quyết định cho spec»; F-16 chờ B.
3. Issue `kind::tech-debt`: chữ OCR thô còn ở output bước `s02b_image_ocr` (nền tảng).

