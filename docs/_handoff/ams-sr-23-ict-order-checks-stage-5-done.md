# AMS SR-23 — Stage 5: SR-23.1 phần ticket (MR-B, #2126)

Spec: `docs/specs/ams-sr-23-ict-order-checks.html` (R-8, R-10, AD-16, T-7). Nguồn quyết định: `handoff/kiro-work/decisions-sr23-2026-11-15.md`
(D-2 / D-3 / D-5 / D-9, T-1…T-6) + `design-sr231.md` mục MR-B + `handoff/kiro-review/review-530-delta.md` (Δ-F1 / Δ-F2). Nền: `origin/ci` `8f8abe98`
(đã có !529 MR-A log trace 2.4.0 và !530 gapfix SR-23.2 1.2.6 / SR-23.3 1.0.7).

## Đã làm

| Việc | Chỗ | Version |
|---|---|---|
| Workflow mới `wf_ams_sr_23_1` (14 bước): đọc ticket mềm → cổng «đủ thông tin» → OMS → user theo bước + giờ hoàn tất thay thế → `order_read` / Bước 8 → ảnh PNG → W1-02 (chuyển việc DUY NHẤT; một dòng «Tra log: …» trong ghi chú, không chuyển sang Truy vết thao tác — xem «Phần chênh sau review-533») | `authoring/fragments/wf_ams_sr_23_1.json` | 1.0.1 (1.0.0 = lần đẩy đầu của nhánh, chưa có trên ci; xem dưới) |
| Dòng SR-23.1 ở bảng dùng chung: `ams_w2_conclusions` (`order_read` → ICT1, assignee rỗng), `ams_ticket_required_fields` (`action`, `user`, `goal`) | overlay W2 | 1.15.0 / 1.3.0 |
| D-9 / T-5: cột `finish_substitute` của `ams_oms_employee_steps`; `s01c_step_people` thêm `finish_named` + `is_finish`; bước kiểm dựng «Giờ hoàn tất (thay thế: giờ … — OMS không lưu giờ hoàn tất)» | overlay + 3 fragment | bảng 1.1.0; SR-23.2 1.3.0; SR-23.3 1.1.0 |
| SR-23.2: «Giờ cập nhật cơ cấu: chưa có — hiện giờ tạo CTKM + user cập nhật» | fragment SR-23.2 | 1.3.0 |
| Δ-F2: lời kết thư chỉ tính khi CẢ dòng kế là lời kết (một mẫu neo cuối dòng, không thêm cụm); Δ-F1: ca ghim «dòng kế là nhãn ⇒ không nối» | biểu thức `text` của `s00b` ×3 | cùng version trên |
| W1: route SR-23.1 → `wf_ams_sr_23_1`; fields FADS · SR-23.1 `monitor_only`; `allowed_targets` của `s07c_action`; 3 dòng từ khoá FADS SR-02.1 → SR-23.1 (T-2) | pack W1 + draft route | routes 1.6.0, fields 1.10.0, keywords 1.6.0, W1-01 1.35.0 |
| Golden `wf_ams_sr_23_1` (19 ca) + `_broken`; golden 23.2 / 23.3 ghim lại chữ D-9 (240 khoá `expect.decisions` đổi = 173 + 67, tức 265 giá trị lá = 198 + 67 khi trải mảng / bảng lồng; 0 ngoài dự kiến) + 25 khoá `finish_*` mới (15 + 10); `pack_goldens.json`; `docs/integrations/mcp-*` sinh lại (77 → 78 workflow) | fixtures, scripts, docs | — |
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

- Chat thật qua ingress (định tuyến ý định bằng embedding), E2E CI, ảnh thật trên Jira: chưa chạy. Bản đầu có `s03f` (chuyển Truy vết thao tác): đã BỎ sau rà !533 (xem dưới) vì một chuyển việc bị từ chối làm lượt `failed`.
- `action` (T-3) đọc cả văn bản: một «tạo đơn» ở dòng khác cũng tính là mô tả hành động (nhận nhầm ⇒ AMS chặn ở thẻ duyệt).
- Δ-F3 (giá trị dòng kế có dạng «chữ…: …»; macro `{color}`) và Δ-F4 (dấu `[V]` cạnh `OrderStatus :2-9`): chỉ ghi, không làm.
- SR-02.1 chưa đổi cách ghi giờ hoàn tất cũ («hệ thống không lưu giờ hoàn tất riêng») — ngoài phạm vi; hiện có hai cách ghi (SR-02.1 vs 23.x / LT).
- `pack_from_template.py --check` với xlsx thật: không chạy được (không có workbook trên máy) — cần KhoiPD chạy.

