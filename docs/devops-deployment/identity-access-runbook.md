# Runbook — Danh tính & quyền truy cập v3 (Keycloak `ain-dev`)

> **Owner:** KhoiPD (`KhoiPD@fpt.com`) · **Version:** 1.0 · **Ngày:** 2026-10-22
> **Spec:** [`v3-identity-access-layer.html`](../specs/v3-identity-access-layer.html) (R-1 … R-7) · **Nhánh:** `feat/v3-identity-access-layer`
> **Đối tượng:** IT Keycloak (bước **IA-1 … IA-3**), B / bên AgentOS (bước **IA-4**, đọc smoke).
> **Môi trường:** host `https://ci-agentos.frt.vn` · Keycloak `https://ci-keycloak.frt.vn` · realm dùng chung **`ain-dev`**.
> **Không có secret trong tài liệu này.** Giá trị `<…>` do người chạy tự điền. Credential admin chỉ đi qua **biến môi trường hoặc stdin**, không bao giờ trên dòng lệnh, không dán vào chat/ticket.

Runbook này **thay** bước K-3 (gán client role `agentos-api` bằng tay) trong
[`ci-v3-round-4-after-mr-11-14.md`](./ci-v3-round-4-after-mr-11-14.md) và phần "Direct access
grants OFF" của checklist IT cũ [`v3-sso-login-s2-e.md`](../_handoff/v3-sso-login-s2-e.md) §S-1.

---

## 0. Đổi gì so với trước (để IT hiểu vì sao)

| Trước | Nay (sau MR của nhánh này) |
|---|---|
| User mới đăng nhập SSO được nhưng `capabilities: []`, mọi trang 403. IT phải gán client role `agentos-api` cho từng người / group (K-3). | **Quyền nền `tenant.member`** do server tự thêm cho người có **đúng một** group `/chains/<đơn vị>`: `kb.read`, `intent.route`, `intent.confirm`. Không phải role Keycloak, IT **không** tạo / gán role này. Admin mở thêm quyền trên `/admin/rbac`. |
| Client, mapper, role của v3 trên `ain-dev` làm tay theo checklist. | **`provision_ain_realm.py`** là desired state: `--plan` in diff, `--apply` ghi rồi tự kiểm lại. |
| Role v2 (`agentops-api`) phải chép tay sang v3. | **`migrate_client_roles_v2_to_v3.py`** chép **một lần** (OQ-2: v2 đóng), idempotent, chỉ thêm, không gỡ. |
| Đăng xuất phiên mật khẩu không xoá phiên Keycloak; SSO tiếp bằng người khác có thể vào nhầm người. | BFF luôn gửi `prompt=login`; logout (cả mật khẩu lẫn SSO) kết thúc phiên Keycloak; BFF giữ sổ phiên IdP (cookie `__Secure-agentos_idp_session`, TTL `AGENTOS_BFF_IDP_SSO_SESSION_MAX_SECONDS`) để khi phiên BFF hết hạn mà phiên Keycloak còn, lần đăng nhập kế tiếp kết thúc phiên cũ trước (không còn lỗi "already authenticated as different user"). |
| (lỗi CI 2026-10-22) Một tài khoản test từng đăng nhập trên trình duyệt (form Keycloak của Cowork / account console / app khác của `ain-dev`, hoặc phiên BFF mà cookie sổ đã mất) ⇒ bấm SSO vào lặng lẽ thành tài khoản test, hoặc kẹt ở "already authenticated as different user". | Trước mỗi lần SSO, BFF **dò** phiên Keycloak của trình duyệt (`prompt=none`, không UI) và kết thúc mọi phiên tìm thấy, bất kể client nào tạo; sau SSO, BFF **kiểm** `identity_provider` của người vừa đăng nhập phải đúng IdP đã bấm, sai ⇒ từ chối + đóng phiên đó, trang đăng nhập báo "Trình duyệt đang giữ phiên đăng nhập của một tài khoản khác…" (bấm lại là được). Chi tiết: mục **IA-5**. |

Thứ tự: **IA-1 → IA-2 → (IA-3 nếu cần) → IA-4**; IA-5 là thay đổi phía BFF, IT chỉ kiểm các điểm nêu ở đó. IA-2 cần IA-1 xong (role v3 phải có trên `agentos-api`).

