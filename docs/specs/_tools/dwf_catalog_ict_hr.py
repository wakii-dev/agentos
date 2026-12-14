"""The FPT Shop (Inside ICT) HR reads of ``dwf_catalog.SERVERS``: the aegis twins of lc-inside-hr /
lc-hr-long-leave that HR-12a..12f call at FPT Shop (spec hr-12-fptshop-tenant, #2540; aegis MR !436), and
ict-hr-profile, the twin of lc-hr-profile that HR-07a calls at FPT Shop (spec hr-07-fptshop R-2, #2530; aegis MR !441). Same
tools, arguments and levels as the Long Châu rows; the outputs are the fields the aegis response.select
returns. Split off so the catalog keeps its size budget. Same tuple shape as ``dwf_catalog.SERVERS``.
"""
from __future__ import annotations

R = "read"

ICT_HR_READS: list[tuple] = [
    ('ict-inside-hr', 'Inside FPT Shop — nghỉ việc, HĐLĐ đầu, đổi lương', "fptshop", 'user (token người dùng, aegis kiểm lc-sso-user tenant fsh; chỉ cấp cho use case HR khai pii)', [
        ('getResignedEmployees', R, 'L0 (PII)', 'fromDate, toDate (YYYY-MM-DD, bắt buộc, khoảng lastDay)', 'totalEmployee, data[{employeeCode, employeeName, socialInsuranceCode, dateOfBirth, gender, idCardNumber, jobCode, jobName, shopOrganAddress, wardCode, lastDay, positionSalary, socialInsuranceRate}] (response.select của aegis; mọi trường nullable, "" và null đều là thiếu)'),
        ('getFirstContractEmployees', R, 'L0 (PII)', 'fromDate, toDate (YYYY-MM-DD, bắt buộc, khoảng contractSignDate)', 'totalEmployee, data[{employeeCode, employeeName, socialInsuranceCode, dateOfBirth, gender, idCardNumber, jobCode, jobName, shopOrganAddress, wardCode, contractSignDate, positionSalary, dualInsuranceFlag, permanentAddress, permanentWard, phoneNumber1}] (response.select của aegis; mọi trường nullable, "" và null đều là thiếu)'),
        ('getSalaryChangeEmployees', R, 'L0 (PII)', 'currentDate (YYYY-MM-DD, bắt buộc, ngày tham chiếu; Inside chọn NV đổi lương vị trí)', 'totalEmployee, data[{employeeCode, employeeName, socialInsuranceCode, dateOfBirth, gender, idCardNumber, jobCode, jobName, shopOrganAddress, wardCode, positionSalaryN1, positionSalaryN2, socialInsuranceRate, permanentAddress, permanentWard}] (response.select của aegis; mọi trường nullable, "" và null đều là thiếu)'),
    ]),
    ('ict-hr-maternity', 'Inside FPT Shop — nghỉ thai sản, hết thai sản', "fptshop", 'user (token người dùng, aegis kiểm lc-sso-user tenant fsh; chỉ cấp cho use case HR khai pii và phi)', [
        ('getMaternityLeaveEmployees', R, 'L0 (PII, sức khoẻ)', 'fromDate, toDate (YYYY-MM-DD, bắt buộc, khoảng maternityLeaveDate)', 'totalEmployee, data[{employeeCode, employeeName, socialInsuranceCode, dateOfBirth, gender, idCardNumber, jobCode, jobName, shopOrganAddress, wardCode, maternityLeaveDate, positionSalary, socialInsuranceRate}] (response.select của aegis; mọi trường nullable, "" và null đều là thiếu)'),
        ('getMaternityEndEmployees', R, 'L0 (PII, sức khoẻ)', 'fromDate, toDate (YYYY-MM-DD, bắt buộc, khoảng maternityEndDate = ngày hết thai sản)', 'totalEmployee, data[{employeeCode, employeeName, socialInsuranceCode, dateOfBirth, gender, idCardNumber, jobCode, jobName, shopOrganAddress, wardCode, maternityEndDate, positionSalary, dualInsuranceFlag, permanentAddress, permanentWard, phoneNumber1}] (response.select của aegis; mọi trường nullable, "" và null đều là thiếu)'),
    ]),
    ('ict-hr-long-leave', 'Inside FPT Shop — nghỉ ốm / không lương >14 ngày', "fptshop", 'user (token người dùng, aegis kiểm lc-sso-user tenant fsh; chỉ cấp cho use case HR khai pii và phi)', [
        ('getLongLeaveEmployees', R, 'L0 (PII, sức khoẻ)', 'month (số nguyên 1-12, bắt buộc), year (số nguyên, bắt buộc); Inside chọn NV nghỉ ốm dài ngày / không lương trong tháng đó', 'totalEmployee, data[{employeeCode, employeeName, leaveTypeCode, leaveFrom, socialInsuranceCode, dateOfBirth, gender, idCardNumber, jobCode, jobName, shopOrganAddress, wardCode, positionSalary, socialInsuranceRate}] (response.select của aegis; mọi trường nullable, "" và null đều là thiếu)'),
    ]),
    ('ict-hr-profile', 'Inside FPT Shop — hồ sơ nhân viên soạn HĐLĐ', "fptshop", 'user (token người dùng, aegis kiểm lc-sso-user tenant fsh; chỉ cấp cho use case HR soạn HĐLĐ khai pii)', [
        ('getEmployeeProfilesByCodes', R, 'L0 (PII)', 'employeeCodes (chuỗi 1–500 mã nối bằng ",", không khoảng trắng — AgentOS nối danh sách, x-agentos-list-separator)', 'items[{18 trường như lc-hr-profile, ngày vào công ty ở companyStartDate (aegis select từ fptShopStartDate), không có longChauStartDate; thêm contractNumber, currentContractStartDate — số và ngày bắt đầu HĐLĐ hiện tại cho phụ lục, chờ aegis select (T-18)}] (mã không có bị bỏ qua; không mã nào có ⇒ lỗi 404, lượt dừng; định dạng ngày của endpoint này chưa đo trên Inside ICT)'),
    ]),
]

