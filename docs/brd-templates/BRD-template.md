# KHUNG BRD CHUẨN — Tài liệu Yêu cầu Nghiệp vụ (để AgentOps tự dựng đội tác tử)

> **Dành cho:** Bộ phận nghiệp vụ (BU) mô tả một quy trình muốn tự động hoá.
> **Mục đích:** Khi BU viết theo khung này rồi import vào màn hình **`teams/new`**, hệ
> thống AgentOps sẽ **phân tích (analyze) → tự dựng đội tác tử (team) → chạy thử → kích
> hoạt**. Viết càng đúng khung, đội dựng ra càng đúng, càng ít phải hỏi lại.
>
> **Cách hệ thống đọc tài liệu này:** mỗi mục dưới đây tương ứng 1 phần dữ liệu máy cần
> — Mục tiêu → `goal`; Nguồn dữ liệu → `sources`; Các bước xử lý → `transforms` (chuỗi
> thao tác); Quy tắc → `business_rules`; Kết quả → `output`; Phê duyệt → `human_gates`;
> Lịch chạy → `schedule`. Điền đủ = máy không phải "đoán".

---

## 0. Cách dùng khung này (đọc 1 phút)

1. **Copy file này**, đổi tên theo quy trình của bạn (ví dụ `BRD-e-wallet-reconciliation.md`).
2. **Điền vào từng mục.** Chỗ `«...»` là gợi ý điền — thay bằng nội dung thật của bạn.
   Xoá các dòng bắt đầu bằng `> 💡` (đó là hướng dẫn, không phải nội dung).
3. **Ưu tiên bảng.** Máy đọc bảng tốt hơn văn xuôi dài. Giữ mỗi ô ngắn gọn, rõ ràng.
4. **Không bịa.** Chỗ nào chưa biết → ghi vào **Mục 11 (Câu hỏi mở)** thay vì để trống
   hoặc đoán. Ô trống ở mục bắt buộc = máy sẽ hỏi lại (làm chậm việc dựng team).
5. **Chạy Bảng kiểm ở Mục 12** trước khi gửi. Đủ hết ô ✅ = input tốt, team dựng chuẩn.

> 💡 Tối thiểu một BRD cần: **1 câu Mục tiêu + ≥1 nguồn đầu vào + các bước xử lý + 1 kết
> quả đầu ra**. Nếu là **đối soát** thì cần **≥2 nguồn** và **khoá đối chiếu** (cột chung).

---

## 1. Thông tin chung

| Trường | Nội dung |
|---|---|
| **Tên quy trình** | «VD: Đối soát doanh thu ví điện tử hằng ngày» |
| **BU / Phòng ban** | «VD: Kế toán – Tài chính» |
| **Người viết / liên hệ** | «Tên + email» |
| **Ngày / Phiên bản** | «2026-07-13 / v1» |
| **Lĩnh vực (domain)** | «finance (tài chính) / hr (nhân sự) / ops (vận hành) / khác» |
| **Mức độ ưu tiên** | «Cao / Trung bình / Thấp» |

> 💡 "Lĩnh vực" giúp máy chọn đúng bộ quy tắc + nhân sự mẫu. Dùng đúng từ khoá nghiệp vụ
> trong toàn tài liệu (đối soát, hoá đơn, tồn kho, lương…) để máy nhận diện chính xác.

---

## 2. Mục tiêu & Bối cảnh

**Mục tiêu (1 câu — máy dùng làm `goal`):**
> «VD: Mỗi sáng đối chiếu doanh thu ví điện tử giữa cổng thanh toán và sổ quỹ nội bộ,
> lập báo cáo chênh lệch và cảnh báo các khoản lệch cho kế toán.»

**Bối cảnh (2–5 câu — vì sao cần, đang làm thủ công thế nào, đau ở đâu):**
> «...»

---

## 3. Nguồn dữ liệu (`sources`) — BẮT BUỘC

> 💡 Liệt kê **mọi** nguồn quy trình **đọc vào** (input) và **mọi** kết quả **tạo ra**
> (output). Với mỗi nguồn, nói rõ **lấy bằng cách nào** — đây là phần máy hay phải hỏi
> lại nhất.

