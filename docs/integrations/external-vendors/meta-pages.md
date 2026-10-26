# meta-pages — Facebook Page (Graph API + Messenger)

> T-1 of `docs/specs/mcp-external-gateway.html`. Checked 2026-10-25 on official Meta pages only.
> **unverified** = not read on an official page; do not build on it without re-checking.
> Shared Graph facts (versions, rate-limit headers, webhooks, test users) are in
> [README.md](README.md#meta-shared-graph-facts) and apply here.

## Profile data (what EA-adapter / T-5 uses)

| Field | Value | Source |
|---|---|---|
| `kind` | `vendor_rest` | Meta publishes no MCP for Pages — https://developers.facebook.com/documentation/mcp |
| API host (egress, every env) | `graph.facebook.com` | https://developers.facebook.com/docs/facebook-login/guides/advanced/manual-flow |
| Browser-only host (not egress) | `www.facebook.com` (login dialog) | same |
| `api_version` | `v26.0` (released 2026-07-29, no expiry set yet); a version lives ≥ 2 years | https://developers.facebook.com/docs/graph-api/changelog/versions · https://developers.facebook.com/docs/graph-api/guides/versioning |
| `auth.scheme` | `oauth2_query_token` (`access_token` param, as in every doc example). Bearer header: **unverified** | manual-flow URL above |
| authorize URL | `https://www.facebook.com/v26.0/dialog/oauth?client_id=…&redirect_uri=…&state=…`; Facebook Login for Business uses `config_id` instead of `scope` | manual-flow URL · https://developers.facebook.com/docs/facebook-login/facebook-login-for-business |
| token URL | `GET https://graph.facebook.com/v26.0/oauth/access_token?client_id&redirect_uri&client_secret&code` | manual-flow URL |
| token chain | code → short-lived user token ("hours") → `grant_type=fb_exchange_token` → long-lived user token (~60 days, server side only) → `GET /me/accounts` → **Page token with no expiry** | https://developers.facebook.com/docs/facebook-login/guides/access-tokens/get-long-lived |
| `refresh` | `none` (the Page token does not expire; an expired user token cannot be exchanged, so the person logs in again) | same |
| `token_ttl_hint_s` | `null` (no expiry) | same |
| alternative token | business-integration system-user token (Tech Provider, auth-code grant): never expires by default, or 60 days with `set_token_expires_in_60_days=true` | https://developers.facebook.com/docs/facebook-login/facebook-login-for-business |
| `account_kinds` | `["page"]` | — |
| idempotency | **No vendor idempotency key** found (Send API and Graph reference checked) ⇒ the adapter's own key table only | https://developers.facebook.com/docs/messenger-platform/send-messages |

### Catalog tools (proposed for T-5) → permissions

| Tool | HTTP | Permissions + Page task | `audience` | Source |
|---|---|---|---|---|
| `list_posts` | `GET /{api_version}/{page_id}/feed` (max 100/call) | `pages_read_engagement`, `pages_read_user_content`; task CREATE_CONTENT/MANAGE/MODERATE | none | https://developers.facebook.com/docs/graph-api/reference/page/feed |
| `list_comments` | `GET /{api_version}/{object_id}/comments` | `pages_read_engagement`, `pages_read_user_engagement` (+ `pages_manage_engagement`); tasks MODERATE + CREATE_CONTENT | none | https://developers.facebook.com/docs/pages-api/comments-mentions |
| `reply_comment` | `POST /{api_version}/{comment_id}/comments` `{message}` | `pages_manage_engagement`, `pages_read_engagement`, `pages_read_user_engagement` | public | same |
| `hide_comment` | `POST /{api_version}/{comment_id}` `{is_hidden:true}` | **unverified** (the reference names no permission, only "Page comments") | public | https://developers.facebook.com/docs/graph-api/reference/comment |
| `publish_post` | `POST /{api_version}/{page_id}/feed` `{message}` | `pages_manage_posts`, `pages_read_engagement`, `pages_show_list`; task CREATE_CONTENT | public | https://developers.facebook.com/docs/graph-api/reference/page/feed |
| `send_message` | `POST /{api_version}/{page_id}/messages` | `pages_messaging` (depends on `business_management`); tasks MESSAGING + MODERATE | direct | https://developers.facebook.com/docs/messenger-platform/overview |

**Minimum scope set:** `pages_show_list`, `pages_read_engagement`, `pages_read_user_content`, `pages_read_user_engagement`,
`pages_manage_engagement`, `pages_manage_posts`, `pages_messaging`, `business_management`.

**Messaging window:** standard 24-hour window; the `HUMAN_AGENT` tag allows 7 days. From 2026-04-27 the tags
`CONFIRMED_EVENT_UPDATE`, `ACCOUNT_UPDATE` and `POST_PURCHASE_UPDATE` return error 100 —
https://developers.facebook.com/docs/messenger-platform/send-messages. So `send_message` outside the window is
`requires_consent` and is out of phase 1.

## App review / prerequisites

- Every Page permission needs App Review for a live app. Advanced Access is needed when people without an app role
  use it — https://developers.facebook.com/docs/pages-api/overview
- Messenger: no App Review if you only message **your own** Page. Business Verification is needed when people without
  an app role use it — https://developers.facebook.com/docs/messenger-platform/overview
- Accounts: FRT business portfolio; Pages attached to it; the person who connects has the Page tasks listed above.

## Rate limits

- Pages Business Use Case limit: 4800 × engaged users per 24 h. App limit: 200 × users per hour. Headers
  `X-App-Usage` and `X-Business-Use-Case-Usage` (with `estimated_time_to_regain_access`) —
  https://developers.facebook.com/docs/graph-api/overview/rate-limiting
- Rate-limit error codes ⇒ `rate_limited`: 4, 17, 32, 613, **80001** (Pages), **80006** (Messenger). Same URL.
- No `Retry-After` header is documented. The adapter reads `estimated_time_to_regain_access` (minutes) from
  `X-Business-Use-Case-Usage` as `retry_after_s`.
- Messenger Send API formula: **unverified**.
- AgentOS client-side default (our number, not Meta's): 5 rps, burst 20.

## Sandbox / test (ci, uat)

- The app stays in Development mode. People with a role on the app can be granted any permission without App Review —
  https://developers.facebook.com/docs/development/build-and-test/test-users
- **New test users cannot be created now** ("temporarily removing", max 10 per app), and only test users can create
  test Pages — https://developers.facebook.com/docs/development/build-and-test/test-users ·
  https://developers.facebook.com/docs/development/build-and-test/test-pages
- ⇒ ci/uat use an **unpublished real Page** owned by Ban công nghệ (not an FRT channel), connected by a person who has
  a role on the test app. kind uses the mock.

## Webhook (phase 2)

GET verification with `hub.mode=subscribe`, `hub.verify_token` and `hub.challenge`. Each POST carries
`X-Hub-Signature-256: sha256=<hex>`, a SHA-256 signature of the raw payload made with the App Secret —
https://developers.facebook.com/docs/graph-api/webhooks/getting-started

## Official MCP

None for Pages. Meta's MCP servers are Ads, Social Technologies and WhatsApp Business Tools —
https://developers.facebook.com/documentation/mcp

## Yêu cầu chuẩn bị cho Ban công nghệ

| Env | Cần chuẩn bị |
|---|---|
| ci / uat | Một Meta app **test** riêng (Development mode, loại Business, có product Facebook Login for Business + Messenger), gắn business test. Người kết nối có vai trò trên app (không cần App Review). Một Page **chưa public** do Ban công nghệ sở hữu (không tạo được test Page mới). Redirect `https://<domain-public>/api/integrations/vendor-oauth/meta-pages/callback`. Egress: `graph.facebook.com`. |
| prod | App production: App Review + Advanced Access cho 8 scope tối thiểu ở trên; Business Verification của FRT; `config_id` Facebook Login for Business. Page FPT Shop / Long Châu do Ban công nghệ kết nối. Egress: `graph.facebook.com`. |
