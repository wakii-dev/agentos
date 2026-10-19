# ADR-0070 — Tầng Serving cho app & hệ thống ngoài: **một bề mặt** A8 (FastAPI sau Kong OSS) + SDK chat nhúng A9 + giao kết quả D8 (outbox PG → activity Temporal → webhook ký Standard Webhooks / đẩy vào API đích); sync ≤ 10 s bằng Update-with-Start, còn lại 202 + `Location`; app = client-credentials, end-user = RFC 8693 token exchange; core chỉ nhận từ Kong

**Status:** Proposed — chờ B duyệt cùng `approve spec v3-digital-workforce`
**Date:** 2026-10-15
**Decider:** KhoiPD (B — Builder, CTO)
**Author (M — Maker):** agent (Claude Code)
**Approver (A):** **KhoiPD (CTO)** — ⬜ chờ ký **Responsible AI Checklist** (`docs/governance/responsible-ai-checklist.md`) trước merge; miễn RAI phải ghi trong một ADR riêng (rules §11). Chat KB cho end-user bên ngoài ⇒ tham chiếu **DPIA** (KB chat · app khách hàng).
**BMAD Delegation Level:** **L3** (bề mặt API công khai cho app khách hàng + hệ thống nội bộ; sai = lộ dữ liệu tenant, chạy quy trình trùng/lậu, đẩy kết quả sai sang hệ thống khác)
**Affected pillars / streams:** Pillar 04 (core API `services/api/routes_serving_*.py`, bảng E10, outbox/dispatcher Temporal) · Pillar 05 (Kong route `/agentos/*`, NetworkPolicy, Keycloak client + token exchange, metric/alert) · Pillar 06 (scope/quota/subscription = policy là data, audit per client, DPIA) · Pillar 03 (SDK chat nhúng A9 cho app mRSA / Vaccine / FPTShop)
**Related plan(s):** spec `docs/specs/v3-digital-workforce.html` **R-39…R-44, T-47…T-52, OQ-43…OQ-46, D-6b** · kiến trúc `docs/architecture/v3-digital-workforce-architecture.html` **§14 / D13** · SDD `docs/design/v3-digital-workforce-sdd.html` **chương 12** · brief `scratchpad/serving/BRIEF.md` + nghiên cứu `11-bigtech.md`, `12-oss.md` (2026-10-15) · ADR-0056 (Keycloak, defence in depth), ADR-0060/0061 (MCP), ADR-0062 (A2A), ADR-0068 (BFF — khuôn "không logic nghiệp vụ"), ADR-0069 (path theo resource, không tiền tố version)
**Reuse strategy:** **ADOPT** Standard Webhooks spec + lib `standardwebhooks` (MIT; PyPI 1.1.0 / npm 1.1.1) · **ADOPT** Temporal Update-with-Start (`temporalio` ≥ 1.34, server ≥ 1.28) · **ADOPT** Keycloak standard token exchange (RFC 8693, ≥ 26.2) · **ADOPT** plugin bundled Kong OSS 3.9 (`key-auth`, `rate-limiting`, `correlation-id`, `request-transformer`) · **ADOPT** RFC 9457 + ngữ nghĩa IETF `RateLimit` draft-11 + ngữ nghĩa `Idempotency-Key` (draft-07 đã expired — lấy ngữ nghĩa, không lấy trạng thái RFC) · **EXTRACT** Vercel AI SDK UI message stream làm envelope SSE (frame `chat_card` đi như data part) + **ADOPT** `@assistant-ui/react` (MIT) cho widget web; React Native qua client AI SDK; Flutter = thin client tự viết · **EXTRACT** lịch retry + auto-disable endpoint của Svix; Svix server / Hookdeck Outpost = **LEARN**, ứng viên run-beside khi đối tác > ~10 · **AVOID** Convoy (Elastic 2.0), Inngest (SSPL), Unkey (AGPL), `langgraph-api` (Elastic 2.0), NLUX (MPL, stale), kong-oidc (archived) · **để sau:** CloudEvents (bus nội bộ), AsyncAPI docs, Temporal Nexus (self-hosted còn experimental), mTLS.

---

## Context

