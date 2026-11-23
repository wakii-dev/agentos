# ams-inc-12-1-aegis — G8 fix 2, phía AgentOS (#2302)

> 2026-11-20 · Sửa F-40..F-45 của `ams-inc-12-1-aegis-g8-pass2-agentos.md` + hiện thực F-16 (B duyệt
> 2026-11-20, R-3 mới). F-46 không đổi. Không commit / push, không sửa spec HTML, không đụng agentos-mcps /
> aegis. Mọi sửa pack W3 đi qua script ngoài repo `~/.cache/ams-usecase-aegis/inc-12-1-scripts/`
> (`t7_block.py`, `t7_overlay.py` → `finish_one` → `t9_golden.py`, qua `rebuild.sh`). Không sửa tay pack
> thành phẩm. Mock (`t4_mocks.py`) và W1 (`w1_inc12_patch.py`) không đổi ở fix này.

## Bảng F-x → cách sửa → bằng chứng

Đột biến chạy trên bản sao pack W3 trong bộ nhớ (`mut.py` trong scratchpad, không ghi file repo), chấm bằng
golden chính. «đỏ n» = số case strict hỏng, scorer exit 1.

| # | Cách sửa (tầng / script) | Bằng chứng |
|---|---|---|
| F-16 (R-3 mới) | `t7_overlay.py` s00b: tách `ticket_shop` (đọc từ ticket như cũ), thêm `shop_source` = `typed` (ô nhập) > `ticket` (ticket ghi) > `order_code` (chỉ khi có **đúng 1** SO, bắt đầu 5 chữ số, khác 30298) > `''`; `shop` lấy theo nguồn. Có shop từ SO ⇒ `missing` không còn «mã shop» ⇒ tra bình thường. 0 SO hoặc ≥ 2 SO ⇒ hỏi lại như cũ. Ảnh bằng chứng dòng «Mã shop» ghi `11201 (5 số đầu mã đơn)` khi shop lấy từ SO. Overlay không có luật lệch shop, nên shop ticket ghi thắng, tra theo SO, không cảnh báo | Golden: `c121_missing_shop` đổi thành `c121_no_shop_one_so_shop_from_code` (ICT5, shop 11201, `shop_source` `order_code`, dòng ảnh «Mã shop»); mới `c121_missing_shop_and_order_code` (need_code, `missing` = [mã shop, mã đơn hàng]), `c121_no_shop_two_so_asks_again` (need_code, [mã shop, đúng một mã …]), `c121_ticket_shop_differs_from_so_prefix` (ticket ghi 11202, SO 11201… ⇒ shop 11202, `shop_source` `ticket`, ICT5). Đột biến bỏ nhánh `order_code` ⇒ đỏ 2 (`…_shop_from_code`, `c121_ticket_unreadable_typed_code_no_shop`); đột biến cho SO thắng ticket ⇒ đỏ 3 (`c121_ticket_shop_differs_from_so_prefix`, `c121_missing_order_code`, `c123_missing_order_code`) |
| F-40 (P2) | Giữ `issue_type` `required: false`. `s06g_handoff.handoff_inputs.issue_type` = `${s00a_jira_get_issue.issuetype \|\| issue_type}` (`t7_overlay.py`), khối `ams_ticket_fields` `ib_fields_handoff` = `${ib_get_issue.issuetype \|\| issue_type}` (`t7_block.py`). Đây là dạng đã có ở `wf_ams_inc_13_1` (`fragments/wf_ams_inc_13_1.json:803`): loại ticket của lượt đọc thắng, giá trị nhập / chuyển giao làm dự phòng. Ref có `\|\|` thì `workflow_resolve._resolve` không fail-loud. Hai bước này chỉ chạy khi ticket đọc được (ICT5 cần `ticket_read == 1`; thẻ fields_only cần ticket Open), nên loại ticket luôn có. Ticket không đọc được + không truyền `issue_type` ⇒ hai bước bị guard bỏ qua, lượt đi W1-04 / degraded như cũ, không crash | Golden mới (không truyền `issue_type`): `c121_ict5_without_issue_type` (s06g succeeded), `c121_manual_field_card_without_issue_type` (ib_fields_handoff + s06g succeeded), `c121_ticket_unreadable_typed_code_no_shop` (ticket lỗi, need_info, W1-04). Test `test_inc121_issue_type_is_derived_not_required` mở rộng: ghim 2 ref, `_resolve(fail_loud=True)` ra loại ticket / giá trị nhập / `None` (không raise). Đột biến s06g về `${issue_type}` ⇒ đỏ 2; khối về `${issue_type}` ⇒ đỏ 1 |
| F-41 (P2) | s03c thêm cột `error_label` (chỉ nhãn cố định), `error_text` dùng lại cột này. s04e: «Trạng thái đơn» = `tra lỗi (<nhãn>)` khi `order_failed == 1` (không còn «không tìm thấy đơn»); «Kiểm ảnh requester» = `chưa kiểm được (tải / đọc ảnh lỗi ở n ảnh — lỗi hệ thống, không phải lỗi ảnh của requester)` khi `fetch_failed_count > 0` và ảnh chưa đạt | Golden ghim `evidence_rows` của 4 case lookup_error: `c121_order_lookup_error` (.4 «tra lỗi (lỗi HTTP)», .15 ảnh đạt), `c123_online_order_lookup_error` (.4 «tra lỗi (HTTP 504)»), `c121_image_download_error` (.4 «Hoàn tất cọc (6)», .15 «chưa kiểm được …»), `c121_pis_lookup_error` (.3 / .6 «chưa đọc được», .4, .7, .8). Đột biến dòng đơn cũ ⇒ đỏ 2; `image_check` cũ ⇒ đỏ 1 |
| F-42 (P2) | s02e: mọi giá trị trích ra khỏi bước đều che `***` cho từng dãy ≥ 9 chữ số, kể cả dính chữ (helper `masked()`): `txn`, `handler`, `result`. Mã trên ảnh pending so khớp **trước che, inline** ngay trong s02e, chỉ giữ kết luận (`has_code`, `code_ok`, `suffix_len_raw`). Bỏ các cột `code_norm`, `txn_norm`, `suffix_raw`. Điều kiện (ii) cần mã giao dịch PIS, mà PIS đọc **sau** s02e (DAG do generator sinh là tuyến tính: s02e → s03 → s04b), nên s04e so mã GD pending trên ảnh đối tác inline từ output extractor (`${s02d_image_fields.items}`, đọc qua input `ex`/`read`, đặt `None` cuối bước), không lưu thành cột. s04e bỏ `keys_all` khỏi s02e, giữ ở s04e | Double mới `doi-tac-ma-dinh-chu.png` (mã GD `SN` + 11 chữ số, dựng lúc chạy) + golden `c121_partner_txn_lettered_serial_masked`: ghim `s02e…images.1.txn` = `SN***`, `s04e…part_check.0.txn` = `SN***`, asks «… (SN***) không trùng …». `NO_TEXT` mọi case: `images.{0,1}.{txn_norm,code_norm,suffix_raw}`, `s04e.{read,ex}` `$present: false`. score121 `LONG DIGITS?` của case này chỉ ở `s02b_image_ocr`, `s02c_image_text`, `s02d_image_fields`. Test `test_inc121_no_run_of_nine_digits_outside_the_ocr_step` ghim đúng tập này (regex không cần biên chữ). Đột biến bỏ che `txn` ở s02e ⇒ đỏ 1. Các case (ii) cũ vẫn xanh: `c121_partner_txn_is_the_pis_code` (khớp mã PIS), `c121_partner_txn_mismatch`, `c121_partner_image_missing_ii` |
| F-44 (P2) | Tách nguyên văn khối `# ── #2302 …` (hằng `INC12_*_TITLES`, `OTHER_WITH_30298` + 3 test) từ `services/tests/test_s1_w1_pack.py` sang `services/tests/test_s1_w1_inc12.py` (import helper `PACK_PATH`, `_pack`, `_step`, `_table`, `_w1_01_route` từ file cũ, như `test_s1_w1_02_pic_evidence.py` đã làm). Nội dung test không đổi. Không thêm baseline | `test_s1_w1_pack.py` 875 → 762 dòng, file mới 123 dòng. `plainrun` file mới: passed 3 failed 0. `test_s1_w1_pack` trước và sau khi tách: cùng 4 FAIL có sẵn (trên ci cũng đỏ, xem `compare_tests`). `lint-guardrails.sh --staged` ⇒ ALL CLEAN |
| F-43 (P3) | Sau F-16, ticket không đọc được + SO nhập + không shop ⇒ shop = 5 số đầu SO ⇒ tra rồi hỏi ảnh (need_info). Lượt `no_ticket_no_code` còn lại (ticket lỗi + không có SO nhập) nói đúng cái thiếu: lý do kết luận chung «Chưa đọc được ticket và thông tin nhập khi chạy chưa đủ để tra …», lý do degraded thêm «Còn thiếu: <missing_text>» (từ cổng), `detail` = «Thông tin nhập khi chạy còn thiếu <missing_text>.» + ghi chú ticket | `c121_ticket_unreadable_typed_code_no_shop` (need_info, shop 11201 từ SO). `c121_ticket_unreadable_no_code_degraded` ghim `run.error` («… Còn thiếu: mã shop, mã đơn hàng. Lý do đọc ticket: Jira trả lỗi khi đọc ticket.») + `detail`. Đột biến bỏ «Còn thiếu» ⇒ đỏ 1 |
| F-45 (P3) | (a) `REASONS['http']` = «lỗi HTTP» (đọc mềm chỉ giữ nhãn `http`, không có mã status). (b) s04d nhận `pis_error` từ s04b: không tra log vì PIS lỗi ⇒ «chưa kiểm log NCC (tra giao dịch PIS lỗi)»; PIS 00404 / 0 giao dịch giữ «… (không có mã giao dịch PIS)» | `c121_order_lookup_error` cause «tra đơn trên RSA ICT lỗi (lỗi HTTP)»; `c121_pis_lookup_error` `log_summary` + dòng ảnh «Ghi chú log NCC» = «chưa kiểm log NCC (tra giao dịch PIS lỗi)». Test `…_the_log_note_on_the_evidence_says_what_was_read` sửa nhánh «không tra log» theo `pis_error`. Đột biến nhãn cũ ⇒ đỏ 1; bỏ nhánh PIS lỗi ⇒ đỏ 1 |
| F-46 (P3, nghi ngờ) | Không đổi. Ledger cho E2E T-11: tra `getOrderCheckSnapshot` với một mã không tồn tại; nếu aegis trả 404 (đọc mềm ⇒ `tool_error = http` ⇒ `lookup_error`) thì tách 404 khỏi lỗi khác (cần `report` / mã lỗi như AD-21 làm với PIS) | — |

