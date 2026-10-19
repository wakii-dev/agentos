# TD-0424 — seed user mẫu LOCAL cho realm `agentos` (clone roster v2) — DONE

> B duyệt 2026-10-15 (**clone** danh sách user demo của v2, **KHÔNG** dùng chung Keycloak v2) · M: agent infra · A/B: KhoiPD@fpt.com
> Repo `/Users/koi/Documents/workspaces/agentos` · cluster `kind-agentos` · **chưa commit** (theo chỉ thị)
> Chặng sau đọc **§4 (hai lỗi thật)** và **§7 (việc còn mở — TD-0426 chặn mọi E2E auth khi redeploy `--helm api`)** trước khi code.

## 0. Một dòng

Realm `agentos` đã có **7 user người-thật** (password `demo`) clone từ `infra/keycloak/realm-export.json`,
seed **idempotent** bằng `infra/keycloak/seed-local-users.py` (bước **7b** của `install-all.sh`):
chạy 2 lần → `7 created` rồi `0 created / 7 updated`, `verify OK` cả hai lần, exit 0;
đăng nhập **thật** qua ingress `POST https://agentos.test:8443/api/auth/login` → **200**, token RS256 mang
`chain='fptshop'` + `departments` (ở user có), **không** có `worker_id`; `GET /api/auth/me` → **200** (35 capability).
Cluster v2 `ho-agentops` không bị chạm.

## 1. Quyết định & phạm vi

| | Chọn | Vì sao |
|---|---|---|
| Nguồn user | `infra/keycloak/realm-export.json` (export local **v2** trong repo này) | B chốt *clone*; không bịa dữ liệu. 7 user người + 1 service-account (bị **skip**). |
| Nơi seed | **Script Admin REST** mới, KHÔNG `users:` trong realm template | Template cũng là artifact **PROD** (`provision-keycloak.sh` upsert vào Keycloak công ty) ⇒ nhúng password dev là rò sang prod. Và `--import-realm` chỉ chạy ở lần boot **đầu** ⇒ user trong realm file sẽ drift trên cluster sống (đúng kiểu lỗi TD-0211). Upsert reconcile mọi lần chạy. |
| Ánh xạ tên v3 | qua `contracts/naming-map.json` | Hôm nay map **không** rename role nào và **không** rename attribute nào (chỉ `agent_id → worker_id` ở `jwt_claims` + các `identifiers` họ `agent_*`) ⇒ roster giữ nguyên, log in `renames applied: none`. Code đường map vẫn có để rename sau này **tự áp**, không drift. |
| `worker_id` | **từ chối** trên user người | `services/api/auth.py::_principal_kind` xếp token có claim đó là **service** principal ⇒ người thật mang attribute này sẽ bị phân loại sai. Script drop + verify assert không có. |
| `AGENTOS_DEV_AUTH` | giữ **0** | Dev-auth trên cluster prod-like = P0 security. Token trong §3 là token Keycloak RS256 verify bằng JWKS. |

**Không làm (đúng phạm vi):** không sửa `realm-export.json` / `agentos-realm.template.json` / `provision-keycloak.sh`
(chỉ đọc); không thêm user nào ngoài nguồn; không thêm `departments` cho user mà nguồn không có; không chạm
`services/**`; không chạm cluster v2 (chỉ `get pods` để chứng minh nó còn sống).

## 2. File đã viết (đúng danh sách được phép)

| File | Nội dung |
|---|---|
| `infra/keycloak/seed-local-users.py` | **mới** — 500 LOC (đúng budget 500), stdlib-only, chạy được bằng `python3` hệ thống (3.9.6) và venv (3.12); `ruff` sạch |
| `infra/helm/bootstrap/install-all.sh` | **+1 bước 7b** (sau "Wait for Keycloak realm", trước build image) gọi seeder với `--context/--namespace/--realm` tường minh |
| `infra/keycloak/README.md` | **+§(a-v3)** — bảng artifact cập nhật, cách chạy, guard, "humans only", **2 gotcha**, cách đăng nhập qua ingress |
| `docs/techdebt/TECHDEBT.md` | TD-0424 → **Done + evidence**; thêm **TD-0425** (P1) + **TD-0426** (P1) |
| `docs/_handoff/v3-digital-workforce-stage-0f-seed-users-done.md` | handoff này |

