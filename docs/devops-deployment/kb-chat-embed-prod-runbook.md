# Runbook: đưa chat nhúng (KB chat embed) lên PROD

> **Version:** 1.0 · **Viết:** 2026-12-07, từ những gì đã làm và đo trên CI (realm `ain-dev`).
> **Audience:** người đưa luồng nhúng lên PROD: IT vận hành Keycloak, đội aegis, đội AgentOS.
> **Spec:** `docs/specs/kb-chat-mobile-embed.html`, `docs/specs/embed-company-identity-claim.html` (R-5, R-7, OQ-4).
> **Issue:** agentos #2727, #2772 · aegis #496, #503, #505, #520.
> **Trạng thái PROD lúc viết:** chưa có luồng nhúng. Mọi con số trong runbook này đo trên CI; PROD phải đo lại.

Mỗi bước có **Kết quả mong đợi**, **Kiểm** và **Nếu hỏng**. Chỉ sang bước sau khi Kiểm đạt.
Host PROD không ghi ở đây: thay `<keycloak-prod>`, `<agentos-prod>`, `<identity-prod>` bằng giá trị thật lúc chạy.

## 1. Luồng chạy thế nào

1. App chủ (app/portal công ty) mở `/embed-kb-chat.html` và gửi token FRT Identity của người dùng tới `POST /api/embed/session`.
2. API AgentOS kiểm token (issuer, chữ ký, hạn, `client_id` trong danh sách, `tenantid` trong danh sách), rồi đổi nó lấy token Keycloak bằng token exchange, qua **IdP portal của tenant** (`frt-identity-lc` cho Long Châu, `frt-identity` cho FPT Shop), dùng client `agentos-embed-<env>`.
3. Keycloak tạo hoặc dùng lại tài khoản đã liên kết với IdP đó, và provider `store-exchanged-token` lưu token công ty vào liên kết.
4. Khi nhân viên số gọi một tool công ty (ví dụ loại phép), cổng aegis đọc token công ty đã lưu ở broker của IdP rồi gọi API công ty qua Kong AI.

Bốn thứ phải khớp nhau, thiếu một là hỏng:

| Thứ | Ở đâu | Hỏng thì thấy gì |
|---|---|---|
| Provider `store-exchanged-token` trên Keycloak | jar trong thư mục providers của Keycloak | Broker trả 404 khi đọc token; aegis 403 `token exchange failed` |
| Quyền token-exchange của client nhúng trên IdP portal | `provision-embed-client.py` | `/api/embed/session` 503, hoặc 403 `account_conflict` (Keycloak từ chối lần đổi, API thử tự nối tài khoản rồi dừng). Chưa đo mã nào Keycloak trả cho trường hợp này. |
| Danh sách client của AgentOS | `AGENTOS_EMBED_SSO_CLIENT_IDS` | `/api/embed/session` 403 `client_not_allowed` |
| Danh sách client của aegis | `lcSso.clientId` trong `kong-routes/platform/environments.yaml` (repo aegis) | Tool trả 403 `token not issued for this API` |

## 2. Quyết định phải có trước khi làm

| # | Quyết định | Ghi chú |
|---|---|---|
| D-1 | Client nào của FRT Identity được dùng chat nhúng trên PROD | Chủ từng client xác nhận. Cùng một danh sách cho AgentOS và aegis. |
| D-2 | OQ-4: token của phiên nhúng ghi đè token portal đã lưu của cùng người trên cùng IdP | **Đã chốt 2026-12-08: aegis PROD nhận thêm các client của app chủ theo D-1, như CI.** aegis PROD hiện chỉ nhận `ain-client`; nếu bước 4 không mở danh sách này, người vừa dùng chat nhúng sẽ hỏng lời gọi công ty từ portal cho tới khi đăng nhập lại. |
| D-3 | Cài provider tuỳ biến lên Keycloak PROD | Provider kế thừa lớp nội bộ của Keycloak 24.0.5. Cần review mã (aegis!489) và một repo riêng có tag cho từng bản jar (ITBU-13178). |
| D-4 | Tenant nào bật | Mỗi tenant cần `tenantid` PROD và IdP portal của nó. |

## 3. Điều kiện trước

