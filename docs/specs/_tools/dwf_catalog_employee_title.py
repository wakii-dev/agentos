"""The job-title reads of ``dwf_catalog.SERVERS`` that W7 «Xuất dữ liệu» calls in parallel (spec
ams-sr-data-export R-6, #2613): ict-employee-title (Inside FPT Shop, served by aegis — aegis!460) and
lc-employee-title (Inside Long Châu, NOT on aegis yet — aegis#483: dialled through the platform MCP
gateway with the person's own SSO token, BYOT). Split off so the catalog keeps its size budget. Same
tuple shape as ``dwf_catalog.SERVERS``.
"""
from __future__ import annotations

R = "read"

EMPLOYEE_TITLE_READS: list[tuple] = [
    ("ict-employee-title", "Inside FPT Shop — tra chức danh nhân viên", "cả hai",
     "user (SSO người dùng, aegis lc-sso-user; workflow đọc bằng Monitor; chỉ cấp cho use case khai pii — aegis#484)",
     [("getEmployeeTitle", R, "L0 (PII)", "employeeCode (bắt buộc, một mã)",
       "items[{employeeCode, employeeName, jobTitleCode, jobTitleName (chữ tự do, không có cấp bậc chuẩn), warehouseCode, warehouseName}] (0 hoặc 1 dòng; mọi trường trừ employeeCode có thể vắng / null); mã không có ⇒ items [] (không lỗi)")]),
    ("lc-employee-title", "Inside Long Châu — tra chức danh nhân viên", "cả hai",
     "user (SSO người dùng của Monitor, qua cổng MCP của nền tảng — chưa qua aegis tới khi aegis#483 xong; cổng chỉ nhận token người dùng, không nhận danh tính dịch vụ của nền tảng)",
     [("getEmployeeTitle", R, "L0 (PII)", "employeeCode (bắt buộc, một mã)",
       "items[{employeeCode, employeeName, accountName, jobTitleCode, jobTitleName, warehouseCode, warehouseName, organName}] (0 hoặc 1 dòng; giả định giống ICT tới khi aegis#483 đo trên CI); mã không có ⇒ items []")]),
]
