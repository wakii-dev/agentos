# v3-v2-parity — P-7 (backend parity fixes) — DONE

> Spec: `docs/specs/v3-v2-parity.html` (B đã duyệt) · Nhánh: `feat/v3-golden2-leave-cowork`
> Repo: `aix-bo/agentos.git` (đã verify `git remote get-url origin`) · **KHÔNG commit, KHÔNG push** (đúng yêu cầu)
> Cụm: chỉ `kind-agentos` (v3). KHÔNG chạm `kind-ho-agentops`, KHÔNG chạm port 5433 (v2), KHÔNG sửa `docs/architecture/**`.
> Test DB: `postgresql://agentos:agentos@127.0.0.1:5434/agentos_test`

## 0. Tóm tắt

| # | Việc | Kết quả | Bằng chứng |
|---|------|---------|-----------|
| 1 | **`GET /admin/users` 503** | ✅ **HẾT LỖI** — 200, 7 user qua ingress | §1 |
| 2 | **TD-0372** (skill_type không round-trip) | ◑ **Nửa chính đã xong TRƯỚC P-7** (`/workers`); P-7 bịt phần dư ở `/admin/workers` (fail-loud) | §2 |
| 3 | **TD-0373** (invocation vô-chủ dồn vào `__governance__`) | ❌ **KHÔNG LÀM** — fix bắt buộc nằm ở file migration NGOÀI FILES TO WRITE; đổi hằng số một mình = regression FK | §3 |
| 4 | **TD-0374** (`departments_store` seed-on-read) | ✅ **ĐÃ XONG TRƯỚC P-7** (nửa `_ensure_seeded`); nửa còn lại là T-1 → không làm | §4 |
| 5 | **TD-0375** (recording tự tạo hàng `skills`) | ❌ Fix đề xuất cần T-2/T-31 → không làm. ✅ **Nhưng đã bịt một lỗi silent-wrong XUYÊN TENANT** phát hiện trong cùng helper | §5 |

**Exit gate:** `lint-guardrails.sh --staged` (4 file của P-7) = `ALL CLEAN` · `secret-scan.sh --staged` = `BLOCK=0 WARN=0 INFO=0 CLEAN` · pytest 12 test mới xanh, 133 passed trên batch hồi quy, **0 net-new failure** (§7).

**File P-7 đã sửa (đúng FILES TO WRITE, không hơn):**

```
M services/api/routes_workers_admin.py        (+37)   TD-0372 residue guard
M services/api/_recording_shared.py           (+25)   TD-0375 tenant guard
A services/tests/test_p7_workers_skill_type_bridge.py  (171)  7 test
A services/tests/test_p7_recording_skill_tenant.py     (128)  5 test
```

KHÔNG sửa: `App.tsx` / `lib/nav.ts` / `lib/api.ts` (không liên quan P-7 — P-7 là backend), `infra/helm/agentos-api/values-local.yaml` (**không cần sửa** — xem §1.3), `docs/techdebt/TECHDEBT.md` (ngoài FILES TO WRITE → dòng ledger đề xuất ở §6).

---

## 1. `GET /admin/users` trả 503 — ĐÃ HẾT

### 1.1 Nguyên nhân (HAI lỗ, không phải một)

503 là hành vi **đúng** của code (fail-safe, `routes_admin_users.py::_get_admin_client` → `KEYCLOAK_UNAVAILABLE`, `error_registry.py:231` = 503). Lỗi nằm ở **cấu hình Keycloak phía realm**, verify từ trong pod:

```
# kubectl --context kind-agentos exec -n agentos deploy/agentos-api -- python … (không in secret)
ADMIN_SECRET_SET= True len= 13
INTERNAL_URL= http://keycloak.agentos-infra.svc.cluster.local/realms/agentos
TOKEN_MINT_STATUS= 401
TOKEN_MINT_ERROR= unauthorized_client | Invalid client or Invalid client credentials
```

**Lỗ 1 — secret lệch hai phía.** API *có* `AGENTOS_KEYCLOAK_ADMIN_CLIENT_SECRET` (từ `infra/helm/agentos-api/secret.yaml`, gitignored, giá trị dev `change-me-dev`, len=13). Nhưng `infra/keycloak/agentos-realm.template.json` khai client `agentos-admin` **KHÔNG có field `secret`** — khác 3 client confidential còn lại (`agentos-runtime*` đều mang `"secret": "${RUNTIME_*_SECRET}"` và được `install-all.sh` envsubst). Realm import ⇒ Keycloak **tự sinh secret random** ⇒ mint 401.

