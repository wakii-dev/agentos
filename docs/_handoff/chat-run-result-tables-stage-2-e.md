# chat-run-result-tables — stage 2, agent E (T-5, 2026-11-04)

> Chỉ sửa dữ liệu + test (P1.2: không có code production theo use case). Không commit.

## Files
- `services/runtime/workforce_seed/packs/authoring/ams-w2-order-payment-investigation.json` (overlay, sửa bằng script json round-trip `indent=2` — file gốc round-trip byte-giống trước khi sửa): `wf_ams_inc_08_1.version` 1.3.0 → 1.4.0; `result_steps[0]` (`s03a_detect`) thêm `labels` (17 cột), `value_labels.check_id`, `headline`, `key_columns`; `result_steps[3]` (`s01f_oms_reconcile`) thêm `labels` + `value_labels._match`. `s01e_payment_totals` / `s01d_payment_table` không khai (spec §7: cột đã là chữ Việt).
- `services/runtime/workforce_seed/packs/ams-w2-order-payment-investigation.json` — CHỈ do lệnh sinh lại §7.
- `services/tests/test_s3_w2_pack.py` (554 → 573): version `== "1.4.0"` (dòng ~264); `test_inc08_declares_its_result_tables` kiểm headline, 8 key_columns đúng thứ tự, labels phủ đúng tập cột, value_labels `check_id`, labels/value_labels của bảng đối chiếu, 2 bảng giữa không khai.

## Khối `result_steps` trong pack hoàn tất (`wf_ams_inc_08_1.definition`, key đã sort bởi `dump`)
- `s03a_detect`: `columns` giữ nguyên 17 cột; `headline: "reason"`; `key_columns: [order_status, total_bill, payments, paid, unpaid, paid_total, owing_total, mismatch]`; `labels`: check_id "Kết quả kiểm", reason "Lý do", order_status "Trạng thái đơn", total_bill "Tổng hoá đơn", payments "Số mã thanh toán", paid "Đã thu", unpaid "Chưa thu", owing "Số mã còn phải thu", paid_total "Tổng đã thu", owing_total "Tổng còn thiếu", unknown_remaining "Số mã chưa có số còn phải thu", oms_checked "Số mã đã đối chiếu OMS", mismatch "Lệch OMS", amount_mismatch "Lệch số tiền", oms_only "Chỉ có ở OMS", gateway_only "Chỉ có ở cổng thanh toán", severity "Mức độ"; `value_labels.check_id`: paid "Đã thu đủ", partly_paid "Thu một phần", not_paid "Chưa thu", oms_gateway_mismatch "OMS lệch cổng thanh toán".
- `s01e_payment_totals`, `s01d_payment_table`: chỉ `columns` (không đổi).
- `s01f_oms_reconcile`: `labels` paymentCode "Mã thanh toán", total_left "Số tiền cổng thanh toán", total_right "Số tiền OMS", _match "Đối chiếu"; `value_labels._match`: match "Khớp", mismatch "Lệch số tiền", missing_right "Chỉ có ở cổng thanh toán", missing_left "Chỉ có ở OMS".
- Giá trị thô đã kiểm có thật: `partly_paid`/`not_paid`/`oms_gateway_mismatch` xuất hiện trong overlay; `match/mismatch/missing_*` = `run_summary.py:60-61`.

## Bằng chứng nâng version
So JSON chuẩn (sort_keys) từng workflow của pack mới với `origin/ci`: mọi khoá top-level giống; 13 workflow, chỉ `wf_ams_inc_08_1` đổi — trường đổi: `version` (1.3.0 → 1.4.0) + `definition`; trong `definition` chỉ `result_steps` đổi. `pack_version` không đổi (như #1790).

## Lệnh sinh lại + phát hiện
`../../.venv/bin/python -c "…_finished()… write_text"` (spec §7) ghi lại MỌI pack ⇒ `git status` ra 4 file: thêm `ams-w1-ticket-coordination.json` + `ams-w6-access-config-admin.json`. Đó là drift CÓ SẴN trên HEAD (pack W1/W6 đang ship ≠ drafts + overlays: vd W1 `token_strategy` `approver_pat` vs `skill_owner_secret`, `target_user`/`ticket_username` của commit 45e5631d; W6 tương tự) — không do T-5. Đã `git checkout --` 2 file đó (ngoài phạm vi). Spec §Design "Đã kiểm" ghi "_finished() == pack đang ship từng byte" — **không còn đúng cho W1/W6** trên HEAD `b6c78028`; orchestrator nên mở issue `kind::tech-debt` (W1/W6 shipped pack lệch finish; các test đỏ dưới đây). Sau checkout: `git status --short services/runtime/workforce_seed/packs/` = đúng 2 file W2.

## Cổng thoát
- `git status --short services/runtime/workforce_seed/packs/` → ` M …/ams-w2-order-payment-investigation.json`, ` M …/authoring/ams-w2-order-payment-investigation.json`.
- `scripts/pack_lint.py …/ams-w2-order-payment-investigation.json` → `OK (0 finding(s))`.
- pytest không PG (`--noconftest -o addopts='' -q -p no:cacheprovider`): `test_s3_w2_pack` 23 pass / 1 skip / 2 ERROR (2 test install cần PG, có trong `baseline-1818.txt`); `test_s3_w2_golden` 44 pass; `test_run_result_tables` 53 pass.
- Gộp 35 file test dùng `_dwf_finish_support`/`pack_from_template` + `test_s1_w1_pack` + 2 file trên, chạy trên worktree này VÀ trên worktree sạch `HEAD` (detached, đã xoá): danh sách đỏ GIỐNG HỆT (36 dòng; `comm -23` rỗng). 21 dòng không có trong `baseline-1818.txt` (baseline là tập `-k`) — 15 ERROR thiếu fixture PG + FAILED W1/W6/generator (`test_s1d_finish` W1/W6, `test_s1_w1_pack` ×4, `test_s3_w6_pack` ×5, `test_dwf_pack_from_template` ×2, `test_dwf_s1b_gen`, `test_s2c_generator` ×2, `test_wl_gen` ×2) — đều đỏ trên HEAD sạch ⇒ nhánh không thêm đỏ.
- Red-when-reverted: test mới + pack cũ (origin/ci) ⇒ 2 failed (`test_inc08_reads_the_ict_aegis_server_with_the_requester_token` version, `test_inc08_declares_its_result_tables`).
- `ruff check services/tests/test_s3_w2_pack.py` → All checks passed. `bash scripts/secret-scan.sh <3 file>` → BLOCK=0 WARN=0 INFO=0 CLEAN.
- Chưa chạy: `scripts/test-eks.sh` (Job EKS có PG) — để orchestrator chạy ở cổng gộp.

## Ghi chú
- R-5 viết "INC-08.1 khai nhãn cho cả 4 bảng", §7 viết 2 bảng giữa "không khai thêm" — theo §7 (chi tiết hơn); orchestrator sửa câu R-5 cho khớp nếu cần.
