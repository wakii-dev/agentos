# Long Châu AF — Normalized Intake from BU Specs

Generated: 2026-05-17T22:55+07:00
Source: `docs/requirements/af/long-chau/`

---

## Đối soát thuế (Tax Reconciliation)
**File**: `F-NhungMTH5-AI_Ready_DoiSoatThue.docx`
**Slug**: `longchau_tax`

### Source / Input Columns
- 1.2 Input / Output Tổng Thể
- [TABLE HEADER]  | INPUT | OUTPUT

### Output Columns / Reports
- Giữa Cơ Quan Thuế (CQT) & Báo Cáo Bán Hàng Nội Bộ (FRT) – Tháng 04/2026
- Quy trình đối soát hóa đơn điện tử bán ra được thực hiện định kỳ hàng tháng, nhằm đảm bảo dữ liệu hóa đơn trên hệ thống Cơ quan Thuế (CQT) khớp hoàn toàn với báo cáo bán hàng nội bộ. Khi phát hiện lệch lạc, nhân sự kế toán xử lý và gửi lại CQT.
- 1.2 Input / Output Tổng Thể
- 2.1 Phase 1,2 – Thu Thập & Xử Lý Dữ Liệu BÁO CÁO BÁN HÀNG (REPORT) VÀ BÁO CÁO HÁO ĐƠN BÁN RA THUẾ
- Phát hiện các đơn chênh lệch giữa 2 báo cáo: Report – Bravo
- [TABLE HEADER]  | INPUT | OUTPUT
- [TABLE HEADER] Bước | Hành Động | Chi Tiết / Điều Kiện | Output | Note
- [TABLE HEADER] Bước | Hành Động | Chi Tiết / Công Thức | Output

**Report references:**
- Giữa Cơ Quan Thuế (CQT) & Báo Cáo Bán Hàng Nội Bộ (FRT) – Tháng 04/2026
- Quy trình đối soát hóa đơn điện tử bán ra được thực hiện định kỳ hàng tháng, nhằm đảm bảo dữ liệu hóa đơn trên hệ thống Cơ quan Thuế (CQT) khớp hoàn toàn với báo cáo bán hàng nội bộ. Khi phát hiện lệch lạc, nhân sự kế toán xử lý và gửi lại CQT.
- 2.1 Phase 1,2 – Thu Thập & Xử Lý Dữ Liệu BÁO CÁO BÁN HÀNG (REPORT) VÀ BÁO CÁO HÁO ĐƠN BÁN RA THUẾ
- Phát hiện các đơn chênh lệch giữa 2 báo cáo: Report – Bravo

### Business Rules (verbatim)
- TBD: BU confirm — no explicit validation rules found in docx

### Approval Points
- TBD: BU confirm — approval workflow not specified

### Owner / Contact
- TBD: BU confirm

### Key Tables Extracted

**Table 1:**
| Loại tài liệu | AI-Ready Business Process Document |
|---|---|
| Phiên bản | v1.0 |
| Kỳ áp dụng | Tháng 04/2026 (áp dụng lặp lại hàng tháng) |
| Mục tiêu | Chuẩn hóa quy trình phục vụ xây dựng AI Agent / Automation Workflow |
| Phạm vi |  |


**Table 2:**
| Actor | Vai Trò | Trách Nhiệm Chính |
|---|---|---|
| Kế toán / Operator | Người thực hiện thủ công | Tải dữ liệu, xử lý file, đối soát, xử lý lỗi |
| AI Agent (tương lai) | Tự động hóa toàn bộ | Thay thế toàn bộ thao tác thủ công |
| Hệ thống Report | Nguồn dữ liệu nội bộ | Cung cấp data thu chi từ nguồn RSA |
| Phần mềm Bravo | Nguồn dữ liệu nội bộ | Cung cấp báo cáo thu chi dựa trêm nguồn từ Report |


**Table 3:**
|  | INPUT | OUTPUT |
|---|---|---|
| Phase 1 | Báo cáo bán hàng chi tiết:  https://report.frt.vn/report/stockPrice/saleTransactionReport | File [BaoCaoBanHangChiTiet_20260401] (.csv) |
| Phase 2 | Bảng kê bán ra Thuế
https://hoadondientu.gdt.gov.vn/tra-cuu/tra-cuu-hoa-don | File [DANH SÁCH HÓA ĐƠN_04202601_04202601] (.xlsx) |
| Phase 3 | File [042026_sales_report_01-02] (.csv) | File [042026_sales_report_01-02] (.csv) |


**Table 4:**
| Bước | Hành Động | Chi Tiết / Điều Kiện | Output | Note |
|---|---|---|---|---|
| 1.1 | Report | URL:https://report.frt.vn/report/stockPrice/fafFundReport
Đăng nhập report -> Lọc ngày cần lấy data -> tải theo ngày | File [BaoCaoBanHangChiTiet_20260401] (.csv) | N |
| 1.2 | Thuế | Đăng nhập link-> chọn ngày-> tải HDDT và HD MTT | [DANH SÁCH HÓA ĐƠN_04202601_04202601] (.xlsx) | N |
| 1.3 | Dữ liệu cần lấy | Tại Báo cáo quỹ lấy dữ liệu cột:
Ngày
Số hóa đơn, ký hiệu hóa đơn
Số tiền trước VAT
Tiền VAT | File đã lọc | N |


