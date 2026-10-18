# v3-stage3-unblock — T-8 (O-6) DONE

> Plan: `docs/specs/v3-stage3-unblock.html` §Design O-6 · §Tasks T-8 · **câu 7 của B = A** ("Portal tự gia hạn ngầm; server cấp thêm vé gia hạn" — KHÔNG chuyển sang OIDC/PKCE, KHÔNG nâng tuổi token)
> Nợ đóng: `TD-0436` (P1, phiên nói dối) + `TD-0502` (bằng chứng thêm từ lane Playwright)
> Thành phần harness: **Security** (vòng đời credential) + **Observability** (đếm vòng đời phiên)
> Ngày: 2026-10-18 · **KHÔNG commit / push / deploy**

---

## 1. Lỗi gốc, đo trên code thật

| Đầu | Sự thật trước khi sửa |
|---|---|
| Keycloak realm `agentos` | `accessTokenLifespan = 300` (`infra/keycloak/agentos-realm.template.json`) ⇒ access token sống **5 phút** |
| core `services/api/auth.py::login` | nhận **đủ** `refresh_token` + `expires_in` từ Keycloak nhưng **chỉ trả** `{access_token, user}` ⇒ vật liệu gia hạn bị bỏ **ngay tại nguồn** |
| BFF `authenticate.ts::resolveAuth` | trả `session.accessToken` **không kiểm** `accessTokenExpiresAt`, **không có** một dòng refresh; chỉ gia hạn TTL bản ghi phiên |
| Hệ quả | phiên BFF 8 h bọc một token 5 phút ⇒ `/bff/auth/session` **200 `{authenticated:true}`** cạnh `/bff/api/*` **401 `Signature has expired`** ⇒ `http.ts::redirectToLogin` đẩy người dùng ra `/login` mỗi ~5 phút |

Đó là **silent-wrong ở biên** (rules §0 bất biến 4): một bề mặt của cùng một BFF khẳng định điều mà bề mặt kia phủ định. Bản sửa đóng nó ở **tầng component** (một cổng xác thực duy nhất), không vá tại từng route.

---

## 2. Hợp đồng biên core ↔ BFF (đọc cả hai phía, so field-by-field)

### 2.1 `POST /auth/login` (core) — **thêm field, không đổi field cũ**

```jsonc
// 200
{
  "access_token": "<JWT>",          // như cũ
  "refresh_token": "<opaque>",      // MỚI — chỉ khi AS trả; server-to-server
  "expires_in": 300,                // MỚI — giây, chỉ khi AS trả
  "user": { "username", "email", "name", "roles", "groups" },
  "token_type": "bearer"            // chỉ nhánh dev-auth (như cũ)
}
```
* Nhánh dev-auth: thêm `expires_in = DEV_TOKEN_TTL_S` (28800), **không** có `refresh_token` (không có AS để gia hạn).
* Field mới **vắng** ⇒ BFF giữ nguyên hành vi cũ (`accessTokenExpiresAt = undefined` ⇒ "không biết hạn" ⇒ không đoán là chết). Deploy lệch core↔BFF theo chiều nào cũng không gãy.

### 2.2 `POST /auth/refresh` (core) — **MỚI**

| | |
|---|---|
| Request | `{"refresh_token": "<opaque>"}` (body, không bao giờ trên URL) |
| 200 | `{access_token, refresh_token?, expires_in?, user}` — **cùng shape** `/auth/login` (một hàm dựng: `auth.py::_grant`) |
| 401 | `{"detail": "invalid refresh token"}` — token chết/bị thu hồi. **Body lỗi OAuth của Keycloak KHÔNG được chuyển tiếp** (nó nói token "hết hạn" vs "bị revoke", và ở grant mật khẩu thì nói user có tồn tại hay không) |
| 503 | `{"detail": "keycloak unreachable: …"}` — sự cố hạ tầng, **không** phải phiên chết |
| Auth | **pre-auth như `/auth/login`**: refresh token CHÍNH LÀ credential, và access token nó thay có thể đã hết hạn ⇒ đòi Bearer hợp lệ ở đây là làm endpoint vô dụng đúng lúc cần nó. Keycloak là nơi kiểm (cùng client đã phát token) |
| Client | `client_id = agentos-web` cho **cả hai** grant — refresh token bị buộc vào client đã phát nó; hai danh tính client = `invalid_grant` ngay lần gia hạn đầu (test ghim điều này) |
| Audit | **không ghi** — ~1 lượt/4 phút/người sẽ chôn vùi dấu `login` mà bảng audit tồn tại để giữ; `login` mở đầu chuỗi đã được audit |