**Lỗ 2 — service account KHÔNG có quyền nào.** Đo trực tiếp qua Admin REST:

```
SA realm-management roles BEFORE: (none)
```

Mô tả client trong template ghi "granted by provision-keycloak.sh", nhưng `install-all.sh` **không chạy** script đó cho realm `agentos` (nó chỉ render realm ConfigMap + seed user + reconcile realm settings + provision client `rai-cowork`). Nên kể cả khi vá Lỗ 1, `GET /users` sẽ 403 → vẫn 503.

### 1.2 Đã áp gì (trên cụm kind-agentos, local, idempotent, không in secret)

Hai thao tác Admin REST **đúng bằng** những gì `infra/keycloak/provision-keycloak.sh` đã hiện thực sẵn (`set_admin_secret` + `grant_admin_realm_management_roles`) — không tự nghĩ logic mới:

1. `PUT /admin/realms/agentos/clients/{uuid}` body `{"secret": <giá trị API đang giữ>}` → **204**
2. Cấp SA 4 role `realm-management`: `view-users manage-users query-users view-realm` → **204**
   (`view-realm` là bắt buộc cùng nhóm `*-users`: đọc định nghĩa realm-role khi gán vai trò bị gate bởi `view-realm` — xem comment `provision-keycloak.sh:57`.)

Kết quả đo ngay sau đó:

```
SA realm-management roles AFTER: ['manage-users', 'query-users', 'view-realm', 'view-users']
agentos-admin TOKEN_MINT -> 200
LIST_USERS -> 200 count=5
```

Secret đọc từ `kubectl get secret` rồi base64-decode **trong tiến trình**, không đi qua argv, không in ra. Master admin password đọc từ Secret `keycloak`/`admin-password` ns `agentos-infra` (cùng cách `infra/keycloak/seed-local-users.py:203` làm).

### 1.3 E2E THẬT qua ingress (không phải TestClient/uvicorn)

```
POST https://agentos.test:8443/api/auth/login  (admin.platform / demo)  → token 1467 chars
GET  https://agentos.test:8443/api/admin/users                          → HTTP 200
users returned: 7
 - admin.platform   | roles: ['platform.admin']                      | enabled: True | chain: 'long_chau'
 - builder.finance  | roles: ['builder.finance','workflow.publish']   | enabled: True | chain: 'fptshop'
 - builder.tax      | roles: ['builder.tax','workflow.publish']       | enabled: True | chain: 'fptshop'
 - finance.approver | roles: ['finance.approver']                     | enabled: True | chain: 'fptshop'
 - finance.auditor  | roles: ['finance.auditor']                      | enabled: True | chain: 'fptshop'
 - finance.lead     | roles: ['finance.operator','finance.tax_lead']   | enabled: True | chain: 'fptshop'
```

Không cần restart pod: secret phía API không đổi, token mint trước đó thất bại nên không có token cũ trong cache.

**`values-local.yaml` KHÔNG cần sửa — và không được sửa:** key duy nhất còn thiếu là `AGENTOS_KEYCLOAK_ADMIN_CLIENT_SECRET`, đó là **credential** → thuộc `secret.yaml` (gitignored) theo `secrets-architecture.md §10`, và nó **đã có sẵn**. Phần hỏng là phía realm Keycloak, không phải ConfigMap của chart. Đưa secret vào `values-local.yaml` (file tracked) sẽ vi phạm §9.

### 1.4 ⚠️ INTEGRATION REQUEST — bootstrap mới vẫn sẽ lỗi lại

Bản vá §1.2 là **live**, không nằm trong source. `bash infra/helm/bootstrap/install-all.sh` trên cụm sạch (hoặc xoá/tạo lại realm) sẽ **tái hiện 503**. Nợ này cần chủ file infra làm (ngoài FILES TO WRITE của P-7):

**Cách khuyến nghị** — thêm một bước vào `install-all.sh` ngay sau "7. Wait for the realm", theo đúng khuôn bước `7d` đang có cho `rai-cowork` (`provision-rai-cowork.py` — upsert MỘT client vào realm đang sống):

