# digital-worker-factory — Stage 0B gen: báo cáo ánh xạ template → pack v2

> Sinh tự động bởi `scripts/pack_from_template.py` — không sửa tay; chạy lại để cập nhật.

## Nguồn

- Template: `ams` = AMS-Top20-usecase-v02-template.xlsx, `hr` = HR-Workflow-AI-v02-template.xlsx
- Thư viện: 18 định nghĩa published có khoá (library-data-warehouse, library-fund-report, library-jira-confluence, library-mail, library-promotion, library-ptt-notify, library-rsa, library-rules, library-ssc)

## Tổng

- Pack: **15** · workflow: **68** · step = dòng skill: **305** (ams 220, hr 85)

| Trạng thái | Số dòng |
|---|---|
| đã ánh xạ | 88 |
| ánh xạ một phần | 51 |
| cần skill mới | 123 |
| bước duyệt (approval) | 37 |
| bước người làm (approval + degrade) | 6 |

## Theo pack

| Pack | Triển khai | WF | Step | đã ánh xạ | một phần | cần skill mới | duyệt | người làm | MCP server |
|---|---|---|---|---|---|---|---|---|---|
| `ams-w1-ticket-coordination` | ho_shared: fptshop, long_chau | 4 | 20 | 4 | 2 | 11 | 3 | 0 | jira-confluence |
| `ams-w2-order-payment-investigation` | ho_shared: fptshop, long_chau | 13 | 52 | 37 | 10 | 4 | 1 | 0 | jira-confluence, outbound-fsell, promotion, ptt-notify, rsa-by-project, rsa-ecom, rsa-pharmacy |
| `ams-w3-finance-reconciliation` | ho_shared: fptshop, long_chau | 7 | 27 | 17 | 3 | 7 | 0 | 0 | ar, bravo, fund-report, jira-confluence, mail, pim, rsa-by-project, rsa-ecom |
| `ams-w4-channel-integration-check` | ho_shared: fptshop, long_chau | 8 | 37 | 15 | 1 | 19 | 2 | 0 | cms, omni, pos, promotion, rsa-by-project, rsa-ict |
| `ams-w5-customer-vaccination-data` | tenant: long_chau | 11 | 38 | 8 | 16 | 5 | 4 | 5 | jira-confluence, ptt-notify, rsa-by-project, rsa-vaccine |
| `ams-w6-access-config-admin` | ho_shared: fptshop, long_chau | 7 | 31 | 1 | 8 | 16 | 5 | 1 | doc-library, dsms, epayment, iam, jira-confluence, mrp, outside, uservices |
| `ams-w7-data-export` | ho_shared: fptshop, long_chau | 3 | 15 | 0 | 9 | 0 | 6 | 0 | data-warehouse, jira-confluence, mail |
| `hr-h1-recruitment-data` | ho_shared: fptshop, long_chau | 3 | 14 | 3 | 0 | 9 | 2 | 0 | bapp, inside, sharepoint, ssc |
| `hr-h2-candidate-screening` | ho_shared: fptshop, long_chau | 1 | 5 | 0 | 0 | 4 | 1 | 0 | — |
| `hr-h3-candidate-advisor` | ho_shared: fptshop, long_chau | 1 | 5 | 1 | 0 | 3 | 1 | 0 | mail |
| `hr-h4-payroll-data-control` | ho_shared: fptshop, long_chau | 1 | 6 | 0 | 0 | 5 | 1 | 0 | payroll |
| `hr-h5-labor-contract-review` | ho_shared: fptshop, long_chau | 2 | 23 | 2 | 0 | 16 | 5 | 0 | econtract, inside, mail |
| `hr-h6-social-insurance` | ho_shared: fptshop, long_chau | 2 | 12 | 0 | 1 | 8 | 3 | 0 | inside, ssc |
| `hr-h7-employee-support` | ho_shared: fptshop, long_chau | 3 | 11 | 0 | 0 | 9 | 2 | 0 | eho, inside, long-chill |
| `hr-h8-hr-analytics` | ho_shared: fptshop, long_chau | 2 | 9 | 0 | 1 | 7 | 1 | 0 | inside, ssc |

## Cần skill mới — theo khoá định nghĩa (backlog thư viện)

