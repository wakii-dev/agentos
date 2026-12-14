# Checklist cho team nền tảng aegis — những gì AgentOS cần

> Lập 2026-10-26 · Người yêu cầu: KhoiPD (KhoiPD@fpt.com), AgentOS · Căn cứ: [ADR-0095](../roadmap/decisions/0095-frt-internal-mcp-via-aegis.md)
> Repo aegis: `https://git2.fptshop.com.vn/frt-public-projects/ecc-public/aegis`

Theo ADR-0095, ở FRT mọi lời gọi MCP từ AgentOS tới hệ thống nội bộ đi qua **aegis**. AgentOS giữ
`agentos-mcp-gateway` làm cổng thực thi của mình: quyền theo tool, mức ủy quyền L0–L5, duyệt
người, audit theo lượt chạy. Upstream của cổng là URL aegis theo môi trường (`ci` / `uat` / `prod`).
Danh sách dưới là những gì AgentOS cần từ phía aegis. Mỗi mục có: **việc gì**, **vì sao AgentOS cần**,
và **cách nghiệm thu**.

Tới khi một mục chưa xong, các workflow phụ thuộc nó chạy trên **mock** (không dùng dữ liệu thật).

---

## 1. Đăng ký client AgentOS v3 vào use case

- [ ] **Việc gì.** Thêm các client Keycloak của AgentOS v3 vào `clients` của use case trên aegis:
  `agentos-bff` (Portal, đường có người đăng nhập), `agentos-runtime-fptshop` và
  `agentos-runtime-long_chau` (runtime theo tenant, đường không người). Nên tạo use case riêng cho
  v3 theo môi trường, thay vì dùng `UC-AO-001`.
- **Vì sao.** `UC-AO-001` hiện gắn client **v2** `agentops-web`. Token người dùng mà v3 chuyển tiếp
  mang `azp=agentos-bff`, nên aegis sẽ trả 403 "client is not registered". Dùng chung use case với
  v2 thì quota và kill-switch của v2 kéo theo v3.
- **Nghiệm thu.** Trên aegis CI, `tools/list` của một MCP server đã cấp, gọi bằng token
  `azp=agentos-bff` → 200. Cùng lời gọi với một client không đăng ký → 403.
- **Hiện trạng (probe 2026-10-26, chỉ đọc, spec `mcp-aegis-jira-confluence`).** Realm `ain-dev` đã
  có client `agentos-bff`, `agentos-runtime-fptshop`, `agentos-runtime-long_chau`. Token người dùng
  test qua `agentops-web` được aegis nhận là `x-use-case: UC-AO-001`; `tools/list` của `jira`,
  `confluence`, `jira-write`, `jira-admin`, `confluence-admin` → 200 khi có header PAT (thiếu PAT →
  403 `client_pat_missing: x-jira-token`). **Chưa kiểm** token `azp=agentos-bff` /
  `agentos-runtime-*` (không lấy được token các client này từ máy dev) ⇒ mục này vẫn mở, chặn smoke
  CI của AgentOS v3 qua aegis.

## 2. Chế độ token cho lượt chạy không người

- [ ] **Việc gì.** Một chế độ token cho lượt chạy không có người đăng nhập: danh tính dịch vụ
  (`agentos-runtime-<tenant>`), hoặc exchange token của owner kỹ năng sang token mà API đích chấp
  nhận. Không chỉ token lc-sso của người đang đăng nhập (`auth: lc-sso-user`).
- **Vì sao.** Nhân viên số chạy theo lịch, theo poll ticket, theo handoff, và có bước ghi sau khi chờ
  duyệt (có thể > 15 giờ). Các lượt này không có phiên lc-sso còn sống, nên tool `lc-sso-user`
  không gọi được. Phần lớn workflow HR back-office đọc dữ liệu của nhân viên khác, không phải của
  người hỏi.
- **Nghiệm thu.** Một tool đọc trên aegis CI được gọi thành công bằng token dịch vụ
  `agentos-runtime-long_chau` (không có phiên người dùng). Log authz của aegis ghi đúng client đó.
  Chế độ token của từng tool được ghi trong `tools.yaml` / định nghĩa Nacos.

## 3. Cấp quyền theo tool (hoặc nhóm tool)

- [ ] **Việc gì.** Cấp quyền cho use case AgentOS theo từng tool hoặc nhóm tool, không chỉ theo cả
  MCP server.
- **Vì sao.** aegis hiện cấp quyền theo MCP server (cả server hoặc không gì). Một server có cả tool
  đọc lẫn tool ghi thì không tách được quyền ở biên tổ chức. AgentOS vẫn kiểm theo tool ở phía mình,
  nhưng nên có lớp thứ hai ở aegis.
