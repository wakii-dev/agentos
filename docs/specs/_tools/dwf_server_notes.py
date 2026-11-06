"""Internal notes on the MCP servers of ``dwf_catalog.SERVERS`` (GitLab #1661).

The catalog display name is what "Kết nối của tôi" lists, so it stays a short product
name; plans, provenance, transport and open questions for the people maintaining the
catalog live here. Never copied into a pack or shown to an end user.
"""
from __future__ import annotations

SERVER_NOTES: dict[str, str] = {
    "jira": "qua aegis, chỉ đọc",
    "jira-files": "qua aegis, đọc tệp đính kèm",
    "jira-files-write": "qua aegis, ghi: đính kèm tệp, nhận ref nền tảng, hub đổi sang base64",
    "jira-requester-read": "qua aegis (đường đọc jira), PAT của người hỏi — chỉ cho bước suy ô trước khi chạy",
    "confluence": "qua aegis, chỉ đọc",
    "jira-write": "qua aegis, ghi",
    "jira-admin": "qua aegis, quản trị quyền",
    "confluence-admin": "qua aegis, quản trị quyền",
    "lc-leave": "qua aegis (server lc-leave), chỉ đọc",
    "lc-leave-request": "qua aegis (server lc-leave-request)",
    "lc-inside-hr": "qua aegis (server lc-inside-hr), chỉ đọc",
    "ict-order-read": "qua aegis (server ict-order-read, ict-be-rsa-v2-service: đơn, snapshot đối chiếu, HĐĐT), chỉ đọc",
    "ict-log-read": "qua aegis (server ict-log-read, Log Center ITBU), chỉ đọc, không body",
    "ict-payment-read": "qua aegis (server ict-payment-read, ict-payment-gateway), chỉ đọc",
    "jira-confluence": "server MCP của AgentOS, code port/copy từ AI Context Engine (AIN)",
    "rsa-by-project": "alias: dispatch sang 1 trong 4 server RSA, cùng hợp đồng",
    "data-warehouse": "xuất data ICT/Vaccine/Nhà thuốc; tên hệ thống chưa nêu",
    "survey-tool": "sub-system dự kiến của AgentOS — hợp đồng chung, planned",
    "fptshop-web": "kênh bán của FRT — MCP do đội FPTShop cung cấp, đang lên kế hoạch",
    "facebook": "bài viết, comment — API chính thức qua MCP gateway ngoài, đang lên kế hoạch",
    "payroll": "tên hệ thống chưa nêu",
}
