# v3 · Chặng 1 · Wave 1 — agent `workforce-be` (T-1 · T-2 · T-23) — **DONE**

> Brief: `docs/_handoff/v3-chang1-wave1-brief.md` · spec `docs/specs/v3-digital-workforce.html` (R-1, R-2, R-3, R-19, T-1, T-2, T-23)
> SDD ch.2 / ch.8 · ADR-0058 · ADR-0062 · quyết định B `docs/_handoff/v3-digital-workforce-decisions-2026-10-14.md`
> Repo `/Users/koi/Documents/workspaces/agentos` (`origin` = …`aix-bo/agentos.git`, đã verify) · HEAD `35e4362` · **KHÔNG commit, KHÔNG push** (theo brief)

## 0. Môi trường đã xác minh (không phải giả định)

| Việc | Kết quả |
|---|---|
| PG test | `postgresql://agentos:agentos@127.0.0.1:5434/agentos_test` → **PostgreSQL 16.14 OK** |
| venv | `.venv/bin/python` 3.12.13 |
| EXIT GATE | **95 passed · 1 skipped** (xem §5) |
| ruff | `All checks passed!` trên 17 file đã đổi |
| legacy-name gate | **my files CLEAN** (4 hit đã xử: 2 reword, 2 `naming-ignore` kèm lý do) |
| secret scan | `BLOCK=0 WARN=0 INFO=1` → **CLEAN** (INFO = dev-cred `agentos:agentos` trong chính file handoff này) |
| error-contract baseline | `guard passed: no new raw UI render risks` |

⚠️ **Lưu ý môi trường (cho orchestrator):** container `agentos-test-pg` còn **~90 database rác** (`agentos_t_*` 25, `agentos_tmpl_*` 27, `agentos_flip_*` ~35) từ các lần chạy bị kill; `max_connections=100`. Khi nhiều agent chạy song song ⇒ `psycopg.OperationalError: server closed the connection unexpectedly` làm test **flaky** (không phải lỗi code — cùng test chạy lại là xanh). Tôi **KHÔNG drop** các DB này vì agent khác đang chạy test cùng lúc. Đề nghị stage sau: dọn khi không còn ai chạy.

## 1. Sự thật nền đã grep/đọc

**Schema v3 ĐỦ cho T-1/T-2** (`migrations/_core_ddl_workforce.py`, `_status_vocab.py`) — không cần DDL mới cho T-1/T-2:
- `org_units(id, tenant_id, slug, name, parent_id, kind∈{division,department,unit}, head_sub, hrm_code, domain, domain_filters, icon, display_order, enabled, …)` · `UNIQUE(tenant_id, slug)`
- `job_roles(id, tenant_id, org_unit_id, name, description, default_skill_types, default_delegation_level, persona_voice, …)` · `UNIQUE(tenant_id, name)`
- `workers(worker_id, tenant_id, display_name, job_role_id, org_unit_id, owner_sub, manager_sub, visibility∈{personal,department,tenant,**ho**}, workplace∈{cluster,workstation,any}, delegation_level, status∈{active,disabled,deprecated,archived}, + cột carried)` — **KHÔNG có cột v2 bị drop** (OQ-22/ADR-0058 §6 honour)
- `workflows.worker_id` / `runs.worker_id` có sẵn ⇒ `Worker.workflows` + `Worker.usage` join được; `issues` KHÔNG có `worker_id` ⇒ đi qua `workflows.worker_id`.

