# v3 · Chặng 1 · Wave 1 — agent `bff-auth` (T-36) — ✅ XONG

> Task: **T-36 BFF token-handler** (R-31, ADR-0068) · Repo `/Users/koi/Documents/workspaces/agentos` · base HEAD `35e4362`
> Brief: `docs/_handoff/v3-chang1-wave1-brief.md` · Spec `docs/specs/v3-digital-workforce.html` R-31/T-36 · ADR `docs/roadmap/decisions/0068-bff-token-handler-fastify.md`
> Trạng thái: ✅ **4/4 stage xong** — BFF server-side · FE không còn token · helm · deploy + E2E thật (curl + trình duyệt thật qua ingress).
> **KHÔNG commit** (theo brief). Cập nhật cuối: 2026-10-16.

## TL;DR — bất biến đã chứng minh trên cụm thật

Đo trong **trình duyệt Chromium thật** qua ingress `https://agentos.test:8443` sau khi đăng nhập `finance.lead`:

| Thứ một payload XSS đọc được | Giá trị thật |
|---|---|
| `document.cookie` | `__Host-agentos_csrf=…` (chỉ token CSRF — không phải credential) |
| `localStorage` | `{}` |
| `sessionStorage` | `{}` |
| có JWT nào không | **không** (regex `eyJ….….` không khớp) |
| thấy cookie phiên không | **không** |

Cookie jar của trình duyệt (JS không thấy): `__Host-agentos_session(httpOnly=true, secure=true, sameSite=Lax)` + `__Host-agentos_csrf(httpOnly=false, secure=true, sameSite=Strict)`.
Request FE phát ra: `POST /bff/auth/login`, `GET /bff/api/v2/workflows`, `GET /bff/api/auth/me` — **0 request nào đi thẳng `/api/*`**.

⇒ Lỗ **B-P0-5** (token bearer trong `localStorage` của ui-v2) đã đóng: không còn đường nào để JS lấy credential dùng ngoài trình duyệt.

---

## 0. §13.1 — đọc trước khi viết (đã làm)

| Thứ | Đọc gì | Kết luận dùng được |
|---|---|---|
| Khung BFF | `services/bff/src/{main,server,config,contracts,metrics}.ts` | Khung T-35 đã có `/healthz` + `/metrics` + pino `redact` + registry riêng. `server.ts` ghi rõ "token-handler là T-36, đừng thêm vào đây trước" ⇒ mở rộng đúng chỗ đó. `config.ts` là module **DUY NHẤT** đọc `process.env` (eslint `no-restricted-syntax` giữ luật) ⇒ env mới khai ở đây. |
| Khuôn test BFF | `services/bff/test/server.test.ts` | `createServer(config, {logStream})` + `app.inject()`, không mở socket. |
| Hợp đồng | `services/bff/src/contracts.ts` → `contracts/generated/ts/*` | Re-export **type-only**, cấm copy. |
| Core auth | `services/api/routes_auth.py`, `services/api/auth.py::login()` | `POST /auth/login` → `{access_token, user{...}}`; với `AGENTOS_DEV_AUTH=0` (giá trị thật trên cụm) core làm **ROPC tới Keycloak client `agentos-web`**. `GET /auth/me` → hồ sơ + `capabilities`. `auth.py` là file DUY NHẤT phát `access_token` (grep) ⇒ denylist proxy chỉ cần `/auth/login`. |
| FE hiện tại | `services/ui-v2/src/lib/{authToken,http,sse,api}.ts`, `pages/Login.tsx`, `App.tsx::RequireAuth`, `components/AppShell.tsx` | `authToken.ts` lưu bearer `localStorage` key v2 (đúng lỗ B-P0-5); `http.ts::call` + `sse.ts::streamSse` gắn `Authorization`; `RequireAuth` chặn route bằng `api.isAuthed()`; `AppShell` gọi `api.logout()` **đồng bộ** rồi `navigate` ⇒ quyết định AD-6 bên dưới. |
| Khuôn test page FE | `src/pages/TeamCreate.routing.test.tsx` | `createMemoryRouter` + `@testing-library/react`. `Login.test.tsx` theo khuôn này nhưng **không** mock `@/lib/api` (xem §3). |
| Ingress/helm | `infra/helm/agentos-bff/{values.yaml,templates/*}` | BFF cùng host `agentos.test` prefix `/bff`, ingress **strip** `/bff` ⇒ route đăng ký **bare**. `proxy-buffering: off` + timeout 600 sẵn cho SSE. NetworkPolicy egress có comment "T-36 adds Redis/Keycloak here" ⇒ thêm đúng chỗ. |
| Store phiên | `kubectl -n agentos-infra` | **Redis chạy thật**: svc `redis.agentos-infra.svc.cluster.local:6379`, selector `app: redis`, không password (`infra/k8s/local/redis.yaml`). Core đã dùng cùng Redis cho SSE bus ⇒ tái dùng, không dựng store mới; key namespace `agentos:bff:sess:`. |

