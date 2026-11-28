"""The FPT Shop (Inside ICT) HR reads of ``dwf_catalog.SERVERS``: the aegis twins of lc-inside-hr /
lc-hr-long-leave that HR-12a..12f call at FPT Shop (spec hr-12-fptshop-tenant, #2540; aegis MR !436). Same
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
]
