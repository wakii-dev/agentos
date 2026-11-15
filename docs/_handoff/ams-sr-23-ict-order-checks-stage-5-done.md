# AMS SR-23 — Stage 5: SR-23.1 phần ticket (MR-B, #2126)

Spec: `docs/specs/ams-sr-23-ict-order-checks.html` (R-8, R-10, AD-16, T-7). Nguồn quyết định: `handoff/kiro-work/decisions-sr23-2026-11-15.md`
(D-2 / D-3 / D-5 / D-9, T-1…T-6) + `design-sr231.md` mục MR-B + `handoff/kiro-review/review-530-delta.md` (Δ-F1 / Δ-F2). Nền: `origin/ci` `8f8abe98`
(đã có !529 MR-A log trace 2.4.0 và !530 gapfix SR-23.2 1.2.6 / SR-23.3 1.0.7).

## Đã làm

| Việc | Chỗ | Version |
|---|---|---|
| Workflow mới `wf_ams_sr_23_1` (15 bước): đọc ticket mềm → cổng «đủ thông tin» → OMS → user theo bước + giờ hoàn tất thay thế → `order_read` / Bước 8 → ảnh PNG → W1-02 → (bổ sung) Truy vết thao tác | `authoring/fragments/wf_ams_sr_23_1.json` | 1.0.0 |
| Dòng SR-23.1 ở bảng dùng chung: `ams_w2_conclusions` (`order_read` → ICT1, assignee rỗng), `ams_ticket_required_fields` (`action`, `user`, `goal`) | overlay W2 | 1.15.0 / 1.3.0 |
| D-9 / T-5: cột `finish_substitute` của `ams_oms_employee_steps`; `s01c_step_people` thêm `finish_named` + `is_finish`; bước kiểm dựng «Giờ hoàn tất (thay thế: giờ … — OMS không lưu giờ hoàn tất)» | overlay + 3 fragment | bảng 1.1.0; SR-23.2 1.3.0; SR-23.3 1.1.0 |
| SR-23.2: «Giờ cập nhật cơ cấu: chưa có — hiện giờ tạo CTKM + user cập nhật» | fragment SR-23.2 | 1.3.0 |
| Δ-F2: lời kết thư chỉ tính khi CẢ dòng kế là lời kết (một mẫu neo cuối dòng, không thêm cụm); Δ-F1: ca ghim «dòng kế là nhãn ⇒ không nối» | biểu thức `text` của `s00b` ×3 | cùng version trên |
| W1: route SR-23.1 → `wf_ams_sr_23_1`; fields FADS · SR-23.1 `monitor_only`; `allowed_targets` của `s07c_action`; 3 dòng từ khoá FADS SR-02.1 → SR-23.1 (T-2) | pack W1 + draft route | routes 1.6.0, fields 1.10.0, keywords 1.6.0, W1-01 1.35.0 |
| Golden `wf_ams_sr_23_1` (18 ca) + `_broken`; golden 23.2 / 23.3 ghim lại chữ D-9 (240 trường, 0 ngoài dự kiến) + trường mới; `pack_goldens.json`; `docs/integrations/mcp-*` sinh lại (77 → 78 workflow) | fixtures, scripts, docs | — |
| Test: `test_ams_2126_sr231_pack.py` (mới); sửa `test_ams_2121`, `2077/2084/2085` (routing + pack), `2102` (H-5, H-8), `2054/2055/2108`, `s1_w1_pack`, `s3_w2_pack/golden/inc032/inc211` | `services/tests` | — |

KHÔNG đụng: `ams-log-trace.json`, `library-*`, aegis, từ khoá VADS, `wf_ams_sr_02_1` và tenant của nó, `order_employee_steps` (LT).

## Sinh pack W2 — chỗ lệch với brief

