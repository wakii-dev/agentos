# Yêu cầu nghiệp vụ — Đội kiểm toán chất lượng dữ liệu (Quality Audit)

> Tài liệu này là bản mô tả nghiệp vụ một người dùng (chuyên viên tài chính FPTShop)
> dán vào màn hình **Tạo đội mới** (`/teams/new`) để nhờ hệ thống dựng đội AI thực
> hiện đúng nghiệp vụ bên dưới. Nó mô tả nguồn dữ liệu, các thao tác xử lý / so sánh
> / đánh giá, và báo cáo cuối cùng — đủ để engine sinh ra đội 14 tác nhân tương ứng.

## Bối cảnh

Mỗi đầu kỳ, mình nhận một **bảng kê tồn kho – định giá** (inventory valuation)
xuất từ hệ thống, dán từ Excel sang. File này thường hơi "bẩn": có dòng trống ở
cuối (footer), vài ô số lượng / đơn giá bị bỏ trống, một dòng bị nhập trùng, một
cột nháp nội bộ (`d`) không cần dùng, và thỉnh thoảng có một dòng nhập sai số lượng
(fat-finger) làm giá trị vọt bất thường. Mình cần một đội tự động **kiểm toán chất
lượng** của bảng này trước khi đưa vào báo cáo, thay vì soát tay từng dòng.

## Nguồn dữ liệu

1. **Bảng kê thô (raw extract)** — các cột:
   - `id`: mã mặt hàng (vd `Q001`),
   - `name`: tên mặt hàng,
   - `category`: nhóm hàng (vd `fastener`, `bracket`),
   - `a`: số lượng,
   - `b`: đơn giá,
   - `c`: ghi chú (chữ),
   - `d`: cột nháp nội bộ — **không cần** trong báo cáo cuối.
   Đặc điểm "bẩn" cần xử lý: 1 dòng footer toàn trống, vài ô `a`/`b`/`c` trống, 1
   dòng `id` bị trùng nguyên văn, 1 dòng `a` nhập sai (số lượng quá lớn).

2. **Bảng giá tham chiếu (reference price list)** — `id` + `ref_price`: đơn giá đã
   chốt kỳ trước, dùng để đối soát với đơn giá sau khi làm sạch.

## Thao tác cần làm (xử lý → so sánh → đánh giá)

1. **Nạp & làm sạch khung**: bỏ dòng footer trống, ép kiểu cột số lượng / đơn giá
   về số.
2. **Soát trùng**: đếm theo `id`, phát hiện `id` xuất hiện > 1 lần; rồi **khử trùng**
   (giữ bản ghi đầu) để có tập chuẩn.
3. **Gắn cờ chất lượng** mỗi dòng (sạch / lỗi) dựa trên ô trống ở cột số lượng/đơn
   giá; lập **hồ sơ đầy đủ dữ liệu theo nhóm hàng** (đếm số dòng lỗi mỗi nhóm).
4. **Dò ô trống** còn lại ở cột số lượng (`a`) hoặc đơn giá (`b`).
5. **Làm sạch ô trống**: điền số lượng/đơn giá trống về `0`, ghi chú trống về
   `"UNKNOWN"`.
6. **Lấy cột A + cột B**: tính cột mới `col_ab = a + b` sau khi đã làm sạch.
7. **Bắt giá trị lệch (outlier)**: cờ đỏ dòng có `col_ab` vượt ngưỡng (lỗi nhập số
   lượng).
8. **Kiểm lược đồ**: chỉ giữ dòng có đủ `id` và nhóm hàng.
9. **Đối soát** đơn giá đã làm sạch (`b`) với **bảng giá tham chiếu** theo `id`, gắn
   cờ chênh lệch (mismatch).
10. **Chấm điểm chất lượng** = tỷ lệ dòng sạch trên tổng số dòng, rồi **so với
    ngưỡng** yêu cầu (vd 0.80) để kết luận **đạt / không đạt**.

## Báo cáo cuối cùng

Một file CSV `dataset_quality_report.csv` chứa dữ liệu **đã làm sạch**, **bỏ cột `d`**
(xoá cột D), giữ các cột: `id`, `category`, `a`, `b`, `col_ab`, và cờ chất lượng
`row_quality`. Kèm theo các kết quả kiểm toán: danh sách `id` trùng, `id` còn ô
trống, `id` outlier, `id` lệch so với bảng giá tham chiếu, điểm chất lượng tổng và
kết luận đạt/không đạt ngưỡng.

## Lưu ý

- Không có dữ liệu cá nhân (PII): `id` là mã `Q00x`, tên là nhãn chung, số liệu là
  số tròn synthetic.
- Toàn bộ chạy **xác định (deterministic)**: không gọi LLM, không web, không cần
  upload — dữ liệu demo được nhúng sẵn để bấm **Chạy** là ra kết quả ngay.
