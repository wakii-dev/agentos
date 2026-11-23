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
    "lc-hr-profile": "qua aegis (server lc-hr-profile, hồ sơ định danh nhân viên — chỉ cấp cho HR soạn hợp đồng, select allowlist 18 trường), chỉ đọc",
    "ict-order-read": "qua aegis (server ict-order-read, ict-be-rsa-v2-service: đơn, snapshot đối chiếu, HĐĐT), chỉ đọc",
    "lc-rsa-order-read": "qua aegis (server lc-rsa-order-read, lc-rsa-ecom-api: màn chi tiết đơn RSA, không có khách), chỉ đọc",
    "lc-rsa-order-customer-read": "qua aegis (server lc-rsa-order-customer-read, cùng API đơn RSA, CHỈ SĐT + tên + mã khách của đơn — PII cao, cấp có chủ đích), chỉ đọc",
    "lc-promotion-read": "qua aegis (server lc-promotion-read, longchau/promotion-service — web Promotion Thuốc: CTKM theo mã + điều kiện theo id; cần quyền Promotion.View; cấu hình lúc gọi), chỉ đọc",
    "lc-refund-read": "qua aegis (server lc-refund-read, longchau/debitservice — phiếu chi tiền / chi huỷ cọc của đơn theo mã đơn; trạng thái chờ duyệt / đã duyệt / từ chối; điều kiện cấp quyền aegis #314: không cấp chung với tool gửi ra ngoài), chỉ đọc",
    "lc-rsa-order-invoice-read": "qua aegis (server lc-rsa-order-invoice-read, cùng lc-rsa-ecom-api: HĐĐT của đơn như RSA đọc từ FIS, không có người mua; vắng numBill = chưa đọc được HĐ chính thức), chỉ đọc",
    "lc-rsa-order-invoice-buyer-read": "qua aegis (server lc-rsa-order-invoice-buyer-read, cùng API HĐĐT lc-rsa-ecom-api, CHỈ khối người mua của popup Thông tin xuất hóa đơn: MST, tên người mua / đơn vị, SĐT, email, địa chỉ, PO, mã ĐVQHNS, CCCD, hộ chiếu — PII cao, chỉ cấp cho use case AMS), chỉ đọc",
    "lc-voucher-read": "qua aegis (server lc-voucher-read, lc-voucher-integration: tra voucher theo serial; 404 = không tìm thấy), chỉ đọc",
    "lc-loyalty-point-read": "qua aegis (server lc-loyalty-point-read, lc-be-helpdesk-service: lịch sử điểm theo SĐT, ≤ 1000 dòng một trang), chỉ đọc",
    "vac-order-read": "qua aegis (server vac-order-read, RSA VAC vac-rsa-be-v2: đơn tiêm chủng theo mã đơn + mã phiếu khám, số tiền và các mã thanh toán của đơn, dòng mũi tiêm; không khách / nhân viên), chỉ đọc",
    "lc-loyalty-exchange-read": "qua aegis (server lc-loyalty-exchange-read, lc-voucher-integration: bản ghi đổi điểm còn hiệu lực theo mã đơn; đã trả điểm = không trả về), chỉ đọc",
    "ict-log-read": "qua aegis (server ict-log-read, Log Center ITBU), chỉ đọc, không body",
    "ict-product-read": "qua aegis (server ict-product-read, ict-bff-before-order: trang chi tiết sản phẩm và ảnh CMS đã publish; dữ liệu sản phẩm công khai, không PII), chỉ đọc",
    "ict-product-search": "qua aegis (server ict-product-search, ict-fulltext-search-service: đổi mã SKU sang slug), chỉ đọc",
    "ict-payment-read": "qua aegis (server ict-payment-read, ict-payment-gateway), chỉ đọc",
    "ict-einvoice-read": "qua aegis (server ict-einvoice-read, ict-einvoice-integration-api: HĐĐT chính thức / tạm theo mã đơn, đọc thuần phía FRT; MST + tên công ty người mua chỉ với HĐ doanh nghiệp), chỉ đọc",
    "ict-promotion-read": "qua aegis (server ict-promotion-read, ict-promotion-service: cấu hình HIỆN TẠI của CTKM theo mã), chỉ đọc",
    "ict-boom-read": "qua aegis (server ict-boom-read, ict-be-rsa-v2-service: dữ liệu màn In Bom + tồn kho theo kho của shop + ngành / loại hàng của SKU qua product-redis, #2129; không gọi lệnh in), chỉ đọc",
    "ict-pim-category-read": "qua aegis (server ict-pim-category-read, be-pim-product-v2: ngành hàng / loại hàng của SKU; service không tự kiểm token (A0), Kong AI là chốt duy nhất), chỉ đọc",
    "dsms-master-data": "qua aegis (server dsms-master-data, lc-master-data-api), chỉ đọc; service không tự kiểm token (A0), Kong AI là chốt duy nhất",
    "dsms-shop-read": "qua aegis (server dsms-shop-read, lc-master-data-be), chỉ đọc, allowlist trường; chỉ chuỗi Long Châu (templateId cố định)",
    "dsms-shop-write": "qua aegis (server dsms-shop-write, lc-master-data-be), ghi dữ liệu dùng chung; chưa gửi lệnh ghi nào lên DSMS (OQ-3)",
    "ict-pos-order-read": "qua aegis (server ict-pos-order-read, REST agentos-mcps servers/ict-pos-order GET /v1/ict/pos/orders/{orderCode}/status: DB POS chỉ đọc, 2 câu SELECT cố định SyncOms2PosLog → ORDR / ORDR_BK_ARCHIVE, đích DB theo POS_ENV ci | prod; allowlist R-5, chỉ cờ doc_entry_present; prod chờ login chỉ đọc OQ-20), chỉ đọc — spec ams-inc-18-1-aegis AD-17 / AD-18 / AD-23",
    "dsms": "legacy: hợp đồng mock cũ (get_shop, upsert_shop, create_warehouses, get_region) trước ams-dsms-aegis; không workflow nào dùng sau thay đổi này, xoá cùng fixture khi dọn",
    "jira-confluence": "server MCP của AgentOS, code port/copy từ AI Context Engine (AIN)",
    "rsa-by-project": "alias: dispatch sang 1 trong 4 server RSA, cùng hợp đồng",
    "data-warehouse": "xuất data ICT/Vaccine/Nhà thuốc; tên hệ thống chưa nêu",
    "survey-tool": "sub-system dự kiến của AgentOS — hợp đồng chung, planned",
    "fptshop-web": "kênh bán của FRT — MCP do đội FPTShop cung cấp, đang lên kế hoạch",
    "facebook": "bài viết, comment — API chính thức qua MCP gateway ngoài, đang lên kế hoạch",
    "payroll": "tên hệ thống chưa nêu",
    "mkt-admin": "hệ thống Dev Long Châu đang dựng (template MKT, sheet Hệ thống mới); 4 tool do AgentOS đề xuất cho MKT-03, chạy mock tới khi có API trên aegis",
}
