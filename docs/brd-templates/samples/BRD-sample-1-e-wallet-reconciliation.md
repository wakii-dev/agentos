# BRD — Đối soát doanh thu ví điện tử hằng ngày (SAMPLE)

> **Đây là file mẫu ĐÃ ĐIỀN theo khung `BRD-template.md`** — mẫu cho quy trình **đối soát
> 2 nguồn**. BU có thể copy file này rồi sửa theo nghiệp vụ thật. (Dữ liệu/cổng trong
> file là **minh hoạ**, không phải hệ thống thật.)

---

## 1. Thông tin chung

| Trường | Nội dung |
|---|---|
| **Tên quy trình** | Đối soát doanh thu ví điện tử giữa Cổng thanh toán và Sổ quỹ nội bộ |
| **BU / Phòng ban** | Kế toán – Tài chính |
| **Người viết / liên hệ** | Nguyễn Văn A — a.nv@congty.vn |
| **Ngày / Phiên bản** | 2026-07-13 / v1 |
| **Lĩnh vực (domain)** | finance (tài chính) |
| **Mức độ ưu tiên** | Cao |

---

## 2. Mục tiêu & Bối cảnh

**Mục tiêu (1 câu):**
Mỗi sáng, đối chiếu doanh thu ví điện tử của ngày hôm trước giữa **Cổng thanh toán** và
**Sổ quỹ nội bộ**, lập báo cáo chênh lệch theo từng mã đối soát và cảnh báo các khoản lệch
cho kế toán.

**Bối cảnh:**
Hiện kế toán tải thủ công 2 file mỗi sáng, dùng Excel VLOOKUP để dò từng mã — mất ~2 giờ,
dễ sót và sai khi khối lượng lớn. Cần một đội tác tử tự lấy dữ liệu, đối soát và lập báo
cáo chênh lệch tự động, người chỉ việc duyệt kết quả.

---

## 3. Nguồn dữ liệu (`sources`)

| # | Tên nguồn | Vai trò | Loại | Cách lấy dữ liệu | Đăng nhập (nếu cổng) | Cột / trường dữ liệu chính |
|---|---|---|---|---|---|---|
| S1 | Cổng thanh toán ví điện tử | đầu vào | portal (web) | Đăng nhập, lọc ngày, tải file `.xlsx` | user + mật khẩu + **OTP** | `mã giao dịch`, `số tiền`, `ngày GD`, `trạng thái`, `hình thức` |
| S2 | Sổ quỹ nội bộ (Báo cáo quỹ) | đầu vào | file (CSV) | Upload thủ công (hoặc export theo kỳ) | — | `mã đối soát`, `số tiền thu-chi`, `ngày`, `hình thức thanh toán`, `diễn giải`, `số RSA` |
| S3 | Báo cáo đối soát | **đầu ra** | file (Excel) | Do hệ thống tạo | — | (xem Mục 6) |

**Ghi chú nguồn:**
- **S1 là cổng web, không có API** → dùng tự động hoá trình duyệt: đăng nhập (có OTP), vào
  màn hình giao dịch, lọc ngày = D-1, bấm "Xuất Excel", tải file. (Sẽ ghi thao tác 1 lần
  để hệ thống phát lại mỗi ngày.)
- **S2** xuất tay từ hệ thống kế toán ra CSV rồi upload; sau này có thể tự export theo kỳ.

---

## 4. Các bước xử lý (`transforms`)

### 4a. Bảng các bước