```bash
# 7e. agentos-admin: align the client secret with the API's Secret + grant the
# service account its realm-management roles (else /admin/users is 503).
say "Provision the agentos-admin service account in realm '$KC_REALM'"
python3 "$REPO_ROOT/infra/keycloak/provision-admin-client.py" \
  --apply --context "$KCTX" --namespace "$INFRA_NS" --realm "$KC_REALM"
```

Script mới đó chỉ cần 2 thao tác ở §1.2; **logic đã có sẵn** trong `provision-keycloak.sh::set_admin_secret` + `grant_admin_realm_management_roles` (copy, đừng viết lại). Secret lấy từ Secret `agentos-api-secret` key `AGENTOS_KEYCLOAK_ADMIN_CLIENT_SECRET` trong ns app (đúng nguồn API đang đọc) ⇒ hai phía không bao giờ lệch nữa.

**Cách thay thế (có footgun, cân nhắc):** thêm `"secret": "${AGENTOS_ADMIN_SECRET}"` vào client `agentos-admin` trong `agentos-realm.template.json` + export default trong `install-all.sh`. Nếu làm vậy **PHẢI** thêm `${AGENTOS_ADMIN_SECRET}` vào danh sách biến envsubst tường minh của `provision-keycloak.sh::render_template` (dòng ~83) — nếu quên, **prod** sẽ import nguyên chuỗi literal `${AGENTOS_ADMIN_SECRET}` làm secret. Và cách này vẫn **không** cấp role SA (Keycloak realm-import không gán được client-role cho service-account user), nên vẫn cần bước grant. ⇒ Vẫn nên chọn cách khuyến nghị.

---

## 2. TD-0372 — skill_type không round-trip qua bề mặt worker

### 2.1 Nửa chính: ĐÃ XONG TRƯỚC P-7 (không phải công của P-7)

"Fix đề xuất" của ledger là: *thay bề mặt `/workers` theo `contracts/openapi` (`job_role_id`) rồi bỏ field `skill_type` khỏi request/response*. Việc này **đã làm rồi** trên nhánh này:

* `services/api/routes_workers.py` docstring: *"The derived-`skill_type` bridge (TD-0372, `_worker_skill_type`) is gone with them — a worker's skill types come from its job role (`job_roles.default_skill_types`)"*.
* `POST /workers` nhận `WorkerCreateBody` với `job_role_id` / `org_unit_id` / `visibility`; **không có** field `skill_type`. `PATCH` cũng không.
* grep `skill_type` trong `routes_workers.py` chỉ còn: docstring (dòng 18–20) + catalog đọc `/skill-types` (dòng 358+, không thuộc contract `/workers`).

⇒ **Dòng ledger TD-0372 đang cũ**: nó mô tả cả `routes_workers.py` như còn hỏng.

### 2.2 Phần dư P-7 đã bịt: `/admin/workers` (bề mặt carried)

`routes_workers_admin.py` vẫn nhận `skill_type` để chọn config-schema, **không lưu** (v3 bỏ cột), rồi `_fetch_worker` **suy lại** từ `worker_capabilities`. Hệ quả cũ: gửi `skill_type="report"` kèm `capabilities=["fetch.x"]` → **201 OK** và đọc lại ra `"fetch"`. Client bị "đồng ý rồi trả giá trị khác" — silent-wrong ở biên (§0 invariant 4).

**Đã sửa:** thêm `_validate_skill_type_matches_capabilities()` → **422 `SKILL_TYPE_CAPABILITY_MISMATCH`**, nêu rõ cả hai vế + cách xử lý.

Luật chính xác (quan trọng — cố ý KHÔNG chặn tất cả):

* `derived != "" && requested != derived` ⇒ **422**. Đây là trường hợp duy nhất client nói sai so với dữ liệu sẽ được lưu.
* `derived == ""` (capability lạ ngoài bảng prefix, hoặc không có capability) ⇒ **vẫn nhận**. Không có giá trị suy ra nào để mâu thuẫn, và đây đúng là ca "worker tuỳ biến" mà bề mặt carried tồn tại để phục vụ. (Cũng là ca `test_worker_sot_seed.py::test_create_201_and_registry_live` đang dùng — `capabilities=["custom.cap"]`.)
* `PUT` chỉ kiểm khi client **gửi tường minh** `skill_type`; bỏ trống = mang giá trị suy ra của hàng, không bao giờ 422. Khi gửi, kiểm theo **tập capability KẾT QUẢ** (đổi cả hai cùng lúc vẫn được validate như một trạng thái).