- Keycloak PROD đúng phiên bản **24.0.5**. Phiên bản khác: build và chạy lại bộ kiểm của provider trước (mục 9).
- Keycloak PROD bật hai tính năng `token-exchange` và `admin-fine-grained-authz`.
- Realm PROD đã có hai IdP portal, bật Store Tokens, có mapper nhóm `chain-*` khớp theo trường tenant của userinfo.
- Userinfo của FRT Identity PROD trả trường tenant, và **khoá của mapper nhóm viết đúng y tên trường đó, kể cả hoa thường**. Trên beta, userinfo trả `tenantId` từ 2026-12-09 (trước đó `tenantid`); claim trong token vẫn là `tenantid`. Đây là điều kiện để không cần IdP riêng cho luồng nhúng.

Kiểm userinfo (dùng token của chính mình, không dán token vào ticket hay chat):

```bash
curl -s -H "Authorization: Bearer $TOKEN" https://<identity-prod>/connect/userinfo | jq 'keys'
```

Đạt khi danh sách có trường tenant (`tenantId` hoặc `tenantid`) **và** tên đó trùng với khoá của bốn mapper nhóm trên hai IdP portal:

```bash
curl -s -H "Authorization: Bearer $ADMIN_TOKEN" \
  https://<keycloak-prod>/admin/realms/<realm-prod>/identity-provider/instances/<idp>/mappers \
  | jq -r '.[] | select(.identityProviderMapper=="oidc-advanced-group-idp-mapper") | [.name, .config.claims] | @tsv'
```

Không có trường tenant: dừng, báo đội FRT Identity. Tên lệch nhau: đổi khoá của mapper cho khớp userinfo (việc này ảnh hưởng cả đăng nhập SSO của portal, làm cùng người vận hành realm). Không được lên PROD bằng cách bỏ mapper nhóm của IdP portal.

## 4. Bước 1: cài provider lên Keycloak PROD (IT)

1. Lấy jar `keycloak-exchanged-token-store-<version>-kc24.0.5.jar` từ bản phát hành đã review, đối chiếu SHA-256.
2. Đặt jar vào `/opt/bitnami/keycloak/providers/` của pod Keycloak (Bitnami Helm chart: `initContainers` + `extraVolumes` + `extraVolumeMounts`; mẫu values trong README của module provider ở repo aegis).
3. Restart Keycloak.

**Kết quả mong đợi:** Keycloak khởi động sạch, có provider mới.

**Kiểm:** Admin console → realm `master` → Server info → Provider info → SPI `oauth2-token-exchange` có `default` và `store-exchanged-token`. Hoặc:

```bash
curl -s -H "Authorization: Bearer $ADMIN_TOKEN" https://<keycloak-prod>/admin/serverinfo \
  | jq '.providers["oauth2-token-exchange"].providers | keys'
```

**Nếu hỏng:** provider không hiện ⇒ image không chạy bước build lúc khởi động; build lại image có sẵn jar. Keycloak không lên ⇒ gỡ jar, restart, về trạng thái cũ.

Trang Identity providers của realm **không** hiện provider này; đừng tìm ở đó.

## 5. Bước 2: client đổi token và quyền trên IdP portal (AgentOS)

```bash
KC_URL=https://<keycloak-prod> python3 infra/keycloak/provision-embed-client.py \
  --realm <realm-prod> --allow-realm <realm-prod> --env prod --plan
# đọc kỹ danh sách + / ~ rồi mới:
KC_URL=https://<keycloak-prod> python3 infra/keycloak/provision-embed-client.py \
  --realm <realm-prod> --allow-realm <realm-prod> --env prod --apply
```

Script tạo client `agentos-embed-prod`, bật Permissions trên hai IdP portal và gắn policy cho client. Nó không sửa IdP portal và không tạo IdP nào.

**Kết quả mong đợi:** `--apply` kết thúc bằng `verify OK`.

**Kiểm:** chạy lại `--plan`: 0 tạo, 0 sửa, 0 lỗi.

