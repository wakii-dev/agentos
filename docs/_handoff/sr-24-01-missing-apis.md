# SR-24.01 — API còn thiếu cho workflow

> **Ghi chú (spec bản 4.9):** tài liệu nghiên cứu này thuộc kế hoạch có tool ghi (clear book), đã bỏ ở spec bản 4. Clear book và kiểm lại tồn kho làm tay; xem `docs/specs/ams-sr-24-01.html`.

> Việc: MSP hiển thị bị book ở màn hình tồn kho nhưng không tìm được phiếu book (hệ RSA LC, nhóm TADS).
> Đầu vào: mã sản phẩm (MSP), mã shop. Có ghi dữ liệu. Không cần phê duyệt (theo bảng gốc, xem mục 4).
> Trạng thái: ghi chú nghiên cứu. Cập nhật 2026-11-17 (spec `ams-sr-24-01` bản 4): dev RSA xác nhận chưa có API clear book, nên clear book và kiểm lại tồn kho sau clear làm tay, không có tool ghi vào hệ RSA. Mục 2.3 và 3 giữ lại làm lịch sử.

## 1. Tóm tắt

| Bước | Việc | Tool trong workflow | API đã có ở RSA | Việc còn thiếu |
|---|---|---|---|---|
| 1 | Đọc ticket Jira | `jira-requester-read.jira_get_issue` | Không cần | Không thiếu |
| 2 | Lấy MSP và mã shop từ ticket | `column_derive` / regex có sẵn | Không cần | Không thiếu |
| 3 | Xem tồn kho MSP tại shop | Chưa có | Có (mục 2.1) | Đăng ký tool aegis |
| 4 | Tra phiếu book trong 90 ngày | Chưa có | Có (mục 2.2) | Đăng ký tool aegis |
| 5 | Kết luận book mồ côi | `rule_table_decision` | Không cần | Không thiếu |
| 6 | Clear book | Không làm trong workflow | Chưa có API (dev RSA xác nhận) | Dev RSA làm tay; workflow gán ticket (`jira_update_issue`) |
| 7 | Xác nhận clear OK | Không làm trong workflow | — | Người xử lý làm tay |
| 8 | Check lại tồn kho | Người xử lý làm tay | Có (mục 2.1) | Không thuộc workflow |
| 8 | Comment Jira báo user | `jira-write.jira_add_comment` (L3, ghi) | Không cần | Không thiếu tool. Cần xác nhận mức L3 (mục 4) |

Cần đăng ký mới: 2 tool đọc (bước 3 và 4). Không còn tool ghi vào hệ RSA.

## 2. Chi tiết từng API

### 2.1 Xem tồn kho (bước 3 và 8)

- Repo `be-rsa-v2-service`, `src/modules/ims-inventory/ims-inventory.controller.ts`
  - `POST ims-inventory/get-inventory-items-shops`: tồn kho sản phẩm theo shop.
  - `POST ims-inventory/get-inventory-product-items-shop`: tồn theo shop, danh sách kho, SKU, product item.
- Repo `rsa-api-service`, `start/routes/inventory.ts` (tiền tố `api/v1/inventory`)
  - `POST check`, `GET all-shop?shopCode=&itemCode=`.
- Chưa xác nhận: response có trường số lượng đang book hay không. Cần gọi thử trên môi trường dev.
- Chưa xác nhận: tiền tố toàn cục `API_PREFIX` của `be-rsa-v2-service` (đặt trong `main.ts`).

### 2.2 Tra phiếu book (bước 4)

- Repo `be-rsa-v2-service`, `src/modules/ims-booking/controllers/ims-booking.controller.ts`
  - `POST ims-booking/get-booking-transaction-by-sku-whscode`, gắn `@Public()`.
  - Body: `sku`, `shopCode`, `whsCode[]`, `fromDate`, `toDate`, `pageNumber`, `pageSize`.
  - `fromDate` và `toDate` dùng để lọc 90 ngày.
  - Chuyển tiếp tới dịch vụ IMS: `api/IMSBookingAPI/get-booking-transaction-by-sku-whscode`.
- `whsCode[]` lấy từ module `ims-warehouse` (`warehouseListByShop`) theo mã shop. Workflow cần gọi thêm API này, hoặc chốt cách lấy danh sách kho.

### 2.3 Clear book (bước 6) — chưa có API phù hợp

- Tầng dịch vụ có hàm huỷ book: `rsa-api-service`, `app/Helpers/Services/IMSBookingService/Service.ts`, `cancelBooking`.
  - `PUT api/IMSBookingAPI/cancel-book` với tham số `shopCode`, `transNum`, `transType`, `updatedBy`, `systemBook`.
  - Chỉ được `OrderController` gọi nội bộ, không có route công khai.
- `be-rsa-v2-service` có wrapper `cancelBookInventory` trỏ tới `/api/booking/cancel-book` (`inventory-wrappers`). Chưa xác nhận có controller nào gọi nó.
- `DELETE /api/v2/open-order-v2/cancel-booking/transNum` là huỷ book của quỹ OSR (`confidenceFundCancelBooking`), không phải book tồn kho. Không dùng.
- Vướng mắc: `cancel-book` cần `transNum`. Ca SR-24.01 là "không tìm thấy phiếu book", nên có thể không có `transNum` để huỷ.
- Ứng viên khác (repo `longchau/inventory` trên GitLab, chưa có trong hai repo local): `POST /api/inventoryCAM/decreased-book-cam`, `POST /api/inventory/update-inventory-lc`. Đây là thao tác giảm số book hoặc chỉnh tồn trực tiếp, rủi ro cao hơn.

## 3. Việc cần làm

1. Đăng ký tool aegis đọc tồn kho (mục 2.1) và đọc phiếu book (mục 2.2): địa chỉ, tham số, cách xác thực, mức uỷ quyền L0 (đọc).
2. Hỏi team inventory/IMS: book mồ côi (có số book ở tồn kho nhưng không có phiếu) được xử lý bằng API nào, cần tham số gì.
3. Sau khi có câu trả lời ở mục 2, đăng ký tool ghi cho bước 6.
4. Gọi thử các API đọc trên dev để xác nhận response (trường số lượng book, định dạng ngày).

## 4. Câu hỏi cần B quyết

- Bảng gốc ghi "Không cần phê duyệt", nhưng bước 6 ghi dữ liệu và `jira_add_comment` là mức L3. Theo luật dự án, L3 trở lên cần A duyệt trước merge và Responsible AI Checklist, hoặc B miễn bằng ADR. Chốt mức uỷ quyền cho cả hai tool ghi.
- Xác thực của tool RSA: người dùng, nhân viên số, hay tài khoản dịch vụ.

## 5. Nguồn đã đọc

- `C:\Users\baobtg\Downloads\project\be-rsa-v2-service` (module `ims-booking`, `ims-inventory`, `ims-inventory-history`, `inventory-wrappers`)
- `C:\Users\baobtg\Downloads\project\rsa-api-service` (`OMSInventoryController`, `IMSBookingService`, `start/routes`)
- `docs/specs/_tools/dwf_catalog.py`, `dwf_catalog_atlassian.py` (danh mục tool aegis hiện có)
- `docs/specs/_tools/dwf-tool-bindings.json` (không có dòng nào cho SR-24)