**Table 5:**
| Bước | Hành Động | Chi Tiết / Công Thức | Output |
|---|---|---|---|
| 3.1.1 | Các cột cần dùng | Lấy các dữ liệu cần lấy:
Ngày
Số hóa đơn, ký hiệu hóa đơn
Số tiền trước VAT
Tiền VAT |  |
| 3.1.2 | Đối soát giữa 2 báo cáo | Pivot Table: Group theo: Ngày, ký hiệu hóa đơn, số hóa đơn, tổng tiền trước VAT, tiền VAT
Có bảng kết quả: 
Trả ra các trường hợp BCBH và Thuế lệch nhau |  |
| 3.1.3 | Check lỗi | Lọc được Những dòng có chênh lệch 
Thuế có BCBH ko có: check BCBH lên thiếu, HĐ xuất tay
BCBH có thuế ko có: check lại xem HĐ có lỗi ko |  |


### Unknowns / TBD
- TBD: BU confirm — exact output filename conventions
- TBD: BU confirm — tolerance thresholds for matching
- TBD: BU confirm — column ordering in output reports

---

## Đối soát ví điện tử (E-wallet Reconciliation)
**File**: `F-TranBTH-AI_Ready_DoiSoatViDienTu.docx`
**Slug**: `longchau_ewallet`

### Source / Input Columns
- 1.2 Input / Output Tổng Thể
- [TABLE HEADER]  | INPUT | OUTPUT

### Output Columns / Reports
- Giữa Cơ Quan Thuế (CQT) & Báo Cáo Bán Hàng Nội Bộ (FRT) – Tháng 04/2026
- Quy trình đối soát hóa đơn điện tử bán ra được thực hiện định kỳ hàng tháng, nhằm đảm bảo dữ liệu hóa đơn trên hệ thống Cơ quan Thuế (CQT) khớp hoàn toàn với báo cáo bán hàng nội bộ. Khi phát hiện lệch lạc, nhân sự kế toán xử lý và gửi lại CQT.
- 1.2 Input / Output Tổng Thể
- 2.1 Phase 1 – Thu Thập & Xử Lý Dữ Liệu BÁO CÁO QUỸ (REPORT)
- 2.2 Phase 2 – Thu Thập & Xử Lý Dữ Liệu Báo Cáo BRAVO (Bảng kê chứng từ theo tài khoản 1131004001)
- Phát hiện các đơn chênh lệch giữa 2 báo cáo: Report – Bravo
- [TABLE HEADER]  | INPUT | OUTPUT
- [TABLE HEADER] Bước | Hành Động | Chi Tiết / Điều Kiện | Output | Note
- [TABLE HEADER] Bước | Hành Động | Chi Tiết / Điều Kiện | Output | Note
- [TABLE HEADER] Bước | Hành Động | Chi Tiết / Công Thức | Output

**Report references:**
- Giữa Cơ Quan Thuế (CQT) & Báo Cáo Bán Hàng Nội Bộ (FRT) – Tháng 04/2026
- Quy trình đối soát hóa đơn điện tử bán ra được thực hiện định kỳ hàng tháng, nhằm đảm bảo dữ liệu hóa đơn trên hệ thống Cơ quan Thuế (CQT) khớp hoàn toàn với báo cáo bán hàng nội bộ. Khi phát hiện lệch lạc, nhân sự kế toán xử lý và gửi lại CQT.
- 2.1 Phase 1 – Thu Thập & Xử Lý Dữ Liệu BÁO CÁO QUỸ (REPORT)
- 2.2 Phase 2 – Thu Thập & Xử Lý Dữ Liệu Báo Cáo BRAVO (Bảng kê chứng từ theo tài khoản 1131004001)
- Phát hiện các đơn chênh lệch giữa 2 báo cáo: Report – Bravo

### Business Rules (verbatim)
- TBD: BU confirm — no explicit validation rules found in docx

### Approval Points
- TBD: BU confirm — approval workflow not specified

### Owner / Contact
- TBD: BU confirm

### Key Tables Extracted

**Table 1:**
| Loại tài liệu | AI-Ready Business Process Document |
|---|---|
| Phiên bản | v1.0 |
| Kỳ áp dụng | Tháng 04/2026 (áp dụng lặp lại hàng tháng) |
| Mục tiêu | Chuẩn hóa quy trình phục vụ xây dựng AI Agent / Automation Workflow |
| Phạm vi |  |


**Table 2:**
| Actor | Vai Trò | Trách Nhiệm Chính |
|---|---|---|
| Kế toán / Operator | Người thực hiện thủ công | Tải dữ liệu, xử lý file, đối soát, xử lý lỗi |
| AI Agent (tương lai) | Tự động hóa toàn bộ | Thay thế toàn bộ thao tác thủ công |
| Hệ thống Report | Nguồn dữ liệu nội bộ | Cung cấp data thu chi từ nguồn RSA |
| Phần mềm Bravo | Nguồn dữ liệu nội bộ | Cung cấp báo cáo thu chi dựa trêm nguồn từ Report |