## Phần chênh sau review-533 (#2126, KHÔNG MERGE ĐƯỢC → sửa F-1 / F-2 / F-5 / F-7; quyết định T-7 phương án A)

| # | Gốc (đã chứng minh trong `review-533.md`) | Sửa (một chỗ) | Đỏ khi gỡ |
|---|---|---|---|
| F-1 | Engine không có handoff mềm: `s03f` bị đích từ chối (credential Log Center, LT chưa `published`, roster) ⇒ `set_run_status failed` (trái D-2) ⇒ W1-01 chuyển lại ⇒ thẻ W1-02 lặp; câu «đã chuyển tra log» tính trước khi chuyển nên sai | Bỏ `s03f_log_trace_handoff` và trạng thái «đã chuyển tra log»; còn `s03e` là chuyển việc duy nhất. Ghi chú một dòng `Tra log: …`: «log đã hết hạn lưu (…)» · «không tra log — chưa đọc được đơn» · «dùng Truy vết thao tác nếu cần». Đưa lại sau #2127 | `test_f1_no_hand_off_step_but_s03e_and_no_way_to_the_log_worker`, `test_f1_no_sentence_of_any_ticket_note_claims_a_hand_over_that_did_not_happen`, `test_t4_*` |
| F-2 | `s01e` đọc `date_from` / `date_to` (ngày kiểm tra tin PTT của W1-01) làm khoảng log và hạn lưu: hai nguồn cho một sự thật | Hạn lưu tính từ giờ tạo đơn OMS; `s01e` không còn đọc hai khoá; vẫn khai (W1-01 đẩy đủ 44 khoá), nhãn «PTT», ghi «KHÔNG phải khoảng xem log — quy trình này không dùng»; bỏ `window_given`, `as_of_text` | `test_f2_…`, ca golden `i_ptt_check_dates_are_not_the_log_window` |
| F-5 | Đường ghi thứ hai khi `log_trace_mode` của LT chuyển `live` | Tự hết sau F-1 (không còn đường tới LT) | cùng test F-1 (không `wf_ams_log_trace` ở bất kỳ chỗ nào của workflow; không `window_*`, `requester_claim`) |
| F-7 | Báo cáo ghi «240 trường» không nêu đơn vị | Đo lại (`git show origin/ci` so với head, chỉ `expect.decisions`): 23.2 = 173 khoá đổi (198 giá trị lá) + 15 mới; 23.3 = 67 (67) + 10 mới ⇒ **240 khoá / 265 lá đổi, 25 khoá `finish_*` mới**; cấu hình ca và phần ngoài `decisions`: 0 khác biệt; `golden_config` chỉ khác `_comment` | — (số liệu) |

Không làm (ghi note vào #2126): F-3 (danh sách động từ «xóa / cập nhật / thanh toán» của `action` chờ AMS), F-4 (cảm ơn kèm người nhận ⇒ «đủ», phía an toàn), F-6 (mô tả `wf_ams_sr_02_1` gọi Truy vết thao tác là «SR-23.1» — thuộc MR SR-02.1).

Version: `wf_ams_sr_23_1` 1.0.0 → **1.0.1**. Brief nói «vẫn 1.0.0 nếu chưa có trên ci», nhưng gate [I] của `.githooks/pre-commit` (`check_pack_versions.py` so với HEAD) từ chối đổi định nghĩa dưới cùng version với commit trước của nhánh và không có lối tắt (không `--no-verify`); 1.0.0 chưa bao giờ có trên `origin/ci` nên 1.0.1 không lệch gì (`--base origin/ci` exit 0).

Giữ lại có chủ ý: bước `s01d_expected_events` (không còn bước dùng; tiêu đề ghi rõ «CHƯA có bước dùng… #2127») và hai cột `process_step` / `ts` của `s01c` — bước chuyển Truy vết thao tác sẽ cần lại, một chỗ.
