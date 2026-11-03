# digital-worker-factory — Stage 0B gen: báo cáo ánh xạ template → pack v2

> Sinh tự động bởi `scripts/pack_from_template.py` — không sửa tay; chạy lại để cập nhật.

## Nguồn

- Template: `ams` = AMS-Top20-usecase-v02-template.xlsx, `hr` = HR-Workflow-AI-v02-template.xlsx
- Thư viện: 127 định nghĩa published có khoá (library-ar, library-bapp, library-bravo, library-cms, library-data-warehouse, library-doc-library, library-dsms, library-econtract, library-eho, library-epayment, library-facebook, library-fptshop-web, library-fund-report, library-hr, library-iam, library-inside, library-jira-confluence, library-long-chill, library-mail, library-mrp, library-omni, library-outbound-fsell, library-outside, library-payroll, library-pim, library-pos, library-promotion, library-ptt-notify, library-reconcile, library-report, library-rsa, library-rules, library-sharepoint, library-ssc, library-survey-tool, library-table, library-text, library-uservices, library-workflow)

## Tổng

- Pack: **15** · workflow: **67** · step: **472** (ams 355, hr 119) từ **305** dòng skill

| Trạng thái | Số step |
|---|---|
| đã ánh xạ | 414 |
| ánh xạ một phần | 0 |
| cần skill mới | 5 |
| bước thông báo (notify_send) | 5 |
| bước duyệt (approval) | 37 |
| bước người làm (approval + degrade) | 6 |
| bước nền tảng (activity dataset) | 4 |
| không sinh bước (không có việc cho hệ thống) | 6 |
| bước trên máy (chờ bản ghi thao tác) | 1 |

## Theo pack

| Pack | Triển khai | WF | Step | đã ánh xạ | một phần | cần skill mới | thông báo | duyệt | người làm | nền tảng | không sinh bước | MCP server |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `ams-w1-ticket-coordination` | ho_shared: fptshop, long_chau | 4 | 26 | 22 | 0 | 0 | 1 | 3 | 0 | 0 | 0 | jira-confluence |
| `ams-w2-order-payment-investigation` | ho_shared: fptshop, long_chau | 13 | 96 | 95 | 0 | 0 | 0 | 1 | 0 | 0 | 1 | ict-order-read, jira-confluence, outbound-fsell, promotion, ptt-notify, rsa-by-project, rsa-ecom, rsa-pharmacy |
| `ams-w3-finance-reconciliation` | ho_shared: fptshop, long_chau | 7 | 52 | 51 | 0 | 0 | 1 | 0 | 0 | 0 | 0 | ar, bravo, fund-report, jira-confluence, mail, pim, rsa-by-project, rsa-ecom |
| `ams-w4-channel-integration-check` | ho_shared: fptshop, long_chau | 8 | 61 | 58 | 0 | 0 | 0 | 2 | 0 | 0 | 0 | cms, facebook, fptshop-web, omni, pos, promotion, rsa-by-project, rsa-ict |
| `ams-w5-customer-vaccination-data` | tenant: long_chau | 11 | 55 | 46 | 0 | 0 | 0 | 4 | 5 | 0 | 2 | jira-confluence, ptt-notify, rsa-by-project, rsa-vaccine |
| `ams-w6-access-config-admin` | ho_shared: fptshop, long_chau | 7 | 41 | 35 | 0 | 0 | 0 | 5 | 1 | 0 | 2 | doc-library, dsms, epayment, iam, jira-confluence, mrp, outside, uservices |
| `ams-w7-data-export` | ho_shared: fptshop, long_chau | 3 | 24 | 18 | 0 | 0 | 0 | 6 | 0 | 0 | 0 | data-warehouse, jira-confluence, mail |
| `hr-h1-recruitment-data` | ho_shared: fptshop, long_chau | 3 | 19 | 14 | 0 | 1 | 0 | 2 | 0 | 2 | 0 | bapp, inside, sharepoint, ssc |
| `hr-h2-candidate-screening` | ho_shared: fptshop, long_chau | 1 | 9 | 7 | 0 | 0 | 0 | 1 | 0 | 1 | 0 | — |
| `hr-h3-candidate-advisor` | ho_shared: fptshop, long_chau | 1 | 5 | 1 | 0 | 3 | 0 | 1 | 0 | 0 | 0 | mail |
| `hr-h4-payroll-data-control` | ho_shared: fptshop, long_chau | 1 | 11 | 10 | 0 | 0 | 0 | 1 | 0 | 0 | 0 | payroll |
| `hr-h5-labor-contract-review` | ho_shared: fptshop, long_chau | 2 | 28 | 20 | 0 | 1 | 2 | 5 | 0 | 0 | 0 | econtract, inside, long-chill, mail |
| `hr-h6-social-insurance` | ho_shared: fptshop, long_chau | 2 | 18 | 14 | 0 | 0 | 1 | 3 | 0 | 0 | 0 | inside, long-chill, ssc |
| `hr-h7-employee-support` | ho_shared: fptshop, long_chau | 2 | 14 | 12 | 0 | 0 | 0 | 2 | 0 | 0 | 1 | eho, inside, long-chill |
| `hr-h8-hr-analytics` | ho_shared: fptshop, long_chau | 2 | 13 | 11 | 0 | 0 | 0 | 1 | 0 | 1 | 0 | inside, ssc |

