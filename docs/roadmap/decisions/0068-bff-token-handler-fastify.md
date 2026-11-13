# ADR-0068 — BFF token-handler: token **không bao giờ** nằm trong trình duyệt; Fastify + `openid-client`, cookie HttpOnly/Secure/SameSite + CSRF; BFF chỉ ghép dữ liệu và relay SSE, không nghiệp vụ / không LLM / không tự kiểm quyền

**Status:** Proposed — chờ B duyệt cùng `approve spec v3-digital-workforce`
**Date:** 2026-10-14
**Decider:** KhoiPD (B — Builder, CTO)
**Author (M — Maker):** agent (Claude Code)
**Approver (A):** **KhoiPD (CTO)** — ⬜ chờ ký **Responsible AI Checklist** (`docs/governance/responsible-ai-checklist.md`) trước merge; miễn RAI phải ghi trong một ADR riêng (rules §11).
**BMAD Delegation Level:** **L3** (đường xác thực của toàn bộ bề mặt người dùng; sai = lộ phiên của mọi user)
**Affected pillars / streams:** Pillar 03 (`services/ui-v2`) · Pillar 04 (core API nhận token/claim) · Pillar 05 (chart `agentos-bff`, ingress, Redis session) · Pillar 06 (auth, audit)
**Related plan(s):** SoT `docs/_handoff/v3-digital-workforce-decisions-2026-10-14.md` §3, §4 · **B-P0-5** · ADR-0067 (ngôn ngữ theo tầng), ADR-0059 (client Cowork), ADR-0052/0056 (Keycloak), ADR-0069 (deployment mới)
**Reuse strategy:** **ADOPT** Fastify **5.12.7** + `openid-client` **6.8.8** + `@fastify/cookie` (verified `npm view` / Context7 2026-10-14) · **LEARN** mẫu *BFF token-handler* (OAuth 2.0 for Browser-Based Applications) · **AVOID** tự viết OIDC client, AVOID lưu token ở bất kỳ nơi nào JavaScript của trang đọc được.

---

## Context

**Sự thật đã kiểm (2026-10-14):** `services/ui-v2/src/lib/authToken.ts:6-20` lưu **access token dạng bearer trong `localStorage`** với key `agentops-v2.token` (cùng `agentops-v2.user`, `agentops-v2.locale`), đọc/ghi bằng `localStorage.getItem/setItem`. Hệ quả: **một lỗ XSS bất kỳ** trên bề mặt ui-v2 (và ui-v2 render markdown từ KB / sổ tay / A2A / MCP — tức nội dung **không tin cậy**) là lấy được token của user và dùng nó ngoài trình duyệt cho tới khi hết TTL. Đây là nửa đầu của **B-P0-5** (nửa sau — WebView tự duyệt hiệu ứng ghi — xử lý ở ADR-0059 §5).

v3 là deployment mới (ADR-0069) nên không phải "vá dần": có thể dựng đúng đường xác thực ngay từ đầu. ADR-0067 đã đặt BFF ở tầng TypeScript/Node vì lớp này phải nằm **cùng origin với trình duyệt** để dùng được cookie `__Host-` + SameSite, và phải nói **cùng** ngôn ngữ/kiểu với FE (codegen từ OpenAPI).

## Decision

