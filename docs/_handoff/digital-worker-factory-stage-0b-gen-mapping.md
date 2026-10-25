# digital-worker-factory — Stage 0B gen: báo cáo ánh xạ template → pack v2

> Sinh tự động bởi `scripts/pack_from_template.py` — không sửa tay; chạy lại để cập nhật.

## Nguồn

- Template: `ams` = AMS-Top20-usecase-v02-template.xlsx, `hr` = HR-Workflow-AI-v02-template.xlsx
- Thư viện: 56 định nghĩa published có khoá (library-bravo, library-data-warehouse, library-fund-report, library-iam, library-inside, library-jira-confluence, library-long-chill, library-mail, library-payroll, library-promotion, library-ptt-notify, library-reconcile, library-report, library-rsa, library-rules, library-ssc, library-table, library-text, library-workflow)

## Tổng

- Pack: **15** · workflow: **68** · step: **443** (ams 342, hr 101) từ **305** dòng skill

| Trạng thái | Số step |
|---|---|
| đã ánh xạ | 303 |
| ánh xạ một phần | 0 |
| cần skill mới | 92 |
| bước thông báo (notify_send) | 5 |
| bước duyệt (approval) | 37 |
| bước người làm (approval + degrade) | 6 |

## Theo pack

| Pack | Triển khai | WF | Step | đã ánh xạ | một phần | cần skill mới | thông báo | duyệt | người làm | MCP server |
|---|---|---|---|---|---|---|---|---|---|---|
| `ams-w1-ticket-coordination` | ho_shared: fptshop, long_chau | 4 | 26 | 22 | 0 | 0 | 1 | 3 | 0 | jira-confluence |
| `ams-w2-order-payment-investigation` | ho_shared: fptshop, long_chau | 13 | 82 | 75 | 0 | 6 | 0 | 1 | 0 | jira-confluence, outbound-fsell, promotion, ptt-notify, rsa-by-project, rsa-ecom, rsa-pharmacy |
| `ams-w3-finance-reconciliation` | ho_shared: fptshop, long_chau | 7 | 52 | 48 | 0 | 3 | 1 | 0 | 0 | ar, bravo, fund-report, jira-confluence, mail, pim, rsa-by-project, rsa-ecom |
| `ams-w4-channel-integration-check` | ho_shared: fptshop, long_chau | 8 | 49 | 31 | 0 | 16 | 0 | 2 | 0 | cms, omni, pos, promotion, rsa-by-project, rsa-ict |
| `ams-w5-customer-vaccination-data` | tenant: long_chau | 11 | 60 | 45 | 0 | 6 | 0 | 4 | 5 | jira-confluence, ptt-notify, rsa-by-project, rsa-vaccine |
| `ams-w6-access-config-admin` | ho_shared: fptshop, long_chau | 7 | 49 | 25 | 0 | 18 | 0 | 5 | 1 | doc-library, dsms, epayment, iam, jira-confluence, mrp, outside, uservices |
| `ams-w7-data-export` | ho_shared: fptshop, long_chau | 3 | 24 | 18 | 0 | 0 | 0 | 6 | 0 | data-warehouse, jira-confluence, mail |
| `hr-h1-recruitment-data` | ho_shared: fptshop, long_chau | 3 | 15 | 3 | 0 | 10 | 0 | 2 | 0 | bapp, inside, sharepoint, ssc |
| `hr-h2-candidate-screening` | ho_shared: fptshop, long_chau | 1 | 5 | 0 | 0 | 4 | 0 | 1 | 0 | — |
| `hr-h3-candidate-advisor` | ho_shared: fptshop, long_chau | 1 | 5 | 1 | 0 | 3 | 0 | 1 | 0 | mail |
| `hr-h4-payroll-data-control` | ho_shared: fptshop, long_chau | 1 | 11 | 10 | 0 | 0 | 0 | 1 | 0 | payroll |
| `hr-h5-labor-contract-review` | ho_shared: fptshop, long_chau | 2 | 26 | 7 | 0 | 12 | 2 | 5 | 0 | econtract, inside, long-chill, mail |
| `hr-h6-social-insurance` | ho_shared: fptshop, long_chau | 2 | 18 | 14 | 0 | 0 | 1 | 3 | 0 | inside, long-chill, ssc |
| `hr-h7-employee-support` | ho_shared: fptshop, long_chau | 3 | 11 | 2 | 0 | 7 | 0 | 2 | 0 | eho, inside, long-chill |
| `hr-h8-hr-analytics` | ho_shared: fptshop, long_chau | 2 | 10 | 2 | 0 | 7 | 0 | 1 | 0 | inside, ssc |