## Cần skill mới — theo khoá định nghĩa (backlog thư viện)

| # | Khoá định nghĩa | Lượt | Dòng template | Lý do chờ |
|---|---|---|---|---|
| 1 | `detect:phân loại ticket tuyển` | 1 | WF-HR-15#2.2 | — |
| 2 | `evaluator:kiểm câu trả lời` | 1 | WF-HR-09#4 | — |
| 3 | `evaluator:kiểm tra câu hỏi` | 1 | WF-HR-09#2 | — |
| 4 | `fetch:thu kết quả survey` | 1 | WF-HR-06#8 | chờ sub-system khảo sát của AgentOS (B 2026-10-25, OQ-WLhr-1) |
| 5 | `narrative:trả lời từ faq/chính` | 1 | WF-HR-09#3 | — |

## Không sinh bước — dòng template không có việc cho workflow

| Dòng template | Pack | Lý do |
|---|---|---|
| INC-08.1#2 | `ams-w2-order-payment-investigation` | RSA ICT (FPTShop), đội vận hành xác nhận 02/11: isPayment nằm trong payments[] của ict-order-read.getOrderByOrderCode (#1) — trùng lời gọi #1, không thêm bước; mọi mã thanh toán được gộp ở bước tổng hợp của #1 |
| SR-01.1#5 | `ams-w5-customer-vaccination-data` | Trùng bước ghi kết quả + bằng chứng cuối workflow |
| SR-01.2#5 | `ams-w5-customer-vaccination-data` | Trùng bước ghi kết quả + bằng chứng cuối workflow |
| SR-05.1#3 | `ams-w6-access-config-admin` | Chỉ điều hướng tới màn kho; tạo kho ở bước kho con (sau khi shop tồn tại) |
| SR-05.1#7 | `ams-w6-access-config-admin` | Trùng bước ghi kết quả + bằng chứng cuối workflow |
| WF-HR-05#1 | `hr-h7-employee-support` | trả lời trên bề mặt hội thoại kb_chat (guard vào/ra, có trích dẫn) — không phải bước workflow |

## Chờ điều kiện thật — bước người làm thay / bước trên máy (S3i-gen)

