# ADR-0060 — Biên MCP của AgentOS: ADOPT `mcp` (official Python SDK 2.x) + TokenVerifier Keycloak tự viết; FastMCP chỉ EXTRACT; long-running tool = handle server-minted

**Status:** Proposed — chờ B duyệt cùng `approve spec v3-digital-workforce`
**Date:** 2026-10-14 (vòng 3)
**Decider:** KhoiPD (B — Builder, CTO)
**Author (M):** agent (Claude Code) · nghiên cứu bởi sub-agent (verified PyPI 2026-10-14)
**Approver (A):** **KhoiPD (CTO)** — ⬜ chờ ký **Responsible AI Checklist** (`docs/governance/responsible-ai-checklist.md`) trước merge; miễn RAI phải ghi trong một ADR riêng (rules §11).
**BMAD Delegation Level:** **L3** (`tools/call` = hành động ghi thay người dùng; ADR-0053)
**Affected pillars / streams:** Pillar 04 (`services/api/routes_mcp.py`, `runtime/tools/registry.py`) · Pillar 06 (auth, audit)
**Related plan(s):** spec R-17, T-16 · kiến trúc §7 (B6), §9–§10 · ADR-0053 (5 bước), ADR-0061 (gateway tích hợp hệ thống công ty), **ADR-0069** (deployment mới, API không tiền tố version)
**Reuse strategy:** **ADOPT** `mcp>=2.3,<3` (MIT) cho lớp giao thức; **EXTRACT/LEARN** từ FastMCP 4.x (Apache-2.0) phần JWKS verifier + wiring RFC 9728; **không** lấy FastMCP làm runtime chính (một canonical path).

---

## Context

`services/api/routes_mcp.py` hiện tự cài JSON-RPC `tools/list` (spec 2025-11-25), chưa có `tools/call`. ADR-0053 yêu cầu action ghi đi qua `tools/call` trong ToolRegistry (risk_level, delegation_level) với 5 bước HITL. §9/§10 cần `mcp.call` ra hệ thống công ty và lộ quy trình/kỹ năng AgentOS cho Kiro/RAI.

Đã kiểm 2026-10-14: official SDK `mcp` **2.3.0** (2026-10-02, MIT) cài spec **2026-07-28** (stateless, không `Mcp-Session-Id`, MRTR thay elicitation, Tasks tách thành extension **SDK chưa cài**), có `MCPServer` + `streamable_http_app()`, `TokenVerifier` + `AuthSettings` + RFC 9728 metadata, OTel mặc định, **không có JWKS verifier sẵn**; kéo `httpx2`. FastMCP **4.1.0** (2026-10-08, Apache-2.0, Prefect) có `JWTVerifier` (JWKS), `KeycloakProvider` (cần Keycloak ≥ 26.6 + DCR), `OpenAPIProvider`, proxy/mount, `TasksExtension` — nhưng 3 major trong ~1 năm, đổi tên không alias.

## Decision

1. Biên MCP server của AgentOS MUST chuyển sang `mcp>=2.3,<3` (`MCPServer`, Streamable HTTP mount trong FastAPI tại **`/mcp`** — API theo resource, **không tiền tố version**, ADR-0069), target spec 2026-07-28 (SDK vẫn phục vụ client 2025). Code JSON-RPC tay trong `routes_mcp.py` bị thay thế.
2. Xác thực = **TokenVerifier tự viết** (~40 LOC, `pyjwt[crypto]` đã kéo theo SDK) kiểm JWT RS256 bằng JWKS Keycloak (khuôn `_decode_keycloak` trong `services/api/auth.py`), `AuthSettings.resource_server_url` = URL **ngoài** của `/mcp` qua ingress/Kong. Metadata RFC 9728 MUST publish ở **gốc origin** — `/.well-known/oauth-protected-resource/mcp` — **không** nằm sau prefix bị strip (`/api`): cần path ingress riêng ở gốc, và `resource` trong metadata = URL ngoài mà client gọi (board review §8 dòng 28). Mẫu lấy từ FastMCP `JWTVerifier` (EXTRACT ý tưởng, không dependency).
3. `tools/call` MUST đi qua `ToolRegistry` và 5 bước ADR-0053: descriptor `delegation_level ≥ L3` ⇒ không gọi khi chưa có bản xác nhận; **bản xác nhận MUST ràng buộc đối số** bằng `plan_hash = sha256(tool, canonical_json(args))` ghi lúc tạo xác nhận, kiểm lại lúc gọi (hash khớp + dùng 1 lần + TTL ≤ 15 phút + cùng tenant) — **B-P0-4**: hôm nay chỉ kiểm principal/chưa dùng/chưa hết hạn nên một preview "gửi cho sếp" đã duyệt có thể bị gọi lại với `recipients=[external]`; idempotency key có args chỉ dedup, **không** authorize. Audit payload đã redact; danh tính từ token, không từ text.
4. **Tool chạy lâu** (quy trình Temporal) MUST theo mẫu spec-blessed "server-minted handle": `tools/call` trả `run_id` ngay, client poll `GET /runs/{id}` hoặc subscribe SSE; **không** dùng Tasks extension cho tới khi SDK cài (theo dõi `io.modelcontextprotocol/tasks`).
5. **Không** ADOPT FastMCP làm runtime; MAY bật `fastmcp[OpenAPIProvider]` sau cờ feature nếu cần lộ nhanh route FastAPI sẵn có làm tool (ADR-0061 quyết ở tầng gateway).
6. Client MCP (AgentOS gọi hệ thống công ty) dùng `mcp` client qua `tools/http_gateway.py` (một cổng ra), auth client_credentials/token người ủy quyền; gateway tích hợp theo ADR-0061.

