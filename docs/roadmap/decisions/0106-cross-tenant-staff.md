# ADR-0106 — Nhân viên dùng chung: lead đơn vị gốc cấp quyền làm việc ở đơn vị khác

**Status:** Proposed — chờ B (Builder) ký
**Date:** 2026-11-13
**BMAD Delegation Level:** L3 (đổi danh tính gọi hệ thống ngoài; dùng credential của đơn vị này cho lượt chạy của đơn vị khác)
**Affected pillars / streams:** Governance (ai được làm việc ở đơn vị nào) · Security (PAT + phiên SSO đọc từ đơn vị gốc) · Observability (ghi vết mỗi lần dùng chéo)
**Related:** spec `cross-tenant-staff` (issue #2056) · spec `cross-tenant-person-pat` (D-1, D-2, R-3, R-8..R-10; issue #1952, #1973) · ADR-0103 (`item_actor_sso`) · spec `mcp-aegis-jira-confluence` R-11 + P1-1

---

## Context

Đơn vị (tenant) là ranh giới cách ly cứng: phiên đăng nhập mang đúng một đơn vị (`auth_claims._derive_chain`), credential PAT và vault theo đơn vị (`mcp_person_pat.person_credential` lọc `c.tenant_id`), lượt chờ đăng nhập theo đơn vị (`session_resume.pending_login_waits`).

Người thật thì không theo ranh giới đó. Đội AMS phục vụ cả `fptshop` lẫn `long_chau` trên cùng một Jira. Hôm nay hệ thống nhận "X làm việc ở đơn vị T" bằng một bằng chứng do **chính X tự chọn**: X đăng ký PAT và tick đơn vị T (`mcp_credentials_group.works_in_tenant`, quyết định D-2 của spec `cross-tenant-person-pat`). Hệ quả đã thấy:

- Không ai ngoài X quyết định X được làm ở T. Không có nơi xem, không có nơi gỡ (#1953 còn mở).
- Credential nhân bản theo từng đơn vị. Phiên SSO thì không nhân bản được: X đăng nhập luôn vào đơn vị gốc, nên lượt chờ `awaiting_login` của X ở T không bao giờ được gỡ (`routes_auth.auth_me` → `resume_session_waits(tenant_id=p.tenant_id)` chỉ tìm lượt chờ ở đơn vị gốc).
- Thiếu quyền thì lượt chạy chờ tới hết hạn (`LOGIN_WAIT_TIMEOUT` 2 giờ × `MAX_LOGIN_WAITS` 3) thay vì báo ngay lý do.

## Decision

1. **Một nguồn sự thật cho "làm việc ở đơn vị khác":** bảng mới `cross_tenant_staff_grants` (người, đơn vị gốc, đơn vị đích, trạng thái, ai cấp, ai gỡ). `works_in_tenant` đọc bảng này. PAT nhóm không còn là bằng chứng (chuyển đổi dữ liệu cũ: spec OQ-1).
2. **Ai cấp:** người có quyền mới `people.cross_tenant.manage` ở **đơn vị gốc** của người được cấp, trên màn "Nhân sự của phòng" (`/department-staff`). Mặc định quyền này gán cho các vai trò lead (`finance.tax_lead`, `hr.lead`, `legal.lead`, `ecommerce.lead`, `marketing.lead`, `ams.lead`) và `platform.admin`; chỉnh được qua ma trận RBAC.
3. **Duyệt một phía:** lead đơn vị gốc cấp là có hiệu lực. Đơn vị đích không duyệt.
4. **Không hạn dùng.** Quyền còn tới khi lead gỡ.
5. **Gỡ có hiệu lực ngay:** mọi lời gọi kiểm quyền tại thời điểm gọi, không cache. Lượt chạy đang chờ người đó ở đơn vị đích được đánh thức và kết thúc với câu "đã bị gỡ quyền làm việc ở đơn vị T".
6. **Dùng lại credential ở đơn vị gốc, không nhân bản:**
   - PAT: lượt chạy ở T không thấy PAT của X ở T và X có quyền ở T ⇒ đọc PAT của X ở đơn vị gốc (cùng `credential_system`), vault của đơn vị gốc. Một hàm đọc duy nhất, gọi từ `mcp_person_pat.item_actor_identity` và `person_identity`.
   - Phiên SSO: X đăng nhập ở đơn vị gốc ⇒ nạp lại slot của X cho các lượt chờ ở mọi đơn vị X có quyền (`refill_waits` chạy theo từng đơn vị trong danh sách quyền). Slot vẫn khoá theo đơn vị của lượt chạy như ADR-0103.
7. **Không có quyền ⇒ fail-closed + lý do:** lỗi cuối (không chờ, không retry) nêu người, đơn vị của lượt chạy, đơn vị gốc, và cách sửa ("nhờ lead đơn vị gốc cấp ở Nhân sự của phòng"). Không bao giờ chuyển sang credential của người khác hay của dịch vụ.
8. **Ghi vết mỗi lần dùng chéo:** sự kiện audit `people.cross_tenant.used` ở đơn vị của lượt chạy (grant, người, đơn vị gốc, server, tool, loại PAT/phiên, run, step) + metric `agentos_cross_tenant_staff_use_total{kind,outcome}`. Cấp và gỡ ghi `people.cross_tenant.granted` / `.revoked` ở cả hai đơn vị.

## Phạm vi

- Áp cho các chiến lược danh tính người: `runner_pat`, `approver_pat`, `item_actor_pat`, `item_actor_sso`, và việc giao/thấy/quyết định phiếu duyệt đích danh (`approval_assignee.resolve_assignee`, `services/api/_approval_cross_tenant.py`).
- Không mở: chạy quy trình của đơn vị khác bằng tay, xem dữ liệu đơn vị khác, phiếu theo vai trò của đơn vị khác, ghi vào đơn vị khác ngoài các bước mà quy trình của chính đơn vị đó đã khai.
- Mức danh tính và giới hạn của từng chiến lược giữ nguyên (vd `item_actor_sso` vẫn chỉ L0 đọc, ADR-0103).

## Đồng ý

- Lead đơn vị gốc chịu trách nhiệm quyết định cấp. Người được cấp đồng ý cho việc dùng PAT tự động bằng mức đồng ý đã có trên PAT (`AUTO_COMMENT_CONSENT_VERSION` cho `item_actor_pat`), không đổi.
- Câu hỏi "người được cấp có cần xác nhận lần nữa không" để ở spec OQ; mặc định: không.

## Audit

- Bảng quyền dùng soft-delete (`status` active → revoked), lịch sử không xoá.
- Mỗi lần dùng chéo một sự kiện audit + `tool_invocations` như mọi lời gọi. Token và secret không vào log, audit, hay `runs.inputs_json`.

## Consequences

- **Đổi quyết định cũ:** bỏ D-2 ("tự chọn đơn vị, không kiểm") và nới R-3 ("lượt chạy chỉ đọc credential của đơn vị chính nó") của spec `cross-tenant-person-pat`. Lượt chạy ở T được đọc đúng một thứ ngoài T: PAT của người có quyền ở T, qua một hàm.
- **Rủi ro còn lại:** lead cấp nhầm ⇒ người đó đứng tên lời gọi ở đơn vị khác tới khi bị gỡ. Giảm bằng: không hạn nhưng có màn xem + gỡ, audit mỗi lần dùng, metric theo dõi.
- **Rủi ro còn lại:** cổng/hệ thống đích có thể từ chối bearer mang đơn vị khác (spec OQ-5). Khi đó lời gọi bằng phiên báo 403 theo câu có sẵn, không đổi danh tính.
- **Vận hành:** người dùng chung chỉ cần PAT ở đơn vị gốc. Tick nhiều đơn vị ở "Kết nối của tôi" thành thừa (spec OQ-1).

## Phương án đã loại

- **Giữ PAT nhóm tự chọn (D-2):** không ai quản lý, phiên SSO không nhân bản được, lượt chờ ở đơn vị khác không gỡ được.
- **Duyệt hai phía (thêm lead đơn vị đích):** B chọn một phía (2026-11-13).
- **Có hạn dùng:** B chọn không hạn.
- **Cho người thuộc hai nhóm `/chains/*` trong Keycloak:** `tenant_of` đang fail-closed theo đúng một đơn vị; hai đơn vị trên một phiên đổi nghĩa của mọi cổng theo tenant.
- **Mở rộng `cross_tenant_policies`:** bảng đó là chính sách đọc sơ đồ nhân sự của hội sở (`mode` CHECK chỉ `'read'`), khác khái niệm. Trộn vào sẽ làm cổng HO đọc thêm nghĩa ghi.