**Table 3:**
|  | INPUT | OUTPUT |
|---|---|---|
| Phase 1 | Báo cáo quỹ:  https://report.frt.vn/report/stockPrice/fafFundReport | File [BaoCaoQuy] (.csv) |
| Phase 2 | Phần mềm Bravo: Bảng kê chứng từ theo tài khoản | File [1131004] (.xlsx) |
| Phase 3 | File [BaoCaoQuy] (.csv) + File [1131004] (.xlsx) | File [ket_qua_doi_chieu_Vi] (.xlsx) |


**Table 4:**
| Bước | Hành Động | Chi Tiết / Điều Kiện | Output | Note |
|---|---|---|---|---|
| 1.1 | Đăng nhập Report tải Báo cáo quỹ | URL:https://report.frt.vn/report/stockPrice/fafFundReport
Đăng nhập report -> Lọc ngày cần lấy data -> Lọc phương thức thanh toán: Ví điện tử, Chuyển khoản | File [BaoCaoQuy] (.csv) | Y |
| 1.2 | Xử lý file | Tại cột Loại giao dịch: Lọc các giao dịch Thu (do zalopay chi tự động, bên bravo phải hạch toán tay nên report phải loại ra)
Tại cột Phương thức thanh toán: lọc lấy các đơn “Ví điện tử” 
Tại cột Phương thức thanh toán: lọc “Chuyển khoản” và cột Ngân hàng: lọc lấy thêm các đơn “Acc Zalopay”
(Nếu chuyển khoản + Zalopay => Ví điện tử) | File [BaoCaoQuy] (.csv) | N |
| 1.3 | Dữ liệu cần lấy | Tại Báo cáo quỹ lấy dữ liệu cột:
Ngày
Số đơn bán hàng RSA
Số tiền
Phương thức thanh toán | File đã lọc | N |


**Table 5:**
| Bước | Hành Động | Chi Tiết / Điều Kiện | Output | Note |
|---|---|---|---|---|
| 2.1 | Đăng nhập Bravo | URL: Phần mềm Bravo – Bảng kê chứng từ theo tài khoản
Đăng nhập Bravo –> Tải bảng kê chứng từ theo tài khoản -> Lọc tải theo ngày cần lấy data -> Chọn TK 1131004001 | File [1131004] (.xlsx) | Y |
| 2.2 | Xử lý file | Lọc: Lấy số đơn hàng RSA  (Bỏ dòng không có số đơn) | File [1131004] (.xlsx) | Bỏ hạch toán tay, bút toán khác, kế toán làm chứ hệ thống không có đẩy qua. |
| 2.3 | Dữ liệu cần lấy | Tại Bảng Kê chứng từ theo tài khoản lấy dữ liệu cột:
Ngày
Số chứng từ RSA
Số tiền: Nợ | File đã lọc | Cột cần lấy |


### Unknowns / TBD
- TBD: BU confirm — exact output filename conventions
- TBD: BU confirm — tolerance thresholds for matching
- TBD: BU confirm — column ordering in output reports

---

## Đối soát doanh thu giá vốn (Revenue/COGS Reconciliation)
**File**: `F-Vantt19-AI_Ready_DoiSoatDoanhThuGiaVon.docx`
**Slug**: `longchau_revenue_cogs`

### Source / Input Columns
- 1.2 Input / Output Tổng Thể
- [TABLE HEADER]  | INPUT | OUTPUT

### Output Columns / Reports
- Giữa Cơ Quan Thuế (CQT) & Báo Cáo Bán Hàng Nội Bộ (FRT) – Tháng 04/2026
- Quy trình đối soát hóa dt, gv giữa báo cáo bán hang (1 báo cáo) và trung gian bravo.
- 1.2 Input / Output Tổng Thể
- 2.1 Phase 1 – Thu Thập & Xử Lý Dữ Liệu BÁO CÁO BÁN HÀNG (REPORT)
- 2.2 Phase 2 – Thu Thập & Xử Lý Dữ Liệu Báo Cáo BRAVO (Bảng kê chứng từ theo tài khoản 511; 632)
- Phát hiện các đơn chênh lệch giữa 2 báo cáo: Report – Bravo
- [TABLE HEADER]  | INPUT | OUTPUT
- [TABLE HEADER] Bước | Hành Động | Chi Tiết / Điều Kiện | Output | Note
- [TABLE HEADER] Bước | Hành Động | Chi Tiết / Điều Kiện | Output | Note
- [TABLE HEADER] Bước | Hành Động | Chi Tiết / Công Thức | Output