**Nếu hỏng:**
- `REFUSING --apply (nothing written)` kèm `Store Tokens is off`, `not found` hoặc `disabled` ⇒ một IdP portal thiếu, bị tắt, hoặc tắt Store Tokens. Script chưa ghi gì. Sửa IdP đó (hoặc sửa `--idp`) rồi chạy lại.
- `REFUSING --apply (nothing written)` kèm `feature(s) … DISABLED` ⇒ IT bật hai tính năng ở mục 3.
- Permission đã có policy khác dưới UNANIMOUS ⇒ script báo FAIL cho IdP đó, làm tiếp IdP còn lại, rồi thoát mã 1 (không chạy `verify`). Người đặt permission sang AFFIRMATIVE bằng tay rồi chạy lại; không ép.

Secret của client: script không in. Đọc ở tab Credentials của client và đưa vào Secret của API (khoá `AGENTOS_EMBED_KEYCLOAK_CLIENT_SECRET`) qua đường quản lý secret của PROD.

## 6. Bước 3: cấu hình API AgentOS

Đặt trong cấu hình PROD của `agentos-api` (overlay values của PROD; không sửa tay trên cụm):

| Khoá | Giá trị |
|---|---|
| `AGENTOS_EMBED_SSO_ISSUER` | issuer FRT Identity PROD |
| `AGENTOS_EMBED_SSO_JWKS_URL` | JWKS của issuer đó |
| `AGENTOS_EMBED_SSO_CLIENT_IDS` | danh sách JSON theo D-1 |
| `AGENTOS_EMBED_SSO_TENANTS` | mỗi tenant: `tenantid` PROD, `idp_alias` = IdP portal của tenant, `group` = nhóm `/chains/<tenant>` |
| `AGENTOS_EMBED_KEYCLOAK_CLIENT_ID` | `agentos-embed-prod` |
| `AGENTOS_EMBED_KEYCLOAK_CLIENT_SECRET` | từ Secret (bước 2) |

**Kiểm:** pod API lên; `POST /api/embed/session` với thân `{"subject_token":"x"}` trả **401** `invalid_sso_token`. Thân rỗng không dùng được để kiểm: nó trả 422 dù đã cấu hình hay chưa. Phép kiểm này chưa chạm tới secret của client và quyền đổi token; hai thứ đó chỉ được kiểm ở phép đo 1 của mục 8.

**Nếu hỏng:**
- 503 `embed_misconfigured` ⇒ một khoá ở bảng trên đang để trống. Log API chỉ ghi `AGENTOS_EMBED_* not configured`, không nêu khoá nào; đối chiếu từng khoá trên pod.
- Pod không khởi động, log có `ValueError` nêu tên khoá ⇒ khoá đó có giá trị nhưng sai định dạng (ví dụ JSON hỏng, thiếu trường của tenant).
- Cấu hình đủ nhưng phép đo 1 của mục 8 trả 503, log có `keycloak token exchange misconfigured` ⇒ sai secret của client hoặc thiếu quyền đổi token (bước 2).

## 7. Bước 4: aegis

Trong repo aegis, `kong-routes/platform/environments.yaml`, môi trường `prod`:

- `lcSso.clientId`: đúng danh sách D-1 (hiện chỉ `ain-client`).
- `lcSso.tenants` trỏ đúng alias IdP portal; `sessionClaim: identity_provider`.
- Không khai khối `lcSso.embed`: phiên nhúng mang `identity_provider` của IdP portal nên đi đường thường.

Merge, đợi job deliver của PROD xanh.

**Nếu hỏng:** tool trả 403 `token not issued for this API` ⇒ client của token chưa có trong `lcSso.clientId`.

## 8. Bước 5: đo đầu-cuối

Dùng một token FRT Identity thật cho mỗi tenant. Không ghi token ra file dùng chung, ticket hay chat.

| # | Phép đo | Đạt khi |
|---|---|---|
| 1 | `POST https://<agentos-prod>/api/embed/session` với `{"subject_token": "<token>"}` | 200, có `access_token` |
| 2 | Giải mã token phiên | `identity_provider` = alias IdP portal của tenant; `groups` có đúng một `/chains/<tenant>` |
| 3 | Nhóm của người dùng trong Keycloak trước và sau | giống nhau |
| 4 | `GET https://<keycloak-prod>/realms/<realm-prod>/broker/<idp>/token` bằng token phiên | 200, có `access_token` |
| 5 | `GET https://<agentos-prod>/api/v2/workflows/wf_leave_request/input-options` bằng token phiên | `options.leave_type.choices` có phần tử, không có `error` |
| 6 | Mở chat nhúng trong app chủ, xin nghỉ phép | ô «Loại phép» có lựa chọn |
| 7 | Một tài khoản đã vào portal nhưng FRT Identity không trả email | bước 1 trả 200 |
| 8 | Một tài khoản portal đăng nhập lại sau khi dùng chat nhúng | lời gọi công ty từ portal vẫn chạy (D-2) |

