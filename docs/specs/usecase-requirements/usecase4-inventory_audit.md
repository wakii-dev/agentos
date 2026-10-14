# Yêu cầu nghiệp vụ — Đội kiểm kê biến động tồn kho (Inventory Audit)

> Tài liệu này mô phỏng **bản mô tả nghiệp vụ** mà một người dùng FPT Shop sẽ tải lên
> màn hình `teams/new` để yêu cầu hệ thống tự dựng một đội tác tử (team of agents)
> thực hiện đối soát tồn kho cuối kỳ. Văn bản viết theo ngôn ngữ nghiệp vụ, không
> chứa thuật ngữ kỹ thuật, để kiểm chứng hành trình tạo team end-to-end.

## 1. Bối cảnh

Cuối mỗi kỳ kiểm kê, kho cần **đối soát số dư tồn kho thực tế** so với số dư mà đội
kho đã khai báo trên hệ thống. Việc đối soát thủ công tốn thời gian và dễ bỏ sót các
trường hợp xuất vượt tồn (bán âm) hoặc sai lệch số liệu. Tôi muốn một đội tác tử tự
động làm việc này và lập báo cáo để duyệt.

## 2. Nguồn dữ liệu (đầu vào)

Đội sẽ tự nạp dữ liệu từ các bản ghi đã thu sẵn (không cần tôi tải file lên):

1. **Feed quét kho A** — bản xuất từ máy quét cầm tay tại kho. Mỗi dòng là một lần
   nhập/xuất của một SKU: mã hàng (`sku`), kho (`warehouse`), loại di chuyển
   (`movement_type`: `in` = nhập, `out` = xuất), số lượng (`qty`). Dữ liệu hơi bẩn:
   có dòng trống ở cuối file, và một dòng nhập hàng bị **thiếu loại di chuyển** do
   nhân viên quên bấm.
2. **Feed WMS B** — bản dump từ API hệ thống quản lý kho (WMS), cùng cấu trúc như
   feed A. Một phần phát sinh xuất kho của cùng một SKU nằm ở feed này (nên cần gộp
   cả hai nguồn mới ra biến động đầy đủ).
3. **Bảng số dư** — số dư **đầu kỳ** (`opening_balance`) của từng SKU và số dư
   **cuối kỳ đã khai báo** (`reported_closing`) mà đội kho đã nhập vào hệ thống.

## 3. Xử lý — so sánh — đánh giá (việc tôi cần đội làm)

1. **Làm sạch & chuẩn hoá**: bỏ các dòng trống; ép số lượng về kiểu số; với dòng
   thiếu loại di chuyển thì mặc định coi là **nhập kho** (`in` — đây là quy ước an
   toàn cho dòng nhận hàng).
2. **Gộp nguồn**: hợp nhất feed A và feed B thành một luồng di chuyển duy nhất (phải
   đủ cả hai phần, thiếu một nguồn là lỗi).
3. **Tính biến động ròng theo SKU**: gắn dấu cho số lượng (nhập +, xuất −) rồi tổng
   hợp ra biến động ròng và số dòng di chuyển của mỗi SKU.
4. **Tính số dư cuối kỳ kỳ vọng**: ghép biến động ròng với số dư đầu kỳ, tính
   `số dư cuối kỳ kỳ vọng = số dư đầu kỳ + biến động ròng`.
5. **Phát hiện tồn âm**: cảnh báo SKU có số dư cuối kỳ kỳ vọng **nhỏ hơn 0** (xuất
   vượt tồn — oversell).
6. **Đối chiếu kỳ vọng vs khai báo**: so khớp số dư cuối kỳ kỳ vọng với số dư cuối
   kỳ đã khai báo theo SKU, đánh dấu các trường hợp **lệch nhau**.
7. **Tính chênh lệch**: với mỗi SKU, tính `chênh lệch = kỳ vọng − khai báo`.
8. **Chấm điểm mức nghiêm trọng**: mỗi SKU một điểm = (+2 nếu tồn âm) + (+1 nếu có
   chênh lệch số dư). SKU điểm > 0 là SKU cần xử lý.

## 4. Báo cáo & phê duyệt (đầu ra)

1. **Báo cáo kiểm kê** (CSV): mỗi SKU một dòng gồm mã hàng, số dư kỳ vọng, số dư
   khai báo, chênh lệch, điểm nghiêm trọng — đặt tên `inventory_audit_report.csv`.
2. **Bản tổng kết phê duyệt** (một dòng tổng): tổng số SKU đã kiểm, số SKU cần xử lý
   (điểm > 0), và tổng điểm nghiêm trọng — để cấp quản lý nhìn nhanh và phê duyệt.

## 5. Ràng buộc

- Toàn bộ chạy **xác định (deterministic)**: không gọi LLM, không truy cập web,
  không cần tôi nhập tay — dữ liệu lấy từ bản ghi đã thu, kết quả ổn định qua mỗi lần
  chạy để có thể đối soát lại.
- Không chứa dữ liệu cá nhân thật: mã SKU và mã kho là mã tổng hợp, số lượng là số
  tròn minh hoạ.
- Team này thuộc tenant **FPT Shop**, lĩnh vực **finance**, do vai trò
  **finance.analyst** sở hữu.

## 6. Tiêu chí nghiệm thu (kết quả mong đợi với dữ liệu mẫu)

- Biến động ròng theo SKU: S001 = +20, S002 = −60, S003 = 0 (gộp 3 dòng từ 2 feed),
  S004 = +75 (dòng thiếu loại được điền `in`), S005 = −30.
- Số dư cuối kỳ kỳ vọng: S001 = 120, **S002 = −20 (tồn âm → cảnh báo)**, S003 = 200,
  S004 = 75, S005 = 0.
- Đối chiếu: chỉ **S003 lệch** (kỳ vọng 200 vs khai báo 180 → chênh lệch +20).
- Tổng kết phê duyệt: 5 SKU đã kiểm, **2 SKU cần xử lý** (S002, S003), tổng điểm
  nghiêm trọng = 3.
