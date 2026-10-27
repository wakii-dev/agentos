# ADR-0097 — Quyền duyệt KB lấy từ hệ thống định danh (SSO/IAM → Keycloak), AgentOS không giữ dữ liệu phân quyền

**Status:** Accepted
**Date:** 2026-10-27
**Decider:** B (Builder) — trong lúc làm spec `docs/specs/kb-doc-faq-lifecycle.html`, 2026-10-27: *"Cái nào có quyền SSO/IAM kế thừa, không có thì keycloak hoặc sau này 1 hệ thống khác làm quyền riêng, agentos không làm quyền"*
**BMAD Delegation Level:** L3 (đổi nơi giữ dữ liệu phân quyền)
**Affected pillars / streams:** Pillar 06 (governance: ai được duyệt) · KB vòng đời Văn bản & FAQ
**Related:** spec `kb-doc-faq-lifecycle` D-5, D-15, R-4 · ADR-0077 (chuỗi duyệt theo danh mục là dữ liệu) · ADR-0074 / ADR-0075 (tenant, phạm vi)
**Supersedes (một phần):** spec `kb-doc-faq-lifecycle` D-5 bản đầu (bảng `kb_department_member` quản lý trên Portal)

---

## Context

Spec `kb-doc-faq-lifecycle` bản đầu (D-5) đặt quyền theo phòng ban thành **hai lớp**: vai `kb.author` / `kb.lead` trong Keycloak, cộng bảng `kb_department_member` do quản trị KB sửa trên Portal. Như vậy AgentOS giữ một phần dữ liệu phân quyền: ai là Cấp 1 / Cấp 2 của phòng ban nào. Người quản trị phải làm ở hai nơi, và AgentOS trở thành một nguồn phân quyền thứ hai bên cạnh SSO/IAM.

## Decision

- **AgentOS MUST NOT giữ dữ liệu phân quyền.** AgentOS chỉ *đọc* quyền từ hệ thống định danh và *áp dụng* nó: ai được thao tác, ở cấp nào, cho phòng ban nào.
- **Thứ tự nguồn quyền:** (1) kế thừa từ SSO/IAM của công ty khi có; (2) không có thì Keycloak (vai / nhóm do quản trị Keycloak cấp); (3) sau này có thể thay bằng một hệ thống phân quyền riêng. Đổi nguồn = đổi cấu hình bộ đọc quyền, không đổi luật duyệt.
- **Cách đọc** (một module duy nhất, cổng `department_access`): cấp và phòng ban của người dùng suy ra từ token đã xác thực:
  - nhóm dạng `kb/<phòng-ban>/<author|lead>` (Keycloak group hoặc nhóm do IAM đẩy vào token) cho biết cấp theo từng phòng ban;
  - nếu không có nhóm đó: vai chung `kb.author` / `kb.lead` (và vai cũ `hr.operator` / `hr.lead` tương đương) áp cho các phòng ban trong claim `departments` của SSO.
- Việc cần biết "ai là Cấp 2 của phòng ban X" khi không có token (người nhận thông báo, job đêm) MUST tra hệ thống định danh (Keycloak admin API / IAM directory), không tra bảng của AgentOS.
- **Dịch tên quyền (mapping) làm ở Keycloak**, không ở AgentOS (B, 2026-10-27: *"hướng mapping để keycloak đi, agentos tự chủ được, không lệ thuộc FRT, sau này apply công ty thành viên khác cũng tiện"*). IAM của mỗi công ty dùng tên riêng; mapper / identity-broker mapper của Keycloak đổi sang hợp đồng claim chuẩn ở trên. AgentOS không có màn hình, bảng hay file cấu hình mapping quyền, và không có code riêng cho IAM của FRT.
- `platform.admin` chỉ xem + cấu hình KB (D-15), không thao tác thay Cấp 1 / Cấp 2.
- AgentOS vẫn giữ **cấu hình nghiệp vụ** không phải quyền: chuỗi duyệt theo danh mục (ADR-0077), danh mục nào thuộc phòng ban nào (`kb_category.owner_department_slug`, giá trị trùng mã phòng ban của hệ thống định danh), mã lý do huỷ, ngưỡng, SLA.

## Consequences

### Positive
- Một nguồn phân quyền duy nhất. Nghỉ việc / chuyển phòng ban trên SSO/IAM thì quyền trong AgentOS đổi theo ngay, không bị quên dọn ở Portal.
- Cùng code chạy được ở công ty khác: chỉ cấu hình bộ đọc quyền.

### Negative / residual risk
- Cần quản trị Keycloak (hoặc IAM) tạo nhóm / gán vai cho Cấp 1, Cấp 2 từng phòng ban. Trên CI do team AgentOS làm bằng quyền admin realm `ain-dev`.
- Quyền chỉ đổi khi token mới được cấp (đăng nhập lại / làm mới token).
- Thông báo cho "Cấp 2 của phòng ban X" phụ thuộc Keycloak admin API; API lỗi thì gửi thất bại có ghi lại (fail-loud), Portal vẫn hiện việc chờ.

## Implementation

Spec `kb-doc-faq-lifecycle` D-5 (bản sửa), task T-12: bỏ bảng `kb_department_member` và màn quản lý thành viên trên Portal; `department_access` đọc từ `Principal` (groups, roles, departments); người nhận thông báo tra Keycloak; người upload được ghi lại cấp tại thời điểm upload (dùng cho `origin_kind = LEAD`).