**Report references:**
- Giữa Cơ Quan Thuế (CQT) & Báo Cáo Bán Hàng Nội Bộ (FRT) – Tháng 04/2026
- Quy trình đối soát hóa dt, gv giữa báo cáo bán hang (1 báo cáo) và trung gian bravo.
- 2.1 Phase 1 – Thu Thập & Xử Lý Dữ Liệu BÁO CÁO BÁN HÀNG (REPORT)
- 2.2 Phase 2 – Thu Thập & Xử Lý Dữ Liệu Báo Cáo BRAVO (Bảng kê chứng từ theo tài khoản 511; 632)
- Phát hiện các đơn chênh lệch giữa 2 báo cáo: Report – Bravo

### Business Rules (verbatim)
- TBD: BU confirm — no explicit validation rules found in docx

### Approval Points
- TBD: BU confirm — approval workflow not specified

### Owner / Contact
- TBD: BU confirm

### Key Tables Extracted

**Table 1:**
| Loại tài liệu | AI-Ready Business Process Document |
|---|---|
| Phiên bản | v1.0 |
| Kỳ áp dụng | Tháng 04/2026 (áp dụng lặp lại hàng tháng) |
| Mục tiêu | Chuẩn hóa quy trình phục vụ xây dựng AI Agent / Automation Workflow |
| Phạm vi |  |


**Table 2:**
| Actor | Vai Trò | Trách Nhiệm Chính |
|---|---|---|
| Kế toán / Operator | Người thực hiện thủ công | Tải dữ liệu, xử lý file, đối soát, xử lý lỗi |
| AI Agent (tương lai) | Tự động hóa toàn bộ | Thay thế toàn bộ thao tác thủ công |
| Hệ thống Report | Nguồn dữ liệu nội bộ | Cung cấp data bán hàng từ nguồn OMS |
| Phần mềm Bravo | Nguồn dữ liệu nội bộ | Cung cấp báo cáo dt, gv từ tài khoản 511, 632 |


**Table 3:**
|  | INPUT | OUTPUT |
|---|---|---|
| Phase 1 | Báo cáo bán hàng:  https://report.frt.vn/report/stockPrice/saleTransactionReport | File [BaoCaoBanHang] (.csv) |
| Phase 2 | Phần mềm Bravo: Bảng kê chứng từ theo tài khoản 511 | File [5111] (.xlsx) |
|  | Phần mềm Bravo: Bảng kê chứng từ theo tài khoản 632 | File [632] (.xlsx) |
| Phase 3 | File [BaoCao Ban Hang] (.csv) + File [5111] (.xlsx) + File [632] (.xlsx) | File [ket_qua_doi_chieu_Exel] (.xlsx) |


**Table 4:**
| Bước | Hành Động | Chi Tiết / Điều Kiện | Output | Note |
|---|---|---|---|---|
| 1.1 | Đăng nhập Report tải Báo Cáo Bán Hàng | URL:https://report.frt.vn/report/stockPrice/fafFundReport
Đăng nhập report -> Mục Tài chính kế toán-> Báo cáo bán hàng chị tiết-> Lọc ngày cần lấy data -> chọn ngành hàng -> Ví dụ chọn tất cả->Bấm tìm kiếm-> bấm xuất Exel (điền OTP) tự động kết xuất file về forder. | File [BaoCaoBanHang] (.csv) | Y |
| 1.2 | Xử lý file | Tại BCBH: 
Đối soát DHGom-> Lấy cột đơn hàng gom, cột: Thành Tiền trước VAT; cột: Tổng giá vốn trước VAT.
Đối soát đơn hàng bán không gom -> Lấy cột Số đơn hàng RSA, Thành Tiền trước VAT; cột: Tổng giá vốn trước VAT.
Đối soát đơn hàng-> Lấy cột Số chứng từ trả hàng RSA; cột: Thành Tiền trước VAT; cột: Tổng giá vốn trước VAT
Tóm tắt: tạo mới 1 cột Order_Code với rules:
Nếu type = trả hang thì lấy sct trả, nếu là đơn gom thì lấy đơn gom, nếu là không gom thì lấy order_code. Group by theo order_code mới, ngày, sum thành tiền, gv.

Phân loại tài khoản:
Doanh thu:
Nếu là đơn 8 vaccine/xn thì bắt đầu 3387 là doanh thu chưa thực hiện
Nếu là đơn 10 vaccine/xn thì bắt đầu 511là doanh thu thực hiện.
Long châu: 511.
Giá vốn:
Giá vốn về 632 | File [BaoCaoBanHang] (.csv) | N |
| 1.3 | Dữ liệu cần lấy | Tại Báo cáo bán hàng lấy dữ liệu cột:
Ngày
SốDH Gom
Số đơn bán hàng RSA
Số chứng từ trả hàng RSA
Thành Tiền Trước VAT
Tổng Giá Vốn Trước VAT | File đã lọc | N |