| Bước | Nguồn dùng | Hành động | Điều kiện / Chi tiết | Kết quả bước | Quy tắc |
|---|---|---|---|---|---|
| B1 | S1 | **Lọc** | Giữ dòng có `mã giao dịch` ≠ rỗng **và** `ngày GD` = D-1 | S1 đã lọc | BR-01, BR-02, BR-03 |
| B2 | S2 | **Lọc** | Giữ dòng `hình thức thanh toán` = "Ví điện tử"; **và** dòng "Chuyển khoản" mà `diễn giải` chứa "Zalopay" (coi là ví điện tử) | S2 đã lọc | BR-04 |
| B3 | S1, S2 | **Chuẩn hoá** | Cắt khoảng trắng + viết hoa khoá `mã giao dịch` / `mã đối soát`; ép `số tiền` về số | S1,S2 sạch | — |
| B4 | S1, S2 | **Đối chiếu (reconcile)** | **Full outer join** theo khoá: `mã giao dịch` (S1) = `mã đối soát` (S2); bỏ trùng sau join | Bảng đối chiếu | BR-05 |
| B5 | (B4) | **Tổng hợp** | SUM `số tiền` mỗi nguồn, **group theo** mã đối soát | Có `Thu_Cong`, `Thu_So_Quy` | — |
| B6 | (B5) | **Tính cột** | `ChenhLech = Thu_Cong − Thu_So_Quy` | Có cột chênh lệch | — |
| B7 | (B6) | **Phát hiện** | Gắn phân loại: chỉ có 1 bên → "Thiếu"; có 2 bên & ChenhLech≠0 → "Chênh lệch tiền"; =0 → "Khớp" | Bảng có phân loại | BR-06, BR-07, BR-08 |

**Khoá đối chiếu:** `mã giao dịch` (S1) ↔ `mã đối soát` (S2). Kiểu ghép: **full outer** (giữ
cả các mã chỉ có ở 1 bên để phát hiện thiếu).

---

## 5. Quy tắc nghiệp vụ (`business_rules`)

| Mã | Điều kiện | Hành động | Ưu tiên |
|---|---|---|---|
| BR-01 | Hôm nay là Thứ 2 | Lấy dữ liệu từ D-3 đến D-1 (bù T7, CN) | 1 |
| BR-02 | Ngày thường (Thứ 3–CN) | Lấy dữ liệu D-1 | 1 |
| BR-03 | `mã giao dịch` rỗng | Loại khỏi đối soát | 2 |
| BR-04 | Chuyển khoản + diễn giải chứa "Zalopay" | Xem như "Ví điện tử" | 2 |
| BR-05 | Khoá khớp cả 2 nguồn | Ghép thành 1 dòng đối soát | 2 |
| BR-06 | Chỉ có ở Cổng, không có ở Sổ quỹ | Phân loại "Không có trên Sổ quỹ, có trên Cổng" | 3 |
| BR-07 | Chỉ có ở Sổ quỹ, không có ở Cổng | Phân loại "Có trên Sổ quỹ, không có trên Cổng" | 3 |
| BR-08 | Có cả 2 bên nhưng ChenhLech ≠ 0 | Phân loại "Chênh lệch tiền", chuyển kiểm tra | 3 |
| BR-09 | Tổng chênh lệch trong ngày > 1.000.000 đồng | Escalate lên Giám đốc Tài chính | 4 |

---

## 6. Kết quả đầu ra (`output`)

**Tên & định dạng:** `BaoCao_DoiSoat_ViDienTu_YYYYMMDD.xlsx` (Excel)

| Cột | Tên cột | Cách tính / nguồn gốc |
|---|---|---|
| A | `Ma_Doi_soat` | Khoá ghép 2 nguồn (full outer join), bỏ trùng |
| B | `So_RSA` | Ưu tiên lấy `số RSA` từ Sổ quỹ; nếu rỗng → lấy `order code` từ Cổng |
| C | `Thu_Cong` | SUM `số tiền` của Cổng thanh toán, group theo `Ma_Doi_soat` |
| D | `Thu_So_Quy` | SUM `số tiền thu-chi` của Sổ quỹ, group theo `Ma_Doi_soat` |
| E | `ChenhLech` | = `Thu_Cong` − `Thu_So_Quy` (=0 → khớp; ≠0 → cần kiểm tra) |
| F | `Phan_Loai` | 1 trong: "Khớp" · "Không có trên Sổ quỹ, có trên Cổng" · "Có trên Sổ quỹ, không có trên Cổng" · "Chênh lệch tiền" |

**Kèm theo:** dòng tổng cuối (tổng `Thu_Cong`, `Thu_So_Quy`, `ChenhLech`) + sheet "Cảnh báo"
liệt kê các dòng `Phan_Loai` ≠ "Khớp".

---

## 7. Ngưỡng & Phân loại

