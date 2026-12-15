# ams-inc-21-2-aegis — Stage 2 done (2026-12-14)

> Đọc trước Stage 3. Spec `docs/specs/ams-inc-21-2-aegis.html` thắng file này khi lệch.

## File đổi

| File | Đổi gì |
|---|---|
| `services/tests/fixtures/workflow_golden/wf_ams_inc_21_2.jsonl` (mới) | 95 ca: mỗi kết luận (10 luật + `lookup_failed`) và các biên (quá 10 SKU, quá 5 mã KM, không Monitor, một dòng lỗi, mọi dòng lỗi, 403 Promotion). Dữ liệu tổng hợp, khoá mock của ca C |
| `services/tests/fixtures/workflow_golden/wf_ams_inc_21_2_broken.jsonl` (mới) | 1 ca cố ý sai (KM hết hạn bị đọc nhầm là còn hiệu lực) |
| `services/tests/test_ams_3068_inc212_pack.py` (mới) | 38 test: pack (bản sinh = fragment, phiên bản, phạm vi tenant), token theo workflow, bốn tool đọc + guard, Monitor làm người thực hiện, giới hạn 10 SKU / 5 mã, PII / `updateBy`, chữ người dùng, bàn giao W1-02, brute force 3 072 tổ hợp cờ + 1 408 dòng s05e thật với cả ba `boom_kind`, luật 7 bằng dòng bảng thử |
| `services/tests/test_s3_w2_golden.py` | ghim số workflow 29/30 → 31/32 |
| `scripts/e2e/fixtures/pack_goldens.json` | + hàng `wf_ams_inc_21_2` (tenant fptshop) |
| `docs/specs/ams-inc-21-2-aegis.html` | §Tasks T-4, T-6 |

## Đo kết quả (lệnh thật, 2026-12-14)

| Kiểm | Kết quả |
|---|---|
| Golden runner của repo (`test_s3_w2_golden.py -k wf_ams_inc_21_2`) | golden và broken đều pass |
| `test_ams_3068_inc212_pack.py` | 37 pass, 1 đỏ có sẵn trên ci (xem dưới) |
| `pack_lint` W2 | 15 finding = 15 có sẵn trên ci, 0 finding của `wf_ams_inc_21_2`; finding «thiếu golden» đã hết |
| Test đỏ khi gỡ phần sửa (đảo trong pack W2, khôi phục theo byte) | bảng dưới |

### Gỡ phần sửa → test đỏ

| Phần gỡ | Test đỏ |
|---|---|
| `mcp_server_strategies` của `ict-promotion-read` đổi `user` | `test_boom_and_promotion_reads_run_as_the_monitor_only_in_this_workflow` |
| Gỡ luật `excluded_by_hotsale` | `test_the_rule_table_has_exactly_the_spec_rules`, `test_every_flag_combination_matches_exactly_one_rule_and_as_the_spec_says`, `test_every_real_fact_row_matches_exactly_one_rule_with_the_three_boom_kinds`, `test_the_golden_facts_conclude_as_pinned_and_each_rule_is_needed` |
| Đổi `priority` dòng `boom_data_stale` (+1) | `test_the_conclusion_rows_are_the_spec_table_and_hand_over_by_pl_only` |
| Gỡ `guard` bước `s03_get_promotion_by_code` | `test_the_reads_are_the_four_aegis_tools_and_the_ticket_and_nothing_else` |
| Thêm chữ `updateBy` vào tiêu đề bước `s07c_ticket_text` | `test_the_workflow_never_reads_the_staff_code_or_customer_data` |
| Gỡ dòng bảng `ams_boom_promo_outputs` | 6 test: kind từ bảng, luật 7 qua workflow thật, không có dòng thử thì không tới luật 7, 3 ca golden đỏ khi đảo luật / guard `unknown` |

Lần thử đổi `pl` của `boom_data_stale` không đỏ vì giá trị gốc đã là `Data` (phép đảo không đổi gì); thay bằng đổi `priority`.

## Đỏ có sẵn trên origin/ci (đã chạy trên bản ci sạch `bb8585342`, cùng danh sách)

- `test_s3_w2_inc211.py` 2 test, `test_ams_2126_sr231_pack.py` 5 test: cùng `FinishError … step 's03r_required_values' is not a step of the draft` ở W1-01 (bản nháp W1 lệch overlay).
- Vì cùng lỗi, `test_the_finished_workflow_is_the_fragment_and_runs_for_fptshop_only` đỏ trên nhánh này. Test anh em cũng đỏ như vậy; không sửa ngoài phạm vi.
- `test_s3_w2_golden.py`: `test_every_workflow_names_its_golden_and_the_files_load` (broken golden của workflow khác có 2 ca), 3 test của `wf_ams_inc_15_2` / `wf_ams_sr_03_1` (long_chau). Có sẵn.

## Lệch so với prompt điều phối

- **Không thêm** `docs/specs/_tools/dwf-tool-bindings.json` và không sửa `dwf_catalog.py`: khuôn fragment riêng (INC-26.1) không có binding; file này chỉ phục vụ workflow sinh từ workbook.
- **Không sinh lại** `docs/integrations/mcp-requirements.*` và `mcp-tool-contracts.html`: builder (idempotent, nhận đúng `wf_ams_inc_21_2`) kéo theo thay đổi không liên quan (docs trên ci đã lỗi thời, vd. công cụ Confluence: +523 / −275 dòng). Đã hoàn tác. Việc riêng, nêu trong mô tả MR.

## Finding cho owner (chưa sửa, không chặn Stage 3)

1. Ca k1, k2, k4 (503 ở một SKU hoặc một mã): lượt chạy `failed` do `SystemFaultHeld` (nền tảng giữ bàn giao), trong khi bảng ca C ghi «dòng khác vẫn kết luận». Golden ghi đúng hành vi thật.
2. `ticket_note` kết luận `excluded_by_hotsale` nêu «kiểu loại trừ: ByOrder/ByProduct». Ghi chú đi cho PL Data; owner chốt giữ cột `excl_type` (OQ-12). Giữ nguyên.
3. Hai chuỗi lỗi cấu hình ở `s00c` còn ghi «Cấu hình INC-21.1…» (copy từ khuôn). Sửa cần bump fragment + sinh lại pack W2; làm cùng đợt rebase ở Stage 3 nếu pack phải sinh lại.

## Việc còn mở

- Stage 3: rebase `origin/ci` (đã tới `d0ce93d6c`, có thay đổi pack W1 / W2 ⇒ bump số trên ci, sinh lại pack theo cách byte-minimal), `scripts/test-eks.sh` nhánh vs baseline ci cùng sha.
- Dọn: thư mục lạ `tmpqhn5hksu/` trong worktree (không commit); `D:\Data\Work\FPT\AgentOS\tmp\ci-clean` (bản export ci, ngoài repo) xoá được.