**Table 5:**
| Bước | Hành Động | Chi Tiết / Điều Kiện | Output | Note |
|---|---|---|---|---|
| 2.1 | Đăng nhập Bravo | URL: Phần mềm Bravo – Bảng kê chứng từ theo tài khoản
Doanh Thu: Đăng nhập Bravo –> Tải bảng kê chứng từ theo tài khoản -> Lọc tải theo từ ngày…đến ngày… cần lấy data -> Chọn all đầuTK 3387; 511; 512;521; 531;532.
Giá Vốn: Đăng nhập Bravo –> Tải bảng kê chứng từ theo tài khoản -> Lọc tải theo từ ngày…đến ngày… cần lấy data -> Chọn TK 6321001001; 6321001002,6321001011;6322000001; 6322000002;6323006001;6418999001;6418999002. | File [511 và 632] (.xlsx) | Y |
| 2.2 | Xử lý file | Đối soát DHGom->Lấy cột DocNoRSA ->cột đánh dấu UType1=1.cột CreditAmount
 Đối soát Đơn hàng bán không gom-> Lấy cột DocNoRSA -> cột đánh dấu UType1=2; cột CreditAmount
Đối soát đơn trả hàng -> Lấy cột DocNoRSA -> cột đánh dấu UType1=0; cột DebitAmount
Chỉ đối soát is_data_pos = 1 | File [511 và 632] (.xlsx) | . |
| 2.3 | Dữ liệu cần lấy | Tại Bảng Kê chứng từ theo tài khoản lấy dữ liệu cột:
Ngày
DocNoRSA 
CreditAmount 
DebitAmount | File đã lọc |  |


### Unknowns / TBD
- TBD: BU confirm — exact output filename conventions
- TBD: BU confirm — tolerance thresholds for matching
- TBD: BU confirm — column ordering in output reports

---

## Đối soát COD Xanh SM (COD GSM Reconciliation)
**File**: `AI_Ready_DoiSoatCOD-(XANHSM).docx`
**Slug**: `longchau_cod_gsm`

### Source / Input Columns
- 1.2 Input / Output Tổng Thể
- Input: File File [1131003_0105] (.xlsx) | Output: File [1131003_GSM_0105] (.xlsx)
- [TABLE HEADER]  | INPUT | OUTPUT

### Output Columns / Reports
- Giữa báo cáo qua mail của GSM (GSM) & Báo Cáo chi tiết tiền đang chuyển 113 (FRT) – Tháng 04/2026
- Quy trình đối soát đảm bảo khớp báo cáo chi
- 1.2 Input / Output Tổng Thể
- 2.2 Phase 2 – Thu Thập & Xử Lý Dữ Liệu Báo Cáo Bravo
- Input: File File [1131003_0105] (.xlsx) | Output: File [1131003_GSM_0105] (.xlsx)
- [TABLE HEADER]  | INPUT | OUTPUT
- [TABLE HEADER] Bước | Hành Động | Chi Tiết / Điều Kiện | Output | Note
- [TABLE HEADER] Bước | Hành Động | Chi Tiết / Điều Kiện | Output
- [TABLE HEADER] Bước | Hành Động | Chi Tiết / Công Thức | Output
- [TABLE HEADER] Bước | Hành Động | Chi Tiết | Output

**Report references:**
- Giữa báo cáo qua mail của GSM (GSM) & Báo Cáo chi tiết tiền đang chuyển 113 (FRT) – Tháng 04/2026
- Quy trình đối soát đảm bảo khớp báo cáo chi
- 2.2 Phase 2 – Thu Thập & Xử Lý Dữ Liệu Báo Cáo Bravo
- Input: File File [1131003_0105] (.xlsx) | Output: File [1131003_GSM_0105] (.xlsx)

### Business Rules (verbatim)
- "2.3.1 – Phát Hiện & Kiểm Tra Hóa Đơn Lủng (Thiếu Số)"

### Approval Points
- TBD: BU confirm — approval workflow not specified

### Owner / Contact
- TBD: BU confirm

### Key Tables Extracted

**Table 1:**
| Loại tài liệu | AI-Ready Business Process Document |
|---|---|
| Phiên bản | v1.0 |
| Kỳ áp dụng | Tháng 04/2026 (áp dụng lặp lại hàng tháng) |
| Mục tiêu | Chuẩn hóa quy trình phục vụ xây dựng AI Agent / Automation Workflow |
| Phạm vi |  |


**Table 2:**
| Actor | Vai Trò | Trách Nhiệm Chính |
|---|---|---|
| Kế toán / Operator | Người thực hiện thủ công | Tải dữ liệu, xử lý file, đối soát, xử lý lỗi |
| AI Agent (tương lai) | Tự động hóa toàn bộ | Thay thế toàn bộ thao tác thủ công |
| Mail cá nhân | Nguồn dữ liệu ngoài | Nhân file từ ncc về mail cá nhân |
| Hệ thống BI/ERP nội bộ | Nguồn dữ liệu nội bộ | Cung cấp báo cáo tiền đang chuyển |
|  |  |  |


**Table 3:**
|  | INPUT | OUTPUT |
|---|---|---|
| Phase 1 | Mail từ đối tác (outlook.cloud.microsoft) | File [20260512_GSM_TCKT_DS LONG CHAU 11.05.2026] (.zip) |
| Phase 2 | Báo cáo chi tiết tiền đang chuyển 113 (Bravo) | File [1131003_0105] (.xlsx) |
| Phase 3 | Đối soát | File chenhlech_ddmmyyyy.xlsx |


