"""Catalog for the digital-worker-factory generators: system map, MCP server/tool catalog, external
systems, and the reviewed skill-row -> tool bindings (``dwf-tool-bindings.json``). Imported by
``gen-dwf-inventory.py`` (spec tables) and the MCP endpoint-requirements builder, so both read ONE
catalog and ONE binding table. Bindings are reviewed data, not inferred: ``bind()`` fails loud on a
missing row, a changed skill text, or an unknown server/tool.
"""
from __future__ import annotations

import json
import sys
from functools import lru_cache
from pathlib import Path

BINDINGS = Path(__file__).resolve().parent / "dwf-tool-bindings.json"
#: Repo root (docs/specs/_tools → repo): where the platform contract helpers live.
REPO_ROOT = Path(__file__).resolve().parents[3]

# channel: mcp = internal company system via an MCP server (mcp-enabler)
#          ext = external system via the Cowork browser extension (record/replay)
#          platform = AgentOS itself (approval step, Portal, KB, masterdata, dataset)
#          upload = a file the user hands in (form_upload)
#          tbd = system not named in the template (Open Question)
MCP, EXT, PLATFORM, UPLOAD, TBD = "mcp", "ext", "platform", "upload", "tbd"

SYSTEM_MAP: dict[str, list[tuple[str, str]]] = {
    "Jira": [("jira-confluence", MCP)], "jira": [("jira-confluence", MCP)],
    "Jira/Outlook": [("jira-confluence", MCP), ("mail", MCP)],
    "Jira/FPTChat": [("jira-confluence", MCP), ("fpt-chat", PLATFORM)],
    # SR-10.1 (spec mcp-aegis-jira-confluence R-4): Jira/Confluence via aegis, Tailieu as is
    "Jira/conflu/Tailieu": [("jira", MCP), ("confluence", MCP), ("jira-write", MCP),
                            ("jira-admin", MCP), ("confluence-admin", MCP), ("doc-library", MCP)],
    "Confluence": [("jira-confluence", MCP)],
    "RSA Thuốc": [("rsa-pharmacy", MCP)], "RSA/mRSA Thuốc": [("rsa-pharmacy", MCP)], "RSA LC": [("rsa-pharmacy", MCP)],
    "RSA Vaccine": [("rsa-vaccine", MCP)], "RSA VAC": [("rsa-vaccine", MCP)],
    "RSA ICT": [("rsa-ict", MCP)], "mRSA ICT": [("rsa-ict", MCP)],
    "RSA Ecom": [("rsa-ecom", MCP)], "RSAECOM": [("rsa-ecom", MCP)],
    "RSA ECOM": [("rsa-ecom", MCP)], "Web RSA Ecom": [("rsa-ecom", MCP)],
    # project-dependent RSA (chain resolved from the ticket's project at run time)
    "RSA": [("rsa-by-project", MCP)], "RSA/mRSA": [("rsa-by-project", MCP)],
    "Web RSA": [("rsa-by-project", MCP)], "Web RSA/ App mRSA": [("rsa-by-project", MCP)],
    "RSA/ Notify": [("rsa-vaccine", MCP), ("ptt-notify", MCP)],
    "SMS: PTT Cuộc gọi: RSA Vaccine": [("ptt-notify", MCP), ("rsa-vaccine", MCP)],
    "Báo cáo quỹ": [("fund-report", MCP)],
    "Promotion": [("promotion", MCP)], "Web Promotion": [("promotion", MCP)],
    "PIM": [("pim", MCP)], "POS": [("pos", MCP)], "AR": [("ar", MCP)],
    "PTT": [("ptt-notify", MCP)], "Outbound": [("outbound-fsell", MCP)],
    "ePayment": [("epayment", MCP)], "DSMS": [("dsms-master-data", MCP), ("dsms-shop-read", MCP), ("dsms-shop-write", MCP)], "IAM": [("iam", MCP)],
    "Tool 87333": [("tool-87333", MCP)], "Uservices": [("uservices", MCP)],
    "CMS": [("cms", MCP)], "MRP": [("mrp", MCP)], "Outside": [("outside", MCP)],
    "OmniSupport": [("omni", MCP)], "Mail": [("mail", MCP)],
    "FPTChat": [("fpt-chat", PLATFORM)], "FPT Chat": [("fpt-chat", PLATFORM)],
    "Tím FPT Chat": [("fpt-chat", PLATFORM)],
    "Email/FPT Chat của TA": [("mail", MCP), ("fpt-chat", PLATFORM)],
    "Email; FPT Chat": [("mail", MCP), ("fpt-chat", PLATFORM)],
    "Email; FPT Chat (NV không có mail)": [("mail", MCP), ("fpt-chat", PLATFORM)],
    "Inside": [("inside", MCP)], "insidepharmacy (báo cáo ID=4205)": [("inside", MCP)],
    "SSC": [("ssc", MCP)], "eContract": [("econtract", MCP)],
    "eContract; Tím FPT Chat": [("econtract", MCP), ("fpt-chat", PLATFORM)],
    "EHO": [("eho", MCP)], "Long Chill": [("long-chill", MCP)],
    "Long Chill / FPT Chat": [("long-chill", MCP), ("fpt-chat", PLATFORM)],
    "Google Sheet, SharePoint, Bapp, Job website": [
        ("sharepoint", MCP), ("bapp", MCP), ("google-sheets", EXT), ("job-sites", EXT)],
    "Iviec; pool ứng viên (HR-01)": [("job-sites", EXT), ("candidate-pool", PLATFORM)],
    "Hệ thống tiền lương (nguồn không nêu tên)": [("payroll", MCP)],
    "Nguồn dữ liệu chuỗi": [("data-warehouse", MCP)],
    "Công cụ survey (chưa nêu)": [("survey-tool", TBD)],
    "Kênh chat ứng viên (chưa nêu)": [("candidate-chat", TBD)],
    "Danh sách blacklist (nơi lưu chưa nêu)": [("candidate-blacklist", TBD)],
    "Kho lưu trữ chung (chưa xác định)": [("candidate-pool", PLATFORM)],
    "Pool ứng viên (HR-01); JD": [("candidate-pool", PLATFORM)],
    # S3i-gen (B 2026-10-25): social platforms through their official API behind the
    # EXTERNAL MCP gateway (spec mcp-external-gateway, ZONE below); FPTShop Web/App is FRT's
    # own system (planned MCP for the FPTShop team); no-API portals stay device replay (EXT)
    "Facebook": [("facebook", MCP)], "Portal của từng NVC": [("carrier-portals", EXT)],
    "Web/App FPTShop": [("fptshop-web", MCP)],
    "Phần mềm BHXH": [("bhxh-software", EXT)],
    "Excel": [("excel-file", UPLOAD)],
    "AgentOS Portal": [("agentos", PLATFORM)], "Portal": [("agentos", PLATFORM)],
    "AgentOS": [("agentos", PLATFORM)], "KB AgentOS": [("agentos-kb", PLATFORM)],
    "KB chat / FPT Chat": [("agentos-kb", PLATFORM), ("fpt-chat", PLATFORM)],
    "Masterdata": [("ams-masterdata", PLATFORM)], "Hệ thống quản trị Marketing": [("mkt-admin", MCP)],  # MKT-03
    "—": [],
}

