# mcp-external-gateway — T-1 done (EA-facts: vendor fact check)

> Owner KhoiPD@fpt.com · 2026-10-25 · worktree `tmp/wt-ext-gw` · docs only, no code, **not committed**.
> Spec: `docs/specs/mcp-external-gateway.html` (approved by B on 2026-10-25).

## Files changed
- New: `docs/integrations/external-vendors/{README,meta-pages,meta-instagram,meta-whatsapp,tiktok-shop,tiktok-ads,zalo-oa}.md`.
  Every fact cites its official URL.
- Spec §Design:
  - the vendor table (intro + 6 rows);
  - the "Yêu cầu chuẩn bị cho Ban công nghệ" checklist (8 vendor rows);
  - one Autonomous Decisions line;
  - the §Tasks T-1 row set to ✅.

## How facts were read (no vendor API called, no credentials used)
| Vendor | Method | Confidence |
|---|---|---|
| Meta (3) | WebFetch on developers.facebook.com; spot-checks re-fetched (versions page, WhatsApp MCP page) | verified |
| TikTok Shop | JS pages rendered in the browser pane on partner.tiktokshop.com (rate-limits, sign, token, scopes, dev shops, webhooks, 5 API refs, common errors, methods-and-endpoints) | verified |
| Zalo OA | Context7 index `/websites/developers_zalo_me` (official site; source URLs kept) + zalo.solutions / oa.zalo.me fetched directly | verified, except 3 OA endpoint paths |
| TikTok Ads | `business-api.tiktok.com` timed out, and the browser pane refused it. Endpoint paths come from the official SDK `github.com/tiktok/tiktok-business-api-sdk` (Context7). Limits, sandbox, token lifetime and MCP come from search summaries. | **partly unverified** |

## Exact profile data for EA-adapter (T-5)

| server_key | egress hosts ci/uat | egress hosts prod | auth placement | token / refresh | AgentOS limiter default | vendor rate-limit signals → `rate_limited` | auth errors → `auth` |
|---|---|---|---|---|---|---|---|
| meta-pages | `graph.facebook.com` | same | query `access_token` | Page token, no expiry, `refresh: none`, ttl null | 5 rps / burst 20 | 4, 17, 32, 613, 80001, 80006; retry = `X-Business-Use-Case-Usage.estimated_time_to_regain_access` (min) | 190 (**unverified**, standard Graph OAuthException) |
| meta-instagram | `graph.facebook.com` | same | query `access_token` | as meta-pages (IG Login variant: 60 d, `reusable`, ttl 5184000) | 5 / 20 | 80002 + Graph codes above | as above |
| meta-whatsapp | `graph.facebook.com` | same | header `Authorization: Bearer` (form **unverified**) | system user token, `refresh: none`, rotate via vault, ttl = chosen expiry | 20 / 40 + per-recipient ≥ 6 s | 130429, 131056, 80008 | 190 (**unverified**) |
| tiktok-shop | `open-api.tiktokglobalshop.com`, `auth.tiktok-shops.com` | same | header `x-tts-access-token` + HMAC-SHA256 sign (query `app_key`, `sign`, `timestamp`, `shop_cipher`) | 7 d access, refresh via `/api/v2/token/refresh`, `rotating` (store pair), ttl 604800 | per shop: write 1 / 3, read 5 | HTTP 429, 36009002; honour `Retry-After` | 105002 (expired), 36009004 (invalid); 105005 → `not_permitted`; 36009007 → `timeout` |
| tiktok-ads | `sandbox-ads.tiktok.com`* (+ `business-api.tiktok.com`) | `business-api.tiktok.com` | header `Access-Token` | conflicting sources; read `expires_in`/`refresh_token` from the response | 5 / 10 (uat sandbox 1 rps*) | 40100* | **unverified** |
| zalo-oa | ci = mock; uat: `openapi.zalo.me`, `oauth.zaloapp.com`, `business.openapi.zalo.me` | same 3 | header `access_token` | 25 h access (ttl 90000), refresh single-use 3 months, `rotating` | 1 / 5 | -32, -144, -147, -1441 | -124; -120/-135/-136/-138 → `not_permitted` |

\* = search-sourced.

**Code exchange per vendor** (the hidden `oauth_exchange_code`):

| Vendor | Token endpoint | Notes |
|---|---|---|
| Meta | `GET graph.facebook.com/v26.0/oauth/access_token` | then `fb_exchange_token`, then `/me/accounts` |
| TikTok Shop | `GET auth.tiktok-shops.com/api/v2/token/get` | `grant_type=authorized_code` (exact spelling); auth code valid 30 min |
| TikTok Ads | `POST business-api.tiktok.com/open_api/v1.3/oauth2/access_token/` | — |
| Zalo | `POST oauth.zaloapp.com/v4/oa/access_token` | header `secret_key`; form `code, app_id, grant_type=authorization_code, code_verifier`; PKCE S256 |

