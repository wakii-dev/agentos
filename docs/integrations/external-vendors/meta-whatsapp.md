# meta-whatsapp — WhatsApp Business Cloud API

> T-1 of `docs/specs/mcp-external-gateway.html`. Checked 2026-10-25 on official Meta pages only.
> Shared Graph facts are in [README.md](README.md#meta-shared-graph-facts).

## Profile data

| Field | Value | Source |
|---|---|---|
| `kind` | `vendor_rest` (Meta's MCP is not usable unattended — see below) | — |
| egress host (every env) | `graph.facebook.com` | https://developers.facebook.com/documentation/business-messaging/whatsapp/reference/whatsapp-business-phone-number/message-api |
| `api_version` | `v26.0` | https://developers.facebook.com/docs/graph-api/changelog/versions |
| `auth.scheme` | `oauth2_bearer` (`Authorization: Bearer <token>`; this header form is what the Cloud API docs show — header form **unverified** on the fetched pages, so T-5 must keep it configurable) | — |
| token type | **System user token** for a direct developer. Its expiry is chosen when you generate it. **Business-integration token** for a Tech Provider (Embedded Signup). **User token** expires within hours and is for testing only. | https://developers.facebook.com/documentation/business-messaging/whatsapp/access-tokens |
| token scopes | `business_management`, `whatsapp_business_management`, `whatsapp_business_messaging` | same |
| `refresh` | `none`. The system user token is issued in Business Settings, with no OAuth refresh. AgentOS decision: issue it with an expiry and rotate it through the Portal before it lapses (`token_ttl_hint_s` = the expiry Ban công nghệ picks) | same |
| asset access | The system user needs Partial or Full access to the WhatsApp account **and** the messaging account; otherwise error 200 | same |
| `account_kinds` | `["waba_phone_number"]` (`phone_number_id` + `waba_id`) | — |
| idempotency | **No vendor idempotency key** found (Message API reference checked). Inbound dedupe uses the `wamid`. | message-api URL |

**How the account is connected.** FRT is a direct developer, not a Tech Provider. A Portal "Kết nối" OAuth flow does
not apply here. Ban công nghệ generates the system user token and enters it through the vault path. This is the one
exception to "OAuth on the Portal" (recorded in the spec's Autonomous Decisions).

### Catalog tools → permissions

| Tool | HTTP | Permission | `audience` | Source |
|---|---|---|---|---|
| `send_text` | `POST /{api_version}/{phone_number_id}/messages` (`type:text`). Only inside the 24-h customer service window; outside it the API returns 131047. | `whatsapp_business_messaging` | direct | https://developers.facebook.com/documentation/business-messaging/whatsapp/support/error-codes |
| `send_template` | same path (`type:template`). The template must be `APPROVED`; templates are the only message type allowed outside the window. | `whatsapp_business_messaging` | direct (`requires_consent: true`) | https://developers.facebook.com/documentation/business-messaging/whatsapp/templates/overview |
| `list_templates` | `GET /{api_version}/{waba_id}/message_templates` (path **unverified**) | `whatsapp_business_management` | none | https://developers.facebook.com/documentation/mcp/whatsapp-business-tools-mcp |
| `mark_read` | `POST …/messages` `{"messaging_product":"whatsapp","status":"read","message_id":…}`; a bad ID returns 131009 | `whatsapp_business_messaging` | none | https://developers.facebook.com/documentation/business-messaging/whatsapp/messages/mark-message-as-read.md |

## App review / prerequisites

**Direct developer (FRT's own WABA).** Business Verification is one route to the 2K messaging tier —
https://developers.facebook.com/documentation/business-messaging/whatsapp/messaging-limits. App Review for your own
WABA is **unverified**.

**Tech Provider (not FRT's case).** These requirements apply only if FRT becomes a Tech Provider —
https://developers.facebook.com/documentation/business-messaging/whatsapp/solution-providers/get-started-for-tech-providers.md
- Business Verification comes before App Review.
- App Review needs 2 videos.
- Advanced Access is needed for both scopes.

**Accounts:**
- A WABA with a registered phone number.
- The Cloud API Terms of Service accepted for the business.

## Rate limits

- **Throughput:** 80 messages/s by default. It rises to 1000/s automatically when the business has an unlimited tier, has messaged 100K+ unique users, and its quality is at least YELLOW. Going over returns **130429** — https://developers.facebook.com/documentation/business-messaging/whatsapp/throughput
- **Messaging-limit tiers:** 250 → 2K → 10K → 100K → unlimited, over a rolling 24 h, shared across the business portfolio — messaging-limits URL.
- **Per recipient:** 1 message every 6 s to the same user, otherwise **131056**; retry after 4^X s — https://developers.facebook.com/docs/whatsapp/cloud-api/overview
- **Management API:** 200 calls/h per app per WABA, or 5000/h if the WABA is active. Error **80008** ⇒ `rate_limited` — https://developers.facebook.com/docs/graph-api/overview/rate-limiting
- **AgentOS default:** 20 rps, burst 40, plus a per-recipient spacing of ≥ 6 s (enforced by the adapter's limiter key = recipient).

## Sandbox / test

- **Test WABA and test number:** Meta creates them automatically. They have relaxed limits and need no payment method to send templates — https://developers.facebook.com/docs/whatsapp/cloud-api/overview
- **Temporary token:** it "expires quickly". Use a system user token for ci/uat too — https://developers.facebook.com/documentation/business-messaging/whatsapp/get-started
- **5-recipient limit of the test number:** **unverified**.

## Webhook (phase 2)

- **Signature:** `X-Hub-Signature-256` HMAC with the App Secret.
- **Optional mTLS:** trust `meta-outbound-api-ca-2025-12.pem` and check the certificate CN is `client.webhooks.fbclientcerts.com`.
- Source: https://developers.facebook.com/docs/graph-api/webhooks/getting-started

## Official MCP — exists, not usable unattended

- **Server:** `https://mcp.facebook.com/whatsapp_business_tools`, Streamable HTTP, beta, rolling out gradually.
- **Auth:** OAuth sign-in with a Meta developer account; "you'll need to complete the sign-in flow again when you restart the client". Same scopes as above.
- **Prerequisites:** MANAGE role on the business, admin of the app, and the Cloud API Terms of Service accepted.
- **System user token:** the docs do not say the server accepts one. The `whatsapp_biz_system_user_token` tool only returns a link to Business Settings.
- Source: https://developers.facebook.com/documentation/mcp/whatsapp-business-tools-mcp
- **Positioning:** Meta's announcement places it for "development and testing workflows, not production sending at scale" — https://developers.facebook.com/blog/post/2026/09/15/whatsapp-business-messaging-mcp-ai-agent/
- **Verdict:** keep `vendor_rest`. The `vendor_mcp` switch is closed until Meta documents non-interactive auth.

## Yêu cầu chuẩn bị cho Ban công nghệ

| Env | Cần chuẩn bị |
|---|---|
| ci / uat | Meta app test có use case WhatsApp Business Messaging. Dùng WABA test + số test do Meta tự tạo. Một system user (Standard Access cho phép 1 system user và 1 admin) được gán asset WABA test. Token system user có hạn (đề xuất 60 ngày), nhập qua vault path `mcp-ext`, không dán qua chat. Egress: `graph.facebook.com`. |
| prod | WABA FRT + số điện thoại đã đăng ký. Business Verification. Chấp nhận Cloud API ToS. System user prod, quyền asset Partial/Full. Template đã duyệt (APPROVED) cho mọi tin ngoài cửa sổ 24h. Egress: `graph.facebook.com`. |