**Đây là gia cố cầu tạm, KHÔNG phải fix đề xuất của ledger.** Việc **bỏ field `skill_type`** khỏi `/admin/workers` (hoặc rút bề mặt này) cần T-1 seed `job_roles.default_skill_types` + quyết định của B → **P-7 không làm**.

### 2.3 Test — `services/tests/test_p7_workers_skill_type_bridge.py` (7 test, xanh)

| Test | Chốt gì |
|---|---|
| `test_create_mismatched_skill_type_422` | `report` + `fetch.*` → 422, message nêu cả `'report'` và `'fetch'` |
| `test_create_mismatch_persists_nothing` | create bị từ chối không để lại hàng `workers` nửa vời |
| `test_create_consistent_skill_type_201_and_round_trips` | ca trung thực vẫn 201 **và** đọc lại đúng giá trị đã gửi |
| `test_create_underivable_capability_still_accepted` | `derived==""` vẫn 201, response trả `""` (trung thực về cái đã lưu) |
| `test_update_mismatched_skill_type_422` | PUT kiểm theo capability kết quả |
| `test_update_without_skill_type_unaffected` | bỏ trống skill_type ⇒ 200, mang giá trị suy ra mới (`reconcile`) |
| `test_update_consistent_skill_type_200` | ca trung thực của PUT |

**Đỏ-khi-gỡ (đã chạy):** vô hiệu `if derived and skill_type != derived:` → `3 failed, 4 passed`. Ba test đỏ đúng là 3 test chốt guard; 4 test "phải tiếp tục được nhận" vẫn xanh (⇒ guard không bắt lan).

---

## 3. TD-0373 — invocation vô-chủ dồn vào `__governance__`: **KHÔNG LÀM** (có lý do kỹ thuật)

"Fix đề xuất" (option 1): *seed một worker `__unattributed__` riêng, rồi sửa 1 chỗ (hằng số) + test*. Option 2 (mở lại nullable) cần ADR → loại.

**Vì sao P-7 không làm:** fix KHÔNG phải "1 chỗ". Hằng số có **hai** consumer, và một trong hai nằm ngoài FILES TO WRITE:

* `services/runtime/specs/worker_invocation_writes.py:80` — định nghĩa (file của P-7 ✓)
* `services/api/_run_lifecycle_service.py:156-176` — **import hằng số rồi tự `INSERT INTO worker_invocations`** (đường rerun worker). File này **ngoài** FILES TO WRITE ✗

`worker_invocations.worker_id` là **NOT NULL + FK → workers**. Đổi hằng số thành `"__unattributed__"` mà hàng `workers` đó chưa tồn tại ⇒ INSERT ở `_run_lifecycle_service` **vỡ FK** ⇒ regression đường rerun. Nên hàng sentinel phải tồn tại **vô điều kiện ở mọi môi trường**, kể cả DB template của test — tức phải seed bằng **migration**, đúng khuôn `__governance__`:

* `services/runtime/migrations/phase4/phase4c_policy_extend.sql:85-94` là tiền lệ (`status='archived'` để nằm ngoài roster hoạt động, guard theo cả `worker_id` lẫn `lower(display_name)`).
* `services/runtime/migrations/**` **ngoài FILES TO WRITE** của P-7.

Seed bằng Python trong `workers/worker_seed.py` (file của P-7) đã được cân nhắc và **loại**: `seed_workers_to_db` phải ra đúng **33** worker (`test_worker_sot_seed.py:75,78,84`) và `seed_and_load_registry` phải cho `_shape(live) == _shape(build_seed_registry())`; thêm hàng vào đó làm đỏ test không thuộc quyền sửa của P-7, còn chèn "sau `load_from_db`" là mẹo phụ thuộc thứ tự gọi — không phải thiết kế đúng tầng (§13.3.4).

### 3.1 ⚠️ INTEGRATION REQUEST — gói sẵn, 3 phần, áp một lượt

**(a) Migration** — thêm vào một file migration (ví dụ block mới trong `phase4c_policy_extend.sql`, hoặc file phase riêng), copy đúng khuôn block §7 đang có:

