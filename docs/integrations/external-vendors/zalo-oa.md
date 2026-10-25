# zalo-oa — Zalo Official Account Open API + ZBS/ZNS template messages

> T-1 of `docs/specs/mcp-external-gateway.html`. Checked 2026-10-25.
>
> **Sources:**
> - `developers.zalo.me` is JS-only, so it was read through Context7's index of that site (`/websites/developers_zalo_me`). Every source URL below is the original `developers.zalo.me` page.
> - `zalo.solutions` (where `zalo.cloud` now 301-redirects) and `oa.zalo.me` were fetched directly.
>
> **unverified** = not read on an official page.

## Profile data

| Field | Value | Source |
|---|---|---|
| `kind` | `vendor_rest` | — |
| OA API host (egress) | `openapi.zalo.me` (`/v3.0/oa/…`, some `/v2.0/oa/…`) | https://developers.zalo.me/docs/official-account/quan-ly/quan-ly-thong-tin-nguoi-dung/truy-xuat-danh-sach-nguoi-dung |
| ZNS / ZBS host (egress) | `business.openapi.zalo.me` | https://developers.zalo.me/docs/zalo-notification-service/gui-tin-zns/gui-zns |
| OAuth host (egress) | `oauth.zaloapp.com` | https://developers.zalo.me/docs/official-account/bat-dau/xac-thuc-va-uy-quyen-cho-ung-dung-new |
| `auth.scheme` | token in header **`access_token: <token>`** (no `Bearer`) | same pages |
| authorize | The OA admin opens the "permission request URL" configured in Zalo for Developers (callback URL + code challenge + selected permission groups). The redirect returns the code and the OA id. Exact OA authorize path (`/v4/oa/permission`): **unverified** — the documented social login path is `https://oauth.zaloapp.com/v4/permission?app_id&redirect_uri&code_challenge&state`. | https://developers.zalo.me/docs/official-account/bat-dau/xac-thuc-va-uy-quyen-cho-ung-dung · https://developers.zalo.me/docs/social-api/tham-khao/user-access-token-v4 |
| PKCE | `code_challenge = Base64url-no-pad(SHA-256(ASCII(code_verifier)))`, a 43-char verifier, a new one per request | user-access-token-v4 URL |
| token URL | `POST https://oauth.zaloapp.com/v4/oa/access_token`, form body `code, app_id, grant_type=authorization_code, code_verifier`, header **`secret_key: <app secret>`** | xac-thuc-…-new URL |
| auth code | single use, 10 minutes | https://developers.zalo.me/docs/official-account/phu-luc/cac-loai-ma-su-dung-trong-oauth |
| access token | **25 hours** (`expires_in: "90000"`, a string) ⇒ `token_ttl_hint_s: 90000` | xac-thuc-…-new URL |
| refresh | same URL, `grant_type=refresh_token`; the **refresh token is single use, valid 3 months**; each refresh returns a new pair ⇒ `refresh: rotating` | same |
| who authorizes | The Zalo account must be OA admin **and** app admin | https://zalo.solutions/business-message/guidelines/huong-dan-uy-quyen-oa-cho-ung-dung-appid |
| `account_kinds` | `["oa"]` | — |
| idempotency | No vendor dedupe. ZNS requires `tracking_id` (partner reconciliation id, ≤ 48 chars, no special characters), echoed in the `user_received_message` webhook ⇒ the adapter sends the idempotency key as `tracking_id` (correlation only) | gui-zns URL |

### Catalog tools

Permission groups are chosen when the permission URL is configured (send messages, manage user interactions, OA info,
…). No per-endpoint scope names are documented — xac-thuc-va-uy-quyen-cho-ung-dung URL.

| Tool | HTTP | `audience` | Source |
|---|---|---|---|
| `send_cs_message` | `POST https://openapi.zalo.me/v3.0/oa/message/cs` `{recipient:{user_id}, message:{text}}` | direct | https://developers.zalo.me/docs/sdk/java-sdk/tai-lieu/official-account-api-v3 |
| `list_followers` | `GET https://openapi.zalo.me/v3.0/oa/user/getlist` | none | truy-xuat-danh-sach-nguoi-dung URL |
| `get_follower` | `GET /v3.0/oa/user/detail` — path **unverified** (SDK method `getProfileOfFollower` only) | none | https://developers.zalo.me/docs/sdk/dotnet-sdk/tai-lieu/official-account-api |
| `list_recent_chats` | `listrecentchat` — path **unverified** (SDK `getListRecentChat(offset,count)`) | none | same |
| `tag_follower` | path **unverified** (SDK `tagFollower(userId, tagName)`) | none | same |
| `send_template_message` | `POST https://business.openapi.zalo.me/message/template` `{phone, template_id, template_data, tracking_id}` (ZNS / ZBS by phone) | direct (`requires_consent: true`) | gui-zns URL · https://developers.zalo.me/docs/zbs-template-message/gui-tin-template-qua-sdt/api-gui-tin-qua-sdt/api-gui-tin |
| `list_templates` | `GET https://business.openapi.zalo.me/template/all?offset&limit(≤100)&status` | none | https://developers.zalo.me/docs/zalo-notification-service/truy-xuat-thong-tin/lay-danh-sach-template |
| `get_template_quota` | `GET https://business.openapi.zalo.me/message/quota` | none | https://developers.zalo.me/docs/zalo-notification-service/truy-xuat-thong-tin/lay-thong-tin-quota-zns |

## Prerequisites / rules