Cả hai script nằm trong repo `infra/keycloak/`, chạy bằng Python 3.12 từ **gốc repo** (script
đọc danh sách role từ `services/api/auth.py`). Không cần thư viện ngoài (chỉ stdlib). Chi tiết
kỹ thuật: [`infra/keycloak/README.md`](../../infra/keycloak/README.md) §(c).

---

## IA-1. Đồng bộ client / role / mapper v3 trên `ain-dev` — `provision_ain_realm.py` (IT)

**Làm:**

```bash
export KC_URL=https://ci-keycloak.frt.vn            # không có dấu / ở cuối
export KC_ADMIN_USER=<admin>                        # admin-cli của realm master
read -rs KC_ADMIN_PASS && export KC_ADMIN_PASS      # gõ mật khẩu, không hiện ra màn hình
ARGS="--realm ain-dev --web-origin https://ci-agentos.frt.vn"

python3 infra/keycloak/provision_ain_realm.py $ARGS --plan    > plan-1.txt   # 1) chỉ GET
#   → gửi plan-1.txt cho M/B xem (file không chứa secret)
python3 infra/keycloak/provision_ain_realm.py $ARGS --apply   > apply.txt    # 2) ghi, rồi tự verify
python3 infra/keycloak/provision_ain_realm.py $ARGS --plan    > plan-2.txt   # 3) kiểm lại
unset KC_ADMIN_PASS
```

(Thay cho env: `printf '%s\n%s\n' "$U" "$P" | python3 … --plan` — script đọc `user\npass` từ stdin.)

**Đọc kết quả:** mỗi dòng một mục, rồi dòng tổng `summary: N create, M update, K ok, F failed`.

| Ký hiệu | Nghĩa |
|---|---|
| `+ create …` | chưa có, `--apply` sẽ tạo |
| `~ update …  [chi tiết]` | có nhưng lệch, `--apply` sẽ sửa (chỉ thêm / merge, **không** thu hẹp list ai đó đã mở rộng) |
| `= ok …` | đúng rồi |
| `(as groups)` | mapper `groups` sẵn có (kiểu v2) được tính là `chain-groups`, không tạo trùng |

Lần `--plan` đầu trên `ain-dev` dự kiến có: `+ create` các client role trên `agentos-api` (=
`VALID_ROLES − IMPLICIT_ROLES`, hiện 26 role; **không có** `tenant.member`), có thể `~ update` trên
`agentos-bff` (direct access grants, post-logout `<origin>/login`, mapper), `+ create` client
`rai-cowork` nếu chưa có, group `/chains/fptshop`, `/chains/long_chau` nếu thiếu.

**Kết quả đúng:**
- `apply.txt` kết thúc bằng `verify OK` (script tự chạy lại một lượt GET; còn mục lệch ⇒ `VERIFY FAIL`, exit ≠ 0).
- `plan-2.txt`: **mọi dòng là `= ok`**, `summary: 0 create, 0 update, … 0 failed`.

**Lưu ý:**
- **Direct access grants của `agentos-bff` nay là ON** (đăng nhập mật khẩu của Portal đi qua chính
  client này). Mục "Direct access grants OFF" trong checklist S-1 cũ **không còn áp dụng**; output
  của provisioner là chuẩn.
- **Secret `agentos-bff` không do script quản.** Client đã có trên `ain-dev` ⇒ secret giữ nguyên.
  Nếu `--apply` **tạo mới** client (`+ create client agentos-bff`), Keycloak sinh secret mới: IT
  lấy secret đó đưa vào Vault / Secret `agentos-bff-secret` key `AGENTOS_BFF_OIDC_CLIENT_SECRET`
  rồi restart bff. Lệch secret ⇒ đăng nhập lỗi `invalid_client`.
- Secret `agentos-admin` (tuỳ chọn): đặt env `KC_AGENTOS_ADMIN_SECRET` thì script so với secret
  hiện có, bằng nhau ⇒ `= ok`, khác ⇒ `~ update`. Giá trị không bao giờ được in.