### Autonomous Decisions

**AD-1 — Hai đường đăng nhập, một hình phiên. Đường mật khẩu (ROPC qua core) chạy được hôm nay; PKCE config-gated.**
Verify trên cụm `kind-agentos`: `AGENTOS_KEYCLOAK_ISSUER = http://keycloak.agentos-infra.svc.cluster.local/realms/agentos` (nội cụm); `kubectl get ingress -A` → **không có ingress Keycloak**; realm hỗ trợ cả `authorization_code` + `password`, `S256`.
⇒ PKCE cần **trình duyệt** tới được `authorization_endpoint`, hôm nay không resolve được ⇒ luồng redirect không hoàn tất được — thiếu hạ tầng, không thiếu code (**IR-4**).
Quyết định: implement **cả hai**, giữ bất biến ADR-0068 §1 ở cả hai. Mật khẩu: BFF gọi core, **giữ token server-side**, trình duyệt chỉ nhận cookie. PKCE (`openid-client` 6.8.8): **chỉ đăng ký route khi `AGENTOS_BFF_OIDC_*` được khai** (chưa khai ⇒ 404, có test chốt). IR-4 xong ⇒ khai 4 env là PKCE sống, không sửa code.

**AD-2 — `code_verifier` trong cookie `__Host-agentos_oidc_tx`** (HttpOnly + signed + Secure, TTL 600s) thay vì session store: lúc redirect đi thì **chưa có phiên**; dựng store thứ hai cho một giá trị sống 10 phút là thêm bề mặt mà không thêm an toàn.

**AD-3 — nhãn metric biên BFF↔core là `{method,status_class}`, không phải `{endpoint}` như SDD ch.11.6.** Path do client gửi ⇒ dùng làm label là mở đường nổ cardinality. Ghi thành nợ, không tự thêm allowlist.

**AD-4 — `trustProxy: true` là default.** `@fastify/cookie` `secure:'auto'` chỉ gắn `Secure` khi `request.protocol === 'https'` (verified Context7). Sau ingress TLS-terminating pod chỉ thấy HTTP ⇒ không đọc `X-Forwarded-Proto` thì cookie `__Host-` **không bao giờ** có `Secure` và bị trình duyệt loại im lặng.

**AD-5 — `POST /auth/login` kiểm Origin "có thì phải khớp"** (`verifyOriginIfPresent`), không fail-closed: POST cross-origin do trình duyệt phát **luôn** mang `Origin` ⇒ bắt đủ CSRF từ trình duyệt; client không-trình-duyệt (curl exit gate, Cowork native) không có cookie ambient để lợi dụng. Endpoint **đã có** cookie phiên vẫn fail-closed đầy đủ.

**AD-6 (mới, stage 2) — `api.logout()` bắt token CSRF *trước*, hạ dấu hiệu *sau*, rồi gửi.**
`AppShell` gọi `api.logout()` không `await` rồi `navigate("/login")` ngay. Nếu không hạ dấu hiệu **đồng bộ**, trong khoảng chờ phản hồi `RequireAuth` vẫn thấy `hasSessionHint() === true` ⇒ bấm Back là lọt lại vào app. Nhưng nếu hạ **trước** khi `call` đọc cookie thì request đi không có header ⇒ BFF 403 ⇒ **phiên ở server sống tiếp** dù trình duyệt tưởng đã thoát (silent-wrong, rules §0 cấm). Nên thứ tự là bắt → hạ → gửi-kèm-token-đã-bắt. Có test đỏ-khi-đảo-thứ-tự.

**AD-7 (mới) — 401 của `POST /auth/login` KHÔNG đi đường "phiên hết hạn".** `call` mặc định bounce 401 về `/login` + `queryClient.clear()`. Với chính form đăng nhập, 401 nghĩa là "sai mật khẩu" ⇒ `api.login` dùng `noAuthRedirect: true` để form tự hiện chữ, thay vì xoá cache của một phiên chưa từng tồn tại. Có test đỏ-khi-gỡ.

**AD-8 (mới) — 401 ở request dữ liệu ⇒ `clearSessionHint()`.** Trước T-36 `redirectToLogin` gọi `clearAuthToken()`. Không thay bằng hạ-dấu-hiệu thì cookie CSRF sót lại và `RequireAuth` cho vào app ở lần điều hướng sau ⇒ vòng 401 → /login. Hạ dấu hiệu giữ đúng hành vi cũ ở mô hình mới.