B nêu 3 nhu cầu (brief §1): **(a)** chatbot KB policy nhúng trong app công ty — mRSA (app nhà thuốc Long Châu), app Vaccine, app FPTShop — đa tenant, streaming, danh tính end-user đến từ app; **(b)** một hệ thống FRT có sẵn gọi API để chạy một quy trình / Digital Worker và nhận kết quả (sync khi ngắn, async khi dài); **(c)** một ca làm xong tự đẩy kết quả vào API của hệ thống khác.

**Đã có hôm nay (đã verify trên code v2 fork sang):** `POST /runs`, `GET /runs/{id}`, SSE `/runs/{id}/events`; `POST /kb/chat` SSE + `quota_guard`; `middleware/rate_limiter.py`; service principal qua Keycloak client-credentials; guard `check_input`/`check_output` + verifier giữ chữ (rules §4.5–4.6); `tools/http_gateway.py` có SSRF guard; `session_vault.py`.

**Còn thiếu:** (1) **không có bề mặt dành cho bên ngoài** — route hiện tại giả định phiên người dùng web/BFF, không có khái niệm *client app* với scope riêng, không phân biệt danh tính app ↔ danh tính end-user; (2) **không idempotency** trên `POST /runs` ⇒ retry ở Kong/mobile tạo ca làm trùng; (3) **không có sync-short** — mọi run đều async, hệ thống gọi phải tự poll; (4) **không có outbox/webhook** — kết quả chỉ nằm trong DB, không có cách đẩy ra ngoài có ký, có retry, có dead-letter, có đối soát; (5) **không có sổ client / subscription / quota per client** (policy là data); (6) chưa có gateway-only ingress — core chấp nhận mọi request có JWT hợp lệ bất kể đi qua Kong hay không; (7) SSE chat chưa resume được (`Last-Event-ID`) ⇒ mạng di động rớt là mất lượt.

Nghiên cứu 2026-10-15 (`11-bigtech.md`): OpenAI Responses (`background`, SSE có cursor, webhook Standard Webhooks retry 72 h), Anthropic Managed Agents (webhook mỏng + fetch-back, "webhook không phải log bền"), AWS AgentCore (gateway-only ingress, JWT authorizer), Google AIP-151 (LRO, "10 s rule"), Microsoft Foundry (state machine run có `requires_action`), Salesforce Agent API (`externalSessionKey`), LangGraph (`multitask_strategy`, `Last-Event-ID`), Temporal (Update-with-Start). `12-oss.md`: license + độ sống của từng lựa chọn (bảng Reuse strategy ở trên).

## Decision

### 1. Một bề mặt Serving (MUST) — A8 không mang logic nghiệp vụ mới
- **A8 Serving API** = FastAPI, `services/api/routes_serving_*.py`, **sau Kong OSS**. A8 **chỉ gọi** B1 guard/redactor, B2 Intent Gateway, B4 Temporal, C2 KB cascade — đúng như BFF (ADR-0068). **Một** bề mặt cho cả 3 nhu cầu; A3 FPT Chat webhook (để sau) và A4 A2A/MCP giữ cửa riêng (B5/B6).
- **A9 SDK chat nhúng** (TypeScript; web + binding React Native; Flutter thin client sau). **D8 giao kết quả**. **E10** bảng `api_clients`, `api_subscriptions`, `webhook_deliveries`, `idempotency_keys`.
- Path theo **resource, không tiền tố version** (ADR-0069 §3). Kong route prefix `/agentos/*` map **1:1** sang path core. Header ngày `AgentOS-Version: YYYY-MM-DD` (kiểu Stripe) **dành sẵn, không bắt buộc** trong v3 (OQ-45).

### 2. Resource (MUST)
- `POST /sessions` (`external_session_key` + `sub` end-user; `multitask_strategy` mặc định `reject` → 409) · `POST /sessions/{id}/messages` → SSE thẻ typed (`chat_card.schema.json`), `seq` + `Last-Event-ID` resume, server cắt ở **10 phút** rồi client nối lại.
- `POST /runs` `{workflow_id | worker_id, inputs, wait?, callback_url?}` · `GET /runs/{id}` (poll, `Retry-After`) · `GET /runs?since=` (đối soát) · `POST/GET/DELETE /subscriptions` (url, `events[]`, secret `whsec_` **hiện một lần**, rotate).
- Status enum **`queued | running | requires_action | completed | failed | cancelled | expired`**; `output` inline ≤ **256 KB**, lớn hơn ⇒ `output_url` (S3 presigned ≤ 15 phút); `error` = object RFC 9457.