# ── MCP server catalog (internal systems): (key, display, tenant hint, token, [ (tool, effects, level, inputs, outputs) ])
#    Which skill row calls which tool is NOT inferred here: reviewed data in dwf-tool-bindings.json (bind()).
R, W = "read", "write"
sys.path.insert(0, str(Path(__file__).resolve().parent))
from dwf_catalog_atlassian import ATLASSIAN_SERVERS  # noqa: E402
from dwf_catalog_logs import LOG_SERVERS  # noqa: E402
from dwf_catalog_mkt import MKT_PLANNED, MKT_SERVERS  # noqa: E402
from dwf_catalog_lc_reads import LC_AEGIS_READS  # noqa: E402
from dwf_catalog_ict_hr import ICT_HR_READS, ICT_RETURN_WARRANTY_READS  # noqa: E402
from dwf_catalog_employee_title import EMPLOYEE_TITLE_READS  # noqa: E402
SERVERS: list[tuple[str, str, str, str, list[tuple]]] = [
    ("jira-confluence", "Jira + Confluence", "cả hai", "skill_owner_secret (PAT Jira / PAT Confluence của owner)", [
        ("jira_search", R, "L0", "query | jql, top_k (JQL trực tiếp, port từ AI Context Engine)", "issues[{key, summary, status, priority, duedate, updated, assignee, reporter}]"),
        ("jira_get_issue", R, "L0", "issue_key", "fields{priority, 7 trường monitor, …}, comments[{author, created, body}], attachments[{id, filename, mime_type}], links[]"),
        ("jira_get_attachment", R, "L0", "issue_key, attachment_id", "text | base64"),
        ("jira_add_comment", W, "L2", "issue_key, comment_body (theo mẫu; có PII ⇒ workflow phải có bước duyệt)", "comment_id"),
        ("jira_update_issue", W, "L3", "issue_key, fields{pl, label, epic, assignee, duedate, monitor, chain, summary, description} (id custom field lấy qua jira_list_project_fields)", "updated"),
        ("jira_transition", W, "L3", "issue_key, transition_name", "status"),
        ("jira_list_project_fields", R, "L0", "project_key, issue_type", "fields[{id, name}]"),
        ("jira_create_issue", W, "L2", "project_key, issue_type, summary, labels[]?, fields{}  (chỉ tạo ticket mới, không sửa dữ liệu có sẵn)", "issue_key"),
        ("get_confluence_page", R, "L0", "page_id | title, space", "text"),
        ("add_attachment", W, "L2", "issue_key, artifact_ref (MinIO), filename, mime_type  — không có trong AI Context Engine, viết mới", "attachment_id"),
        ("get_user_access", R, "L0", "username, project_key | space_key  — không có trong AI Context Engine, viết mới", "account_status, first_login_at, groups[]"),
        ("grant_user_access", W, "L3", "username, group, project_key | space_key  — không có trong AI Context Engine, viết mới", "granted, audit_ref"),
        ("update_page", W, "L3", "page_id, body_ref  — không có trong AI Context Engine, viết mới", "version"),
    ]),
    ("doc-library", "Tailieu (thư viện tài liệu nội bộ)", "cả hai", "user", [
        ("get_user_access", R, "L0", "username", "account_status, groups[]"),
        ("grant_user_access", W, "L3", "username, group", "granted, audit_ref"),
    ]),
    # spec mcp-aegis-jira-confluence (ADR-0095): Jira/Confluence served by aegis as five
    # servers split read / write / admin; contracts tools/mcp_mock/fixtures/<server>.json.
    # Only the tools a workflow binds are listed. jira_get_project_role lists every member
    # of a role, so it is bound ONLY to read back a grant the workflow itself just made
    # (R-21: verify after the write), never to look people up before one.
    *ATLASSIAN_SERVERS,
]
_RSA_COMMON = [
    ("get_order", R, "L0", "order_code", "status, customer_code, customer_phone (masked), payment_method, amount_total, payment_lines[{method, amount, voucher_code?}], is_payment, created_at, completed_at, cancelled_at, delivery_status"),
    ("get_return_order", R, "L0", "order_code | return_code", "status, return_method, refund_amount, lines[{sku, qty, amount, warranty_sku?}]"),
    ("get_customer", R, "L0 (PII)", "customer_code | phone", "profile (masked), lcv_code?, tcqg_code?, family_accounts[]"),
    ("list_user_actions", R, "L0", "order_code | customer_code | username, from, to", "actions[{at, user, action}]"),
    ("get_order_lines", R, "L0", "order_code", "lines[{sku, qty, amount, promotion_code?, reward_points?, warranty_sku?}], einvoice_no?"),
]
SERVERS += [
    ("rsa-pharmacy", "RSA Thuốc / mRSA Thuốc (Nhà thuốc Long Châu)", "long_chau", "user", _RSA_COMMON + [
        ("check_order_payment", R, "L0", "order_code  — chạy thử, KHÔNG thanh toán thật", "would_fail, error_message"),
        ("retry_order_payment", W, "L3", "order_code, reason", "status, error?"),
    ]),
    ("rsa-vaccine", "RSA Vaccine / RSA VAC (Tiêm chủng Long Châu)", "long_chau", "user", _RSA_COMMON + [
        ("get_vaccination_history", R, "L0 (PII)", "customer_code", "doses[], appointments[], tcqg_code"),
        ("get_shop", R, "L0", "shop_code", "address, accounts[]"),
        ("list_calls", R, "L0 (PII)", "phone, from, to", "calls[{at, direction, status}]"),
        ("update_customer", W, "L3 (PII)", "customer_code, changes{tcqg_code? (null = gỡ), status?: active|inactive}", "updated_fields[], audit_ref"),
        ("push_tcqg_dose", W, "L4", "customer_code, dose_id", "push_status, error?"),
    ]),
    ("rsa-ict", "RSA ICT / mRSA ICT (FPTShop)", "fptshop", "user", _RSA_COMMON + [
        ("check_return", R, "L0", "order_code, lines[]  — chạy thử, KHÔNG tạo giao dịch", "would_fail, error_message"),
        ("submit_return", W, "L3", "order_code, lines[]", "return_code, error?"),
    ]),
    ("rsa-ecom", "RSA Ecom / RSAECOM (đơn web/app)", "cả hai", "user", _RSA_COMMON + [
        ("list_bill_payments", R, "L0 (PII)", "phone, from, to", "transactions[{order_code, type, amount, status}]"),
        ("get_voucher_state", R, "L0", "order_code", "vouchers[{code, state: used|unused}]"),
    ]),
    ("rsa-by-project", "RSA theo dự án của ticket", "theo ticket", "user",
     _RSA_COMMON),
    ("fund-report", "Báo cáo quỹ (BCQ)", "cả hai", "user; client_credentials chỉ đọc cho lịch", [
        ("list_fund_lines", R, "L0", "order_code", "lines[{type: thu|chi, method, amount, voucher_no}]"),
        ("get_daily_fund_compare", R, "L0", "date, chain", "mismatch_count, mismatches[{order_code, diff}]"),
    ]),
    ("bravo", "Bravo (kế toán)", "cả hai", "user", [
        ("list_receipt_vouchers", R, "L0", "order_code", "vouchers[{no, type: thu|chi, amount, pushed_at}]"),
    ]),
    ("promotion", "Promotion / Web Promotion", "cả hai", "user", [
        ("get_promotion", R, "L0", "promotion_code | sku", "channels[], input_conditions, output_conditions, valid_from, valid_to"),
        ("get_voucher_status", R, "L0", "voucher_code | phone, promotion_code?, from?, to?", "vouchers[{code, promotion_code, state, issued_at, used_order?}]"),
    ]),
    ("pim", "PIM (thu hộ / thẻ nạp)", "fptshop", "user", [
        ("get_transaction", R, "L0", "order_code", "type, amount, status, partner_ref"),
    ]),
    ("pos", "POS", "fptshop", "user", [
        ("get_order", R, "L0", "order_code", "status, created_at, completed_at"),
    ]),
    ("ar", "AR (công nợ)", "long_chau", "user", [
        ("get_deposit_refund", R, "L0", "order_code", "ar_order_no, refund_status, amount"),
    ]),
    ("ptt-notify", "PTT / Notify (SMS, ZNS, OTP)", "cả hai", "user", [
        ("list_messages", R, "L0 (PII)", "phone, from, to, channel?", "messages[{at, channel, template, status}]"),
    ]),
    ("outbound-fsell", "Outbound / Fsell (điểm thưởng)", "long_chau", "user", [
        ("list_points_history", R, "L0", "phone | order_code", "lines[{at, type: earn|burn, points, order_code}]"),
    ]),
    ("epayment", "ePayment", "long_chau", "user", [
        ("get_approver", R, "L0", "username | department", "department, manager_username, department_manager"),
        ("list_user_groups", R, "L0", "username", "group_mails[]"),
    ]),
    ("dsms", "DSMS (danh mục shop/kho)", "cả hai", "user", [
        ("get_shop", R, "L0", "shop_code | legal_entity", "legal_entity, region, name, address, main_warehouse, sales_zone, tm_account, business_type, shop_type"),
        ("get_region", R, "L0", "shop_code | region", "region, province, region_provinces[]"),
        ("create_warehouses", W, "L3", "shop_code, connector_code, sub_warehouses[]", "warehouse_ids[]"),
        ("upsert_shop", W, "L3", "shop_code, fields{legal_entity, region, name, address, main_warehouse, tm_account, sales_zone, business_type}", "shop_id, updated_fields[]"),
    ]),
    ("dsms-master-data", "DSMS — danh mục dùng chung", "long_chau", "user (token người dùng, aegis kiểm lc-sso tenant lc)", [
        ("getDsmsMasterData", R, "L0", "TenantName (flc), TemplateCode (Region | Area | WarehouseSubType | WarehouseType | ShopType | CountryRegion)", "items[{code, name, status?, isSLMS?, region{code, name}?, province[{code, name}]?, regulatedProvince[{code, name}]?, provinceInside[{code, name}]?, warehouseType[{code, name}]?}] (mảng trần bọc thành items)"), *[(n, R, "L0", f"TenantName (flc), TemplateCode ({tc}), {a}", "items[{code, name, status?, district{code, name}?, province{code, name}?, regulatedProvince{code, name}?, regulatedWard[{code, name}]?}] (mảng trần bọc thành items)") for n, tc, a in (("findDsmsMasterDataByProvince", "MapDistrict | MapWard", "province (mã tỉnh cũ)"), ("findDsmsMasterDataByDistrict", "MapWard", "district (mã quận)"), ("findDsmsMasterDataByRegulatedProvince", "MapRegulatedWard", "regulatedProvince (mã tỉnh sau sáp nhập)"), ("findDsmsMasterDataByRegulatedWard", "MapWard", "regulatedWard (mã phường sau sáp nhập)"))], *[(n, R, "L0", f"TenantName (flc), TemplateCode ({tc}), {a}", f"items[{{code, name, status?, {o}}}] (mảng trần bọc thành items)") for n, tc, a, o in (("findDsmsMasterDataByArea", "ProvinceInside", "area (mã khu vực)", "area[{code, name}]?, province{code, name}?"), ("findDsmsMasterDataByRegion", "Area", "region (mã vùng)", "region{code, name}?"), ("findDsmsMasterDataByCode", "Region", "code (mã vùng)", "province[{code, name}]?, regulatedProvince[{code, name}]?"))],  # #2580 aegis#465, #2799 aegis#522, #3036 aegis#554
    ]),  # ams-dsms-aegis R-1 (aegis MR !106, lc-master-data-api); filters: aegis#465
    ("dsms-shop-read", "DSMS — tra shop và kho", "long_chau", "user (token người dùng, aegis kiểm lc-sso tenant lc)", [
        ("findDsmsShop", R, "L0", "SearchText (mã shop; khớp một phần mã hoặc tên)", "total, items[{id, code, name, status}] (items rỗng = chưa có shop)"),
        ("findDsmsWarehouse", R, "L0", "SearchText (mã shop; code bản ghi kho = mã shop)", "total, items[{id, code, name = mã kết nối, status}] (items rỗng = chưa có kho)"),
        ("getDsmsShop", R, "L0", "shopId (id từ findDsmsShop)", "code, name, status, shopType[], legalEntity, region, area, province, district, ward, address, shortAddress, nameOnBill, shortName, shopScope, wareHouseHO, wareHouseHOMRP, wareHouseHOVaccine, regionInsurance, provinceInside, regionInside, regulatedProvince, regulatedWard, regulatedAddress, regulatedShortAddress, openingDate, grandOpeningDate, closingDate, shopFeatures[], isGDP, isSameHubAddress, cashAccount, cashAccountName (trường tham chiếu = MÃ; không có mật khẩu, liên lạc)"),
    ]),  # ams-dsms-aegis R-1 / R-5 (aegis MR !106, lc-master-data-be)
    ("dsms-shop-write", "DSMS — ghi shop và kho", "long_chau", "user (token người dùng, aegis kiểm lc-sso tenant lc)", [
        ("createDsmsShop", W, "L3", "mỗi trường một tham số (20 bắt buộc: code, name, status, shopType[], nameOnBill, shopScope, legalEntity, address, province, district, ward, region, area, regionInsurance, provinceInside, regulatedProvince, regulatedWard, regulatedAddress, wareHouseHO, wareHouseHOMRP; 13 tuỳ chọn: shortName, shortAddress, regulatedShortAddress, regionInside, isGDP, isSameHubAddress, openingDate, grandOpeningDate, closingDate, wareHouseHOVaccine, shopFeatures[], cashAccount, cashAccountName)", "id, code, name, templateCode"),
        ("updateDsmsShop", W, "L3", "id (từ findDsmsShop), modifyDescription (mã ticket), các trường như createDsmsShop", "id, code, name, templateCode"),
        ("createDsmsWarehouse", W, "L3", "code (mã shop), name (mã kết nối); trạng thái và 9 kho con aegis cố định", "id, code, name, templateCode"),
    ]),  # ams-dsms-aegis R-1 / R-4 (aegis MR !106, lc-master-data-be)
    ("iam", "IAM (phân quyền)", "cả hai", "user", [
        ("get_user_permissions", R, "L0", "username", "roles[], permissions[]"),
        ("grant_permission", W, "L3", "username, role, scope", "granted, audit_ref"),
    ]),
    ("tool-87333", "Tool 87333 (CSKH)", "long_chau", "user — agent KHÔNG được gọi (người làm)", [
        ("transfer_default_phone", W, "L4", "phone, ticket_key", "status"),
        ("cancel_family_account", W, "L4", "phone, ticket_key", "status"),
    ]),
    ("uservices", "Uservices (ticket FIM)", "long_chau", "user", [
        ("create_fim_ticket", W, "L3", "summary, user, department, reason", "ticket_id, url"),
    ]),
    ("cms", "CMS FPTShop", "fptshop", "user", [
        ("get_product_config", R, "L0", "sku", "attributes{}, images[]"),
    ]),
    ("mrp", "MRP", "fptshop", "user", [
        ("classify_skus", R, "L0", "sku[] | po_no", "items[{sku, category, type, brand}]"),
    ]),
    ("outside", "Outside (cổng nhà cung cấp)", "fptshop", "user", [
        ("get_supplier_account", R, "L0", "supplier_code", "account, permission_groups[], brands[]"),
    ]),
    ("omni", "OmniSupport", "cả hai", "user", [
        ("search_comments", R, "L0", "post_url | omni_link | conversation_id, keyword?, from, to", "comments[{id, text_masked, created_at, synced_at}]"),
    ]),
    ("mail", "Outlook / Mail công ty", "cả hai", "user; client_credentials chỉ đọc cho lịch", [
        ("search_messages", R, "L0", "mailbox, query, since", "messages[{id, subject, received_at, body_ref}]"),
        ("send_mail", W, "L2", "to[], subject, body_ref, attachments[] (file PII ⇒ gửi link có kiểm quyền, workflow có bước duyệt)", "message_id"),
        ("send_tracked_mail", W, "L2", "dispatch_id, to[], subject, body_ref, attachments?, cc[]? (người nhận chỉ ở fpt.com)", "status, message_id?, mailbox?, conversation_id?, internet_message_id?, sent_at?"),
        ("download_file", R, "L0", "ref", "content_base64, content_type, size_bytes (tệp sau một ref của hệ thống — nền tảng nạp vào kho đối tượng trước bước sau, AD-S5-2)"),
    ]),
    ("mail-dispatch", "Outlook / Trạng thái gửi thư", "cả hai", "client_credentials", [("get_mail_dispatch", R, "L0", "dispatch_id", "status, message_id?, mailbox?, conversation_id?, internet_message_id?, sent_at?")]),
    ("mail-replies", "Outlook / Phản hồi thư", "cả hai", "client_credentials", [
        ("list_mail_replies", R, "L0", "mailbox, conversation_id, since, until, cursor?", "messages[], cursor?"),
    ]),
    ("inside", "Inside (HR) + insidepharmacy", "cả hai (HR = HO dùng chung)", "user (mock đã có)", [
        ("get_employee_relations", R, "L0 (PII)", "employee_id", "manager, peers[], reports[]"),
        ("list_employee_changes", R, "L0 (PII)", "period, change_type?", "items[{employee_id, full_name, position, department, change_type, effective_date, contract_end_date?, bhxh{insurance_no, salary_basis, reason}?}]"),
        ("list_leave_records", R, "L0 (PII)", "employee_id, from, to", "leaves[{type, from, to}]"),
        ("get_dependents", R, "L0 (PII trẻ em)", "employee_id", "children[{full_name, birth_date, parent_names[]}] (chỉ trả cho bước đối chiếu, không log)"),
        ("fetch_report", R, "L0", "report_id, period", "dataset_ref (MinIO)"),
        ("attach_contract", W, "L3", "employee_id, contract_ref", "document_id"),
        ("import_dependents", W, "L3 (PII trẻ em)", "employee_id, records[]", "imported, errors[{row, reason}]"),
        ("get_headcount", R, "L0", "org_unit, as_of", "org_unit, headcount, by_position[]"),
        # L1 (not L0): the level the shipped pack hr-leave-request.json declares (wf_leave_request).
        ("leave_balance", R, "L1", "employee_id", "balance_days"),
        ("manager_of", R, "L1", "employee_id", "manager_username"),
        ("download_file", R, "L0", "ref", "content_base64, content_type, size_bytes (tệp sau một ref của hệ thống — nền tảng nạp vào kho đối tượng trước bước sau, AD-S5-2)"),
    ]),
    ("ssc", "SSC (ticket HR)", "cả hai (HR = HO dùng chung)", "user; client_credentials chỉ đọc cho trigger", [
        ("search_tickets", R, "L0", "category: bhxh|resignation|recruitment, company_code? (lọc phạm vi tenant — pack HO dùng chung BẮT BUỘC gắn ${tenant.*}), status?, updated_since", "tickets[{id, category, company_code?, status, requester, employee_id?, created_at, sla_due}]"),
        ("get_ticket", R, "L0 (PII)", "ticket_id", "fields{}, attachments[{ref, mime}]"),
        ("add_ticket_comment", W, "L3", "ticket_id, body", "comment_id"),
        ("ticket_create", W, "L3", "type, start_date, days, requester, reason", "ticket_id, status, url"),
        ("download_file", R, "L0", "ref", "content_base64, content_type, size_bytes (tệp sau một ref của hệ thống — nền tảng nạp vào kho đối tượng trước bước sau, AD-S5-2)"),
    ]),
    ("econtract", "eContract", "cả hai (HR = HO dùng chung)", "user", [
        ("get_signed_file", R, "L0 (PII)", "contract_id", "file_ref (MinIO)"),
        ("create_contract", W, "L3 (PII)", "template: hdtv|hdld|plhd, employee_id, fields{}", "contract_id"),
        ("submit_contract_signing", W, "L3", "contract_id, signers[]", "envelope_id"),
        ("list_signing_status", R, "L0", "contract_id | period", "items[{contract_id, status, signed_at?}]"),
        ("download_file", R, "L0", "ref", "content_base64, content_type, size_bytes (tệp sau một ref của hệ thống — nền tảng nạp vào kho đối tượng trước bước sau, AD-S5-2)"),
    ]),
    ("eho", "EHO", "fptshop", "user", [
        ("upload_content", W, "L3", "audience_ref, content_ref  — chỉ nạp nội dung, EHO tự gửi ở bước sau", "batch_id"),
    ]),
    ("long-chill", "Long Chill (app CBNV Long Châu)", "long_chau", "user", [
        ("list_uploads", R, "L0 (PII trẻ em)", "campaign, since", "uploads[{employee_id, file_ref}]"),
        ("send_employee_message", W, "L2", "employee_id, text (theo mẫu)", "message_id"),
        ("download_file", R, "L0", "ref", "content_base64, content_type, size_bytes (tệp sau một ref của hệ thống — nền tảng nạp vào kho đối tượng trước bước sau, AD-S5-2)"),
    ]),
    ("sharepoint", "SharePoint (M365 công ty)", "cả hai", "user", [
        ("list_rows", R, "L0 (PII ứng viên)", "site, list | file_path, since", "rows_ref (MinIO), count, cv_file_refs[]"),
        ("download_file", R, "L0", "ref", "content_base64, content_type, size_bytes (tệp sau một ref của hệ thống — nền tảng nạp vào kho đối tượng trước bước sau, AD-S5-2)"),
    ]),
    ("bapp", "Bapp (nguồn ứng viên nội bộ)", "cả hai", "user", [
        ("export_candidates", R, "L0 (PII ứng viên)", "since", "rows_ref (MinIO), count, cv_file_refs[]"),
        ("download_file", R, "L0", "ref", "content_base64, content_type, size_bytes (tệp sau một ref của hệ thống — nền tảng nạp vào kho đối tượng trước bước sau, AD-S5-2)"),
    ]),
    ("payroll", "Hệ thống tiền lương / C&B", "cả hai (HR = HO dùng chung)", "user", [
        ("list_payroll_rows", R, "L0 (PII lương)", "period, employee_ids[]", "rows_ref (MinIO)"),
        ("download_file", R, "L0", "ref", "content_base64, content_type, size_bytes (tệp sau một ref của hệ thống — nền tảng nạp vào kho đối tượng trước bước sau, AD-S5-2)"),
    ]),
    ("data-warehouse", "Nguồn dữ liệu chuỗi", "cả hai", "client_credentials chỉ đọc, sau duyệt", [
        ("export_by_template", R, "L3 (PII)", "chain, template_ref, period, approval_ref", "file_ref (MinIO), signed_link (hết hạn), row_count"),
        ("download_file", R, "L0", "ref", "content_base64, content_type, size_bytes (tệp sau một ref của hệ thống — nền tảng nạp vào kho đối tượng trước bước sau, AD-S5-2)"),
    ]),
    # PLANNED (factory Wave L). B 2026-10-25 (OQ-WLhr-1): FRT has NO survey system — the
    # survey becomes a future AgentOS sub-system of our own, which will serve this generic
    # survey-result contract. Provider = AgentOS (PROVIDERS): NOT an external team's MCP
    # endpoint (the MCP requirements for external teams leave it out, future list).
    ("survey-tool", "Khảo sát AgentOS", "cả hai (HR = HO dùng chung)", "user", [
        ("list_responses", R, "L0 (PII)", "campaign_id, since?", "rows_ref (MinIO; người đánh giá × người được đánh giá × câu hỏi × điểm), count, pending[{respondent_id, ratee_id}]"),
        ("download_file", R, "L0", "ref", "content_base64, content_type, size_bytes (tệp sau một ref của hệ thống — nền tảng nạp vào kho đối tượng trước bước sau, AD-S5-2)"),
    ]),
    # planned (PLANNED below): the FPTShop team provides it; reads only, like a customer
    ("fptshop-web", "Web/App FPTShop", "fptshop", "user", [
        ("get_product_page", R, "L0", "product_ref (link hoặc mã sản phẩm)", "product{sku, name, price}, promotions_displayed[{promotion_code, name}], payment_methods[], ui_messages[]"),
        ("reproduce_purchase_flow", R, "L0", "product_ref, steps (luồng thao tác)  — chạy thử như khách, KHÔNG tạo đơn thật", "steps[{step, result, message}], error_message, payment_methods[]"),
    ]),
    # zone external (ZONE): official platform API behind the EXTERNAL MCP gateway, never the
    # internal one, never an ask to an internal team
    ("facebook", "Facebook", "cả hai", "client_credentials (ứng dụng của FRT trên MCP gateway ngoài)", [
        ("get_post_comments", R, "L0", "post_link, since?, until?", "comments[{comment_id, text, created_at}]"),
    ]),
    # Inside leave v2 behind aegis (ADR-0095, spec mcp-aegis-inside): upstream tool names are
    # aegis's, not ours. aegis offers them as two servers by capability (kong-routes f59d436).
    # createLeaveRequest is L2 non-destructive (ADR-0096 — the requester's own confirmation;
    # Inside runs its own approval).
    ("lc-leave", "Inside — xem nghỉ phép", "cả hai (HR = HO dùng chung)", "user (token người dùng, aegis đổi sang lc-sso)", [
        ("getLeaveTypes", R, "L0", "(không có)", "employeeCode, leaves[{leaveTypeCode, leaveTypeName, leaveBenefitName, description, maxLeaveDays}]"),
        ("getLeaveRequests", R, "L0 (PII)", "(không có)", "employeeCode, leaves[{leaveTypeName, status, leaveDays, startDate, endDate, ReasonOff, substituteEmployeeCode, substituteEmployeeName}]"),
    ]),
    ("lc-leave-request", "Inside — gửi đơn nghỉ phép", "cả hai (HR = HO dùng chung)", "user (token người dùng, aegis đổi sang lc-sso)", [
        ("createLeaveRequest", W, "L2", "leaveTypeCode, startDate, endDate (dd/MM/yyyy), reasonOff, substituteEmployeeCode?", "[{result, mess}]"),
        ("getEmployeeWarehouses", R, "L0", "(không có)", "kho nhân viên quản lý (aegis chưa công bố schema, OQ-6)"),
        ("getSubstituteEmployees", R, "L0 (PII)", "(không có)", "nhân viên có thể làm thay (aegis chưa công bố schema, OQ-6)"),
    ]),
    ("lc-inside-hr", "Inside — nghỉ việc, thai sản, ký HĐLĐ lần đầu", "cả hai (HR = HO dùng chung)", "user (token người dùng, aegis đổi sang lc-sso)", [("getResignedEmployees", R, "L0 (PII)", "fromDate, toDate (YYYY-MM-DD, bắt buộc, khoảng lastDay)", "totalEmployee, data[{employeeCode, employeeName, lastDay (dd/MM/yyyy), socialInsuranceCode, dateOfBirth (dd/MM/yyyy), gender, idCardNumber, jobCode, jobName, shopOrganCode, shopOrganName, shopOrganAddress, wardCode, boFoFlag (FO|BO), regionCode, regionName, positionSalary?, socialInsuranceRate (\"<n>PT\")}] (\"\" và null đều là thiếu)"),  # hr-12 R-14: replaces inside.list_resigned_employees
        ("getMaternityLeaveEmployees", R, "L0 (PII, sức khoẻ)", "fromDate, toDate (YYYY-MM-DD, bắt buộc, khoảng maternityLeaveDate)", "totalEmployee, data[{employeeCode, employeeName, maternityLeaveDate (dd/MM/yyyy), socialInsuranceCode, dateOfBirth (dd/MM/yyyy), gender, idCardNumber, jobCode, jobName, shopOrganCode, shopOrganName, shopOrganAddress, wardCode, boFoFlag (FO|BO), regionCode, regionName, positionSalary?, socialInsuranceRate (\"<n>PT\")}] (\"\" và null đều là thiếu)"),  # hr-12b R-1 (aegis 61ba24b)
        ("getFirstContractEmployees", R, "L0 (PII)", "fromDate, toDate (YYYY-MM-DD, bắt buộc, khoảng contractSignDate)", "totalEmployee, data[{employeeCode, employeeName, contractSignDate (dd/MM/yyyy), socialInsuranceCode, dateOfBirth (dd/MM/yyyy), gender, idCardNumber, jobCode, jobName, shopOrganCode, shopOrganAddress, wardCode, boFoFlag (FO|BO), regionCode, regionName, positionSalary?, socialInsuranceRate (\"<n>PT\"), dualInsuranceFlag (true|false|null), permanentAddress, permanentWard, phoneNumber1}] (không có shopOrganName; mọi trường nullable, \"\" và null đều là thiếu)"),  # hr-12c R-1 (aegis 17f0dbd)
        ("getMaternityEndEmployees", R, "L0 (PII, sức khoẻ)", "fromDate, toDate (YYYY-MM-DD, bắt buộc, khoảng maternityEndDate = ngày hết thai sản)", "totalEmployee, data[{employeeCode, employeeName, maternityEndDate (dd/MM/yyyy), socialInsuranceCode, dateOfBirth (dd/MM/yyyy), gender, idCardNumber, jobCode, jobName, shopOrganCode, shopOrganAddress, wardCode, boFoFlag (FO|BO), regionCode, regionName, positionSalary?, socialInsuranceRate (\"<n>PT\"), dualInsuranceFlag (true|false|null), permanentAddress, permanentWard, phoneNumber1}] (không có shopOrganName; mọi trường nullable, \"\" và null đều là thiếu)"), ("getSalaryChangeEmployees", R, "L0 (PII)", "currentDate (YYYY-MM-DD, bắt buộc, ngày tham chiếu; Inside chọn NV đổi lương vị trí)", "totalEmployee, data[{employeeCode, employeeName, socialInsuranceCode, dateOfBirth (dd/MM/yyyy), gender, idCardNumber, jobCode, jobName, shopOrganCode, shopOrganAddress, wardCode, boFoFlag (FO|BO), regionCode, regionName, positionSalaryN1?, positionSalaryN2?, socialInsuranceRate (\"<n>PT\"), permanentAddress, permanentWard, phoneNumber1}] (không có ngày thay đổi, dualInsuranceFlag, shopOrganName; mọi trường nullable, \"\" và null đều là thiếu)"),
        ("getCoreEmployeesByShopChange", R, "L0 (PII)", "date (YYYY-MM-DD, bắt buộc, ngày có thay đổi cửa hàng)", "totalEmployee, data[{shopCode, shopName, shopAddress, provinceCode, employeeCode, employeeName, jobTitleCode, jobTitleName, hasPracticeCertificate (boolean), hasChange (boolean), regionName}] (ngày không có thay đổi: totalEmployee 0, data []; trường chuỗi nullable)")]),  # hr-12d R-1 (aegis a435a8a6); hr-12e R-1 (aegis tools.yaml 05/11/2026); hr-16 R-1 (aegis 87929ae; hasChange, regionName #1949)
    # hr-07a AD-27 (aegis MR !165 review): the employee-profile tool is served by its own aegis
    # server (one server per sensitivity level, select allowlist of the 18 fields 07a reads).
    ("lc-hr-profile", "Inside — hồ sơ nhân viên soạn HĐLĐ", "cả hai (HR = HO dùng chung)", "user (token người dùng, aegis đổi sang lc-sso)", [
        ("getEmployeeProfilesByCodes", R, "L0 (PII)", "employeeCodes (chuỗi 1–500 mã nối bằng \",\", không khoảng trắng — AgentOS nối danh sách, x-agentos-list-separator)", "items[{19 trường: employeeCode, employeeName, longChauStartDate, companyStartDate (= longChauStartDate, tên chung hai chuỗi, aegis MR !441), currentContract (mã loại HĐ hiện tại, 4 chữ số, vd 0006), currentContractEndDate (MM/dd/yyyy HH:mm:ss, tháng trước ngày — đo trên CI 13/11, AD-31), dateOfBirth, gender, idCardAddress, idCardNumber, idCardIssueDate (MM/dd/yyyy HH:mm:ss | null, AD-31), idCardIssuePlace, phoneNumber1, fptEmail, jobCode, fptLevel, hasTwoConsecutiveFixedTermContracts (boolean|null), ppxCode, employeeRecordNumber; ngày khác dd/MM/yyyy}] (aegis select; mã không có bị bỏ qua; không mã nào có ⇒ lỗi 404 EMPLOYEE_NOT_FOUND \"Không tìm thấy nhân viên.\", lượt dừng)"),  # hr-07a R-3, v10 AD-21…AD-23, AD-27, v11 OQ-T23, AD-30, AD-31
    ]),
    ("ict-order-read", "FPTShop — đọc đơn hàng và thanh toán", "fptshop", "user (token người dùng, aegis kiểm lc-sso tenant fsh)", [("getOrderByOrderCode", R, "L0", "orderCode (bắt buộc)", "{} = không có đơn (GJSON bỏ trường thiếu); orderCode, orderStatus, orderStatusName, orderType, totalBill, total, totalCustomerDeposit, totalCustomerDepositedAndPaid, totalDepositRemain, isCOD, amountCOD, payments[{paymentCode, isPayment, total, remainingAmount, totalCash, totalVoucher, totalCod, onlineStatus, onlinePartner, methods[{name, paymentMethodId, paymentRequestCode, amount[], details[{amount, createdDate, transactionVendor}]}]}] (vắng / null / [] = chưa có giao dịch), omsPayments[{paymentCode, total, paymentType, paymentStatus, paymentDate}] (ghi nhận OMS, đối chiếu theo paymentCode); mọi trường có thể vắng (allowlist AD-20)"), ("getOrderCheckSnapshot", R, "L0", "orderCode (bắt buộc)", "{} = không có đơn; orderCode, orderStatus, orderStatusName, orderType, createdDate, modifiedDate, commitTime, reasonCancel, createdBy, modifiedBy (mã NV), subTotal, totalDiscount, totalTax, totalBill (sau voucher), totalBillWithoutVoucher, lines[{itemCode, itemName, quantity, unitName, price, discount, discountPromotion, isPromotion, priceAfterDiscount, total, totalBill, lineNum, comboSKU}], promotions[{promotionCode, promotionName, discountCode, discount, isRatio, programType, itemCode, quantity, comboSKU, createdDate}], employees[{employeeCode, step, createdDate, orderCancelChannel}] (chỉ lần cuối mỗi bước); không tên NV/khách"), ("getEInvoiceByOrderCode", R, "L0", "orderCode (bắt buộc)", "version (invoice | preview), invoice{transactionCode, numBill (vắng = chưa cấp số), symBill, form, typeBill, invoiceDate, invoiceType, invoiceTypeName, status, delaySign, delaySignName, taxNumber, creationTime, lastModificationTime}; không có HĐ lẫn bản xem trước ⇒ lỗi 400; không thông tin khách, không link HĐ"), ("getPosOrderStatus", R, "L0", "orderCode (bắt buộc, path, ^[A-Za-z0-9]{20,32}$; mã sai dạng ⇒ 200 found=false — quy trình chặn trước khi gọi)", "{found, target (tên logic đích POS | null), sync_rows[{order_status, order_status_name, doc_type, doc_type_name, order_channel, created_at}] (không giới hạn, mới nhất trước), sync_completed_at (dòng order_status = 4 mới nhất | null), pos{doc_status (N, O, F, D, S, T, W, C, A), status_label (mã ngoài bảng ⇒ null), doc_type, doc_date, created_at, updated_at, shop_code, source (ordr | archive | none)} | null, pos_docs[{cùng cột pos}] (mọi chứng từ theo DocEntry), pos_docs_total, pos_status_conflict (các chứng từ lệch doc_status nhau), doc_entry_present (chỉ cờ)}; không có dòng đồng bộ hoặc mã sai dạng ⇒ found false, pos null, mảng rỗng; không SĐT / khách / MST / địa chỉ / IMEI / nhân viên / số DocEntry; GET /api/v1/ict/pos/orders/{orderCode}/status trên ict-be-rsa-v2-service (route kong-routes/apis/ict-be-rsa-v2-service)"), ("getOrderTraceByOrderCode", R, "L0", "orderCode (bắt buộc)", "{} = không có đơn; orderCode, orderStatus, orderStatusName, orderType, orderIdBase (đi nguyên kiểu), payments[{methods[{name}]}], details[{itemCode, itemName, quantity}], warrantyDetails[{itemCode, itemName, itemCodeRoot}]; không barcode / IMEI, khách, nhân viên, số tiền, mã thanh toán (ams-inc-09-1-aegis 11.L-b)")]), ("ict-product-read", "FPTShop — trang chi tiết sản phẩm và ảnh CMS", "fptshop", "user (token người dùng, aegis kiểm lc-sso tenant fsh)", [("getProductVariant", R, "L0", "slug (bắt buộc; slug UPC hoặc slug SKU ?sku=); channel (tuỳ chọn, chỉ có web = mặc định; aegis đặt header order-channel: 1)", "{} = không có sản phẩm (GJSON bỏ trường thiếu); code (UPC), displayName, slug, skus[{code, displayName, slug, isDefaultSku}]"), ("getProductImages", R, "L0", "slug (bắt buộc); channel (tuỳ chọn, chỉ có web = mặc định; aegis đặt header order-channel: 1)", "{} = không có sản phẩm; primaryImage{url}, isMultiVariant, variant{propertyName, variantAttributes[{value, primaryImage{url}, slideImages[{url}]}]}, variants[{variantAttributes[{primaryImage{url}, slideImages[{url}]}]}] (ảnh theo tổ hợp thuộc tính khi isMultiVariant); mọi trường có thể vắng"), ("getProductDescription", R, "L0", "slug (bắt buộc); channel (tuỳ chọn, chỉ có web = mặc định; aegis đặt header order-channel: 1)", "{} = không có sản phẩm; id (null = CMS không có), code, slug, isPublished, slideImages[], galleryImages[] (URL ảnh cấu hình trên CMS; chỉ bản đã publish; không trả HTML mô tả)"), ("getProductPromotions", R, "L0", "code (bắt buộc); channel (tuỳ chọn, chỉ có web = mặc định; aegis đặt header order-channel: 1)", "{} = không có trên Web/App; promotionCode, promotionName, promotionDisplayName, programType, promotionType, fromDate, toDate, fromHour, toHour, itemCode, itemName, price, discountPrice, finalPrice, status, channels[], totalQuota"), ("getProductAttributes", R, "L0", "slug (bắt buộc; slug kèm ?sku=<SKU> — aegis mã hoá URL); channel (tuỳ chọn, chỉ có web = mặc định; aegis đặt header order-channel: 1)", "{} = không có sản phẩm; skuCode, productType{code, name}, groups[{groupName, attributes[{propertyName, displayName, values[{value, displayValue}]}]}] (thông số trang chi tiết; không icon / link / ảnh)")]), ("ict-pim-portal-read", "FPTShop — PIM portal: SKU, UPC, khung thông số", "fptshop", "user (SSO người dùng, aegis lc-sso-user; workflow đọc bằng Monitor)", [("getSkuBySku", R, "L0", "sku (bắt buộc; 8 chữ số hoặc mã dài máy đổi trả)", "{} = không có SKU; sku, refSKU, upc, productId, isActive, attributeValues[{propertyName, propertyDisplayName, value, name, unit}]; không người tạo / sửa, thời điểm, taxonomies, measures, oldAttributeValues, categories"), ("getUpcByUpc", R, "L0", "upc (bắt buộc, path)", "{} = không có UPC; productId, upc, name, isPublished, isActive, categories[{uniqueId, level}], attributeValues[{propertyName, propertyDisplayName, value, name, unit, productUnitId}]; không người tạo / sửa, thời điểm, refUPC, taxonomies, measures, rootCategories"), ("getSkusByProductId", R, "L0", "productId (bắt buộc); aegis cố định skipCount 0, maxResultCount 50", "totalCount, items[{id, sku, name, isActive, type}] (DTO đo lúc T-2)"), ("getSpecTemplate", R, "L0", "type (SKU | UPC), stepId (1–6), categoryUniqueId, subCategoryUniqueId (bắt buộc); upc (tuỳ chọn)", "[{displayName, componentType, items[{propertyName, label, type, groupName, list[{propertyName, label, type, groupName}]}]}] — khung, không giá trị; không option / placeholder / urlRule")]), ("ict-product-search", "FPTShop — đổi mã SKU sang slug sản phẩm", "fptshop", "user (token người dùng, aegis kiểm lc-sso tenant fsh)", [("getProductsBySkus", R, "L0", "sku (bắt buộc, một mã SKU; aegis đặt vào body {\"skus\":[sku]})", "items[{code, displayName, slug (slug UPC), skus[{sku, slug, displayName, statusOnWeb{displayName}}]}]; SKU không có ⇒ items rỗng")]), ("ict-payment-read", "FPTShop — tra giao dịch thanh toán", "fptshop", "user (token người dùng qua aegis)", [("getPaymentByTransCode", R, "L0", "paymentTransCode, partnerId (bắt buộc)", "{} = không tìm thấy; partnerId, partnerName, orderCode, shopCode, amount, status, paymentCode, paymentRequestCode, paymentMethodId, paymentTransCode, requestTransCode, resultTransCode, installment, createdDate, modifiedDate; không SĐT/vendor/chữ ký/IP/link")]), ("ict-einvoice-read", "FPTShop — đọc hoá đơn điện tử", "fptshop", "user (token người dùng, aegis kiểm lc-sso tenant fsh)", [("getEInvoiceByTransCode", R, "L0", "orderCode (bắt buộc; TransCode)", "HĐ đã phát hành: transactionCode, form, symBill, numBill, typeBill, invoiceType (1 Tạo mới, 2 Thay thế, 3 Huỷ, 4 Điều chỉnh), delaySign (0 Cấp ngay, 2 Cấp sau), invoiceDate, status, statusCQT (mã số), sellerTaxNumber, shopCode, total, buyerTaxNumber + buyerCompany (chỉ HĐ doanh nghiệp); chưa có HĐ ⇒ lỗi 403; không thông tin cá nhân khách, không dòng hàng"), ("getTempEInvoiceByTransCode", R, "L0", "orderCode (bắt buộc; TransCode)", "HĐ tạm (chưa phát hành), cùng trường như getEInvoiceByTransCode; không có ⇒ lỗi 403")]), ("ict-promotion-read", "FPTShop — cấu hình chương trình khuyến mãi", "fptshop", "user (token người dùng, aegis kiểm lc-sso tenant fsh)", [("getPromotionByCode", R, "L0", "promotionCode (bắt buộc)", "cấu hình HIỆN TẠI: code (rỗng = không tìm thấy), name, status, fromDate, toDate, fromHour, toHour, channels, orderTypes, amountCondition{type, minAmount, maxAmount}, shopConditions[{shopCode, fromDate, toDate}], itemInputs[{itemCode, quantity}], itemInputExcludes[mã], paymentConditions[{paymentType, paymentForms}], installmentConditions[{tenures}]; không người tạo/sửa, PIN, phân bổ chi phí"), ("getPromotionRulesByCode", R, "L0", "promotionCode (bắt buộc)", "quy tắc HIỆN TẠI: code (rỗng = không tìm thấy), updateBy (mã NV cập nhật cuối, không tên), creationTime, promotionExcludes[{code, name, promotionExcludeType}] (CTKM loại trừ), outputs[{qualifierCode, operatorCode, quantity, minQuantity, maxQuantity, minValue, maxValue, discount, itemCode, categoryCode, brandCode, giftCode, couponCode, paymentMethodCode}] (điều kiện đầu ra); không giờ cập nhật")]), ("ict-boom-read", "FPTShop — boom giá và tồn kho theo shop", "fptshop", "user (token người dùng, aegis kiểm lc-sso tenant fsh)", [("getBoomStatus", R, "L0", "shopCode, itemCode (bắt buộc; lý do in Thường, cả 3 nhóm boom, một SKU)", "totalCount (0 = không có trong dữ liệu boom của shop), items[{itemCode, itemName, industryCode, industryName, productTypeCode, productTypeName, price, finalPrice, finalPriceHotSale, hotSalePromotionCode (vắng = không có hotsale), priceChangeDate, lastModificationTime, isDemo, templates[{groupCode, code, typePrintBoomCode}]}]; không thuộc tính mẫu, trả góp, chữ KM, phiếu mua hàng, thương hiệu, model"), ("getShopStock", R, "L0", "shopCode, itemCode (bắt buộc; aegis gửi shop ở path + query)", "inventories[{itemCode, whsCode (shop + đuôi 010/060/051/020/090), whsName, onHand, qtyAvailable, onOrder, qtyOrder}]; rỗng = shop không có bản ghi tồn; shop lệch ⇒ lỗi 404"), ("getProductBySku", R, "L0", "sku (bắt buộc, path; không có shop)", "{skuCode, skuName, industryCode (ngành hàng = PIM cấp 1, productSector.uniqueId; 04 = Máy cũ), industryName, productTypeCode (loại hàng = PIM cấp 2, productType.uniqueId), productTypeName}; {} = SKU không có; không rootIndustry / rootProductType (cây khác, không dùng)")]), ("ict-pis-read", "FPTShop — trạng thái giao dịch PIS", "fptshop", "user (token người dùng, aegis kiểm lc-sso tenant fsh)", [("getTransactionStatusByOrderCode", R, "L0", "orderCode (bắt buộc, path)", "{internalReferenceSystem (kênh RSA | RSAEcom), internalReferenceCode (số đơn), internalReferenceStatus, internalReferenceStatusName, shopCode, transactions[{type (loại dịch vụ), transactionClassification, transactionCode (mã GD PIS), transactionStatus (trạng thái NCC, 2 = Đang xử lý), transactionStatusName, lastModificationTime, sku, skuName, providerCode, totalPaid, quantity}]} (allowlist AD-4, mọi trường có thể vắng); không có giao dịch ⇒ lỗi 403 PISCoreAPI:00404; không khách / hợp đồng / IMEI / thẻ cào / SIM / key / người tạo")]), ("ict-pis-portal-read", "FPTShop — tình trạng giao dịch trên PIM", "fptshop", "user (token người dùng, aegis kiểm lc-sso tenant fsh)", [("findTransactionStatusByCode", R, "L0", "keyword (bắt buộc, body; một mã GD FRT hoặc mã đơn 24 số, chỉ chữ-số; aegis cố định skipCount 0, maxResultCount 10)", "{totalCount, items[{transactionCode, internalReferenceCode, partnerTransactionCode, transactionType, transactionStatus, sku, skuName, providerCode, shopCode, creationTime, lastModificationTime, internalReferenceSystem}]} (allowlist §Design.0.3); keyword khớp đuôi mã + trường khác ⇒ workflow lọc dòng khớp chính xác; 200 rỗng ≠ mã không tồn tại; không khách / SĐT / hợp đồng / tiền / nhân viên / SIM")]), ("ict-pim-category-read", "FPTShop — ngành hàng, loại hàng trên PIM", "fptshop", "user (token người dùng, aegis kiểm lc-sso tenant fsh)", [("getProductCategories", R, "L0", "sku (bắt buộc)", "items[{skuCode, skuName, categories[{level (1 ngành hàng, 2 loại hàng), code, name}]}]; rỗng = PIM không có SKU; không rootCategories")]),  # ams-inc-08-1-aegis R-2 + ams-sr-02-1-aegis R-10 / R-15 / R-16 (ict-be-rsa-v2-service; ict-payment-gateway; ict-einvoice-integration-api; ict-promotion-service) + ams-inc-21-1-aegis R-1 (ict-be-rsa-v2-service; be-pim-product-v2) + ams-inc-02-2-aegis R-3 / R-4 (#2389: ict-product-read.getProductAttributes; ict-pim-portal-read = pim-portal, 4 GET, đọc bằng Monitor) + ams-inc-21-1-aegis #2129 (2026-11-16: ngành / loại hàng đọc qua ict-boom-read.getProductBySku = be-rsa-v2 GET /api/v1/sales-consultant/product-redis/{sku}; server ict-pim-category-read không còn bước nào gọi, giữ cho skill đã publish)
    # ams-sr-12-1-aegis D.0.4 (SR-12.1): PO status on MRP + Outside via aegis (kong-routes
    # apis/ict-report-api; aegis MR !541 chưa merge — mock fixtures until then).
    ("ict-po-status-read", "FPTShop — trạng thái PO trên MRP và Outside", "fptshop", "user (token người dùng, aegis kiểm lc-sso tenant fsh)", [
        ("getMrpPoStatus", R, "L0", "poCode (bắt buộc; mã PO tổng PO tổng dạng PO<12 số>_<số> hoặc Id POMRP số)", "code (SUCCESS | PO_NOT_FOUND | SYSTEM_ERROR), message, data{poTong, id, poMrps[{poMrp, supplierCode, poType{code,name}, status{code,name}, approvedAt, outside{required,confirmDeadline}, posPomsTransfer{code,name}, items[{sku, name, industry{code,name}, category{code,name}, brand{code,name}}]}]}; upstream luôn HTTP 200 — kết quả đọc ở code, data null khi lỗi; items có thể rất nhiều dòng (mẫu thật 501)"),
        ("getOutsidePoStatus", R, "L0", "poCode, supplierCode (bắt buộc; supplierCode lấy từ data.poMrps[].supplierCode của MRP)", "code (SUCCESS | PO_NOT_FOUND | NCC_NOT_FOUND | SYSTEM_ERROR), message, data{supplierFound, supplierCode, poMrps[{poMrp, status{code,name}, approvedAt, confirmDeadline, supplierSubmitted, skus[]}], accounts[{active, poVisibility[{poMrp, visible, visibleSkus[]}], permissions[{groupCode, groupName, supplierCode, industry{code,name}, category{code,name} (rỗng = mọi Loại của Ngành), brand{code,name} (rỗng = mọi Nhãn)}]}]}; KHÔNG accounts[].email (aegis select cắt — PII, quyết định owner 14/12)"),
    ]),
    *LOG_SERVERS, *MKT_SERVERS,  # MKT-03: dwf_catalog_mkt · ams-log-trace-multi-chain AD-1 / R-7 (dwf_catalog_logs): <chain>-log-read + <chain>-log-errors
    ("lc-order-read", "Long Châu — đọc đơn hàng", "long_chau", "user (token người dùng, aegis kiểm lc-sso-user tenant lc)", [("getOrderByOrderCode", R, "L0", "orderCode (bắt buộc)", "{count: 0} = không có đơn; count, orderCode, orderStatus, orderStatusName, payment, fulfilment, shipment, orderType, orderChanel, shopCode, shopName, totalBill, total, totalDiscount, createdDate, modifiedDate, commitTime, paymentRequestCode (khoá sang lc-payment-read.getPaymentRequest); mọi trường có thể vắng; không có khách / nhân viên / ngân hàng (kiểu dữ liệu chưa xác minh trên upstream)")]),  # ams-inc-03-1-aegis R-1 (aegis MR !149, chưa deliver)
    ("lc-payment-read", "Long Châu — đọc thanh toán", "long_chau", "user (token người dùng, aegis kiểm lc-sso-user tenant lc)", [("getPaymentRequest", R, "L0", "paymentRequestCode (bắt buộc)", "{} = không tìm thấy; orderCode, paymentCode (khoá sang getPaymentHistory), paymentRequestCode, totalPayment, typePayment, status, paymentRequestStatus, isRepayment, createdDate, modifiedDate; mọi trường có thể vắng (kiểu dữ liệu chưa xác minh trên upstream)"), ("getPaymentHistory", R, "L0", "paymentCode (bắt buộc)", "{} = không tìm thấy; paymentCode, paymentRequestCode, isPayment, isPaymentRequest, status, type, total, totalRealAmount, remainingAmount, paymentDate, createdDate, shopCode, methods{cash, card, transfer, eWallet, eWalletOnline, voucher, cod, installment, debtSale, qr} (số giao dịch, không phải số tiền), transfers[{amount, realAmount, transferNum, referenceBanking, isConfirm, dateTranfer}]; không số tài khoản / chủ tài khoản / ngân hàng / ảnh / nội dung chuyển khoản (kiểu dữ liệu chưa xác minh trên upstream)")]),  # ams-inc-03-1-aegis R-1 / R-2 (aegis MR !149, chưa deliver)
    ("lc-rsa-order-read", "Long Châu — xem đơn hàng RSA", "long_chau", "user (token người dùng, aegis kiểm lc-sso-user tenant lc)", [("getOrderHistory", R, "L0", "orderCode (bắt buộc, 23 chữ số), shopCode", "orderCode, orderStatus (2 = huỷ), orderStatusName, orderType, orderChanel, ecomDisplay (0 = còn ở sale ecom, 1 = đã đẩy về nhà thuốc), fulfilment (1 = chờ, 2 = huỷ, 4 = nhà thuốc đã nhận), pushedShopAt (giờ VN), ecomSource, pushSourceType, shopCode, shopName, createdDate, modifiedDate, commitTime, reasonCancel, createdBy, modifiedBy (mã NV), total, totalDiscount, totalVoucher, totalTax, totalBill, remain, isCOD, amountCOD, voucherSerials[] (vắng khi RSA không ghi serial), timeline[{status, statusName, displayName, originTime, enable}], lines[], promotions[], employees[] (chỉ mã), payment{paymentCode, isPayment, isPaymentCompleted, total, remainingAmount, totalCash, totalVoucher, methods[]}, shipment{}; không có khách; đơn không có / bị ẩn ⇒ lỗi 403; mọi trường có thể vắng")]), ("lc-rsa-order-customer-read", "Long Châu — khách của đơn hàng", "long_chau", "user (token người dùng, aegis kiểm lc-sso-user tenant lc)", [("getOrderCustomer", R, "L0 (PII)", "orderCode (bắt buộc)", "orderCode, custCode, custName, phone (chỉ khách của đơn; đơn không có / bị ẩn ⇒ lỗi 403)")]), ("lc-rsa-order-invoice-read", "Long Châu — hoá đơn điện tử của đơn hàng", "long_chau", "user (token người dùng, aegis kiểm lc-sso-user tenant lc)", [("getOrderInvoice", R, "L0", "orderCode (bắt buộc, 23 chữ số)", "orderCode (có thể 24 chữ số), searchCode, shopCode, typeBill, form, symBill, numBill, invoiceDate, invoiceType, nature, invoiceFormType (2 = chính thức, 1 = xem trước), transType, status, statusCQT (mã số), paymentMethod, currency, totalBeforVAT, vatAmount, totalBill, lines[{lineNum, itemCode, itemName, quantity, unit, price, vat, vatAmount, total}], tax[{vat, totalBeforVAT, vatAmount, total}]; không có người mua; không HĐ chính thức ⇒ câu trả lời rút gọn vắng numBill (không kết luận chưa cấp); đơn không có / không quyền ⇒ lỗi 403; mọi trường có thể vắng")]), ("lc-rsa-order-invoice-buyer-read", "Long Châu — người mua trên HĐĐT của đơn hàng", "long_chau", "user (token người dùng, aegis kiểm lc-sso-user tenant lc)", [("getOrderInvoiceBuyer", R, "L0 (PII)", "orderCode (bắt buộc, 23 chữ số)", "orderCode (có thể 24 chữ số), custCode, taxCode, custBuy (tên người mua hàng), custName (tên đơn vị mua hàng; = custBuy khi cá nhân), phone, email, address, poCode, budgetUnitCode, idNumber, passportNumber (khối người mua của popup Thông tin xuất hóa đơn; đơn không có / không quyền ⇒ lỗi 403; mọi trường có thể vắng)")]), ("lc-inventory-read", "Long Châu — tồn kho sản phẩm theo shop", "long_chau", "user (token người dùng, aegis kiểm lc-sso-user tenant lc)", [("getInventoryItemsShops", R, "L0", "shopCode (bắt buộc), sku (bắt buộc, một MSP)", "items[{sku, skuName, shopCode, whsCode, whsName, quantity, quantityOrder (đã đặt / book), quantityAvailable (có thể bán, có thể âm), quantityUnits[{unitCode, unitName, unitLevel, quanitityExchange, quantity, quantityOrder, quantityAvailable, slHangDiDuong}]}] theo từng kho của shop; kho mà mọi số bằng 0 không trả về (không có dòng = 0); mọi trường có thể vắng")]), ("lc-booking-read", "Long Châu — giao dịch đang book của sản phẩm", "long_chau", "user (token người dùng, aegis kiểm lc-sso-user tenant lc)", [("getBookingTransactionBySkuWhsCode", R, "L0", "sku, shopCode, fromDate, toDate (ISO 8601), pageNumber (từ 1), pageSize (≤ 200) — đều bắt buộc", "items[{id, transNum, transName, transType (1 bán hàng, 5 LCNB), createdDate, sku, whsCode, whsName, quantity, quantityTrans, unitCode, unitName, unitCodeMinLevel, unitNameMinLevel, createdBy, quantityUnits[{unitCode, unitName, unitLevel, quantityExchange, quantity}]}] mới nhất trước; không có trạng thái, không tên người; không có tổng số (đọc tới khi trang ngắn hơn pageSize); rỗng = không có giao dịch đang book; mọi trường có thể vắng")]),  # ams-inc-15-1-aegis R-2 / R-3 (lc-rsa-ecom-api; aegis MR !188); ams-inc-24-1-aegis T-0c (5 khoá ecom, #2536); ams-sr-22-3-aegis R-4 (aegis MR !216), R-10 (MR !223); ams-sr-24-01 R-1 / R-2 (be-rsa-v2-service; aegis MR !320 merged)
    *LC_AEGIS_READS, *ICT_HR_READS, *ICT_RETURN_WARRANTY_READS, *EMPLOYEE_TITLE_READS,  # dwf_catalog_ict_hr: FPT Shop HR-12 twins · dwf_catalog_lc_reads: lc-promotion-read (SR-22.2), lc-refund-read (INC-19.1 #2219), lc-voucher-read
    ("vac-order-read", "Long Châu — đơn tiêm chủng RSA VAC", "long_chau", "user (token người dùng, aegis kiểm lc-sso-user tenant lc)", [("getVaccineOrderByTicket", R, "L0", "orderCode (bắt buộc, path), ticketCode (bắt buộc, mã phiếu khám)", "{} = không đọc được đơn với cặp mã (GJSON bỏ trường thiếu); orderCode, orderStatus, orderStatusName, orderType, isCompleted, totalBill, total, payment, totalDeposit, paymentRequestCode, depositedAmount (khách đã trả), remainingAmount (cần trả thêm), totalBillAfterVoucher, orderPayments[{paymentCode (khoá sang lc-payment-read.getPaymentHistory), paymentAmount, paymentType, paymentStatus, paymentDate, totalBillBase}], paymentMethods[{type, paymentMethod, amount, dateOfPayment}], lines[{itemCode, itemName, quantity, price, total, totalBill, vaccinatedNowTotal, preOrderTotal, preOrderQuantity}] (dữ liệu sức khoẻ, AD-9); mọi trường có thể vắng; không khách / nhân viên / hạch toán / khám sàng lọc"), ("getVaccineOrderByCode", R, "L0", "orderCode (bắt buộc, path)", "cùng các trường với getVaccineOrderByTicket TRỪ depositedAmount và remainingAmount (hai số thuộc về một phiếu khám, đọc theo mã đơn một mình không phải số đã trả của đợt): orderCode, orderStatus, orderStatusName, orderType, isCompleted, totalBill, total, payment, totalDeposit, paymentRequestCode, totalBillAfterVoucher, orderPayments[{paymentCode (khoá sang lc-payment-read.getPaymentHistory), paymentAmount, paymentType, paymentStatus, paymentDate, totalBillBase}], paymentMethods[{type, paymentMethod, amount, dateOfPayment}], lines[{itemCode, itemName, quantity, price, total, totalBill, vaccinatedNowTotal, preOrderTotal, preOrderQuantity}] (dữ liệu sức khoẻ, AD-9); mã đơn không tồn tại ⇒ lỗi (status 403, OMSAPI:00602), không phải {}; mọi trường có thể vắng; không khách / nhân viên / hạch toán / khám sàng lọc")]),  # ams-inc-11-1-aegis T-1 (vac-rsa-be-v2; aegis MR !154); getVaccineOrderByCode: #2848 (INC-11.1 không có mã phiếu khám; aegis MR !515, nhánh feat/vac-order-by-code)
]

