# Stage 3 done — INC-08.1 (T-21), 2026-11-06

`wf_ams_inc_08_1` 1.5.0: s01a…s01f → s01g_reconcile_state → s01h_reconcile_summary → s03a_detect → s03b_conclusion → s03c_evidence → s03d_handoff. Bảng `ams_w2_conclusions` 1.1.0 (thêm `team`).
Handoff: `assignee_team`, `evidence_ref = ${s03c_evidence.report.ref}`, `evidence_filename = payment-evidence-${run_id}.png`, `pl = ${pl || bảng}`.

## Lệch so với brief (ghi vào spec)
- Thiếu số tiền đặt ở bước mới `s01g_reconcile_state` (`_match = amount_unknown`), summary thành `s01h`; điều kiện `rule_check_summary` phẳng, không gộp được.
- 10 luật ở s03a để đơn thiếu số tiền không ghi "OMS khớp".
- Golden INC-08.1 `decision_strict_min` 0.9 → 1.0: 12 ca, 1 ca đỏ vẫn exit 0 nếu giữ 0.9.
- Ngoài file list: `scripts/_pack_from_template_{parts,finish,tables}.py`, `tools/mcp_mock/fixtures/ict-order-read.json`, `test_s1d_finish.py`, `test_pack_catalog_reseed.py`.

## Điểm mở cho review
"Thời điểm đọc" (AD-33) chưa có biến cấp bước; ảnh tạo khi tra bảng trượt; `pl=""` không rơi về bảng.

## Số đo
Golden rc=0 (12 ca), _broken rc=1. Bộ rộng 73 file: 255 mục đỏ giống hệt baseline origin/ci c851c680. pack_lint W2 0 finding. 12 workflow W2 khác không đổi.

## Chưa kiểm
PG, Temporal, kho thật, aegis thật, lane pack_goldens, `--check` với xlsx, xem ảnh thật. Tạm miễn G13 (local-overrides), chạy ở chốt chặn trước commit/MR.