### 3. Sync / async (MUST) — "10 s rule"
- `wait=true` ⇒ chặn tối đa **10 s** qua Temporal **Update-with-Start** (workflow id = `Idempotency-Key`) → **200 + run**; quá hạn hoặc `wait` vắng ⇒ **202 + `Location: /runs/{id}`**. Bất kỳ việc gì có thể quá 10 s là start-workflow, không giữ kết nối.

### 4. Idempotency (MUST)
- Header **`Idempotency-Key` bắt buộc** trên `POST /runs` (và `POST /sessions`); lưu **24 h** kèm fingerprint request; **cùng key khác body ⇒ 422**; **đang chạy ⇒ 409**; cùng key = cùng workflow id Temporal (idempotency "miễn phí" ở engine, không có bảng đếm thứ hai).

### 5. Giao kết quả (MUST) — D8
- **Outbox PG ghi cùng transaction với `set_run_status`**; dispatcher = **activity Temporal** có retry policy. Webhook **mỏng** `{type, id, timestamp, data:{run_id, tenant_id}}`; header `webhook-id` / `webhook-timestamp` / `webhook-signature` (v1, HMAC-SHA256 base64, secret `whsec_`) theo **Standard Webhooks**. Receiver: lệch giờ ≤ 5 phút, dedupe theo `webhook-id`, 2xx trong 30 s, **3xx = fail**. Retry backoff **24–72 h** (lịch Svix / Standard Webhooks) rồi **dead-letter + alert**; at-least-once, **không thứ tự**; "webhook không phải log bền" ⇒ đối soát bằng `GET /runs?since=`.
- **Sink push** = POST vào API hệ thống đích qua `tools/http_gateway.py` (SSRF guard, timeout, retry jitter, metric) với `Idempotency-Key = run_id`; **in-doubt → human task** (cùng luật MCP, ADR-0061).

### 6. Xác thực (MUST)
- **App** = Keycloak **client-credentials**, **một confidential client / tenant-app**, `aud=agentos-api`, scope `runs:write | chat | webhooks:manage`.
- **End-user** = **RFC 8693 token exchange** (Keycloak standard token exchange ≥ 26.2; subject = access token user của app, actor = app) → token ngắn hạn mang `sub`, `tenant_id`, `act.client_id`. **`tenant_id` chỉ từ token, không bao giờ từ body.** SDK trong app **không giữ client secret**; app backend mint token.
- **Gateway-only ingress:** core **từ chối** request thiếu header do Kong inject hoặc sai `aud`; NetworkPolicy chỉ cho A8 nhận từ Kong. mTLS hệ thống↔hệ thống = để sau.

### 7. Kong OSS 3.9 (MUST — dùng plugin bundled, không plugin cộng đồng)
- `key-auth`, `rate-limiting` (emit IETF `RateLimit`/`RateLimit-Policy` + `Retry-After`), `correlation-id`, `request-transformer` là bundled. OSS `jwt` **không có JWKS**, `openid-connect` là Enterprise ⇒ **xác minh JWT/JWKS ở FastAPI** (ADR-0056 defence in depth); plugin OIDC cộng đồng đã archived (AVOID). Nếu công ty chỉ có Kong Enterprise/khác → OQ-44.

### 8. Lỗi · rate-limit · version (MUST)
- Mọi lỗi A8 = `application/problem+json` (RFC 9457) có `type` URI. Kong giới hạn **per client + per `sub`**; core cap concurrency (session/user, run in-flight/tenant) **tái dùng** `middleware/rate_limiter.py` + `quota_guard`. Version: path resource không tiền tố; header ngày dành sẵn (§1, OQ-45).

