# SR-24.01 — Danh sách API cần thu thập cho bước 3, 4, 6, 8

> **Ghi chú (spec bản 4.9):** tài liệu nghiên cứu này thuộc kế hoạch có tool ghi (clear book), đã bỏ ở spec bản 4. Clear book và kiểm lại tồn kho làm tay; xem `docs/specs/ams-sr-24-01.html`.

> Việc: MSP hiển thị bị book ở màn hình tồn kho nhưng không tìm được phiếu book (RSA LC, nhóm TADS).
> Đầu vào: mã sản phẩm (MSP, trong code gọi là `sku` / `itemCode`), mã shop (`shopCode`).
> Nguồn: đọc mã nguồn `be-rsa-v2-service` và `rsa-api-service` (local), chưa gọi thử API nào.
> Đường dẫn đầy đủ của `be-rsa-v2-service` = `/api/` + route (tiền tố `API_PREFIX = 'api'`). Chưa kiểm tra có thêm version trong đường dẫn hay không (`enableVersioning` có trong `main.ts`).

## Cập nhật sau khi đọc 4 ticket tham chiếu (TADS-65213, 65528, 65549, 67005)

Nguồn: Jira (`jira_get_issue`) và 13 ảnh đính kèm. Ảnh được sub-agent đọc và mô tả bằng văn bản.

- Màn số book: `longchau.frt.vn/inventory` (Quản lý tồn kho), cột "Đã đặt (book)". Màn check book: tab "Giao dịch đang book" cùng module, lọc theo khoảng ngày chọn tay.
- Book mồ côi thật ra gắn với một đơn cũ. Hai ticket có comment trả về mã đơn 23 chữ số kèm ngày (mã thật đã che, xem trên ticket): TADS-65528 — đơn ngày 2025-05-15 (đơn đã giao, còn giữ 1 chai) và TADS-65549 — đơn ngày 2026-06-18 (đơn "Đang xử lý", hết tồn, giữ 3 hộp). Hai ticket còn lại không ghi mã đơn.
- Vì vậy khoảng 90 ngày ở màn check book không đủ. Đơn có thể cũ hơn 4 đến 17 tháng.
- Có đơn còn đang xử lý (TADS-65549). Clear book của đơn đang sống sẽ làm hỏng đơn đó, nên phải kiểm tra trạng thái đơn trước khi clear.
- Không ticket hay ảnh nào cho biết cách clear thực tế. Số book chỉ thấy về 0 sau xử lý (TADS-65213: 6 hộp về 0; TADS-67005: 2 hộp về 0).
- Tool đọc đơn đã có trong catalog aegis: `lc-order-read.getOrderByOrderCode` và `lc-rsa-order-read.getOrderHistory` (mức L0).

## Trả lời của dev xử lý (dev RSA, TADS-67005) — thay đổi cách hiểu bước clear

1. Book mồ côi: query ES hoặc DB xem MSP + shop + kho còn giao dịch nào đang book không. Nếu không khớp thì **cập nhật lại số lượng book trên Redis** cho khớp với giao dịch thật. Tức là số "Đã đặt" ở màn tồn kho đến từ bộ đếm Redis và đã lệch so với giao dịch.
2. Còn giao dịch book: tuỳ trạng thái giao dịch. Giao dịch đã hoàn tất thì `finish-book`, ngược lại thì `cancel-book`.

Hệ quả cho workflow, có hai nhánh:

| Nhánh | Điều kiện (bước 4 và 5) | Việc clear |
|---|---|---|
| A | Còn giao dịch book đang mở | Tra trạng thái giao dịch/đơn: đã hoàn tất thì `finish-book`, đã huỷ thì `cancel-book`, đang xử lý thì dừng |
| B | Không còn giao dịch book nào | Cập nhật lại số book trên Redis cho khớp giao dịch thật |

- Bước 4 phải tìm giao dịch **đang mở**, không giới hạn 90 ngày của màn hình.
- `finish-book` có sẵn trong `rsa-api-service` (`IMSBookingService.finishBooking`, `PUT api/IMSBookingAPI/finish-book`, cùng tham số với `cancel-book`).
- Chưa biết API/công cụ cập nhật Redis cho nhánh B. Ứng viên từ repo `longchau/inventory` (chưa đọc mã, chưa xác nhận): `POST /api/inventoryCAM/sync-book-cam-to-redis-byshopitem`, `resetAllInventoryShopDataByItems`. Cần hỏi dev RSA đúng tên.
- Bước check lại tồn kho (bước 8) phải đọc cùng nguồn với màn hình tồn kho, nếu không sẽ không thấy số đã sửa.

## Quyết định đã chốt