| # | Tên nguồn | Vai trò | Loại | Cách lấy dữ liệu | Đăng nhập (nếu cổng) | Cột / trường dữ liệu chính |
|---|---|---|---|---|---|---|
| S1 | «Cổng thanh toán XYZ» | đầu vào | portal (web) | Đăng nhập tải file | user+mật khẩu / OTP / SSO | «mã GD, số tiền, ngày, trạng thái» |
| S2 | «Sổ quỹ nội bộ» | đầu vào | file (Excel/CSV) | Upload thủ công | — | «mã đối soát, số tiền thu-chi, ngày» |
| S3 | «API doanh thu» | đầu vào | API | REST endpoint | API key / token | «order_id, amount, ts» |
| S4 | «Báo cáo chênh lệch» | **đầu ra** | file (Excel) | Do hệ thống tạo | — | (xem Mục 6) |

**Chú thích cột:**
- **Vai trò:** `đầu vào` = dữ liệu quy trình đọc; `đầu ra` = kết quả quy trình tạo ra.
- **Loại:** `file` (Excel/CSV/thư mục nhiều file) · `portal` (web phải đăng nhập tải) ·
  `api` (có endpoint) · `database` (truy vấn SQL).
- **Cách lấy:** `Upload thủ công` · `Đăng nhập tải file` (browser tự động) · `REST API` ·
  `Truy vấn SQL`.
- **Đăng nhập:** với cổng web, ghi rõ **cách xác thực**: `user+mật khẩu`, có **OTP** không,
  hay **SSO**. (Máy dùng để cấu hình agent tự đăng nhập — thiếu là phải hỏi lại.)

> 💡 Nếu nguồn là **cổng web không có API** → hệ thống sẽ dùng **tự động hoá trình duyệt
> (ghi thao tác 1 lần rồi phát lại)**. Hãy mô tả các bước bấm để tải file ở Mục 4.
> 💡 Nếu nhiều file cùng loại (VD nhiều chi nhánh) → ghi mẫu tên file, VD `BC_*.xlsx`.

---

## 4. Các bước xử lý (`transforms`) — BẮT BUỘC

> 💡 Mô tả tuần tự các bước biến nguồn đầu vào → kết quả. **Dùng đúng động từ** ở
> **Bảng động từ (Mục 4b)** để máy dịch được thành thao tác chạy thật. Trình bày theo
> Giai đoạn → Bước cho dễ đọc.

### 4a. Bảng các bước

| Bước | Nguồn dùng | Hành động (động từ) | Điều kiện / Chi tiết | Kết quả bước | Quy tắc liên quan |
|---|---|---|---|---|---|
| B1 | S1 | **Lọc** | Giữ dòng có `mã GD` ≠ rỗng **và** `ngày` = D-1 | S1 đã lọc | BR-01, BR-02 |
| B2 | S2 | **Chuẩn hoá** | Cắt khoảng trắng + viết hoa cột `mã đối soát` | S2 sạch | — |
| B3 | S1,S2 | **Đối chiếu (reconcile)** | Ghép theo khoá `mã GD` = `mã đối soát`, so `số tiền` | Bảng đối chiếu | BR-03 |
| B4 | (B3) | **Phát hiện** | Chênh lệch ≠ 0 hoặc thiếu 1 bên → đánh dấu | Bảng có cờ lệch | BR-04, BR-05 |
| B5 | (B4) | **Tổng hợp** | SUM số tiền theo `mã`, đếm số khoản lệch | Số liệu tổng hợp | — |

> 💡 **Khoá đối chiếu** (cột chung để ghép 2 nguồn) là bắt buộc với quy trình đối soát —
> ghi rõ cột nào của nguồn A khớp cột nào của nguồn B.

### 4b. Bảng động từ (dùng đúng để máy hiểu)

| Việc nghiệp vụ | Động từ dùng trong BRD | Máy hiểu là |
|---|---|---|
| Giữ/loại dòng theo điều kiện | **Lọc** | `filter` |
| Nối nhiều file cùng cấu trúc thành 1 | **Gộp** | `merge` |
| Ghép 2 nguồn khác nhau theo khoá chung | **Ghép / Join** (ghi rõ khoá + kiểu: inner/left/full outer) | `join` |
| Làm sạch: cắt khoảng trắng, viết hoa, bỏ dấu nháy Excel, định dạng ngày, bỏ số 0 đầu | **Chuẩn hoá** | `normalize` |
| Bỏ bản ghi trùng | **Khử trùng** | `dedupe` |
| Tính cột mới (A&B nối chuỗi, cộng/trừ/nhân/chia) | **Tính cột** | `derive` |
| Tổng hợp theo nhóm (SUM/COUNT/AVG/MIN/MAX group by) | **Tổng hợp** | `aggregate` / `group` |
| So khớp 2 nguồn theo khoá + so số tiền | **Đối chiếu** | `reconcile` |
| Cảnh báo bất thường theo ngưỡng | **Phát hiện** | `detect` |
| Xoay bảng (dòng↔cột) | **Xoay bảng** | `pivot` |