- `fullScopeAllowed = true` trên `agentos-bff` / `rai-cowork` để client role của user có trong
  `resource_access["agentos-api"]` (thay mục 3 của K-3).
- An toàn: script chỉ gửi GET / POST / PUT, **không bao giờ DELETE**; realm khác `ain-dev` bị từ
  chối trước mọi lời gọi HTTP, trừ khi truyền `--allow-realm <cùng tên>`. Không đụng user.

**Nếu fail:** exit ≠ 0 kèm dòng lỗi (thiếu `KC_URL` / `--web-origin`, sai credential, `VERIFY FAIL`).
Gửi nguyên output (không có secret) cho bên AgentOS.

---

## IA-2. Chép role v2 → v3 MỘT LẦN — `migrate_client_roles_v2_to_v3.py` (IT, B duyệt)

**Vì sao:** người dùng v2 có client role trên `agentops-api`; v3 đọc `agentos-api`. B quyết (OQ-2)
v2 đóng luôn ⇒ chép **một lần** lúc cutover. Script vẫn idempotent và có dry-run.

**Làm:**

```bash
export KC_URL=https://ci-keycloak.frt.vn KC_ADMIN_USER=<admin>
read -rs KC_ADMIN_PASS && export KC_ADMIN_PASS

python3 infra/keycloak/migrate_client_roles_v2_to_v3.py --realm ain-dev --dry-run > mig-1.txt
#   → gửi mig-1.txt cho B: số đếm + mọi dòng UNKNOWN / WARNING. B duyệt rồi mới apply.
python3 infra/keycloak/migrate_client_roles_v2_to_v3.py --realm ain-dev --apply   > mig-apply.txt
python3 infra/keycloak/migrate_client_roles_v2_to_v3.py --realm ain-dev --dry-run > mig-2.txt
unset KC_ADMIN_PASS
```

**Đọc kết quả:** bảng `TYPE NAME ROLE ACTION`, mỗi dòng một phép gán (user hoặc group, kể cả
group con), rồi dòng tổng
`DRY-RUN totals: to_assign=N already=N unknown=N skipped=N` (hoặc `APPLY totals: …`).

| ACTION | Nghĩa | Việc của người đọc |
|---|---|---|
| `assign` | sẽ gán (dry-run) / đã gán (apply) role cùng tên trên `agentos-api` | — |
| `already` | đã có trên v3 | — |
| `UNKNOWN` | role v2 không có trong v3 (`VALID_ROLES − IMPLICIT_ROLES`). **Không bao giờ được gán.** | B quyết: bỏ, hoặc gán role v3 tương đương bằng tay |
| `skipped (per-user only, OQ-4)` + dòng `WARNING` | `platform.admin` đang gán **qua group**. Không chép (OQ-4: admin gán từng người để trace được). | B duyệt danh sách người trong group, IT gán `platform.admin` trực tiếp cho từng người được duyệt |
| `skipped (missing on agentos-api)` | role v3 hợp lệ nhưng chưa có trên client | chạy lại IA-1 `--apply` |

Script chỉ đọc **phép gán trực tiếp** (direct client-role mapping) của user / group, không đọc
role tổng hợp (composite / effective) — chép đúng cái đã được gán.

**Mã thoát:**

| Exit | Nghĩa |
|---|---|
| `0` | xong, không có gì bất thường |
| `2` | có `unknown > 0` (cả dry-run lẫn apply; khi apply, các role hợp lệ **vẫn được gán**, role UNKNOWN thì không) |
| `3` | một role v3 hợp lệ chưa có trên `agentos-api` ⇒ chạy IA-1 `--apply` trước |

**Kết quả đúng:** `mig-2.txt` có `to_assign=0`. Phần `unknown` / `skipped` còn lại là những dòng B
đã xem và quyết.

**An toàn:** chỉ GET và POST (thêm role-mapping), **không bao giờ gỡ** role nào; realm khác
`ain-dev` cần `--allow-realm`; `--url` / `KC_URL` bắt buộc (không có mặc định). Gỡ role trên v3
(nếu cần) làm tay trong Admin Console.

---

## IA-3. IdP công ty bắt nhập lại mật khẩu mỗi lần (chỉ khi cần) (IT)