```sql
-- Sentinel UNATTRIBUTED worker (TD-0373). Tách khỏi '__governance__': node động
-- (file_giao_dich / transform_*) không có hàng registry, nhưng worker_invocations
-- .worker_id là NOT NULL + FK → workers. Dồn chung vào '__governance__' làm nhoè
-- telemetry per-worker (gate quản trị thật và node vô-chủ lẫn nhau).
-- status='archived' ⇒ nằm ngoài roster hoạt động; display_name='' an toàn với
-- uq_workers_display_name_ci (index partial: WHERE display_name != '').
INSERT INTO workers (worker_id, display_name, status, owner_role)
SELECT '__unattributed__', '', 'archived', ''
WHERE NOT EXISTS (SELECT 1 FROM workers WHERE worker_id = '__unattributed__');
```

**(b) Hằng số** — `services/runtime/specs/worker_invocation_writes.py:80`:

```python
-_UNATTRIBUTED_WORKER_ID = "__governance__"
+_UNATTRIBUTED_WORKER_ID = "__unattributed__"
```

Không cần sửa `_run_lifecycle_service.py` (nó import hằng số) và không cần sửa `activities/governance.py:89` (nó hardcode `'__governance__'` cho **đúng** gate quản trị thật — sau khi tách, `__governance__` lại mang đúng nghĩa của nó).

**(c) Test** — `test_worker_invocations_dynamic_fk_pg.py:90` dùng **hằng số** (không hardcode chuỗi) nên tự xanh. Nên thêm 1 test mới chốt việc **tách**: ghi 1 invocation node động + 1 quyết định governance, rồi assert `worker_id` của hai bên **khác nhau** và node động `== "__unattributed__"` (đỏ-khi-gỡ: revert (b) → hai bên trùng id).

Thứ tự áp: (a) trước (b) — đảo lại là vỡ FK.

---

## 4. TD-0374 — `departments_store` seed-on-first-use: **nửa chính đã xong trước P-7**

Verify trên code hiện tại (không phải nhớ):

* `grep -rn "_ensure_seeded" services/ --include=*.py` → **không còn định nghĩa nào**; chỉ còn tham chiếu trong comment lịch sử (`departments_store.py:144`, `workers/org_seed.py:28,364`) và **một test chốt**: `test_workforce_org_seed.py:157` → `assert not hasattr(pg, "_ensure_seeded")`.
* `departments_store._PgDepartmentStore` docstring nêu rõ cơ chế mới: hàng được seed **ở boot** bởi `runtime/workers/org_seed.seed_platform_catalog` (gọi từ `workers/worker_seed.seed_and_load_registry`, cả API lẫn Temporal worker đều chạy); **READ không bao giờ ghi** (`_load_departments` / `get_department` degrade về seed in-code khi bảng trống); **WRITE** mới materialise (`_ensure_catalog`).
* Commit mang thay đổi: `0da0859` / `2bee369` (trước P-7). ⇒ **P-7 không thêm code, không thêm test trùng** (đã có guard).

**Nửa còn lại = T-1, P-7 KHÔNG làm:** `_PLATFORM_TENANT = ""` vẫn là hằng số; "cho store nhận `tenant_id` trong API" + "seed cây tổ chức thật (có tenant + `parent_id`)" là T-1 và cần B quyết nội dung cây tổ chức + đổi contract catalog dept (FE đang đọc catalog phẳng không tenant).

---

## 5. TD-0375 — recording lane tự tạo hàng `skills`

### 5.1 Fix đề xuất: KHÔNG LÀM

Ledger đề xuất: *T-2/T-31 nắm vòng đời `skills`; khi đó bỏ `ensure_skill_row` và để lane recording chỉ tham chiếu skill đã tồn tại*. Đây là **chuyển chủ sở hữu vòng đời `skills`** sang proposal/compose — cần T-2/T-31 tồn tại trước. Bỏ `ensure_skill_row` bây giờ = mọi INSERT `skill_recordings` vỡ FK (không writer production nào khác ghi `skills`). ⇒ cần B/T-2/T-31, **P-7 không làm**.

### 5.2 Nhưng: đã bịt một silent-wrong XUYÊN TENANT trong cùng helper

Phát hiện khi đọc `_recording_shared.ensure_skill_row` (file của P-7):

* `skills.id` là **PK GLOBAL**, `tenant_id` là cột **riêng** (`_core_ddl_workforce.py:230-233`).
* `skill_id` do **caller cấp** (`routes_recording.py:199` lấy từ request; `_provisional_recording_binding.py:135` lấy từ proposal card).
* Câu lệnh cũ: `INSERT … ON CONFLICT (id) DO NOTHING` — **im lặng đúng ở ca nguy hiểm nhất**: id đã tồn tại dưới **tenant khác**. Insert no-op, lane đi tiếp, recording FK-gắn vào skill của tenant khác. Hàng recording vẫn giữ `tenant_id` của mình nên **nhìn tại chỗ không thấy gì sai** → cha xuyên tenant, tạo ra âm thầm.