Kết quả trên CI ngày 2026-12-07, tenant Long Châu, client `rsa-web-lc`: phép đo 1 đến 5 đạt (8 loại phép). Phép đo 6, 7, 8 và tenant FPT Shop chưa đo trên CI (kể cả khi IdP cũ đã bị xoá).

## 9. Bảng lỗi đã gặp trên CI

| Triệu chứng | Nguyên nhân | Sửa |
|---|---|---|
| `/api/embed/session` 403 `client_not_allowed` | `client_id` của token không có trong `AGENTOS_EMBED_SSO_CLIENT_IDS` | Thêm client (D-1) |
| `/api/embed/session` 403 `account_conflict` | Keycloak có sẵn tài khoản trùng tên nhưng chưa liên kết với IdP dùng để đổi token, và token không có email để tự nối. Cũng có thể do client nhúng thiếu quyền đổi token trên IdP đó (chưa đo). | Đổi token qua IdP portal (đã là mặc định); người chưa từng vào portal thì cần email khớp; chạy lại `--plan` của bước 2 |
| `/api/embed/session` 503 sau khi đổi token; log API có `token still not on exactly tenant group`; người dùng mất nhóm `/chains/<tenant>` sau mỗi lần thử, kể cả sau khi đăng nhập SSO vào portal | Mapper nhóm của IdP gỡ nhóm tenant vì userinfo không có trường tenant, hoặc tên trường lệch với khoá của mapper (CI 2026-12-09: userinfo đổi `tenantid` thành `tenantId`) | Mục 3: so tên trường của userinfo với khoá của bốn mapper nhóm rồi sửa cho khớp; gán lại nhóm tenant cho người đã mất, hoặc để lần đăng nhập SSO kế tiếp tự gán |
| Tool AgentOS từ chối `sso_required` | Token phiên không có `identity_provider` | Mapper `identity-provider` của client nhúng đọc ghi chú `EXTERNAL_IDENTITY_PROVIDER` (provisioner đã đặt) |
| aegis 403 `token exchange failed`; broker 404 | Keycloak không lưu token công ty trên đường đổi token | Bước 1 |
| Tool trả 403 `token not issued for this API` | Client của token không có trong `lcSso.clientId` của aegis | Bước 4 |

## 10. Quay lại

| Mức | Cách | Hệ quả |
|---|---|---|
| Tắt chat nhúng | Bỏ `AGENTOS_EMBED_SSO_ISSUER` khỏi cấu hình API, deploy | `/api/embed/session` 503; portal không ảnh hưởng |
| Gỡ quyền đổi token | Bỏ policy của client nhúng khỏi permission `token-exchange` của hai IdP | Đổi token bị từ chối |
| Gỡ provider | Bỏ jar khỏi thư mục providers, restart Keycloak | Keycloak về provider mặc định; token đã lưu trước đó vẫn nằm trong liên kết tới khi lần đăng nhập portal sau ghi đè |
| aegis | Trả `lcSso.clientId` về `ain-client`, deliver | Token của app chủ bị Kong AI từ chối |

## 11. Bảo trì

- **Nâng phiên bản Keycloak:** build lại provider với đúng phiên bản và chạy bộ kiểm của nó (unit test + kịch bản trên Keycloak thật trong module provider) trước khi nâng. Provider kế thừa `DefaultTokenExchangeProvider`, một lớp nội bộ không có cam kết tương thích.
- **Thêm client hoặc tenant:** sửa đồng thời ở AgentOS (mục 6) và aegis (mục 7), rồi đo lại mục 8 cho client hoặc tenant đó.
- **IdP `frt-identity-embed`:** IdP riêng của cách làm cũ, đã xoá khỏi CI ngày 2026-12-08. Không tạo trên PROD.
