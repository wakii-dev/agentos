# meta-instagram — Instagram API (Professional account)

> T-1 of `docs/specs/mcp-external-gateway.html`. Checked 2026-10-25 on official Meta pages only.
> Shared Graph facts are in [README.md](README.md#meta-shared-graph-facts).

## Login path chosen

Meta offers three ways to connect — https://developers.facebook.com/docs/instagram-platform/overview

| Path | Host | Needs |
|---|---|---|
| Instagram Login | `graph.instagram.com` | IG Professional account |
| Facebook Login for Business | `graph.facebook.com` | IG Professional **linked to a Page**, admin-equivalent Page tasks |
| Unified Login (recommended by Meta for new integrations) | `graph.facebook.com` | business-integration system-user token; business portfolio, no Page |

**Profile default: Facebook Login for Business** on `graph.facebook.com`. It uses the same host and app as
`meta-pages` and gives a Page token that does not expire. If Ban công nghệ prefers Instagram Login, that is a data change:
host `graph.instagram.com`, scheme `refresh: reusable`, and the `instagram_business_*` scopes below.

## Profile data

| Field | Value (FB Login) | Instagram Login variant | Source |
|---|---|---|---|
| `kind` | `vendor_rest` (no Meta MCP for Instagram) | same | https://developers.facebook.com/documentation/mcp |
| egress host | `graph.facebook.com` | `graph.instagram.com`, `api.instagram.com` | overview URL |
| browser-only host | `www.facebook.com` | `www.instagram.com` | — |
| `auth.scheme` | `oauth2_query_token` | same | — |
| authorize / token | as `meta-pages` | `https://www.instagram.com/oauth/authorize` · `POST https://api.instagram.com/oauth/access_token` | https://developers.facebook.com/docs/instagram-platform/instagram-api-with-instagram-login/business-login |
| token life / refresh | Page token, no expiry, `refresh: none` | long-lived 60 days (`GET graph.instagram.com/access_token?grant_type=ig_exchange_token`). Refresh with `GET /refresh_access_token?grant_type=ig_refresh_token` once the token is ≥ 24 h old and not expired; each refresh gives another 60 days ⇒ `refresh: reusable`, `token_ttl_hint_s: 5184000` | business-login URL |
| `account_kinds` | `["ig_professional"]` | same | — |
| idempotency | **none from the vendor**. Publishing is two calls (container, then `media_publish`); containers expire after 24 h | same | https://developers.facebook.com/docs/instagram-platform/content-publishing |

### Catalog tools → permissions

| Tool | HTTP | FB Login permissions | IG Login permissions | `audience` | Source |
|---|---|---|---|---|---|
| `list_media` | `GET /{ig_user_id}/media` | **unverified** (assume `instagram_basic`) | **unverified** (assume `instagram_business_basic`) | none | — |
| `list_comments` | `GET /{media_id}/comments` | `instagram_basic`, `instagram_manage_comments`, `pages_read_engagement` | `instagram_business_basic`, `instagram_business_manage_comments` | none | https://developers.facebook.com/docs/instagram-platform/comment-moderation |
| `reply_comment` | `POST /{comment_id}/replies` `{message}` | same as above | same | public | same |
| `hide_comment` | `POST /{comment_id}` (hide flag; exact param name **unverified**) | same | same | public | same |
| `publish_media` | `POST /{ig_user_id}/media` → `POST /{ig_user_id}/media_publish` (media at a public URL) | `instagram_basic`, `instagram_content_publish`, `pages_read_engagement` | `instagram_business_basic`, `instagram_business_content_publish` | public | https://developers.facebook.com/docs/instagram-platform/content-publishing |
| `send_message` | `POST /{ig_user_id}/messages` (documented for IG Login on `graph.instagram.com`; the FB Login path is **unverified**) | `instagram_manage_messages` (+ `pages_messaging` **unverified**) | `instagram_business_basic`, `instagram_business_manage_messages` | direct | https://developers.facebook.com/docs/instagram-platform/instagram-api-with-instagram-login/messaging-api |

- **Messaging:** the user must message first. The window is 24 h; the `HUMAN_AGENT` tag allows 7 days (messaging-api URL).
- **`publish_media` is two HTTP calls.** The profile shape has one `method`/`path` per tool, so T-5 needs a multi-step
  mapping (integration request in the handoff).

## App review / prerequisites

- **Standard Access** covers only accounts you own or manage. **Advanced Access** needs App Review plus Business
  Verification — https://developers.facebook.com/docs/instagram-platform/overview
- **Accounts:** an IG Professional (Business/Creator) account linked to the FRT Page.

## Rate limits

- **Business Use Case limit:** 4800 × impressions per 24 h, per app-user pair. Error **80002** ⇒ `rate_limited` —
  https://developers.facebook.com/docs/graph-api/overview/rate-limiting
- **Messaging:**
  - Send API: 100 calls/s for text.
  - Conversations API: 2 calls/s.
  - Private replies: 750 per hour.
  - Source: https://developers.facebook.com/docs/instagram-platform/overview
- **Publishing:**
  - The official page says "100 API-published posts" per 24 h in one place and 50 in the carousel section — **conflicting**.
  - Read the live limit from `GET /{ig_user_id}/content_publishing_limit` — https://developers.facebook.com/docs/instagram-platform/content-publishing
- **AgentOS default** (our number, not Meta's): 5 rps, burst 20.

## Sandbox / test

- **No IG sandbox.** Use Development mode with app-role people on Standard Access.
- **ci/uat use a non-public IG Professional test account** linked to the test Page from `meta-pages`. New test users and test Pages cannot be created (see README).

## Webhook (phase 2)

`X-Hub-Signature-256`, same as `meta-pages` — https://developers.facebook.com/docs/graph-api/webhooks/getting-started

## Official MCP

None for Instagram — https://developers.facebook.com/documentation/mcp

## Yêu cầu chuẩn bị cho Ban công nghệ

| Env | Cần chuẩn bị |
|---|---|
| ci / uat | Dùng chung Meta app test của `meta-pages` (thêm product Instagram). Một tài khoản IG Professional test, không public, liên kết với Page test. Scope: `instagram_basic`, `instagram_manage_comments`, `instagram_content_publish`, `instagram_manage_messages`, `pages_read_engagement`, `pages_show_list`. Redirect `…/vendor-oauth/meta-instagram/callback`. Egress: `graph.facebook.com`. |
| prod | Bước App Review + Advanced Access cho các scope trên + Business Verification. IG FPT Shop / Long Châu liên kết với Page thật. Egress: `graph.facebook.com` (thêm `graph.instagram.com`, `api.instagram.com` nếu chọn Instagram Login). |