#: Network zone of a server (default "internal" = the internal MCP gateway). "external" =
#: the separate external MCP gateway (spec mcp-external-gateway R-8): vendor SaaS reached
#: only through ``agentos-mcp-external-gateway``. Vocabulary = ``mcp_schema_ddl.ZONES``.
ZONE: dict[str, str] = {"facebook": "external"}
#: Servers whose MCP does not exist yet → reason a workflow calling one stays ``tested``
#: (pack_lint ``planned_tool`` refuses ``published``; mapping report + MCP requirements).
PLANNED = {**MKT_PLANNED,
    "fptshop-web": "chờ đội FPTShop cung cấp MCP Web/App FPTShop (planned)",
    "facebook": "chờ MCP gateway ngoài (spec mcp-external-gateway)",
    "survey-tool": "chờ sub-system khảo sát của AgentOS (B 2026-10-25, OQ-WLhr-1)",
}
#: Servers whose contract is designed ahead of a real endpoint (Wave L: survey-tool).
PLANNED_SERVERS = frozenset(PLANNED)
#: Owner/provider of a server when it is NOT an external team (default: the system's team).
#: An AgentOS-provided server is never asked of an external team (MCP requirements list).
PROVIDERS = {"survey-tool": "AgentOS (planned sub-system)"}