BFF nay **luôn** gửi `prompt=login` để không vào nhầm phiên của người trước (D-4). Keycloak
chuyển tiếp yêu cầu này sang IdP công ty, nên nếu IdP `frt-identity` / `frt-identity-lc` bật
**"Pass prompt"** thì người dùng sẽ phải gõ lại mật khẩu FRT Identity ở mỗi lần đăng nhập.

**Làm (chỉ khi người dùng phản ánh điều này):** Keycloak Admin Console → realm `ain-dev` →
**Identity providers** → `frt-identity` → tab **Settings** → mục **Advanced** → tắt
**Pass prompt** → **Save**. Lặp lại cho `frt-identity-lc`.

**Kết quả đúng:** đăng xuất rồi SSO lại ⇒ Keycloak hỏi lại (đúng người), IdP công ty không bắt
nhập lại mật khẩu nếu phiên công ty còn.

---

## IA-4. Kiểm sau khi IT làm xong (B / bên AgentOS)

### Quyết định OQ-3 (B, 2026-10-22)

**Không** xin IT service account chỉ đọc trên `ain-dev`. B quyết kiểm CI bằng **tài khoản test**
có sẵn trong file credential test của CI (`.env.ci/account-login-ci`, giữ ngoài repo). Vì vậy
**hiện không có yêu cầu SA nào gửi IT**; `--plan` trên `ain-dev` vẫn do IT chạy (IA-1).
Không chép tên đăng nhập / mật khẩu từ file đó vào tài liệu, ticket, chat hay log.

### 4a. Smoke chuỗi SSO (không credential) — `scripts/sso-smoke.sh`

```bash
scripts/sso-smoke.sh https://ci-agentos.frt.vn        # mặc định 2 IdP: frt-identity, frt-identity-lc
scripts/sso-smoke.sh https://ci-agentos.frt.vn --idp frt-identity   # chỉ một IdP
```

Script đi theo từng redirect, **không** gửi credential, cookie người dùng hay header auth; không
in query string (có `state`, `nonce`, `code_challenge`) và không in `Set-Cookie`.

Mỗi dòng: `IDP · HOP · host+path · HTTP status · host của Location`. Các hop:

| HOP | URL | Đúng khi |
|---|---|---|
| `bff-start` | `<host>/bff/auth/oidc/start?idp=<alias>` | `302` về host Keycloak |
| `keycloak-auth` | `<keycloak>/realms/ain-dev/protocol/openid-connect/auth` | `302`/`303` sang broker |
| `broker` | `<keycloak>/realms/ain-dev/broker/<alias>/login` | `302`/`303` sang IdP công ty |
| `idp-login` | mọi hop sau broker | chuỗi kết thúc ở trang đăng nhập IdP công ty, `200` |

**Mã thoát:** `0` mọi IdP tới được trang đăng nhập công ty · `1` một chuỗi gãy, stderr có
`FAIL [<idp>] <hop>: <lý do>` · `2` sai cách gọi.

Gãy ở hop nào thì xem ở đâu:
- `bff-start` (4xx/5xx, không có Location): BFF chưa cấu hình OIDC / IdP alias chưa seed
  (`AGENTOS_KEYCLOAK_IDP_ALIASES`) — phía DevOps / `env.ci`.
- `keycloak-auth` hoặc trang lỗi Keycloak ("We are sorry"): redirect URI `agentos-bff` sai ⇒ chạy
  lại IA-1.
- `broker`: alias IdP không tồn tại / bị tắt trên `ain-dev` (IT).
- `idp-login` (lỗi, hoặc dừng `2xx` trước IdP công ty): cấu hình IdP `frt-identity*` (IT).

### 4b. Đăng nhập thật bằng tài khoản test, xem `/auth/me`

1. Mở `https://ci-agentos.frt.vn/login`, đăng nhập bằng một tài khoản test (OQ-3) **chưa có role
   ứng dụng nào** (chỉ có group `/chains/<đơn vị>`).
2. Cùng trình duyệt, mở `https://ci-agentos.frt.vn/bff/api/auth/me`.
3. **Kết quả đúng:** `roles` có `tenant.member`; `capabilities` có `kb.read` (và `intent.route`,
   `intent.confirm`); vào `/kb-chat` hỏi được và nhận câu trả lời.
