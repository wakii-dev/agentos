# hr-16-work-assignment-decision — Stage 1 agent E (T-5) done

- Files tạo: `services/tests/fixtures/workflow_golden/files/qdpc-tttc-marked-template.docx`, `…/files/hr16-qdpc-mapping.xlsx` (chép nguyên byte từ `reports/HR-16/hr16-qdpc-mapping.xlsx`, `cmp` giống).
- Ô đơn (6 tên, 7 vị trí): `{{nam}}`×3 (số QĐ, ngày ký, năm), `{{ngay}}`, `{{thang}}`, `{{ten_dia_diem}}`, `{{dia_chi}}`, `{{hieu_luc}}`. Giữ tô vàng trên ô; chữ cố định ("ngày", "tháng", "năm", "Địa điểm kinh doanh") bỏ tô.
- Hàng lặp: đúng 1 hàng 3 ô `{{ho_ten}}` · `{{chuc_vu}}` · `{{cong_viec}}` (bảng 6 hàng → header + 1 hàng lặp).
- "Trung tâm tiêm chủng Long Châu" + số "06" thay bằng `{{ten_dia_diem}}` (đúng spec §Design); câu "Điều 1" chỉ còn "Địa điểm kinh doanh {{ten_dia_diem}}".
- Chỉ `word/document.xml` đổi; mọi part khác nguyên byte (kiểm bằng so sánh với bản HR); python-docx 1.2.0 mở được; không còn `{{` dở dang.
- Mapping: 4 sheet `Hướng dẫn`, `Cửa hàng` (262 dòng), `Chức danh` (12), `Mã shop trùng` (2 dòng + header).
- PII: mẫu chỉ có tên pháp nhân + TGĐ ký ("NGUYỄN BẠCH ĐIỆP", nội dung công khai của mẫu) + "Bà Nguyễn Bạch Điệp" ở dòng căn cứ bổ nhiệm (giữ nguyên, ngày 06/09/2023 không tô vàng); tên nhân sự trong bảng đã thành ô. Mapping: quét regex email/SĐT = 0 hit.
- Gate: script kiểm T-5 chạy tạm bằng python (không lưu vào repo) (6 ô đơn, 1 hàng lặp 3 ô, part khác = bản HR, 4 sheet 262+12) → xanh. `test_template_docx_marker.py` thuộc agent B, chưa chạy ở đây.
