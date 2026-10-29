# run-form-options-datepicker — Stage 3 · T-8 (R-7) · Hướng dẫn người dùng VN/EN — done

> Spec: docs/specs/run-form-options-datepicker.html (R-1…R-5, R-7). Chỉ sửa 2 file guide; không commit, không chạy docker/kind.
> Hành vi đối chiếu từ code: `TypedRunField.tsx` ("Đang lấy danh sách…", "Thử lại", "— Chọn —"), `WorkflowRun.tsx` (`optionsBlocking` khoá nút Chạy, `inputTypeLabel` làm hint ô), `DatePicker.tsx` + `datePickerModel.ts` (aria-label "Mở lịch", placeholder dd/mm/yyyy, ←→/↑↓/PageUp/PageDown/Home/End/Enter/Esc, min/max), `lib/labels.ts::inputTypeLabel` (12 nhãn + fallback "Dữ liệu"), `WorkflowStructure.tsx` (h2 "Dữ liệu cần cung cấp khi chạy", " · Bắt buộc"/" · Không bắt buộc"), `apps/cowork/src/ui/FormCardView.tsx` (option `label · hint`, DatePicker dùng chung).

## docs/guide/user-guide.html (VN) — +13 dòng
| Vị trí | Mục | Thay đổi |
|---|---|---|
| L466–478 | **MỚI** `<h3 id="templates-run-source-options">` "Danh sách lấy từ hệ thống nguồn, lịch chọn ngày & nhãn kiểu dữ liệu" (ngay sau `#templates-typed-form`, trong section `#templates`) | 3 trạng thái ô có nguồn (đang nạp / danh sách chọn / lỗi + Thử lại + khoá Chạy, không nhập tay); ô ngày (dd/MM/yyyy, nút Mở lịch, gõ tay, phím tắt, áp dụng form chạy + thẻ chat + Cowork); trang chi tiết `/workflows/:id` mục "Dữ liệu cần cung cấp khi chạy" nhãn tiếng Việt; callout ví dụ "Xin nghỉ phép" (An Phép) + ghi rõ cơ chế chung |
| L1022 | `#cowork-leave-request` "Cowork · Xem và nộp đơn nghỉ phép" | thêm câu: Loại phép kèm số ngày tối đa; Từ/Đến ngày dùng lịch (link về mục mới) |
| L1791 | `#kb-chat-form` "Giao việc qua chat" | thêm 1 `<li>`: ô có danh sách từ hệ thống nguồn → select kèm ghi chú; ô ngày → lịch (link về mục mới) |

## docs/guide/agentops-user-guide.html (EN) — +13 dòng
| Vị trí | Mục | Thay đổi |
|---|---|---|
| L350–362 | **MỚI** `<h4 id="s5-source-options">` "Lists from the source system, date picker & data-type labels" (ngay sau `#s5-typed-form`, trong `#s5`) | cùng cấu trúc 3 bullet + đoạn date picker + đoạn detail-page labels + `blockquote.note` ví dụ leave request |
| L460 | `#cowork-leave-request` "Cowork · Check and submit leave requests" | thêm câu tương ứng bản VN (link `#s5-source-options`) |
| L525 | `#s6c-chat-form` "Asking for work in the chat" | thêm 1 `<li>` tương ứng bản VN |

## Kiểm
- `python3 -c "import html.parser…"` → `ok` cho cả 2 file.
- Anchor nội bộ mới: `#templates-run-source-options`, `#kb-chat-form` (VN); `#s5-source-options`, `#s6c-chat-form` (EN) — đều tồn tại đúng 1 lần.
- Không mermaid/ASCII, không external dep; dùng class sẵn có (`ol.steps`, `callout tip` ở VN; `ul`, `blockquote.note` ở EN). TOC không đổi (cả 2 file không liệt kê h3/h4 ở cấp này).
- `git diff --stat -- docs/guide/`: 2 files, +26/−2.

## Chưa làm / lưu ý
- Spec R-7 ghi "kèm ảnh/mô tả": chỉ có mô tả, KHÔNG có ảnh chụp (không chạy kind local theo quyết định B 2026-10-29). Nếu cần ảnh, chụp trên CI sau deploy rồi bổ sung.
- Chưa cập nhật spec §Tasks T-8 / tracker — thuộc phần đóng MR của orchestrator T-8.
