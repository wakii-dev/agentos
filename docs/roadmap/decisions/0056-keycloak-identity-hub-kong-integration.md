# ADR-0056 — Keycloak là identity hub (SSO tương lai của công ty); SSO Inside chỉ là IdP tạm; tích hợp hệ thống đi qua Kong

**Status:** Accepted — B (KhoiPD) duyệt 2026-10-08
**Date:** 2026-10-07
**Decider:** KhoiPD (B — Builder; đồng thời quản lý realm Keycloak và client SSO Inside)
**Author (M — Maker):** agent (Kiro)
**Approver (A):** KhoiPD · ✅ duyệt 2026-10-08
**BMAD Delegation Level:** **L3** (kiến trúc danh tính + biên tích hợp dùng chung toàn công ty)
**Affected pillars / streams:** Pillar 05 (Keycloak, API gateway) — Harness components **Security**, **Governance**, **Tool**
**Related plan(s):** `docs/specs/kb-policy-chatbot.html` (D-14, D-20) · ADR-0052, ADR-0053, ADR-0055

---

## Context

B xác nhận 2026-10-07:
- Keycloak (realm `ain-dev`, do B quản lý) **sẽ là SSO tiếp theo của cả công ty**; hiện phải dùng tạm **SSO cũ (mã Inside)**.
- SSO Inside cho đăng ký nhiều client (B quản lý).
- FRT đã có API gateway: **Kong** và **Zuul**.

Câu hỏi: có cần xây một "integration gateway/middleware" giữa Keycloak và các SSO, dùng chung cho công ty?

Đã verify (Context7, 2026-10-07):
- Keycloak brokering OIDC/SAML, First Broker Login, IdP mapper, stored tokens là tính năng có sẵn (Keycloak 26.5.2 docs).
- Kong plugin `openid-connect` xác thực bearer token bằng `issuer` discovery/JWKS, hỗ trợ nhiều issuer (`issuers_allowed`, `extra_jwks_uris`), xoay khoá (`rediscovery_lifetime`), đẩy claim xuống upstream (`upstream_headers_claims`). **Chưa kiểm** bản Kong FRT đang chạy có plugin này không (trước nay `openid-connect` thuộc bản Enterprise).
- Zuul 1 / Spring Cloud Netflix Zuul ở chế độ bảo trì; Spring khuyến nghị Spring Cloud Gateway thay thế (nguồn: web search 2026-10-07). Chưa kiểm FRT đang dùng Zuul 1 hay Zuul 2.

## Decision

### 1. Không xây middleware giữa Keycloak và các SSO
Keycloak **là** middleware danh tính. Liên kết SSO Inside/SSO FPT làm bằng cấu hình realm (IdP, First Broker Login, mapper), quản lý bằng IaC/realm-export có review. Logic đặc thù (claim Inside lạ) MUST viết dưới dạng **Keycloak SPI** (mapper/authenticator) chạy trong Keycloak — MUST NOT thêm service trung gian xử lý token.

### 2. Keycloak là identity hub; mọi app nối vào Keycloak, không nối thẳng Inside
- SSO Inside nối Keycloak bằng **OIDC** (Inside có SAML nhưng đa phần dùng OIDC — B 2026-10-07), đăng ký **một** client cho Keycloak (dù Inside cho phép nhiều client). App mới (AgentOps và về sau) MUST là client OIDC của Keycloak, MUST NOT đăng ký client trực tiếp với Inside. Nhờ vậy khi bỏ Inside, không app nào phải sửa.
- **Khoá danh tính ổn định:** user trong Keycloak gắn thuộc tính `employee_id` (mã NV, bất biến). App MUST dùng `sub` của Keycloak và/hoặc `employee_id`; MUST NOT lưu `sub` của Inside làm khoá người dùng. Account linking theo `employee_id` (không theo email chưa xác thực).
- **Hợp đồng claim độc lập nguồn:** token Keycloak luôn mang `chain` (tenant), `departments` (mã bộ phận), `employee_id`, roles/groups. Mapper dịch từ Inside sang hợp đồng này; khi bỏ Inside, cùng các claim đó lấy từ thuộc tính user của Keycloak. Hợp đồng ghi trong `docs/conventions/` (thêm khi implement).

### 3. Lộ trình chuyển SSO (app không đổi ở mọi bước)

| Giai đoạn | Nguồn đăng nhập | Ghi chú |
|---|---|---|
| A — hiện tại | Inside (IdP) → Keycloak broker → app | Mapper ra hợp đồng claim; lưu `employee_id` |
| B — Keycloak làm chủ | Keycloak tự xác thực (mật khẩu/MFA của Keycloak), user + thuộc tính đồng bộ từ nguồn nhân sự; Inside vẫn bật song song | Chuyển dần theo nhóm người dùng/tenant |
| C — bỏ Inside | Tắt IdP Inside | Không app nào cần đổi vì chỉ tin token Keycloak |

