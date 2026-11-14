# ADR-0106 — Nhân viên dùng chung: lead đơn vị gốc cấp quyền làm việc ở đơn vị khác

**Status:** Accepted — B duyệt 2026-11-14 ("approve spec cross-tenant-staff"); hiện thực trên nhánh `feat/2056-cho-chung-ams-lead` (handoff `docs/_handoff/cross-tenant-staff-stage-1-done.md`)
**Date:** 2026-11-13 (cập nhật cùng ngày theo trả lời OQ của B: phạm vi phòng, thông báo FPT Chat, chuyển đổi PAT nhóm cũ)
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

1. **Một nguồn sự thật cho "làm việc ở đơn vị khác":** bảng mới `cross_tenant_staff_grants` (người, đơn vị gốc, đơn vị đích, trạng thái, ai cấp, ai gỡ). `works_in_tenant` đọc bảng này. PAT nhóm không còn là bằng chứng; dữ liệu cũ được chuyển thành dòng quyền (mục 10).
2. **Ai cấp:** người có quyền mới `people.cross_tenant.manage` ở **đơn vị gốc** của người được cấp, trên màn "Nhân sự của phòng" (`/department-staff`). Mặc định quyền này gán cho các vai trò lead (`finance.tax_lead`, `hr.lead`, `legal.lead`, `ecommerce.lead`, `marketing.lead`, `ams.lead`) và `platform.admin`, không `kb.lead` (B 2026-11-13); chỉnh được qua ma trận RBAC.
   - **Phòng** (B 2026-11-13) = tiền tố của vai trò lead trong Keycloak: `ams.lead` → phòng `ams`, `finance.tax_lead` → phòng `finance` (repo không có vai trò `finance.lead`). Lead chỉ thấy và cấp/gỡ cho người **cùng đơn vị gốc** có ít nhất một vai trò `<phòng>.*`. `platform.admin` thấy toàn đơn vị gốc. Không dùng thuộc tính `department`.
   - Đơn vị đích chọn được: mọi đơn vị đang hoạt động, trừ đơn vị gốc và hub `frt`.
3. **Duyệt một phía:** lead đơn vị gốc cấp là có hiệu lực. Đơn vị đích không duyệt.
4. **Không hạn dùng.** Quyền còn tới khi lead gỡ.
5. **Gỡ có hiệu lực ngay:** mọi lời gọi kiểm quyền tại thời điểm gọi, không cache. Lượt chạy đang chờ người đó ở đơn vị đích được đánh thức và kết thúc với câu "đã bị gỡ quyền làm việc ở đơn vị T".
6. **Dùng lại credential ở đơn vị gốc, không nhân bản:**
   - PAT: lượt chạy ở T không thấy PAT của X ở T và X có quyền ở T ⇒ đọc PAT của X ở đơn vị gốc (cùng `credential_system`), vault của đơn vị gốc. Một hàm đọc duy nhất, gọi từ `mcp_person_pat.item_actor_identity` và `person_identity`.
   - Phiên SSO: X đăng nhập ở đơn vị gốc ⇒ nạp lại slot của X cho các lượt chờ ở mọi đơn vị X có quyền (`refill_waits` chạy theo từng đơn vị trong danh sách quyền). Slot vẫn khoá theo đơn vị của lượt chạy như ADR-0103.
7. **Không có quyền ⇒ fail-closed + lý do:** lỗi cuối (không chờ, không retry) nêu người, đơn vị của lượt chạy, đơn vị gốc, và cách sửa ("nhờ lead đơn vị gốc cấp ở Nhân sự của phòng"). Không bao giờ chuyển sang credential của người khác hay của dịch vụ.
8. **Ghi vết mỗi lần dùng chéo:** (B 2026-11-14, OQ-12: màn của lead hiện "lần dùng gần nhất" của từng quyền, đọc từ chính sự kiện này theo `grant_id`) sự kiện audit `people.cross_tenant.used` ở đơn vị của lượt chạy (grant, người, đơn vị gốc, server, tool, loại PAT/phiên, run, step) + metric `agentos_cross_tenant_staff_use_total{kind,outcome}`. Cấp và gỡ ghi `people.cross_tenant.granted` / `.revoked` ở cả hai đơn vị.
9. **Thông báo cấp/gỡ (B 2026-11-13):** người được cấp nhận tin FPT Chat tới email của họ, qua đường gửi có sẵn `services/notifications/service.py::send_text` → `services/integrations/fptchat/client.py::FPTChatClient.send_message` (cùng đường skill `notify` dùng). Gửi sau khi ghi quyền, một lần, không retry. Gửi lỗi **không chặn** cấp/gỡ, nhưng mọi kết quả được ghi: audit `people.cross_tenant.notified`, metric `agentos_notify_send_total`, log, và `notification.outcome` trong response.
10. **Chuyển đổi dữ liệu cũ và đóng đường tự tick (B 2026-11-13, spec OQ-1 a):**
    - Mỗi (người, đơn vị đích) đang có PAT nhóm sống (spec `cross-tenant-person-pat`) được chuyển thành một dòng quyền `source='migration'`, hiện trên màn của lead để xem và gỡ. Việc chuyển chạy bằng backfill riêng (dry-run mặc định, `--apply`), không nằm trong `migrations/`, vì đơn vị gốc của người chỉ có trong thư mục người dùng (bảng `mcp_credentials` không lưu). Không thông báo hàng loạt.
    - Ô "Tôi làm việc ở nhiều đơn vị" ẩn khỏi Kết nối của tôi, và `POST /mcp/credentials` từ chối `tenants` khác rỗng. Từ nay chỉ lead cấp. Chỉ ẩn UI là không đủ: gọi API vẫn tạo được PAT ở đơn vị khác không qua lead, và lượt chạy ở đơn vị đó đọc thẳng PAT ấy.
    - Gỡ quyền thu hồi luôn các bản PAT nhân bản của người đó ở đơn vị đích. Nếu không, "gỡ có hiệu lực ngay" (mục 5) sai với người đã đăng ký bằng ô tick cũ, vì bản nhân bản tiếp tục chạy qua đường đọc theo đơn vị. Việc thu hồi dùng `revoke_credential(is_admin=True)` dù lead không phải chủ PAT; đường duy nhất gọi nó đã kiểm quyền của lead với người đó.