**AD-9 (mới) — `templates/secret.yaml` lấy secret ký cookie theo thứ tự `values.secrets` → `lookup` Secret đang sống → `randAlphaNum 64`.** Secret này ký cookie phiên: hai pod ký khác nhau ⇒ cookie của pod A bị pod B coi là giả ⇒ đăng xuất ngẫu nhiên theo load-balancing. Nên nó phải giống nhau giữa replica **và** không đổi qua `helm upgrade`. **Không có default trong git** (rules §9) — `secret.yaml` local không bắt buộc (deploy hiện tại chạy nhánh tự-sinh; giá trị không được in ra đâu cả). Placeholder `REPLACE-ME…` ⇒ `fail` tường minh.

---

## 1. Files changed

### Stage 1 — BFF server-side

| File | Mới/Sửa | Nội dung |
|---|---|---|
| `services/bff/package.json` + `package-lock.json` | sửa | +3 dep **pin exact**: `@fastify/cookie` 11.1.3, `openid-client` 6.8.8, `ioredis` 6.0.0 |
| `services/bff/src/config.ts` | sửa | +14 env (cookie/session/origin/oidc/trustProxy/timeout); fail-loud: `memory` ở production, secret < 32 ký tự, OIDC khai một nửa, issuer `http://` chưa bật cờ. 451 LOC (ngân sách 500) |
| `services/bff/src/configParse.ts` | **mới** | parser kiểu vô danh + `BffConfigError`. Tách vì `config.ts` chạm 539 LOC > 500 (§6.2) |
| `services/bff/src/session.ts` | **mới** | `BffSession`, `SessionStore`, `MemorySessionStore`, `RedisSessionStore`, TTL kép (tuyệt đối + idle), prefix `agentos:bff:sess:` |
| `services/bff/src/cookies.ts` | **mới** | **một chỗ duy nhất** dựng `Set-Cookie`: `__Host-` theo config, phiên = HttpOnly+signed+SameSite=Lax, csrf = JS-readable+SameSite=Strict |
| `services/bff/src/csrf.ts` | **mới** | double-submit + `Origin` + `Sec-Fetch-Site`, `normalizeOrigin`, `constantTimeEquals` |
| `services/bff/src/authenticate.ts` | **mới** | cổng xác thực DUY NHẤT (cookie **hoặc** bearer), sliding idle ngưỡng 60s, default DENY |
| `services/bff/src/coreClient.ts` | **mới** | cổng ra core DUY NHẤT: timeout (trừ stream), metric, `redirect:'manual'` (chống proxy mở) |
| `services/bff/src/oidc.ts` | **mới** | `openid-client` 6.8.8: discovery lazy+cache, PKCE S256, `authorizationCodeGrant`, `buildEndSessionUrl`, `safeNextPath` |
| `services/bff/src/authRoutes.ts` | **mới** | `POST /auth/login`, `POST /auth/logout`, `GET /auth/session`, `GET /auth/oidc/start`, `GET /auth/callback` |
| `services/bff/src/proxy.ts` | **mới** | `ALL /api/*` → core + Bearer server-side, denylist `/auth/login`, strip hop-by-hop + `set-cookie` của core, body **stream**, relay SSE |
| `services/bff/src/server.ts` | sửa | register `@fastify/cookie`, `trustProxy`, dựng store/core/oidc, hook `onClose`, đăng ký 2 nhóm route |
| `services/bff/src/metrics.ts` | sửa | +4 series: `core_requests_total`, `core_latency_seconds`, `session_total`, `auth_rejections_total` |
| `services/bff/test/helpers.ts` + `{authRoutes,proxy,session,csrf}.test.ts` | **mới** | 73 test |
| `services/bff/test/{config,server}.test.ts` | sửa | `toMatchObject` + 2 test secret phù du; dùng `testConfig()` chung |

### Stage 2 — FE: bỏ hoàn toàn token khỏi trình duyệt

