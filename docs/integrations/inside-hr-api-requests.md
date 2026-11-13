# Yêu cầu API gửi team Inside (Inside LC) — workflow HR

> Lập 2026-10-29 · Gửi: team Inside LC · Spec `docs/specs/digital-worker-factory.html`
> · Danh sách dữ liệu còn thiếu: [`open-questions-hr-ams.md`](open-questions-hr-ams.md) (QH-04, CB-01, CB-02).

## Cập nhật 2026-10-30 — chiều giảm do nghỉ việc đã có nguồn

Inside đã có `GET /api/inside/v2/employee-working-info/get-list-resigned-employees?FromDate&ToDate`.
Gọi thẳng bằng `x-api-key` thì trả 200. Từ v2.1 (2026-10-31) AgentOS dùng API này qua aegis, tool
`lc-inside-hr.getResignedEmployees` (`fromDate`/`toDate`, thay `inside.list_resigned_employees`), cho workflow `wf_hr_12a` (trước 2026-11-04: `wf_hr_bhxh_decrease`; spec `docs/specs/hr-12-bhxh-decrease-resigned.html`). Hợp đồng
dữ liệu thật:
- vỏ response là `{totalEmployee, data:[…]}`, trong đó `data` là **mảng** (swagger ghi object);
- ngày là chuỗi `dd/MM/yyyy`;
- `socialInsuranceCode` có thể là `""` và `positionSalary` có thể là `null`;
- `socialInsuranceRate` có dạng `"<n>PT"`.

Yêu cầu còn lại với team aegis / Inside:
1. **aegis:** đăng ký `get-list-resigned-employees` thành tool trên `lc-inside-service`, giữ API key tại
   aegis, cấp quyền `UC-AO-001`. Hiện gọi qua aegis đang trả `403 UC-AO-001 not allowed`.
2. **Inside:** giải nghĩa mã `socialInsuranceRate` (32% và 0,5% ứng với mã nào). Trả lời vì sao
   `socialInsuranceCode` và `positionSalary` đang trống trên CI. Cho biết danh sách có lẫn người nghỉ
   hưu không.
3. **Chiều tăng:** API 1 bên dưới thu hẹp lại, chỉ còn các loại tăng (`new_hire`, `return_to_work`,
   `salary_change`) và giảm vì thai sản / nghỉ không lương.

## Bối cảnh

Đã rà swagger Inside LC trên CI (`http://ci-inside-service.lc.frt.local/swagger/v2/swagger.json`,
InsideLCAPI 6.0.1, 212 path) ngày 2026-10-29. Hai workflow HR cần dữ liệu mà API hiện có chưa đáp ứng:

| Workflow | Tool AgentOS cần | Vì sao API hiện có chưa đủ |
|---|---|---|
| WF-HR-12 Tăng/giảm BHXH | `inside.list_employee_changes` | Không có API biến động lao động theo kỳ; không có trường BHXH nào (số sổ, mức lương đóng). Gần nhất: `get-list-employee-quit-by-today` (chỉ hôm nay), `get-list-employee-final-month-by-shop` (theo shop, không loại biến động), `employee/profile` (chỉ hồ sơ của chính người gọi). |
| WF-HR-02 Đối chiếu file tay C&B | `payroll.list_payroll_rows` | `salary/get-salary-detail` tra 1 người/lần, trả cây hiển thị (`title/value/color/children`, `value` là chuỗi), dạng tự xem phiếu lương — chưa rõ HR có được xem lương người khác. |

Quy ước bên dưới theo swagger hiện có: prefix `/api/inside/v2`, query PascalCase, response camelCase,
OAuth2 (identity.frt.vn). Cả hai API **chỉ đọc**. Tên path là đề xuất — team Inside chọn tên cuối.

---

## API 1 — Danh sách biến động lao động trong kỳ (kèm dữ liệu BHXH)

**Dùng cho:** WF-HR-12 (sau này WF-HR-07 hợp đồng dùng lại).
**Mục đích:** HR BHXH lấy toàn bộ nhân viên có biến động làm tăng/giảm lao động tham gia BHXH trong
một tháng, để chuyển sang mẫu tăng/giảm và nhập phần mềm BHXH.

```
GET /api/inside/v2/hr/employee-changes
```

| Query param | Kiểu | Bắt buộc | Ý nghĩa |
|---|---|---|---|
| `Period` | string `YYYY-MM` | ✔ | Kỳ biến động — lọc theo **ngày hiệu lực** trong tháng |
| `ChangeType` | string, lặp được | | Lọc loại biến động (enum dưới); trống ⇒ tất cả |
| `RegionCode` | string | | Lọc vùng (HR chạy theo 6 vùng — QH-04) |
| `CompanyCode` | string | | Lọc pháp nhân |
| `Page`, `PageSize` | int | | Phân trang, `PageSize` ≤ 500 |

**Response 200**

