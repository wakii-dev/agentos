# tiktok-ads — TikTok API for Business (Marketing API)

> T-1 of `docs/specs/mcp-external-gateway.html`. Checked 2026-10-25.
>
> **What could not be read.** `business-api.tiktok.com` and `ads.tiktok.com` timed out on every fetch, and the browser
> pane refused that host.
>
> **What was read instead.** Endpoint paths come from TikTok's **official SDK** (`github.com/tiktok/tiktok-business-api-sdk`,
> through Context7 `/tiktok/tiktok-business-api-sdk`).
>
> **Search-sourced facts.** Facts marked **search-sourced** come from search-engine summaries of official portal URLs.
> They count as **unverified** until someone opens those pages in a browser that can reach the portal (T-1 follow-up in
> the handoff).

## Profile data

| Field | Value | Source |
|---|---|---|
| `kind` | `vendor_rest` | see "Official MCP" |
| API host prod (egress) | `business-api.tiktok.com` (`/open_api/v1.3/…`) | SDK `java_sdk/src/main/java/io/swagger/client/api/AuthenticationApi.java` (paths `/open_api/v1.3/…`) |
| API host sandbox (egress ci/uat) | `sandbox-ads.tiktok.com/open_api` — **search-sourced** | https://business-api.tiktok.com/portal/docs/sandbox-accounts/v1.3 |
| `api_version` | `v1.3` | SDK |
| `auth.scheme` | `oauth2_bearer`-style, but the header is **`Access-Token: <token>`** (no `Bearer`) | SDK `python_sdk/business_api_client/api/authentication_api.py` (`header_params['Access-Token']`) |
| authorize | The advertiser authorization URL is generated per app in the developer portal (My Apps → Basic Information). The redirect returns `auth_code` + `state`; up to 10 redirect URLs. **search-sourced**. Authorize host: **unverified**. | https://business-api.tiktok.com/portal/docs/create-a-developer-app/v1.3 |
| token URL | `POST /open_api/v1.3/oauth2/access_token/` (app_id, secret, auth_code) | SDK `AuthenticationApi.md` |
| token lifetime | **Conflicting sources.** The SDK docstring says access 24 h + refresh 1 year ("creator access token"). Portal search summaries say the advertiser **long-term token does not expire** and is invalidated only when the advertiser revokes (`/oauth2/revoke_token/`). The `auth_code` is valid 1 h, single use (search-sourced). ⇒ The adapter reads `expires_in`/`refresh_token` from the response: if present, `refresh: reusable`; if absent, `refresh: none`. `token_ttl_hint_s: null`. | SDK · https://business-api.tiktok.com/portal/docs/obtain-a-long-term-access-token/v1.3 (search-sourced) |
| `account_kinds` | `["advertiser"]` (from `GET /open_api/v1.3/oauth2/advertiser/get/` with app_id + secret + token) | SDK `AuthenticationApi` |
| idempotency | No idempotency key found. Responses carry `request_id` (log only) — **search-sourced** | https://business-api.tiktok.com/portal/docs/get-authorized-ad-accounts/v1.3 |

### Catalog tools

Scopes are granted by the advertiser at authorization in four top-level groups: 1 Ad Account Management, 2 Ads
Management, 3 Audience Management, 4 Reporting — **search-sourced**,
https://business-api.tiktok.com/portal/docs/permission-scope/v1.3. The tool → group mapping below is inferred.

| Tool | HTTP | Scope group | `audience` | Source |
|---|---|---|---|---|
| `list_advertisers` | `GET /open_api/v1.3/oauth2/advertiser/get/` | 1 | none | SDK |
| `list_campaigns` | `GET /open_api/v1.3/campaign/get/` | 2 | none | SDK `CampaignCreationApi.md` |
| `get_report` | `GET /open_api/v1.3/report/integrated/get/` (sync; ≤ 10,000 ads, ≤ 100 ids per filter) | 4 | none | SDK `java_sdk/README.md` |
| `update_campaign_status` | `POST /open_api/v1.3/campaign/status/update/` | 2 | none (spend-affecting write ⇒ L3) | SDK |
| `update_campaign_budget` | `POST /open_api/v1.3/campaign/update/` (name, budget, budget type) | 2 | none (L3) | SDK `java_sdk/README.md` |

Policy note (search-sourced): from 2027-01-01, several create endpoints stop supporting non-Search Legacy Manual
campaigns. Phase-1 tools create nothing, so this does not apply.

## App review / prerequisites

- A TikTok for Business developer account and an approved developer app.
- The advertiser (FRT ad account / Business Center) authorizes the app.
- Review time and criteria: **unverified**.

## Rate limits (search-sourced — https://business-api.tiktok.com/portal/docs/rate-limits/v1.3)

- Basic tier (default): 10 QPS / 600 QPM / 864,000 QPD per app. The top tier is 50 QPS.
- Rate-limit error **40100** ⇒ `rate_limited`. After a QPM breach wait 5 min; after a QPD breach wait until the next day (UTC+0).
- AgentOS profile: 5 rps, burst 10 (half of Basic).

## Sandbox (search-sourced — https://business-api.tiktok.com/portal/docs/sandbox-accounts/v1.3)

- Sandbox ad accounts are created per app.
- Limits: 1 QPS, 30 QPM, 1000 QPD per endpoint.
- Reports return mock data; async reports are not supported.
- ⇒ **ci: mock.** **uat: sandbox ad account** (profile `rate_limit.requests_per_s: 1` for uat).

## Webhook (phase 2, search-sourced)

- **Signature:** `X-Open-Signature` HMAC-SHA256 with the App Secret, over an escaped-unicode form of the payload.
- **Scope of the source:** seen only in the lead-webhook guide (ads.tiktok.com gateway doc), so **unverified** for other event types.

## Official MCP — exists, not usable unattended (search-sourced)

- **Pages:** "TikTok for Business MCP Server" — https://business-api.tiktok.com/portal/docs/tiktok-ads-mcp-server/v1.3 and https://business-api.tiktok.com/portal/docs/how-to-connect-to-tiktok-for-business-mcp-server/v1.3
- **URLs:**
  - `https://business-api.tiktok.com/open_mcp/tt-ads-mcp-flat` (about 400 tools)
  - `…/open_mcp/tt-ads-mcp-layer` (about 40 core tools)
- **Auth:** a person signs in with a browser OAuth for their TikTok for Business account; **authorization lasts 30 days**, then they re-authorize. 6 QPS per tool per user.
- **Unknowns:** no service token or developer-app path was found. The transport is **unverified**.
- **Verdict:** `vendor_rest`. Switch to `vendor_mcp` (data change only) only if TikTok documents a non-interactive token.

## Yêu cầu chuẩn bị cho Ban công nghệ

| Env | Cần chuẩn bị |
|---|---|
| ci / uat | Tài khoản developer TikTok for Business. Một developer app **test** riêng, xin nhóm quyền Ad Account Management, Ads Management, Reporting. Một sandbox ad account tạo trong app (giới hạn 1 QPS; báo cáo là dữ liệu giả). Redirect `…/vendor-oauth/tiktok-ads/callback`. Egress: `sandbox-ads.tiktok.com` (+ `business-api.tiktok.com` cho OAuth/advertiser — **cần xác nhận**). |
| prod | Developer app production đã duyệt. Advertiser / Business Center FRT ủy quyền. Egress: `business-api.tiktok.com`. Cần một người mở trang portal (rate limit, sandbox, long-term token, host authorize) xác nhận lại các ô search-sourced. |