`git status` của chặng này chỉ gồm 5 file trên — các file khác đang đổi trong working tree
(`docs/architecture/**`, `services/runtime/migrations/_apply_guard.py`, `audit_core_fk.py`,
`services/tests/contract/test_phase4_postgres.py`) là **của người/agent khác**, không phải chặng 0f.
Cũng phát hiện một `kubectl port-forward` lạ đang giữ cổng **5433** ⇒ chặng này dùng **5466** để không đụng.

## 3. EXIT GATE — output thật

### 3.1 Seed ×2 — idempotent (chạy từ trạng thái sạch: `policy=None`, `users=0`)

```
############### RUN 1 ###############
[seed-local-users] guard OK — context=kind-agentos cluster=kind-agentos ns=agentos-infra realm=agentos
[seed-local-users] skip service-account-agentos-admin (service principal — Keycloak owns it)
[seed-local-users] source infra/keycloak/realm-export.json -> 7 human user(s); naming-map renames applied: none
[seed-local-users] port-forward svc/keycloak -n agentos-infra -> http://127.0.0.1:65293
[seed-local-users] admin credential: user=admin, password from cluster Secret agentos-infra/keycloak (value not printed)
[seed-local-users] realm agentos: 29 roles, 26 groups
[seed-local-users] user-profile unmanagedAttributePolicy None -> ENABLED (chain/departments now persist)
[seed-local-users]   create finance.lead         roles=finance.operator,finance.tax_lead(+2) groups=finance.operator,finance.tax_lead
[seed-local-users]   create finance.approver     roles=finance.approver(+1) groups=finance.approver
[seed-local-users]   create finance.auditor      roles=finance.auditor(+1) groups=finance.auditor
[seed-local-users]   create admin.platform       roles=platform.admin(+1) groups=platform.admin
[seed-local-users]   create workflow.publisher   roles=workflow.publish(+1) groups=workflow.publish
[seed-local-users]   create builder.finance      roles=builder.finance,workflow.publish(+2) groups=builder.finance,workflow.publish
[seed-local-users]   create builder.tax          roles=builder.tax,workflow.publish(+2) groups=builder.tax,workflow.publish
[seed-local-users] verify OK — 7 users, roles+groups+attributes match the source, no worker_id/worker-id attribute
[seed-local-users] DONE — 7 created, 0 updated (re-run updates, never duplicates).          exit=0

############### RUN 2 ###############
[seed-local-users] user-profile unmanagedAttributePolicy already ENABLED
[seed-local-users]   update finance.lead  …(+0)   … (7 user, tất cả +0 role)
[seed-local-users] verify OK — 7 users, roles+groups+attributes match the source, no worker_id/worker-id attribute
[seed-local-users] DONE — 0 created, 7 updated (re-run updates, never duplicates).          exit=0
```

Không nhân đôi (đọc lại realm):

```
realm agentos users = 7
usernames = ['admin.platform','builder.finance','builder.tax','finance.approver',
             'finance.auditor','finance.lead','workflow.publisher']
duplicates = NONE
```

### 3.2 Password-grant qua ingress + decode claim

```
POST https://agentos.test:8443/api/auth/login  finance.lead/demo   -> HTTP 200
  alg=RS256  azp=agentos-web  aud=['agentos-api','account']
  iss=http://keycloak.agentos-infra.svc.cluster.local/realms/agentos
  chain (tenant) = 'fptshop'        <- tenant claim CÓ
  departments    = None             (nguồn không khai cho user này — xem §5.1)
  worker_id      = None             <- KHÔNG có, đúng yêu cầu
  realm roles    = ['finance.operator','finance.tax_lead']

POST …/api/auth/login  finance.approver/demo  -> HTTP 200
  chain='fptshop'  departments=['DEMO-ICT']   <- mapper departments chứng minh end-to-end
  worker_id=None
```

`curl -sk --resolve agentos.test:8443:127.0.0.1`; client public của portal = **`agentos-web`**
(API proxy ROPC trong `auth.login()` khi `AGENTOS_DEV_AUTH=0`). Keycloak **không** có ingress trong cluster này
⇒ đường password-grant qua ingress chính là `POST /api/auth/login`.

### 3.3 Endpoint cần auth qua ingress

