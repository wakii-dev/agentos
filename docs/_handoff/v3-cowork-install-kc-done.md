# v3 · RAI Cowork trên máy Mac · agent `kc-ingress` — HANDOFF

> Nhiệm vụ: đóng **OQ-2** theo quyết định B 2026-10-17 — Keycloak realm `agentos` truy cập được từ
> **trình duyệt / app desktop** tại `https://agentos.test:8443/auth`, **issuer NHẤT QUÁN** cho mọi
> đường đăng nhập (PKCE của Cowork · ROPC của core `/api/auth/login` · BFF), api/worker validate
> đúng issuer đó và lấy **JWKS qua URL nội cụm**.
> Repo: `/Users/koi/Documents/workspaces/agentos` (origin đã verify → `…/aix-bo/agentos.git`) ·
> **KHÔNG commit, KHÔNG push** · không chạm `apps/**`, `scripts/cowork-*`, `docs/architecture/**`.
> Luật: `.kiro/steering/rules.md` §0 §4 §5 §6 §9 §13 · Brief `docs/_handoff/v3-chang1-wave1-brief.md`
> · Spec `docs/specs/v3-digital-workforce.html` (T-5, T-8).
> Trạng thái: **ĐANG CHẠY** — mục §9 ghi tiến độ theo từng bước.

---

## 1. Hợp đồng chốt (sau khi xong, mọi agent khác đọc mục này)

| Thứ | Giá trị |
|---|---|
| **Issuer (claim `iss` của mọi token)** | `https://agentos.test:8443/auth/realms/agentos` |
| Discovery (trình duyệt / app) | `https://agentos.test:8443/auth/realms/agentos/.well-known/openid-configuration` |
| JWKS **nội cụm** (api/worker fetch) | `http://keycloak.agentos-infra.svc.cluster.local/realms/agentos/protocol/openid-connect/certs` |
| ROPC **nội cụm** (core `/api/auth/login`) | `http://keycloak.agentos-infra.svc.cluster.local/realms/agentos/protocol/openid-connect/token` |
| Client PKCE của Cowork | `rai-cowork` · public · PKCE **S256** · redirect `http://127.0.0.1:*/callback` |
| Env app desktop | `AGENTOS_COWORK_OIDC_ISSUER=https://agentos.test:8443/auth/realms/agentos` |

**Vì sao issuer ngoài + JWKS nội cụm:** `agentos.test:8443` là hostPort của máy host → **pod không
resolve/không reach được** (ingress-nginx trong cụm chỉ nghe 80/443). Issuer chỉ là **chuỗi** phải
khớp claim `iss`; việc lấy khoá là một **URL khác** (`AGENTOS_KEYCLOAK_JWKS_URL`) nên đi đường nội
cụm. Đây đúng hình mà `services/api/auth.py` đã dựng: `decode(..., issuer=settings.keycloak_issuer)`
(dòng 275) + `PyJWKClient(settings.keycloak_jwks_url)` (dòng 261) — hai biến **tách rời**, và là
tiền lệ TD-0426 (hai thứ lệch nhau ⇒ `401 Invalid issuer` ở MỌI endpoint).

---

## 2. §13.1 — đọc trước khi viết (đã làm, kèm bằng chứng)

