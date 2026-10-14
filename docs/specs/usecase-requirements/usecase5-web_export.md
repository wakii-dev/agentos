# Yêu cầu nghiệp vụ — Theo dõi giá đối thủ từ bản export web (Web-export competitor price watch)

> Tài liệu này là phần MÔ TẢ NGHIỆP VỤ mà người dùng (nhân viên thu mua / phân tích
> giá) sẽ dán vào màn hình **teams/new** để yêu cầu hệ thống AgentOps tạo đội agent
> cho usecase này. Nó là điểm khởi đầu của hành trình tạo team end-to-end
> (teams/new → duyệt → kích hoạt → chạy một-cú-nhấp).

## Bối cảnh

Mỗi ngày, phòng thu mua cần biết đối thủ đang bán các mã hàng của chúng tôi với giá
bao nhiêu, và ở đâu họ đang **phá giá** (bán thấp hơn giá của ta quá 10%) để kịp
điều chỉnh. Hiện tại việc này làm thủ công: một bạn mở cổng giá của đối thủ, bấm
"Export", tải file về, rồi ngồi đối chiếu tay với bảng giá nội bộ — vừa chậm vừa dễ
sai. Tôi muốn một **đội agent** tự động làm toàn bộ quy trình này và trả về một báo
cáo áp lực cạnh tranh theo nhóm hàng.

## Nguồn dữ liệu

1. **Bản export giá đối thủ (record → fetch → replay).** Chúng tôi đã ghi lại
   (record) một phiên trình duyệt đăng nhập cổng giá đối thủ và bấm Export. Mỗi ngày
   đội agent **phát lại (replay)** phiên ghi đó để kéo về bảng giá mới nhất. File
   export thô khá "bẩn": giá để ở dạng **chuỗi** (ví dụ `"7500000"`), tên cột là tên
   gốc của cổng (`prod_name`, `cat`), có **một ô tồn kho bị thiếu**, có **một dòng
   footer trống** ở cuối, và một mã flash-sale (P005) bị **liệt kê hai lần**.
2. **Catalog nội bộ.** Bảng giá của chúng tôi theo từng mã (SKU → `our_price`), để
   so sánh với giá đối thủ.
3. **Snapshot kỳ trước.** Bảng giá đối thủ của lần kéo gần nhất, để biết mã nào vừa
   **đổi giá** so với kỳ trước.

## Xử lý — làm sạch, ghép, so sánh, đánh giá

1. **Bóc tách export thô:** đổi tên cột cổng về chuẩn (`prod_name → name`,
   `cat → category`), ép cột giá chuỗi `comp_price_str` về **số thực** `comp_price`.
2. **Lọc dòng trống:** bỏ dòng footer rỗng (không có SKU).
3. **Điền khuyết:** ô tồn kho thiếu thì điền mặc định `"unknown"`.
4. **Khử trùng:** gộp mã flash-sale bị liệt kê hai lần, giữ bản ghi đầu — đảm bảo
   **mỗi SKU duy nhất một dòng**.
5. **Ghép catalog:** join bảng export đã sạch với catalog nội bộ theo SKU (left join,
   giữ mọi SKU đã export), để mỗi dòng có thêm `our_price`.
6. **Tính biên & cờ phá giá:** `margin = our_price − comp_price`; gắn cờ
   `undercut_flag = 1` khi **giá đối thủ thấp hơn giá ta quá 10%**
   (`comp_price < our_price × 0.90`), ngược lại `0`.
7. **Đối chiếu kỳ trước:** so giá đối thủ kỳ này với snapshot kỳ trước theo SKU,
   đánh dấu các mã **đã đổi giá** (mismatch).
8. **Phát hiện phá giá:** liệt kê các mã mà đối thủ đang phá giá (cảnh báo).
9. **Tổng hợp theo nhóm hàng:** với mỗi `category`, tính số SKU, **giá đối thủ trung
   bình**, và **số lần phá giá**.
10. **Chấm điểm áp lực:** mỗi nhóm có `pressure_score = số lần phá giá / số SKU`
    (làm tròn 2 chữ số) — tỷ lệ mã trong nhóm đang bị đối thủ phá giá.

## Báo cáo đầu ra

Một báo cáo CSV cuối cùng (`competitor_pressure_report.csv`), **một dòng mỗi nhóm
hàng**, gồm các cột:

| Cột | Ý nghĩa |
| --- | --- |
| `category` | Nhóm hàng (phone / accessory / tablet) |
| `mean_comp_price` | Giá đối thủ trung bình trong nhóm |
| `undercut_count` | Số mã đối thủ đang phá giá |
| `pressure_score` | Tỷ lệ mã bị phá giá trong nhóm (0..1) |

Ngoài báo cáo chính, hệ thống còn giữ lại danh sách **mã đổi giá so với kỳ trước**
và **mã bị phá giá** như các cảnh báo riêng để đội thu mua xử lý.

## Ràng buộc

- **Hoàn toàn xác định (deterministic):** không gọi LLM, không web trực tiếp khi
  chạy golden/demo — phần "kéo dữ liệu" dùng bản ghi đã thu phát lại (replay), nên
  một lần chạy một-cú-nhấp **không cần upload gì**.
- **Không PII:** SKU dạng `P00x`, tên sản phẩm là nhãn chung, giá là số tổng hợp.
- **Một-cú-nhấp:** bấm "Chạy" là đội agent tự kéo bản export đã ghi, tự làm sạch và
  trả báo cáo — không cần thao tác tay.
