# ADR-0061 — Cổng tích hợp MCP ra hệ thống công ty: ADOPT Kong Enterprise `ai-mcp-proxy` nếu công ty có ≥ 3.13; nếu không, tự host IBM ContextForge (hoặc agentgateway) sau Kong; LEARN Higress; policy per-tool giữ ở Governance

**Status:** Proposed — chờ B duyệt; **chặn bởi OQ-18** (phiên bản/edition Kong của công ty)
**Date:** 2026-10-14
**Decider:** KhoiPD (B) · cần xác nhận từ đội Platform/DevOps về Kong
**Author (M):** agent (Claude Code) · nghiên cứu bởi sub-agent (verified GitHub/PyPI/docs 2026-10-14)
**Approver (A):** ⬜ chờ
**BMAD Delegation Level:** **L3** (biên tích hợp dùng chung toàn công ty; hành động ghi vào SSC/HRM)
**Affected pillars / streams:** Pillar 05 (API gateway, Kong) · Pillar 04 (MCP Client Hub `services/runtime/tools/`) · Pillar 06 (policy per-tool, audit)
**Related plan(s):** spec R-17, T-16 · kiến trúc §9–§10 (D5 Kong → Inside/SSC/HRM/BI) · ADR-0053 (5 bước), ADR-0056 (Kong là biên tích hợp), ADR-0060 (SDK MCP)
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

## Cập nhật quyết định (B, 2026-10-14)

- **OQ-18 trả lời: Kong công ty hầu hết là OSS ⇒ chọn nhánh OSS** (Decision §3): self-host **IBM ContextForge** (ưu tiên, Apache-2.0, FastAPI cùng stack) sau route Kong OSS (JWT plugin); spike 1 tuần song song với **agentgateway** để quyết dứt điểm theo độ sâu OpenAPI→MCP, Keycloak OIDC, chi phí vận hành. Kong Enterprise `ai-mcp-proxy` chỉ còn là phương án khi công ty nâng cấp.
- Status: **chặn OQ-18 đã gỡ**; chờ B duyệt cùng spec.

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
- Xác nhận edition/version Kong (OQ-18); nếu Ent ≥ 3.13: cấu hình `ai-mcp-proxy` cho Inside/SSC/HRM mock→thật + ACL per-tool theo consumer group Keycloak.
- Nếu OSS: Helm chart ContextForge (hoặc agentgateway) trong `infra/helm/`, route Kong `/mcp/*`, secret qua ExternalSecrets.

### Backend
- `services/runtime/tools/mcp_client_hub.py` (mới) — client MCP qua `http_gateway`; đăng ký tool ngoài vào `ToolRegistry` với `risk_level`/`delegation_level`; policy per-tool là dữ liệu (`guard_policy`-style).
- Kỹ năng `mcp.call` (archetype `action`) theo 5 bước ADR-0053 (spec T-16).

### Tests
- Contract test với MCP mock Inside/SSC (hợp đồng tool JSON schema) → golden 2 (§10); test từ chối tool ngoài allow-list; test danh tính token.

## References

- Báo cáo nghiên cứu lane A (2026-10-14): Kong `ai-mcp-proxy` docs, Kong version-support-policy, Higress docs `mcp-server`/`mcp-proxy`, IBM ContextForge releases, agentgateway releases, Agent Router docs, APISIX changelog 3.19, LiteLLM MCP docs.
- ADR-0053, 0056, 0060, 0062 · kiến trúc §9, §10, D3.