| File | Mới/Sửa | Nội dung |
|---|---|---|
| `services/ui-v2/src/lib/authToken.ts` | sửa (viết lại) | **Không còn token.** Bỏ `AUTH_TOKEN_KEY`/`AUTH_USER_KEY`/`setAuthToken`/`clearAuthToken`. Còn: `csrfToken()` (đọc cookie `__Host-agentos_csrf` → fallback `agentos_csrf`), `hasSessionHint()`, `clearSessionHint()` (AD-6/AD-8), `locale()`, `CSRF_HEADER`, và `authToken()` là **shim trả `null`** `@deprecated` (IR-2). `LOCALE_KEY` đổi sang `agentos-v3.locale` |
| `services/ui-v2/src/lib/http.ts` | sửa | Đích **BFF**: `BFF_ROOT = /bff`, `BASE = /bff/api`. `credentials:'include'`, bỏ `Authorization`, gắn `X-CSRF-Token` cho method đổi trạng thái (`needsCsrf`), thêm `scope: "core" \| "session"` (một `call`, hai base). `redirectToLogin` hạ dấu hiệu (AD-8) |
| `services/ui-v2/src/lib/sse.ts` | sửa | Stream qua BFF, cookie + `X-CSRF-Token`, `credentials:'include'`; hợp đồng frame không đổi (BFF relay nguyên văn) |
| `services/ui-v2/src/lib/api.ts` | sửa | `login()` → `POST /bff/auth/login` (scope session, `noAuthRedirect` AD-7) trả **`User`** (không còn `LoginResponse`/`access_token`); `logout()` async, thứ tự AD-6; `me()` → `/bff/api/auth/me` + cache hồ sơ **trong RAM** (`cachedUser`) thay `localStorage`; `isAuthed()` = `hasSessionHint()` |
| `services/ui-v2/src/pages/Login.tsx` | sửa | `loginErrorMessage()` (export, có test) map bộ trạng thái của BFF → chữ **làm được**: 401 sai mật khẩu · 400 nhập đủ · 403 tải lại trang · 502/503 chờ rồi thử lại · không-ApiError → lỗi mạng. Không hiện `reason` thô ra UI |
| `services/ui-v2/src/lib/authToken.test.ts` | **mới** | 10 test: fixture XSS runtime + **cổng grep trên source** (không file `src/` nào `setItem` token, không file nào gắn `Authorization: Bearer`) + chống pass-rỗng (quét > 50 file) |
| `services/ui-v2/src/lib/apiAuth.test.ts` | **mới** | 18 test: base, `needsCsrf`, CSRF có/không, `scope`, 401/403, login/logout/me/isAuthed, thứ tự AD-6, AD-7, AD-8 |
| `services/ui-v2/src/pages/Login.test.tsx` | **mới** | 11 test: POST `/bff/auth/login` + `credentials:include` + không `Authorization`, điều hướng `?next` (replace), không token trong storage sau đăng nhập, 401/403/503 ra chữ đúng, không rò `reason`, nút mở lại được |
| `services/ui-v2/src/lib/sse.test.ts` | sửa | kỳ vọng cookie + CSRF thay bearer (test của module tôi sở hữu) |
| `services/ui-v2/src/lib/kbApi.test.ts` | sửa ⚠️ | **Ngoài danh sách file nhận ban đầu** — bắt buộc vì `BASE` đổi `/api` → `/bff/api`. Sửa đúng cách: **import `BASE` từ `http.ts`** thay vì hardcode, nên lần sau base đổi không phải sửa lại. **Chỉ file test; `kbApi.ts` không đổi một dòng.** |

### Stage 3 — helm `agentos-bff`

| File | Mới/Sửa | Nội dung |
|---|---|---|
| `infra/helm/agentos-bff/values.yaml` | sửa | `replicaCount: 2` (session ở Redis + secret từ Secret ⇒ pod nào cũng phục vụ được phiên nào); block `env` đầy đủ cho T-36 (session Redis, TTL 8h/1h idle, `COOKIE_HOST_PREFIX=true`, `COOKIE_SECURE=auto`, `TRUST_PROXY=true`, `ALLOWED_ORIGINS=""` ⇒ strict same-origin, `PUBLIC_BASE_PATH=/bff`); 4 key OIDC **để comment** (AD-1); `secrets: {}`; `networkPolicy.{infraNamespace,redisPodLabel,redisPort}` |
| `infra/helm/agentos-bff/values-local.yaml` | sửa | kind: `replicaCount: 1` |
| `infra/helm/agentos-bff/templates/deployment.yaml` | sửa | `envFrom.secretRef` (secret **không** là env literal — env literal hiện ra với bất kỳ ai `kubectl get deploy -o yaml`) |
| `infra/helm/agentos-bff/templates/secret.yaml` | **mới** | AD-9: `values.secrets` → `lookup` → `randAlphaNum 64`; `fail` nếu còn placeholder |
| `infra/helm/agentos-bff/templates/networkpolicy.yaml` | sửa | egress allowlist thêm **Redis** (`agentos-infra`, label `app: redis`, 6379) + **Keycloak** (cho PKCE khi bật). Vẫn default-deny: BFF không được là HTTP client tự do |
| `infra/helm/agentos-bff/secret.yaml.example` | **mới** | mẫu (gitignored khi copy thành `secret.yaml`), **không chứa giá trị thật** |

