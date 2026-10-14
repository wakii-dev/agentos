# BRD — Theo dõi & giám sát giá bán lẻ theo kỳ (SAMPLE)

> **File mẫu ĐÃ ĐIỀN theo khung `BRD-template.md`** — mẫu cho quy trình **thu thập nhiều
> nguồn → làm sạch/gộp → tổng hợp → phát hiện bất thường → báo cáo** (khác pattern đối
> soát ở sample 1). Dữ liệu là **minh hoạ**.

---

## 1. Thông tin chung

| Trường | Nội dung |
|---|---|
| **Tên quy trình** | Tổng hợp & giám sát giá bán lẻ theo nhóm hàng |
| **BU / Phòng ban** | Kinh doanh – Ngành hàng |
| **Người viết / liên hệ** | Trần Thị B — b.tt@congty.vn |
| **Ngày / Phiên bản** | 2026-07-13 / v1 |
| **Lĩnh vực (domain)** | ops (vận hành) / kinh doanh |
| **Mức độ ưu tiên** | Trung bình |

---

## 2. Mục tiêu & Bối cảnh

**Mục tiêu (1 câu):**
Định kỳ tổng hợp giá sản phẩm từ nhiều nguồn, so với giá nền và kỳ trước, **phát hiện SKU
có giá bất thường** trước khi công bố giá ra thị trường.

**Bối cảnh:**
Giá đến từ nhiều nguồn (hệ thống bán hàng, sàn TMĐT) với định dạng khác nhau và hay "bẩn".
Nhân viên ngành hàng đang gộp tay trên Excel, khó phát hiện SKU tăng/giảm bất thường kịp
thời. Cần đội tác tử tự gộp, chuẩn hoá, tổng hợp theo nhóm hàng và cảnh báo bất thường.

---

## 3. Nguồn dữ liệu (`sources`)

| # | Tên nguồn | Vai trò | Loại | Cách lấy dữ liệu | Đăng nhập | Cột / trường chính |
|---|---|---|---|---|---|---|
| S1 | Bảng giá POS (hệ thống bán hàng) | đầu vào | file (CSV) | Export/upload theo kỳ | — | `SKU`, `tên`, `nhóm hàng`, `tiền tệ`, `giá`, `kỳ` |
| S2 | Giá sàn TMĐT | đầu vào | file (CSV) | Upload (thu thập từ sàn) | — | `SKU`, `giá`, `tiền tệ` (có dòng USD) |
| S3 | Bảng giá nền (baseline) | đầu vào | file (CSV) | Upload | — | `SKU`, `giá nền` (kỳ trước đã chốt) |
| S4 | Tổng hợp kỳ trước | đầu vào | file (CSV) | Upload | — | `nhóm hàng`, `giá TB kỳ trước` |
| S5 | Báo cáo giám sát giá | **đầu ra** | file (Excel) | Do hệ thống tạo | — | (xem Mục 6) |

**Ghi chú:** S1 và S2 mỗi file có **1 dòng trống ở cuối** (dòng xuất file) cần bỏ; S2 có
một số dòng giá theo **USD** và có **1 SKU trùng** với S1.

---

## 4. Các bước xử lý (`transforms`)

### 4a. Bảng các bước

| Bước | Nguồn dùng | Hành động | Điều kiện / Chi tiết | Kết quả bước | Quy tắc |
|---|---|---|---|---|---|
| B1 | S1, S2 | **Chuẩn hoá** | Bỏ dòng trống cuối file; ép `giá` về số | S1,S2 sạch | BR-01 |
| B2 | S1, S2 | **Gộp** | Nối 2 feed thành 1 luồng giá (cùng cấu trúc `SKU, giá, tiền tệ`) | Luồng giá gộp | — |
| B3 | (B2) | **Chuẩn hoá** | Quy đổi dòng `USD` → `VND` theo tỷ giá cố định | Luồng giá đồng tiền VND | BR-02 |
| B4 | (B3) | **Khử trùng** | SKU xuất hiện ở cả 2 feed → giữ 1 bản (ưu tiên POS) | Luồng giá không trùng | BR-03 |
| B5 | (B4) | **Tổng hợp** | Group theo `nhóm hàng`: `giá TB`, `đếm SKU`, `min`, `max` | Tổng hợp nhóm hàng | — |
| B6 | (B4), S3 | **Đối chiếu** | Ghép giá hiện tại với `giá nền` theo `SKU` (left join) | Bảng giá vs nền | — |
| B7 | (B6) | **Phát hiện** | Cảnh báo SKU có giá vượt `giá nền` quá **20%** | Danh sách SKU bất thường | BR-04 |
| B8 | (B5), S4 | **Tính cột** | `%biến động` = (giá TB nhóm − giá TB kỳ trước) / giá TB kỳ trước | Bảng biến động nhóm | — |

**Khoá ghép:** B6 ghép theo `SKU` (giá hiện tại ↔ `giá nền`); B8 ghép theo `nhóm hàng`
(hiện tại ↔ kỳ trước).

---

## 5. Quy tắc nghiệp vụ (`business_rules`)

| Mã | Điều kiện | Hành động | Ưu tiên |
|---|---|---|---|
| BR-01 | Dòng trống / thiếu `giá` hoặc `SKU` | Loại khỏi xử lý | 1 |
| BR-02 | `tiền tệ` = USD | Quy đổi sang VND theo tỷ giá cố định (khai ở Mục 7) | 1 |
| BR-03 | Cùng `SKU` xuất hiện ở cả POS và sàn | Giữ 1 bản, ưu tiên giá POS | 2 |
| BR-04 | Giá SKU vượt `giá nền` > 20% (tăng hoặc giảm) | Đưa vào danh sách bất thường, chuyển review | 3 |