### 2.3 BFF đọc 401 vs phần còn lại (quyết định sống/chết của phiên)

| Core trả | BFF làm | Bề mặt |
|---|---|---|
| **401 / 403** | xoá phiên (sau khi **đọc lại store** — xem §3.2) | `/api/*` → **401 `session_refresh_failed`** · `/auth/session` → 200 `{authenticated:false}` |
| **404** (core cũ hơn BFF khi đang roll), **400**, **5xx**, không gọi được | **GIỮ phiên** | token còn sống ⇒ đi tiếp bằng token hiện có; token đã chết ⇒ **503 `session_refresh_unavailable`** ở **cả hai** bề mặt |
| **200** | ghi phiên mới (luân chuyển refresh token nếu có) | `/api/*` mang token mới ngay trong request đó |

`refresh_expires_in` **cố ý không dùng**: thẩm quyền về "refresh token còn sống không" là câu trả lời của AS (401), không phải phép tính của ta.

### 2.4 `BffSession` (Redis JSON) ↔ `refresh.ts`

`refreshToken`, `accessTokenExpiresAt` **đã có sẵn** trong `BffSession` (khai từ T-36, chỉ đường OIDC dùng) — T-8 là người dùng chúng. **`accessTokenExpiresAt` là epoch GIÂY** (khớp docstring `session.ts` + `oidc.ts::tokensFrom`), `now` là epoch ms — `refresh.ts::expiresAtMs` là chỗ duy nhất đổi đơn vị.

Bất biến qua một lượt làm mới (test ghim, đỏ-khi-gỡ): **`sid` + `csrfToken` + `absoluteExpiresAt` không đổi**. Đổi `sid`/`csrfToken` sẽ làm chết CSRF double-submit của phiên đang chạy (cookie không được phát lại); đẩy `absoluteExpiresAt` sẽ biến TTL tuyệt đối 8 h thành vô nghĩa.

---

## 3. Đã làm

| # | Việc | File |
|---|---|---|
| 1 | **Một hàm duy nhất gọi token endpoint của Keycloak** — `keycloak_grant(form, denied) -> (payload, claims)`; dùng chung cho ROPC login và refresh grant ⇒ không thể lệch nhau về client/timeout/chính sách lỗi. Không log `form` (chứa mật khẩu / refresh token), không chuyển tiếp body lỗi OAuth | `services/api/auth_keycloak.py` (**mới**, 63 LOC) |
| 2 | **`login` trả thêm `refresh_token` + `expires_in`**; `refresh(refresh_token)` chạy refresh grant; `_grant` là chỗ duy nhất dựng response shape (login + refresh dùng chung) | `services/api/auth.py` (541 LOC, ceiling 551) |
| 3 | **`POST /auth/refresh`** | `services/api/routes_auth.py` (84 LOC) |
| 4 | **Làm mới chủ động + single-flight + luân chuyển** — `ensureFreshSession` refresh khi `accessTokenExpiresAt - now ≤ 60 s`, một promise/`sid` trong tiến trình, ghi lại phiên qua `store.put` đã có | `services/bff/src/refresh.ts` (**mới**, 267 LOC) |
| 5 | **Gọi từ MỘT chỗ** — bên trong `resolveAuth`, nên `/auth/session` và `/api/*` không thể nói lệch; `AuthDeps` nhận thêm `core` (mọi call-site đã truyền sẵn qua `routeDeps` của `server.ts`) | `services/bff/src/authenticate.ts` |
| 6 | **Hai lý do thất bại mới + bảng tra status/mã lỗi dùng chung** — `session_refresh_failed` → 401, `refresh_unavailable` → 503; `authFailureError()` để một 401 "phiên hết hạn" phân biệt được với 401 "chưa đăng nhập" | `authenticate.ts`, `proxy.ts`, `authRoutes.ts` |
| 7 | **Login giữ refresh token + mốc hết hạn vào phiên**; `sessionUserFrom` chuyển về `session.ts` làm mapper dùng chung (login · callback OIDC · refresh) thay vì bản copy thứ hai | `authRoutes.ts`, `session.ts` |
| 8 | **Đếm trên counter đã có** — `sessionTotal{event="refreshed"|"refresh_failed"}`; không `new Counter` (§6.7). Lý do bị từ chối cũng tự vào `authRejectionsTotal{reason}` đã có | `metrics.ts` |
| 9 | **Chặn trình duyệt tự xin token** — `/auth/refresh` vào `DENIED_CORE_PATHS` | `proxy.ts` |