## Cần skill mới — theo khoá định nghĩa (backlog thư viện)

| # | Khoá định nghĩa | Lượt | Dòng template |
|---|---|---|---|
| 1 | `fetch:tra web/app fptshop` | 6 | INC-02.1#1, INC-02.1#4, INC-02.1#5, INC-02.1#7, INC-02.2#1, INC-02.3#1 |
| 2 | `action:thực hiện` | 5 | INC-02.1#3, SR-01.1#5, SR-01.2#5, SR-05.1#3, SR-05.1#7 |
| 3 | `extractor:ocr cv dạng ảnh` | 2 | WF-HR-01#2, WF-HR-04#2 |
| 4 | `fetch:tra facebook` | 2 | INC-04.1#2, INC-04.2#2 |
| 5 | `mcp:cms.get_product_config` | 2 | INC-02.2#2, INC-02.3#2 |
| 6 | `mcp:dsms.get_shop` | 2 | SR-05.1#4.1, SR-05.1#5.1 |
| 7 | `mcp:dsms.upsert_shop` | 2 | SR-05.1#4.2, SR-05.1#5.2 |
| 8 | `mcp:econtract.list_signing_status` | 2 | WF-HR-07#8, WF-HR-07#9 |
| 9 | `mcp:omni.search_comments` | 2 | INC-04.1#1, INC-04.2#1 |
| 10 | `mcp:outbound-fsell.list_points_history` | 2 | INC-15.1#3, INC-15.2#3 |
| 11 | `mcp:promotion.get_promotion` | 2 | INC-10.1#2, INC-02.1#6 |
| 12 | `mcp:rsa.update_customer` | 2 | SR-01.1#4, SR-01.2#4 |
| 13 | `mcp:uservices.create_fim_ticket` | 2 | INC-17.1#3, INC-17.2#3 |
| 14 | `dataset_sink:ghi ứng viên vào` | 1 | WF-HR-01#6 |
| 15 | `dataset_sink:xuất ds luân chuyển` | 1 | WF-HR-13#5 |
| 16 | `dataset_source:lấy dữ liệu nguồn` | 1 | WF-HR-03#1 |
| 17 | `detect:cảnh báo trùng +` | 1 | WF-HR-03#2 |
| 18 | `detect:phát hiện ứng viên` | 1 | WF-HR-01#4 |
| 19 | `detect:phân loại lý do` | 1 | WF-HR-14#2 |
| 20 | `evaluator:chấm điểm cv theo` | 1 | WF-HR-04#3 |
| 21 | `evaluator:kiểm câu trả lời` | 1 | WF-HR-09#4 |
| 22 | `evaluator:kiểm tra câu hỏi` | 1 | WF-HR-09#2 |
| 23 | `fetch:lấy cv + jd` | 1 | WF-HR-04#1 |
| 24 | `fetch:thu kết quả survey` | 1 | WF-HR-06#8 |
| 25 | `mapping:lập ds người đánh` | 1 | WF-HR-06#4 |
| 26 | `mcp:ar.get_deposit_refund` | 1 | INC-19.1#2 |
| 27 | `mcp:bapp.export_candidates` | 1 | WF-HR-01#1.2 |
| 28 | `mcp:doc-library.get_user_access` | 1 | SR-10.1#2.2 |
| 29 | `mcp:doc-library.grant_user_access` | 1 | SR-10.1#4.2 |
| 30 | `mcp:dsms.create_warehouses` | 1 | SR-05.1#6 |
| 31 | `mcp:dsms.get_region` | 1 | SR-17.1#1 |
| 32 | `mcp:econtract.create_contract` | 1 | WF-HR-07#4 |
| 33 | `mcp:econtract.get_signed_file` | 1 | WF-HR-07#11.1 |
| 34 | `mcp:econtract.submit_contract_signing` | 1 | WF-HR-07#6 |
| 35 | `mcp:eho.upload_content` | 1 | WF-HR-11#4 |
| 36 | `mcp:epayment.get_approver` | 1 | INC-17.1#1 |
| 37 | `mcp:epayment.list_user_groups` | 1 | INC-17.2#1 |
| 38 | `mcp:inside.attach_contract` | 1 | WF-HR-07#11.2 |
| 39 | `mcp:inside.fetch_report` | 1 | WF-HR-13#1 |
| 40 | `mcp:inside.get_dependents` | 1 | WF-HR-10#2 |
| 41 | `mcp:inside.get_employee_relations` | 1 | WF-HR-06#3 |
| 42 | `mcp:inside.get_headcount` | 1 | WF-HR-15#4 |
| 43 | `mcp:inside.import_dependents` | 1 | WF-HR-10#6 |
| 44 | `mcp:jira-confluence.get_user_access` | 1 | SR-10.1#2.1 |
| 45 | `mcp:jira-confluence.grant_user_access` | 1 | SR-10.1#4.1 |
| 46 | `mcp:long-chill.list_uploads` | 1 | WF-HR-10#1 |
| 47 | `mcp:mrp.classify_skus` | 1 | SR-12.1#2 |
| 48 | `mcp:outside.get_supplier_account` | 1 | SR-12.1#1 |
| 49 | `mcp:pim.get_transaction` | 1 | INC-12.1#2 |
| 50 | `mcp:pos.get_order` | 1 | INC-18.1#2.1 |
| 51 | `mcp:rsa.check_order_payment` | 1 | INC-14.1#3 |
| 52 | `mcp:rsa.check_return` | 1 | INC-09.1#5 |
| 53 | `mcp:rsa.get_shop` | 1 | SR-16.1#1 |
| 54 | `mcp:rsa.get_voucher_state` | 1 | INC-03.2#4.2 |
| 55 | `mcp:rsa.list_bill_payments` | 1 | INC-12.1#1 |
| 56 | `mcp:rsa.list_calls` | 1 | SR-15.1#2.2 |
| 57 | `mcp:rsa.list_user_actions` | 1 | SR-02.1#1.2 |
| 58 | `mcp:sharepoint.list_rows` | 1 | WF-HR-01#1.1 |
| 59 | `narrative:hướng dẫn cbnv dùng` | 1 | WF-HR-05#1 |
| 60 | `narrative:trả lời từ faq/chính` | 1 | WF-HR-09#3 |
| 61 | `report:báo cáo luân chuyển` | 1 | WF-HR-13#4 |
| 62 | `report:báo cáo nghỉ việc` | 1 | WF-HR-14#4 |
| 63 | `report:báo cáo tình trạng` | 1 | WF-HR-03#3 |
| 64 | `report:xuất báo cáo kết` | 1 | WF-HR-06#11 |
| 65 | `report:xuất ds hợp lệ/không` | 1 | WF-HR-10#3 |
| 66 | `report:đề xuất shortlist` | 1 | WF-HR-04#4 |
| 67 | `transform:chuẩn hoá email, sđt` | 1 | WF-HR-01#3 |
| 68 | `transform:lập ds theo template` | 1 | WF-HR-07#2 |
| 69 | `transform:lọc theo rule` | 1 | WF-HR-13#2 |
| 70 | `transform:trộn nội dung cá` | 1 | WF-HR-11#2 |
| 71 | `transform:tính tần suất, tỷ` | 1 | WF-HR-13#3 |
| 72 | `transform:tổng hợp điểm theo` | 1 | WF-HR-06#9 |