```json
{
  "period": "2026-09",
  "totalCount": 132,
  "items": [
    {
      "employeeCode": "string",
      "employeeName": "string",
      "jobTitleCode": "string",
      "jobTitleName": "string",
      "departmentCode": "string",
      "departmentName": "string",
      "regionCode": "string",
      "companyCode": "string",
      "changeType": "new_hire",
      "direction": "increase",
      "effectiveDate": "2026-09-15",
      "contractType": "string",
      "contractStartDate": "2026-09-15",
      "contractEndDate": "2027-09-14",
      "bhxh": {
        "insuranceNo": "string",
        "salaryBasis": 7000000,
        "reason": "string"
      },
      "updatedAt": "2026-09-16T08:00:00+07:00"
    }
  ]
}
```

**Enum `changeType`** (bộ tối thiểu theo nghiệp vụ BHXH — Inside chốt danh sách thật):

| `changeType` | `direction` | Nghiệp vụ |
|---|---|---|
| `new_hire` | increase | Ký HĐLĐ / vào mới |
| `return_to_work` | increase | Đi làm lại sau thai sản / nghỉ không lương |
| `salary_change` | adjust | Điều chỉnh mức lương đóng |
| `resignation` | decrease | Nghỉ việc |
| `maternity` | decrease | Nghỉ thai sản |
| `unpaid_leave` | decrease | Nghỉ không lương ≥ 14 ngày |

**Yêu cầu**

- Quyền theo token người dùng: chỉ trả nhân viên trong phạm vi HR đó quản lý (công ty/vùng); ngoài phạm vi ⇒ 403, không trả rỗng.
- Trường không có ⇒ `null` (không `""`) — AgentOS dùng giá trị trống để đánh dấu dòng thiếu.
- Ổn định: gọi lại cùng kỳ ⇒ cùng danh sách, sắp theo `effectiveDate`, `employeeCode`.
- PII (NĐ 13/2023): số sổ BHXH và mức lương là dữ liệu nhạy cảm — chỉ trả đúng các trường trên, không CCCD/địa chỉ/SĐT.

**Câu hỏi cho Inside / HR BHXH**

1. Số sổ BHXH và mức lương đóng có nằm trong Inside không? Nếu ở hệ thống khác, là hệ thống nào?
2. `effectiveDate` lấy theo quyết định hay theo hợp đồng?

---

## API 2 — Bảng lương theo kỳ cho nhóm nhân viên (phía HR)

**Dùng cho:** WF-HR-02 (đối chiếu file tay C&B: `employee_id, period, item, amount` với hệ thống).

```
POST /api/inside/v2/hr/payroll/rows
```

**Body**

```json
{
  "period": "2026-09",
  "employeeCodes": ["string"],
  "itemCodes": ["string"]
}
```

| Trường | Bắt buộc | Ý nghĩa |
|---|---|---|
| `period` | ✔ | Kỳ lương `YYYY-MM` |
| `employeeCodes` | ✔ | ≤ 1000 mã/lượt (lấy từ file tay) |
| `itemCodes` | | Lọc khoản; trống ⇒ mọi khoản |

**Response 200** (bảng phẳng, mỗi dòng một khoản)

```json
{
  "period": "2026-09",
  "payrollStatus": "closed",
  "rows": [
    {
      "employeeCode": "string",
      "itemCode": "PC_DIEN_THOAI",
      "itemName": "Phụ cấp điện thoại",
      "amount": 500000,
      "currency": "VND",
      "source": "system"
    }
  ],
  "notFound": ["string"]
}
```

**Yêu cầu**

- `amount` là **số**, không chuỗi đã format; không trả `color`/cây hiển thị.
- `itemCode` ổn định + có danh mục khoản kèm theo (CB-01/CB-02) để khớp cột `item` của file tay.
- `payrollStatus` (`open`/`closed`): kỳ chưa chốt thì AgentOS cảnh báo khi đối chiếu.
- Mã không tìm thấy ⇒ vào `notFound`, không bỏ qua im lặng.
- Quyền: chỉ role Phòng Tiền lương, giới hạn theo công ty; khác ⇒ 403. Ghi audit mỗi lượt (ai, kỳ, số mã).

---

## Cách giao cho AgentOS

Theo ADR-0095: đăng ký hai API lên **aegis** (như `leave/types`, `leave/requests` đã làm), token người
dùng, rồi điền URL aegis cho `ci` / `uat` / `prod` vào sheet **Môi trường** của
[`mcp-requirements.xlsx`](mcp-requirements.xlsx). Khi có, AgentOS:

- map API 1 → `inside.list_employee_changes`, API 2 → `list_payroll_rows` (chuyển từ server `payroll` sang `inside`);
- cập nhật `docs/specs/_tools/dwf_catalog.py`, fixture mock, sinh lại `mcp-requirements.*` / `mcp-tool-contracts.html`;
- đánh dấu QH-04 / CB-02 trong `open-questions-hr-ams.md`, chạy lại golden WF-HR-12 / WF-HR-02.