### 3.1 Vì sao refresh ở core chứ không để BFF gọi thẳng Keycloak
Theo đúng câu 7 = A: refresh token bị buộc vào client `agentos-web` (public + `directAccessGrantsEnabled`), còn nhóm env `AGENTOS_BFF_OIDC_*` đang **tắt** trên cụm kind ⇒ cho BFF tự refresh sẽ bắt bật OIDC mới chạy được và sinh **hai** danh tính client phải giữ đồng bộ. Core vẫn là chủ duy nhất của credential Keycloak. `openid-client::refreshTokenGrant` (phương án thay thế trong spec) **không dùng**.

### 3.2 Hai quyết định tự chọn (Autonomous Decisions)

1. **Thêm lý do thứ hai `refresh_unavailable` (503), ngoài `session_refresh_failed` (401) mà spec nêu.** Nếu gộp, một nhịp lỗi của core/Keycloak (hoặc 404 trong lúc roll core sau BFF) sẽ **đăng xuất toàn bộ người đang dùng** — đổi một silent-wrong lấy một sự cố to hơn. 503 giữ phiên, FE chỉ đẩy ra `/login` ở 401 (`ui-v2/src/lib/http.ts:87`, đã đọc, **không sửa**).
2. **Đọc lại phiên trước khi kết luận "hết đường"** (`handleRejected`). Single-flight chỉ trong một tiến trình; nhiều replica BFF vẫn đua được. Nếu replica kia vừa luân chuyển refresh token thì token ta gửi bị từ chối là *đúng*, nhưng phiên vẫn sống — không có bước này, một cuộc đua = một lượt đăng xuất oan ngay khi Keycloak bật *Revoke Refresh Token*. Chọn đọc-lại thay vì khoá phân tán: một khoá Redis cho việc 200 ms là đổi vấn đề nhỏ lấy vấn đề lớn hơn (khoá treo, TTL sai, phiên kẹt).

Ngoài ra: **skew 60 s là hằng số trong `refresh.ts`, KHÔNG phải env** — một biến nữa phải khai trong `env.ci` và một cách để cấu hình sai (skew ≥ tuổi token ⇒ refresh mỗi request). **Không có env mới nào** trong T-8.

### 3.3 Lệch khỏi FILES TO WRITE — 2 chỗ, có lý do

| File | Vì sao |
|---|---|
| `services/api/auth_keycloak.py` (**mới**, ngoài danh sách) | Spec tính `auth.py` còn dư 19 LOC; thực tế edit gọn nhất vẫn ra **568 > ceiling 551** ⇒ `lint-guardrails` **BLOCK** (§6.2). Tách phần *transport* tới Keycloak ra module lá, đúng tiền lệ của chính file này (`auth_seed_users.py` được carve-out vì cùng lý do, có ghi trong comment). Kết quả: `auth.py` **541** (dưới ceiling), `login`/`refresh` vẫn ở `auth.py` như spec yêu cầu ("module sở hữu ROPC"). Module mới **không import gì từ `auth.py`** ⇒ không vòng tròn. |
| `services/bff/src/proxy.ts` (ngoài danh sách, +2 edit nhỏ) | (a) `/auth/refresh` **phải** vào `DENIED_CORE_PATHS`: nó phát `access_token` + `refresh_token`, để proxy được nghĩa là có một response mang token tới được trình duyệt — đúng cái bất biến 1 của ADR-0068 cấm; (b) body lỗi của cổng auth dùng `authFailureError()` để 401 "phiên hết hạn" phân biệt được (yêu cầu của chính T-8). Cả hai không chạm logic relay/SSE. |