### 9. Quan sát & SLO (MUST)
- `X-Request-Id` + W3C `traceparent` Kong → A8 → Temporal (search attribute). Metric **`agentos_serving_*`** (requests, 4xx/5xx per client, delivery p95, dead-letter count); audit per client. **SLO:** webhook delivery p95 ≤ **60 s**; A8 availability **99,9 %**. Cổng nhận = **Golden 3** (mRSA chat + hệ thống FRT gọi run + webhook) qua ingress kind.

### 10. Vị trí trong harness (rules §0)
- A8/A9 = **Channels** (ngoài harness) · xác thực client ngoài = **Security** · scope/quota/subscription = **Governance** (policy là **data**, bảng E10) · outbox/dispatcher = **Orchestration** · ledger giao kết quả + SLO = **AgentOps** · guard/verifier **không đổi** = **Validation**. Không có logic mới ở Context/Tool.

## Consequences

### Positive
- 3 nhu cầu của B đi qua **một** bề mặt, tái dùng toàn bộ harness (guard, redactor, verifier, Temporal, KB cascade) — không mở đường thứ hai; A8 mỏng như BFF.
- Idempotency + Update-with-Start biến "chạy quy trình" thành **một call HTTP an toàn khi retry**, không sinh ca làm trùng; sync ngắn không cần kênh phụ.
- Giao kết quả **at-least-once có ký, có dead-letter, có đối soát** — hệ thống đích dùng được thư viện Standard Webhooks sẵn có; không bao giờ mất im lặng.
- Danh tính app ↔ end-user tách bạch (token exchange, `act.client_id`) ⇒ audit đúng người, quota đúng app, tenant không thể giả từ body.
- Toàn bộ thư viện bundled đều MIT/Apache; Kong chỉ dùng plugin OSS bundled.

### Negative
- Thêm **4 bảng + 1 dispatcher Temporal + 1 route Kong + 1 SDK**: bề mặt test và vận hành tăng (ledger giao kết quả, dead-letter, rotate secret).
- Token exchange yêu cầu Keycloak **≥ 26.2** và cấu hình client/scope/mapper qua `provision-keycloak.sh` cho từng app; app backend phải có bước mint token.
- Kong OSS không xác minh JWKS ⇒ phải giữ **hai lớp** (Kong key-auth/rate-limit + FastAPI JWT) và NetworkPolicy đúng; sai một lớp là lỗ gateway-only ingress.
- Outbox PG tự quản: khi đối tác nhiều (> ~10) hoặc cần portal/replay, phải cân nhắc run-beside Svix/Outpost (OQ-46) — không nên tự viết lại các tính năng đó.

### Neutral
- A3 FPT Chat inbound và A4 A2A/MCP không đổi; Serving không thay thế chúng.
- CloudEvents/AsyncAPI/Nexus/mTLS để sau; thiết kế không khoá cửa (webhook body Standard Webhooks có thể bọc CloudEvents sau nếu bus nội bộ cần).

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | **Svix server run-beside** làm dispatcher ngay từ đầu (MIT, v2.8.0) | Đối tác ban đầu ≤ 5; outbox PG + activity Temporal đủ và nằm trong một engine đã có; Svix = ứng viên khi đối tác > ~10 hoặc cần portal/replay (OQ-46). Lịch retry + auto-disable của Svix được **EXTRACT**. |
| A2 | **Hookdeck Outpost** (Apache-2.0, fan-out webhook + Kafka/SQS…) | Trẻ hơn Svix (1 066★), chưa cần fan-out sang queue; **LEARN** giờ, ứng viên run-beside sau. |
| A3 | **Convoy** webhook gateway | **Elastic License 2.0** — không OSI, không bundle (chính sách MIT/Apache). |
| A4 | **API kiểu LangGraph Server** (`/threads/{id}/runs`, `/runs/stream`, `/runs/wait`, webhook không ký) | Hình dạng API được **EXTRACT** (run resource, `multitask_strategy`, `Last-Event-ID`); nhưng `langgraph-api` là Elastic-2.0 và webhook **không ký, không retry** — trái §5. |
| A5 | **WebSocket** cho chat nhúng | SSE đi qua Kong/CDN/mobile HTTP stack không cần sticky upgrade, tự reconnect với `Last-Event-ID`; WebSocket để sau cho voice/bidi. |
| A6 | **Endpoint riêng cho từng hệ thống / app** (`/mrsa/chat`, `/erp/run`…) | Per-case (rules §3.2); mỗi hệ thống mới = code mới; không có một hợp đồng để SDK/đối tác dùng chung. Khác biệt giữa app nằm ở **client + scope + policy data**, không ở route. |
| A7 | **Tiền tố version `/v1/`** trên path Serving | Trái ADR-0069 §3 (path theo resource, không tiền tố); header ngày kiểu Stripe giữ cửa cho breaking change sau (OQ-45). |
| A8 | **Kong Enterprise `openid-connect` / plugin OIDC cộng đồng** để xác minh JWT ở edge | Enterprise không có; `nokia/kong-oidc` và `revomatico/kong-oidc` đều **archived**. JWT/JWKS ở FastAPI (đã có, một validator, JWKS cache). Nếu Kong gap cắn: APISIX/Envoy Gateway = LEARN (OQ-44). |
| A9 | **Chỉ poll, không webhook** (kiểu Anthropic Batches) | Nhu cầu (c) là đẩy; poll dài hạn tốn và trễ; giữ poll làm **đường đối soát**, không làm đường chính. |