4. Mở `/kb-admin` ⇒ thấy khung **"Chưa có quyền"** với câu "Tài khoản chưa có quyền dùng chức năng
   này — liên hệ quản trị" (không phải toast 403).
5. Tài khoản có **0 hoặc ≥ 2** group `/chains/*` ⇒ trang đăng nhập báo "Tài khoản chưa được gán đơn
   vị" (thiết kế cố ý, không có quyền nền). IT sửa group của user đó.
6. Đăng xuất, đăng nhập lại bằng tài khoản test khác ⇒ Portal hiện đúng người thứ hai.

Không chụp màn hình / dán JSON `/auth/me` có token. Chỉ ghi `roles` và `capabilities` vào báo cáo.

---

## IA-5. SSO không còn tái dùng phiên Keycloak của tài khoản khác (BFF, 2026-10-22)

**Đổi gì (chỉ BFF, không đổi realm, không biến env mới).** Spec D-4 sửa đổi; code
`services/bff/src/ssoProbe.ts` + `oidcRoutes.ts`.

1. **Dò trước SSO.** `/bff/auth/oidc/start?idp=<alias>` (sau bước dọn sổ phiên cũ) đưa trình duyệt
   qua `…/protocol/openid-connect/auth?prompt=none` của client `agentos-bff` (không
   `kc_idp_hint`, cùng redirect URI `/bff/auth/callback`). Keycloak trả `code` nếu trình duyệt còn
   phiên (của bất kỳ ai, bất kỳ client nào) ⇒ BFF đổi token rồi **kết thúc user session đó
   back-channel**, không tạo phiên Portal; trả `login_required` nếu không có phiên. Sau đó mới tới
   SSO thật (`kc_idp_hint` + `prompt=login`). Lỗi khi dò chỉ log + metric, không chặn đăng nhập.
2. **Kiểm IdP sau SSO.** `/auth/me.identity_provider` phải bằng alias người dùng đã bấm. Khác ⇒
   không phiên, kết thúc phiên Keycloak đó, tự thử lại **một** lần từ bước 1; lệch lần hai ⇒
   về `/login?error=sso_identity_mismatch`.
   **Vắng** claim ⇒ cho qua nhưng đếm `idp_unverified` (xem dưới).

**IT phải đảm bảo trên `ain-dev` (IA-1 đã bao gồm — kiểm lại):**

- Client `agentos-bff` có mapper **`identity-provider`** (User Session Note `identity_provider`
  → claim `identity_provider`, *Add to access token* = ON). Thiếu mapper ⇒ bước 2 không kiểm được
  (chỉ đếm `idp_unverified`), `/auth/me.identity_provider` = `null`. `provision_ain_realm.py --plan`
  báo thiếu mapper này như mọi mapper khác của `HUMAN_MAPPER_NAMES`.
- **Authentication → Browser flow** của realm là flow `browser` chuẩn (hoặc bản sao giữ Cookie /
  Identity Provider Redirector / Forms là ALTERNATIVE, không authenticator tuỳ biến), và
  **Clients → `agentos-bff` → Advanced → Authentication flow overrides → Browser flow** để trống
  (hoặc flow chuẩn). Flow tuỳ biến thành công trên cookie bất chấp `prompt` là đường của lỗi gốc;
  lượt dò vẫn dọn được phiên, nhưng cần biết.
- Phiên bản: `ain-dev` chạy Keycloak **24.0.5**, kind chạy **26.3.3** (TD-1017). Ma trận
  `services/bff/test-kc/kc-version-matrix.sh` (chạy tay, container rời) cho thấy hai bản xử lý
  `prompt=login` + `kc_idp_hint` và chuỗi dò giống nhau với flow chuẩn.
- `agentos-bff` không bật *Consent required* (nếu bật, lượt dò nhận `consent_required` — không
  lỗi, nhưng không dọn được phiên cũ).

**Đọc metric** (Prometheus của BFF, `/metrics` cổng `http` của pod `agentos-bff`):