# External systems -> Cowork browser extension (record/replay on the user's machine).
EXTERNAL = {
    "carrier-portals": ("Portal từng nhà vận chuyển (NVC)", "Đọc", "Trạng thái vận đơn (INC-06)"),
    "google-sheets": ("Google Sheet (nguồn ứng viên ngoài)", "Đọc", "Gom nguồn ứng viên (HR-01)"),
    "job-sites": ("iViec và các job site", "Đọc", "Gom nguồn ứng viên, báo cáo nguồn (HR-01, HR-03)"),
    "bhxh-software": ("Phần mềm BHXH", "HR tự nộp", "Agent chỉ chuẩn bị file; HR nộp (HR-08, HR-12)"),
    "tcqg-portal": ("Cổng Tiêm chủng Quốc gia (TCQG)", "Đọc / người làm", "Kiểm mũi tiêm đã lên cổng (SR-11, SR-19) — xem OQ"),
    "e-invoice-portal": ("hoadondientu.gdt.gov.vn (hoá đơn điện tử)", "Đọc", "B nêu 2026-10-24; chưa có use case trong 2 template"),
    "google-form": ("Google Form (thu giấy khai sinh hiện tại)", "Đọc", "HR-10 (đang chuyển sang Long Chill)"),
}
SERVER_INDEX = {s[0]: s for s in SERVERS}
TOOL_EFFECT = {(s[0], t[0]): t[1] for s in SERVERS for t in s[4]}
TOOL_LEVEL = {(s[0], t[0]): t[2] for s in SERVERS for t in s[4]}
# Tools used by workflows that already ship as seed packs (not in the xlsx templates).
PACK_TOOL_USE = {("lc-leave-request", "createLeaveRequest"): "wf_leave_request (pack có sẵn)", ("lc-leave", "getLeaveRequests"): "wf_leave_request (pack có sẵn)"}