Không chạm `services/ui-v2/**`, `apps/**`, `routes_teams*` — FE không cần sửa gì cho O-6 (xem §6).

---

## 4. Test

| Lane | Lệnh | Kết quả |
|---|---|---|
| BFF | `cd services/bff && npm run check` (tsc + eslint `--max-warnings=0` + vitest) | **136 passed / 9 files** — 114 cũ + **22 mới** (`test/refresh.test.ts`), 0 lỗi tsc, 0 lỗi eslint |
| Core | `AGENTOPS_TEST_PG_URL=… pytest services/tests/test_auth_refresh.py services/tests/test_auth.py services/tests/test_auth_chain_roles.py services/tests/test_endpoint_auth.py services/tests/test_production_hardening.py services/tests/test_rbac_role_reconciliation.py services/tests/test_error_contract_real_routes.py -q -n 2 -p no:logging` | **96 passed** (trong đó **12 mới** `test_auth_refresh.py`) |
| Core (rộng hơn) | thêm `test_download_token_auth.py test_internal_token_constant_time.py test_service_session.py test_rbac.py` | **152 passed** |
| ruff | 4 file .py đã sửa/mới | `All checks passed!` |
| guardrails | `lint-guardrails.sh --staged` | **BLOCKED=0**; 3 WARNING `except Exception` — **cùng 3 chỗ đã có trước** (2 cái đi theo nguyên văn từ `auth.py::login` sang `auth_keycloak.py`, 1 cái là audit của `routes_auth.py:43`): net-new = **0** |
| secret-scan | `secret-scan.sh --staged` | **BLOCK=0** · 1 WARN = **dương tính giả**: khớp dòng `body: JSON.stringify({ refresh_token: session.refreshToken })` — là *đọc field của phiên*, không có literal nào. Không sửa, không suppress |
| error-contract | `error_contract_inventory.py --check-baseline` | passed (không có raw render risk mới) |

### 4.1 Test bắt buộc của exit gate

| Yêu cầu | Test |
|---|---|
| "hai bề mặt không bao giờ bất đồng" | `core từ chối token đã hết hạn (như Keycloak thật) ⇒ vẫn không bề mặt nào nói lệch` (core giả **chỉ nhận token mới nhất**, đúng hành vi Keycloak ⇒ tái hiện nguyên bản TD-0436) + `phiên làm mới được: /auth/session nói "còn" VÀ /api/* trả 200` + `refresh hết hạn: … CẢ HAI nói "hết"` + `core không gọi được: CẢ HAI trả 503, phiên GIỮ nguyên` |
| "10 request song song ⇒ 1 lượt refresh" | `10 request song song ⇒ đúng 1 lượt refresh, cả 10 đều dùng token mới` — có **cổng chặn** lượt refresh đầu để test không xanh nhờ may mắn về thời điểm; chốt thêm `inflightCount() === 1` lúc đang giữ và `=== 0` sau đó |
| "refresh hết hạn ⇒ 401 `session_refresh_failed` + phiên bị huỷ" | `refresh bị từ chối ⇒ 401 session_refresh_failed + phiên bị huỷ` (+ đối chứng: không cookie ⇒ `unauthorized`, tức hai loại 401 phân biệt được) |
| "refresh token không xuất hiện trong response/log" | `không response nào (body hay header) chứa refresh/access token` (quét 4 response, kể cả `/metrics`; + chốt token **thực sự** có trong bản ghi phiên để phép quét không vô nghĩa) · `log không chứa refresh token, kể cả ở nhánh refresh thất bại` · `trình duyệt không tự xin được token: /api/auth/refresh bị proxy từ chối` |

### 4.2 Đỏ-khi-gỡ (đã chạy thật, từng bản gỡ một rồi restore)

