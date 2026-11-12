# ams-inc-08-1-aegis — fix #2024 (UAT 12/11: chat chỉ hiện một đơn)

> Spec: `docs/specs/ams-inc-08-1-aegis.html` (AD-68, Changelog 2026-11-12, T-29) · Nhánh `fix/2024-ams-inc-08-1-aegis`
> (worktree `tmp/wt-2024`, từ `origin/ci` `01205a62`) · Chưa commit, chưa push.

## Bằng chứng trên CI (chỉ đọc, tài khoản admin test, đã đăng xuất)

- `run_954e4ca4d2424dce` (09:43 UTC, v1.7.0, FADS-51725, `order_codes` = 2 mã, `succeeded`, lượt con W1-02 `run_62ed228de7ab4612`)
  và `run_375882115e0f454b` (07:26, cùng 2 mã, `succeeded`).
- `GET /runs/{id}/summary` (cùng nguồn với trang lượt chạy) có 4 bảng:
  - `s03a_detect`: **52 cột, 2 dòng**. Đơn 1 là `not_paid`. Đơn 2 là `order_unresolved` ("chưa có giao dịch thanh toán").
  - `s01g_payment_totals`, `s01f_payment_table`, `s01l_reconcile_state`: mỗi bảng 1 dòng, chỉ có đơn 1 (đơn 2 không có mã thanh toán).
- Đưa đúng `results` đó qua `run_result_chat.chat_results` (là hàm thẻ chat dùng):
  - `s03a_detect` bị chuyển thành `too_large_for_chat` (0 dòng; FE hiện "Bảng này lớn — xem ở trang lượt chạy").
  - 3 bảng còn lại hiện 1 dòng, là đơn 1.
  - Vì vậy chat chỉ hiện một đơn.
- So với 1.6 (`run_777f51cd3bee49c3`): bảng `s03a_detect` có 20 cột nên vừa trần.
- Không xem được hội thoại kb của người dùng thật, vì `/kb/conversations` chỉ trả hội thoại của chính người gọi. Thay vào đó đã tái hiện bằng đúng hàm của nền tảng.

## Nguyên nhân gốc (tầng pack)

- Pack 1.7.0 khai `result_steps[0] = s03a_detect`. `rule_table_decision` giữ mọi cột dữ kiện của `s01p_order_facts`:
  - cột tổng từ `s01n`;
  - cột `n_*_row` từ `s01o`;
  - `_join_status*`, `*_digits`, `*_text`, `note_tail`.

  Kết quả là 22 cột khai + 30 cột trung gian = 52 cột.
- `services/runtime/run_result_tables.py:213` (`_ordered_columns`) nối các cột chưa khai sau cột khai (AD-26).
- `services/runtime/run_result_chat.py:97-117` (`_fits` / `chat_results`) áp trần 40 cột (`ai/chat_card_run_result.py:31`, R-7 của spec chat-run-result-tables).
- Code chung chạy đúng hợp đồng. Lỗi là pack đã chọn bảng trung gian làm bảng kết quả. Một đơn ở 1.7.0 cũng mất thẻ kết luận.
- Đã quét golden của mọi workflow có `result_steps`:
  - Chỉ INC-08.1 mất bảng ĐẦU (18/25 lượt).
  - `wf_ams_log_trace` (`s04c/s04s/s05`) và `wf_ams_sr_02_1` (`s01i/s01j`) có bảng phụ bị `too_large`. Đây là đúng thiết kế, ngoài phạm vi.

## Sửa (đường sản xuất)

1. Binding `docs/specs/_tools/dwf-tool-bindings.json` `INC-08.1#3.after` thêm `template_columns_select`, suffix `result`, tiêu đề "Kết luận từng đơn hàng". Ghi chú #2024 đã nối vào `note`.
2. Draft: dựng lại các bước INC-08.1 bằng `_pack_from_template_build._steps` (cùng cách làm với bản nháp 7). Bộ sinh ra `s03g_result` và `s03h_handoff`.
   - Chỉ lấy bước mới + id/depends/source_ref/title mới của bước chuyển giao.
   - Giữ `workflow_handoff` **1.0.0**, như bản đang chạy.