- **Paid package for API access.**
  - API integration needs the OA "Tăng trưởng" or "Toàn diện" package, which is for **verified OAs**.
  - The rate limit is 100 or 2000 requests/minute per OA depending on the package.
  - Source: https://zalo.solutions/oa/pricing
- **ZBS template messages.**
  - You need a ZBS Account (ZCA is converted automatically) with a prepaid balance, the OA, and an AppID, all linked; the OA authorizes the AppID.
  - Every template is reviewed, usually in 2–3 working days.
  - Sources: https://zalo.solutions/business-message/guidelines/intro · https://zalo.solutions/news/thong-bao-ra-mat-zbs-template-message-giai-phap-tin-nhan-doanh-nghiep-theo-mau/cp1zx4bq8mzhhszgz0br1ocd
  - **Error codes:** `-120` = OA package not bought, `-135` = OA not verified / free plan, `-136` = ZBS Account not linked — https://developers.zalo.me/docs/zbs-template-message/bang-ma-loi
- **Consultation (tư vấn) message window.**
  - Through the OpenAPI it can only be sent within **7 days** of the user's last interaction.
  - Messages within 48 h are free; after 48 h they are charged.
  - Source: https://oa.zalo.me/home/documents/guides/tin-tu-van
- **Legacy transaction and promotion UID messages.**
  - They merge into ZBS Template Message.
  - The old formats are unsupported from **2026-03-01**.
  - ⇒ Phase 1 has no free-form transaction tool.
  - Source: zalo.solutions news URL above.
- **Sending hours.** Some template types are refused from 22:00 to 07:00 VN time, error `-133` — bang-ma-loi URL.

## Rate limits / errors

- **OA API rate limit:**
  - Calls above the app-level limit return **`-32`**.
  - The limit is per minute and resets the next minute.
  - Source: https://developers.zalo.me/docs/official-account/phu-luc/gioi-han-toc-do-api
- **ZBS daily quota:**
  - Tiers are 1k / 5k / 20k (default) / 50k messages per day.
  - The live quota comes back in each send response and from `/message/quota`.
  - Errors: `-144` = OA daily quota, `-147` = template daily quota, `-1441` = monthly promotion quota.
  - Sources: https://zalo.solutions/business-message/guidelines/co-che-danh-gia-chat-luong-va-quyen-loi-gui-zbs-template-message · bang-ma-loi URL
- **Error mapping:**

  | Codes | `McpCallError.reason` |
  |---|---|
  | `-124` (access token invalid) | `auth` |
  | `-32`, `-144`, `-147`, `-1441` | `rate_limited` |
  | `-120`, `-135`, `-136`, `-138` | `not_permitted` |
  | `-115`, `-137` (balance) | `upstream` |

  - Code `-216`: **unverified**.
- **AgentOS profile:** 1 rps, burst 5 (100/min package floor).

## Sandbox / test

- **No OA sandbox found** (searched zalo.solutions and the developers.zalo.me index).
- **ZNS development mode** (`"mode":"development"` on `/message/template`):
  - Sends only to the **app admin or OA admin's** phone.
  - Paid from a development wallet: error `-126` means the wallet is low; error `-127` means the recipient is not an admin.
  - Sources: https://developers.zalo.me/docs/zalo-notification-service/gui-tin-zns/gui-zns-su-dung-development-mode · bang-ma-loi URL
- **API Explorer** (Tools & Support) issues an OA access token by hand for testing — xac-thuc-va-uy-quyen-cho-ung-dung URL.
- ⇒ **ci: mock.**
- ⇒ **uat: a verified test OA** on the cheapest package that allows API access. ZNS runs in development mode to admin phones only.

## Webhook (phase 2)

- **Signature:** `X-ZEvent-Signature: mac = sha256(appId + data + timeStamp + OAsecretKey)`, where `data` is the raw JSON body.
- **Not an HMAC:** it is a plain SHA-256 over a concatenation, so the receiver needs a new signer type.
- **Delivery time:** for ZNS receipts, use `message.delivery_time`, not `timestamp`.
- Sources: https://developers.zalo.me/docs/official-account/webhook/tin-nhan/su-kien-nguoi-dung-gui-tin-nhan · https://developers.zalo.me/docs/zbs-template-message/gui-tin-template-qua-sdt/webhook-gui-tin-qua-sdt/su-kien-nguoi-dung-nhan-tin-qua-sdt

## Official MCP

**None found.** Search covered the general web, the zalo.solutions OA / business-message pages, and the Context7
index of developers.zalo.me.

## Yêu cầu chuẩn bị cho Ban công nghệ

| Env | Cần chuẩn bị |
|---|---|
| ci | Không có sandbox ⇒ chỉ dùng mock. Không cần tài khoản. |
| uat | **App:** một app Zalo for Developers riêng cho test. **OA:** một OA test **đã xác thực**, mua gói "Tăng trưởng" trở lên (bắt buộc để gọi API). **Người cấp quyền:** người vừa là admin OA vừa là admin app. Callback `…/vendor-oauth/zalo-oa/callback`; chọn nhóm quyền "gửi tin" + "quản lý người dùng". **ZBS:** một ZBS Account liên kết OA + app, có số dư ví development; template ZNS test đã duyệt. **Egress:** `openapi.zalo.me`, `oauth.zaloapp.com`, `business.openapi.zalo.me`. |
| prod | OA FPT Shop / Long Châu đã xác thực, có gói API. App production liên kết OA. ZBS Account có số dư. Template đã duyệt. Egress như uat. |
