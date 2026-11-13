# tiktok-shop — TikTok Shop Open API (Partner Center)

> T-1 of `docs/specs/mcp-external-gateway.html`. Checked 2026-10-25. Partner Center pages are JS-only, so
> they were rendered in a browser (`partner.tiktokshop.com/docv2/...`) and read there.
> **unverified** = not read on an official page.

## Profile data

| Field | Value | Source |
|---|---|---|
| `kind` | `vendor_rest` | — |
| API host (egress, every env) | `open-api.tiktokglobalshop.com` (one host for US and rest-of-world). Development Shops use the same hosts; no separate sandbox host is documented. | https://partner.tiktokshop.com/docv2/page/methods-and-endpoints ("Use https://open-api.tiktokglobalshop.com for business API calls") |
| Auth host (egress) | `auth.tiktok-shops.com` — `/api/v2/token/get`, `/api/v2/token/refresh`. Call it from a backend only. | https://partner.tiktokshop.com/docv2/page/generate-test-access-token |
| Browser-only hosts | `services.tiktokshop.com/open/authorize` (seller authorization, rest-of-world); `partner-sso.tiktok.com` (console sign-in) | tts-api-concepts-overview · generate-test-access-token |
| `api_version` | Set per endpoint (`202309` on every tool below). Read the newest version from each reference page; unsupported versions "can stop working at any time". | tts-api-concepts-overview |
| `auth.scheme` | `hmac_sha256_signed` + token header `x-tts-access-token` (for 202309 and later; the token is **not** part of the signature) | https://partner.tiktokshop.com/docv2/page/sign-your-api-request |
| signing | HMAC-SHA256 keyed with the app secret over `secret + path + sorted(query k+v, excluding sign, access_token) + body (unless multipart) + secret`, hex-encoded. Common query: `app_key`, `sign`, `timestamp` (UTC epoch s; must be ≤ 5 min old and ≤ 30 s in the future), `shop_cipher`. | sign-your-api-request · https://partner.tiktokshop.com/docv2/page/common-errors |
| code exchange | `GET https://auth.tiktok-shops.com/api/v2/token/get?app_key&app_secret&auth_code&grant_type=authorized_code`. The spelling `authorized_code` is exact; `authorization_code` fails. The auth code is valid 30 minutes. | generate-test-access-token |
| access token | Default validity **7 days** (`access_token_expire_in`, epoch). The response also carries `refresh_token_expire_in` and `granted_scopes`. | same |
| refresh | `GET …/api/v2/token/refresh?app_key&app_secret&refresh_token&grant_type=refresh_token`. Once the refresh token expires or the seller revokes, the seller re-authorizes. Whether the refresh token rotates: **unverified** ⇒ always store the returned pair (`refresh: rotating`, safe either way). `token_ttl_hint_s: 604800`. | same |
| `account_kinds` | `["shop"]`. `shop_cipher` comes from Get Authorized Shops `GET /authorization/202309/shops` (scope `seller.authorization.info` — search-sourced); hidden admin tool. | https://partner.tiktokshop.com/docv2/page/methods-and-endpoints |
| idempotency | No vendor idempotency key on the tools below (**unverified** for Create Product, which is out of scope). Partner Center tells clients to "make write operations idempotent" ⇒ adapter key table. | https://partner.tiktokshop.com/docv2/page/rate-limits |

### Catalog tools → scopes (each read on its reference page)

| Tool | HTTP | Scope | `audience` | Source |
|---|---|---|---|---|
| `list_orders` | `POST /order/202309/orders/search` (page_size 1–100, `page_token`) | Order Information `seller.order.info` (or `seller.fs.order&fufillment.management`) | none | https://partner.tiktokshop.com/docv2/page/get-order-list-202309 |
| `get_product` | `GET /product/202309/products/{product_id}` | Product Basic `seller.product.basic` | none | https://partner.tiktokshop.com/docv2/page/get-product-202309 |
| `update_inventory` | `POST /product/202309/products/{product_id}/inventory/update` | Product Modify `seller.product.write` | none (internal write, L3 by write rule) | https://partner.tiktokshop.com/docv2/page/update-inventory-202309 |
| `list_conversations` | `GET /customer_service/202309/conversations` | Customer Service `seller.customer_service` | none | https://partner.tiktokshop.com/docv2/page/get-conversations-202309 |
| `send_cs_message` | `POST /customer_service/202309/conversations/{conversation_id}/messages` — "cannot send messages after the conversation's messaging window expires" | `seller.customer_service` | direct | https://partner.tiktokshop.com/docv2/page/send-message-202309 |

## App review / prerequisites

- **Scope types:**
  - Public scopes are open to every app.
  - Custom scopes hold sensitive data and are requested under Partner Console → App & Service → Manage → Manage API.
  - Source: https://partner.tiktokshop.com/docv2/page/access-scope