_BINDINGS: dict | None = None

def _rows() -> dict:
    global _BINDINGS
    if _BINDINGS is None:
        _BINDINGS = json.loads(BINDINGS.read_text(encoding="utf-8"))["rows"]
        bad = [(k, srv, tl) for k, r in _BINDINGS.items() for srv, tls in r["tools"].items()
               for tl in tls if (srv, tl) not in TOOL_EFFECT]
        if bad:
            sys.exit(f"{BINDINGS.name}: unknown server/tool {bad[:5]} — add it to SERVERS or fix the binding")
    return _BINDINGS

def bind(skill: dict) -> dict[str, list[str]]:
    """{server: [tool]} the skill row calls; {} = no MCP call. Rows whose system has an MCP
    channel MUST have a reviewed entry whose 'skill' equals the xlsx text."""
    key = f"{skill['wf']}#{skill['tt']}"
    row = _rows().get(key)
    has_mcp = any(ch == MCP for _, ch in SYSTEM_MAP[skill["system"]])
    if row is None:
        if has_mcp:
            sys.exit(f"{BINDINGS.name}: no binding for {key} ({skill['skill'][:60]!r}) — review and add it")
        return {}
    if row["skill"] != skill["skill"]:
        sys.exit(f"{BINDINGS.name}: {key} skill text changed in the template — re-review the binding")
    return row["tools"]

