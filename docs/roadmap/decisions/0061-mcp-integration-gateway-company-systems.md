# ADR-0061 — Cổng tích hợp MCP ra hệ thống công ty: **nhánh OSS** — tự host **agentgateway (Rust)** hoặc **IBM ContextForge (Python)** sau Kong OSS (spike 1 tuần chọn dứt điểm); Kong OSS **không** kiểm được token Keycloak; SSO công ty **broker vào Keycloak**; LEARN Higress; policy per-tool giữ ở Governance

**Status:** **Accepted — agentgateway** (B, 2026-10-21; xem "Cập nhật quyết định — vòng 4"); vòng 5 (B, 2026-10-24): Inside đi qua aegis. Trước đó: Proposed (2026-10-14)
**Date:** 2026-10-14 (vòng 3)
**Decider:** KhoiPD (B — Builder, CTO)
**Author (M):** agent (Claude Code) · nghiên cứu bởi sub-agent (verified GitHub/PyPI/docs 2026-10-14)
**Approver (A):** **KhoiPD (CTO)** — ⬜ chờ ký **Responsible AI Checklist** (`docs/governance/responsible-ai-checklist.md`) trước merge; miễn RAI phải ghi trong một ADR riêng (rules §11).
**BMAD Delegation Level:** **L3** (biên tích hợp dùng chung toàn công ty; hành động ghi vào SSC/HRM)
**Affected pillars / streams:** Pillar 05 (API gateway, Kong) · Pillar 04 (MCP Client Hub `services/runtime/tools/`) · Pillar 06 (policy per-tool, audit)
**Related plan(s):** spec R-17, T-16 · kiến trúc §9–§10 (D5 Kong → Inside/SSC/HRM/BI) · ADR-0053 (5 bước), ADR-0056 (Kong là biên tích hợp), ADR-0060 (SDK MCP), **ADR-0067** (ngôn ngữ theo tầng), ADR-0052 (identity brokering)
**Reuse strategy:** **ADOPT có điều kiện** (Kong Ent ≥ 3.13) · **FORK/EXTRACT** IBM ContextForge (Apache-2.0, FastAPI) hoặc **ADOPT-candidate** agentgateway (Apache-2.0, LF) · **LEARN** Higress (mẫu template REST→MCP + allow-list giao), Agent Router (policy CEL/JWT per tool), LiteLLM (registry per-key) · **AVOID** Microsoft mcp-gateway (Entra-bound), Azure APIM (control plane cloud), Docker MCP Gateway, Traefik Hub/Zuplo/Tyk (trả phí/không self-host).

---

## Context

§9/§10 cần Nhân viên số gọi **hệ thống đã có của công ty** (Inside: số ngày phép; SSC: tạo ticket; HRM: danh bạ quản lý; BI) dưới dạng **tool MCP có policy per-tool** và danh tính Keycloak của người ủy quyền, đi qua biên tích hợp chung là **Kong** (ADR-0056). Câu hỏi của B: "MCP về hệ thống hiện tại của công ty thì dựng Higress chẳng hạn?" — cần so sánh nghiêm túc thay vì dựng gateway thứ hai theo cảm tính.

Đã kiểm 2026-10-14 (chi tiết trong báo cáo nghiên cứu, tóm tắt):

| Ứng viên | License | Phiên bản | REST→MCP | OIDC/JWT per-tool | Ghi chú |
|---|---|---|---|---|---|
| **Kong OSS** | Apache-2.0 | 3.9.4 (2026-10-12) — nhánh OSS đứng ở 3.9.x 18 tháng | Không | Không | Plugin MCP cần ≥ 3.12 Enterprise |
| **Kong Enterprise/Konnect `ai-mcp-proxy`** | thương mại | 3.16.0.1; ACL per-tool từ 3.13 | Có (từ OpenAPI) | Có (AuthN plugin + ACL consumer/group per tool) | Không: WebSocket/gRPC upstream, structured output, guardrail trên MCP |
| **Higress** (CNCF Sandbox, Alibaba) | Apache-2.0 | v2.2.5 (2026-10-04), hỗ trợ MCP 2026-07-28 | Có (YAML `requestTemplate`/`responseTemplate` + CLI `openapi-to-mcp`) | JWT ở gateway; per-tool = `allowTools` ∩ header `x-envoy-allow-mcp-tools` (plugin tự viết) | Gateway Envoy/Istio thứ hai cạnh Kong; tài liệu Trung-first |
| **IBM ContextForge** | Apache-2.0 | v1.0.11 (2026-09-28) | Có (REST + gRPC adapter) | JWT/SSO có **Keycloak profile**, RBAC/teams, "virtual server" gom tool per endpoint | Python/FastAPI (cùng stack); 1 maintainer chính (bus-factor); surface lớn |
| **agentgateway** (LF, Rust) | Apache-2.0 | v1.6.0 (2026-10-02) | "OpenAPI integration" (độ sâu chưa kiểm) | JWT/OAuth + RBAC CEL | Binary đơn, nhẹ; cần spike |
| **Agent Router** (ex-Envoy AI Gateway, AAIF) | Apache-2.0 | v1.2.0 (2026-10-07) | Không | Có (CEL/JWT claim per backend + tool) | Cần Envoy Gateway + Gateway API — nặng |
| **Apache APISIX** | Apache-2.0 | 3.19.0 (2026-09-28) | `openapi-to-mcp` mới 2 tuần; `mcp-bridge` deprecated | Không OSS (API7 trả phí) | Mạnh ở plugin LLM, yếu MCP |
| **LiteLLM** | MIT + thư mục enterprise | v1.105.1 (2026-10-14) | Có | per-key/team; OIDC có thể enterprise | Gateway LLM thứ hai — trái §4.1 |