**Đã sửa (fail-loud, §0 invariant 4):** sau INSERT, đọc lại `tenant_id` thật của hàng và so với tenant của caller; lệch ⇒ **HTTPException 409 `SKILL_TENANT_MISMATCH`**. Theo đúng khuôn đã có **trong cùng file** (`ensure_reused_session_alive` cũng raise `HTTPException(409, {"error": …, "message": …})`) nên cả hai caller (route + reconcile, đều tới từ HTTP) nhận cùng một hình lỗi. Message tiếng Việt, **không tiết lộ tenant đang sở hữu** (tránh leak chéo).

### 5.3 Test — `services/tests/test_p7_recording_skill_tenant.py` (5 test, xanh, PG thật)

| Test | Chốt gì |
|---|---|
| `test_creates_the_parent_for_its_own_tenant` | tạo đúng cha cho tenant của mình (`skill_type='fetch'`, name title-case) |
| `test_same_tenant_twice_is_idempotent` | lane chạy lại ⇒ no-op, vẫn 1 hàng, **không ghi đè** name |
| `test_foreign_tenant_id_is_rejected` | A sở hữu id, B gọi ⇒ 409 `SKILL_TENANT_MISMATCH`; **không lộ** tên tenant A; hàng vẫn thuộc A |
| `test_rejected_before_any_recording_can_attach` | raise xảy ra **trước** khi caller ghi recording ⇒ cha lạ không bao giờ có con sai tenant |
| `test_untagged_platform_tenant_is_not_a_wildcard` | `''` (marker "no tenant") không âm thầm khớp tenant thật |

**Đỏ-khi-gỡ (đã chạy):** vô hiệu `if owner != tenant_id:` → `3 failed, 2 passed` (3 test chốt guard đỏ; 2 test hành vi nền vẫn xanh).

---

## 6. Dòng ledger đề xuất (`docs/techdebt/TECHDEBT.md` NGOÀI FILES TO WRITE — chủ file append giúp)

Cập nhật dòng cũ:

* **TD-0372** → `In-progress` · bổ sung: *"nửa `/workers` ĐÃ XONG (routes_workers.py dùng job_role_id, không còn field skill_type). Còn bề mặt carried `/admin/workers` vẫn nhận skill_type không lưu được; P-7 đã gia cố fail-loud 422 SKILL_TYPE_CAPABILITY_MISMATCH + 7 test (test_p7_workers_skill_type_bridge.py). Việc bỏ field vẫn chờ T-1/T-2."*
* **TD-0374** → `In-progress` · bổ sung: *"nửa `_ensure_seeded` ĐÃ XOÁ (seed ở boot qua org_seed.seed_platform_catalog; read không ghi; guard test test_workforce_org_seed.py:157). Còn lại: store nhận tenant_id + seed cây thật = T-1."*
* **TD-0373** → giữ `Open` · bổ sung: *"P-7 xác nhận fix cần 2 phần: hàng sentinel bằng MIGRATION (vì `api/_run_lifecycle_service.py` tự INSERT với hằng số; worker_id là NOT NULL+FK) rồi mới đổi hằng số. Gói sẵn SQL + diff + test ở docs/_handoff/v3-v2-parity-p7-done.md §3.1."*
* **TD-0375** → giữ `Open` · bổ sung: *"P-7 không bỏ ensure_skill_row (cần T-2/T-31) nhưng đã bịt silent-wrong xuyên tenant: skills.id là PK global + id do caller cấp ⇒ ON CONFLICT DO NOTHING từng gắn recording vào skill của tenant khác. Nay 409 SKILL_TENANT_MISMATCH + 5 test (test_p7_recording_skill_tenant.py)."*

Dòng mới (nợ P-7 phát hiện, **không** sửa vì ngoài scope):