## Phạm vi

- Áp cho các chiến lược danh tính người: `runner_pat`, `approver_pat`, `item_actor_pat`, `item_actor_sso`, và việc giao/thấy/quyết định phiếu duyệt đích danh (`approval_assignee.resolve_assignee`, `services/api/_approval_cross_tenant.py`).
- Không mở: chạy quy trình của đơn vị khác bằng tay, xem dữ liệu đơn vị khác, phiếu theo vai trò của đơn vị khác, ghi vào đơn vị khác ngoài các bước mà quy trình của chính đơn vị đó đã khai.
- Mức danh tính và giới hạn của từng chiến lược giữ nguyên (vd `item_actor_sso` vẫn chỉ L0 đọc, ADR-0103).

## Đồng ý

- Lead đơn vị gốc chịu trách nhiệm quyết định cấp. Người được cấp được báo qua FPT Chat (mục 9), không phải xác nhận. Đồng ý cho việc dùng PAT tự động vẫn là mức đồng ý đã có trên PAT (`AUTO_COMMENT_CONSENT_VERSION` cho `item_actor_pat`), không đổi.

## Audit

- Bảng quyền dùng soft-delete (`status` active → revoked), lịch sử không xoá.
- Mỗi lần dùng chéo một sự kiện audit + `tool_invocations` như mọi lời gọi. Token và secret không vào log, audit, hay `runs.inputs_json`.

## Consequences

- **Đổi quyết định cũ:** bỏ D-2 ("tự chọn đơn vị, không kiểm") và nới R-3 ("lượt chạy chỉ đọc credential của đơn vị chính nó") của spec `cross-tenant-person-pat`. Lượt chạy ở T được đọc đúng một thứ ngoài T: PAT của người có quyền ở T, qua một hàm.
- **Rủi ro còn lại:** lead cấp nhầm ⇒ người đó đứng tên lời gọi ở đơn vị khác tới khi bị gỡ. Giảm bằng: không hạn nhưng có màn xem + gỡ, audit mỗi lần dùng, metric theo dõi.
- **Rủi ro còn lại:** cổng/hệ thống đích có thể từ chối bearer mang đơn vị khác (spec OQ-5, B đồng ý kiểm ở E2E). Khi đó lời gọi bằng phiên báo 403 theo câu có sẵn, không đổi danh tính.
- **Rủi ro còn lại:** phạm vi phòng theo tiền tố vai trò phụ thuộc cách đặt tên vai trò; vai trò không theo mẫu `<phòng>.*` (vd `builder.finance`) không thuộc phòng nào ngoài tiền tố của nó.
- **Rủi ro còn lại:** giữa lúc deploy và lúc chạy backfill, người có PAT nhóm chưa được chuyển bị từ chối (fail-closed, có lý do, chạy lại được). Không giữ đường đọc PAT nhóm song song để lấp khoảng này (hai nguồn sự thật).
- **Rủi ro còn lại:** dòng chuyển đổi của người không có vai trò `<phòng>.*` khớp lead nào chỉ `platform.admin` thấy và gỡ được (spec OQ-11, B chấp nhận 2026-11-14); backfill in danh sách này (`admin_only`) cho quản trị.
- **Rủi ro còn lại:** `revoke_credential(is_admin=True)` do lead kích hoạt; reviewer phải kiểm cờ này không bị truyền từ nơi nào khác.
- **Vận hành:** người dùng chung chỉ cần PAT ở đơn vị gốc. Ô tick nhiều đơn vị ở "Kết nối của tôi" bị ẩn; mã `register_group` còn lại không có người gọi ⇒ mở issue `kind::tech-debt` để gỡ sau (ngoài phạm vi spec này).

## Phương án đã loại

- **Giữ PAT nhóm tự chọn (D-2):** không ai quản lý, phiên SSO không nhân bản được, lượt chờ ở đơn vị khác không gỡ được.
- **Bỏ dữ liệu PAT nhóm cũ, không chuyển:** B chọn chuyển (OQ-1 a). Bỏ sẽ cắt ngay những người đang làm việc xuyên đơn vị theo cách cũ.
- **Giữ ô tick song song với lead cấp:** hai nguồn quyết định "làm việc ở đơn vị khác", trái mục tiêu một nguồn sự thật.
- **Duyệt hai phía (thêm lead đơn vị đích):** B chọn một phía (2026-11-13).
- **Có hạn dùng:** B chọn không hạn.
- **Cho người thuộc hai nhóm `/chains/*` trong Keycloak:** `tenant_of` đang fail-closed theo đúng một đơn vị; hai đơn vị trên một phiên đổi nghĩa của mọi cổng theo tenant.
- **Mở rộng `cross_tenant_policies`:** bảng đó là chính sách đọc sơ đồ nhân sự của hội sở (`mode` CHECK chỉ `'read'`), khác khái niệm. Trộn vào sẽ làm cổng HO đọc thêm nghĩa ghi.