## Cập nhật quyết định (B, 2026-10-14 — vòng 3)

- **Path không tiền tố version**: `/mcp` (không `/v1/mcp`), well-known RFC 9728 ở **gốc origin** (Decision §1–§2) — theo ADR-0069 "API theo resource".
- **Ràng buộc đối số cho bản xác nhận** (`plan_hash`) là bắt buộc ở biên MCP (Decision §3, B-P0-4). Cùng luật áp cho kỹ năng `mcp.call` **ra ngoài** (ADR-0061).
- **Nhánh OSS cho gateway công ty**: Kong của công ty hầu hết là **OSS** ⇒ MCP server của AgentOS sẽ đăng ký như một **upstream MCP** của gateway OSS tự host (agentgateway Rust / IBM ContextForge Python — ADR-0061), không phải của Kong Enterprise `ai-mcp-proxy`. **Kong OSS plugin `jwt` không hỗ trợ JWKS/`aud`** và OIDC là Enterprise (board review §8 dòng 26) ⇒ **việc kiểm token Keycloak không được giao cho Kong OSS**; TokenVerifier của AgentOS (Decision §2) vẫn là nơi kiểm thật.
- **SSO công ty (Inside/SSC) được broker vào Keycloak** (identity brokering, ADR-0052) ⇒ `TokenVerifier` chỉ tin **một** issuer (Keycloak của AgentOS), không tin trực tiếp IdP công ty.
- Tool chạy lâu giữ mẫu "server-minted handle": `tools/call` trả `run_id`, client poll `GET /runs/{id}` (không tiền tố version) hoặc subscribe SSE.

## Consequences

### Positive
- Một SDK chuẩn (MIT), OTel sẵn, phục vụ cả client cũ/mới; `tools/call` + auth chuẩn RFC 9728 ⇒ Kiro/RAI/Claude kết nối không cần adapter riêng.
- Không khoá vào FastMCP (API churn cao).

### Negative
- Migration `routes_mcp.py` (2025 → 2026 semantics: stateless, MRTR); `httpx2` cạnh `httpx` hiện có — cần kiểm xung đột khi cài.
- Tự duy trì JWKS verifier (nhỏ) và handle/poll cho tool dài.

### Neutral
- Khi Tasks extension vào SDK, chuyển tool dài sang chuẩn là thay đổi cục bộ.

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | Giữ JSON-RPC tay, thêm `tools/call` tay | Lặp lại SDK; sai lệch spec 2026 (headers `Mcp-Method`, discover, MRTR). |
| A2 | ADOPT FastMCP 4.x làm server chính | 3 major/năm, đổi tên không alias, hai release train; `KeycloakProvider` cần KC ≥ 26.6 + DCR (DCR đang bị spec deprecate). |
| A3 | Dùng Tasks extension ngay | SDK official chưa cài; chỉ FastMCP có (Docket) → khoá vendor. |

## Implementation Tasks

### Backend
- `services/api/routes_mcp.py` — thay bằng `MCPServer` mount tại `/mcp`; `services/api/mcp_auth.py` (mới) — `KeycloakTokenVerifier`; path ingress riêng ở **gốc origin** cho `/.well-known/oauth-protected-resource/mcp`.
- `services/runtime/tools/registry.py` — adapter descriptor → `@tool`; thực thi qua 5 bước ADR-0053 + kiểm `plan_hash`; handle `run_id` cho tool dài.
- `services/requirements.txt` — `mcp>=2.3,<3` (kiểm `httpx2` vs `httpx>=0.27`).

### Tests
- `services/tests/test_mcp_tools_call.py` (mới): list/call qua Streamable HTTP với JWT Keycloak giả lập; L3 không có xác nhận ⇒ từ chối; **cùng confirmation + args đổi ⇒ từ chối, 0 lời gọi ra ngoài** (B-P0-4, đỏ-khi-gỡ); idempotency; metadata RFC 9728 lấy được ở gốc origin (không qua `/api`).

## References

- py.sdk.modelcontextprotocol.io (what's new, authorization, migration) · MCP changelog 2026-07-28 · FastMCP 4.1.0 auth/Keycloak docs · RFC 9728
- SoT quyết định: `docs/_handoff/v3-digital-workforce-decisions-2026-10-14.md` §2, §8 · Board review `docs/architecture/v3-digital-workforce-board-review.html` §8 dòng 25, 26, 28 · B-P0-4
- Related ADRs: 0053, **0061** (gateway OSS), **0069** (deployment mới / API không tiền tố version), 0052 (identity broker) · kiến trúc §7, §9, §10