**Điểm đấu nối đã verify:**
- `routes_workers.router` + `routes_org_chart.router` **đã đăng ký** `services/api/app.py:428-430` ⇒ **không cần** integration request cho `include_router`.
- Boot seed: `services/api/_app_bootstrap.py:172-173` → `workers.worker_seed.seed_and_load_registry(store, worker_registry)`; `services/runtime/worker_activities.py:196-214` gọi cùng hàm ⇒ **một** hook duy nhất cho cả API lẫn Temporal worker. Không sửa `_app_bootstrap.py`.
- `departments_store.py` thật ở **`services/runtime/`** (brief ghi `services/api/` — sai path).
- `WorkerId` contract = `^wk_[0-9a-f]{8,32}$`; code cũ sinh `worker_<hex>` ⇒ đã sửa thành `wk_<hex12>`.
- Audit canonical: `services/runtime/store.py::Store.audit(event_type=, payload=, actor=, tenant_id=)`.
- `tenant_of(p)` (`services/api/auth.py:140`) fail-closed 403 `NO_TENANT`.

**Lệch hợp đồng của code cũ (`routes_workers.py` 409 LOC) — đã sửa hết:** GET trả `list[dict]` thô không paging · field sai (`owner_role/version/risk_level/config_json/description` + `skill_type` derive) · `PUT` thay `PATCH` · `DELETE` thay `POST /archive` · thiếu `/transfer` · thừa `PUT /{id}/config` · **auth chỉ `current_principal`, KHÔNG `require_permission`**.

## 2. Deliverables — 100% ✅