- **Nghiệm thu.** Use case AgentOS được cấp tool A nhưng không được cấp tool B của cùng một server:
  gọi A → 200, gọi B → 403 kèm lý do.

## 4. CA và DNS cho `ci-aegis`

- [ ] **Việc gì.** Bản CA (chain) của chứng chỉ `ci-aegis.frt.local`, và bản ghi DNS chính thức (thay
  cho sửa `/etc/hosts`), phân giải được từ cụm CI của AgentOS.
- **Vì sao.** AgentOS không tắt kiểm TLS (spec `mcp-aegis-inside` R-10). Pod không sửa `/etc/hosts`
  được, và chart không có `hostAliases`.
- **Nghiệm thu.** Từ một pod trong namespace AgentOS trên CI: phân giải được tên `ci-aegis`, và
  `curl --cacert <CA>` tới aegis trả HTTP (không lỗi TLS).

## 5. Cụm và URL UAT / PROD

- [ ] **Việc gì.** Cụm aegis UAT và PROD; với mỗi môi trường: host, realm, issuer, CA, ngày dự kiến có.
- **Vì sao.** AgentOS lên UAT vào thứ Sáu sau ≥ 3 ngày chạy song song trên CI (đợt đầu dự kiến
  2026-11-06), lên PROD tuần kế tiếp. Không có aegis UAT/PROD thì workflow không lên được.
- **Nghiệm thu.** Mỗi môi trường có một URL aegis trả `tools/list` 200 bằng token của môi trường đó.
  AgentOS nạp URL vào `mcp_endpoints` bằng `scripts/import_mcp_endpoints.py` (dry-run sạch).

## 6. Kill-switch theo tool

- [ ] **Việc gì.** Tắt một tool (không tắt cả use case) trong thời gian ngắn, có ghi log.
- **Vì sao.** Khi một tool ghi gây sự cố, chỉ nên dừng tool đó, không dừng mọi nhân viên số của
  AgentOS. Kill-switch hiện theo use case; theo tool còn trong backlog aegis (E07-05).
- **Nghiệm thu.** Bật kill-switch cho tool B → lời gọi B trả lỗi có lý do rõ trong thời gian cam
  kết; tool A cùng server vẫn 200. Tắt kill-switch → B trở lại 200.

## 7. Chuyển tiếp `traceparent`

- [ ] **Việc gì.** Higress / Kong AI chuyển nguyên header `traceparent` tới API đích và ghi nó (hoặc
  `X-AgentOS-Run`) vào log authz / `ai_log`.
- **Vì sao.** Hiện chỉ nối được log hai bên bằng thời điểm + `azp`, không đủ để điều tra sự cố hay
  audit ISO 42001. (Phía AgentOS cũng phải phát `traceparent` trên đường MCP; việc này AgentOS tự làm.)
- **Nghiệm thu.** Một lời gọi mang `traceparent` cụ thể → giá trị đó xuất hiện trong log aegis và tới
  được API đích.

## 8. Onboard các hệ thống trong danh sách xưởng

- [ ] **Việc gì.** Cùng chủ từng hệ thống đưa hệ thống lên aegis (MR `kong-routes` hoặc MCP server
  trên Nacos), mở đúng các tool trong [`mcp-requirements.xlsx`](mcp-requirements.xlsx) (sheet Tools;
  bản đọc: [`mcp-requirements.html`](mcp-requirements.html)), rồi đưa URL aegis cho `ci` / `uat` /
  `prod`.
- **Vì sao.** AgentOS không gọi thẳng hệ thống. Hệ thống chưa lên aegis thì workflow dùng nó chạy
  trên mock.