### 4. Tích hợp hệ thống nội bộ đi qua Kong
- **Gọi ra** (connector ADR-0055, action tool ADR-0053): hệ thống nào đã publish qua Kong thì AgentOps MUST gọi qua route Kong (không đi tắt vào backend) để dùng chung routing, rate limit, allowlist/mTLS, xác thực service account ở gateway. `base_url` của connector trỏ route Kong.
- **Gọi vào** (API/MCP của AgentOps cho app khác): MAY publish qua Kong với xác thực token Keycloak ở gateway (`openid-connect` nếu license cho phép, hoặc plugin JWT với JWKS). App **vẫn** tự verify JWT + `tenant_of()` (defense in depth) — không tin header do gateway chèn làm nguồn danh tính duy nhất.
- **Zuul:** không tạo route mới trên Zuul cho hạng mục này; hệ thống chỉ có trên Zuul thì vẫn gọi được qua đó.

### 5. Integration hub: module trong AgentOps trước, tách service khi có consumer thứ hai
Connector framework + credential vault + ToolRegistry/MCP được xây như một module có ranh giới rõ trong AgentOps (không phụ thuộc domain chatbot). Khi có app thứ hai cần cùng năng lực, tách thành service riêng sau Kong — cùng cách `services/runtime/ai/gateway.py` được thiết kế để "lift out" khi có consumer thứ hai.

## Consequences

### Positive
- Không thêm điểm hỏng/lỗ bảo mật trên đường đăng nhập của cả công ty.
- Chuyển từ Inside sang Keycloak không làm app nào phải sửa.
- Tận dụng Kong sẵn có cho mọi lời gọi tới hệ thống nội bộ; không dựng gateway song song.

### Negative
- Keycloak trở thành hạ tầng trọng yếu toàn công ty: cần HA, backup, giám sát, quy trình đổi realm có review.
- Phụ thuộc license/plugin của Kong để xác thực token ở gateway (chưa kiểm).
- Giai đoạn B cần nguồn đồng bộ nhân sự cho thuộc tính user.

### Neutral
- Realm `ain-dev` hiện là realm dev dùng chung; realm production cho toàn công ty là quyết định riêng khi tới giai đoạn B.

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | Middleware riêng giữa Keycloak và các SSO | Lặp lại Keycloak, tự xử lý token = rủi ro bảo mật, thêm điểm hỏng |
| A2 | Mỗi app nối thẳng SSO Inside | Bỏ Inside sau này phải sửa mọi app |
| A3 | Tách integration hub thành service ngay | Chưa có consumer thứ hai, hợp đồng chưa ổn định — tốn vận hành sớm |
| A4 | Gọi thẳng backend hệ thống nội bộ, bỏ qua Kong | Mất rate limit/allowlist/audit chung; lệch chuẩn hạ tầng FRT |
| A5 | Route mới trên Zuul | Zuul 1 đang bảo trì; Kong là lựa chọn hiện hành |

## Implementation Tasks

- Realm `ain-dev` (IaC/realm-export): IdP Inside, First Broker Login theo `employee_id`, mapper ra hợp đồng claim (`chain`, `departments`, `employee_id`, roles).
- `services/api/auth.py` — đọc thêm `departments`, `employee_id` vào `Principal` (giữ `tenant_of()` fail-closed); test với token có/không claim.
- `docs/conventions/identity-claims.md` (mới) — hợp đồng claim Keycloak.
- Connector (ADR-0055): `base_url` qua Kong; allowlist host = route Kong.
- Kiểm bản Kong + plugin xác thực token đang có (DevOps/B) trước khi publish API AgentOps qua Kong.

## Responsible AI Checklist

L3 — hoàn tất `docs/governance/responsible-ai-checklist.md` trước khi áp thay đổi realm vào môi trường dùng chung.

## References

- Keycloak 26.5.2 docs — identity brokering, token exchange (Context7 `/keycloak/keycloak/26.5.2`)
- Kong docs — OpenID Connect plugin (Context7 `/kong/developer.konghq.com`)
- Spring Cloud Netflix maintenance mode (Zuul 1) — spring.io blog 2018-12 (qua web search)
- Related ADRs: ADR-0052, ADR-0053, ADR-0054, ADR-0055
- Code: `services/api/auth.py`, `services/runtime/ai/gateway.py`, `services/runtime/tools/http_gateway.py`