| Thứ | Đọc gì | Kết luận dùng được |
|---|---|---|
| Bootstrap | `infra/helm/bootstrap/install-all.sh` | Realm **render từ template bằng `envsubst`** → ConfigMap `keycloak-realm`; `KC_FRONTEND_URL` đã là biến (mặc định cũ `http://keycloak.agentos-infra.svc.cluster.local/`). ⇒ **lever có sẵn**, không mở đường mới. |
| Chart Keycloak | `infra/helm/bootstrap/values/keycloak.values.yaml` + chart `bitnami/keycloak` **25.2.0** (đã `helm pull` đọc template) | `templates/configmap-env-vars.yaml:30` `KC_PROXY_HEADERS: {{ .Values.proxyHeaders }}`; `:39` `KC_HOSTNAME` **chỉ** render khi `ingress.enabled` **và** ghép `scheme://<ingress.hostname><ingress.path>`. ⇒ không dùng được chart-ingress (host **không được** mang port `:8443`, path của ta là regex). Key `proxy:` trong values hiện tại là **chết** (KC 26 bỏ `--proxy`; pod không có `KC_PROXY` — đã verify bằng `env` trong pod). |
| Issuer thật đang chạy | `curl` in-pod `…/.well-known/openid-configuration` | `issuer = http://keycloak.agentos-infra.svc.cluster.local/realms/agentos` — sinh ra từ **realm attribute `frontendUrl`** (KC_HOSTNAME không set) ⇒ `frontendUrl` là lever đúng tầng. |
| Hợp đồng ingress | `infra/helm/agentos-api/templates/ingress.yaml` | Khuôn canonical: `path: /api(/|$)(.*)` + `rewrite-target: /$2`. Keycloak dùng **cùng khuôn** (regex + rewrite), không phát minh cách mới. |
| Core auth | `services/api/auth.py:182-205` (ROPC), `:241,:274-275` (verify), `services/api/routes_me.py:106-114` | ROPC dùng `get_keycloak_internal_url()` + client **`agentos-web`**, grant `password` ⇒ **không phụ thuộc** issuer/ingress. Verify dùng `issuer=settings.keycloak_issuer` + `audience=agentos-api`. `/me/identity` build `account_url = {issuer}/account` ⇒ issuer ngoài **sửa luôn** link account console (trước đó trỏ URL nội cụm, trình duyệt không mở được). |
| BFF | `services/bff/src/*.ts` (`grep jose\|jwtVerify\|createRemoteJWKSet` = **0 hit**) | **BFF KHÔNG validate JWT** — nó giữ token server-side rồi proxy Bearer sang core. Issuer chỉ dùng cho **OIDC discovery** (nhóm `AGENTOS_BFF_OIDC_*`, config-gated, đang TẮT). ⇒ không có gì phải cấu hình cho BFF; xem OQ-A §8. |
| Cowork (read-only) | `apps/cowork/src-tauri/src/auth.rs` | `CLIENT_ID = "rai-cowork"` (`:33`) · `ISSUER_ENV = AGENTOS_COWORK_OIDC_ISSUER` (`:37`) · redirect `http://127.0.0.1:{ephemeral}/callback` (`:260-267`) · **scope xin = `"openid profile email"`** (`:208`) — **KHÔNG** có `offline_access` · issuer buộc `https` + chặn host `.svc.cluster.local` (`:117-128`) · TLS tự ký chỉ chấp nhận host `agentos.test`. |
| Script provision có sẵn | `infra/keycloak/{seed-local-users.py,provision-rai-cowork.py}` | Khuôn: guard fail-closed (context/ns/realm + URL trong sandbox) → `PortForward` → class `KC` → `admin_token()` → upsert idempotent → `verify()` → `--dry-run/--apply`. `seed-local-users.py::ensure_unmanaged_attributes` đã làm **PUT `/admin/realms/<realm>`** ⇒ đúng cơ chế cần cho `frontendUrl`/lifespan. |
| Realm sống | admin REST (mật khẩu đọc từ `$KC_BOOTSTRAP_ADMIN_PASSWORD_FILE` trong pod, **không in**) | `rai-cowork` **đã tồn tại** (PKCE S256, redirect đúng, optional scope `offline_access`) · `agentos-web` redirect `https://agentos.test:8443/*` ✔ · `accessTokenLifespan=300` ✔ · **`ssoSessionIdleTimeout=1800` (30 phút) ✘ quá ngắn** · `ssoSessionMaxLifespan=36000` · `attributes.frontendUrl` = URL nội cụm ✘. |

### Autonomous Decisions

**AD-1 — Keycloak GIỮ context path `/` trong cụm; ingress mới expose `/auth` + rewrite.**
Hai cách đều được Keycloak 26 hỗ trợ: (a) `KC_HTTP_RELATIVE_PATH=/auth` rồi ingress route thẳng;
(b) KC ở root, proxy expose `/auth`, khai `--hostname <URL có path>`. Chọn (b) vì (a) đổi **URL nội
cụm** của mọi thứ đang chạy (`AGENTOS_KEYCLOAK_{JWKS_URL,INTERNAL_URL}` trong `values.yaml` của
api+worker, probe realm trong `install-all.sh`, 2 script provision, README) ⇒ blast radius lớn hơn
mà không đổi kết quả. Cách (b) đổi **đúng một thứ**: chuỗi issuer. Context7 xác nhận (b) là cách
chính thức: `--hostname https://my.keycloak.org:123/auth` — *"necessary when a reverse proxy exposes
Keycloak at a different context path than the root"* (`docs/guides/server/hostname.adoc`, KC 26.3.2).