```
GET /api/auth/me       -> HTTP 200   username=finance.lead roles=5 capabilities=35
GET /api/me/identity   -> HTTP 200   {"provider":"keycloak","account_url":"…/realms/agentos/account"}
GET /api/auth/me (không token)      -> HTTP 401
GET /api/auth/me (token rác)        -> HTTP 401
POST /api/auth/login (sai password) -> HTTP 401
```

### 3.4 GUARD — 7/7 vector ngoài sandbox bị từ chối (exit 1), chưa ghi gì

```
--context kind-ho-agentops    ✗ refusing: context='kind-ho-agentops' contains 'agentops' (AgentOS v2 is live…)
--namespace ho-agentops-infra ✗ refusing: namespace='ho-agentops-infra' contains 'agentops' …
--realm ho-agentops           ✗ refusing: realm='ho-agentops' contains 'agentops' …
--context docker-desktop      ✗ refusing: kube context must be 'kind-agentos', got 'docker-desktop'
--url http://127.0.0.1:18080  ✗ refusing: --url host '127.0.0.1' is not in the sandbox. Allowed: agentos.test
                                 or *.agentos-infra.svc.cluster.local. Omit --url to use this script's own port-forward…
--url https://keycloak.company.com                       ✗ refusing: … not in the sandbox …
--url http://keycloak.ho-agentops-infra.svc.cluster.local ✗ refusing: … contains 'agentops' (v2)
(không --dry-run/--apply)     ✗ use --dry-run or --apply
```

Loopback **chỉ** tin khi chính script mở tunnel (sau khi context+cluster đã qua guard) — `--url` loopback do người
truyền thì **từ chối**, vì tunnel mình không mở thì không verify được nó đi đâu.

### 3.5 Không in password admin (test bằng sentinel)

Password admin thật là đúng chữ `admin` nên grep thẳng bị dương tính giả (`user=admin`, `agentos-admin`,
`admin.platform`). Test lại bằng sentinel duy nhất, trên **cả** đường lỗi (nơi secret thường rò qua body lỗi):

```
KC_ADMIN_PASS='Zq7-SENTINEL-…' → exit 1, số lần sentinel xuất hiện trong stdout+stderr = 0
--password 'Zq9-SEED-SENTINEL-…' → exit 0, số lần xuất hiện = 0
không có chuỗi 'Bearer <token>' / JWT nào trong output
chỉ in: "admin credential: user=admin, password from cluster Secret agentos-infra/keycloak (value not printed)"
```

### 3.6 Cổng của repo

```
wc -l infra/keycloak/seed-local-users.py            → 500   (budget 500, không có baseline legacy)
ruff check infra/keycloak/seed-local-users.py       → All checks passed!
python3 -m py_compile (3.9.6 hệ thống) + venv 3.12  → OK cả hai  (stdlib-only, không cần venv)
grep os.environ.get|os.getenv không có guardrail-ignore → 0 dòng   (§6.3)
bash -n infra/helm/bootstrap/install-all.sh         → OK   (diff thuần thêm: 0 dòng bị xoá, bước 1→11 còn nguyên)
secret-scan.sh <5 file đã đổi>                      → BLOCK=0  WARN=0  INFO=2  CLEAN
pytest test_rbac_role_reconciliation + test_auth_chain_roles → 26 passed
không rò process: chạy bản lỗi (realm không tồn tại) → exit 1, số `kubectl port-forward` before=0 after=0
```

Self-review bắt thêm 2 lỗi của chính chặng này, đã sửa trước khi giao: (a) marker `# guardrail-ignore` đặt ở
**dòng comment phía trên** thay vì **cùng dòng** với `os.environ.get` ⇒ hook `lint-guardrails.sh --staged` sẽ
BLOCK commit (hook grep dòng khớp rồi loại dòng có marker); (b) `wait_ready` lỗi thì `kubectl port-forward` **rò
process** vì `__enter__` nằm ngoài `try/finally` — đúng loại rác vừa gặp thật (một port-forward lạ đang giữ cổng
5433). Cả hai đã sửa + có test ở trên.

## 4. 🔴 Hai lỗi THẬT verify bắt được (không phải vá triệu chứng)

### 4.1 [P1 → TD-0425] `chain`/`departments` bị Keycloak 26 **âm thầm drop**