**Table 4:**
| Bước | Hành Động | Chi Tiết / Điều Kiện | Output | Note |
|---|---|---|---|---|
| 1.1 | Tạo luồng trigger tự động lấy file về sharepoint | Mail đối tác: v.phuongttm33@greensm.com
Subject: [GSM-FPT LONG CHÂU] BẢNG KÊ ĐỐI SOÁT COD NGÀY 12/05/2026 | File lưu trong sharepoint |  |
| 1.2 | Tải file đối soát và giải nén |  | File [20260512_GSM_TCKT_DS LONG CHAU 11.05.2026] (.xlsx) lấy sheet Long Châu |  |
| 1.3 | Ghép file đối soát vào file tổng hợp | Từ File đối soát copy Số vận đơn (cột A), Số đơn hàng OMS (cột B), GSM (số tiền) (cột J), Tình trạng (cột M) sang File tổng hợp tương ứng lần lượt Mã Vận đơn (cột B), RSA (cột C), tiền (COD) (cột E), Note (cột S) | File [GSM THANH TOÁN 2026] (.xlsx) | Gộp vào file tổng của 1 tháng để đối soát.
Ncc gửi hằng ngày |
| 1.4 | Map với cột GNL… (Phase 2) | + Tương ứng với từng lần gạch nợ làm theo từng cột
+ Công thức = VLOOKUP(C3,'[1131003 1205.xlsx]Sheet1'!$F:$AD,25,0) | VD: GNL1, GNL2,… | Tìm khớp/lệch còn lại user xử lý |


**Table 5:**
| Bước | Hành Động | Chi Tiết / Điều Kiện | Output |
|---|---|---|---|
| 2.1 | Đăng nhập Bravo | Tên người dùng: Quynx8
Mật khẩu: | Session đăng nhập |
| 2.2 | Kết xuất báo cáo chi tiết tiền đang chuyển | 1. Từ ngày: 01/01/2026
2. Đến ngày: hiện tại
3. Tài khoản: 1131003001
4. Tick chọn “Chỉ lấy chứng từ còn số dư” | File [1131003_0105] (.xlsx) |
| 2.3 | Loại bỏ dòng không hợp lệ | + Xóa tiêu đề báo cáo (6 dòng đầu tiên)
+ Xóa cột Z đến cột AF | File đã lọc |
| 2.4 | Tạo cột PS (cột R) | + Tìm chênh lệch giữa Dư cuối “Nợ” và Dư cuối “Có”
+ Công thức = P2 – Q2 | Cột PS (số tiền) |
| 2.5 | Tạo cột GSM THANH TOÁN (cột AB) | + Tìm giá trị tương ứng với Chứng từ RSA hiện có
+ Công thức: = IFNA(VLOOKUP(F2,'[GSM THANH TOÁN 2026.xlsx]T05'!$C:$E,3,0),0) | Cột GSM THANH TOÁN (số tiền) |
| 2.6 | Tạo cột C/L (cột AC) | + Tìm chênh lệch giữa file đối soát và báo cáo Bravo
+ Công thức = AA2 – R2 | Cột C/L (số tiền) |
| 2.7 | Tạo cột GN (cột AD) | + Note theo mã RSA có giá trị > 0 (tại cột GSM THANH TOÁN), cột C/L = 0 | Cột GN
VD: GNL1, GNL2,… |
| 2.8 | Tạo cột Note (cột AE) | Note thông tin mã RSA không tìm được giá trị | Cột Note |
| 2.9 | Lưu file output | Đặt tên: 1131003_GSM_0105 | File [1131003_GSM_0105] (.xlsx) |


### Unknowns / TBD
- TBD: BU confirm — exact output filename conventions
- TBD: BU confirm — tolerance thresholds for matching
- TBD: BU confirm — column ordering in output reports

---

## Đối soát tiền mặt BRV/BCQ (Cash Reconciliation)
**File**: `NhungHC-BRV-BCQ.docx`
**Slug**: `longchau_cash`

### Source / Input Columns
- 1.2 Input / Output Tổng Thể
- Input: Data [BCQ_T04.26] và [Bravo_T04.26] | Output: File [Lech_GOM] gồm Sheet [CL_GOM]
- Input: Data [BCQ_T04.26] và [Bravo_T04.26] | Output: File [Lech_Thu] gồm Sheet [CL_Thu]
- Input: Data [BCQ_T04.26] và [Bravo_T04.26] | Output: File [Lech_Chi] gồm Sheet [CL_Chi]
- [TABLE HEADER]  | INPUT | OUTPUT