| Gỡ gì | Kết quả |
|---|---|
| Bỏ khối `ensureFreshSession` khỏi `resolveAuth` | **12/22 đỏ**, trong đó đúng test tái hiện TD-0436 |
| Bỏ single-flight (`inflight.get` luôn `undefined`) | **1 đỏ** — `10 request song song ⇒ đúng 1 lượt refresh` |
| Bỏ `/auth/refresh` khỏi `DENIED_CORE_PATHS` | **1 đỏ** — test proxy từ chối |
| Coi lỗi tạm thời là phiên chết (`unavailable` → `handleRejected`) | **1 đỏ** — `core không gọi được: … phiên GIỮ nguyên` |
| Refresh đẩy `absoluteExpiresAt` theo config | **1 đỏ** — `làm mới KHÔNG đẩy được hạn tuyệt đối` |
| Core: bỏ pass-through `refresh_token`/`expires_in` | **3 đỏ** (gồm route test) |
| Core: refresh dùng client khác | **1 đỏ** — `…on_the_issuing_client` |
| Core: gộp "không gọi được" vào 401 | **1 đỏ** — `test_unreachable_keycloak_is_503_not_401` |
| Core: chuyển tiếp body lỗi của Keycloak | **2 đỏ** — `…opaque_401`, `…maps_a_dead_token_to_401` |

Sau mỗi lần: restore → xanh lại (22/22 BFF, 12/12 core).

---

## 5. Context7 + version (verify thật, `npm view` 2026-10-18)

| Library | Đang dùng | `npm view … version` | API dùng |
|---|---|---|---|
| `fastify` | 5.12.7 | **5.12.7** | Không API mới: refresh nằm trong `resolveAuth` sẵn có, **không** thêm hook/plugin/decorator. Context7 `/fastify/fastify` xác nhận `inject()` + async handler là pattern hiện hành (không deprecated) |
| `openid-client` | 6.8.8 | **6.8.8** | **KHÔNG dùng** trong T-8 (phương án thay thế `refreshTokenGrant` bị loại theo câu 7 = A) |
| `@platformatic/prom-client` | 1.0.0 | **1.0.0** | Thêm 2 **label value** vào counter đã khai; không counter/registry mới |
| `ioredis` | 6.0.0 | **6.0.0** | Dùng lại `SessionStore`, không API mới |
| `httpx` (core) | theo `requirements` hiện tại | — | Cùng một lời gọi `httpx.post` đã có trong `login` (chuyển nguyên văn sang `auth_keycloak`), không API mới ⇒ không đổi pin |

---

## 6. Phía FE — không cần sửa (đã kiểm, chỉ đọc)

* `services/ui-v2/src/lib/http.ts:87` `redirectToLogin` chỉ chạy ở **401**; `!res.ok` khác ⇒ `ApiError` ⇒ **503 không đẩy người dùng ra `/login`** (đúng cái ta cần cho `refresh_unavailable`).
* FE **không gọi** `/bff/auth/session` (grep `services/ui-v2/src`, `apps/*`: chỉ còn một dòng **comment** trong `lib/api.ts`). Triệu chứng người dùng thấy đi hoàn toàn qua 401 của `/bff/api/*` — chính đường T-8 vừa đóng. Bất biến "hai bề mặt" vẫn là hợp đồng đúng và đã có test ghim, nhưng **không** có thay đổi FE nào kèm theo.
* 401 giờ mang `{"error":"session_refresh_failed"}`; FE hiện bỏ qua body và redirect với `reason=expired` ⇒ **không regress**, và mã lỗi đã sẵn ở đó cho lần FE muốn nói "phiên của anh chị đã hết hạn".
* `contracts/openapi/agentos-core.yaml` **không có** path `/auth/*` nào (kể cả `/auth/login`, `/auth/me`) ⇒ route mới không sinh contract drift; `make contracts-check` không liên quan (không chạm `contracts/`).

---

## 7. Deploy / realm — việc của người chạy stage

