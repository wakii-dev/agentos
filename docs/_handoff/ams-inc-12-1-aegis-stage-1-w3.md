# ams-inc-12-1-aegis — Stage 1 / S1-W3 (T-4, T-6, T-7, T-9)

> Spec `docs/specs/ams-inc-12-1-aegis.html` (bản nháp 5) · Issue #2302 · nhánh `feat/2302-ams-inc-12-1-aegis`.
> Không commit / push. Pack W1 và golden `wf_ams_w1_0*` không đụng (của S1-W1).
> Script tái tạo (chạy từ gốc worktree, chạy lại được) nằm ở scratchpad của phiên:
> `t4_library.py`, `t4_mocks.py` (+ `cases121.py`), `t6_run.sh` (`t6_bindings.py` → `sim_rows --write` → vá khoá #2259),
> `t7_block.py`, `t7_overlay.py`, `t9_golden.py`, `rebuild.sh`, `score121.py`.

## File đổi / thêm

| File | Việc |
|---|---|
| `services/runtime/workforce_seed/packs/library-atlassian-aegis.json` | 1.13.0: + `mcp_jira_requester_read_jira_get_issue@1.1.0` (= 1.0.1 + `on_tool_error: degrade`) |
| `…/packs/library-ict-sales.json` | 1.8.0: + `mcp_ict_pis_read_get_transaction_status_by_order_code@1.0.0` (không degrade, AD-5) |
| `…/packs/library-log-center.json` | 1.1.0: + `mcp_ict_log_read_search_pis_partner_call_logs@1.0.0` (`on_tool_error: degrade`) |
| `tools/mcp_mock/fixtures/ict-pis-read.json` | MỚI: server aegis, 1 tool GET, allowlist AD-4, 403 `PISCoreAPI:00404` |
| `tools/mcp_mock/fixtures/ict-log-read.json` | + tool `searchPisPartnerCallLogs` (kind theo contract orchestrator; dạng CI + dạng PROD) — ADD-only |
| `tools/mcp_mock/fixtures/ict-order-read.json` | + override đơn INC-12 (snapshot 11201-…, OMS 30298-…) — ADD-only |
| `infra/eks/mcp-mocks.yaml` | + Deployment/Service `mcp-mock-ict-pis-read` (/mcp/ict-pis-read) |
| `docs/specs/_tools/dwf_catalog.py`, `dwf_catalog_logs.py`, `dwf_server_notes.py` | + `ict-pis-read`; + `searchPisPartnerCallLogs` trên `ict-log-read` (khuôn `extra_read` như !571) |
| `docs/specs/_tools/dwf-tool-bindings.json` | `INC-12.1#0..#6` thay `#1..#4` cũ (chèn text) |
| `…/packs/drafts/ams-w3-finance-reconciliation.json` | sinh bằng `sim_rows --write` + vá `item_key/single_card/business_keys` cho `s06g_handoff` (generator không sinh, như #2259); `mcp_servers` draft tính lại (bỏ ar/mail/pim/rsa-ecom không còn bước nào gọi) |
| `…/packs/authoring/ams-w3-finance-reconciliation.json` | overlay `wf_ams_inc_12_1` 2.0.0 + bảng + server wire |
| `…/packs/authoring/blocks/ams_ticket_fields.json` | MỚI: khối tiếp nhận rút gọn `ib_run → ib_get_issue → ib_fields_plan → ib_fields_handoff` |
| `…/packs/ams-w3-finance-reconciliation.json` | `finish_one --write` |
| `docs/integrations/mcp-requirements.{html,xlsx}` | sinh lại |
| `services/tests/fixtures/workflow_golden/wf_ams_inc_12_1.jsonl` / `_broken.jsonl` | viết lại (36 case / 1 case) |
| `services/tests/_w3_inc121_doubles.py` | MỚI: OCR + extractor double theo tên tệp ảnh |
| `services/tests/test_ict_pis_read_library_defs.py` | MỚI: 2 tool mới (allowlist, không body, 403, trial) |
| `services/tests/test_s1_w3_golden.py`, `test_s1_w3_pack.py`, `test_s1d_finish.py`, `test_s1e_conclusions.py`, `test_ict_log_library_defs.py`, `test_ict_sales_library_defs.py`, `test_atlassian_aegis_library_defs.py`, `test_mcp_mock_catalog.py`, `test_ict_sr021_library_defs.py`, `test_ict_sr021_einvoice_promotion_defs.py`, `test_ams_2084_sr232_pack.py` (pack_version library-ict-sales 1.8.0), `test_ams_log_trace_golden.py`, `test_ams_log_trace_completeness.py` (chỉ xét tool vai trò log-trace = allowed_targets, bỏ tool một-nguồn mới) | cập nhật theo pack / thư viện mới |

## Thư viện mới

`mcp_jira_requester_read_jira_get_issue@1.1.0` · `mcp_ict_pis_read_get_transaction_status_by_order_code@1.0.0` ·
`mcp_ict_log_read_search_pis_partner_call_logs@1.0.0`. Bản đã publish không sửa.

## wf_ams_inc_12_1 2.0.0 — step id theo thứ tự

`s00a_jira_get_issue` (đọc mềm 1.1.0) → khối `ib_run`, `ib_get_issue` (chỉ lượt MANUAL, đọc mềm), `ib_fields_plan`,
`ib_fields_handoff` (W1-02 fields_only khi MANUAL + ticket Open + chưa Monitor AMS) → `s00b_ticket_facts` (cổng: mã shop,
SO, nhánh, ảnh) → `s02a_jira_get_attachment` / `s02b_image_ocr` / `s02c_image_text` / `s02d_image_fields` / `s02e_image_rows`
(chuỗi INC-03.1, 7 trường) → `s03a_get_order_check_snapshot` (12.1, soft 1.1.0) / `s03b_get_order_by_order_code` (12.3,
for_each continue) / `s03c_order_facts` → `s04a_get_transaction_status_by_order_code` (for_each continue, đọc text 403) /
`s04b_pis_facts` / `s04c_search_pis_partner_call_logs` (for_each ≤ 5, size 20, cửa sổ `as_of` − 7 ngày) / `s04d_log_rows` /
`s04e_facts` (kiểm ảnh + state) → `s06a_detect` → `s06b_conclusion` → `s06c_result` → `s06d_evidence` (table_evidence_image
1.1.0, `pis-check-${run_id}.png`) → `s06e_ticket_text` → `s06f_reply_handoff` (W1-04) | `s06g_handoff` (W1-02).

State / check_id: `no_ticket_no_code` (degraded, 0 thẻ) · `need_code` (W1-04, 0 lời gọi nghiệp vụ, không tệp) ·
`lookup_error` (W1-04 cho Monitor) · `need_info` (W1-04 câu hỏi + 1 tệp) · `pis_not_found` (W1-04 kết quả + 1 tệp) ·
`ict5` (W1-02 PL ICT5 + 1 tệp) · `not_matched` (W1-04 kết quả + 1 tệp).

Input: `shop_code`, `order_code` (tùy chọn, thắng ticket), `as_of` (date, mặc định hôm nay), `customer_phone` /
`transaction_ref` giữ dạng "Không dùng nữa" (advanced, không bắt buộc), `voucher_code` handoff_only (W1-01 s07c truyền).

## Bảng

`ams_w3_order_status` 1.0.0 (7 mã) · `ams_w3_pis_status` 1.0.0 (13) · `ams_w3_pis_type` 1.0.0 (17) ·
`ams_w3_conclusions` 1.1.0 (extends: + cột `requester_action`; + 6 dòng FADS INC-12.1 / INC-12.3 × `ict5`=ICT5,
`pis_not_found`, `not_matched`). Bảng W1 đọc theo tên: `ams_use_case_fields`, `ams_monitors`, `ams_open_statuses`, `ams_pl_placeholders`.

## Golden (36 case, mỗi case seed ticket riêng, `$present: false` cho chữ ticket)

12.1: bảng có * (ICT5) · văn "ĐH" + mã thanh toán `<hex6>-…` + NCC không trả (ICT5 + ghi chú) · đơn 4 / NCC 3 log PROD
(W1-04 kết quả) · NCC 9 partner_http 500 · mã đơn 103 ngoài bảng · PIS 403 00404 · log tool lỗi (vẫn ICT5) · kênh RSAEcom
lệch + 2 giao dịch lệch trạng thái · SO chữ thường + bảng tách SO/Chứng từ · mã nhập thắng (ghi chú) · thiếu shop · thiếu
SO · 2 mã · chỉ ảnh pending · ảnh đối tác thiếu (i) / (ii) / (iii) · mã GD lệch · mã GD = transactionCode PIS (hợp lệ) ·
suffix lệch · suffix khớp 2 mã · suffix 6 & 8 số · ảnh nhúng trùng tên (đếm 1) · ảnh mờ + HEIC + > 3 MB · partner_result có
dãy 11 số ⇒ *** · ticket không đọc được + mã nhập (tra + log, W1-04) · không đọc được + không mã (degraded, 0 thẻ) · không
thấy đơn lẫn PIS · chạy tay ticket OPEN chưa Monitor (thẻ fields_only) · lượt từ W1-01 (không đọc lần 2, không thẻ gắn trường).
12.3: bảng không * trạng thái 1 · văn trạng thái 6 · trạng thái 4 (W1-04) · không ảnh pending · thiếu SO · kênh RSA lệch.

## Exit gate (đã chạy)

```
$ pack_lint W3                     OK (0 finding(s))
$ check_pack_versions --base origin/ci   base=8511834 exit=0
$ score golden (+ doubles)         decision_strict 1.0 · evidence 1.0 · writes 0 · pii 0 · exit 0
$ score _broken                    exit 1 (strict 0.0)
$ pack_lint W1                     4 finding = đúng 4 finding có sẵn trên ci (07_1/14_1/19_1 voucher_code, sr_05_1 shop_value)
W3 khác (01_1, 05_1, 16_1, 16_2) == origin/ci (so JSON): True ×4
compare_tests.sh (49 module W3 / thư viện / mock / log-trace / dwf): đỏ MỚI ban đầu 6 ⇒ 5 do mình đã sửa (pack_version ×3, 2 test log-trace quét mọi tool ict-log-read), test_s3_w6_pack = cùng 1 finding có sẵn trên ci (chỉ khác đường dẫn) ⇒ đỏ MỚI = 0; nhánh còn làm xanh 4 đỏ có sẵn của ci (2259 scan, 2219, 2293, s1_w3_pack)
grep dãy ≥ 9 chữ số trên dòng thêm + file mới: 0 · secret-scan file mới: CLEAN · ruff test/tool đổi: All checks passed
```

Đột biến (trong `test_s1_w3_golden.py`, xanh = bắt được): phá cổng (`so_pattern` 23 số) ⇒ golden exit 1; bỏ
`evidence_files` (`s06e` → `[]`) ⇒ golden exit 1; test cấu trúc: cả `s06f` và `s06g` truyền
`${s06e_ticket_text.rows_derived.0.evidence_files}`; mỗi lượt có tra đúng 1 thẻ.

`scripts/score_golden.py` của skill (không double OCR) ⇒ exit 1 (strict 0.19) — giống INC-03.1 (strict 0.25 cùng cách chạy):
chuỗi ảnh cần double OCR/extractor ⇒ gate dùng `score121.py` = score_golden + `services/tests/_w3_inc121_doubles.doubles`.

## Quyết định tự chọn (để chép vào spec §Design / AD)

1. **Khối `ams_ticket_fields`** thay cho bước tiếp nhận trong dòng: generator không chọn được `ams_ticket_fields_plan`
   (định nghĩa không khoá theo tool) và lint cấm đổi skill của bước `column_derive`; khối `ams_ticket_intake` có sẵn đọc
   ticket cứng bằng server `jira` + bắt ô `monitor` ⇒ trái R-12. Khối mới chép nguyên biểu thức ib_run / ib_fields_plan /
   ib_fields_handoff, đọc ticket mềm bằng PAT người chạy CHỈ ở lượt MANUAL (lượt MANUAL đọc ticket 2 lần; AUTO 1 lần).
   `use_case` của khối = `INC-12.1` (hai dòng ams_use_case_fields INC-12.1 / 12.3 giống nhau), `confirmed: false`.
2. Nhiều mã đơn trong ticket ⇒ `need_code` (W1-04 hỏi "đúng một mã"), không tra.
3. Trạng thái NCC dùng cho luật = "có giao dịch Đang xử lý (2)"; các giao dịch lệch trạng thái ⇒ ghi chú (R-6).
4. Không tìm thấy đơn trên RSA ICT LẪN PIS ⇒ `need_info` ("kiểm tra lại mã đơn"); chỉ PIS 00404 ⇒ `pis_not_found` (c).
5. Lỗi tra RSA / PIS (không phải 00404) hoặc tải ảnh / OCR lỗi ⇒ `lookup_error` → W1-04 (keep_status, câu cho Monitor),
   theo mẫu `stop_to_monitor` của INC-03.1.
6. Ticket không đọc được + có mã ⇒ ảnh coi như chưa kiểm ⇒ `need_info` (R-12); không mã ⇒ degraded.
7. ict-pis-read không khai `on_tool_error` (degrade chỉ giữ reason, mất chữ `PISCoreAPI:00404`) ⇒ gọi qua for_each
   `on_item_error: continue`, đọc `report[0].error`. ict-order-read 12.1 dùng snapshot 1.1.0 (soft), 12.3 dùng
   getOrderByOrderCode 1.1.0 qua for_each continue.
8. Log NCC (theo contract orchestrator): "gọi NCC lỗi" khi partner_http ≥ 400 hoặc có controller_request/partner_request mà
   không có partner_response_type; không hit ⇒ "không thấy log gọi NCC … trong 7 ngày"; tool lỗi ⇒ "chưa đọc được log";
   cửa sổ = `as_of` − 7 ngày tới hết `as_of` (+07:00). Không đổi PL.
9. Ảnh bằng chứng là bảng Mục / Giá trị (4.1 + 4.2 + từng dòng log NCC + kiểm ảnh + kết quả đối tác đã che), header:
   mã shop, 7 số cuối, kết luận, PL. Tệp `pis-check-${run_id}.png`.
10. `ams_w3_conclusions` mở rộng (extends) thêm `requester_action`; `in_masterdata` = true chỉ cho ICT5.
11. Golden: ticket ở "1. Confirm" (không phải trạng thái mở) để chỉ case R-15 có thẻ gắn trường.

## Phụ thuộc W1-04 / W1 cần kiểm ở stage 2

- `wf_ams_w1_04` 1.11.0 đã có `evidence_files` trên nhánh lúc chạy lint (lint W3 0 finding, không còn lỗi contract).
  Stage 2: kiểm golden W1-04 đính kèm đúng tệp từ thẻ `s06f_reply_handoff` (handoff_inputs: issue_key, result, cause,
  requester_action, greeting, keep_status true, evidence_files).
- Case R-15 dựa trên dòng `ams_use_case_fields` FADS INC-12.1 / INC-12.3 (S1-W1 đã thêm: monitor_only true, assignee
  monitor ⇒ thẻ fields_only chỉ gắn Monitor, assignee_from_monitor false). Nếu S1-W1 đổi dòng ⇒ chạy lại golden W3.
- `test_s1d_finish::test_a_finished_pack_keeps_the_draft_structure[ams-w1-ticket-coordination]` đỏ trên nhánh — do pack W1
  (S1-W1), không do W3 (case W3 xanh).
- `test_atlassian_aegis_library_defs` 2 đỏ (`pack_version == "1.8.0"`, `s04f_role_actor`) có sẵn trên ci (xem compare_tests).
- Workbook cần thêm dòng TT 0 của INC-12.1 (và TT 6 kết luận) — ngoài MR.