| # | Việc | Status | Bằng chứng |
|---|---|---|---|
| T-1a | `workers/org_seed.py` — cây tổ chức thật + chức danh (FPTShop · Long Châu · HO), idempotent | ✅ | `test_workforce_org_seed.py` 16/16; `test_seed_organisation_is_idempotent` chạy 2 lần, count không đổi |
| T-1b | `routes_org_chart.py` viết lại theo cây (bỏ 7 category) | ✅ | `test_org_chart.py` 14/14; `test_chart_is_the_organisation_tree_not_skill_type_categories` |
| T-1c | Persona bootstrap → worker mẫu thuộc bộ phận thật | ✅ | `test_bootstrap_personas_get_a_real_org_home`, `test_boot_seed_path_wires_organisation_before_the_roster` |
| T-1d | Gỡ `_ensure_seeded` (TD-0374) | ✅ | `test_department_store_no_longer_self_seeds` (RED khi lazy-seeder quay lại) |
| T-2 | `routes_workers.py` theo contract + gỡ bridge TD-0372 | ✅ | `test_workforce_workers_api.py` 32/32 + `test_workforce_contract.py` 14/15 (1 skip = contract defect, §3.3); `_worker_skill_type.py` đã **xoá** |
| T-23 | Tenant HO: policy cross-tenant là data + audit, chỉ đọc | ✅ (code) / ⬜ (seed `frt`→`ho` = INTEGRATION REQUEST #5) | `test_workforce_ho_access.py` 19/19 |

## 3. INTEGRATION REQUESTS (agent này KHÔNG được sửa — stage integration áp)

### 3.1 🔴 BLOCKING — `services/api/permissions.py`: thêm 3 permission row

Hiện tại 3 row được **đăng ký tạm** ở `services/api/_workforce_permissions.py::register_rows()` (gọi lúc import, additive-only, không ghi đè row đã có — nên áp theo thứ tự nào cũng an toàn). Chuyển vào `_PERMISSION_LIST` rồi **xoá shim**:

```python
    # routes_workers.py + routes_org_chart.py (T-2) — digital-employee roster.
    # workers.read/write open_to_all: xem/tạo nhân viên số của chính mình không phải
    # năng lực finance; biên thật là visibility predicate (roster_store._scope_sql)
    # + ownership check trong handler. workers.publish là cổng hẹp cho việc CHIA SẺ.
    Permission("workers.read", _ALL_ROLES, "Xem nhân viên số và sơ đồ tổ chức", open_to_all=True),
    Permission("workers.write", _ALL_ROLES, "Tạo/sửa/chuyển/lưu trữ nhân viên số mình sở hữu", open_to_all=True),
    Permission("workers.publish", _FINANCE_OWNER_WRITE, "Chia sẻ nhân viên số cho bộ phận/tenant/hội sở"),
```
Sau đó: xoá `services/api/_workforce_permissions.py` + 2 dòng import `WORKFORCE_PERMISSION_KEYS` trong `routes_workers.py` / `routes_org_chart.py`.
*(`_FINANCE_OWNER_WRITE` = `("finance.tax_lead", "platform.admin")` — đúng bằng `PUBLISH_DEFAULT_ROLES` trong shim.)*

### 3.2 🔴 BLOCKING — `services/api/error_registry.py`: thêm 3 `ErrorDefinition`

Đang đăng ký tạm ở `_workforce_permissions.py::register_error_codes()`. Thêm vào `_DEFINITIONS` (cạnh nhóm `WORKER_*` dòng ~165-176) rồi xoá shim:

```python
    ErrorDefinition("WORKER_INVALID", "worker-invalid", ErrorCategory.VALIDATION, 422, False,
                    "Thông tin nhân viên số chưa hợp lệ", "The worker details are invalid"),
    ErrorDefinition("WORKER_FORBIDDEN", "worker-forbidden", ErrorCategory.PERMISSION, 403, False,
                    "Không có quyền sửa nhân viên số này", "You may not change this worker"),
    ErrorDefinition("WORKER_PUBLISH_FORBIDDEN", "worker-publish-forbidden", ErrorCategory.PERMISSION, 403, False,
                    "Không có quyền chia sẻ nhân viên số", "You may not share this worker"),
```
*(`WORKER_NOT_FOUND` / `WORKER_DUPLICATE` / `WORKER_SKILL_TYPE_UNKNOWN` đã có sẵn — tái dùng, không thêm.)*

### 3.3 🔴 BLOCKING (ảnh hưởng MỌI agent có paging) — `contracts/openapi/agentos-core.yaml`: `PageMeta` làm mọi `*Page` **bất khả thoả**

**Lỗi:** `PageMeta` có `additionalProperties: false`, và **6** schema compose nó qua `allOf` rồi thêm `items`:
`WorkerPage · SkillPage · RunPage · DevicePage · IssuePage · CatalogPage`.
JSON Schema đánh giá **từng nhánh `allOf` độc lập** ⇒ `items` là "additional property" với nhánh `PageMeta` ⇒ **không instance nào validate được**. Bằng chứng: `jsonschema.exceptions.ValidationError: Additional properties are not allowed ('items' was unexpected)` trên body `{"items": [], "next_cursor": null, "has_more": false}`.

**Fix đề xuất (1 dòng, sửa ở contract chứ không ở 6 router):**
```yaml
    PageMeta:
      type: object
      required: [next_cursor, has_more]
      properties: { … }
      # XOÁ dòng này — mọi *Page compose PageMeta qua allOf + items:
      # additionalProperties: false
```
Pin tại `services/tests/test_workforce_contract.py::test_page_schemas_carry_the_known_additional_properties_defect` (hiện `skip` + nêu lý do; **tự thành assertion thật** khi fix xong). `_page_validator` trong file đó validate theo **ý định** (union 2 nhánh + `additionalProperties: false` trên union) nên vẫn bắt field lạ ngay hôm nay và **không cần sửa khi contract được vá**.

### 3.4 🟡 `contracts/openapi/agentos-core.yaml`: bổ sung path `/workforce/org-chart`

Route đã tồn tại + đã đăng ký trong app nhưng **chưa có trong contract** (`paths` chỉ có `/catalog`, `/workers*`, `/skills*`, `/runs*`, `/devices*`, `/issues*`). Shape thực tế đang trả (đệ quy qua `children`):

```yaml
  /workforce/org-chart:
    get:
      operationId: get_org_chart
      summary: Organisation tree (Khối → Phòng → Bộ phận → Chức danh → Nhân viên số).
      tags: [workers]
      parameters:
        - name: tenant
          in: query
          required: false
          description: Only honoured for a cross-tenant (Head-Office) reader.
          schema: { type: string }
      responses:
        '200':
          description: Root org units, recursive through `children`.
          content:
            application/json:
              schema:
                type: array
                items: { $ref: '#/components/schemas/OrgChartNode' }
        '401': { $ref: '#/components/responses/Unauthorized' }
        '403': { $ref: '#/components/responses/Forbidden' }
```
```yaml
    OrgChartNode:
      type: object
      required: [org_unit_id, slug, name, kind, job_roles, workers, children, worker_count]
      properties:
        org_unit_id: { type: [string, 'null'] }      # null = bucket "Chưa thuộc bộ phận"
        tenant_id:   { type: [string, 'null'] }
        slug:        { type: string }
        name:        { type: string }
        kind:        { type: string, enum: [division, department, unit] }
        head_sub:    { type: [string, 'null'] }
        worker_count: { type: integer, minimum: 0 }
        job_roles:
          type: array
          items:
            type: object
            required: [job_role_id, name, default_skill_types, delegation_level, workers]
            properties:
              job_role_id: { type: string }
              name: { type: string }
              default_skill_types: { type: array, items: { type: string } }
              delegation_level: { $ref: '#/components/schemas/DelegationLevel' }
              workers: { type: array, items: { $ref: '#/components/schemas/OrgChartWorker' } }
            additionalProperties: false
        workers:  { type: array, items: { $ref: '#/components/schemas/OrgChartWorker' } }
        children: { type: array, items: { $ref: '#/components/schemas/OrgChartNode' } }
      additionalProperties: false
    OrgChartWorker:
      type: object
      required: [worker_id, display_name, visibility, workplace, delegation_level, status]
      properties:
        worker_id: { $ref: '#/components/schemas/WorkerId' }
        display_name: { type: string }
        visibility: { $ref: '#/components/schemas/Visibility' }
        workplace: { $ref: '#/components/schemas/Workplace' }
        delegation_level: { $ref: '#/components/schemas/DelegationLevel' }
        status: { $ref: '#/components/schemas/WorkerStatus' }
      additionalProperties: false
```
⚠️ `OrgChartWorker.worker_id` dùng `WorkerId` pattern `^wk_[0-9a-f]{8,32}$`, nhưng **persona carried của v2 có id chữ** (`reconcile_bi_cqt_v1`, `human_approver`). Hai lựa chọn cho B/integration: (a) nới pattern cho `OrgChartWorker` (`type: string`), hoặc (b) để ETL cấp lại id `wk_*` cho persona carried. **Chưa tự quyết** — xem §7 Open Question.

### 3.5 🟡 `services/runtime/migrations/` — DDL `cross_tenant_policies` (T-23 policy-as-DATA)

Code T-23 chạy được **ngay bây giờ** bằng code-default (`ho_access.DEFAULT_POLICY`) và degrade đúng khi bảng chưa có (test `test_a_db_fault_degrades_to_the_code_default`). Để admin **override bằng dữ liệu**, thêm DDL (đã dùng y nguyên trong test `test_workforce_ho_access.py::_policy_table`, chạy thật trên PG):

```python
    """
    CREATE TABLE IF NOT EXISTS cross_tenant_policies (
        id              TEXT PRIMARY KEY,                       -- 'ctp_' + hex
        tenant_id       TEXT NOT NULL,                          -- bên ĐỌC (vd 'ho')
        source_tenant   TEXT NOT NULL,                          -- bên BỊ ĐỌC
        org_unit_scopes JSONB NOT NULL DEFAULT '[]',            -- slug list; ["*"] = toàn tenant
        mode            TEXT NOT NULL DEFAULT 'read'
                        CONSTRAINT chk_cross_tenant_mode CHECK (mode IN ('read')),
        enabled         BOOLEAN NOT NULL DEFAULT TRUE,
        created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
        CONSTRAINT uq_cross_tenant_policies UNIQUE (tenant_id, source_tenant)
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_cross_tenant_policies_tenant "
    "ON cross_tenant_policies(tenant_id) WHERE enabled",
```
**KHÔNG seed row nào** — vắng row = dùng code-default (đã review). `mode` CHECK chỉ `'read'` để một row `write` không thể tồn tại (code cũng đã bỏ qua, đây là lớp thứ hai).

### 3.6 🟡 `services/runtime/migrations/tenants.py` + `services/runtime/tenant_registry.py` — gộp `frt` → `ho`

Code T-23 đã dùng `ho` ở mọi nơi (`ho_access.HO_TENANT`, `org_seed.ORG_TREE["ho"]`, `visibility='ho'` trong CHECK). Registry/seed **vẫn là `frt`** ⇒ cần đổi:

`migrations/tenants.py` seed:
```python
      ('ho',        'AgentOS', 'FRT · Hội sở',    'HO', '', 'active'),   # was ('frt', …, 'F', …)
```
+ thêm statement idempotent để DB đã chạy seed cũ không còn `frt`:
```python
    "UPDATE org_units SET tenant_id = 'ho' WHERE tenant_id = 'frt'",
    "UPDATE job_roles SET tenant_id = 'ho' WHERE tenant_id = 'frt'",
    "UPDATE workers   SET tenant_id = 'ho' WHERE tenant_id = 'frt'",
    "DELETE FROM tenants WHERE slug = 'frt'",
```
`tenant_registry.py::_SEED` (dòng ~52): đổi `{"slug": "frt", …, "logo": "F"}` → `{"slug": "ho", …, "logo": "HO"}`.
⚠️ `services/tests/test_tenant_registry.py::test_canonical_tenants_seeded` khẳng định tập slug hiện tại ⇒ stage integration sửa cùng lúc (file đó **không** thuộc agent nào trong wave).

### 3.7 🟢 `scripts/.code-health-size-baseline.tsv` — hạ ceiling (ratchet)

`services/api/routes_workers.py` từ **409 → 399 LOC** (đã trong budget 400). Dòng số 8 nên đổi `409` → `399`, hoặc **xoá hẳn dòng** (file đã đạt budget, không còn cần legacy ceiling). Khuyến nghị: **xoá dòng**.

## 4. API shape (đã verify bằng test đọc trực tiếp OpenAPI)

```
GET    /workers?org_unit&visibility&status&q&cursor&limit   → 200 WorkerPage
POST   /workers                                             → 201 Worker
GET    /workers/{worker_id}                                 → 200 Worker | 404
PATCH  /workers/{worker_id}                                 → 200 Worker | 403 | 404 | 409 | 422
POST   /workers/{worker_id}/transfer                        → 200 Worker | 403 | 404 | 422
POST   /workers/{worker_id}/archive                         → 200 WorkerLifecycleAck
GET    /workforce/org-chart?tenant                          → 200 [OrgChartNode]   (chưa có trong contract → §3.4)
GET    /skill-types · /skill-types/{id}/config-schema · /capabilities   (CARRIED, gate cũ)
```
- `WorkerPage` = `{items: Worker[], next_cursor: string|null, has_more: bool}` — paging **KEYSET** `(created_at DESC, worker_id DESC)`, cursor = base64 của sort key, fetch `limit+1` để tính `has_more`. Cursor hỏng ⇒ **422** (fail-loud, không âm thầm trả lại trang 1).
- `Worker` = **đúng** field list của schema (`additionalProperties: false`): `worker_id · display_name · job_role{id,name}|null · org_unit{id,slug,name,path[]}|null · owner_sub · manager_sub · visibility · workplace · delegation_level · status · workflows[] · usage|null · open_issues · created_at · updated_at`. **KHÔNG** trả `tenant_id` (khoá isolation nội bộ) và **KHÔNG** trả cột carried v2.
- `delegation_level` **policy-derived** từ `job_roles.default_delegation_level` (không nhận từ client; client gửi ⇒ 422).
- `org_unit.path` = recursive CTE lên gốc cây (breadcrumb).
- `usage` = runs 30 ngày (`runs_30d`, `ok_rate` = succeeded/total hoặc `null` khi 0 run, `last_run_at`). `open_issues` = issues `open|triaged|fixing` qua `workflows.worker_id`.
- Auth: `workers.read` (GET + org-chart) · `workers.write` (POST/PATCH/transfer/archive) · `workers.publish` (thêm, khi `visibility ∈ {department,tenant,ho}`). Ownership (owner/manager/admin) kiểm **trong handler**; cross-tenant **chỉ đọc** (`ho_access.assert_read_only`), ghi luôn vào tenant nhà (`writable_tenant`).
- Soft-delete: `POST /archive` → `status='archived'`; row vẫn tồn tại, mặc định bị ẩn khỏi list, tìm lại bằng `?status=archived`.

**Visibility predicate (một chỗ duy nhất, `roster_store._scope_sql`):** tenant cho phép (của mình + tenant policy cấp) **AND** (`visibility ∈ {department,tenant,ho}` OR `owner_sub IS NULL` OR owner/manager là người gọi); admin thấy tất cả trong phạm vi tenant.

## 5. Test — số thật

**EXIT GATE** (`-n 4`, PG thật):
```
AGENTOPS_TEST_PG_URL=… AGENTOS_DB_URL=$AGENTOPS_TEST_PG_URL .venv/bin/python -m pytest \
  services/tests/test_org_chart.py services/tests/test_workforce_*.py -n 4 -q
→ 95 passed, 1 skipped
```
| File | Tests | Kết quả |
|---|---|---|
| `test_workforce_org_seed.py` | 16 | 16 passed |
| `test_workforce_workers_api.py` | 32 | 32 passed |
| `test_workforce_contract.py` | 15 | 14 passed · **1 skipped** = contract defect §3.3 (nêu rõ lý do, không phải skip-để-xanh) |
| `test_workforce_ho_access.py` | 19 | 19 passed |
| `test_org_chart.py` | 14 | 14 passed |

**Test pre-existing bị contract change chạm — đã port + xanh:**
| File | Kết quả | Việc đã làm |
|---|---|---|
| `test_phase3_crud.py` | **25 passed** | `TestWorkersCRUD` port v2→v3 (10 test): `wk_` id · 201 · `WorkerPage` · `PATCH` · `/transfer` · `/archive`; thêm test "v2 body ⇒ 422" |
| `test_skill_work_routes.py` | **11 passed** | 2 assertion: list → envelope `WorkerPage`; get-by-id → shape `Worker` |
| `test_phase4a_registry.py` | **9 passed** | 1 assertion: `/workers` → envelope + required keys theo `Worker` |
| `test_sot_closeout_a1.py` + `test_error_contract_routes_departments.py` | **56 passed** (1 fail pre-existing, §6) | fix regression TD-0374 (xem §6.1) |
| `test_worker_sot_seed.py` + `test_rbac.py` | **48 passed** | không cần sửa |
| `test_worker_roster_resilient_load_pg.py` + 3 file persona | **53 passed** (4 fail pre-existing, §6) | không cần sửa |

**Test RED-khi-gỡ (bằng chứng logic mới có bảo vệ):** `test_seed_organisation_is_idempotent` · `test_validate_tree_rejects_a_bad_slug` · `test_department_store_no_longer_self_seeds` · `test_a_tampered_cursor_is_422_not_a_silent_first_page` · `test_cursor_paging_walks_every_row_exactly_once` · `test_a_db_row_can_never_widen_beyond_the_code_default` · `test_a_policy_row_cannot_open_the_wall_between_the_chains` · `test_an_ownerless_seeded_worker_is_visible_to_a_non_admin` · `test_response_never_leaks_internal_or_carried_columns` · `test_persona_placement_is_idempotent_and_never_overwrites_a_transfer`.

## 6. Đỏ sẵn có trên HEAD (chứng minh bằng `git worktree --detach HEAD`, KHÔNG do nhánh này)

| Test | Bằng chứng baseline |
|---|---|
| `test_sot_closeout_a1.py::TestBuilderKinds::test_kinds_from_validator` | chạy trên worktree HEAD `35e4362` sạch → **1 failed** (cùng AssertionError thứ tự `kinds`) |
| `test_marketing_personas.py` (4: `test_default_spec_validates[publish.post…]`, `test_default_spec_registry_maps_capability_to_spec`, `test_every_template_spec_is_valid`, `test_template_compiles_with_every_spec_bound`) | worktree HEAD sạch → **4 failed, 16 passed** (y hệt) |

→ nhánh này **không thêm net-new failure**. Đề nghị orchestrator ghi ledger §10.
*(Đỏ ghi ở bản handoff trước — `test_org_chart::test_org_chart_has_thirteen_teams_total` — đã biến mất vì file đó được viết lại trong scope T-1b.)*

### 6.1 Regression do tôi gây ra → đã FIX ngay (không ledger)

| Phát hiện | Gốc (tầng) | Fix |
|---|---|---|
| Gỡ `_ensure_seeded` ⇒ catalog phòng ban RỖNG ở mọi context không chạy boot seed → **6 test `TestDepartments` đỏ** (admin update 404, create không 409, `domain_for` None) | `departments_store` chỉ có fallback cho **DB error**, không cho "chưa seed" | **Read không bao giờ ghi** (giữ đúng tinh thần TD-0374): `_load_departments` + `get_department` degrade sang in-code seed khi bảng rỗng/không có row; **write** (`insert`/`update_fields`) gọi `_ensure_catalog()` → `org_seed.seed_platform_catalog` (một seeder duy nhất). → **56 passed** |
| Persona seeded (`visibility='personal'`, `owner_sub IS NULL`) **vô hình với mọi non-admin** → `GET /workers/automation_cqt_browser` 404 | Visibility predicate coi row **không có chủ** là "riêng tư với tất cả" — silent-wrong ở biên data↔policy, ảnh hưởng **mọi** row do ETL v2→v3 mang sang | Sửa ở **tầng generic** (`roster_store._scope_sql`): thêm `OR w.owner_sub IS NULL`. Write **không** nới (`may_write` vẫn chỉ owner/manager/admin). Thêm `assign_bootstrap_personas` set `visibility='tenant'` (nhân sự dùng chung của tenant). 3 test mới chốt cả 2 chiều |

## 7. Open Questions cho B (KHÔNG tự quyết)

1. **`OrgChartWorker.worker_id` vs `WorkerId` pattern** (§3.4): persona carried của v2 có id chữ (`reconcile_bi_cqt_v1`). (a) nới pattern cho org-chart, hay (b) ETL cấp lại id `wk_*`? Hiện code **không** validate id của row cũ (chỉ id MỚI theo `wk_`), nên cả 2 hướng đều mở.
2. **`visibility='department'` hiện được đọc ở phạm vi tenant-wide**: token mang mã phòng SSO (`Principal.departments`), **chưa** có map `viewer → org_units.id` (đến cùng ETL danh tính T-41). Thu hẹp sau này chỉ **bớt** row, không bao giờ thêm — đã ghi debt (§8, TD mới #2). Xác nhận cách thu hẹp khi T-41 xong?
3. **`CROSS_TENANT_READ_ENABLED = False`** (hard-coded, không phải env): theo B "đọc chéo live chỉ sau khi RLS enforce thật". Bật = sửa code có review. Đúng ý B?

## 8. Nợ phát hiện (đề nghị orchestrator ghi `docs/techdebt/TECHDEBT.md`)

| Sev | Area | Mô tả | Fix đề xuất |
|---|---|---|---|
| P1 | api | `PageMeta.additionalProperties: false` làm **6** `*Page` schema bất khả thoả (§3.3) — mọi agent có paging đều đụng | Xoá 1 dòng trong contract; test đã pin sẵn |
| P2 | api | `visibility='department'` đọc ở phạm vi tenant-wide vì chưa có map viewer→org_unit (OQ #2) | Thu hẹp khi T-41 xong |
| P2 | api | 3 permission row + 3 error code đang đăng ký tạm trong `_workforce_permissions.py` | Áp §3.1 + §3.2 rồi **xoá** module shim |
| P2 | infra | ~90 database rác trong `agentos-test-pg` + `max_connections=100` ⇒ test flaky khi chạy song song | Dọn `agentos_t_*`/`agentos_tmpl_*`/`agentos_flip_*` khi không ai chạy; hoặc nâng `max_connections` |
| P3 | api | `/skill-types` + `/capabilities` vẫn nằm trong `routes_workers.py` (không thuộc contract `/workers`; thực chất là catalog kỹ năng) | Chuyển sang router của agent `skills` khi thuận tiện — tránh conflict nên KHÔNG làm trong wave này |
| P3 | api | `tenant_registry.py::_SEED` + `migrations/tenants.py` còn `frt` (§3.6) | Áp integration request #6 |

## 9. Files changed (toàn bộ, đã `git status` xác nhận)

**TẠO MỚI (9)**
| File | LOC | Budget |
|---|---|---|
| `services/runtime/workers/org_seed.py` | 455 | 500 ✅ |
| `services/runtime/workers/roster_store.py` | 405 | 500 ✅ |
| `services/runtime/workers/roster_shape.py` | 187 | 500 ✅ |
| `services/runtime/workers/ho_access.py` | 263 | 500 ✅ |
| `services/api/_workforce_permissions.py` | 177 | 500 ✅ (tạm, §3.1/§3.2) |
| `services/tests/test_workforce_org_seed.py` | 220 | 800 ✅ |
| `services/tests/test_workforce_workers_api.py` | 412 | 800 ✅ |
| `services/tests/test_workforce_contract.py` | 305 | 800 ✅ |
| `services/tests/test_workforce_ho_access.py` | 206 | 800 ✅ |

**VIẾT LẠI (3):** `services/api/routes_workers.py` 409→**399** (budget 400 ✅, ratchet §3.7) · `services/api/routes_org_chart.py` 107→**221** · `services/tests/test_org_chart.py` 110→**202**
**SỬA (2):** `services/runtime/workers/worker_seed.py` 148→**195** (hook org seed + persona homing) · `services/runtime/departments_store.py` 400→**424** (gỡ TD-0374 + fail-safe "chưa seed")
**XOÁ (1):** `services/api/_worker_skill_type.py` — **TD-0372 đóng** (0 consumer còn lại, đã grep)
**PORT TEST của chính surface này (3):** `services/tests/test_phase3_crud.py` · `test_skill_work_routes.py` · `test_phase4a_registry.py`

**KHÔNG chạm:** `app.py` · `permissions.py` · `error_registry.py` · `contracts/**` · `migrations/**` · `tenant_registry.py` · `nav.ts`/FE · `docs/architecture/**` · repo `frt-aix-bo` · cluster `kind-ho-agentops`/`kind-frt-data`.

## 10. Chốt §13.4 drift check

`git diff --stat` + `git status` khớp đúng bảng §9; **không** file nào ngoài danh sách §1b. Không thêm cờ/tham số/endpoint/trang nào ngoài spec (3 thứ cần ngoài scope đã thành INTEGRATION REQUEST hoặc Open Question, không tự làm). Mọi symbol/bảng/cột dùng đều đã grep xác nhận tồn tại (hoặc ghi rõ "tạo mới" + kèm DDL trong §3.5). Không commit, không push.