- **The Customer Service scope is custom and gated:**
  - It requires the Customer Service business category.
  - It is granted with ≥ 1000 authorized sellers or the 1M calls/day threshold.
  - The exception is a self-developed seller ("TikTok Shop Seller" app category), which can get special approval ⇒ **FRT applies as a self-developed seller**.
  - Source: https://partner.tiktokshop.com/docv2/page/customer-service-api-overview
- **App review:** a custom app needs review at ≥ 25 seller authorizations or when Partner Center requests it — https://partner.tiktokshop.com/docv2/page/app-review-process (search-sourced, page not rendered ⇒ **unverified**)
- **Vietnam:** API access is a revocable licence for internal tools that manage your own seller activity — https://seller-vn.tiktok.com/university/essay?knowledge_id=2581017870255874 (search-sourced ⇒ **unverified**)

## Rate limits

- **No fixed QPS.** Capacity is allocated dynamically per App ID × authorized shop, plus endpoint and platform protection. Planning baselines per app × shop, with "Use idempotency keys … before enabling retries":

  | API type | Baseline |
  |---|---|
  | Heavy write | 0.2–1 rps |
  | Standard write | 1–3 rps |
  | Standard read | 3–10 rps |
  | Light/batch | 5–20 rps |

  Source: https://partner.tiktokshop.com/docv2/page/rate-limits
- **Rate limited** = HTTP **429** or business code **36009002**:
  - Honour `Retry-After` (seconds or an HTTP date).
  - Otherwise back off exponentially: base 1 s, cap 60 s, jitter 0–500 ms, max 5 retries.
  - **503 is not a rate limit.**
  - Source: same.
- **Error mapping** — https://partner.tiktokshop.com/docv2/page/common-errors

  | Code | Meaning | `McpCallError.reason` |
  |---|---|---|
  | 105002 | expired token | `auth` |
  | 105005 | missing scope | `not_permitted` |
  | 36009004 | invalid credentials / timestamp | `auth` / `upstream` by message keyword |
  | 36009007 | timeout | `timeout` |

- **AgentOS profile:** limiter key = shop, `requests_per_s: 1`, `burst: 3` for writes; reads 5 rps.

## Sandbox / test (ci, uat)

- **Development Shops:**
  - Created at Partner Center Console → Development Kits → Development Shops.
  - Separate from production and not discoverable in the TikTok app.
  - **Vietnam (VN) is supported** for local and cross-border shops.
  - Source: https://partner.tiktokshop.com/docv2/page/seller-center-development-shops
- **Account types:**
  - **Core Function** account: no KYC; covers products, orders, fulfilment and returns. Finance and **customer service are not supported**.
  - **Full Function** account: needs valid business/KYC information; supports customer service.
  - Linking a TikTok account as a test account is **permanent**.
  - Source: same.
- **Test token:** test seller → Authorize App → auth code → `token/get` — https://partner.tiktokshop.com/docv2/page/generate-test-access-token
- ⇒ **ci:** Core Function shop (orders/products) + mock for CS. **uat:** Full Function shop for CS.

## Webhook (phase 2)

- **Signature:** the `Authorization` header = lowercase hex HMAC-SHA256(key = app secret, message = `{app_key}{raw body}`). Verify on the raw bytes; do not re-serialize.
- **Receiver requirements:** HTTPS, TLS ≥ 1.2, a domain name (not an IP), no custom port. Return 200 within 3 s.
- **Retries:** at 2 min, 30 min, 3 h and 12 h, then stop.
- **Dedupe:** delivery is at-least-once; dedupe by `tts_notification_id`.
- Source: https://partner.tiktokshop.com/docv2/page/configuration-guide

## Official MCP

**None found.** The Partner Center developer guide (TTS Open Toolkit CLI, AI Toolkit entries) shows no MCP server. A
"TikTok Shop MCP Server Terms (Pilot Draft)" listing appears only in search results. The page behind it
(https://partner.tiktokshop.com/docv2/page/682c68d30fbaee049c885ee5) renders as the general Partner Center terms
(updated 2025-05-22), so it is **unverified**.

## Yêu cầu chuẩn bị cho Ban công nghệ

| Env | Cần chuẩn bị |
|---|---|
| ci / uat | Tài khoản Partner Center (developer) của FRT; một app **custom** riêng cho test. Chọn category "TikTok Shop Seller" (tự phát triển) để xin scope Customer Service. Scope: `seller.authorization.info`, `seller.order.info`, `seller.product.basic`, `seller.product.write`, `seller.customer_service`. Development Shop VN: Core Function cho ci; Full Function (KYC) cho uat nếu cần CS. Redirect `…/vendor-oauth/tiktok-shop/callback`. Egress: `open-api.tiktokglobalshop.com`, `auth.tiktok-shops.com`. |
| prod | App production (custom, review nếu ≥ 25 shop hoặc khi Partner Center yêu cầu), được duyệt scope CS. Shop FPT Shop / Long Châu ủy quyền qua `services.tiktokshop.com/open/authorize`. Egress: như trên. |