### Output Columns / Reports
- Giữa Báo cáo quỹ Report và Bảng kê chứng từ theo Tài khoản Bravo – Tháng 04/2026
- Quy trình đối soát tiền mặt được thực hiện định kỳ 2-3 lần/tuần, nhằm đảm bảo dữ liệu đơn hàng thu chi tiền mặt trên BCQ REPORT khớp với dữ liệu thu chi TM trên phần mềm kế toán bravo. Khi phát hiện lệch lạc, nhân sự kế toán xử lý check báo lỗi và truyền lại dữ liệu về bravo.
- 1.2 Input / Output Tổng Thể
- 2.1 Phase 1 – Thu Thập & Xử Lý Dữ Liệu REPORT
- 2.2 Phase 2 – Thu Thập & Xử Lý Dữ Liệu Báo Cáo Nội Bộ
- Tạo mới 1 cột SCT trên report với rules:
- Input: Data [BCQ_T04.26] và [Bravo_T04.26] | Output: File [Lech_GOM] gồm Sheet [CL_GOM]
- Input: Data [BCQ_T04.26] và [Bravo_T04.26] | Output: File [Lech_Thu] gồm Sheet [CL_Thu]
- Input: Data [BCQ_T04.26] và [Bravo_T04.26] | Output: File [Lech_Chi] gồm Sheet [CL_Chi]
- 7.1 Data [BCQ_T04.26] – Output Phase 1
- 7.2 Data [Bravo_T04.26] – Output Phase 2
- 7.3 File [Lech_GOM] – Output 1 Phase 3
- 7.4 File [Lech_Thu] – Output 2 Phase 3
- 7.5 File [Lech_Chi] – Output 2 Phase 3
- [TABLE HEADER]  | INPUT | OUTPUT
- [TABLE HEADER] Bước | Hành Động | Chi Tiết / Điều Kiện | Output | Note
- [TABLE HEADER] Bước | Hành Động | Chi Tiết / Điều Kiện | Output | Note
- [TABLE HEADER] 1 | Hành Động | Chi Tiết / Công Thức | Output | Note
- [TABLE HEADER] Bước | Hành Động | Chi Tiết | Output
- [TABLE HEADER] Bước | Hành Động | Chi Tiết | Output
- [TABLE HEADER] Trường Chênh Lệch | Điều Kiện | Kết Quả | Hành Động

**Report references:**
- Giữa Báo cáo quỹ Report và Bảng kê chứng từ theo Tài khoản Bravo – Tháng 04/2026
- Quy trình đối soát tiền mặt được thực hiện định kỳ 2-3 lần/tuần, nhằm đảm bảo dữ liệu đơn hàng thu chi tiền mặt trên BCQ REPORT khớp với dữ liệu thu chi TM trên phần mềm kế toán bravo. Khi phát hiện lệch lạc, nhân sự kế toán xử lý check báo lỗi và truyền lại dữ liệu về bravo.
- 2.1 Phase 1 – Thu Thập & Xử Lý Dữ Liệu REPORT
- 2.2 Phase 2 – Thu Thập & Xử Lý Dữ Liệu Báo Cáo Nội Bộ
- Tạo mới 1 cột SCT trên report với rules:
- Input: Data [BCQ_T04.26] và [Bravo_T04.26] | Output: File [Lech_GOM] gồm Sheet [CL_GOM]
- Input: Data [BCQ_T04.26] và [Bravo_T04.26] | Output: File [Lech_Thu] gồm Sheet [CL_Thu]
- Input: Data [BCQ_T04.26] và [Bravo_T04.26] | Output: File [Lech_Chi] gồm Sheet [CL_Chi]

### Business Rules (verbatim)
- "Tạo mới 1 cột SCT trên report với rules:"
- "3. BUSINESS RULES"
- "BR-04 – Quy Tắc Lọc Dữ Liệu Nội Bộ"

### Approval Points
- TBD: BU confirm — approval workflow not specified

### Owner / Contact
- 3. BUSINESS RULES

### Key Tables Extracted

**Table 1:**
| Loại tài liệu | AI-Ready Business Process Document |
|---|---|
| Phiên bản | v1.0 |
| Kỳ áp dụng | Tháng 04/2026 (áp dụng lặp lại hàng tháng) |
| Mục tiêu | Chuẩn hóa quy trình phục vụ xây dựng AI Agent / Automation Workflow |
| Phạm vi |  |


**Table 2:**
| Actor | Vai Trò | Trách Nhiệm Chính |
|---|---|---|
| Kế toán / Operator | Người thực hiện thủ công | Tải dữ liệu, xử lý file, đối soát, xử lý lỗi |
| AI Agent (tương lai) | Tự động hóa toàn bộ | Thay thế toàn bộ thao tác thủ công |
| Hệ thống REPORT | Nguồn dữ liệu BC | Cung cấp dữ liệu đơn hàng thu chi TM |
| Hệ thống kế toán Bravo | Nguồn dữ liệu kế toán | Cung cấp dữ liệu đơn hàng thu chi TM truyên về phần mềm kế toán |
|  |  |  |