| ID | Ngày | Sev | Area | Nguồn | Mô tả | Fix đề xuất | Status |
|---|---|---|---|---|---|---|---|
| TD-xxxx | 2026-10-17 | P1 | infra/keycloak | P-7 | **Bootstrap cụm v3 để `/admin/users` hỏng 503**: `agentos-realm.template.json` khai `agentos-admin` không có `secret` (KC tự sinh random, lệch `secret.yaml` của API ⇒ mint 401) và `install-all.sh` không cấp realm-management role cho service account của nó (đo được: `BEFORE: (none)` ⇒ sẽ 403). Đã vá LIVE trên kind-agentos, **chưa vào source**. | Thêm bước `7e` gọi một `provision-admin-client.py` (khuôn `provision-rai-cowork.py`), tái dùng logic `provision-keycloak.sh::set_admin_secret` + `grant_admin_realm_management_roles`; secret đọc từ Secret `agentos-api-secret`. Chi tiết + footgun của phương án template: handoff P-7 §1.4. | Open |
| TD-xxxx | 2026-10-17 | P2 | test | P-7 | **`test_admin_users.py` đỏ sẵn 7 test** do test-double lệch production: `FakeAdminClient` thiếu `get_client_uuid`/`list_client_roles` mà `_admin_users_roles.resolve_namespaces` gọi; `resolve_namespaces` chỉ catch `(RuntimeError, httpx.HTTPError)` nên `AttributeError` lọt ra. Đã chứng minh đỏ sẵn ở `HEAD` 5765ab6 (worktree sạch): **7 failed, 12 passed** — P-7 không thêm failure. | Bổ sung 2 method vào `FakeAdminClient` (trả `None`/`[]` ⇒ fallback realm-only), HOẶC cho `resolve_namespaces` catch thêm `AttributeError`. | Open |
| TD-xxxx | 2026-10-17 | P2 | ui-v2 | P-7 | `scripts/lint-guardrails.sh` chế độ **whole-repo** đang `FAILED: 16 error(s)` — toàn bộ ở file FE **mới, untracked** của các agent P-1…P-6 (`services/ui-v2/src/**`), gate "Legacy Names (T-20)" bắt chuỗi `agents`/`agent`/`archetype` trong comment/docstring đối chiếu v2. | Chủ các file FE đó đổi cách diễn đạt comment (hoặc dùng `naming-ignore` như `_recording_shared.py` đang dùng). Không phải việc của P-7 (diff-scoped trên 4 file P-7 = `ALL CLEAN`). | Open |

---

## 7. Số liệu & bằng chứng gate

```
# 12 test mới (PG thật, cổng 5434 = v3; KHÔNG dùng 5433 của v2)
pytest services/tests/test_p7_workers_skill_type_bridge.py   → 7 passed in 14.19s
pytest services/tests/test_p7_recording_skill_tenant.py      → 5 passed in 18.05s

# Đỏ-khi-gỡ (vô hiệu guard rồi chạy lại, sau đó restore nguyên trạng)
TD-0372 guard off → 3 failed, 4 passed
TD-0375 guard off → 3 failed, 2 passed

# Batch hồi quy (10 file, -n 2)
133 passed, 7 failed in 76.36s
  → 7 failed đều ở test_admin_users.py và ĐỎ SẴN ở HEAD 5765ab6 (worktree sạch: 7 failed, 12 passed)
  → cùng 7 tên test, cùng AttributeError 'FakeAdminClient' object has no attribute 'get_client_uuid'
  → P-7: 0 net-new failure
  Gồm: test_worker_sot_seed.py (admin workers CRUD — xanh, guard không làm đỏ test cũ),
       test_skill_type_backfill.py, test_worker_invocations_dynamic_fk_pg.py,
       test_workforce_org_seed.py, test_provisional_recording_binding.py,
       test_recording_lifecycle_v3.py, test_d4_workflow_scoped_bindings.py

# Code health
lint-guardrails.sh --staged (4 file P-7)   → ALL CLEAN  (0 BLOCK)
secret-scan.sh --staged                    → BLOCK=0 WARN=0 INFO=0  CLEAN
wc -l: routes_workers_admin.py 369 (<400 budget route) · _recording_shared.py 148 (<500)
       test_p7_workers_skill_type_bridge.py 171 · test_p7_recording_skill_tenant.py 128 (<800)

# E2E ingress (v3, cụm kind-agentos)
GET https://agentos.test:8443/api/admin/users → HTTP 200, 7 users  (trước: 503)
```

Dọn sạch sau khi verify: worktree baseline `tmp/wt-p7-baseline` đã `git worktree remove`; index git trả về rỗng sau khi chạy gate diff-scoped (`git diff --cached --name-only` = trống); không để lại file tạm trong repo.