| Dòng template | Pack | Bước | Lý do |
|---|---|---|---|
| INC-06.1#3.1 | `ams-w4-channel-integration-check` | trên máy | Cần bản ghi thao tác (recording) từ một phiên thật của người dùng trên Portal của từng NVC — chưa gắn bản ghi nào; quy trình giữ 'tested' tới khi gắn (không bao giờ tự tạo bản ghi). |
| WF-HR-15#2.2 | `hr-h1-recruitment-data` | người làm | cần skill mới (detect:phân loại ticket tuyển) — người thực hiện tới khi thư viện có định nghĩa |
| WF-HR-09#2 | `hr-h3-candidate-advisor` | người làm | cần skill mới (evaluator:kiểm tra câu hỏi) — người thực hiện tới khi thư viện có định nghĩa |
| WF-HR-09#3 | `hr-h3-candidate-advisor` | người làm | cần skill mới (narrative:trả lời từ faq/chính) — người thực hiện tới khi thư viện có định nghĩa |
| WF-HR-09#4 | `hr-h3-candidate-advisor` | người làm | cần skill mới (evaluator:kiểm câu trả lời) — người thực hiện tới khi thư viện có định nghĩa |
| WF-HR-06#8 | `hr-h5-labor-contract-review` | người làm | chờ sub-system khảo sát của AgentOS (B 2026-10-25, OQ-WLhr-1) |

## Bước nền tảng — activity của platform (tác giả điền cấu hình)

| Dòng template | Pack | Loại |
|---|---|---|
| WF-HR-01#6 | `hr-h1-recruitment-data` | `dataset_sink` |
| WF-HR-03#1 | `hr-h1-recruitment-data` | `dataset_source` |
| WF-HR-04#1 | `hr-h2-candidate-screening` | `dataset_source` |
| WF-HR-13#5 | `hr-h8-hr-analytics` | `dataset_sink` |

## Đã ánh xạ — định nghĩa thư viện được dùng