**Table 3:**
|  | INPUT | OUTPUT |
|---|---|---|
| Phase 1 | Báo cáo quỹ TM (https://report.frt.vn/report/stockPrice/fafFundReport) | Data [BCQ_T04.26] |
| Phase 2 | Bảng kê chứng từ theo tài khoản TM (Phần mềm Bravo) | Data [Bravo_T04.26] |
| Phase 3 | Data [BCQ_T04.26] + Data [Bravo_T04.26] | File đối soát chênh lệch:
[CL_GOM] (.xlsx)
[CL_Thu] (.xlsx)
[CL_Chi] (.xlsx) |


**Table 4:**
| Bước | Hành Động | Chi Tiết / Điều Kiện | Output | Note |
|---|---|---|---|---|
| 1.1 | Đăng nhập REPORT | URL: https://report.frt.vn/report/stockPrice/fafFundReport
TK:
MK: 
Nhập mã OTP | Session đăng nhập |  |
| 1.2 | Truy xuất Báo cáo quỹ (File 1) | Tab: Tài chính – Kế toán → Báo cáo quỹ 
Lọc
Ngày hạch toán: 09/04/2026 – 12/04/2026 
Loại shop: Bỏ trống (có thể chọn Long Châu hoặc Vaccine nếu check riêng từng chuỗi)
Phương thức thanh toán: Tiền mặt
Nhập mã OTP 
Xuất .csv
(TH data lớn, cần chia ra tải 3 file csv cho 3 giai đoạn: 01-10/04; 11-21/04; 22-30/04) | File 1 (.csv)
(File 2, File 3 .csv) | Tải mỗi lần tối đa 10 ngày, do nặng.

Vaccine thì tải 30 ngày được, đề xuất tang lên 31 ngày để có thể đổ nguyên tháng. |
| 1.3 | Chuẩn hóa định dạng ngày | Cột L (Ngày Hạch Toán) → dd/mm/yyyy | Ngày đồng nhất định dạng | Parse ngày |
| 1.4 | Chuẩn hóa định dạng Mã đơn hàng | Cột E, F, G, H, Z:
E: Số Đơn Bán Hàng RSA; 
F: Số Đơn Bán Hàng Gốc RSA; 
G: Số Đơn Trả Hàng RSA; 
H: Số Đơn Trả Hàng TTTP RSA; 
Z: Số Đơn Hàng Gom RSA 
-> dạng Text | Số đơn hàng đồng nhất định dạng |  |
| 1.5 | Append và Xóa các dòng Header nếu có nhiều file data | append các file đã đã tải (File 1, 2, 3)
Xóa các dòng Header trùng nếu có | Data đã append và Xóa header, để lại tiêu đề cột và dữ liệu |  |
| 1.6 | Ẩn các cột data | Ẩn các cột: A, C, D, I, O -> Y, AA | Ẩn các cột không cần thiết | Lấy các cột cần thiết Cột E, F, G, H, Z:
Cột số tiền, ngày hạch toán (tùy chọn) |
| 1.7 | Hoàn tất df report |  | Df_report |  |


**Table 5:**
| Bước | Hành Động | Chi Tiết / Điều Kiện | Output | Note |
|---|---|---|---|---|
| 2.1 | Đăng nhập phần mềm Kế toán Bravo | Phần mềm Bravo 
Nhập Tài khoản + Mật khẩu | Session đăng nhập |  |
| 2.2 | Kết xuất Bảng kê chứng từ theo Tài khoản | Tìm: Bảng kê chứng từ theo Tài khoản
Lọc: 
09/04/2026 – 12/04/2026
Danh sách tài khoản: 111000000
Loại bộ phận: Bỏ trống (có thể chọn Nhà thuốc hoặc Vaccine nếu check riêng từng chuỗi)
Kết xuất bảng dữ liệu, Xuất .xlsx
(TH data lớn, cần chia ra tải 3 file xlsx cho 3 giai đoạn: 01-10/04; 11-21/04; 22-30/04) | File Bravo0912 (.xlsx)
(hoặc File Bravo0110, File Bravo1121, File Bravo2231 .xlsx) | 20p/10 ngày |
| 2.3 | Append và Xóa các dòng Header nếu có nhiều file data | Merge các file đã đã tải (File Bravo0110, File Bravo1121, File Bravo2231)
Xóa các dòng Header trùng nếu có | Data đã merge và Xóa header, để lại tiêu đề cột và dữ liệu |  |
| 2.4 | Chuẩn hóa ngày | Cột C (DocDate) → dd/mm/yyyy | Ngày đồng nhất |  |
| 2.5 | Loại bỏ dòng không hợp lệ | Lọc:
Cột AX (User Name): Chỉ lấy giá trị (Blank) – Bút toán tự động
Xóa dòng có cột J (Description) chứa nội dung: “Nộp tiền bán hàng” | File đã lọc | Mục tiêu là đối soát đơn hang nên sẽ bỏ nộp tiền và phiếu có người hạch toán. |
| 2.6 | Ẩn các cột không cần thiết | Ẩn các cột: A, B, D -> H, L, R -> T, W -> Z, AB, AC, AE, AH -> AW, AY, BA -> BP | Ẩn các cột không cần thiết |  |
| 2.7 | Bravo df |  | Bravo df |  |


### Unknowns / TBD
- TBD: BU confirm — exact output filename conventions
- TBD: BU confirm — tolerance thresholds for matching
- TBD: BU confirm — column ordering in output reports

---