* **Triệu chứng (đo được):** run 1 tạo 7 user thành công rồi `verify FAILED` **8 dòng** — `finance.lead: attribute chain = None, expected ['fptshop']` … cho cả 7 user + `departments` của `finance.approver`. Script exit 1.
* **Thu đủ mẫu:** 100% user, cả 2 attribute → **một nhóm, một nguyên nhân**, không vá lẻ.
* **Gốc (đúng tầng):** cả hai realm file khai policy ở **`realm.attributes["kc.user.profile.config"]`**, nhưng Keycloak 26 đọc user profile từ **component `declarative-user-profile`**. Bằng chứng trực tiếp: `GET /admin/realms/agentos` **có** `kc.user.profile.config`, nhưng `GET /admin/realms/agentos/users/profile` trả `keys=['attributes','groups']`, **không** có `unmanagedAttributePolicy` ⇒ policy hiệu lực = `DISABLED` (default) ⇒ unmanaged attribute bị bỏ im lặng. Server `26.3.3` (`bitnamilegacy/keycloak:26.3.3-debian-12-r0`).
* **Hệ quả nếu để lọt:** token không có claim `chain` ⇒ `auth.tenant_of()` 403 `NO_TENANT` **mọi request** (tenant là biên cách ly cứng) — tức "seed xong" nhưng không ai dùng được.
* **Sửa một lần, ở đúng tầng:** `ensure_unmanaged_attributes()` reconcile qua **canonical Admin REST** `GET`/`PUT /admin/realms/{realm}/users/profile` (Context7 `/keycloak/keycloak` 26.x — `UserProfileResource` GET/PUT UPConfig, `UPConfig.unmanagedAttributePolicy ∈ {ENABLED, ADMIN_VIEW, ADMIN_EDIT}`), giữ nguyên định nghĩa attribute/group đang có, **idempotent**, **fail-loud** nếu PUT xong vẫn không đúng. Chạy **trước** mọi ghi user (precondition, không phải vá sau).
* **Đỏ-khi-gỡ (đã chứng minh trên hệ thống thật):** đưa realm về đúng trạng thái hỏng (`PUT /users/profile` bỏ hẳn field → `policy = None`) + xoá 7 user → chạy lại ⇒ log `unmanagedAttributePolicy None -> ENABLED` rồi `verify OK`. Trước khi có bản sửa, cùng trạng thái đó cho `verify FAILED` + exit 1.
* **Ghi chú API:** `DISABLED` **không** phải giá trị ghi được — `PUT` trả `400 {"error":"unknown_error","error_description":"Cannot parse the JSON"}`; "disabled" = thiếu hẳn field.
* **Còn mở:** đường **PROD** (`provision-keycloak.sh`) upsert đúng JSON đó và không chạm `/users/profile` ⇒ cùng lỗi. Ngoài phạm vi file của chặng này → **TD-0425**.

### 4.2 [P1 → TD-0426] `Invalid issuer` ⇒ 401 ở **mọi** endpoint cần auth

* **Triệu chứng:** token ROPC **200** nhưng `GET /api/auth/me` → `401 {"detail":"invalid token: Invalid issuer"}`; `/api/me/identity`, `/api/inbox` cũng 401.
* **Gốc — hợp đồng 3 phía lệch nhau trên `HEAD`** (đọc **cả ba**, không đoán):

  | Phía | Giá trị | |
  |---|---|---|
  | `infra/helm/agentos-api/values.yaml:92` | `http://keycloak.test/realms/agentos` | ← **lệch** (chuỗi kế thừa v2) |
  | `infra/helm/agentos-worker/values.yaml:61` | `http://keycloak.agentos-infra.svc.cluster.local/realms/agentos` | khớp realm |
  | `install-all.sh:100` `KC_FRONTEND_URL` | `http://keycloak.$INFRA_NS.svc.cluster.local/` → realm phát `iss` này | khớp worker |

  ⇒ **api là phía duy nhất lệch**. Không ai thấy vì chặng 0d **chưa đăng nhập được** (chính là TD-0424): `/api/healthz` + `/` 200 không chạm đường verify JWT.