---

## 2. API shape (hợp đồng BFF ↔ FE)

Đường công khai = `/bff` + path (ingress strip `/bff`; route đăng ký **bare**).

| Public | Method | Auth | Body vào | Trả về |
|---|---|---|---|---|
| `/bff/auth/login` | POST | — (kiểm Origin nếu có) | `{username, password}` | 200 `{user:{username,email,name,roles,groups}}` + `Set-Cookie` ×2 · 400 · 401 `{error:'invalid_credentials'}` · 403 `{error:'forbidden',reason}` · 502/503 |
| `/bff/auth/session` | GET | cookie (tuỳ chọn) | — | 200 `{authenticated:false}` \| `{authenticated:true,user}` · 503 store lỗi |
| `/bff/auth/logout` | POST | cookie + **CSRF** | — | 204 · 200 `{end_session_url}` (phiên OIDC) · 403 `{reason}` |
| `/bff/auth/oidc/start` | GET | — | `?next=<path>` | 302 → Keycloak + cookie tx · 404 chưa cấu hình · 503 discovery lỗi |
| `/bff/auth/callback` | GET | cookie tx | `?code&state` | 302 → `next` + `Set-Cookie` ×2 · 400 `{reason}` · 502 |
| `/bff/api/*` | ALL | cookie **hoặc** `Bearer` | nguyên văn (stream) | nguyên văn của core · 401 · 403 CSRF · 404 denylist · 502 core chết · 503 store lỗi |

**Cookie thật trên cụm** (`__Host-` vì `COOKIE_HOST_PREFIX=true`):
`__Host-agentos_session` — `Path=/; HttpOnly; Secure; SameSite=Lax`, **signed**, giá trị = sid opaque. JS **không** đọc được.
`__Host-agentos_csrf` — `Path=/; Secure; SameSite=Strict`, **không** HttpOnly (double-submit cần JS đọc), không signed.

**CSRF**: request đổi trạng thái + xác thực bằng **cookie** ⇒ bắt buộc `X-CSRF-Token` = giá trị cookie csrf **và** `Origin`/`Sec-Fetch-Site` same-origin. Thiếu cả hai header nguồn ⇒ 403. Xác thực bằng **Bearer** ⇒ miễn CSRF.

**Shape FE dùng**: `isAuthed()` = **có cookie csrf hay không**. Không có "token" nào để đọc. Hồ sơ người dùng: `api.me()` (nguồn sự thật) + `api.currentUser()` (bản sao RAM, mất khi F5 — đúng ý: query `["auth","me"]` nạp lại).

---

## 3. Test count thật

```
cd services/bff && npm run check            # check:ts + lint + vitest
Test Files  7 passed (7)
      Tests  105 passed (105)
# config 17 · csrf 21 · session 12 · server 10 · proxy 18 · authRoutes 22 · contracts 5

cd services/ui-v2 && npm run check:fe        # eslint --max-warnings=0 + tsc --noEmit + tsc -p tsconfig.e2e.json
→ xanh, 0 cảnh báo

cd services/ui-v2 && npx -y -p node@20 node node_modules/.bin/vitest run
Test Files  21 passed (21)
      Tests  164 passed (164)      # trước T-36: 20 file / 150 test → +1 file, +14 test

helm lint infra/helm/agentos-bff
1 chart(s) linted, 0 chart(s) failed   # chỉ [INFO] icon is recommended

.venv/bin/python scripts/legacy_name_gate.py   # R-2b
→ 0 finding trong services/ui-v2 + services/bff
```

**Test đỏ-khi-gỡ cho từng bất biến**

*BFF:* token không ra trình duyệt (quét body + header của login/session/logout tìm `access_token`/`refresh_token`) · thuộc tính cookie (`HttpOnly`/`SameSite`/`__Host-`+`Secure`+không `Domain`) · CSRF 403 khi thiếu header / token sai / `Origin` lệch / thiếu cả hai header nguồn, GET miễn, Bearer miễn · denylist `/api/auth/login` + `/api//auth//login/` ⇒ 404 **và** core không được gọi · `Set-Cookie` của core không chuyển tiếp · SSE đủ frame + `x-accel-buffering: no` + `stream:true` (không timeout) · session fixation (đăng nhập lại ⇒ phiên cũ chết).