**AD-2 — Lever là realm attribute `frontendUrl` (`${KC_FRONTEND_URL}` có sẵn), KHÔNG thêm `KC_HOSTNAME`.**
Đã verify trên cụm: issuer hiện tại **sinh từ `frontendUrl`** (KC_HOSTNAME không được set). Dùng
đúng lever đó = canonical path (§13.1.3), một literal, một chỗ sửa. `KC_HOSTNAME` chỉ là default cấp
server cho các realm khác (ở đây chỉ có `agentos` + `master`), nên thêm vào là **đường thứ hai** cho
cùng một giá trị ⇒ bỏ. *(Nếu E2E cho thấy trang login cần nó — vd URL static resource sai — sẽ thêm
và ghi rõ ở §9.)*

**AD-3 — `proxyHeaders: xforwarded` là BẮT BUỘC, không phải trang trí.** Không có nó Keycloak thấy
request là `http` ⇒ cookie nó set (`AUTH_SESSION_ID`, `KC_RESTART`) không có `Secure`; những cookie
Keycloak gắn `SameSite=None` sẽ bị Chrome/Safari **loại im lặng** ⇒ vòng login không bao giờ xong mà
không có lỗi nào hiện ra (đúng loại silent-wrong §0). Key `proxy: edge` cũ là no-op trên KC 26 (đã
verify pod không có `KC_PROXY`) nên được **thay**, không phải thêm.

**AD-4 — Ingress `/auth` là ALLOWLIST 3 path, KHÔNG mở cả Keycloak.**
`docker ps` cho thấy kind publish **`0.0.0.0:8443`** ⇒ cụm này nghe trên cả LAN. Mở nguyên `/auth`
sẽ đưa **admin console + admin REST API** (`/auth/admin/*`) ra LAN, trong khi admin của sandbox là
`admin/admin` (`keycloak.values.yaml`) ⇒ P0. Chỉ expose đúng thứ luồng đăng nhập cần:
`/auth/realms/*` (OIDC + trang login + account console), `/auth/resources/*` (theme/static),
`/auth/js/*` (adapter JS). Mọi path khác dưới `/auth` **không match ⇒ 404** (default DENY §6.5).
Admin REST vẫn dùng được từ trong cụm (các script tự `port-forward`).

**AD-5 — Phiên "làm việc cả ngày" phải đến từ `ssoSessionIdleTimeout`, KHÔNG từ `offline_access`.**
Sự thật đã đọc code: `auth.rs:208` xin `scope=openid profile email` — **không** `offline_access` ⇒
refresh token của Cowork là refresh **thường**, gắn với SSO session, nên nó chết theo
`ssoSessionIdleTimeout` (**đang 30 phút**). Vì `apps/**` ngoài quyền sửa của agent này (và sửa scope
là đổi hành vi app, không phải hạ tầng), lever đúng tầng là realm: idle **8h**, max **12h**.
`offline_access` vẫn giữ là optional scope của client (đã có) để app bật được sau mà không phải sửa
realm. Ghi IR-1 §7 cho chủ `apps/cowork`.

**AD-6 — Realm sống được reconcile bằng script idempotent, KHÔNG delete-and-reimport.**
`--import-realm` **chỉ chạy khi realm chưa tồn tại**; realm `agentos` đã sống 42h (có user đã seed,
client `rai-cowork` đã provision). Xoá để import lại là destructive và không idempotent (mất user,
mất client secret của 3 confidential client đang khớp với `secret.yaml` của api/worker).
⇒ thêm `infra/keycloak/provision-realm-settings.py` — **đọc desired state từ chính realm template đã
render** (một nguồn sự thật) rồi PUT phần lệch. Template vẫn được sửa để cụm mới **import ra đúng
trạng thái đó** ngay từ đầu: import-time và reconcile-time cùng một desired state, không phải hai
đường.

---