* **Pre-existing, không do chặng này:** `git diff` của `infra/helm/agentos-api/`, `infra/helm/agentos-worker/`, `infra/helm/bootstrap/`, realm template đều **rỗng** ở thời điểm phát hiện (chỉ có file mới `seed-local-users.py`).
* **Sửa đúng = 1 dòng `agentos-api/values.yaml:92`** cho khớp realm + worker. File đó **ngoài** danh sách file được phép sửa của chặng này ⇒ **không tự sửa**, ghi ledger cho B/MR sau.
* **Live-patch tạm để mở cổng verify** (đã ghi §7 + TD-0426, **sẽ bị revert** khi `deploy-fast.sh --helm api`):
  ```bash
  kubectl --context kind-agentos patch cm agentos-api-config -n agentos --type merge \
    -p '{"data":{"AGENTOS_KEYCLOAK_ISSUER":"http://keycloak.agentos-infra.svc.cluster.local/realms/agentos"}}'
  kubectl --context kind-agentos rollout restart deploy/agentos-api -n agentos
  ```
  Đã verify không có `env:` literal nào trên Deployment override key này (`direct env names: none`, §5.10).

## 5. Quyết định đáng soi

### 5.1 `departments` chỉ có ở `finance.approver` — **không** thêm cho user khác

Nguồn v2 khai `departments: ["DEMO-ICT"]` cho **đúng một** user. Clone = clone: thêm `departments` cho 6 user còn
lại là **bịa dữ liệu**. Nên claim `departments` được chứng minh end-to-end bằng chính user có nó (§3.2); với
`finance.lead` thì `departments=None` là **đúng nguồn**, không phải lỗi mapper. Muốn mọi user có departments ⇒
đó là thay đổi **dữ liệu nguồn**, cần B chốt (ghi thành OQ, chưa làm).

### 5.2 Transport mặc định = port-forward **script tự mở**, không phải URL người truyền

Keycloak không có ingress trong cluster này. Script tự `kubectl --context kind-agentos port-forward -n agentos-infra
svc/keycloak <free-port>:80`, poll `/realms/<realm>` tới 200 mới chạy (fail-loud nếu tunnel chết, in stderr của
kubectl). Loopback đáng tin **vì** chính nó mở sau khi guard đã validate context+cluster — nên `--url` loopback do
người truyền bị **từ chối** (§3.4). `--url` chỉ nhận host trong sandbox.

### 5.3 `emailVerified: true` + `requiredActions: []` (lệch nhẹ so với nguồn, có chủ đích)

Nguồn không khai hai field này. Kind không có SMTP: email chưa verify sẽ chặn login ngay khi realm bật
`VERIFY_EMAIL`, và một required-action treo làm ROPC trả `invalid_grant` (đúng lớp lỗi TD-0211). Đặt tường minh để
tài khoản E2E luôn đăng nhập được. Ghi ở đây vì đây là **2 field duy nhất** không lấy từ nguồn.

### 5.4 Fail-loud chỗ dễ degrade im lặng

* role/group khai trong nguồn mà realm **chưa có** ⇒ **abort**, không bỏ qua (bỏ qua = seed ra account thiếu quyền, lỗi nổ ở chỗ khác, xa nguyên nhân).
* user nguồn thiếu `firstName`/`lastName` ⇒ **abort** kèm hướng sửa nguồn, không tạo account không đăng nhập được.
* `verify()` cuối: đọc lại từng user (enabled · firstName/lastName · từng attribute đúng giá trị · từng realm role đã map · từng group đã join · **không** có `worker_id`) **và** assert tổng số user == đúng số spec (bắt account rác / nhân đôi). Lệch bất kỳ ⇒ exit ≠ 0.
* bước 7b trong `install-all.sh` **không** `|| true`: bootstrap "thành công" mà realm không đăng nhập được chính là lỗi TD-0424.

### 5.5 Hợp đồng ở biên — đã đọc **cả hai** phía

