# hr-12-bhxh-decrease-resigned v2.3 — Stage 1 · Worker B done (T-22)

> Không commit, không push. Chỉ sửa 3 file HTML dưới đây + file handoff này. Không đụng pack / test / fixture (Worker A).

## Files
| File | Thay đổi |
|---|---|
| `docs/specs/hr-12-bhxh-decrease-resigned.html` | `<title>`/`<h1>` → "WF-HR-12a — Giảm BHXH do nghỉ việc". Changelog: dòng 2026-11-02 v2.3 ở đầu bảng. Requirements: R-15 ghi "Thay bởi R-21" (giữ nội dung cũ); R-17 thêm đoạn v2.3 (sheet "Mapping tỉnh" hai bảng cạnh nhau A–B / C trống / D–E, hai phép `replace_by_table` tỉnh rồi phường, bỏ qua dòng trống cả hai phía) + acceptance; R-19 thêm đoạn v2.3 (3 sheet + đủ tên cột, wardCode dạng chữ, sheet cũ không dùng) + acceptance; thêm R-21 (tra theo `wardCode`, câu lý do, `(trống)`), R-22 (bảng tỷ lệ thật, câu "Tỷ lệ đóng chưa xác định được"), R-23 (tên HR-12a, id giữ nguyên, 2.3.0). Design: mục mới "v2.3 — thay đổi (2026-11-02, B duyệt)" ngay trước "Bảng tham chiếu (dữ liệu pack)" — bảng 3 sheet, bảng cột/bước v2.2 → v2.3 (s02m, s02j, s02t, s03, s04, s05, s06, s06b, s07, AB, tên/version, input), ghi chú mock wardCode. Autonomous Decisions: 4 mục v2.3 ở đầu danh sách (tiêu đề `Vùng BHXH` đã đổi trong file chuẩn; `replace_by_table` bỏ qua dòng trống cả 2 phía; `(trống)`; `bhxh_mapping` còn synthetic tới T-17). Tasks: T-21 (Worker A) + T-22 (spec + hướng dẫn), cả hai 🔄. Verification: dòng R-21, R-22, R-23. Open Questions: đóng OQ-1, OQ-2, OQ-15, OQ-16 (ghi "Đóng 2026-11-02 (v2.3)" vào cột Decision, giữ quyết định cũ); thêm OQ-17 (wardCode `90105`, hỏi Inside + HR). Reviewer Log: không đổi (diff đoạn từ `REVIEWER LOG` tới cuối file với HEAD = rỗng). |
| `docs/guide/user-guide.html` (`#workflow-stored-data-file`) | Viết lại callout: tên "HR-12a - Giảm BHXH do nghỉ việc"; 3 sheet mới + tên cột (Mã Vùng BHXH / Chức danh / Mapping tỉnh hai bảng); tra theo mã phường cho FO + BO; lý do AJ "Không tra được mã phường … trong bảng vùng bảo hiểm" (`(trống)`), luật tỷ lệ 32PT/05PT/5PT + "Tỷ lệ đóng chưa xác định được"; so dạng chữ (giữ cột wardCode dạng chữ); dừng khi thiếu sheet/cột/trùng mã; dòng chỉ điền một ô của cặp ⇒ dừng; file kiểu cũ không dùng được; chỉ chạy tay. |
| `docs/guide/agentops-user-guide.html` (`#s5-stored-data-file`) | Bản EN cùng nội dung, cùng thứ tự đoạn và cùng các ý như bản VN. |

## Điểm Worker A / orchestrator cần khớp
- Hướng dẫn gọi ô input là **"File quy đổi BHXH"** (không ghi phần trong ngoặc của label), vì lúc viết pack chưa đổi label (`"File quy đổi BHXH (mã kho, chức danh, tỉnh/phường)"`). Nếu label mới của Worker A bắt đầu khác "File quy đổi BHXH" thì sửa 2 hướng dẫn.
- Câu lý do trong spec/hướng dẫn đúng như OWNER DECISIONS: `Không tra được mã phường <wardCode> trong bảng vùng bảo hiểm`, `(trống)`, `Tỷ lệ đóng chưa xác định được`.
- Hướng dẫn nói "dòng chỉ điền một ô của cặp ⇒ dừng báo lỗi" (theo quyết định: một bên trống vẫn lỗi như cũ).
- Tên bước trong §Design là "gợi ý" (`s02m_ward_region_table`, `s03_ward_region`); nếu A đặt tên khác thì không sai spec.

## EXIT GATE (đã chạy trong WORKING DIR)
```
$ python -c "import html.parser,sys;[...feed(...) for f in sys.argv[1:]]" <3 file>   → parse ok
$ grep -c "R-21\|R-22\|R-23\|OQ-17\|T-21\|T-22" docs/specs/hr-12-bhxh-decrease-resigned.html → 27
  (R-21 16 · R-22 7 · R-23 6 · OQ-17 4 · T-21 3 · T-22 3)
$ bash scripts/secret-scan.sh <3 file> → BLOCK=0 WARN=0 INFO=0 CLEAN
```
Thêm: kiểm cân thẻ (stack parser) trên cả 3 file: 0 thẻ lệch, 0 thẻ chưa đóng. Grep 2 hướng dẫn: không còn tên cũ "Báo giảm BHXH do nghỉ việc" / "(D02-LT)".

## PII
Không có dữ liệu cá nhân. Mã duy nhất lấy từ dữ liệu thật là `wardCode` `90105` (OQ-17, do B nêu; là mã phường, không định danh người). Ví dụ trong hướng dẫn dùng mã giả `12345`, `99901`, `08974` (mẫu định dạng).