*FE:* fixture XSS (không JWT/bearer/`access_token` trong cookie-JS + localStorage + sessionStorage) · **cổng grep source** (không `setItem` token, không gắn `Authorization: Bearer`) + chống pass-rỗng · `BASE`/`BFF_ROOT` · CSRF gắn/không gắn theo method · `scope:"session"` không đi qua proxy · thứ tự logout AD-6 (đỏ khi đảo) · AD-7 (đỏ khi gỡ `noAuthRedirect`) · AD-8 · Login: URL + `credentials` + không `Authorization` + điều hướng `?next` + storage sạch + 401/403/503 + không rò `reason`.

**Về `legacy_name_gate`**: 3 dòng trong `authToken.{ts,test.ts}` nêu tên khoá v2 **để chặn nó** (đúng mục đích escape hatch của gate) ⇒ đã gắn `naming-ignore: <lý do>` **trên cùng dòng** (marker phải cùng dòng với token — đặt ở dòng trên không có tác dụng).

---

## 4. Deploy + E2E thật (qua ingress, không mock)

```
./scripts/deploy-fast.sh --helm bff     # helm upgrade (values/template đổi) → revision 5
./scripts/deploy-fast.sh bff            # build + kind load + rollout restart
./scripts/deploy-fast.sh ui-v2          # build + kind load + rollout restart
kubectl --context kind-agentos get pods -n agentos   # agentos-bff + agentos-ui-v2 1/1 Running, 0 restart
```

> ⚠️ **Bẫy đã gặp, ghi lại cho agent sau:** `--helm` một mình **không** đổi pod nếu Deployment spec không đổi (image tag cố định `:dev`, `pullPolicy: Never`) — helm báo "upgrade in 0s" và pod vẫn chạy **image cũ**. Phải chạy thêm `./scripts/deploy-fast.sh <svc>` (rollout restart) để pod nhận image mới. Rules §5.2 cấm "test trước khi deploy-fast"; đây là biến thể tinh vi hơn: *đã* deploy mà vẫn là image cũ.

### 4.1 curl qua ingress (`--resolve agentos.test:8443:127.0.0.1`)

| # | Kiểm | Kết quả thật |
|---|---|---|
| 1 | `GET /bff/healthz` | `{"status":"ok","service":"agentos-bff"}` |
| 2 | `GET /bff/auth/session` chưa đăng nhập | `{"authenticated":false}` |
| 3 | `POST /bff/auth/login` (finance.lead/demo, `Origin: https://agentos.test:8443`) | **200**, body chỉ có `{user:{…}}` — **không có token**; `Set-Cookie` ×2 `__Host-agentos_session(HttpOnly,Secure,SameSite=Lax)` + `__Host-agentos_csrf(Secure,SameSite=Strict)` |
| 4 | `GET /bff/api/auth/me` (cookie) | **200** + 38 `capabilities` ⇒ proxy gắn Bearer ở phía server, core chấp nhận |
| 5 | `POST /bff/auth/logout` **không** CSRF | **403** `{"error":"forbidden","reason":"csrf_token_missing"}` |
| 6 | `POST /bff/api/v2/sessions/start` **không** CSRF | **403** `csrf_token_missing` (core **không** được gọi) |
| 7 | cùng POST **có** CSRF | **422** từ core (`body.source_system` missing) ⇒ đi tới core thật, đã xác thực |
| 8 | cùng POST, CSRF đúng + `Origin: https://evil.example` | **403** `origin_mismatch` |
| 9 | `POST /bff/api/auth/login` (denylist) | **404** `{"error":"not_found","reason":"core_path_not_proxied"}` |
| 10 | `POST /bff/auth/logout` **có** CSRF | **204** + cả hai cookie `Max-Age=0`; sau đó `/bff/auth/session` → `{"authenticated":false}`, `/bff/api/auth/me` → **401** |

### 4.2 Trình duyệt thật (Chromium headless, qua ingress)

Không có `/etc/hosts` entry và brief cấm `sudo` ⇒ chạy Chromium với `--host-resolver-rules=MAP agentos.test 127.0.0.1` để vào **đúng ingress** (không port-forward, không bypass). Script tạm ở `/tmp` (đã xoá, không thuộc repo).

Kết quả: xem bảng **TL;DR** đầu file (storage sạch, chỉ cookie CSRF lộ ra JS, cookie phiên HttpOnly, 0 request `/api/*` trực tiếp), cộng:

| Kiểm trong trình duyệt | Kết quả |
|---|---|
| render `/login` → đăng nhập → URL | `/workflows` |
| `fetch('/bff/api/v2/sessions/start', POST)` **không** CSRF | **403** `csrf_token_missing` |
| cùng fetch **có** `X-CSRF-Token` đọc từ `document.cookie` | **422** từ core ⇒ CSRF double-submit hoạt động đúng trong trình duyệt thật |
| bấm Đăng xuất → URL | `/login`, `document.cookie` = **rỗng** |
| sau logout `fetch('/bff/api/auth/me')` | **401** |
| sau logout `fetch('/bff/auth/session')` | `{"authenticated":false}` |