| Biên | Một phía | Phía kia | Kết quả |
|---|---|---|---|
| attribute `chain` → claim `chain` | user attribute do seeder ghi | mapper `chain-tenant` (`agentos-realm.template.json`) + `auth.py::_derive_chain` | ✅ `chain='fptshop'` trong token thật |
| attribute `departments` → claim | seeder (chỉ user nguồn có) | mapper `departments` multivalued + `auth.py::_extract_departments` | ✅ `['DEMO-ICT']` |
| `worker_id` | seeder **drop** | mapper `worker-id` chỉ trên `agentos-runtime*`; `auth.py::_principal_kind` | ✅ absent ⇒ vẫn là `kind=human` |
| realm role ↔ `VALID_ROLES` | role nguồn | `auth.py::VALID_ROLES` + `test_rbac_role_reconciliation.py` | ✅ 26 passed, không đổi realm file |
| `iss` realm ↔ `AGENTOS_KEYCLOAK_ISSUER` | realm `frontendUrl` (bootstrap) | chart api **vs** chart worker | ❌ **lệch** → §4.2 / TD-0426 |
| policy user-profile ↔ ghi attribute | `realm.attributes` (2 realm file) | component `declarative-user-profile` (KC 26) | ❌ **không hiệu lực** → §4.1 / TD-0425 |

## 6. Lệnh cho chặng sau

```bash
# seed lại (idempotent) — tự mở port-forward, tự lấy admin password từ Secret
python3 infra/keycloak/seed-local-users.py --dry-run     # xem kế hoạch, không ghi
python3 infra/keycloak/seed-local-users.py --apply

# hoặc cả bootstrap (bước 7b nằm sau "Wait for Keycloak realm")
bash infra/helm/bootstrap/install-all.sh

# đăng nhập + gọi endpoint cần auth (KHÔNG sudo, KHÔNG sửa /etc/hosts)
R="--resolve agentos.test:8443:127.0.0.1"
T=$(curl -sk $R -X POST https://agentos.test:8443/api/auth/login \
      -H 'Content-Type: application/json' \
      -d '{"username":"finance.lead","password":"demo"}' | python3 -c 'import json,sys;print(json.load(sys.stdin)["access_token"])')
curl -sk $R https://agentos.test:8443/api/auth/me -H "Authorization: Bearer $T"

# test PG-only (cổng 5433 có thể đang bị người khác giữ — dùng cổng riêng)
kubectl --context kind-agentos port-forward -n agentos-infra pod/postgres-postgresql-0 5466:5432 &
AGENTOPS_TEST_PG_URL=postgresql://agentos:agentos@127.0.0.1:5466/agentos .venv/bin/python -m pytest services -x -ra
```

**Tài khoản (password `demo`):** `finance.lead` (tax_lead+operator, fptshop) · `finance.approver` (approver,
fptshop, departments `DEMO-ICT`) · `finance.auditor` · `admin.platform` (platform.admin, **long_chau** — dùng cho
test cách ly 2 tenant) · `workflow.publisher` · `builder.finance` · `builder.tax`. Bảng "mỗi tài khoản mở
capability gì" ở `infra/keycloak/README.md` §(a).

## 7. Việc còn mở

| ID | Sev | Việc | Ảnh hưởng chặng sau |
|---|---|---|---|
| **TD-0426** | **P1** | Sửa 1 dòng `infra/helm/agentos-api/values.yaml:92` → issuer svc-DNS (khớp realm + worker) + test hợp đồng đọc cả hai phía | **Chặn mọi E2E cần auth.** Live-patch hiện tại **bị revert** khi `./scripts/deploy-fast.sh --helm api` → `/api/auth/me` sẽ 401 lại. Nếu gặp 401 `Invalid issuer`, áp lại patch ở §4.2 hoặc land source fix trước. |
| **TD-0425** | **P1** | Thêm `ensure_user_profile_policy` + assert vào `provision-keycloak.sh::verify` (đường PROD) | Realm công ty provision mới sẽ **drop** `chain`/`departments` ⇒ 403 `NO_TENANT`. Cân nhắc `ADMIN_EDIT` thay `ENABLED` nhưng phải chứng minh mapper vẫn đọc được attribute. |
| OQ-1 | — | Có cần `departments` cho cả 7 user (hiện chỉ 1, theo nguồn)? | **Cần B chốt** — thêm là đổi dữ liệu nguồn, không phải clone (§5.1). |
| OQ-2 | — | Browser login thật (Playwright) cần Keycloak có **ingress** (hiện không có) | Hôm nay chỉ ROPC qua `/api/auth/login` chạy được. Playwright đi qua trang login của portal sẽ cần redirect tới Keycloak ⇒ phải thêm ingress hoặc portal dùng form login nội bộ. **Chưa kiểm** luồng browser. |
| — | — | TD-0416…TD-0423 của chặng 0d vẫn **Open** | Không liên quan chặng này. |