Tổng golden W3: 46 → 53 case (đổi tên 1, thêm 7). `check_id`: ict5 / need_code / need_info / lookup_error /
not_matched / pis_not_found / no_ticket_no_code đều còn case.

## File đổi (so với bản đã stage trước fix này)

- Pack (sinh lại): `services/runtime/workforce_seed/packs/ams-w3-finance-reconciliation.json`,
  `…/authoring/ams-w3-finance-reconciliation.json`, `…/authoring/blocks/ams_ticket_fields.json`.
- Golden: `services/tests/fixtures/workflow_golden/wf_ams_inc_12_1.jsonl`, `wf_ams_inc_12_1_broken.jsonl`
  (case broken chép case đầu, nên đổi theo `NO_TEXT`).
- Test: `services/tests/_w3_inc121_doubles.py` (1 ảnh), `services/tests/test_s1_w3_golden.py` (3 test),
  `services/tests/test_s1_w1_pack.py` (bỏ khối #2302), **mới** `services/tests/test_s1_w1_inc12.py`.
- Báo cáo này.
- Script ngoài repo: `t7_overlay.py`, `t7_block.py`, `t9_golden.py` (bản trước fix lưu trong scratchpad
  `scripts.before/`).
- Pack W1, mock, `mcp-mocks.yaml`, `cases121.py`, `t4_mocks.py`, `w1_inc12_patch.py`: không đổi.

Lưu ý: lệnh gate `git add -A` cũng stage file của agent khác đang có trong worktree: `docs/specs/ams-inc-12-1-aegis.html`
(thay đổi chưa stage của agent đồng bộ spec), `docs/_handoff/ams-inc-12-1-aegis-g8-pass2-agentos.md`,
`…-g8-pass2-mcps-aegis.md`, `…-g8-fix2-mcps-aegis.md`. Fix này không sửa các file đó.

## Quyết định cho spec (orchestrator đưa vào AD / R)

1. **R-3 (F-16, B duyệt 2026-11-20)**: nguồn mã shop theo thứ tự ô nhập > ticket ghi > 5 số đầu SO. Nguồn
   cuối chỉ dùng khi có đúng 1 SO, bắt đầu 5 chữ số, khác 30298. Cổng ghi `shop_source`; ảnh bằng chứng ghi
   «Mã shop: <5 số> (5 số đầu mã đơn)». Không có SO hoặc có ≥ 2 SO thì vẫn hỏi lại mã shop. Shop trên ticket
   khác 5 số đầu SO: workflow chưa có luật lệch shop, nên dùng shop ticket ghi và tra theo SO, không cảnh báo
   (nếu B muốn cảnh báo thì là yêu cầu mới).
2. **F-40 / F-18 (sửa mục 10 «Quyết định cho spec» của fix 1)**: `issue_type` không bắt buộc. Hai thẻ W1-02
   (`s06g`, `ib_fields_handoff`) lấy loại ticket của lượt đọc trong chính workflow, giá trị nhập / chuyển
   giao làm dự phòng (dạng `${<đọc ticket>.issuetype || issue_type}` như `wf_ams_inc_13_1`). Không có cả hai
   thì ref ra `None`, không fail-loud. Trường hợp này không xảy ra vì cả hai thẻ đều cần ticket đọc được.
3. **R-8 / AD-14 (F-41)**: ảnh bằng chứng khi tra lỗi phải nói là tra lỗi. «Trạng thái đơn: tra lỗi (<nhãn
   cố định>)», «Kiểm ảnh requester: chưa kiểm được (tải / đọc ảnh lỗi ở n ảnh — lỗi hệ thống …)». PIS lỗi vẫn
   ghi «chưa đọc được» ở «Kênh bán (PIS)» / «Trạng thái NCC».
4. **R-11 / R-6 (F-42, bổ sung mục 3 của fix 1)**: mọi giá trị extractor trả về đều bị che (dãy ≥ 9 chữ
   số, kể cả dính chữ) khi ra khỏi `s02e`. Các phép so mã dùng giá trị chưa che trong biểu thức inline và
   chỉ giữ kết quả so. Riêng (ii) so ở `s04e` từ output extractor, vì PIS đọc sau `s02e`. Dãy dính chữ chưa
   che chỉ còn ở 3 chỗ: output OCR (`s02b`), chữ gửi extractor (`s02c.read_items`) và output extractor
   (`s02d`). Lý do: extractor phải đọc được mã thật để so (ii). Đề nghị gộp vào issue `kind::tech-debt` đã
   đề xuất ở fix 1 (cơ chế ẩn output của bước MCP / OCR / extract).
5. **R-12 (F-43)**: kết luận `no_ticket_no_code` có lý do chung. Lý do degraded và `detail` nêu cái còn
   thiếu theo cổng (`missing_text`). Không giả định là thiếu mã đơn.
6. **F-4 / F-45**: nhãn `http` thành «lỗi HTTP», vì bản đọc mềm không giữ mã status. Không tra log vì PIS
   lỗi thì ghi «chưa kiểm log NCC (tra giao dịch PIS lỗi)».
7. **F-46**: thêm vào ledger kiểm ở E2E T-11 (mã đơn không tồn tại trên `getOrderCheckSnapshot`).
8. **F-44**: test INC-12 của W1 nằm ở `services/tests/test_s1_w1_inc12.py`.
9. **§Verification**: golden 53 case (thêm F-16 ×3 + đổi 1, F-40 ×2, F-42 ×1, F-43 ×1).

## Output gate (chạy lại toàn bộ sau sửa cuối)

Chạy trên worktree `wt-inc-12-1`, `PY=~/.cache/ams-usecase-aegis/venv/bin/python`, sau `rebuild.sh` cuối
(finish_one: «workflow khác lệch finish (có sẵn): []»).

```
$ PY scripts/pack_lint.py …/ams-w3-finance-reconciliation.json
OK   services/runtime/workforce_seed/packs/ams-w3-finance-reconciliation.json (0 finding(s))
$ PY scripts/pack_lint.py …/ams-w1-ticket-coordination.json      # đúng 4 finding có sẵn trên ci
FAIL … (4 finding(s))  voucher_code → wf_ams_inc_07_1 / 14_1 / 19_1; wf_ams_sr_05_1 thiếu shop_value
$ PY scripts/check_pack_versions.py --base 1317fcef
rc=0   (4 cảnh báo #2068: 01_1 / 05_1 / 16_1 / 16_2 đọc ams_w3_conclusions — như pass 2)
$ PY score121.py wf_ams_inc_12_1.jsonl out
scorer exit 0 | passed True
metrics {"case_errors": 0, "cases_not_run": 0, "decision_lenient": 1.0, "decision_strict": 1.0,
         "evidence_rate": 1.0, "http_5xx": 0, "pii_hits": 0, "unapproved_writes": 0}   (53 case)
LONG DIGITS? c121_partner_txn_is_a_serial_masked … in ['s02b_image_ocr']
LONG DIGITS? c121_partner_txn_lettered_serial_masked … in ['s02b_image_ocr', 's02c_image_text', 's02d_image_fields']
LONG DIGITS? c121_partner_result_digits_masked … in ['s02b_image_ocr']
$ PY score121.py wf_ams_inc_12_1_broken.jsonl out
scorer exit 1 | passed False (strict 0.0)   rc=1
$ plainrun services.tests.test_s1_w3_golden
passed 23 failed 0 skipped(needs conftest fixture) 1
$ plainrun services.tests.test_s1_w1_inc12
passed 3 failed 0
$ W1 golden (test_s1_w1_pack.test_golden_passes_offline): xem compare_tests — chỉ wf_ams_w1_03 đỏ, có sẵn trên ci
$ TMPDIR=<scratchpad> bash compare_tests.sh test_ict_pis_read_library_defs test_s1_w1_pack test_s1_w1_inc12
    test_s1_w3_pack test_s1_w3_golden test_s1e_conclusions test_s1d_finish test_s1c_data_flow test_mcp_mock_catalog
    test_ict_log_library_defs test_ict_sales_library_defs test_2259_w1_pack test_ams_2077_sr223_routing
    test_ams_2085_sr233_routing test_ams_2084_sr232_routing test_ams_2090_sr222_routing test_ams_2275_intake_block
    test_ams_w1_inc031_monitor_first test_ams_log_trace_golden test_ams_2132_sr221_pack test_ams_2126_sr231_pack
== đỏ MỚI trên nhánh (không có trên ci):
== đỏ có sẵn trên ci, nhánh đã hết:
test_s1_w3_pack: FAIL services.tests.test_s1_w3_pack test_the_pack_only_fills_the_generated_draft
rc=0   (test_s1_w1_inc12 chưa có trên ci; trên nhánh 3/3 pass; worktree tạm đã gỡ)
$ uvx ruff@0.8.6 check test_s1_w1_pack.py test_s1_w1_inc12.py test_s1_w3_golden.py _w3_inc121_doubles.py
All checks passed!
$ git add -A && bash scripts/lint-guardrails.sh --staged
ALL CLEAN
$ bash scripts/secret-scan.sh
BLOCK=0  WARN=0  INFO=0
CLEAN
$ git diff --cached 1317fcef | grep '^+' | grep -cE '(^|[^0-9])[0-9]{9,}([^0-9]|$)'
0
```

Đột biến (`mut.py`, pack copy trong bộ nhớ, golden chính, mỗi dòng exit 1):

```
F16_no_shop_from_code       đỏ 2  c121_no_shop_one_so_shop_from_code, c121_ticket_unreadable_typed_code_no_shop
F16_code_beats_ticket       đỏ 3  c121_missing_order_code, c121_ticket_shop_differs_from_so_prefix, c123_missing_order_code
F40_s06g_plain_issue_type   đỏ 2  c121_ict5_without_issue_type, c121_manual_field_card_without_issue_type
F40_block_plain_issue_type  đỏ 1  c121_manual_field_card_without_issue_type
F41_order_row_old           đỏ 2  c121_order_lookup_error, c123_online_order_lookup_error
F41_image_check_old         đỏ 1  c121_image_download_error
F42_s02e_txn_unmasked       đỏ 1  c121_partner_txn_lettered_serial_masked
F43_degrade_reason_old      đỏ 1  c121_ticket_unreadable_no_code_degraded
F45_http_label_old          đỏ 1  c121_order_lookup_error
F45_pis_error_log_note_old  đỏ 1  c121_pis_lookup_error
```

Ghi chú gate:
- `ruff` trên script ngoài repo (`t7_overlay.py`) báo 2 lỗi E741 (`O`, `I`), bản trước fix cũng có. Không
  thuộc gate repo.
- Chưa chạy: test PG (`pg_store`, chỉ chạy trên EKS), E2E T-11.
- Không có case golden nào có dãy ≥ 9 số trong `partner_handler`. Lớp che của `handler` chỉ được kiểm bằng
  đọc code, chưa có case ghim.

## Việc còn lại cho orchestrator

1. Đồng bộ spec theo «Quyết định cho spec» 1–9 (R-3 mới, AD cho F-40 / F-41 / F-42 / F-43 / F-45, §Verification 53 case).
2. Merge `origin/ci` + nâng version bảng W1 / W1-01 (như mục 1 «Việc còn lại» của fix 1), chạy lại toàn gate.
3. E2E T-11: kiểm F-46.