## Decision

1. **Hỏi đội Platform** (OQ-18, chặn): Kong công ty là **Enterprise ≥ 3.13** hay OSS 3.9.x?
2. **Nếu Kong Enterprise ≥ 3.13:** ADOPT `ai-mcp-proxy` (`conversion-only` cho từng REST API công ty + `listener` gom thành một endpoint; ACL per-tool theo consumer/group; OIDC plugin) — **không dựng gateway mới**. Giới hạn: không WebSocket/gRPC upstream, không guardrail trên MCP ⇒ guardrail vẫn ở AgentOS.
3. **Nếu Kong OSS:** self-host **IBM ContextForge** (Apache-2.0, FastAPI, Keycloak SSO, REST→MCP, virtual server) đặt **sau Kong** (Kong chỉ route + JWT); chạy spike 1 tuần song song với **agentgateway** (nhẹ hơn, CEL RBAC) và chọn theo: độ sâu OpenAPI→MCP, Keycloak OIDC, chi phí vận hành. Nếu ContextForge quá nặng ⇒ **EXTRACT** REST-adapter + virtual-server concept vào MCP Client Hub của ta.
4. **Không dựng Higress** làm gateway thứ hai; **LEARN** mẫu template REST→MCP (request/response template + security per tool) và phép giao allow-list để áp vào Tool registry / policy của AgentOS.
5. **Policy per-tool là của AgentOS** (Governance, policy-as-data): gateway chỉ thi hành ACL thô (ai được thấy/gọi tool); quyết định ghi/duyệt/L0–L5/idempotency luôn ở AgentOS theo ADR-0053 — không trông cậy gateway cho HITL.
6. Mọi lời gọi MCP ra ngoài đi qua **một cổng** `tools/http_gateway.py` (SSRF guard, vault, timeout/retry/metric); danh tính = token Keycloak của người ủy quyền hoặc client_credentials per-agent (ADR-0062 §4).
7. MCP server của chính AgentOS (lộ quy trình/kỹ năng) theo ADR-0060; đăng ký vào gateway thắng cuộc như một upstream MCP.

## Cập nhật quyết định (B, 2026-10-14 — vòng 2 + vòng 3)

**Vòng 2 — OQ-18 trả lời:** Kong công ty **hầu hết là OSS** ⇒ chọn **nhánh OSS** (Decision §3). Kong Enterprise `ai-mcp-proxy` chỉ còn là phương án nếu công ty nâng cấp; Decision §2 trở thành nhánh ngủ.

**Vòng 3 — bốn điều chỉnh:**