1. **Cần redeploy:** `./scripts/deploy-fast.sh api bff` (core có route mới; BFF có `refresh.ts`). Không có env mới ⇒ **không** cần `--helm`, **không** cần sửa `env.ci`.
2. **Realm KHÔNG cần đổi** — đã kiểm `infra/keycloak/agentos-realm.template.json`: `accessTokenLifespan=300`, `ssoSessionIdleTimeout=28800` (8 h), `ssoSessionMaxLifespan=43200` (12 h), `agentos-web` `publicClient=true` + `directAccessGrantsEnabled=true` (refresh grant của client public không cần secret — đúng form `_keycloak_grant` gửi). Phiên BFF (8 h tuyệt đối / 1 h idle) **nằm trong** cả hai mốc của realm ⇒ không có lỗ "phiên BFF sống lâu hơn phiên IdP". `revokeRefreshToken` không đặt ⇒ **mặc định tắt** ⇒ hôm nay Keycloak không luân chuyển refresh token; nhánh luân chuyển + guard đua replica là để bật được cờ đó mà không phải sửa code.
   ⚠️ Realm **đang chạy trên cụm** thì tôi **chưa kiểm** (không deploy trong task này) — nếu `ssoSessionIdleTimeout` live nhỏ hơn 1 h thì người dùng để tab idle sẽ gặp `session_refresh_failed` sớm hơn; hành vi vẫn **đúng và nhất quán** (hai bề mặt cùng nói hết), chỉ là UX ngắn hơn ý định.
3. **E2E chưa chạy (ngoài exit gate của T-8, thuộc bước E2E của stage):** (a) qua ingress — phiên 30 phút ⇒ `/bff/auth/session` và `/bff/api/auth/me` **cùng 200**; (b) lane Playwright `teach` chạy **không `--grep`** (>5 phút, timeout 900 s) ⇒ 0 lỗi `Signature has expired`; (c) soi `agentos_bff_session_total{event="refreshed"}` tăng ~mỗi 4 phút/phiên và `refresh_failed` = 0.

---

## 8. Nợ đề nghị (tôi KHÔNG chạm `docs/techdebt/TECHDEBT.md` — ngoài FILES, và đang có agent khác sửa; xin orchestrator append)

```
| TD-0436 | … | … | … | … | … | … | Done (T-8: core `/auth/refresh` + BFF `refresh.ts` làm mới chủ động; 22 test BFF + 12 test core đỏ-khi-gỡ; CHỜ E2E qua ingress của stage) |
| TD-0502 | … | … | … | … | … | … | Done (trùng TD-0436) |
| TD-xxxx | 2026-10-18 | P3 | api/auth | spec v3-stage3-unblock T-8 | `POST /auth/refresh` (như `/auth/login`) **không có rate limit**: refresh token là credential duy nhất của endpoint. Entropy của token là của Keycloak nên brute-force không khả thi, nhưng đây là bề mặt pre-auth thứ hai không có hạn tốc. | Gắn cùng lớp hạn tốc với `/auth/login` khi lớp đó có (`test_rate_limit_redis.py` đã có hạ tầng) | Open |
```

---

## 9. Scope — T-8 ✅

| Yêu cầu của T-8 | TT |
|---|---|
| `/auth/login` trả thêm `refresh_token` + `expires_in` | ✅ `auth.py::_grant` (+ `expires_in` cho cả nhánh dev-auth) |
| `POST /auth/refresh` ở core qua client đã phát token | ✅ `routes_auth.py::auth_refresh` → `auth.py::refresh` → `auth_keycloak.keycloak_grant`, `client_id=agentos-web` (test ghim) |
| BFF giữ refresh token **phía server**, không bao giờ tới trình duyệt | ✅ chỉ nằm trong `BffSession`; `DENIED_CORE_PATHS` chặn đường proxy; 3 test quét response/log |
| Làm mới **chủ động** trước exp, có skew | ✅ `REFRESH_SKEW_SECONDS = 60`, `accessTokenStale` |
| Single-flight theo `sid` | ✅ `inflight: Map<sid, Promise>`, test 10 request có cổng |
| Luân chuyển refresh token | ✅ giữ token mới khi AS trả, giữ token cũ khi không |
| Hết refresh ⇒ 401 **phân biệt được** + huỷ phiên | ✅ `session_refresh_failed` + `store.destroy` (và 503 `session_refresh_unavailable` cho lỗi của ta — §3.2) |
| `/bff/auth/session` và `/bff/api/*` không bao giờ bất đồng | ✅ một chokepoint `resolveAuth` + bảng tra status/mã lỗi dùng chung; 4 test, đỏ-khi-gỡ |
| Đếm trên `sessionTotal` đã có | ✅ `refreshed` / `refresh_failed`, không counter mới |
| Không log token | ✅ không log giá trị; `server.ts` redact đã phủ `refresh_token`; test quét log ở cả nhánh thất bại |