## 3. FILES TO WRITE (kế hoạch — §13.1.1)

| File | Mới/Sửa | Nội dung |
|---|---|---|
| `infra/k8s/local/keycloak-ingress.yaml` | **mới** | Ingress ns `agentos-infra`, host `agentos.test`, 3 path allowlist + `rewrite-target: /$1` |
| `infra/helm/bootstrap/values/keycloak.values.yaml` | sửa | `proxy: edge` (chết) → `proxyHeaders: xforwarded` |
| `infra/keycloak/agentos-realm.template.json` | sửa | lifespan phiên/token tường minh (AD-5) |
| `infra/keycloak/provision-realm-settings.py` | **mới** | reconcile realm sống từ template đã render (AD-6) |
| `infra/keycloak/verify-pkce-login.sh` | **mới** | exit gate: discovery + auth-code/PKCE thật + `/api/auth/me` + refresh, qua ingress |
| `infra/helm/bootstrap/install-all.sh` | sửa | `KC_FRONTEND_URL` công khai · apply ingress · chạy 2 script provision (idempotent) |
| `infra/helm/agentos-api/values-local.yaml` | sửa | `AGENTOS_KEYCLOAK_ISSUER` = issuer ngoài (JWKS/INTERNAL giữ nội cụm) |
| `infra/helm/agentos-worker/values-local.yaml` | sửa | như trên |
| `infra/keycloak/README.md` | sửa | mục `/auth` + bất biến issuer (TD-0426) |
| `docs/_handoff/v3-cowork-install-kc-done.md` | **mới** | file này |

**KHÔNG sửa:** `apps/**`, `scripts/cowork-*`, `services/**`, `contracts/**`, `docs/architecture/**`,
`infra/helm/agentos-*/values.yaml` (host local thuộc overlay, không thuộc chart — §5).

---

## 9. TIẾN ĐỘ (append-only)

- **Bước 0 (xong)** — đọc + verify hiện trạng, chốt AD-1…AD-6, viết handoff này.
- **Bước cuối (xong, 2026-10-17 08:20)** — exit gate `verify-pkce-login.py` ban đầu **ĐỎ ở `2-authorize`**: Keycloak log `error="invalid_redirect_uri", redirect_uri="http://127.0.0.1:51789/callback"`. **Gốc:** client đăng ký `http://127.0.0.1:*/callback` — Keycloak chỉ hiểu `*` ở **cuối** pattern (RedirectUtils, Context7 `/keycloak/keycloak`), nên `*` giữa URI là ký tự literal ⇒ mọi redirect thật bị từ chối. Lỗi này có từ Golden 2 (plan §2.9) nhưng không lộ vì E2E lúc đó dùng ROPC (AD-3). **Sửa một lần ở nguồn desired-state:** `http://127.0.0.1/callback` (KC bỏ port của redirect loopback trước khi so — quy tắc "installed application", RFC 8252 §7.3) trong `provision-rai-cowork.py::desired_client` + `agentos-realm.template.json`; `provision-rai-cowork.py --apply` ⇒ `verify OK`.
  - `verify-pkce-login.py` ⇒ **ALL PASS** (1-discovery · 1-endpoints · 1-pkce · 2-authorize · 2-assets · 3-login · 4-token `iss=https://agentos.test:8443/auth/realms/agentos` · 4-audience · 5-api `/api/auth/me` 200 · 6-refresh `refresh_expires_in=28800`).
  - Âm tính qua ingress: port bất kỳ `/callback` ⇒ 200 · `/callback2` ⇒ **400** · `http://evil.com/callback` ⇒ **400**. `/auth/admin/*` ⇒ trả **SPA portal** (sha256 trùng `GET /`), POST ⇒ 405 — admin Keycloak **không** lộ.
  - `provision-realm-settings.py --dry-run` ⇒ `0 change(s) pending`.
  - IR-2 của agent `update-feed` đã áp vào `install-all.sh` (bước 10b, `kc apply -n $APP_NS -f infra/k8s/local/cowork-updates.yaml`); `bash -n` OK.
  - `bash scripts/golden2-leave.sh` với issuer mới ⇒ **exit 0, 50/50 PASS** (ROPC của core ra cùng issuer ⇒ không 401).
  - **TRẠNG THÁI: DONE.**