1. **Hai ứng viên ngang hàng, spike quyết dứt điểm:** **agentgateway (Rust, Apache-2.0, LF)** và **IBM ContextForge (Python/FastAPI, Apache-2.0)**. Lập luận "ContextForge cùng stack Python nên team bảo trì được" của vòng 1 **không còn là lợi thế quyết định**: ADR-0067 đã công nhận **Rust** là một trong 3 ngôn ngữ của nền tảng (Edge Gateway viết Rust), nên vận hành một binary Rust không còn là ngoại lệ. Tiêu chí chọn (spike 1 tuần, song song): (a) độ sâu OpenAPI→MCP thật trên 1 API công ty, (b) OIDC/JWT Keycloak + RBAC per-tool, (c) chi phí vận hành (chart, HA, admin surface), (d) bề mặt bảo mật của admin UI. ContextForge **bus-factor 1** là rủi ro đã ghi; agentgateway nhẹ hơn nhưng độ sâu OpenAPI chưa kiểm.
2. **Kong OSS KHÔNG kiểm được token Keycloak** (board review §8 dòng 26, verified qua Kong docs): plugin OSS `jwt` **không hỗ trợ JWKS và không kiểm `aud`**; plugin OIDC là **Enterprise**. ⇒ Kong OSS chỉ làm **route/TLS/rate-limit**; việc **xác thực thật** nằm ở (i) gateway MCP tự host (nếu bản đó có JWT/JWKS đạt yêu cầu) và (ii) **AgentOS `TokenVerifier`** (ADR-0060 §2) cho biên MCP của chính AgentOS. Không được viết "Kong OSS kiểm token Keycloak" ở bất kỳ tài liệu nào.
3. **SSO công ty broker vào Keycloak** (B, vòng 3): Inside/SSC dùng **SSO riêng của công ty (khác Keycloak)**; AgentOS **broker IdP đó vào Keycloak** (identity brokering, ADR-0052) để hệ thống công ty nhận token của **user thật**; với SSC, user phải login qua SSO đó. **Hầu hết hệ thống công ty sẽ expose MCP thật** ⇒ ưu tiên gọi MCP trực tiếp; **phải có spike chứng minh trước**; không được ⇒ **adapter REST→MCP**; còn nghi ngờ ⇒ **human task** (không đoán). Chưa có metadata SSO ⇒ **Golden 2 chạy mock MCP**, spike sau. **`token_strategy: user` (passthrough token user tới Inside/SSC) hiện là GIẢ ĐỊNH — `unverified`**, và là **tiêu chí của spike đầu tiên** (board review §8 dòng 27).
4. **Ràng buộc đối số cho xác nhận (B-P0-4)** áp cho kỹ năng `mcp.call` ra ngoài: bản xác nhận mang `plan_hash = sha256(tool, canonical_json(args))`, kiểm lại lúc gọi (hash khớp, dùng 1 lần, TTL ≤ 15 phút, cùng tenant) — gateway **không** chịu trách nhiệm này; HITL luôn ở AgentOS (Decision §5).

**OQ còn mở sau vòng 3:** metadata SSO công ty (OIDC/SAML, client, tài khoản test) + danh sách endpoint MCP/REST của Inside/SSC.

## Cập nhật quyết định — vòng 4 (B, 2026-10-21)

- **Chọn agentgateway** (Rust, Apache-2.0, Linux Foundation) làm MCP gateway duy nhất giữa AgentOS và hệ thống công ty. Bỏ nhánh ContextForge. Không làm "hub mỏng" tạm thời: B yêu cầu làm đúng ngay từ đầu.
- **Phạm vi:** khoảng 40–50 hệ thống FRT. Gateway là điểm vào duy nhất, lo xác thực JWT theo realm `ain-dev` (SSO công ty), RBAC theo tool, giới hạn tần suất và audit/OTel. AgentOS chỉ gọi một endpoint (`tools/list`, `tools/call`). Thực hiện ở spec `docs/specs/mcp-enablement.html` R-2, R-3, R-10, R-11.
- **Còn phải kiểm trước khi code (G3):**
  - Phiên bản agentgateway ổn định mới nhất.
  - Mức hỗ trợ thật của OpenAPI→MCP (bảng ở trên ghi "độ sâu chưa kiểm").
  - Cách gateway chuyển tiếp token người dùng (BYOT) tới hệ thống đích.
  Nếu OpenAPI→MCP không đủ, các hệ thống loại (1) chuyển sang loại (2), tức viết MCP server trong monorepo `agentos-mcps`.
- PPX tập đoàn không có API, nên dùng bản ghi qua Cowork extension, không đi qua gateway.

## Cập nhật quyết định — vòng 5 (B, 2026-10-24)

- **Inside đi qua aegis**, ngoại lệ có phạm vi của vòng 4: `lc-inside-service` (nghỉ phép) gọi qua **aegis** (AI gateway chung của FRT: Higress + Nacos + Kong AI) tại `https://ci-aegis.frt.local/mcp/lc-inside-service`. Mọi hệ thống công ty khác **vẫn đi agentgateway**. Transport chọn **theo từng server** (`mcp_servers.transport = 'aegis'`; `NULL` giữ hành vi hiện tại).
- **Lý do:** aegis đã tự broker token lc-sso của nhân viên tới Inside (`auth: lc-sso-user`; token-exchange-svc đọc token từ broker `frt-identity-lc` của Keycloak `ain-dev`). Probe 2026-10-24 bằng token ain-dev của một nhân viên (`azp=agentops-web`): `tools/list` 200 (3 tool), `getLeaveTypes` 200 với dữ liệu của chính người đó. Đóng khoảng trống BYOT của `mcp-enablement` R-6 cho Inside; giả định `token_strategy: user` (vòng 3 §3) **đã verify** cho Inside.
- **Chia quản trị:** AgentOS giữ HITL / L3 / `plan_hash` (ADR-0053, Decision §5). aegis sở hữu quyền theo use case, token exchange, kill-switch, quota và định nghĩa tool (repo `kong-routes`, API owner + security review).
- Higress không phát annotation/outputSchema ⇒ AgentOS tự gắn nhãn trong catalog seed của mình (ghi = L3, fail-closed).
- `agentos-mcps/servers/inside-leave` **bỏ** cho Inside; gỡ bằng MR riêng ở repo đó (sổ nợ).
- aegis CI dùng cert tự ký ⇒ bắt buộc cấu hình CA bundle, không tắt verify (spec R-10, OQ-5).
- Thực hiện: `docs/specs/mcp-aegis-inside.html`.