def reviewed(skill: dict) -> dict | None:
    """The reviewed binding row of a skill row (``bind`` checks it first), else ``None``."""
    return _rows().get(f"{skill['wf']}#{skill['tt']}")

def check_coverage(skills: list[dict]) -> None:
    """Every binding must point at a row that still exists — an orphan means the template
    moved or dropped a step and the reviewed binding would silently stop applying."""
    seen = {f"{s['wf']}#{s['tt']}" for s in skills}
    orphan = sorted(set(_rows()) - seen)
    if orphan:
        sys.exit(f"{BINDINGS.name}: bindings for rows no longer in the template: {orphan[:8]} — re-review")

#: Template "who" value of a step that runs only after a human approval.
AFTER_APPROVAL = "Agent sau duyệt"


INTERNAL_ZONE, EXTERNAL_ZONE = "internal", "external"


def zone_of(server: str) -> str:
    """Zone of a catalog server (:data:`ZONE`; absent = ``internal``)."""
    return ZONE.get(server, INTERNAL_ZONE)


@lru_cache(maxsize=None)
def contract_row(server: str, tool: str) -> tuple[str, str] | None:
    """``(effect, level)`` of a tool declared ONLY by an external-zone tool contract
    (``tools/mcp_mock/fixtures/<server>.json`` with ``"zone": "external"``, read through
    the loader's ``workforce_seed.pack_tools``), ``None`` otherwise. Effect = the MCP
    ``readOnlyHint`` rule and level = THE level function (``mcp_catalog_levels``), the
    same derivation the gateway refresh applies — so a vendor server needs no
    hand-written row here (spec mcp-external-gateway R-8). An internal contract never
    stands in for a catalog row. Imported lazily: only an unknown tool pays for it."""
    if str(REPO_ROOT) not in sys.path:
        sys.path.append(str(REPO_ROOT))
    from services.runtime.tools.mcp_catalog_levels import (
        derived_level, is_destructive, label_from_annotations,
    )
    from services.runtime.workforce_seed.pack_tools import contract_tools, contract_zone

    if contract_zone(server) != EXTERNAL_ZONE:
        return None
    decl = contract_tools(server).get(tool)
    if decl is None:
        return None
    annotations = decl.get("annotations")
    effect, _ = label_from_annotations(annotations)
    level = derived_level(effect, declared=decl.get("delegation_level"),
                          destructive=is_destructive(annotations))
    return effect, level