`pack_from_template.py --finish` bắt buộc `--template ams=… --template hr=…` (xlsx của B, không có trên máy này; tiền lệ `ams-w1-finish-123-done.md`). Pack W2 hoàn chỉnh được sinh bằng
CHÍNH các hàm của `--finish` (`_dwf_finish_support._finished()`: finish → derive_dispatch → widen_contracts → check_markers) trên draft + overlay + 3 fragment đã check-in; không sửa tay.
Khác bản `--finish` đầy đủ ở MỘT điểm có chủ ý: 10 workflow (`inc_07_1, 08_1, 10_1, 11_1, 14_1, 15_1, 15_2, 20_1, sr_03_1, sr_13_1`) đã lệch generator ngay trên `origin/ci` (#2075) nên giữ
nguyên chữ đang gửi; SR-23.1 / 23.2 / 23.3, cả 8 bảng, `deployment`, `intent_labels` bằng đúng generator (test F-9 của #2121 mở rộng cho 23.1, xanh). W1: các bảng từ khoá / fields / route và
`allowed_targets` sửa tay trong pack W1 hoàn chỉnh như tiền lệ #2084 / #2085 (pack W1 đã lệch generator trên ci).

## Đo (offline, `--noconftest`)

- Bộ `test_ams_2* + test_s3_w2_* + test_s1_w1_* + test_ams_log_trace* + test_check_pack_versions*` (1202 test): head 5 FAILED + 6 ERROR; clean `origin/ci` 5 FAILED + 6 ERROR — danh sách GIỐNG HỆT
  (`test_s1_w1_pack` ×3, `test_s1_w1_02_pic_evidence` ×1, `test_s3_w2_pack::finished_pack_is_the_draft_plus_the_overlay`; 6 ERROR cần PG).
- Test mới / sửa chạy trên pack của `origin/ci`: 102 đỏ (+2 ERROR PG như trên) — tức bắt đúng phần chênh.
- `check_pack_versions.py --base origin/ci`: exit 0.
- Đỏ khi gỡ — mỗi lần gỡ MỘT bản sửa, sinh lại pack bằng đường thật, khôi phục từng byte: 18/18 đỏ (dòng kết luận SR-23.1 · dòng `action` của bảng · mẫu `user` lệch · biểu thức `text` của 23.1 khác 23.2 / 23.3 ·
  Δ-F2 về danh sách cụm ×3 · Δ-F1 tắt nhánh nhãn ×3 · cột `finish_substitute` rỗng · hằng số bước 2 trong biểu thức ×3 · guard `s03f` bỏ `log_expired` · bỏ câu giờ hoàn tất khỏi ghi chú 23.1 ·
  đổi chữ T-4 · dòng cập nhật CTKM về chữ cũ · câu hoàn tất 23.3 về chữ cũ · một luật kết luận đọc cột khác · W1 trả 3 dòng từ khoá về SR-02.1 · bỏ route · bỏ `allowed_targets` · bỏ dòng fields).

## Chưa kiểm / giới hạn

- Chat thật qua ingress (định tuyến ý định bằng embedding), E2E CI, ảnh thật trên Jira: chưa chạy. `s03f` (chuyển Truy vết thao tác) chỉ chạy trên fake engine; một chuyển việc bị từ chối (quyền, đích chưa publish)
  làm hỏng đúng bước đó như mọi `workflow_handoff` (kết luận + chuyển W1-02 đã xong trước nó) — trạng thái lượt khi đó chưa đo trên EKS.
- `action` (T-3) đọc cả văn bản: một «tạo đơn» ở dòng khác cũng tính là mô tả hành động (nhận nhầm ⇒ AMS chặn ở thẻ duyệt).
- Δ-F3 (giá trị dòng kế có dạng «chữ…: …»; macro `{color}`) và Δ-F4 (dấu `[V]` cạnh `OrderStatus :2-9`): chỉ ghi, không làm.
- SR-02.1 chưa đổi cách ghi giờ hoàn tất cũ («hệ thống không lưu giờ hoàn tất riêng») — ngoài phạm vi; hiện có hai cách ghi (SR-02.1 vs 23.x / LT).
- `pack_from_template.py --check` với xlsx thật: không chạy được (không có workbook trên máy) — cần KhoiPD chạy.
