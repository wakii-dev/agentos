# ADR-0052 — Keycloak làm identity broker cho SSO công ty (mã Inside) và SSO FPT; app chỉ tin token Keycloak

**Status:** Accepted — B (KhoiPD) duyệt 2026-10-08
**Date:** 2026-10-07
**Decider:** KhoiPD (B — Builder)
**Author (M — Maker):** agent (Kiro)
**Approver (A):** KhoiPD · ✅ duyệt 2026-10-08
**BMAD Delegation Level:** **L3** (thay đổi authentication/identity — cần human approval trước khi áp vào realm dùng chung)
**Affected pillars / streams:** Pillar 05 (Keycloak realm) — Harness component **Security**, **Governance**
**Related plan(s):** `docs/specs/kb-policy-chatbot.html` (R-20, D-14, OQ-1…OQ-3, OQ-7)

---

## Context

AgentOps xác thực bằng Keycloak (local image `quay.io/keycloak/keycloak:26.0`; CI dùng realm `ain-dev`). Nhân viên FRT dùng các hệ thống nội bộ với SSO khác: **SSO công ty (mã Inside)** — có phân quyền FPTShop / Long Châu và thêm được bộ phận (B xác nhận 2026-10-07) — và một SSO của FPT. `infra/keycloak/realm-export.json` local hiện không khai identity provider nào (kiểm 2026-10-07); realm `ain-dev` chưa kiểm.

Verify Context7 Keycloak 26.5.2 docs:
- Identity brokering hỗ trợ IdP OIDC và SAML; luồng **First Broker Login** quyết định liên kết/tạo user.
- IdP có thể bật **Store tokens**; app lấy token gốc qua `GET /realms/{realm}/broker/{alias}/token` (cần role `broker/read-token`).
- **Standard Token Exchange V2** (mặc định từ 26.2) chỉ hỗ trợ internal↔internal cùng realm; internal→external và external→internal chỉ có ở **legacy V1 (preview)**, chỉ IdP OIDC.

## Decision

1. Khai **SSO Inside** (nguồn danh tính chính) là **identity provider OIDC** trong realm Keycloak — Inside có cả SAML nhưng đa phần dùng OIDC (B xác nhận 2026-10-07); SAML chỉ dùng khi một hệ thống cụ thể bắt buộc. SSO FPT khai tương tự khi cần.
2. **First Broker Login** liên kết theo định danh chung đã được IT xác nhận (email công ty hoặc mã NV — OQ-2); MUST NOT tự liên kết theo email nếu email không được IdP xác thực (chống account takeover).
3. **IdP mapper** từ SSO Inside: phân quyền FPTShop/Long Châu → claim `chain` (tenant, dùng nguyên `tenant_of()` hiện có); bộ phận → claim/group bộ phận, ánh xạ sang BU ở `kb_scope` (ADR-0054); vai trò → group dùng cho quyền xem (ADR-0047). App **không** đổi: vẫn chỉ verify token Keycloak (JWKS), `tenant_of` fail-closed giữ nguyên.
4. **Gọi hệ thống nội bộ thay user (Phase 2):** ưu tiên (A) service account của AgentOps + truyền mã NV người yêu cầu (đã xác thực từ token), hoặc (B) stored IdP token khi API đích bắt buộc token của chính user. **MUST NOT** dựa vào token exchange V1 preview cho sản phẩm 5+ năm.
5. Thay đổi realm MUST đi qua realm-export/IaC có review; không sửa tay trên realm dùng chung mà không mirror vào source.
6. Keycloak là identity hub và SSO tương lai của công ty; Inside chỉ là IdP tạm, app không nối thẳng Inside; khoá danh tính ổn định = `employee_id`; lộ trình chuyển A → B → C — xem **ADR-0056**.

## Consequences

### Positive
- Nhân viên đăng nhập bằng SSO quen thuộc; code app không đổi.
- Quyền xem tài liệu theo phòng ban đến từ nguồn danh tính chính thức.

### Negative
- Phụ thuộc IT cấp client/app registration ở 2 SSO.
- Stored token (B) mở rộng bề mặt bảo mật: phải giới hạn role `read-token`, TTL, audit.

### Neutral
- Local kind vẫn dùng user seed; IdP chỉ cấu hình ở realm môi trường thật.

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | App tự tích hợp trực tiếp 2 SSO | Nhân đôi logic auth, phá `auth.py` fail-closed hiện có |
| A2 | Token exchange V1 (internal→external) | Preview, không phải hướng Keycloak ưu tiên; rủi ro cho dự án dài hạn |
| A3 | Đồng bộ user bằng LDAP federation | Chỉ hợp khi SSO là AD/LDAP; chưa biết (OQ-1) |

## Implementation Tasks

- `infra/keycloak/realm-export.json` (+ realm `ain-dev` qua quy trình DevOps) — IdP, First Broker Login, mapper.
- `services/api/auth.py` — không đổi logic; thêm test xác nhận group từ IdP mapper đi vào `Principal.groups`.
- Phase 2: client `read-token` riêng, giới hạn scope; audit mỗi lần lấy token.

## References

- Keycloak 26.5.2 docs: identity-broker/tokens, securing-apps/token-exchange (Context7 `/keycloak/keycloak/26.5.2`)
- Spec: `docs/specs/kb-policy-chatbot.html`
- Related ADRs: ADR-0006 (RBAC matrix), ADR-0047, ADR-0053, ADR-0054, ADR-0056