## Implementation Tasks

### Infra (Pillar 05) — T-47, T-52
- `provision-keycloak.sh` (khuôn hiện có): confidential client per tenant-app, scope `runs:write | chat | webhooks:manage`, mapper `tenant_id`, bật standard token exchange (≥ 26.2); idempotent.
- Kong route `/agentos/*` → A8 với `key-auth` · `rate-limiting` (IETF `RateLimit` + `Retry-After`) · `correlation-id` · `request-transformer` (inject header gateway); NetworkPolicy A8 ← Kong only; cấu hình ở overlay DevOps (OQ-44 ai sở hữu).
- Dashboard + alert: `agentos_serving_*`, dead-letter > 0, delivery p95 > 60 s.

### Backend (Pillar 04/06) — T-47…T-50
- Migration idempotent (`IF NOT EXISTS`, `TIMESTAMPTZ`, soft-delete, RLS, index `tenant_id` / `next_attempt_at`) cho `api_clients`, `api_subscriptions`, `webhook_deliveries`, `idempotency_keys` (E10) — qua `services/runtime/migrate.py`.
- `routes_serving_runs.py` (§2–§4; Update-with-Start; `output_url` presigned; RFC 9457; guard gateway-only) · `routes_serving_sessions.py` (SSE envelope AI SDK + `chat_card` data part; buffer Redis cho `Last-Event-ID`; cap 10 phút; đăng ký surface `serving_chat` vào `CONVERSATIONAL_SURFACES`) · `routes_serving_subscriptions.py` (secret hiện một lần, rotate).
- Outbox cùng transaction với `set_run_status`; activity dispatcher Temporal (ký `standardwebhooks`, retry 24–72 h, 3xx = fail, timeout 30 s, dead-letter + alert); sink push qua `http_gateway` với `Idempotency-Key = run_id`, in-doubt → human task.
- Quota/concurrency: tái dùng `middleware/rate_limiter.py` + `quota_guard`; đọc policy từ bảng E10 (đổi quota = đổi data).
- OpenAPI của A8 trong SoT hợp đồng (R-38, `make contracts-check`).

### SDK (Pillar 03) — T-51
- Package TypeScript `services/serving-sdk/` (**mới**): client stream AI SDK + renderer `chat_card`, resume `Last-Event-ID`, **không** client secret; widget web `@assistant-ui/react`; binding React Native (client AI SDK); mẫu app backend mint token exchange; hướng dẫn tích hợp cho mRSA / Vaccine / FPTShop.

### Tests — T-48…T-52
- `services/tests/test_serving_auth.py` (tenant từ body bị bỏ qua; gọi thẳng A8 bỏ qua Kong ⇒ 403; sai `aud` ⇒ 401) · `test_serving_runs.py` (cùng key ⇒ 1 workflow; khác body ⇒ 422; in-flight ⇒ 409; `wait` 3 s ⇒ 200, 30 s ⇒ 202; 7 status; ngưỡng 256 KB) · `test_serving_delivery.py` (ký/verify bằng `standardwebhooks`; 500×3→200; 3xx = fail; dead-letter sau 72 h clock giả; kill worker giữa `set_run_status` ⇒ 0 run thiếu outbox; sink 10.0.0.0/8 bị chặn) · `test_guard_surfaces.py` có entry `serving_chat` · E2E `npm run e2e:serving-chat` + `scripts/golden3-serving.sh` qua `https://agentos.test:8443/agentos/*`. Mọi test đỏ-khi-gỡ.