### 4.3 Artifact đã deploy (bằng chứng mạnh nhất của "không còn token")

Tải chính bundle đang phục vụ (`/assets/index-Dq4DYLOd.js`, 515 623 byte) qua ingress rồi grep:

| Mẫu | Số lần | Ý nghĩa |
|---|---|---|
| `"/bff"` | 1 | FE gọi BFF |
| `X-CSRF-Token` | 1 | header double-submit có trong bundle |
| `credentials:"include"` | 2 | `http.call` + `streamSse` |
| khoá token v2 | **0** | không còn đường ghi token |
| `Authorization … Bearer` | **0** | không còn đường gắn bearer |

### 4.4 Chưa E2E được (và vì sao)

- **PKCE / Authorization Code**: chặn bởi **IR-4** (không có ingress Keycloak) — code có test đơn vị với OIDC service giả, chưa chạy thật.
- **SSE qua BFF trong trình duyệt**: relay có 3 test đơn vị (đủ frame, `x-accel-buffering: no`, không timeout khi `stream:true`) nhưng chưa chạy một lượt KB thật qua `/bff` vì mỗi lượt là một lần gọi LLM thật; `npm run e2e:kb` còn trỏ `PLAYWRIGHT_BASE_URL` vào port-forward `svc/agentos-ui-v2` mà nginx của ui-v2 **không** proxy `/bff` (xem **IR-6**). Ghi nợ TD bên dưới.

---

## 5. INTEGRATION REQUESTS

> Các file này **không** thuộc FILES TO WRITE của tôi. Stage integration áp.

**IR-1 — `services/ui-v2/src/lib/runtimeConfig.ts`: thêm `getBffBase()`**
Tôi đặt tạm `resolveBffBase()` trong `http.ts` (file của tôi) để không sửa file ngoài ranh giới; chỗ đúng là cạnh `getApiBase`:
```ts
/** BFF base, vd "/bff". FE KHÔNG gọi core trực tiếp nữa (ADR-0068). */
export function getBffBase(): string {
  return firstNonEmpty(appConfig().bffBase, import.meta.env.VITE_BFF_BASE, "/bff");
}
```
+ `AppConfig` thêm `bffBase?: string`, và `infra/docker/ui-entrypoint.sh` inject `bffBase` vào `window.__APP_CONFIG__`.
*(Không chặn gì hôm nay: mặc định same-origin `/bff` đã đúng trên cụm — đã verify.)*

**IR-2 — 3 file dùng `authToken()` để nhét token vào URL** (ngoài ranh giới của tôi):
- `src/components/wizard/steps/FullValidatePanel.tsx:88` — `safeV2DownloadUrl(..., authToken())`
- `src/components/wizard/RecordingReview.tsx:48` — `v2DownloadUrl(..., authToken())`
- `src/components/wizard/RecordingStudio.tsx:135` — `token=${authToken()}` fallback khi lấy ticket WS thất bại

Dưới mô hình BFF không còn token ở trình duyệt ⇒ `?t=`/`?token=` không dựng được. `authToken()` giữ làm shim **trả `null`** + `@deprecated` để 3 file này vẫn biên dịch và **không** đổi hành vi thầm lặng (link tải sẽ 401 **thấy được**, không trả dữ liệu sai). Cách dứt điểm: tải file qua `/bff/api/<path>` bằng cookie (fetch + `blob:` URL) thay `<a href>`; WS **chỉ** dùng ticket ngắn hạn (`api.recordingStreamTicket`, đã có) và bỏ nhánh fallback token.

**IR-3 — `services/ui-v2/vite.config.ts`: thêm proxy `/bff`** cho dev server (hiện chỉ proxy `/api`):
```ts
"/bff": { target: "http://localhost:8081", changeOrigin: true, rewrite: (p) => p.replace(/^\/bff/, "") },
```

**IR-4 — hạ tầng: ingress cho Keycloak** (chặn PKCE, xem AD-1). Cần host/path mà **trình duyệt** tới được (vd `https://keycloak.agentos.test:8443` hoặc `https://agentos.test:8443/auth`), rồi đặt `AGENTOS_KEYCLOAK_ISSUER` + 4 biến `AGENTOS_BFF_OIDC_*`. Chủ sở hữu: agent/stage hạ tầng.

**IR-5 — client `agentos-web` trên Keycloak**: khi bật PKCE cần `redirect_uri = https://agentos.test:8443/bff/auth/callback` và `post_logout_redirect_uri = https://agentos.test:8443/login` trong realm `agentos`.