#: ams-inc-09-1-aegis 12.B/12.C (#2176, INC-09.1 1.7.0): the two read servers go DIRECTLY to the ICT
#: APIs on the CI Kong (no agentos-mcps service): rows are the aegis passthrough projected by
#: response.select — no envelope; orderCode exact-filter and every data flag are computed in the
#: workflow expressions (R-51).
ICT_RETURN_WARRANTY_READS: list[tuple] = [
    ("ict-warranty-read", "FPTShop — đọc hợp đồng gói bảo hành", "fptshop", "user (token người dùng, aegis kiểm lc-sso tenant fsh)", [
        ("getWarrantyTransactionsByOrderCode", R, "L0", "orderCode (bắt buộc, MỘT mã đơn dạng chuỗi 20–25 chữ số — frt-guard tool-args, ADR-029; aegis !538 #558)", "items[{orderCode, warrantyItemCode, warrantyItemName, statusCode (0 Insert, 1 Hoàn tất, 2 Đã trả hàng), statusName, providerName, startDate, endDate, transType, contractNumberProvider}] (10 khoá thô; số hợp đồng bị bỏ ngay ở s03b, không IMEI / khách)"),
    ]),
    ("ict-return-read", "FPTShop — đọc đơn trả hàng", "fptshop", "user (token người dùng, aegis kiểm lc-sso tenant fsh)", [
        ("getReturnOrdersByOrderCode", R, "L0", "orderCode (bắt buộc, 20–25 chữ số — frt-guard tool-args, ADR-029; status=all cố định)", "items[{orderCode, Return{OrderReturnId, OrderReturnCode, Status (1/2/3 chưa hoàn tất, 4 hoàn thành, 13 đã hủy), StatusName, CreatedDate, ShopName, Details[{warrantyDetails[{itemCode, itemCodeRoot}]}]}}] (bản ghi OrderReturnIndex thô; Return vắng ⇒ incompleteData do workflow tính; không khách / nhân viên / thanh toán / barcode)"),
    ]),
]