def tool_row(server: str, tool: str) -> tuple[str, str] | None:
    """``(effect, level "Lx")`` of a tool: its catalog row (authoritative) when present,
    else the external-zone contract (:func:`contract_row`), else ``None`` (unknown)."""
    if (server, tool) in TOOL_EFFECT:
        return TOOL_EFFECT[(server, tool)], str(TOOL_LEVEL[(server, tool)])[:2]
    return contract_row(server, tool)


def gate_level(server: str, tool: str) -> str:
    """The level the approval gate judges a tool at (:func:`tool_row`), floored at L3 for
    a WRITE on an external-zone server (every write that leaves FRT for a vendor SaaS
    needs a human first — spec mcp-external-gateway R-8/§Governance). A contract-derived
    row is external by construction. Unknown tool ⇒ ``KeyError``."""
    row = tool_row(server, tool)
    if row is None:
        raise KeyError((server, tool))
    effect, level = row
    external = zone_of(server) == EXTERNAL_ZONE or (server, tool) not in TOOL_EFFECT
    if effect == W and external and level < "L3":
        return "L3"
    return level


#: Level of a templated notice (comment, mail, message, attachment, new ticket): gated
#: only when the workflow carries personal data (Changelog 2026-10-24, TD-2035).
NOTICE_LEVEL = "L2"