| Tên ngưỡng | Giá trị | Áp dụng cho |
|---|---|---|
| Ngưỡng chênh lệch cần kiểm tra | ≠ 0 đồng | cột `ChenhLech` |
| Ngưỡng escalate CFO | > 1.000.000 đồng | tổng `ChenhLech` trong ngày |
| Nhãn phân loại | Khớp / Thiếu (2 chiều) / Chênh lệch tiền | cột `Phan_Loai` |

---

## 8. Phê duyệt & Thông báo (`human_gates`)

| Ai duyệt | Khi nào | Việc cần làm | Nếu từ chối |
|---|---|---|---|
| Kế toán trưởng | Sau khi đối soát xong mỗi sáng | Xem báo cáo, duyệt hoặc yêu cầu chạy lại | Ghi lý do, chạy lại |
| Giám đốc Tài chính (CFO) | Khi tổng chênh lệch > 1.000.000 đồng (BR-09) | Duyệt báo cáo escalate, yêu cầu điều tra | Yêu cầu điều tra khoản lệch |

**Thông báo qua:** FPT Chat (nhóm Kế toán) + email cho Kế toán trưởng. Đính kèm file báo cáo.

---

## 9. Lịch chạy (`schedule`)

| Trường | Nội dung |
|---|---|
| **Tần suất** | Hằng ngày |
| **Thời điểm** | 8:00 sáng |
| **Quy tắc ngày tương đối** | Mặc định lấy **D-1**; nếu hôm nay Thứ 2 thì lấy **D-3 → D-1** (bù cuối tuần) |

---

## 10. Ràng buộc & Phi chức năng

- **Ổn định:** ngưỡng escalate là hằng số 1.000.000 đồng; không phụ thuộc giờ chạy.
- **PII:** file có `mã giao dịch`/`số RSA` (không phải thông tin cá nhân); không có tên/CMND
  khách hàng. Nếu về sau có, sẽ đánh dấu cột PII.
- **Xử lý lỗi:** nếu đăng nhập Cổng lỗi/OTP timeout → thử lại tối đa 3 lần rồi báo lỗi cho
  nhóm Kế toán, không tạo báo cáo dở.
- **Khối lượng:** ~3.000–8.000 giao dịch/ngày.

---

## 11. Câu hỏi mở / Giả định

- OTP của Cổng gửi qua SMS hay app? (ảnh hưởng cách agent lấy OTP — cần xác nhận với IT.)
- "Số RSA" ở Sổ quỹ có luôn điền không, hay thường trống? (quyết định mức độ dùng fallback.)
- Có cần lưu lịch sử báo cáo các ngày để tra cứu sau không?

---

## 12. Bảng kiểm trước khi gửi

- [x] Mục tiêu 1 câu rõ ràng.
- [x] ≥2 nguồn (đối soát) + 1 đầu ra.
- [x] Mỗi nguồn có cách lấy; Cổng có cách đăng nhập (user+mật khẩu+OTP).
- [x] Các bước dùng đúng động từ (Lọc/Chuẩn hoá/Đối chiếu/Tổng hợp/Tính cột/Phát hiện).
- [x] Khoá đối chiếu rõ (`mã giao dịch` ↔ `mã đối soát`, full outer).
- [x] BR-01…BR-09 đầy đủ; các bước tham chiếu quy tắc.
- [x] Bảng 6 cột kết quả + cách tính.
- [x] Ngưỡng cố định + ngưỡng escalate.
- [x] Ai duyệt + khi nào + kênh thông báo.
- [x] Lịch chạy + quy tắc ngày tương đối (D-1 / Thứ 2 D-3→D-1).
- [x] Retry + PII đã nêu.
- [x] Điểm chưa chắc đưa vào Câu hỏi mở.

---

### (Tuỳ chọn) Dữ liệu mẫu để chạy thử ngay

| Nguồn | File mẫu | Ghi chú |
|---|---|---|
| S1 Cổng | `cong_mau.xlsx` | 8 dòng: có ca khớp, ca chỉ-Cổng, ca lệch tiền |
| S2 Sổ quỹ | `so_quy_mau.csv` | 8 dòng: có ca chỉ-Sổ-quỹ, ca Zalopay-chuyển-khoản |
| Kết quả kỳ vọng | `ket_qua_ky_vong.xlsx` | 6 cột Mục 6, cho ~6 dòng đại diện |