## References

- Brief + nghiên cứu: `scratchpad/serving/BRIEF.md`, `11-bigtech.md`, `12-oss.md` (2026-10-15)
- Standard Webhooks spec v1.0.0 — https://github.com/standard-webhooks/standard-webhooks/blob/main/spec/standard-webhooks.md ; adopters — https://www.standardwebhooks.com/ (repo push 2026-10-10; `standardwebhooks` PyPI 1.1.0 / npm 1.1.1, MIT)
- Svix retries — https://docs.svix.com/retries ; server `svix/svix-webhooks` v2.8.0 (MIT, 2026-10-14) · Hookdeck Outpost — https://github.com/hookdeck/outpost (Apache-2.0, 2026-10-14)
- Temporal Update-with-Start (server ≥ 1.28) — https://docs.temporal.io/sending-messages ; request-reply via Updates — https://docs.temporal.io/design-patterns/request-response-via-updates ; `temporalio` PyPI 1.34.0 (2026-10-15)
- Keycloak standard token exchange (≥ 26.2; hiện 26.8.1) — https://www.keycloak.org/securing-apps/token-exchange ; RFC 8693 — https://www.rfc-editor.org/rfc/rfc8693.html
- Kong OSS 3.9.4 bundled plugins — https://raw.githubusercontent.com/Kong/kong/master/kong/constants.lua ; `jwt` (no JWKS) — https://developer.konghq.com/plugins/jwt/ ; kong-oidc forks archived 2026-05-18 / 2024-04-12
- RFC 9457 Problem Details — https://www.rfc-editor.org/rfc/rfc9457.html · IETF `RateLimit` headers draft-11 (2026-05-23) — https://datatracker.ietf.org/doc/html/draft-ietf-httpapi-ratelimit-headers · `Idempotency-Key` draft-07 (2025-10-15, **expired**) — https://datatracker.ietf.org/doc/draft-ietf-httpapi-idempotency-key-header/
- Vercel AI SDK UI message stream protocol (`vercel/ai` 7.0.141, Apache-2.0) — https://ai-sdk.dev/docs/ai-sdk-ui/stream-protocol · `@assistant-ui/react` 0.15.28 (MIT, 2026-10-15) — https://github.com/assistant-ui/assistant-ui · `vercel/resumable-stream` (EXTRACT) — https://github.com/vercel/resumable-stream
- Mẫu big-tech: OpenAI background mode / webhooks — https://developers.openai.com/api/docs/guides/background , https://developers.openai.com/api/docs/guides/webhooks · Anthropic Managed Agents webhooks (thin + reconcile) — https://platform.claude.com/docs/en/managed-agents/webhooks · AWS AgentCore inbound auth / gateway-only — https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/runtime-oauth.html · Google AIP-151 LRO — https://google.aip.dev/151 · Microsoft Foundry migrate (2026-10-06) — https://learn.microsoft.com/en-us/azure/foundry/agents/how-to/migrate · Salesforce Agent API — https://trailhead.salesforce.com/content/learn/modules/agent-api-quick-look/build-custom-ai-agents-with-agent-api · LangGraph webhooks / background runs — https://docs.langchain.com/langsmith/use-webhooks , https://docs.langchain.com/langsmith/background-run
- License traps (AVOID): Convoy Elastic-2.0, Inngest SSPL-1.0, Unkey AGPL-3.0, `langgraph-api` Elastic-2.0, NLUX MPL-2.0 — raw `LICENSE` / PyPI-npm metadata, 2026-10-15
- Related ADRs: **0068** (BFF — khuôn "không nghiệp vụ"), **0069** (path theo resource, không tiền tố version), **0056** (Keycloak defence in depth), **0060/0061** (MCP), **0062** (A2A)