---

## 6. Kết quả đầu ra (`output`)

**Tên & định dạng:** `BaoCao_GiamSatGia_YYYYMMDD.xlsx` (Excel, 2 sheet)

**Sheet "Theo nhóm hàng":**

| Cột | Tên cột | Cách tính |
|---|---|---|
| A | `Nhom_Hang` | Khoá group |
| B | `Gia_TB` | AVG `giá` theo nhóm (sau khử trùng, đã quy VND) |
| C | `So_SKU` | COUNT SKU trong nhóm |
| D | `Min_Gia` / `Max_Gia` | MIN / MAX giá trong nhóm |
| E | `Bien_Dong_%` | (Gia_TB − giá TB kỳ trước) / giá TB kỳ trước × 100 |

**Sheet "SKU bất thường":**

| Cột | Tên cột | Cách tính |
|---|---|---|
| A | `SKU` | SKU bị cảnh báo |
| B | `Gia_Hien_Tai` / `Gia_Nen` | giá hiện tại (VND) / giá nền |
| C | `Lech_%` | (Gia_Hien_Tai − Gia_Nen) / Gia_Nen × 100 |
| D | `Huong` | "Tăng" / "Giảm" |

---

## 7. Ngưỡng & Phân loại

| Tên ngưỡng | Giá trị | Áp dụng cho |
|---|---|---|
| Ngưỡng bất thường | Lệch giá nền > **20%** | cột `Lech_%` |
| Tỷ giá quy đổi USD→VND | **25.000 VND/USD** (cố định) | bước B3 |

> Tỷ giá để **cố định** cho kết quả ổn định; khi cần đổi thì cập nhật trong BRD, không lấy
> "tỷ giá trong ngày".

---

## 8. Phê duyệt & Thông báo (`human_gates`)

| Ai duyệt | Khi nào | Việc cần làm | Nếu từ chối |
|---|---|---|---|
| Quản lý ngành hàng | Sau khi tổng hợp xong mỗi kỳ | Xem báo cáo + danh sách bất thường, duyệt trước khi công bố | Ghi chú SKU cần xem lại, chạy lại |

**Thông báo qua:** FPT Chat (nhóm Ngành hàng), đính kèm báo cáo Excel.

---

## 9. Lịch chạy (`schedule`)

| Trường | Nội dung |
|---|---|
| **Tần suất** | Hằng tuần |
| **Thời điểm** | 9:00 sáng Thứ 2 |
| **Quy tắc ngày tương đối** | Lấy dữ liệu **tuần trước** (kỳ liền trước); so với **kỳ trước đó** cho `%biến động` |

---

## 10. Ràng buộc & Phi chức năng

- **Ổn định:** tỷ giá + ngưỡng 20% là hằng số; không dùng ngẫu nhiên/giờ hệ thống.
- **PII:** dữ liệu là giá + mã SKU, **không có thông tin cá nhân**.
- **Xử lý lỗi:** thiếu 1 file nguồn → dừng và báo nhóm Ngành hàng, không tạo báo cáo thiếu nguồn.
- **Khối lượng:** ~5.000–20.000 SKU/kỳ.

---

## 11. Câu hỏi mở / Giả định

- Giá sàn TMĐT thu thập tự động (agent trình duyệt) hay ngành hàng upload file? (v1 giả định
  upload; nếu tự thu thập cần cung cấp danh sách sàn + cách đăng nhập.)
- Ngưỡng 20% áp dụng chung mọi nhóm hàng hay khác nhau theo nhóm?
- Có cần tách cảnh báo "tăng" và "giảm" thành 2 danh sách riêng không?

---

## 12. Bảng kiểm trước khi gửi

- [x] Mục tiêu 1 câu.
- [x] Nhiều nguồn đầu vào (4) + 1 đầu ra.
- [x] Mỗi nguồn có cách lấy dữ liệu (không có cổng cần đăng nhập ở v1).
- [x] Các bước dùng đúng động từ (Chuẩn hoá/Gộp/Khử trùng/Tổng hợp/Đối chiếu/Phát hiện/Tính cột).
- [x] Khoá ghép rõ (SKU cho giá-vs-nền; nhóm hàng cho biến động kỳ).
- [x] BR-01…BR-04 + bước tham chiếu.
- [x] Bảng cột kết quả (2 sheet) + cách tính.
- [x] Ngưỡng cố định (20%, tỷ giá).
- [x] Ai duyệt + kênh thông báo.
- [x] Lịch chạy + quy tắc kỳ tương đối.
- [x] Retry/PII đã nêu.
- [x] Điểm chưa chắc → Câu hỏi mở.

---

### (Tuỳ chọn) Dữ liệu mẫu để chạy thử ngay

| Nguồn | File mẫu | Ghi chú |
|---|---|---|
| S1 POS | `pos_mau.csv` | có dòng trống cuối, vài nhóm hàng |
| S2 Sàn | `san_mau.csv` | có dòng USD + 1 SKU trùng S1 |
| S3 Baseline | `baseline_mau.csv` | giá nền theo SKU |
| S4 Kỳ trước | `ky_truoc_mau.csv` | giá TB nhóm kỳ trước |
| Kết quả kỳ vọng | `ket_qua_ky_vong.xlsx` | 2 sheet như Mục 6, vài dòng đại diện |