1. **Trình duyệt không bao giờ giữ access token hay refresh token.** `localStorage`/`sessionStorage`/JS-readable cookie đều **CẤM** cho token. Phiên web = **một cookie phiên opaque** do BFF phát.
2. **BFF = `agentos-bff`, TypeScript · Node · Fastify 5.12.7**, cùng origin với FE (đi qua cùng ingress/host, ADR-0069). Luồng đăng nhập: **Authorization Code + PKCE với Keycloak** do **`openid-client` 6.8.8** thực hiện **ở server**; BFF nhận code, đổi token, **giữ access/refresh token ở phía server** (Redis session store, có TTL + xoá khi logout), trả về trình duyệt **chỉ** cookie phiên.
3. **Cookie (MUST):** `HttpOnly`; `Secure` (dùng `secure: 'auto'` của `@fastify/cookie` để local HTTP vẫn chạy — verified Context7); `SameSite=Lax` cho cookie phiên (đủ cho điều hướng đăng nhập) và **`SameSite=Strict`** cho cookie thao tác ghi nếu tách; **`signed: true`** (có secret, verified Context7); tiền tố **`__Host-`** (khuyến nghị chính thức của `@fastify/cookie` để chống cookie-tossing); `Path=/`; không `Domain` (ghim host).
4. **CSRF (MUST):** mọi request **đổi trạng thái** phải qua **double-submit token** (cookie không-HttpOnly chứa CSRF token + header cùng giá trị) **và** kiểm **`Origin`/`Sec-Fetch-Site`**; thiếu/ lệch ⇒ **403**. `SameSite` là lớp thứ hai, **không** phải lớp duy nhất.
5. **Ranh giới của BFF (MUST NOT):** BFF **không** chứa logic nghiệp vụ, **không** gọi LLM, **không** tự quyết quyền. BFF chỉ: (a) đổi cookie phiên → bearer token nội bộ khi gọi core, (b) **ghép dữ liệu theo màn hình** (gọi 2–5 endpoint core rồi gộp), (c) **relay SSE** từ core về FE, (d) đặt/huỷ cookie. **Core vẫn là nơi duy nhất** kiểm RBAC/tenant/delegation và ghi audit — BFF gửi token user, không gửi "tôi đã kiểm rồi". Mọi endpoint ghép của BFF phải map 1-1 tới endpoint core có thật (contract-first, ADR-0067); **không** mint endpoint nghiệp vụ mới ở BFF.
6. **Cowork / mobile dùng bearer, không cookie:** host Tauri thực hiện **PKCE** và cất refresh/offline token trong **keychain OS** (ADR-0059), gọi **cùng những endpoint ghép** của BFF bằng `Authorization: Bearer`. ⇒ BFF nhận **hai** cách xác thực (cookie cho web, bearer cho native) nhưng **một** đường dữ liệu. WebView trong Cowork **không** được dùng để duyệt hiệu ứng ghi (ADR-0059 §5) và **không** giữ token.
7. **Logout/thu hồi:** xoá cookie + **xoá session server-side** + gọi end-session của Keycloak; thu hồi thiết bị/offline session theo ADR-0066 §5.
8. **Observability + guardrail:** BFF expose `/metrics`, propagate OTel `trace_id` sang core (ADR-0067 §2.4); auth default **DENY**; không log token/cookie/PII; cùng guardrail `eslint` + ngân sách file + config tập trung như `services/ui-v2`.

## Consequences

### Positive
- **XSS không còn lấy được token**: giá trị duy nhất trong trình duyệt là cookie `HttpOnly` mà JS không đọc được; token sống ở server có TTL và thu hồi được ngay. Đóng nửa đầu B-P0-5.
- Refresh token **không bao giờ** xuống trình duyệt (vốn là thứ nguy hiểm nhất khi rò).
- Màn hình nặng dữ liệu gọi **một** lượt tới BFF thay vì 3–5 lượt từ trình duyệt ⇒ ít round-trip, FE đơn giản hơn.
- Có một chỗ duy nhất để làm rate-limit/CSRF/cookie cho bề mặt web.

### Negative
- **Thêm một dịch vụ + một store phiên** (Redis) vào đường tới hạn của mọi request web: BFF chết = web chết ⇒ cần ≥ 2 replica, probe, metric, runbook.
- **Thêm một chặng độ trễ**; relay SSE qua BFF phải giữ kết nối dài (timeout ingress, backpressure) — phải test với SSE thật, không mock.
- **Hai đường xác thực** (cookie web / bearer native) ⇒ test contract phải phủ cả hai; rủi ro logic lệch nếu không dùng chung middleware.
- Nguy cơ **nghiệp vụ trôi vào BFF** — phải chặn bằng review ("đúng tầng") và luật §5.