> 💡 Nếu một bước **không nằm** trong bảng trên (VD gọi API ghi ngược, gửi email theo từng
> dòng…), cứ mô tả bằng lời ở cột "Chi tiết" và ghi 1 dòng vào **Mục 11 (Câu hỏi mở)** —
> hệ thống sẽ báo phần chưa hỗ trợ thay vì làm sai.

---

## 5. Quy tắc nghiệp vụ (`business_rules`) — BẮT BUỘC nếu có logic điều kiện

> 💡 Mỗi quy tắc = 1 dòng: **Điều kiện → Hành động**. Đặt mã `BR-xx` để các bước ở Mục 4
> tham chiếu (cột "Quy tắc liên quan"). Đây là "luật" máy phải tuân đúng.

| Mã | Điều kiện | Hành động | Ưu tiên |
|---|---|---|---|
| BR-01 | «Hôm nay là Thứ 2» | «Lấy dữ liệu từ D-3 đến D-1 (bù cuối tuần)» | 1 |
| BR-02 | «Ngày thường (Thứ 3–CN)» | «Lấy dữ liệu D-1» | 1 |
| BR-03 | «Khoá khớp + số tiền bằng nhau» | «Đánh dấu Khớp (Matched)» | 2 |
| BR-04 | «Có ở nguồn A, không có ở nguồn B (hoặc ngược lại)» | «Đánh dấu Thiếu (Missing)» | 2 |
| BR-05 | «Số tiền chênh lệch > ngưỡng» | «Đánh dấu Chênh lệch, chuyển kiểm tra» | 3 |
| BR-06 | «Tổng chênh lệch > «ngưỡng escalate»» | «Chuyển cấp trên (VD Giám đốc TC)» | 4 |

---

## 6. Kết quả đầu ra (`output`) — BẮT BUỘC

**Tên & định dạng file kết quả:** «VD: `BaoCao_DoiSoat_YYYYMMDD.xlsx` (Excel)»

**Bảng cột kết quả (mô tả từng cột + cách tính):**

| Cột | Tên cột | Cách tính / nguồn gốc |
|---|---|---|
| A | «Ma_Doi_soat» | «Khoá ghép 2 nguồn (full outer join), bỏ trùng» |
| B | «So_Tien_A» | «SUM số tiền nguồn A, group theo Ma_Doi_soat» |
| C | «So_Tien_B» | «SUM số tiền nguồn B, group theo Ma_Doi_soat» |
| D | «Chenh_Lech» | «= So_Tien_A − So_Tien_B» |
| E | «Phan_Loai» | «Khớp / Thiếu A / Thiếu B / Chênh lệch tiền» |

**Kèm theo (nếu có):** «bảng tổng hợp theo nhóm, danh sách cảnh báo vượt ngưỡng…»

> 💡 Bảng cột này chính là "hình dạng kết quả đúng" — máy dùng để kiểm tra đội dựng ra có
> chạy đúng không. Càng rõ cột + cách tính, verify càng chắc.

---

## 7. Ngưỡng & Phân loại

| Tên ngưỡng | Giá trị | Áp dụng cho |
|---|---|---|
| «Ngưỡng chênh lệch cần kiểm tra» | «VD: > 0 đồng» | «cột Chenh_Lech» |
| «Ngưỡng escalate cấp trên» | «VD: > 1.000.000 đồng» | «tổng chênh lệch» |
| «Nhãn phân loại» | «Khớp / Thiếu / Chênh lệch» | «cột Phan_Loai» |

> 💡 Ngưỡng phải là **con số cố định** (không phải "tuỳ tình huống") để kết quả **ổn định**
> — cùng đầu vào luôn cho cùng đầu ra.

---

## 8. Phê duyệt & Thông báo (`human_gates`) — BẮT BUỘC nếu cần người duyệt

| Ai duyệt (vai trò) | Khi nào (điều kiện) | Việc cần làm | Nếu từ chối |
|---|---|---|---|
| «Kế toán trưởng» | «Sau khi đối soát xong» | «Xem & duyệt báo cáo» | «Ghi lý do, chạy lại» |
| «Giám đốc TC (CFO)» | «Chênh lệch > ngưỡng escalate» | «Duyệt báo cáo escalate» | «Yêu cầu điều tra» |

**Thông báo kết quả qua:** «email / FPT Chat / cả hai» — gửi cho: «danh sách vai trò/nhóm».

---

## 9. Lịch chạy (`schedule`)