## Đã ánh xạ — định nghĩa thư viện được dùng

| skill_ref | Lượt | Dòng template |
|---|---|---|
| `column_derive@1.0.0` | 1 | WF-W1-02#2 |
| `document_field_extract@1.0.0` | 1 | WF-W1-01#2 |
| `document_ocr_fields@1.0.0` | 1 | WF-HR-08#2.2 |
| `document_text_extract@1.0.0` | 1 | WF-HR-08#2.1 |
| `interval_continuity@1.0.0` | 1 | WF-HR-08#3.2 |
| `key_duplicate_count@1.0.0` | 3 | INC-16.1#1.2, INC-16.1#2.2, INC-16.2#1.2 |
| `keyed_reconcile@1.0.0` | 16 | INC-03.1#2.3, INC-03.1#3.2, INC-03.2#2.3, INC-03.2#3.2, INC-07.1#2.2, INC-20.1#2.3, INC-20.1#3.2, INC-01.1#2.2, INC-16.1#2.3, INC-16.2#2.2, INC-06.1#3, INC-18.1#2.2, SR-01.1#2.3, SR-01.2#2.3, WF-HR-02#4.3, WF-HR-08#3.4 |
| `keyed_totals_reconcile@1.0.0` | 2 | INC-05.1#2.4, INC-05.1#2.5 |
| `mcp_bravo_list_receipt_vouchers@1.0.0` | 1 | INC-05.1#2.2 |
| `mcp_data_warehouse_export_by_template@1.0.0` | 3 | SR-06.1#4.1, SR-07.1#4.1, SR-08.1#4.1 |
| `mcp_fund_report_get_daily_fund_compare@1.0.0` | 1 | INC-13.1#1.2 |
| `mcp_fund_report_list_fund_lines@1.0.0` | 5 | INC-01.1#2.1, INC-05.1#2.1, INC-16.1#2.1, INC-16.2#2.1, INC-19.1#1.2 |
| `mcp_iam_get_user_permissions@1.0.0` | 1 | SR-09.1#1 |
| `mcp_iam_grant_permission@1.0.0` | 1 | SR-09.1#4 |
| `mcp_inside_list_employee_changes@1.0.0` | 2 | WF-HR-07#1, WF-HR-12#1 |
| `mcp_inside_list_leave_records@1.0.0` | 1 | WF-HR-08#3.1 |
| `mcp_jira_confluence_add_attachment@1.0.0` | 11 | INC-03.2#5.2, SR-01.1#6.2, SR-01.2#6.2, SR-15.1#4.2, SR-16.1#2.2, INC-17.1#4.2, INC-17.2#4.2, SR-05.1#8.2, SR-10.1#5.2, SR-12.1#3.2, SR-17.1#2.2 |
| `mcp_jira_confluence_jira_add_comment@1.0.0` | 35 | WF-W1-01#5, WF-W1-02#6.1, WF-W1-03#2.1, WF-W1-04#4, INC-03.1#1, INC-03.1#5, INC-03.2#1, INC-03.2#5.1, INC-20.1#1, INC-20.1#5, SR-13.1#1, SR-01.1#6.1, SR-01.2#6.1, SR-04.1#1, SR-04.1#4.1, SR-04.2#1, SR-04.2#4.1, SR-11.1#2.1, SR-14.1#3.1, SR-15.1#1, SR-15.1#4.1, SR-16.1#2.1, SR-18.1#2.1, SR-18.2#2.1, SR-19.1#3.1, INC-17.1#4.1, INC-17.2#4.1, SR-05.1#8.1, SR-09.1#5.1, SR-10.1#5.1, SR-12.1#3.1, SR-17.1#2.1, SR-06.1#5.1, SR-07.1#5.1, SR-08.1#5.1 |
| `mcp_jira_confluence_jira_create_issue@1.1.0` | 1 | INC-13.1#3 |
| `mcp_jira_confluence_jira_get_attachment@1.0.0` | 13 | WF-W1-01#1.2, INC-03.1#2.2, INC-03.2#2.2, INC-07.1#1.2, INC-20.1#2.2, INC-05.1#2.3, INC-12.1#3, SR-01.1#2.2, SR-01.2#2.2, SR-05.1#1.2, SR-06.1#1.2, SR-07.1#1.2, SR-08.1#1.2 |
| `mcp_jira_confluence_jira_get_issue@1.0.0` | 7 | WF-W1-01#1.1, WF-W1-04#1, SR-05.1#1.1, SR-10.1#1, SR-06.1#1.1, SR-07.1#1.1, SR-08.1#1.1 |
| `mcp_jira_confluence_jira_list_project_fields@1.0.0` | 1 | WF-W1-02#6.2 |
| `mcp_jira_confluence_jira_search@1.0.0` | 2 | WF-W1-01#1.3, WF-W1-03#1 |
| `mcp_jira_confluence_jira_transition@1.0.0` | 1 | WF-W1-02#7 |
| `mcp_jira_confluence_jira_update_issue@1.0.0` | 2 | WF-W1-01#6, WF-W1-02#6.3 |
| `mcp_long_chill_send_employee_message@1.0.0` | 4 | WF-HR-07#7.2, WF-HR-07#12.2, WF-HR-08#6.2, WF-HR-10#4 |
| `mcp_mail_search_messages@1.0.0` | 1 | INC-13.1#1.1 |
| `mcp_mail_send_mail@1.0.0` | 6 | SR-06.1#4.2, SR-07.1#4.2, SR-08.1#4.2, WF-HR-09#5, WF-HR-06#6, WF-HR-06#7 |
| `mcp_payroll_list_payroll_rows@1.0.0` | 1 | WF-HR-02#4.1 |
| `mcp_promotion_get_voucher_status@1.0.0` | 5 | INC-07.1#2.1, INC-10.1#3, INC-10.1#4.2, INC-15.1#2, INC-15.2#2 |
| `mcp_ptt_notify_list_messages@1.0.0` | 3 | INC-10.1#4.1, SR-13.1#2, SR-15.1#2.1 |
| `mcp_rsa_get_customer@1.0.0` | 8 | SR-01.1#1, SR-01.1#2.1, SR-01.2#1, SR-01.2#2.1, SR-11.1#1, SR-14.1#1.1, SR-18.1#1, SR-19.1#1.1 |
| `mcp_rsa_get_order@1.0.0` | 27 | INC-03.1#2.1, INC-03.1#3.1, INC-03.1#4, INC-03.2#2.1, INC-03.2#3.1, INC-03.2#4.1, INC-07.1#1.1, INC-08.1#1, INC-08.1#2, INC-10.1#1, INC-11.1#1, INC-11.1#2, INC-14.1#1, INC-15.1#1, INC-15.2#1, INC-20.1#2.1, INC-20.1#3.1, INC-20.1#4, SR-02.1#1.1, INC-01.1#1, INC-05.1#1, INC-16.1#1.1, INC-19.1#1.1, INC-06.1#1, INC-06.1#2, INC-09.1#1.1, INC-18.1#1 |
| `mcp_rsa_get_order_lines@1.0.0` | 3 | SR-02.1#1.3, SR-03.1#1, INC-09.1#1.2 |
| `mcp_rsa_get_return_order@1.0.0` | 3 | INC-16.2#1.1, INC-09.1#2, INC-09.1#3 |
| `mcp_rsa_get_vaccination_history@1.0.0` | 3 | SR-14.1#1.2, SR-18.2#1, SR-19.1#1.2 |
| `mcp_ssc_get_ticket@1.0.0` | 3 | WF-HR-15#2, WF-HR-08#1.2, WF-HR-14#1.2 |
| `mcp_ssc_search_tickets@1.1.0` | 4 | WF-HR-15#1, WF-HR-15#3, WF-HR-08#1.1, WF-HR-14#1.1 |
| `ref_table_read@1.0.0` | 1 | WF-HR-02#4.2 |
| `row_duplicate_flag@1.0.0` | 1 | WF-HR-02#3 |
| `row_rule_check@1.1.0` | 3 | WF-HR-02#2, WF-HR-02#5.1, WF-HR-12#3 |
| `rule_check_summary@1.1.0` | 1 | WF-W1-01#3 |
| `rule_table_decision@1.1.0` | 33 | INC-03.1#6.1, INC-03.2#6.1, INC-07.1#3.1, INC-08.1#3.1, INC-10.1#5.1, INC-11.1#3.1, INC-14.1#4.1, INC-15.1#4.1, INC-15.2#4.1, INC-20.1#6.1, SR-02.1#2.1, SR-03.1#2.1, SR-13.1#3, SR-13.1#4.1, INC-01.1#3, INC-01.1#5.1, INC-05.1#4.1, INC-12.1#4.1, INC-13.1#4.1, INC-16.1#3.1, INC-16.2#3, INC-16.2#4.1, INC-19.1#3.1, INC-02.1#8.1, INC-02.2#3.1, INC-02.3#3.1, INC-04.1#3, INC-04.1#5.1, INC-04.2#3, INC-04.2#5.1, INC-06.1#4.1, INC-09.1#6.1, INC-18.1#3.1 |
| `table_lookup@1.0.0` | 16 | WF-W1-01#7.1, WF-W1-02#1, WF-W1-02#3, INC-07.1#3.2, INC-01.1#4, INC-01.1#5.2, INC-05.1#3, INC-05.1#4.2, INC-13.1#4.2, INC-16.1#3.2, INC-16.2#4.2, INC-04.1#4, INC-04.1#5.2, INC-04.2#4, INC-04.2#5.2, WF-HR-08#3.3 |
| `table_report_file@1.0.0` | 2 | WF-HR-02#5.4, WF-HR-08#4 |
| `table_union@1.0.0` | 3 | INC-05.1#2.6, WF-HR-02#5.2, WF-HR-02#5.3 |
| `template_columns_select@1.0.0` | 1 | WF-HR-12#2 |
| `template_report_fill@1.0.0` | 1 | WF-HR-08#7 |
| `text_draft@1.0.0` | 2 | WF-W1-02#4, WF-W1-04#2 |
| `uploaded_table_intake@1.0.0` | 4 | WF-HR-02#1, WF-HR-06#1, WF-HR-06#2, WF-HR-11#1 |
| `workflow_handoff@1.0.0` | 50 | WF-W1-01#7.2, INC-03.1#6.2, INC-03.2#6.2, INC-07.1#3.3, INC-08.1#3.2, INC-10.1#5.2, INC-11.1#3.2, INC-14.1#4.2, INC-15.1#4.2, INC-15.2#4.2, INC-20.1#6.2, SR-02.1#2.2, SR-03.1#2.2, SR-13.1#4.2, INC-01.1#5.3, INC-05.1#4.3, INC-12.1#4.2, INC-13.1#4.3, INC-16.1#3.3, INC-16.2#4.3, INC-19.1#3.2, INC-02.1#8.2, INC-02.2#3.2, INC-02.3#3.2, INC-04.1#5.3, INC-04.2#5.3, INC-06.1#4.2, INC-09.1#6.2, INC-18.1#3.2, SR-01.1#6.3, SR-01.2#6.3, SR-04.1#4.2, SR-04.2#4.2, SR-11.1#2.2, SR-14.1#3.2, SR-15.1#4.3, SR-16.1#2.3, SR-18.1#2.2, SR-18.2#2.2, SR-19.1#3.2, INC-17.1#4.3, INC-17.2#4.3, SR-05.1#8.3, SR-09.1#5.2, SR-10.1#5.3, SR-12.1#3.3, SR-17.1#2.3, SR-06.1#5.2, SR-07.1#5.2, SR-08.1#5.2 |