| # | Khoá định nghĩa | Lượt | Dòng template |
|---|---|---|---|
| 1 | `mcp:jira-confluence.jira_add_comment` | 24 | INC-03.1#5, INC-03.2#5, INC-20.1#5, SR-01.1#6, SR-01.2#6, SR-04.1#4, SR-04.2#4, SR-11.1#2, SR-14.1#3, SR-15.1#4, SR-16.1#2, SR-18.1#2, SR-18.2#2, SR-19.1#3, INC-17.1#4, INC-17.2#4, SR-05.1#8, SR-09.1#5, SR-10.1#5, SR-12.1#3, SR-17.1#2, SR-06.1#5, SR-07.1#5, SR-08.1#5 |
| 2 | `fetch:tra web/app fptshop` | 6 | INC-02.1#1, INC-02.1#4, INC-02.1#5, INC-02.1#7, INC-02.2#1, INC-02.3#1 |
| 3 | `action:thực hiện` | 5 | INC-02.1#3, SR-01.1#5, SR-01.2#5, SR-05.1#3, SR-05.1#7 |
| 4 | `mcp:jira-confluence.jira_get_issue` | 5 | WF-W1-01#1, SR-05.1#1, SR-06.1#1, SR-07.1#1, SR-08.1#1 |
| 5 | `mcp:rsa.get_order` | 5 | INC-03.1#2, INC-03.2#2, INC-07.1#1, INC-20.1#2, INC-19.1#1 |
| 6 | `form_upload:file` | 4 | WF-HR-02#1, WF-HR-06#1, WF-HR-06#2, WF-HR-11#1 |
| 7 | `mapping:gắn` | 4 | INC-01.1#4, INC-05.1#3, INC-04.1#4, INC-04.2#4 |
| 8 | `notify:fpt-chat` | 4 | INC-13.1#2, WF-HR-07#7, WF-HR-07#12, WF-HR-08#6 |
| 9 | `mcp:mail.send_mail` | 3 | SR-06.1#4, SR-07.1#4, SR-08.1#4 |
| 10 | `extractor:ocr cv dạng ảnh` | 2 | WF-HR-01#2, WF-HR-04#2 |
| 11 | `fetch:tra facebook` | 2 | INC-04.1#2, INC-04.2#2 |
| 12 | `mcp:cms.get_product_config` | 2 | INC-02.2#2, INC-02.3#2 |
| 13 | `mcp:dsms.get_shop` | 2 | SR-05.1#4, SR-05.1#5 |
| 14 | `mcp:dsms.upsert_shop` | 2 | SR-05.1#4, SR-05.1#5 |
| 15 | `mcp:econtract.list_signing_status` | 2 | WF-HR-07#8, WF-HR-07#9 |
| 16 | `mcp:inside.list_employee_changes` | 2 | WF-HR-07#1, WF-HR-12#1 |
| 17 | `mcp:jira-confluence.jira_search` | 2 | WF-W1-01#1, WF-W1-03#1 |
| 18 | `mcp:jira-confluence.jira_update_issue` | 2 | WF-W1-01#6, WF-W1-02#6 |
| 19 | `mcp:omni.search_comments` | 2 | INC-04.1#1, INC-04.2#1 |
| 20 | `mcp:outbound-fsell.list_points_history` | 2 | INC-15.1#3, INC-15.2#3 |
| 21 | `mcp:promotion.get_promotion` | 2 | INC-10.1#2, INC-02.1#6 |
| 22 | `mcp:rsa.get_customer` | 2 | SR-01.1#2, SR-01.2#2 |
| 23 | `mcp:rsa.get_order_lines` | 2 | SR-02.1#1, INC-09.1#1 |
| 24 | `mcp:rsa.get_vaccination_history` | 2 | SR-14.1#1, SR-19.1#1 |
| 25 | `mcp:rsa.update_customer` | 2 | SR-01.1#4, SR-01.2#4 |
| 26 | `mcp:ssc.search_tickets` | 2 | WF-HR-08#1, WF-HR-14#1 |
| 27 | `mcp:uservices.create_fim_ticket` | 2 | INC-17.1#3, INC-17.2#3 |
| 28 | `action:chuyển sang workflow use` | 1 | WF-W1-01#7 |
| 29 | `dataset_sink:ghi ứng viên vào` | 1 | WF-HR-01#6 |
| 30 | `dataset_sink:xuất ds luân chuyển` | 1 | WF-HR-13#5 |
| 31 | `dataset_source:lấy dữ liệu nguồn` | 1 | WF-HR-03#1 |
| 32 | `detect:cảnh báo trùng +` | 1 | WF-HR-03#2 |
| 33 | `detect:nhận diện use case` | 1 | WF-W1-01#2 |
| 34 | `detect:phát hiện dòng trùng` | 1 | WF-HR-02#3 |
| 35 | `detect:phát hiện ứng viên` | 1 | WF-HR-01#4 |
| 36 | `detect:phân loại lý do` | 1 | WF-HR-14#2 |
| 37 | `evaluator:chấm điểm cv theo` | 1 | WF-HR-04#3 |
| 38 | `evaluator:kiểm câu trả lời` | 1 | WF-HR-09#4 |
| 39 | `evaluator:kiểm tra câu hỏi` | 1 | WF-HR-09#2 |
| 40 | `evaluator:kiểm tra lỗi thông` | 1 | WF-HR-02#2 |
| 41 | `evaluator:kiểm tra trường bắt` | 1 | WF-HR-12#3 |
| 42 | `evaluator:kiểm đủ thông tin` | 1 | WF-W1-01#3 |
| 43 | `extractor:ocr chứng từ` | 1 | WF-HR-08#2 |
| 44 | `fetch:lấy cv + jd` | 1 | WF-HR-04#1 |
| 45 | `fetch:thu kết quả survey` | 1 | WF-HR-06#8 |
| 46 | `mapping:gắn monitor, chuỗi, label` | 1 | WF-W1-02#3 |
| 47 | `mapping:lập ds người đánh` | 1 | WF-HR-06#4 |
| 48 | `mapping:ánh xạ pl /` | 1 | WF-W1-02#1 |
| 49 | `mcp:ar.get_deposit_refund` | 1 | INC-19.1#2 |
| 50 | `mcp:bapp.export_candidates` | 1 | WF-HR-01#1 |
| 51 | `mcp:bravo.list_receipt_vouchers` | 1 | INC-05.1#2 |
| 52 | `mcp:doc-library.get_user_access` | 1 | SR-10.1#2 |
| 53 | `mcp:doc-library.grant_user_access` | 1 | SR-10.1#4 |
| 54 | `mcp:dsms.create_warehouses` | 1 | SR-05.1#6 |
| 55 | `mcp:dsms.get_region` | 1 | SR-17.1#1 |
| 56 | `mcp:econtract.create_contract` | 1 | WF-HR-07#4 |
| 57 | `mcp:econtract.get_signed_file` | 1 | WF-HR-07#11 |
| 58 | `mcp:econtract.submit_contract_signing` | 1 | WF-HR-07#6 |
| 59 | `mcp:eho.upload_content` | 1 | WF-HR-11#4 |
| 60 | `mcp:epayment.get_approver` | 1 | INC-17.1#1 |
| 61 | `mcp:epayment.list_user_groups` | 1 | INC-17.2#1 |
| 62 | `mcp:fund-report.get_daily_fund_compare` | 1 | INC-13.1#1 |
| 63 | `mcp:iam.get_user_permissions` | 1 | SR-09.1#1 |
| 64 | `mcp:iam.grant_permission` | 1 | SR-09.1#4 |
| 65 | `mcp:inside.attach_contract` | 1 | WF-HR-07#11 |
| 66 | `mcp:inside.fetch_report` | 1 | WF-HR-13#1 |
| 67 | `mcp:inside.get_dependents` | 1 | WF-HR-10#2 |
| 68 | `mcp:inside.get_employee_relations` | 1 | WF-HR-06#3 |
| 69 | `mcp:inside.get_headcount` | 1 | WF-HR-15#4 |
| 70 | `mcp:inside.import_dependents` | 1 | WF-HR-10#6 |
| 71 | `mcp:inside.list_leave_records` | 1 | WF-HR-08#3 |
| 72 | `mcp:jira-confluence.get_user_access` | 1 | SR-10.1#2 |
| 73 | `mcp:jira-confluence.grant_user_access` | 1 | SR-10.1#4 |
| 74 | `mcp:jira-confluence.jira_create_issue` | 1 | INC-13.1#3 |
| 75 | `mcp:jira-confluence.jira_get_attachment` | 1 | INC-05.1#2 |
| 76 | `mcp:jira-confluence.jira_list_project_fields` | 1 | WF-W1-02#6 |
| 77 | `mcp:jira-confluence.jira_transition` | 1 | WF-W1-02#7 |
| 78 | `mcp:long-chill.list_uploads` | 1 | WF-HR-10#1 |
| 79 | `mcp:long-chill.send_employee_message` | 1 | WF-HR-10#4 |
| 80 | `mcp:mrp.classify_skus` | 1 | SR-12.1#2 |
| 81 | `mcp:outside.get_supplier_account` | 1 | SR-12.1#1 |
| 82 | `mcp:payroll.list_payroll_rows` | 1 | WF-HR-02#4 |
| 83 | `mcp:pim.get_transaction` | 1 | INC-12.1#2 |
| 84 | `mcp:pos.get_order` | 1 | INC-18.1#2 |
| 85 | `mcp:ptt-notify.list_messages` | 1 | INC-10.1#4 |
| 86 | `mcp:rsa.check_order_payment` | 1 | INC-14.1#3 |
| 87 | `mcp:rsa.check_return` | 1 | INC-09.1#5 |
| 88 | `mcp:rsa.get_shop` | 1 | SR-16.1#1 |
| 89 | `mcp:rsa.get_voucher_state` | 1 | INC-03.2#4 |
| 90 | `mcp:rsa.list_bill_payments` | 1 | INC-12.1#1 |
| 91 | `mcp:rsa.list_calls` | 1 | SR-15.1#2 |
| 92 | `mcp:rsa.list_user_actions` | 1 | SR-02.1#1 |
| 93 | `mcp:sharepoint.list_rows` | 1 | WF-HR-01#1 |
| 94 | `narrative:hướng dẫn cbnv dùng` | 1 | WF-HR-05#1 |
| 95 | `narrative:soạn phản hồi cho` | 1 | WF-W1-04#2 |
| 96 | `narrative:trả lời từ faq/chính` | 1 | WF-HR-09#3 |
| 97 | `narrative:tóm tắt yêu cầu` | 1 | WF-W1-02#4 |
| 98 | `reconcile:đối chiếu` | 1 | INC-06.1#3 |
| 99 | `report:báo cáo kết quả` | 1 | WF-HR-08#4 |
| 100 | `report:báo cáo luân chuyển` | 1 | WF-HR-13#4 |
| 101 | `report:báo cáo nghỉ việc` | 1 | WF-HR-14#4 |
| 102 | `report:báo cáo tình trạng` | 1 | WF-HR-03#3 |
| 103 | `report:lập báo cáo theo` | 1 | WF-HR-08#7 |
| 104 | `report:xuất báo cáo kết` | 1 | WF-HR-06#11 |
| 105 | `report:xuất ds hợp lệ/không` | 1 | WF-HR-10#3 |
| 106 | `report:xuất file kết quả` | 1 | WF-HR-02#5 |
| 107 | `report:đề xuất shortlist` | 1 | WF-HR-04#4 |
| 108 | `transform:chuyển đổi sang template` | 1 | WF-HR-12#2 |
| 109 | `transform:chuẩn hoá email, sđt` | 1 | WF-HR-01#3 |
| 110 | `transform:lập ds theo template` | 1 | WF-HR-07#2 |
| 111 | `transform:lọc theo rule` | 1 | WF-HR-13#2 |
| 112 | `transform:trộn nội dung cá` | 1 | WF-HR-11#2 |
| 113 | `transform:tính due date theo` | 1 | WF-W1-02#2 |
| 114 | `transform:tính tần suất, tỷ` | 1 | WF-HR-13#3 |
| 115 | `transform:tổng hợp điểm theo` | 1 | WF-HR-06#9 |