- Tên spec: `ams-sr-24-1-aegis`. Phạm vi 2 pha: pha 1 là các tool đọc (tồn kho, tra phiếu book, check lại tồn kho); pha 2 là clear book (nhánh A `finish-book`/`cancel-book`, nhánh B cập nhật Redis, chờ tên API).
- Mức duyệt tool ghi (L3): có A duyệt trước khi merge và điền Responsible AI Checklist. Không dùng ADR miễn.
- Người phụ trách (owner spec, assignee issue): baobtg.
- Phần aegis (MR khai báo tool ở repo aegis): do team khác làm, chưa biết người phụ trách. Bên AgentOS chỉ làm kỹ năng, mock, catalog, test. Spec ghi MR aegis là phụ thuộc ngoài, kèm yêu cầu gửi team aegis (chỉ nêu đầu vào và yêu cầu).

## 0. Việc dùng chung cho mọi API

| # | Cần thu thập | Ghi chú |
|---|---|---|
| 0.1 | Địa chỉ gốc (base URL) của `be-rsa-v2-service` theo môi trường dev, UAT, prod | Chỉ ghi tên biến/bí danh, không ghi IP nội bộ vào repo |
| 0.2 | Cách xác thực khi gọi từ AgentOS | Các API v2 dưới đây đều gắn `@Public()` (không đòi đăng nhập). Cần xác nhận cổng thật có chặn bằng gateway hay không |
| 0.3 | Link Swagger của `be-rsa-v2-service` | Repo có `setupSwagger`, nên lấy được response mẫu từ đó |
| 0.4 | Một cặp MSP + shop thật ở dev có tồn kho bị book mồ côi (hoặc ticket SR-24.01 mẫu) | Để gọi thử và chụp response |
| 0.5 | Giới hạn gọi (timeout, rate limit) | Wrapper hiện dùng timeout 30 giây |

## 1. Bước 3 — Xem tồn kho MSP tại shop

Mục tiêu: xác nhận MSP đang bị book. Cần response có **số lượng đang book** (chưa xác nhận).

### 1.1 Lấy danh sách kho của shop (điều kiện đầu vào của 1.2, 1.3 và bước 4)

| Mục | Giá trị |
|---|---|
| API | `GET /api/ims-warehouse?code=<shopCode>` |
| Repo, file | `be-rsa-v2-service`, `src/modules/ims-warehouse/ims-warehouse.controller.ts` (`warehouseListByShop`) |
| Đầu vào | `code` = mã shop |
| Đầu ra cần | Danh sách kho (`code`, `name`) để lấy `whsCodes` |
| Cần thu thập | Response mẫu |

### 1.2 Tồn kho sản phẩm theo shop (ưu tiên)

| Mục | Giá trị |
|---|---|
| API | `POST /api/ims-inventory/get-inventory-items-shops` |
| Repo, file | `be-rsa-v2-service`, `src/modules/ims-inventory/ims-inventory.controller.ts` |
| Body | `{ "shopCode": "58001", "skuCodes": ["00038149"], "whsCodes": ["58001010"] }` |
| Nguồn dữ liệu phía sau | Dịch vụ report (`REPORT_API_URL`, `GET_DATA_FOR_EMS`) và MRP |
| Cần thu thập | Response mẫu. Phải kiểm tra có trường số lượng đang book (book, reserved, hold) hay chỉ có tồn khả dụng |

### 1.3 Phương án thay thế

| API | Ghi chú |
|---|---|
| `POST /api/ims-inventory/get-inventory-product-items-shop` | Body có thêm `productItemCodes[]` |
| `POST /api/ims-warehouse/get-inventory-items-whsCodes` | Tồn theo SKU và danh sách kho |

### 1.4 Không phù hợp (đã loại)

| API | Lý do |
|---|---|
| `POST /api/v1/inventory/check` (`rsa-api-service`) | Response chỉ có `inventoryStatus` (đúng/sai), không có số lượng |
| `GET /api/v1/inventory/all-shop?shopCode=&itemCode=` (`rsa-api-service`) | Response có `quantity`, nhưng không thấy trường book |

## 2. Bước 4 — Tra phiếu book của MSP trong 90 ngày

| Mục | Giá trị |
|---|---|
| API | `POST /api/ims-booking/get-booking-transaction-by-sku-whscode` |
| Repo, file | `be-rsa-v2-service`, `src/modules/ims-booking/controllers/ims-booking.controller.ts`, service `ims-booking.service.ts` |
| Body | `{ "sku": "00001313", "shopCode": "80006", "whsCode": ["80006010"], "fromDate": "<ISO 8601>", "toDate": "<ISO 8601>", "pageNumber": 1, "pageSize": 100 }` |
| Lọc 90 ngày | `fromDate` = hôm nay trừ 90 ngày, `toDate` = hôm nay |
| Đi tiếp tới | Dịch vụ IMS: `api/IMSBookingAPI/get-booking-transaction-by-sku-whscode` (biến `IMS_BOOKING_URL`) |
| Trường đã thấy trong code | `createdBy`, `createdByName`, `whsCode`, `whsName`, `unitCode`, `quantityTrans`, `quantityUnits[]` |
| Kết quả "không có phiếu" | Mảng rỗng (`data.length` = 0), cần xác nhận với response thật |
| Cần thu thập | Response mẫu cho cả hai trường hợp: có phiếu và không có phiếu. Trường nào chứa mã giao dịch (`transNum`), loại giao dịch (`transType`), hệ thống book (`systemBook`) |