### Neutral
- v2 (`services/ui` + `services/ui-v2` hiện tại với `authToken.ts`) **giữ nguyên** cho tới khi tắt (ADR-0069); ADR này chỉ áp cho deployment mới.
- Nếu sau này đặt Kong/ingress trước BFF, mô hình cookie không đổi (cùng origin là yêu cầu, không phải thành phần).

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | **Giữ bearer trong `localStorage`** (như ui-v2 hôm nay) | B-P0-5: XSS lấy được token; ui-v2 render nội dung không tin cậy (KB/sổ tay/A2A/MCP) nên bề mặt XSS là thật, không giả định. |
| A2 | Token trong **memory + silent refresh bằng iframe** | Mất phiên khi reload/tab mới; third-party-cookie blocking làm silent refresh hỏng; refresh token vẫn phải ở đâu đó trong trình duyệt. |
| A3 | **Service worker giữ token** | Phức tạp, dễ sai, vẫn trong vùng JS của trang; không chặn được XSS khai thác qua chính service worker. |
| A4 | **BFF viết bằng Python** (cùng core) | Lớp này phải cùng origin và nói cùng kiểu với FE (codegen TS); gộp vào core Python biến core thành "cả session store cả domain" (trái §5 ranh giới) và kéo thêm tải vào tầng đang nghẽn event-loop (ADR-0067, baseline ~5,3 rps/pod). |
| A5 | **Gộp BFF vào ingress/Kong** (plugin OIDC) | Kong OSS không làm được (plugin `jwt` không JWKS/`aud`; OIDC là Enterprise — board review §8 dòng 26); và vẫn cần một chỗ để **ghép dữ liệu theo màn hình** + relay SSE. |
| A6 | Không có BFF, FE gọi core trực tiếp bằng cookie | Core không cùng origin với FE trong mọi môi trường; đẩy CSRF/cookie/session vào tầng domain ⇒ trộn trách nhiệm, khó test. |

## Implementation Tasks

### BFF (`services/bff/`, **mới** — TypeScript/Fastify)
- Scaffold Fastify 5.12.7 + `@fastify/cookie` (secret, `signed`, `secure:'auto'`, `__Host-`) + `openid-client` 6.8.8 (Auth Code + PKCE với Keycloak); session store Redis (TTL, logout xoá).
- Middleware: CSRF double-submit + kiểm `Origin`/`Sec-Fetch-Site`; auth default DENY; **hai nhánh xác thực dùng chung một hàm** (cookie → session → bearer nội bộ; hoặc bearer từ native).
- Endpoint **ghép theo màn hình** (map 1-1 tới endpoint core thật, sinh type từ OpenAPI `openapi-typescript` 7.13.0) + **relay SSE**; `/metrics`; OTel propagation.

### Frontend (`services/ui-v2/src/`)
- Deployment mới: **bỏ hẳn** đường token trong trình duyệt — không dùng khuôn `services/ui-v2/src/lib/authToken.ts` (localStorage); `lib/http.ts` (hiện có) gọi BFF với `credentials: 'include'` + header CSRF; native (Tauri) dùng bearer từ keychain qua `lib/desktop.ts` (mới, ADR-0059).

### Infra
- `infra/helm/agentos-bff/` (**mới**, ≥ 2 replica), cùng host/ingress với FE (same-origin), Redis cho session, secret cookie + client secret qua Secret/ExternalSecrets (ADR-0069 env prefix `AGENTOS_*`).

### Tests
- `services/bff/test/` (mới): không có `Set-Cookie` nào thiếu `HttpOnly`/`Secure`/`SameSite` (**đỏ-khi-gỡ**); request ghi thiếu CSRF ⇒ 403; `Origin` lệch ⇒ 403; logout ⇒ session server-side mất + cookie bị xoá; SSE relay giữ kết nối và truyền đủ frame; **grep gate**: 0 lần xuất hiện token trong `localStorage`/`sessionStorage` ở FE của deployment mới.
- E2E thật qua ingress (không dev server): login Keycloak → cookie → gọi endpoint ghép → SSE → logout.

## References

- Sự thật code: `services/ui-v2/src/lib/authToken.ts:6-20` (localStorage `agentops-v2.token`) · `services/ui-v2/src/lib/http.ts`
- SoT quyết định: `docs/_handoff/v3-digital-workforce-decisions-2026-10-14.md` §3 (bảng BFF), §4 · Board review `docs/architecture/v3-digital-workforce-board-review.html` §8 dòng 16, 17, 26 · **B-P0-5**
- Context7 (2026-10-14): `/fastify/fastify-cookie` — `httpOnly`, `secure:'auto'`, `signed`, khuyến nghị `__Host-`; `npm view` — fastify **5.12.7**, openid-client **6.8.8**, openapi-typescript **7.13.0**
- External: OAuth 2.0 for Browser-Based Applications (mẫu BFF token-handler) · Keycloak securing-apps (PKCE, end-session)
- Related ADRs: **0067** (ngôn ngữ theo tầng), **0059** (Cowork/WebView, keychain), **0069** (deployment mới), 0052/0056 (Keycloak), 0066 (thu hồi thiết bị/session)