| Trường | Nội dung |
|---|---|
| **Tần suất** | «Hằng ngày / Hằng tuần / Theo kỳ / Chạy tay» |
| **Thời điểm** | «VD: 8:00 sáng mỗi ngày» |
| **Quy tắc ngày tương đối** | «VD: lấy dữ liệu D-1; Thứ 2 lấy D-3→D-1; báo cáo tháng lấy "tháng trước"» |

> 💡 Nếu dữ liệu phụ thuộc ngày chạy (D-1, tháng trước…), ghi rõ ở "Quy tắc ngày tương
> đối" — hệ thống hỗ trợ chọn ngày tương đối cho lịch tự động (mỗi lần chạy tự tính lại).

---

## 10. Ràng buộc & Phi chức năng

- **Ổn định (deterministic):** «ngưỡng là hằng số; không dùng giờ hệ thống/ngẫu nhiên».
- **Bảo mật / PII:** «dữ liệu có chứa thông tin cá nhân không? Nếu có, cột nào?»
- **Xử lý lỗi:** «khi lỗi kết nối nguồn → thử lại mấy lần rồi mới báo lỗi?»
- **Khối lượng:** «mỗi lần chạy ~bao nhiêu dòng/nguồn?»
- **Khác:** «...»

---

## 11. Câu hỏi mở / Giả định

> 💡 Ghi mọi thứ **chưa chắc** ở đây, thay vì để trống hoặc đoán trong các mục trên.

- «VD: Cổng XYZ có API không hay phải tải thủ công?»
- «VD: Ngưỡng escalate chính xác là bao nhiêu?»
- «...»

---

## 12. Bảng kiểm trước khi gửi (đủ ✅ = input tốt, team dựng chuẩn)

> 💡 Đây là đúng những thứ hệ thống sẽ **hỏi lại** nếu thiếu. Tự trả lời trước = khỏi hỏi.

- [ ] **Mục tiêu** viết trong 1 câu rõ ràng (Mục 2).
- [ ] **≥1 nguồn đầu vào** + **≥1 kết quả đầu ra** đã liệt kê (Mục 3). Đối soát: **≥2 nguồn**.
- [ ] Mỗi nguồn có **cách lấy dữ liệu**; nguồn cổng web có **cách đăng nhập** (user/OTP/SSO).
- [ ] Các bước xử lý dùng **đúng động từ** ở Bảng động từ (Mục 4b).
- [ ] Đối soát/ghép nguồn: đã ghi **khoá chung** (cột nào khớp cột nào).
- [ ] **Quy tắc BR-xx** đầy đủ, các bước có tham chiếu quy tắc (Mục 4a↔Mục 5).
- [ ] **Bảng cột kết quả** rõ tên + cách tính (Mục 6).
- [ ] **Ngưỡng** là con số cố định (Mục 7); **ngưỡng escalate** (nếu có).
- [ ] **Ai duyệt + khi nào**, và **kênh thông báo** (Mục 8).
- [ ] **Lịch chạy** + quy tắc ngày tương đối nếu phụ thuộc ngày (Mục 9).
- [ ] **Xử lý lỗi / retry** và **PII** đã nêu (Mục 10).
- [ ] Mọi điểm chưa chắc đã đưa vào **Câu hỏi mở** (Mục 11) — không để ô trống ở mục bắt buộc.

---

### (Tuỳ chọn) Dữ liệu mẫu để chạy thử ngay

> 💡 Nếu đính kèm **file dữ liệu mẫu** (vài dòng) cho mỗi nguồn **và** một **file kết quả
> kỳ vọng** (đúng những cột ở Mục 6), hệ thống có thể **chạy thử một-cú-nhấp** và **tự
> kiểm tra** đội dựng ra chạy có đúng không. Rất nên có — tăng độ chính xác đáng kể.

| Nguồn | File mẫu đính kèm | Ghi chú |
|---|---|---|
| S1 | «s1_mau.xlsx» | «5–10 dòng đại diện, gồm cả ca lỗi» |
| S2 | «s2_mau.csv» | «...» |
| Kết quả kỳ vọng | «ket_qua_ky_vong.xlsx» | «đúng cột Mục 6, cho vài dòng mẫu» |

---

> **Tóm lại:** khung này = đúng bộ thông tin hệ thống cần để dựng đội. Điền theo bảng,
> dùng đúng động từ, trả lời sẵn Bảng kiểm Mục 12 → import vào `teams/new` → đội tác tử
> dựng ra sát ý, ít hỏi lại. Xem 2 file **sample** kèm theo để hình dung cách điền.