Lưu ý: API này tự gọi thêm API master data nhân viên, `product-item-search` và danh sách kho. Nếu một trong các dịch vụ đó lỗi thì cả API lỗi. Cần xác nhận với team cách xử lý khi `data` rỗng và khi lỗi.

Ứng viên phụ cần hỏi team (có trong repo GitLab `longchau/inventory`, chưa có trong hai repo local): `GET /api/booking/GetList?shopCode=&itemCode=` và `GET /api/booking/id?docEntry=&docType=&systemType=`. Hỏi xem màn hình "check book" gọi API nào.

## 3. Bước 6 — Clear book (ghi dữ liệu) — chưa có API chốt

Chưa có API nào dùng thẳng được. Các ứng viên và việc cần hỏi:

### 3.1 Huỷ book theo giao dịch (IMS)

| Mục | Giá trị |
|---|---|
| API | `PUT <IMS_BOOKING_URL>/api/IMSBookingAPI/cancel-book?shopCode=&transNum=&transType=&updatedBy=&systemBook=` |
| Repo, file | `rsa-api-service`, `app/Helpers/Services/IMSBookingService/Service.ts` (`cancelBooking`); hằng số `IMS_BOOKING_CANCEL` |
| Giá trị tham số | `transType` = 1 (đơn bán), `systemBook`: 1 = LC, 2 = vaccine, 3 = kho, 4 = MRP |
| Hạn chế | Cần `transNum` (mã đơn/giao dịch). Ca SR-24.01 không tìm thấy phiếu, nên có thể không có `transNum` |
| Hạn chế | RSA không mở route công khai cho hàm này. Chỉ `OrderController` gọi nội bộ |
| Cần thu thập | Được phép gọi thẳng dịch vụ IMS từ AgentOS không, hay cần RSA mở route mới? |

### 3.2 Huỷ book qua dịch vụ tồn kho (có thể là nguồn của "book mồ côi")

| Mục | Giá trị |
|---|---|
| API | `POST /api/booking/cancel-book` (body: danh sách `BookDto`) |
| Repo | `longchau/inventory` (GitLab, `BookController`); `be-rsa-v2-service` có wrapper `cancelBookInventory` trỏ tới cùng đường dẫn, chưa xác nhận controller nào gọi |
| Cần thu thập | Trường bắt buộc của `BookDto` (`docEntry`, `docType`, `systemType`, `itemCode`, `whsCode`, `shopCode`, ...). Có huỷ được book không có phiếu hay không |

### 3.3 Giảm số book trực tiếp (rủi ro cao hơn)

| API | Ghi chú |
|---|---|
| `POST /api/inventoryCAM/decreased-book-cam` | `longchau/inventory`, `InventoryCAMController` |
| `POST /api/inventory/update-inventory-lc` | Tăng/giảm tồn |

Chỉ hỏi team xem có phải cách chuẩn xử lý book mồ côi không. Không dùng khi chưa có xác nhận.

### 3.4 Câu hỏi bắt buộc cho team inventory/IMS

1. Book mồ côi (số book ở tồn kho, không có phiếu) hiện được clear bằng cách nào: màn hình nào, API nào?
2. API đó cần tham số gì (nếu không có `transNum`)?
3. Có thao tác hoàn tác không? Có ghi log người thực hiện không?
4. Có ràng buộc người được phép clear không (quyền, vai trò)?

## 4. Bước 8 — Check lại tồn kho và báo user

| Việc | API / tool | Cần thu thập |
|---|---|---|
| Check lại tồn kho | Dùng lại API ở bước 3 (mục 1.1, 1.2) | Không có API mới |
| Comment Jira | Tool aegis `jira-write.jira_add_comment` (`issue_key`, `comment_body`), mức L3, dùng PAT Jira của người chạy | Đã có trong `docs/specs/_tools/dwf_catalog_atlassian.py`. Chỉ cần chốt mức duyệt cho L3 |

## 5. Tổng hợp cần thu thập

| Ưu tiên | Việc | Ai trả lời |
|---|---|---|
| 1 | Response mẫu của 1.2: có trường số lượng đang book không | Team RSA |
| 2 | Response mẫu của bước 4 (có phiếu, không có phiếu) | Team RSA |
| 3 | Cách clear book mồ côi (mục 3.4) | Team inventory/IMS |
| 4 | Base URL, xác thực, Swagger (mục 0) | Team RSA / DevOps |
| 5 | Mức duyệt cho thao tác ghi (bước 6 và comment Jira, L3) | B |

Sau khi có 1 đến 4, đăng ký 2 tool đọc (tồn kho, tra phiếu book) vào catalog aegis; tool ghi (bước 6) đăng ký sau khi chốt API ở mục 3.