## Đã ánh xạ — định nghĩa thư viện được dùng

| skill_ref | Lượt | Dòng template |
|---|---|---|
| `mcp_data_warehouse_export_by_template@1.0.0` | 3 | SR-06.1#4 (một phần), SR-07.1#4 (một phần), SR-08.1#4 (một phần) |
| `mcp_fund_report_list_fund_lines@1.0.0` | 5 | INC-01.1#2, INC-05.1#2 (một phần), INC-16.1#2, INC-16.2#2, INC-19.1#1 (một phần) |
| `mcp_jira_confluence_add_attachment@1.0.0` | 24 | INC-03.1#5 (một phần), INC-03.2#5 (một phần), INC-20.1#5 (một phần), SR-01.1#6 (một phần), SR-01.2#6 (một phần), SR-04.1#4 (một phần), SR-04.2#4 (một phần), SR-11.1#2 (một phần), SR-14.1#3 (một phần), SR-15.1#4 (một phần), SR-16.1#2 (một phần), SR-18.1#2 (một phần), SR-18.2#2 (một phần), SR-19.1#3 (một phần), INC-17.1#4 (một phần), INC-17.2#4 (một phần), SR-05.1#8 (một phần), SR-09.1#5 (một phần), SR-10.1#5 (một phần), SR-12.1#3 (một phần), SR-17.1#2 (một phần), SR-06.1#5 (một phần), SR-07.1#5 (một phần), SR-08.1#5 (một phần) |
| `mcp_jira_confluence_jira_add_comment@1.0.0` | 11 | WF-W1-01#5, WF-W1-02#6 (một phần), WF-W1-03#2, WF-W1-04#4, INC-03.1#1, INC-03.2#1, INC-20.1#1, SR-13.1#1, SR-04.1#1, SR-04.2#1, SR-15.1#1 |
| `mcp_jira_confluence_jira_get_attachment@1.0.0` | 12 | WF-W1-01#1 (một phần), INC-03.1#2 (một phần), INC-03.2#2 (một phần), INC-07.1#1 (một phần), INC-20.1#2 (một phần), INC-12.1#3, SR-01.1#2 (một phần), SR-01.2#2 (một phần), SR-05.1#1 (một phần), SR-06.1#1 (một phần), SR-07.1#1 (một phần), SR-08.1#1 (một phần) |
| `mcp_jira_confluence_jira_get_issue@1.0.0` | 2 | WF-W1-04#1, SR-10.1#1 |
| `mcp_mail_search_messages@1.0.0` | 1 | INC-13.1#1 (một phần) |
| `mcp_mail_send_mail@1.0.0` | 3 | WF-HR-09#5, WF-HR-06#6, WF-HR-06#7 |
| `mcp_promotion_get_voucher_status@1.0.0` | 5 | INC-07.1#2, INC-10.1#3, INC-10.1#4 (một phần), INC-15.1#2, INC-15.2#2 |
| `mcp_ptt_notify_list_messages@1.0.0` | 2 | SR-13.1#2, SR-15.1#2 (một phần) |
| `mcp_rsa_get_customer@1.0.0` | 6 | SR-01.1#1, SR-01.2#1, SR-11.1#1, SR-14.1#1 (một phần), SR-18.1#1, SR-19.1#1 (một phần) |
| `mcp_rsa_get_order@1.0.0` | 22 | INC-03.1#3, INC-03.1#4, INC-03.2#3, INC-03.2#4 (một phần), INC-08.1#1, INC-08.1#2, INC-10.1#1, INC-11.1#1, INC-11.1#2, INC-14.1#1, INC-15.1#1, INC-15.2#1, INC-20.1#3, INC-20.1#4, SR-02.1#1 (một phần), INC-01.1#1, INC-05.1#1, INC-16.1#1, INC-06.1#1, INC-06.1#2, INC-09.1#1 (một phần), INC-18.1#1 |
| `mcp_rsa_get_order_lines@1.0.0` | 1 | SR-03.1#1 |
| `mcp_rsa_get_return_order@1.0.0` | 3 | INC-16.2#1, INC-09.1#2, INC-09.1#3 |
| `mcp_rsa_get_vaccination_history@1.0.0` | 1 | SR-18.2#1 |
| `mcp_ssc_get_ticket@1.0.0` | 3 | WF-HR-15#2, WF-HR-08#1 (một phần), WF-HR-14#1 (một phần) |
| `mcp_ssc_search_tickets@1.0.0` | 2 | WF-HR-15#1, WF-HR-15#3 |
| `rule_table_decision@1.0.0` | 33 | INC-03.1#6, INC-03.2#6, INC-07.1#3, INC-08.1#3, INC-10.1#5, INC-11.1#3, INC-14.1#4, INC-15.1#4, INC-15.2#4, INC-20.1#6, SR-02.1#2, SR-03.1#2, SR-13.1#3, SR-13.1#4, INC-01.1#3, INC-01.1#5, INC-05.1#4, INC-12.1#4, INC-13.1#4, INC-16.1#3, INC-16.2#3, INC-16.2#4, INC-19.1#3, INC-02.1#8, INC-02.2#3, INC-02.3#3, INC-04.1#3, INC-04.1#5, INC-04.2#3, INC-04.2#5, INC-06.1#4, INC-09.1#6, INC-18.1#3 |