## Consequences

### Positive
- Tái dùng biên tích hợp công ty đã có (ADR-0056); không thêm Envoy/Istio; policy nghiệp vụ ở một nơi (Governance).
- ContextForge cùng stack Python ⇒ team hiện tại bảo trì được; Apache-2.0.

### Negative
- Quyết định treo tới khi biết edition Kong; nếu OSS ⇒ thêm một dịch vụ (ContextForge/agentgateway) cần Helm chart, HA, bảo mật admin UI.
- ContextForge bus-factor 1; API churn qua các bản 1.0.x — pin phiên bản, theo dõi release.

### Neutral
- Higress vẫn là tham chiếu thiết kế tốt; có thể xét lại nếu công ty chuyển sang Envoy-based gateway.

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | Dựng Higress làm MCP gateway | Gateway thứ hai cạnh Kong, vận hành kép; per-tool ACL chỉ là quy ước header; không hơn ContextForge/agentgateway với stack của ta. |
| A2 | Microsoft mcp-gateway / Azure APIM | Entra-bound; control plane Azure; không release; không phù hợp self-host Keycloak. |
| A3 | LiteLLM làm MCP gateway | Trùng vai LLM gateway (§4.1 cấm gateway LLM thứ hai); identity OIDC khả năng enterprise. |
| A4 | Tự viết adapter REST→MCP cho từng hệ thống trong AgentOS | Lặp việc ContextForge/Kong đã làm; mỗi hệ thống một client riêng trái §13 (connector theo adapter chung). |
| A5 | Traefik Hub / Zuplo / Tyk AI Studio | Trả phí hoặc không self-host. |

## Implementation Tasks

### Infra (Pillar 05)
- Nhánh OSS (đã chọn): Helm chart cho **agentgateway** hoặc **ContextForge** trong `infra/helm/` (deployment mới `agentos-*`, ADR-0069), route Kong OSS `/mcp/*` (chỉ route/TLS/rate-limit — **không** kiểm token), secret qua ExternalSecrets; admin UI của gateway **không** expose ra ingress công cộng.
- Keycloak: cấu hình **identity brokering** IdP công ty (ADR-0052) + client/scope cho MCP; nhánh Kong Enterprise `ai-mcp-proxy` + ACL per-tool chỉ bật nếu công ty nâng cấp.

### Backend
- `services/runtime/tools/mcp_client_hub.py` (mới) — client MCP qua `services/runtime/tools/http_gateway.py` (hiện có); đăng ký tool ngoài vào `ToolRegistry` với `risk_level`/`delegation_level`; policy per-tool là **dữ liệu** (khuôn `guard_policy`).
- Kỹ năng `mcp.call` theo 5 bước ADR-0053 + **`plan_hash`** (B-P0-4); `token_strategy: user` đánh dấu `unverified` tới khi spike xong.

### Tests
- Contract test với MCP mock Inside/SSC (hợp đồng tool JSON schema) → golden 2 (§10); test từ chối tool ngoài allow-list; test danh tính token (issuer = Keycloak, kể cả user đến từ IdP broker); test `plan_hash` lệch ⇒ 0 lời gọi ra ngoài.

## References

- Báo cáo nghiên cứu lane A (2026-10-14): Kong `ai-mcp-proxy` docs, Kong version-support-policy, Kong OSS plugin `jwt` (không JWKS/`aud`), Higress docs `mcp-server`/`mcp-proxy`, IBM ContextForge releases, agentgateway releases, Agent Router docs, APISIX changelog 3.19, LiteLLM MCP docs.
- SoT quyết định: `docs/_handoff/v3-digital-workforce-decisions-2026-10-14.md` §3, §8 · Board review `docs/architecture/v3-digital-workforce-board-review.html` §8 dòng 26, 27
- ADR-0052, 0053, 0056, 0060, 0062, **0067**, **0069** · kiến trúc §9, §10, D3.