**IR-6 (mới) — `infra/docker/ui-v2-nginx.conf`: thêm `location /bff/`** song song với `location /api/` đã có:
```nginx
location /bff/ {
    proxy_pass http://__AGENTOS_BFF_UPSTREAM__/;   # agentos-bff.agentos.svc.cluster.local:8081
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header X-Forwarded-Proto $scheme;    # BẮT BUỘC: thiếu ⇒ cookie __Host- mất Secure
    proxy_buffering off;                            # SSE
}
```
Vì sao: lane Playwright hiện tại (`playwright.config.ts`, `PLAYWRIGHT_BASE_URL=http://localhost:8088` → port-forward `svc/agentos-ui-v2`) đi **trực tiếp vào pod ui-v2**, nên `/bff/*` 404 và mọi E2E UI sau T-36 sẽ fail ở bước đăng nhập. Không chặn production (ingress đã route `/bff`), chỉ chặn lane port-forward. *(Chú ý `X-Forwarded-Proto`: qua port-forward là `http` ⇒ cookie `__Host-` sẽ bị trình duyệt loại; lane E2E nên trỏ `PLAYWRIGHT_BASE_URL=https://agentos.test:8443` + `--host-resolver-rules` như §4.2 thay vì port-forward.)*

**IR-7 (mới) — `contracts/`**: `/bff/auth/*` chưa có trong `contracts/openapi/*`. Hợp đồng ở §2 nên được đưa vào contract để FE/BFF sinh type từ một nguồn (hiện FE gõ tay `{user: User}`).

---

## 6. Nợ phát hiện (ghi ledger — §10)

| Nợ | Sev | Mô tả | Fix đề xuất |
|---|---|---|---|
| refresh token chưa dùng | **P2** | Phiên lưu `refreshToken` (đường OIDC) nhưng **chưa** có vòng refresh khi access token hết hạn trước TTL phiên; hiện phiên chết theo `sessionTtlSeconds` (8h, khớp TTL token dev của core) | thêm `refreshTokenGrant` trong `authenticate.ts` khi `accessTokenExpiresAt` gần hết |
| OIDC chưa E2E | **P2** | PKCE có test đơn vị (service giả), chưa chạy thật vì IR-4 | sau IR-4: E2E login Keycloak → cookie → `/bff/api/auth/me` → logout |
| `authToken()` shim trả null | **P2** | 3 call-site ở IR-2 mất đường xác thực cho download/WS fallback | IR-2 |
| lane e2e:kb sẽ fail sau T-36 | **P2** | port-forward vào pod ui-v2 không tới được `/bff` | IR-6 (và/hoặc trỏ lane qua ingress như §4.2) |
| SSE qua BFF chưa E2E trình duyệt | **P2** | chỉ test đơn vị relay; chưa một lượt KB thật qua `/bff` | sau IR-6, chạy `e2e:kb` qua ingress |
| `/bff/auth/*` ngoài contract | **P3** | FE gõ tay shape `{user: User}` | IR-7 |
| metric `{endpoint}` | **P3** | SDD ch.11.6 ghi `…core_latency_seconds{endpoint}`; tôi dùng `{method}` + `core_requests_total{method,status_class}` (AD-3) | nếu cần `{endpoint}`: allowlist namespace tường minh ở một hằng số |
| `?reason=expired` không hiện ở `/login` | **P3** | `http.ts::redirectToLogin` gửi `?reason=`, `Login.tsx` chỉ đọc `next` ⇒ phiên hết hạn bị bounce không giải thích. Có trước T-36, không thuộc R-31 nên **không** tự thêm (§13.1.6) | hiện một dòng ghi chú khi `reason=expired` |

## 7. Ranh giới & drift check (§13.4)

`git diff --stat` + untracked: **18 file sửa + 18 file mới**, tất cả nằm trong `services/bff/**`, `infra/helm/agentos-bff/**`, `services/ui-v2/src/lib/{authToken,http,sse,api}.ts` + test của chúng, `services/ui-v2/src/pages/Login.tsx(+test)` — khớp FILES TO WRITE, **một ngoại lệ đã nêu**: `services/ui-v2/src/lib/kbApi.test.ts` (chỉ test, bắt buộc vì `BASE` đổi; sửa theo cách import `BASE` nên không tái phát).
Không sửa: `app.py`, `permissions.py`, `contracts/**`, `migrations/**`, `nav.ts`, router FE, `docs/architecture/**`. Không commit, không push. Không chạm `frt-aix-bo` / `kind-ho-agentops` / `kind-frt-data`.