- **Hạn đăng ký lên aegis CI** (2 ngày làm việc trước ngày onboarding; nguồn:
  [`factory-onboarding-plan.html`](../project/factory-onboarding-plan.html), lập 2026-10-26):

  | Hệ thống (server_key) | Hạn lên aegis CI | Ngày onboarding | Workflow đầu tiên |
  |---|---|---|---|
  | `jira-confluence` | 2026-10-26 | 2026-10-28 | WF-W1-01 (xem mục 9) |
  | `inside` | 2026-10-26 | 2026-10-28 | WF-HR-12 |
  | `ssc` | 2026-10-27 | 2026-10-29 | WF-HR-14 |
  | `payroll` | 2026-10-27 | 2026-10-29 | WF-HR-02 |
  | `rsa-by-project` | 2026-10-28 | 2026-10-30 | INC-08.1 |
  | `econtract` | 2026-10-28 | 2026-10-30 | WF-HR-07 |
  | `long-chill` | 2026-10-28 | 2026-10-30 | WF-HR-07 |
  | `rsa-pharmacy` | 2026-11-02 | 2026-11-04 | INC-14.1 |
  | `pos` | 2026-11-02 | 2026-11-04 | INC-18.1 |
  | `fund-report` | 2026-11-03 | 2026-11-05 | INC-01.1 |
  | `rsa-ict` | 2026-11-04 | 2026-11-06 | INC-09.1 |
  | `ar` | 2026-11-05 | 2026-11-09 | INC-19.1 |
  | `promotion` | 2026-11-05 | 2026-11-09 | INC-07.1 |
  | `outbound-fsell` | 2026-11-06 | 2026-11-10 | INC-15.1 |
  | `ptt-notify` | 2026-11-09 | 2026-11-11 | INC-10.1 |
  | `bravo` | 2026-11-10 | 2026-11-12 | INC-05.1 |
  | `dsms` | 2026-11-10 | 2026-11-12 | SR-17.1 |
  | `mail` | 2026-11-11 | 2026-11-13 | INC-13.1 |
  | `rsa-ecom` | 2026-11-12 | 2026-11-16 | INC-03.2 |
  | `pim` | 2026-11-12 | 2026-11-16 | INC-12.1 |
  | `iam` | 2026-11-13 | 2026-11-17 | SR-09.1 |
  | `doc-library` | 2026-11-13 | 2026-11-17 | SR-10.1 |
  | `data-warehouse` | 2026-11-16 | 2026-11-18 | SR-06.1 |
  | `mrp` | 2026-11-17 | 2026-11-19 | SR-12.1 |
  | `outside` | 2026-11-17 | 2026-11-19 | SR-12.1 |
  | `epayment` | 2026-11-18 | 2026-11-20 | INC-17.1 |
  | `uservices` | 2026-11-18 | 2026-11-20 | INC-17.1 |
  | `rsa-vaccine` | 2026-11-23 | 2026-11-25 | SR-16.1 |

  Ghi chú `inside`: aegis CI mới có tool nghỉ phép Long Châu (`lc-leave`, `lc-leave-request`). Các
  tool Inside mà workflow HR cần (server `inside` của AgentOS, vd `list_employee_changes` cho
  WF-HR-12) **chưa** có trên aegis.

  Ghi chú INC-09.1 (wf 1.7.0, spec `ams-inc-09-1-aegis` nháp 12 §12.B, CHƯA được duyệt): không còn dùng
  `rsa-ict`, và KHÔNG còn service `ict-return-warranty` — aegis gọi thẳng Kong ICT CI (passthrough,
  `wrap: array`). Cần trên aegis: tool `getOrderTraceByOrderCode` trên server `ict-order-read` (đã có,
  route `ict-be-rsa-v2-service`) và 2 server mới `ict-warranty-read` (`getWarrantyTransactionsByOrderCode`
  → POST `/api/ICT_Warranty_App_API/productwarrantypackage/get-info-transaction-by-ordercode`, arg
  `orderCode`: MỘT mã đơn dạng chuỗi, aegis !538 #558), `ict-return-read` (`getReturnOrdersByOrderCode` → GET
  `/api/returnhome/Search-Return-By-OrderCode-Status?status=all&orderCode=<mã>`). Hạn lên aegis CI: chưa chốt.
- **Nghiệm thu.** Với mỗi hệ thống: `tools/list` qua URL aegis CI trả đúng tên tool trong sheet Tools;
  một tool đọc trả đúng hợp đồng (`tools/mcp_mock/fixtures/<server>.json`); URL được nạp vào
  `mcp_endpoints` (dry-run sạch).

## 9. Onboard Jira / Confluence

- [ ] **Việc gì.** Chủ Jira hoặc team nền tảng đăng ký Jira / Confluence lên aegis. Hợp đồng tham
  chiếu là code server trong repo AgentOS:
  `connectors/agentos-mcps-template/servers/jira-confluence` (tên tool, schema, header token cá nhân).
  Ở FRT, AgentOS **không** tự deploy server này (thay cho "Việc 6" deploy Jira trên CI).
- **Vì sao.** W1 Điều phối ticket (ngày 1, 2026-10-28) cần Jira thật; mọi workflow AMS khác trả
  ticket về W1.
- **Nghiệm thu.** Qua aegis CI: `tools/list` có các tool Jira mà sheet Tools liệt kê; tìm một ticket
  bằng PAT Jira của một người dùng AMS → trả dữ liệu theo quyền của người đó.

---

Ngoài phạm vi checklist này: SaaS bên ngoài (Facebook / TikTok / Zalo) đi track riêng
`mcp-external-gateway`, không qua aegis.
