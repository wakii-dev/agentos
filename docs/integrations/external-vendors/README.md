# docs/integrations/external-vendors

These are the vendor fact sheets for the external MCP gateway (spec `docs/specs/mcp-external-gateway.html`, task
T-1). There is one file per phase-1 `vendor_profiles` entry. Every fact carries the official URL it was read from.
**unverified** marks a fact that was not read on an official page. **search-sourced** marks a fact that came from a
search-engine summary of an official page that could not be opened; it is also unverified. Checked 2026-10-25.

| server_key | File | kind | Auth (closed set) | Egress hosts (ci/uat → prod) | Token life / refresh | Official MCP |
|---|---|---|---|---|---|---|
| `meta-pages` | [meta-pages.md](meta-pages.md) | vendor_rest | `oauth2_query_token` | `graph.facebook.com` (all envs) | Page token: no expiry, `refresh: none` | none |
| `meta-instagram` | [meta-instagram.md](meta-instagram.md) | vendor_rest | `oauth2_query_token` | `graph.facebook.com` (FB Login path) | Page token: no expiry (IG Login variant: 60 d, reusable refresh) | none |
| `meta-whatsapp` | [meta-whatsapp.md](meta-whatsapp.md) | vendor_rest | `oauth2_bearer` | `graph.facebook.com` | System user token, expiry set at issue, no refresh (rotate) | yes, interactive only (beta) |
| `tiktok-shop` | [tiktok-shop.md](tiktok-shop.md) | vendor_rest | `hmac_sha256_signed` + header `x-tts-access-token` | `open-api.tiktokglobalshop.com`, `auth.tiktok-shops.com` (all envs) | 7 d access + refresh, `rotating` (store pair) | none found |
| `tiktok-ads` | [tiktok-ads.md](tiktok-ads.md) | vendor_rest | header `Access-Token` | `sandbox-ads.tiktok.com`* → `business-api.tiktok.com` | conflicting (24 h + 1 y vs non-expiring); read from response | yes, browser OAuth 30 d* |
| `zalo-oa` | [zalo-oa.md](zalo-oa.md) | vendor_rest | header `access_token` | mock (ci); `openapi.zalo.me`, `oauth.zaloapp.com`, `business.openapi.zalo.me` (uat/prod) | 25 h access; refresh single-use 3 months, `rotating` | none found |

\* = search-sourced.

## Cross-vendor findings that change the design (hand-off to T-5 / T-8 / T-11)

1. **The token header name differs per vendor.** Vendors send the token as `Authorization: Bearer`, `access_token`
   (query or header), `x-tts-access-token` or `Access-Token`. The closed auth set needs a data field
   `token_placement: {in: header|query, name, prefix}` instead of fixed schemes. This stays data, not code per vendor.
2. **No vendor offers an idempotency key** on any phase-1 write tool. The adapter's key table is the only guard.
   - A write that times out with an unknown outcome must **not** be retried automatically. It ends `upstream`, and the
     human re-runs it.
   - Zalo ZNS `tracking_id` carries the key for correlation only.
3. **Rate limits are partly not numeric:**
   - Meta: per-business-use-case formulas, retry time in `X-Business-Use-Case-Usage`.
   - TikTok Shop: dynamic quota per app × shop.
   - Zalo: depends on the OA package.

   So the profile's `requests_per_s`/`burst` are AgentOS defaults, and the adapter must also map the vendor signals:

   | Vendor | Rate-limit signals |
   |---|---|
   | Meta | 4 / 17 / 32 / 613 / 80001 / 80002 / 80006 / 80008 / 130429 / 131056 |
   | TikTok Shop | 429 / 36009002 |
   | TikTok Ads | 40100 |
   | Zalo | -32 / -144 / -147 |
4. **Multi-step tools.**
   - IG `publish_media` is two calls (container, then publish).
   - TikTok Shop needs `shop_cipher` from a lookup call.

   The profile `tools` shape needs `steps[]` or a hidden pre-call.
5. **Refresh kinds observed:**
   - `none`: Meta Page token, WhatsApp system user token.
   - `reusable`: IG Login.
   - `rotating`: TikTok Shop (assumed), Zalo (documented single-use).
   - TikTok Ads: unresolved.
6. **WhatsApp has no Portal OAuth for a direct developer.** Ban công nghệ issues a system user token in Business
   Settings, and it enters through the vault (`mcp-ext`). This is an exception to "Kết nối = OAuth".
7. **Test pages and test users.**
   - Meta currently blocks creating new test users, so no new test Pages can be made; ci/uat need an unpublished real Page.
   - Zalo has no sandbox; ci uses the mock.
   - TikTok Shop Development Shops support VN, but customer service needs a Full Function (KYC) shop.
8. **Webhook signers (phase 2):** three different shapes.
   - Meta: HMAC-SHA256 of the body with the app secret.
   - TikTok Shop: HMAC-SHA256 of `app_key + body` with the app secret.
   - Zalo: plain SHA-256 of `appId + data + timeStamp + OAsecretKey`.
9. **Vendor MCPs are not usable unattended.** Meta (WhatsApp, verified) and TikTok Ads (search-sourced) MCPs both need
   an interactive person login. Every phase-1 profile stays `vendor_rest`.

<a id="meta-shared-graph-facts"></a>
## Meta — shared Graph facts

- **Versions:** latest `v26.0` (2026-07-29, no expiry set); v25.0 expires 2028-07-29; each version lives ≥ 2 years —
  https://developers.facebook.com/docs/graph-api/changelog/versions · https://developers.facebook.com/docs/graph-api/guides/versioning
- **Rate-limit headers:** `X-App-Usage` and `X-Business-Use-Case-Usage` (`estimated_time_to_regain_access`, minutes).
  App limit 200 × users per hour — https://developers.facebook.com/docs/graph-api/overview/rate-limiting
- **Test users and Pages:**
  - New test users are "temporarily" not creatable (max 10 per app).
  - Only test users can create test Pages.
  - In Development mode, app-role people can be granted any permission.
  - Sources: https://developers.facebook.com/docs/development/build-and-test/test-users · https://developers.facebook.com/docs/development/build-and-test/test-pages
- **Webhooks:** `hub.challenge` verification and `X-Hub-Signature-256` —
  https://developers.facebook.com/docs/graph-api/webhooks/getting-started
- **Meta MCP servers:** Ads, Social Technologies and WhatsApp Business Tools only — https://developers.facebook.com/documentation/mcp

## How these were read

- Meta: WebFetch on developers.facebook.com.
- TikTok Shop: JS pages rendered in a browser pane on partner.tiktokshop.com.
- Zalo: Context7 index of developers.zalo.me, plus zalo.solutions and oa.zalo.me fetched directly.
- TikTok Ads:
  - business-api.tiktok.com was unreachable, so the official SDK (github.com/tiktok/tiktok-business-api-sdk via Context7) was used.
  - The rest comes from search summaries.
- No vendor API host was called, and no credentials were used.

## Follow-up

Open the TikTok Ads portal pages from a network that reaches `business-api.tiktok.com`:
- rate-limits
- sandbox-accounts
- obtain-a-long-term-access-token
- create-a-developer-app
- tiktok-ads-mcp-server

Then replace the search-sourced cells.
