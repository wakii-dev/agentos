# hr-07b — Stage 2 done (Task 6a: lượt dò cấu trúc eContract)

> Spec `docs/specs/hr-07b-econtract-signing-reminder.html` T-6 · issue #2319 · 2026-11-20.
> Chỉ tên trường, kiểu, số dòng, giá trị dạng mã (enum) và dạng chuỗi ngày — không có tên, email, mã hồ sơ.

## Điều kiện đã đạt

- Cổng `econtract_fpt_com` mở `https://econtract.fpt.com/app/` (pack HR khai, R-21, MR !681).
- Phiên `sess_ff254d650315` (HR đăng nhập 15:06, chủ AgentOS `hongvtx`): `/probe` ⇒ `alive / VERIFIED` (`success_pattern`). Giả thuyết T-2 đúng: phiên mở `/app/login` luôn `unknown / SETTLE_CAP_EXHAUSTED`.
- Lượt 1 `run_dde62c0fc2a64910`: cả 3 bước lỗi `rows_path_missing:content; khoá cấp 1: list` ⇒ 3 API trả **mảng JSON trần**. Sửa chung: `rows_path: "."` = cả thân (MR !685, `portal_session_helpers._walk`).
- Lượt 2 `run_257d4911038147eb` (quy trình tạm `hr.hr_07b_doc_thu_econtract_v2_tam_f3c956`): `succeeded`.

## Kết quả lượt 2

| Bước | API | Số dòng | `rows_path` |
|---|---|---|---|
| s01a Chờ phản hồi | `/app/services/envelope/api/envelope/status/processing` | 170 (spill parquet) | `.` |
| s01b Sắp hết hạn | cùng đường + `dueDateStatus ["d","o"]` | 4 | `.` |
| s01c Chờ xử lý | `/app/services/notify/api/notifications/tasks/all` | 37 | `.` |

Phân trang: trả mảng trần, không có `totalElements`/`last` ⇒ dừng ở trang ngắn; trang đầy ở `max_pages` ⇒ lỗi rõ (`more_rows` = True). `size=50`, `max_pages=20` đủ cho 170 dòng.

### Hồ sơ (s01a/s01b — cùng cấu trúc envelope)

- Cấp hồ sơ: `id`, `name` (tên tài liệu), `envNo`, `status` (`processing`), `dueDateStatus` (`d` = sắp hết hạn), `dueInDays` (number), `createdDate`, `flowStartDate`, `lastModifiedDate` (dạng `9999-99-99T99:99:99+99:99`), `signOrder` (true), `owner`, `orgIn`, `requester.contact.{name,email}`.
- `parties[]` (2 bên mỗi hồ sơ): `type` ∈ {`my-organization`, `individual`}, `order` 1/2.
  - Bên `my-organization`: 5 người, `role` ∈ {`reviewer`, `signer`, `stamper`}.
  - Bên `individual` (nhân viên): 1 người, `role = signer`.
- `parties[].recipients[]`: `role`, `status` ∈ {`accepted`, `processing`}, `contact.{name,email,phone}`, `signDate` (`9999-99-99T99:99:99.999+9999`, null khi chưa làm), `order`, `recipientsHistory[]` (`action = replace`, `timeSwap`).

### Việc chờ HR (s01c)

- `id`, `resourceId`, `resourceName`, `status`/`envelopeStatus` (`processing`), `notificationType` (`task`), `role` (`signer`), `createdDate` (`…Z`).
- `recipients[]` (1 người = chính HR): `email`, `status`, `role = signer`, `dueDate`, `attrs.header.fields[]` (4 trường mẫu: 3 `String`, 1 `Date`), `attrs.header.envelopeId`.

## Trả lời OQ

- **OQ-1.**
  - Ngày đóng dấu D = `signDate` của người `role = stamper` thuộc bên `type = my-organization`, khi `status = accepted`.
  - Người ký = bên `type = individual`, người `role = signer`, email ở `contact.email`. Có email nên s03 (tra Inside theo mã NV) **không cần**.
  - Đã ký = `status = accepted` của người ký đó; `processing` = chưa ký.
  - Không cần gọi API chi tiết từng hồ sơ.
  - **Còn mở:** ngày hiệu lực HĐ (`{ngay_hieu_luc}` trong mẫu tin) không thấy ở hồ sơ. Có thể là trường `Date` của mẫu (`attrs.header.fields`), nhưng trường đó chỉ có ở API việc chờ HR. Cần chốt với B/BU: dùng `flowStartDate`, hay bỏ khỏi mẫu tin, hay gọi thêm API mẫu.
- **OQ-2.** Hồ sơ có 2 bên: bên công ty (`my-organization`, có `stamper`) và bên nhân viên (`individual`). Chỉ nhắc người `signer` của bên `individual` — khớp đề xuất.

## Để làm (Task 6b)

- s01a/b/c `rows_path: "."`.
- s02: làm phẳng hồ sơ → `envelope_id` (`id`), `ten_tai_lieu` (`name`), `ngay_dong_dau` (stamper `signDate`), `email` + `da_ky` (signer bên `individual`). Cần op có sẵn chọn phần tử mảng theo điều kiện — kiểm thư viện op trước khi viết (không viết op riêng cho eContract).
- Quy trình tạm `hr.hr_07b_doc_thu_econtract_tam_379186`, `…_v2_tam_f3c956` và `hr.hr_07b_thu_gui_fchat_cho_nguoi_bam_chay_tam_3cc457`: xoá khi xong Task 6b.

## Bổ sung 2026-11-23 — so API chi tiết ↔ API danh sách

- API chi tiết `/app/services/envelope/api/envelope/v2/model/{id}` trả một đối tượng; `parties[]` cùng cấu trúc với API danh sách (`order` đánh số 100/200 thay vì 1/2). Không có mảng lịch sử đóng dấu riêng; `recipientsHistory[]` chỉ là đổi người (`action = replace`, `timeSwap`).
- So 8 hồ sơ s01b (`run_1512dea84daa493f` ↔ `run_a4aa59ba095c4abc`, ghép theo bên + vai trò + thứ tự trong vai trò): **48/48 người nhận khớp `status` + `signDate`**. B chốt: lấy D từ API danh sách, không gọi API chi tiết.
- Mỗi hồ sơ có **2 `stamper`** bên `my-organization` ⇒ D = `signDate` muộn nhất của các `stamper`, chỉ khi tất cả `accepted`.
- Phiên `sess_ff254d650315` không tự làm mới được sau khi `access_token` hết hạn (`run_158e5e7c429a4c38` → `awaiting_login`, kiểm phiên vẫn `alive`); HR đăng nhập lại 23/11 10:08. Nguyên nhân bước làm mới (R-3) chưa rõ — cần log worker EKS.
- Quy trình tạm thêm (xoá khi xong Task 6b): `…_show_keys_719938`, `…_show_keys_1b19c0`, `…_recipients_recipients_88c7c8`, `…_participants_recipien_91d6a8`, `…_parties_documents_fil_998b7f`, `hr.hr_07b_so_ngay_dong_dau_list_vs_chi_tiet_tam_fe80bf`.