def gated_writes(tools: dict[str, list[str]], *, personal: bool = False) -> list[str]:
    """``server.tool`` of every catalog WRITE gated at L3/L4 (:func:`gate_level`) among
    ``tools`` ({server: [tool]}) — the calls that need an approval of the same workflow before them; with ``personal``
    (the workflow declares personal / sensitive data) also every L2 notice write
    ("thông báo theo mẫu — có PII thì workflow phải có duyệt"). Shared by
    :func:`check_approvals` (template rows), ``scripts/pack_lint.py`` (pack steps) and
    the pack generator's ``--finish``, so they can never disagree. A tool unknown to the
    catalog (nor an external-zone contract, :func:`tool_row`) is not gated here (callers
    report unknown tools on their own)."""
    levels = ("L3", "L4", NOTICE_LEVEL) if personal else ("L3", "L4")
    return [f"{k}.{t}" for k, ts in tools.items() for t in ts
            if (tool_row(k, t) or ("", ""))[0] == W and gate_level(k, t) in levels]


def check_approvals(skills: list[dict]) -> None:
    """Governance gate (L3+ needs a human): in each workflow, a row that runs 'sau duyệt' or
    calls an L3/L4 write tool must come after an approval row of the SAME workflow."""
    bad, approved = [], set()
    for s in skills:
        if s["type"] == "approval":
            approved.add(s["wf"])
            continue
        gated = gated_writes(bind(s))
        if (gated or s["who"] == AFTER_APPROVAL) and s["wf"] not in approved:
            bad.append(f"{s['wf']}#{s['tt']} {gated or s['who']}")
    if bad:
        sys.exit(f"write without a prior approval step in the same workflow: {bad[:10]} (+{max(len(bad) - 10, 0)})")