3. Overlay:
   - `s03g_result`: guard như `s03a`, `inputs.rows = ${s03a_detect.decisions}`, `params.columns` = 22 cột khai của bảng kết luận.
   - `s03g_handoff` → `s03h_handoff`.
   - `result_steps[0].step = s03g_result` (nhãn, headline, key_columns giữ nguyên).
   - version **1.7.1**.
4. Thành phẩm: lấy workflow INC-08.1 từ `finished_text` (draft + overlay) rồi thay vào pack thành phẩm.
   - Bỏ input `shop_value`. Đây là lệch có từ trước (#2015), giống bản nháp 7.
   - Diff chỉ gồm: bước mới, id bước chuyển giao, `result_steps[0]`, version.
5. Test và golden:
   - Đổi `s03g_handoff` → `s03h_handoff` trong golden, `_broken`, `test_s3_w2_golden.py` và `test_s3_w2_pack.py`.
   - Sửa id bảng kết quả trong `test_s3_w2_golden.py` và `test_s3_w2_inc08_texts.py`.
   - `test_s3_w2_pack.py`: thêm `INC08_RESULT`, sửa danh sách bước/skill và version.
   - Golden thêm 22 khẳng định `outputs.s03g_result.rows_templated.N.orderCode` (18 ca).
   - Test mới `test_the_chat_conclusion_card_lists_every_order[3 đơn | 1 đơn]` (`test_s3_w2_inc08_orders.py`) đi qua `result_tables` → `chat_results`. Test đòi bảng đầu `succeeded`, `headline_column = reason`, và mỗi đơn một dòng theo thứ tự ticket (gồm cả đơn tra lỗi).

Lúc một đơn hành vi giữ như cũ: thẻ kết luận lại hiện như 1.6 (22 cột ≤ 40). Ghi chú ticket, ảnh, chuyển giao và kết luận không đổi.

## Test (offline, `--noconftest`, venv repo)

- `test_s3_w2_golden` + `inc08_orders/media/texts`: **129 passed**. Golden INC-08.1: 25 ca, strict 1.0.
- Bộ rộng 13 file (gồm pack, s1d_finish, reseed, golden_lane, r3_slots, run_result_chat, chat_card_run_result, chat_run_chain, dwf_pack_from_template):
  - 14 failed / 4 errors, **đúng cùng danh sách** với `origin/ci` sạch (`git stash`). Đó là các lỗi có sẵn: `shop_value`, PG fixture, W1/W6, golden lane.
  - Không có đỏ mới.
- **Đỏ khi revert** (`result_steps[0].step` trả về `s03a_detect`):
  - 2 test chat mới đỏ (`too_large_for_chat`).
  - 6 test `inc08_texts` và `test_inc08_hands_w1_02_…_four_result_tables` đỏ.
- `pack_lint`: 0 finding. `check_pack_versions --base origin/ci`: rc 0.
- `ruff`: sạch. `lint-guardrails --staged`: ALL CLEAN. `secret-scan --staged`: CLEAN. Index để sạch.

## Còn mở / đề xuất

- Tech-debt (đề xuất issue): cổng chung (golden runner hoặc pack check) kiểm bảng ĐẦU của `result_steps` sau `chat_results` không bị `too_large`. Nếu có cổng này, lỗi đã bị bắt lúc làm 1.7.0.
- Trang lượt chạy nay chỉ hiện 22 cột kết luận (trước là 52, có cột kỹ thuật). Dữ liệu đủ vẫn nằm ở output `s03a_detect`.

## Chưa kiểm

- Chưa kiểm: pytest PG (`test_s3_w2_pack` install/publish, reseed PG) qua `scripts/test-eks.sh` — tạm miễn G13 (local-overrides), sẽ chạy ở chốt chặn trước commit/MR.
- Chưa kiểm: Temporal thật + `template_columns_select` trên dữ liệu lượt thật; lượt nhiều đơn trên CI xem thẻ chat hiện đủ đơn — sau merge (tạm miễn G13).
- Chưa kiểm: thẻ chat Dạy việc/Cowork (cùng builder `result_card_for`, chỉ kiểm qua `chat_results`).
- Chưa kiểm: review G8 độc lập, scan G9 trước commit/push.
