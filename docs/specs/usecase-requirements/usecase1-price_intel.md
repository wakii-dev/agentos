# Yêu cầu: Đội theo dõi giá bán lẻ (Retail price intelligence)

## Bối cảnh
Phòng kinh doanh cần một đội AI tự động tổng hợp và giám sát giá sản phẩm từ nhiều
nguồn để phát hiện bất thường về giá trước khi công bố ra thị trường.

## Nguồn dữ liệu
- **Feed A — POS**: bảng giá xuất từ hệ thống bán hàng (SKU, tên, nhóm hàng, tiền tệ, giá, kỳ). Có dòng trống ở cuối.
- **Feed B — Sàn TMĐT**: bảng giá thu thập từ marketplace, có dòng giá theo USD và một SKU trùng với Feed A.
- **Bảng giá nền (baseline)**: giá thống nhất kỳ trước theo từng SKU.
- **Tổng hợp kỳ trước**: giá trung bình theo nhóm hàng của kỳ liền trước.

## Việc cần làm
1. **Nạp & làm sạch** hai feed: bỏ dòng trống, ép kiểu giá về số.
2. **Gộp** hai nguồn thành một luồng giá.
3. **Chuẩn hoá tiền tệ**: quy đổi các dòng USD về VND theo tỷ giá cố định.
4. **Khử trùng lặp** SKU xuất hiện ở cả hai feed.
5. **Phân nhóm** và tính tổng hợp theo nhóm hàng (trung bình, đếm, min/max).
6. **Đối chiếu** giá hiện tại với bảng giá nền theo SKU.
7. **Phát hiện bất thường**: cảnh báo SKU có giá vượt baseline quá 20%.
8. **So sánh kỳ**: tính chênh lệch trung bình nhóm so với kỳ trước và chấm điểm biến động.
9. **Báo cáo**: xuất báo cáo chốt theo nhóm hàng (giá trung bình, chênh lệch, % biến động).

## Kết quả mong đợi
Một báo cáo giá theo nhóm hàng + danh sách SKU bất thường, chạy tự động, không cần
thao tác thủ công. Dữ liệu là dữ liệu mẫu tổng hợp (không có PII).