| skill_ref | Lượt | Dòng template |
|---|---|---|
| `column_derive@1.0.0` | 1 | WF-W1-02#2 |
| `column_derive@1.0.1` | 3 | INC-08.1#1.3, WF-HR-04#3.3, WF-HR-11#2 |
| `contact_fields_normalize@1.0.0` | 1 | WF-HR-01#3.2 |
| `criteria_evidence_score@1.0.1` | 1 | WF-HR-04#3.2 |
| `document_field_extract@1.0.0` | 1 | WF-W1-01#2 |
| `document_ocr_fields@1.0.0` | 1 | WF-HR-08#2.2 |
| `document_ocr_fields@1.0.1` | 3 | WF-HR-01#2, WF-HR-04#2, WF-HR-10#1.3 |
| `document_text_extract@1.0.0` | 2 | WF-HR-08#2.1, WF-HR-10#1.2 |
| `group_pass_rate@1.2.0` | 1 | WF-HR-04#3.5 |
| `group_size_check@1.0.0` | 1 | WF-HR-06#4 |
| `grouped_rate@1.1.0` | 1 | WF-HR-13#3 |
| `grouped_summary_report@1.1.0` | 3 | WF-HR-03#3, WF-HR-13#4, WF-HR-14#4 |
| `grouped_weighted_score@1.0.0` | 1 | WF-HR-06#9 |
| `interval_continuity@1.0.0` | 1 | WF-HR-08#3.2 |
| `key_duplicate_count@1.0.0` | 3 | INC-16.1#1.2, INC-16.1#2.2, INC-16.2#1.2 |
| `keyed_reconcile@1.0.0` | 20 | INC-03.1#2.3, INC-03.1#3.2, INC-03.2#2.3, INC-03.2#3.2, INC-07.1#2.2, INC-08.1#1.6, INC-20.1#2.3, INC-20.1#3.2, INC-01.1#2.2, INC-16.1#2.3, INC-16.2#2.2, INC-02.2#2.2, INC-02.3#2.2, INC-06.1#3.3, INC-18.1#2.2, SR-01.1#2.3, SR-01.2#2.3, WF-HR-02#4.3, WF-HR-08#3.4, WF-HR-10#2.2 |
| `keyed_totals_reconcile@1.0.0` | 2 | INC-05.1#2.4, INC-05.1#2.5 |
| `mcp_ar_get_deposit_refund@1.0.0` | 1 | INC-19.1#2 |
| `mcp_bapp_export_candidates@1.0.0` | 1 | WF-HR-01#1.2 |
| `mcp_bravo_list_receipt_vouchers@1.0.0` | 1 | INC-05.1#2.2 |
| `mcp_cms_get_product_config@1.0.0` | 2 | INC-02.2#2.1, INC-02.3#2.1 |
| `mcp_data_warehouse_export_by_template@1.0.0` | 3 | SR-06.1#4.1, SR-07.1#4.1, SR-08.1#4.1 |
| `mcp_doc_library_get_user_access@1.0.0` | 1 | SR-10.1#2.2 |
| `mcp_doc_library_grant_user_access@1.0.0` | 1 | SR-10.1#4.2 |
| `mcp_dsms_create_warehouses@1.0.0` | 1 | SR-05.1#6 |
| `mcp_dsms_get_region@1.0.0` | 1 | SR-17.1#1 |
| `mcp_dsms_get_shop@1.0.0` | 2 | SR-05.1#4.1, SR-05.1#5.1 |
| `mcp_dsms_upsert_shop@1.0.0` | 2 | SR-05.1#4.2, SR-05.1#5.2 |
| `mcp_econtract_create_contract@1.0.0` | 1 | WF-HR-07#4 |
| `mcp_econtract_get_signed_file@1.0.0` | 1 | WF-HR-07#11.1 |
| `mcp_econtract_list_signing_status@1.0.0` | 2 | WF-HR-07#8.1, WF-HR-07#9.1 |
| `mcp_econtract_submit_contract_signing@1.0.0` | 1 | WF-HR-07#6 |
| `mcp_eho_upload_content@1.0.0` | 1 | WF-HR-11#4.2 |
| `mcp_epayment_get_approver@1.0.0` | 1 | INC-17.1#1 |
| `mcp_epayment_list_user_groups@1.0.0` | 1 | INC-17.2#1 |
| `mcp_facebook_get_post_comments@1.0.0` | 2 | INC-04.1#2, INC-04.2#2 |
| `mcp_fptshop_web_get_product_page@1.0.0` | 6 | INC-02.1#1, INC-02.1#4, INC-02.1#5, INC-02.1#7, INC-02.2#1, INC-02.3#1 |
| `mcp_fptshop_web_reproduce_purchase_flow@1.0.0` | 1 | INC-02.1#3 |
| `mcp_fund_report_get_daily_fund_compare@1.0.0` | 1 | INC-13.1#1.2 |
| `mcp_fund_report_list_fund_lines@1.0.0` | 5 | INC-01.1#2.1, INC-05.1#2.1, INC-16.1#2.1, INC-16.2#2.1, INC-19.1#1.2 |
| `mcp_iam_get_user_permissions@1.0.0` | 1 | SR-09.1#1 |
| `mcp_iam_grant_permission@1.0.0` | 1 | SR-09.1#4 |
| `mcp_ict_order_read_get_order_by_order_code@1.1.0` | 1 | INC-08.1#1.1 |
| `mcp_inside_attach_contract@1.0.0` | 1 | WF-HR-07#11.2 |
| `mcp_inside_fetch_report@1.0.0` | 1 | WF-HR-13#1 |
| `mcp_inside_get_dependents@1.0.0` | 1 | WF-HR-10#2.1 |
| `mcp_inside_get_employee_relations@1.0.0` | 1 | WF-HR-06#3 |
| `mcp_inside_get_headcount@1.0.0` | 1 | WF-HR-15#4.1 |
| `mcp_inside_import_dependents@1.0.0` | 1 | WF-HR-10#6 |
| `mcp_inside_list_employee_changes@1.0.0` | 2 | WF-HR-07#1, WF-HR-12#1 |
| `mcp_inside_list_leave_records@1.0.0` | 1 | WF-HR-08#3.1 |
| `mcp_jira_confluence_get_user_access@1.0.0` | 1 | SR-10.1#2.1 |
| `mcp_jira_confluence_grant_user_access@1.0.0` | 1 | SR-10.1#4.1 |
| `mcp_jira_confluence_jira_add_comment@1.0.0` | 35 | WF-W1-01#5, WF-W1-02#6.1, WF-W1-03#2.1, WF-W1-04#4, INC-03.1#1, INC-03.1#5, INC-03.2#1, INC-03.2#5, INC-20.1#1, INC-20.1#5, SR-13.1#1, SR-01.1#6.1, SR-01.2#6.1, SR-04.1#1, SR-04.1#4.1, SR-04.2#1, SR-04.2#4.1, SR-11.1#2.1, SR-14.1#3.1, SR-15.1#1, SR-15.1#4.1, SR-16.1#2.1, SR-18.1#2.1, SR-18.2#2.1, SR-19.1#3.1, INC-17.1#4.1, INC-17.2#4.1, SR-05.1#8.1, SR-09.1#5.1, SR-10.1#5.1, SR-12.1#3.1, SR-17.1#2.1, SR-06.1#5.1, SR-07.1#5.1, SR-08.1#5.1 |
| `mcp_jira_confluence_jira_create_issue@1.1.0` | 1 | INC-13.1#3 |
| `mcp_jira_confluence_jira_get_attachment@1.0.0` | 13 | WF-W1-01#1.2, INC-03.1#2.2, INC-03.2#2.2, INC-07.1#1.2, INC-20.1#2.2, INC-05.1#2.3, INC-12.1#3, SR-01.1#2.2, SR-01.2#2.2, SR-05.1#1.2, SR-06.1#1.2, SR-07.1#1.2, SR-08.1#1.2 |
| `mcp_jira_confluence_jira_get_issue@1.0.0` | 7 | WF-W1-01#1.1, WF-W1-04#1, SR-05.1#1.1, SR-10.1#1, SR-06.1#1.1, SR-07.1#1.1, SR-08.1#1.1 |
| `mcp_jira_confluence_jira_list_project_fields@1.0.0` | 1 | WF-W1-02#6.2 |
| `mcp_jira_confluence_jira_search@1.0.0` | 2 | WF-W1-01#1.3, WF-W1-03#1 |
| `mcp_jira_confluence_jira_transition@1.0.0` | 1 | WF-W1-02#7 |
| `mcp_jira_confluence_jira_update_issue@1.0.0` | 2 | WF-W1-01#6, WF-W1-02#6.3 |
| `mcp_long_chill_list_uploads@1.0.0` | 1 | WF-HR-10#1.1 |
| `mcp_long_chill_send_employee_message@1.0.0` | 4 | WF-HR-07#7.2, WF-HR-07#12.2, WF-HR-08#6.2, WF-HR-10#4 |
| `mcp_mail_search_messages@1.0.0` | 1 | INC-13.1#1.1 |
| `mcp_mail_send_mail@1.0.0` | 6 | SR-06.1#4.2, SR-07.1#4.2, SR-08.1#4.2, WF-HR-09#5, WF-HR-06#6, WF-HR-06#7 |
| `mcp_mrp_classify_skus@1.0.0` | 1 | SR-12.1#2 |
| `mcp_omni_search_comments@1.0.0` | 2 | INC-04.1#1, INC-04.2#1 |
| `mcp_outbound_fsell_list_points_history@1.0.0` | 2 | INC-15.1#3, INC-15.2#3 |
| `mcp_outside_get_supplier_account@1.0.0` | 1 | SR-12.1#1 |
| `mcp_payroll_list_payroll_rows@1.0.0` | 1 | WF-HR-02#4.1 |
| `mcp_pim_get_transaction@1.0.0` | 1 | INC-12.1#2 |
| `mcp_pos_get_order@1.0.0` | 1 | INC-18.1#2.1 |
| `mcp_promotion_find_vouchers_by_phone@1.0.0` | 4 | INC-10.1#3, INC-10.1#4.2, INC-15.1#2, INC-15.2#2 |
| `mcp_promotion_get_promotion@1.0.0` | 2 | INC-10.1#2, INC-02.1#6 |
| `mcp_promotion_get_voucher_status@1.0.0` | 1 | INC-07.1#2.1 |
| `mcp_ptt_notify_list_messages@1.0.0` | 3 | INC-10.1#4.1, SR-13.1#2, SR-15.1#2.1 |
| `mcp_rsa_check_order_payment@1.0.0` | 1 | INC-14.1#3 |
| `mcp_rsa_check_return@1.0.1` | 1 | INC-09.1#5.2 |
| `mcp_rsa_get_customer@1.0.1` | 8 | SR-01.1#1, SR-01.1#2.1, SR-01.2#1, SR-01.2#2.1, SR-11.1#1, SR-14.1#1.1, SR-18.1#1, SR-19.1#1.1 |
| `mcp_rsa_get_order@1.0.0` | 25 | INC-03.1#2.1, INC-03.1#3.1, INC-03.1#4, INC-03.2#2.1, INC-03.2#3.1, INC-03.2#4.1, INC-07.1#1.1, INC-10.1#1, INC-11.1#1, INC-11.1#2, INC-14.1#1, INC-15.1#1, INC-15.2#1, INC-20.1#2.1, INC-20.1#3.1, INC-20.1#4, SR-02.1#1.1, INC-01.1#1, INC-05.1#1, INC-16.1#1.1, INC-19.1#1.1, INC-06.1#1, INC-06.1#2, INC-09.1#1.1, INC-18.1#1 |
| `mcp_rsa_get_order_lines@1.0.1` | 3 | SR-02.1#1.3, SR-03.1#1, INC-09.1#1.2 |
| `mcp_rsa_get_return_order@1.0.0` | 3 | INC-16.2#1.1, INC-09.1#2, INC-09.1#3 |
| `mcp_rsa_get_shop@1.0.0` | 1 | SR-16.1#1 |
| `mcp_rsa_get_vaccination_history@1.0.0` | 3 | SR-14.1#1.2, SR-18.2#1, SR-19.1#1.2 |
| `mcp_rsa_get_voucher_state@1.0.0` | 1 | INC-03.2#4.2 |
| `mcp_rsa_list_bill_payments@1.0.0` | 1 | INC-12.1#1 |
| `mcp_rsa_list_calls@1.0.0` | 1 | SR-15.1#2.2 |
| `mcp_rsa_list_user_actions@1.0.0` | 1 | SR-02.1#1.2 |
| `mcp_rsa_update_customer@1.0.0` | 3 | SR-01.1#4.1, SR-01.1#4.2, SR-01.2#4 |
| `mcp_sharepoint_list_rows@1.0.0` | 1 | WF-HR-01#1.1 |
| `mcp_ssc_get_ticket@1.0.0` | 3 | WF-HR-15#2.1, WF-HR-08#1.2, WF-HR-14#1.2 |
| `mcp_ssc_search_tickets@1.1.0` | 4 | WF-HR-15#1, WF-HR-15#3.1, WF-HR-08#1.1, WF-HR-14#1.1 |
| `mcp_uservices_create_fim_ticket@1.0.0` | 2 | INC-17.1#3, INC-17.2#3 |
| `ref_table_read@1.0.0` | 3 | INC-06.1#3.2, WF-HR-02#4.2, WF-HR-13#2.1 |
| `reference_list_match@1.0.0` | 1 | WF-HR-03#2 |
| `row_duplicate_flag@1.0.0` | 1 | WF-HR-02#3 |
| `row_duplicate_flag@1.0.1` | 1 | WF-HR-01#4 |
| `row_rule_check@1.1.0` | 5 | WF-HR-15#3.2, WF-HR-02#2, WF-HR-02#5.1, WF-HR-07#8.2, WF-HR-12#3 |
| `rule_check_summary@1.1.0` | 3 | WF-W1-01#3, INC-08.1#1.2, INC-08.1#1.7 |
| `rule_partition@1.0.0` | 2 | WF-HR-13#2.2, WF-HR-14#2.2 |
| `rule_table_decision@1.1.0` | 33 | INC-03.1#6.1, INC-03.2#6.1, INC-07.1#3.1, INC-08.1#3.1, INC-10.1#5.1, INC-11.1#3.1, INC-14.1#4.1, INC-15.1#4.1, INC-15.2#4.1, INC-20.1#6.1, SR-02.1#2.1, SR-03.1#2.1, SR-13.1#3, SR-13.1#4.1, INC-01.1#3, INC-01.1#5.1, INC-05.1#4.1, INC-12.1#4.1, INC-13.1#4.1, INC-16.1#3.1, INC-16.2#3, INC-16.2#4.1, INC-19.1#3.1, INC-02.1#8.1, INC-02.2#3.1, INC-02.3#3.1, INC-04.1#3, INC-04.1#5.1, INC-04.2#3, INC-04.2#5.1, INC-06.1#4.1, INC-09.1#6.1, INC-18.1#3.1 |
| `short_return_flag@1.0.0` | 1 | WF-HR-13#2.3 |
| `table_lookup@1.0.0` | 17 | WF-W1-01#7.1, WF-W1-02#1, WF-W1-02#3, INC-07.1#3.2, INC-01.1#4, INC-01.1#5.2, INC-05.1#3, INC-05.1#4.2, INC-13.1#4.2, INC-16.1#3.2, INC-16.2#4.2, INC-04.1#4, INC-04.1#5.2, INC-04.2#4, INC-04.2#5.2, WF-HR-04#3.4, WF-HR-08#3.3 |
| `table_report_file@1.0.0` | 2 | WF-HR-02#5.4, WF-HR-08#4 |
| `table_report_file@1.0.1` | 6 | WF-HR-15#4.2, WF-HR-04#4, WF-HR-06#11, WF-HR-07#9.2, WF-HR-10#3, WF-HR-11#4.1 |
| `table_totals@1.0.0` | 1 | INC-08.1#1.5 |
| `table_union@1.0.0` | 3 | INC-05.1#2.6, WF-HR-02#5.2, WF-HR-02#5.3 |
| `template_columns_select@1.0.0` | 1 | WF-HR-12#2 |
| `template_columns_select@1.0.1` | 6 | INC-08.1#1.4, INC-09.1#5.1, WF-HR-01#3.1, WF-HR-04#3.1, WF-HR-07#2, WF-HR-14#2.1 |
| `template_report_fill@1.0.0` | 1 | WF-HR-08#7 |
| `text_draft@1.0.0` | 2 | WF-W1-02#4, WF-W1-04#2 |
| `uploaded_table_intake@1.0.0` | 4 | WF-HR-02#1, WF-HR-06#1, WF-HR-06#2, WF-HR-11#1 |
| `workflow_handoff@1.0.0` | 67 | WF-W1-01#7.2, INC-03.1#6.2, INC-03.1#6.3, INC-03.2#6.2, INC-03.2#6.3, INC-07.1#3.3, INC-07.1#3.4, INC-08.1#3.2, INC-10.1#5.2, INC-11.1#3.2, INC-14.1#4.2, INC-14.1#4.3, INC-15.1#4.2, INC-15.1#4.3, INC-15.2#4.2, INC-15.2#4.3, INC-20.1#6.2, INC-20.1#6.3, SR-02.1#2.2, SR-02.1#2.3, SR-03.1#2.2, SR-03.1#2.3, SR-13.1#4.2, SR-13.1#4.3, INC-01.1#5.3, INC-05.1#4.3, INC-12.1#4.2, INC-13.1#4.3, INC-16.1#3.3, INC-16.2#4.3, INC-19.1#3.2, INC-02.1#8.2, INC-02.1#8.3, INC-02.2#3.2, INC-02.2#3.3, INC-02.3#3.2, INC-02.3#3.3, INC-04.1#5.3, INC-04.1#5.4, INC-04.2#5.3, INC-04.2#5.4, INC-06.1#4.2, INC-06.1#4.3, INC-09.1#6.2, INC-18.1#3.2, INC-18.1#3.3, SR-01.1#6.2, SR-01.2#6.2, SR-04.1#4.2, SR-04.2#4.2, SR-11.1#2.2, SR-14.1#3.2, SR-15.1#4.2, SR-16.1#2.2, SR-18.1#2.2, SR-18.2#2.2, SR-19.1#3.2, INC-17.1#4.2, INC-17.2#4.2, SR-05.1#8.2, SR-09.1#5.2, SR-10.1#5.2, SR-12.1#3.2, SR-17.1#2.2, SR-06.1#5.2, SR-07.1#5.2, SR-08.1#5.2 |