| Series | Đúng khi | Bất thường ⇒ làm gì |
|---|---|---|
| `agentos_bff_sso_guard_total{stage="probe",result="no_session"}` | tăng theo số lần bấm SSO trên trình duyệt sạch | — |
| `agentos_bff_sso_guard_total{stage="probe",result="session_ended"}` | tăng khi trình duyệt còn phiên Keycloak cũ (Cowork, account console, sổ mất) — mỗi lần là một lỗi CI cũ đã được chặn | — |
| `agentos_bff_sso_guard_total{stage="probe",result="exchange_failed"\|"idp_error"}` | ≈ 0 | Xem log BFF "lượt dò…"; thường là secret/redirect URI của `agentos-bff` sai (IA-1) hoặc Keycloak lỗi. Đăng nhập vẫn chạy, nhưng phiên cũ có thể còn |
| `agentos_bff_sso_guard_total{stage="probe",result="end_failed"}` | 0 | Lượt dò tìm thấy phiên cũ nhưng back-channel logout không thành ⇒ phiên cũ CÒN (SSO kế tiếp có thể kẹt hoặc lệch IdP); xem cặp với `agentos_bff_idp_logout_total{reason="sso_probe",result!="ended"}` và log "back-channel logout Keycloak thất bại" |
| `agentos_bff_sso_guard_total{stage="verify",result="verified"}` | ≈ số SSO thành công | — |
| `agentos_bff_sso_guard_total{stage="verify",result="idp_unverified"}` | **0** | > 0 ⇒ `agentos-bff` thiếu mapper `identity-provider` trên `ain-dev` ⇒ chạy lại IA-1 (TD-1014: sau đó đổi sang fail-closed) |
| `agentos_bff_sso_guard_total{stage="verify",result="mismatch_retry"}` | 0 | > 0 ⇒ lệch lần đầu, đã tự thử lại; xem cặp với `mismatch` |
| `agentos_bff_sso_guard_total{stage="verify",result="mismatch"}` | 0 | > 0 ⇒ Keycloak trả về người không đến từ IdP đã bấm — kiểm Browser flow / override ở trên; người dùng đã thấy câu "bấm lại" |
| `agentos_bff_idp_logout_total{reason="sso_probe"\|"sso_mismatch",result!="ended"}` | 0 | Back-channel logout lỗi (`http_error`/`unavailable`) ⇒ phiên cũ có thể còn; xem log "back-channel logout Keycloak thất bại" |

**Smoke:** `scripts/sso-smoke.sh` dùng cookie jar nên vẫn đi hết chuỗi; mỗi IdP nay có thêm hai hop
trước broker (Keycloak `prompt=none` → `<host>/bff/auth/callback`), cả hai hiện dưới tên
`keycloak-auth` với `302`.

---

## Rollback

| Bước | Cách quay lại |
|---|---|
| IA-1 | Script không xoá gì. Một mục sai ⇒ sửa tay trong Admin Console (mục đó sẽ hiện `~ update` ở lần `--plan` sau). |
| IA-2 | Role đã thêm trên `agentos-api` gỡ tay (Users / Groups → Role mapping → Unassign). Không ảnh hưởng `agentops-api`. |
| IA-3 | Bật lại "Pass prompt" trên IdP. |
| Quyền nền | Admin bỏ `tenant.member` khỏi quyền trên `/admin/rbac` (DB là nguồn chính, có audit). Không cần deploy. |

## Liên quan

- Checklist UAT/PROD: [`production-readiness-checklist.md`](./production-readiness-checklist.md) §11 IAM.
- Runbook CI vòng 4 (K-1, K-2; K-3 superseded): [`ci-v3-round-4-after-mr-11-14.md`](./ci-v3-round-4-after-mr-11-14.md).
- Môi trường v3: [`agentos-v3-environment.md`](./agentos-v3-environment.md).
- Script: [`provision_ain_realm.py`](../../infra/keycloak/provision_ain_realm.py), [`migrate_client_roles_v2_to_v3.py`](../../infra/keycloak/migrate_client_roles_v2_to_v3.py), [`sso-smoke.sh`](../../scripts/sso-smoke.sh).
- Hướng dẫn người dùng (khung "chưa có quyền"): [`user-guide.html`](../guide/user-guide.html#login-no-permission).