**Tool → HTTP mappings and scopes:** see the "Catalog tools" table in each vendor file. Minimum scope sets:

| Vendor | Scopes |
|---|---|
| Meta Page (8) | `pages_show_list`, `pages_read_engagement`, `pages_read_user_content`, `pages_read_user_engagement`, `pages_manage_engagement`, `pages_manage_posts`, `pages_messaging`, `business_management` |
| Instagram (FB Login) | `instagram_basic`, `instagram_manage_comments`, `instagram_content_publish`, `instagram_manage_messages`, `pages_read_engagement` |
| WhatsApp | `business_management`, `whatsapp_business_management`, `whatsapp_business_messaging` |
| TikTok Shop | `seller.authorization.info`, `seller.order.info`, `seller.product.basic`, `seller.product.write`, `seller.customer_service` |
| TikTok Ads | advertiser groups 1 Ad Account Management, 2 Ads Management, 4 Reporting |
| Zalo | permission groups "gửi tin" + "quản lý người dùng" (no per-endpoint scope names exist) |

## Integration requests (outside T-1 files)
1. **T-5 / T-4 (profile shape).** The closed auth set cannot express the four header placements (`Authorization: Bearer`,
   `access_token`, `x-tts-access-token`, `Access-Token`). Add a data field `token_placement {in, name, prefix}`.
   This is data, not code per vendor.
2. **T-5 (multi-step tools).** IG `publish_media` is two calls (container, then publish). TikTok Shop calls need
   `shop_cipher` from `GET /authorization/202309/shops`. The tools shape needs `steps[]` or a hidden pre-call / an
   `account_ref` attribute.
3. **T-5 / T-11 (idempotency).** No phase-1 vendor offers an idempotency key. On an unknown outcome (timeout after send),
   the adapter must **not** auto-retry a write; it returns `upstream`. Zalo `tracking_id` = the idempotency key
   (correlation only).
4. **T-8 (WhatsApp onboarding).** WhatsApp has no OAuth for a direct developer. Ban công nghệ enters the system user token
   through the vault path `mcp-ext`, as a Portal "nhập token hệ thống" variant. Recorded in Autonomous Decisions.
5. **Spec cells outside the T-1 scope (orchestrator / T-14).** The §Design "Môi trường" row still says "test users /
   test Page" and "TikTok Ads sandbox advertiser unverified". Meta currently blocks creating new test users, so ci/uat
   need an unpublished real Page, and TikTok Shop sandbox = Development Shop (VN supported). §References line on
   "TikTok hosted MCP: third-party only" is now superseded by `docs/integrations/external-vendors/tiktok-ads.md`.
6. **Phase 2 (T-15).** Three webhook signers are needed:
   - Meta: HMAC-SHA256 of the body.
   - TikTok Shop: HMAC-SHA256 of `app_key + body`.
   - Zalo: plain SHA-256 of `appId + data + timeStamp + OAsecretKey`.
7. **Follow-up for a person with portal access.** Open these TikTok Ads portal pages, then replace the search-sourced
   cells:
   - rate-limits
   - sandbox-accounts
   - obtain-a-long-term-access-token
   - create-a-developer-app (authorize host)
   - tiktok-ads-mcp-server

## Gates
- `grep -o unverified docs/specs/mcp-external-gateway.html | wc -l` = 17. In the vendor table + checklist, 6 remain and
  each carries a reason (Shop refresh rotation not documented ×1; TikTok Ads portal unreachable ×5). The rest are in
  rows outside T-1 (T-2 rows, the environment row, References, CI note) or in the T-1 row text itself.
- `scripts/secret-scan.sh docs/integrations/external-vendors/*.md docs/specs/mcp-external-gateway.html` → `BLOCK=0 WARN=0 INFO=0 CLEAN`.
- HTML parse of the spec: no unbalanced tags (only void `<meta>` noise).
- No v2 names in the new docs (`grep -i agentops` is empty).
- Tests: none (docs-only task).

## Verified versions / products
| Item | Version |
|---|---|
| Meta Graph API | v26.0 (2026-07-29) |
| TikTok Shop API | 202309 for every phase-1 tool |
| TikTok Business API | v1.3 |
| Zalo OA OpenAPI | v3.0 (+ v2.0 legacy), OAuth v4 |
| WhatsApp Business Tools MCP | beta |
