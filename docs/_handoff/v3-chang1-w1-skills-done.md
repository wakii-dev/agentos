# v3 · Chặng 1 · Wave 1 — slice `skills` (T-27 + T-31) — HANDOFF

> Repo `/Users/koi/Documents/workspaces/agentos` (remote `…/aix-bo/agentos.git`) · HEAD `35e4362`
> Spec `docs/specs/v3-digital-workforce.html` (B duyệt) · SDD `docs/design/v3-digital-workforce-sdd.html` ch.1 (§1.4 state machine · §1.5 version/pin · §1.10 API · §1.11 file plan)
> Luật: `docs/_handoff/v3-chang1-wave1-brief.md` + `.kiro/steering/rules.md` §0 §3 §5 §6 §13
> **Trạng thái: CODE XONG · TEST XANH (192) · CHƯA COMMIT · CHƯA E2E qua ingress (chặn bởi IR-S3)**

## 0 · Nguồn sự thật đã đọc trước khi viết (§13.1)

| Thứ | Đã verify bằng | Kết luận |
|---|---|---|
| Bảng `skills` · `skill_versions` · `skill_types` | `migrations/_core_ddl_workforce.py:210-335` | ĐÃ CÓ — **không tạo DDL nào** |
| `upgrade_proposals` · `issues` · `workflow_versions.skill_refs` | `migrations/_core_ddl_lifecycle.py:95,251` | ĐÃ CÓ |
| `skill_recordings` + `skill_recording_versions` (copy-on-write) | `_core_ddl_workforce.py:287-335` | ĐÃ CÓ |
| `workflow_schedules.status` | `_core_ddl_lifecycle.py:127-149` | ĐÃ CÓ (dùng cho chặn archive) |
| Vocabulary trạng thái | `migrations/_status_vocab.py:82-131` | skills `draft·tested·published·deprecated·archived` · recordings thêm `needs_rerecord` · upgrade_proposals `open·accepted·deferred·rejected` |
| Hợp đồng route + shape | `contracts/openapi/agentos-core.yaml:267-461` | path + field theo contract (`skill_id`, `SkillPage{items,next_cursor,has_more}`, `SkillVersion.version_id`, `SkillLifecycleAck`) |
| Khuôn route v3 | `routes_workers.py`, `routes_recording_versions.py` | `APIRouter` KHÔNG prefix `/api`, `Depends(require_permission(...))`, `store._conn/_exec/_json/_row`, `store.audit(...)` |
| Validator spec kỹ năng (canonical) | `services/runtime/specs/validator.py:372 validate_skill_spec` | dùng lại — KHÔNG viết validator thứ hai |
| Ý tưởng gate signature | `services/api/_intake_definition.py:31 dry_run_gate_signature` | ký theo op-chain ⇒ chữ ký **tự kiểm được** |
| Duyệt người cho L≥3 | `services/runtime/workers/delegation_hint.py:11 requires_human_approval` | dùng lại (không tự tính L) |
| Gap "loại kỹ năng đã duyệt chỉ ở RAM" | `skill_types/proposals.py:243` + `skill_type_store.py:264` (bỏ qua row code không đăng ký) | đúng chỗ phải sửa cho T-31 |
| Boot hook sẵn có | `services/api/_app_bootstrap.py:160` gọi `skill_type_store.seed_and_load_registry()` | ⇒ "nạp lúc boot" **không cần sửa `app.py`** |

## 1 · Deliverables — 100% ✅ (code + test + đo thật)

| T | Deliverable | File (LOC) | Trạng thái |
|---|---|---|---|
| T-27 | semver · definition-hash · gate-signature · infer-bump (pure) | `services/runtime/skills/versioning.py` (173) | ✅ |
| T-27 | row shaping · visibility scope SQL · cursor · field validation | `services/runtime/skills/rows.py` (241) | ✅ |
| T-27 | CRUD · list scoped + keyset page · versions · cổng `tested` | `services/runtime/skills/store.py` (392) | ✅ |
| T-27 | publish · deprecate · archive · unarchive · clone (+lineage) | `services/runtime/skills/lifecycle.py` (326) | ✅ |
| T-27 | dependents (từ `skill_refs`) + đề nghị nâng cấp (generic) | `services/runtime/skills/dependents.py` (186) | ✅ |
| T-27 | taxonomy lỗi (404/403/409/422) | `services/runtime/skills/__init__.py` (67) | ✅ |
| T-27 | routes CRUD + versions (contract-exact) | `services/api/routes_skills.py` (214) | ✅ |
| T-27 | routes tested/publish/deprecate/archive/unarchive/clone/dependents | `services/api/routes_skills_lifecycle.py` (250) | ✅ |
| T-27 | gate quyền + resolve caller + map lỗi | `services/api/_skills_access.py` (136) | ✅ |
| T-27 | catalog quyền `skill.*` (9 key, dạng DATA) | `services/api/_skill_permissions.py` (115) | ✅ (nối registry ⇒ IR-S3) |
| T-27 | **picker wizard đọc catalog kỹ năng** | `GET /skills?status=published` (nguồn DUY NHẤT) | ✅ |
| T-31 | `tested` thật — promote ở ĐÚNG MỘT chỗ ghi test-result | `runtime/skills/recording_lifecycle.py` + `routes_recording_library.py::_persist_test_result` | ✅ |
| T-31 | copy-on-write khi `active` + snapshot `skill_recording_versions` | `recording_lifecycle.py` + `routes_recording_versions.py` (PUT) | ✅ |
| T-31 | rollback / rerecord ⇒ `upgrade_proposals` | `routes_recording_versions.py` | ✅ |
| T-31 | audit có `tenant_id` trên mọi bề mặt recording đã chạm | `routes_recording_versions.py` (3 chỗ) | ✅ |
| T-31 | persist loại kỹ năng đã duyệt + **nạp lúc boot** | `skill_types/skill_type_store.py` (`record_approved`, `_register_persisted`) + `proposals.py::approve_proposal` | ✅ |
| — | test | 6 file, **192 passed** | ✅ |

## 2 · Bằng chứng (lệnh đã chạy, số thật)

```
# EXIT GATE (đúng lệnh brief)
AGENTOPS_TEST_PG_URL=postgresql://agentos:agentos@127.0.0.1:5434/agentos_test \
AGENTOS_DB_URL=$AGENTOPS_TEST_PG_URL .venv/bin/python -m pytest \
  services/tests/test_skills_*.py services/tests/test_recording_lifecycle_*.py -n 4 -q
→ 192 passed, 4 warnings in 37.50s

# legacy_name_gate trên 22 file của tôi          → exit 0
# ruff check trên 22 file của tôi                → All checks passed
# secret-scan.sh trên 22 file của tôi            → BLOCK=0 WARN=0 INFO=0 → CLEAN
# budget §6.2: routes_skills 214 · routes_skills_lifecycle 250 · routes_recording_versions 250 (≤400)
#              skills/store 392 · skill_type_store 460 (≤500) · test lớn nhất 485 (≤800)
#              routes_recording_library 700 ≤ 771 (trần baseline .code-health-size-baseline.tsv:13)
```

**ĐỎ-KHI-GỠ — đã đo thật (10/10 đỏ), không suy luận:**

| Bản sửa bị gỡ | Kết quả |
|---|---|
| `promote_tested` khỏi `_persist_test_result` | 1 failed |
| `IMMUTABLE_STATUSES = ("active",)` → `()` | 2 failed |
| rollback không tạo `upgrade_proposals` | 1 failed |
| `record_approved` khỏi `approve_proposal` | 1 failed |
| `_register_persisted` khỏi boot | 1 failed |
| publish không cần gate tested | 2 failed |
| publish không cần approver | 2 failed |
| chữ ký gate không được verify | 1 failed |
| archive không chặn tham chiếu active | 2 failed |
| bỏ guard `jsonb_typeof` ở query dependents | 1 failed |

Harness: `/tmp/red_when_removed.py` (patch → chạy test → **revert**; đã kiểm `grep RED-CHECK` = 0 sau khi chạy).

## 3 · Lỗi THẬT bắt được khi làm (root cause theo tầng — §13.3)

| # | Lỗi | Gốc (tầng) | Sửa |
|---|---|---|---|
| 1 | Cửa sổ grace so sánh **chuỗi ISO** giữa hai offset khác nhau (PG trả `+00`, app `+07`) ⇒ archive có thể lọt giữa grace | biên serialize trong `lifecycle` | `_grace_deadline()` trả `datetime` aware, so sánh datetime; `_grace_until()` chỉ để hiển thị |
| 2 | `latest_semver` nếu sort chuỗi thì `1.10.0 < 1.9.0` ⇒ publish **lùi** version | `versioning` | parse numeric; test ghim đúng cặp 1.9.0/1.10.0 (`test_latest_is_numeric_not_lexicographic`, `test_versions_are_listed_newest_first_by_semver`) |
| 3 | `jsonb_array_elements(skill_refs)` **raise** khi một row không phải array ⇒ 1 row hỏng làm chết mọi read dependents của tenant | biên DB ↔ query | `CASE WHEN jsonb_typeof(...)='array' … ELSE '[]'` + test `test_a_malformed_skill_refs_row_does_not_break_the_read` |
| 4 | Thứ tự kiểm trong `publish_skill` nếu để transition trước gate ⇒ người sửa sau khi trial xanh nhận thông báo vô dụng | thứ tự luật trong lifecycle | archived → **cổng tested** → approver → transition; cả 2 nhánh cùng một thông điệp hành động (`test_editing_after_a_green_trial_closes_the_gate_again`) |
| 5 | `transform` là **L3** ⇒ fixture test ban đầu sai giả định "publish cá nhân tự duyệt" | giả định của test, KHÔNG phải code | tách `ORDINARY_TYPE="mapping"` (L1) / `HIGH_DELEGATION_TYPE="transform"` (L3); giữ nguyên hành vi đúng của SDD |
| 6 | `record_approved` nếu bắt mọi exception sẽ nuốt mất "đã duyệt nhưng không lưu" | tầng store | chỉ tha `psycopg.errors.UndefinedTable` (DB chưa migrate) → WARNING; mọi lỗi khác **raise** (2 test ghim) |

## 4 · Quyết định tự chọn (Autonomous — cần B phê chuẩn)

| # | Chỗ mơ hồ | Lựa chọn | Vì sao |
|---|---|---|---|
| AD-1 | Bản nháp spec lưu ở đâu? Bảng `skills` **không có** cột `draft_spec_json` | Không phát minh cột: **capture = một row `skill_versions`** (đúng `POST /skills/{id}/versions` của contract); "đã publish" = `skills.status` + `current_version_id` | 0 DDL mới; sửa spec không bao giờ ghi đè bản mà một run đang ghim |
| AD-2 | `gate_signature` là chuỗi tuỳ ý? | **Tự kiểm được**: `gate_signature(spec) = sha256(operations)`; `POST …/tested` phải khớp chữ ký server tính lại ⇒ lệch = 409 | Độ tin cậy từ **Validation deterministic**, không từ "tin client" (§0 invariant 2). T-26 import chung hàm này |
| AD-3 | "gate còn hạn" (TTL) | **Hoãn**: hiệu lực hiện ràng theo *nội dung* (sửa ⇒ version mới ⇒ chữ ký NULL ⇒ gate đóng). TTL theo thời gian cần cột `gate_signed_at` ⇒ **IR-S2** | Ràng buộc mạnh nhất (đúng chain) đã enforce; không bịa format chữ ký để nhét timestamp |
| AD-4 | `deprecated_at` / grace 30 ngày (không có cột) | Đọc từ **audit_events** (`skill.deprecated`), vì đó là bản ghi bền của *thời điểm quyết định*; `updated_at` sẽ bị lệch mỗi lần sửa metadata | Không cột mới, không timestamp thứ hai để lệch (test ghim: sửa tên không dịch grace) |
| AD-5 | Publish scope `department+` / L≥3 cần approver — approver là ai? | Quyền **`skill.publish_wide`** qua ma trận RBAC (`has_skill_permission`), KHÔNG hardcode tuple role tại call-site | B có thể remap không cần redeploy; không fork catalog quyền |
| AD-6 | Quyền `skill.*` chưa có trong `permissions.py` (file cấm sửa) | `_skill_permissions.py` khai **DATA** + `_skills_access.require_skill_permission` tự rơi về **đúng code-default fallback** của `require_permission` tới khi IR-S3 nối | **KHÔNG mutate `PERMISSIONS` lúc import** (sibling `_workforce_permissions.py:110` làm thế và đang làm đỏ 2 test rbac — xem §7). Có test ghim: registry không bị thêm key, và gate chuyển sang evaluator canonical ngay khi key được đăng ký |
| AD-7 | Phạm vi `department` không có bảng user↔org-unit | **Fail-closed**: chỉ owner + `head_sub` của unit + admin thấy. Hệ quả là *chia sẻ thiếu* (hiện rõ, sửa được), không phải *lộ* cho cả chain | §0 invariant 4; nới đúng 1 predicate khi T-1/T-23 có map (IR-S6) |
| AD-8 | Picker wizard cần endpoint riêng? | KHÔNG — `GET /skills?status=published` (contract đã có param `status`) | §13.1.6 phạm vi tối thiểu; không mint `usable_only` trên route (store vẫn có cờ cho T-30) |
| AD-9 | `POST …/versions` lặp nội dung trả 200 hay 201? | **201 luôn** (contract không khai 200), idempotent bên dưới (cùng `definition_hash` ⇒ trả version cũ) | Status không khai = phá contract |
| AD-10 | `publish`/`deprecate` trả thêm `approval` / `upgrade_proposals`? | **KHÔNG** — route trả đúng `SkillLifecycleAck` (`additionalProperties:false`). Thông tin giàu hơn nằm ở audit + bề mặt upgrade-proposal | Một nguồn cho mỗi fact |
| AD-11 | Clone sang scope chia sẻ? | Chỉ `personal`; muốn chia sẻ thì publish (có approver) ⇒ 409 kèm hướng dẫn | Fork chưa có trial riêng |
| AD-12 | RAI checklist cho L3+ | Enforce **approver** (deterministic) + trả cờ `rai_checklist_required` trong audit/verdict; đính kèm artefact checklist là việc governance | Không lấn scope, không giả vờ đã có |

## 5 · Hợp đồng ở biên (shape — cho T-26 / T-30 / T-32 / FE)

```jsonc
// GET /skills?skill_type=&visibility=&status=&q=&cursor=&limit=   → SkillPage
{ "items": [ { "skill_id":"skl_…", "skill_type":"mapping", "name":"…", "description":"",
               "owner_sub":"…", "org_unit": {"id":"ou_…","slug":"ke-toan","name":"…"}|null,
               "visibility":"personal|department|tenant|ho",
               "status":"draft|tested|published|deprecated|archived",
               "current_version":"1.0.0"|null, "current_version_id":"skv_…"|null,
               "replaced_by":null, "based_on":null, "forked_from_version":null,
               "created_at":"ISO", "updated_at":"ISO" } ],
  "next_cursor": "…"|null, "has_more": false }
// ⚠️ `usage` + `open_issues` CỐ Ý KHÔNG có (contract để optional): usage = T-30, issue count = T-29.

// POST /skills (SkillCreate) → 201 Skill · PATCH /skills/{id} (SkillPatch) → 200 Skill
// PATCH KHÔNG nới được scope → 409 "…use POST /skills/{skill_id}/publish…"
// DELETE /skills/{id} → 200 {"skill_id","deleted":true}  (chỉ nháp chưa từng publish; đã publish ⇒ 409)

// GET /skills/{id}/versions → [SkillVersion]  (mới nhất trước, theo SEMVER)
{ "version_id":"skv_…", "skill_id":"skl_…", "version":"1.0.0",
  "definition_hash":"<sha256>", "gate_signature":"<sha256>"|null,
  "changelog":"", "published_by":"…", "published_at":"ISO" }
// ⇒ FE suy ra "publish được chưa" = version mới nhất có gate_signature;
//    "có thay đổi chưa publish" = version mới nhất ≠ skills.current_version_id. KHÔNG cờ song song.

// POST /skills/{id}/versions {spec, changelog?, bump?} → 201 SkillVersion (idempotent theo nội dung)
// POST /skills/{id}/tested  {version, gate_signature} → 200 {skill_id,version,status:"tested",gate_signature}
//      gate_signature = services.runtime.skills.versioning.gate_signature(spec)  ← T-26 dùng ĐÚNG hàm này
// POST /skills/{id}/publish {version, visibility?} → 200 SkillLifecycleAck | 403 (cần approver) | 409 (gate chưa đạt)
// POST /skills/{id}/deprecate {reason, replaced_by?} → 200 SkillLifecycleAck
// POST /skills/{id}/archive {reason?, force?}        → 200 SkillLifecycleAck | 409 (còn tham chiếu / trong grace)
// POST /skills/{id}/unarchive {reason}               → 200 SkillLifecycleAck (admin)
// POST /skills/{id}/clone {name?, visibility?}       → 201 Skill (draft personal, có lineage)
// GET  /skills/{id}/dependents?active_only=          → { dependents:[{workflow_id,workflow_version_id,
//        workflow_version,workflow_name,workflow_status,owner_sub,pinned_version}], count,
//        active_schedules:[{schedule_id,workflow_id,cron,pin_policy}], open_proposals:[…] }

// ⚠️ BREAKING cho FE (T-31): PUT /skills/{skill_id}/recordings/{recording_id}
//    khi recording đang `active` KHÔNG sửa tại chỗ nữa:
{ "ok":true, "copy_on_write":true,  "recording_id":"rec_MỚI", "version":4,
  "parent_recording_id":"rec_cũ", "status":"draft" }   // FE PHẢI chuyển sang recording_id MỚI
{ "ok":true, "copy_on_write":false, "recording_id":"rec_cũ" }           // các trạng thái khác
// POST …/rollback  → { ok, recording_id, status:"active", version, upgrade_proposals:[…], dependents_notified }
// POST …/rerecord  → { recording_id, version, parent_recording_id, upgrade_proposals:[…], dependents_notified }
```

## 6 · INTEGRATION REQUESTS (stage integration phải áp)

**IR-S1 — `contracts/openapi/agentos-core.yaml`** (bổ sung path T-27 mà document chưa có; 5 path + 1 method):

```yaml
# /skills/{skill_id}  → thêm method delete  (hard-delete nháp chưa publish; 409 nếu đã publish)
# /skills/{skill_id}/tested      POST {version, gate_signature}  → 200
# /skills/{skill_id}/archive     POST {reason?, force?}          → 200 SkillLifecycleAck
# /skills/{skill_id}/unarchive   POST {reason}                   → 200 SkillLifecycleAck
# /skills/{skill_id}/clone       POST {name?, visibility?}       → 201 Skill
# /skills/{skill_id}/dependents  GET  ?active_only=              → 200 (shape ở §5)
```
Mọi path/field đã có trong document thì code theo **đúng** document (đã verify từng field, xem test `test_skills_routes.py::TestCrud::test_returns_exactly_the_contract_fields`).

**IR-S2 — DDL (chỉ khi B muốn TTL cho gate):** `ALTER TABLE skill_versions ADD COLUMN gate_signed_at TIMESTAMPTZ` (+ `gate_signed_by TEXT`) để hiện thực "chữ ký gate **còn hạn**" theo thời gian (AD-3). Hiện chưa cần cho bất kỳ test/flow nào.

**IR-S3 — `services/api/permissions.py`** (1 dòng splat; test `TestPermissionCatalog` đã chứng minh nó qua được `_assert_defaults_valid()`):

```python
from ._skill_permissions import skill_permissions   # cạnh các import hiện có

_PERMISSION_LIST: tuple[Permission, ...] = (
    ...,
    *skill_permissions(Permission, _ALL_ROLES),
)
```
9 key: `skill.read · skill.create · skill.edit · skill.clone · skill.publish · skill.deprecate · skill.delete` (open_to_all) · `skill.publish_wide` (approver+admin) · `skill.unarchive` (admin_floor).
**Kéo theo** (2 test ghim tay, KHÔNG phải file của tôi nên tôi không sửa):
- `services/tests/test_rbac_matrix.py::_EXPECTED_DEFAULTS` + `_ADMIN_CLASS` ← thêm 9 key, `skill.unarchive` vào `_ADMIN_CLASS`;
- `services/tests/test_rbac_open_to_all.py::_OPEN_TO_ALL` ← thêm 7 key open-to-all.

**IR-S4 — `services/api/app.py`** (2 dòng):

```python
from . import routes_skills, routes_skills_lifecycle  # noqa: E402
app.include_router(routes_skills.router)
app.include_router(routes_skills_lifecycle.router)
```

**IR-S5 — worker boot nạp loại kỹ năng đã duyệt.** API đã có (`_app_bootstrap.py:160`). Worker (`services/runtime/worker_activities.py:196` chỉ nạp roster worker) **chưa** gọi `skill_type_store.seed_and_load_registry()` ⇒ worker không biết loại do proposal duyệt. Thêm 1 lệnh gọi fail-safe cạnh `workers.worker_seed.seed_and_load_registry`.

**IR-S6 — T-1/T-23 (map user ↔ org-unit).** Khi có bảng thành viên org-unit, nới đúng 1 predicate trong `runtime/skills/rows.py::visibility_scope` (nhánh `department`, hiện chỉ `head_sub` — fail-closed theo AD-7). Scope `ho` đọc chéo tenant cũng chờ T-23 (hiện `ho` chỉ thấy trong tenant của nó).

**IR-S7 — T-26 (ghim phiên bản / trial).** Trial xong gọi `POST /skills/{id}/tested {version, gate_signature}` với `gate_signature = services.runtime.skills.versioning.gate_signature(spec)` — **import hàm đó, đừng tự hash** (server tính lại và so khớp). Run ghim kỹ năng đọc `GET /skills/{id}/versions` (bản bất biến).

**IR-S8 — T-30 (catalog).** Nguồn catalog kỹ năng = `services.runtime.skills.store.list_skills(..., usable_only=True)`; KHÔNG query bảng `skills` trực tiếp từ `routes_catalog.py` (scope nằm trong `rows.visibility_scope`).

**IR-S9 — T-28/T-29/T-32 (upgrade proposals).** Tôi **chỉ TẠO** đề nghị (`dependents.propose_upgrades`, generic theo `dep_kind` skill|recording). Route `GET /upgrade-proposals` + `accept|defer` thuộc T-28 (SDD §1.10) — đọc qua `dependents.open_proposals(...)`, đừng viết query thứ hai.

## 7 · Test đỏ SẴN trên baseline (không phải của nhánh này — đã chứng minh)

Chạy `git worktree add --detach tmp/wt-head HEAD` rồi chạy đúng các file đó trên HEAD sạch (worktree đã xoá sau khi đo):

| Test | Trên HEAD sạch | Kết luận |
|---|---|---|
| `test_skill_types_registry.py::test_registry_has_13_types` | **đỏ** | đỏ sẵn (registry v3 có 17 loại) |
| `test_skill_types_registry.py::test_api_list_skill_types` | **đỏ** | đỏ sẵn |
| `test_v2_setup_recording_contracts.py::test_v2_columns_and_params_exact_envelopes` | **đỏ** | đỏ sẵn (KHÔNG do đổi PUT của T-31) |
| `test_sot_closeout_a1.py::TestBuilderKinds::test_kinds_from_validator` | **đỏ** | đỏ sẵn |

**Đỏ do SIBLING trong working tree (không phải tôi) — cần orchestrator xử lý:**

| Test | Nguyên nhân (đã verify) |
|---|---|
| `test_rbac_matrix.py::test_every_migrated_tuple_has_a_permission`, `test_rbac_open_to_all.py::test_exactly_the_intended_perms_are_open_to_all` | `services/api/_workforce_permissions.py:110` **mutate `permissions.PERMISSIONS` lúc import** (gọi ở `:169`), và `routes_workers.py`/`routes_org_chart.py` import nó ⇒ `app.py` import là registry bị đổi ⇒ 2 test ghim tay đỏ. Verify: `import services.api.routes_workers` làm `len(PERMISSIONS)` 54→59. Khuyến nghị: integration splat cả 2 bộ quyền vào `_PERMISSION_LIST` rồi **bỏ** `register_rows()` import-time (đúng cách IR-S3 làm). |
| `test_skill_types_registry.py::test_api_get_config_schema_404`, `test_sot_closeout_a1.py::TestDepartments::*` (6) | `routes_workers.py` + `departments_store.py` đang sửa bởi slice `workforce-be` |

Kiểm chứng tôi không gây ra: `import` 4 module của tôi ⇒ **"keys added to the shared registry: NONE"**; chạy riêng `test_rbac_*` có/không có file test của tôi ⇒ kết quả y hệt.

## 8 · Nợ phát hiện (orchestrator ghi ledger `docs/techdebt/TECHDEBT.md`)

| Sev | Area | Mô tả | Fix đề xuất |
|---|---|---|---|
| P2 | api | `/skills/*` trả 404/409/422 bằng `HTTPException` thuần — chưa qua error-contract (`api/error_registry.py` không thuộc FILES TO WRITE của tôi, và là hot-spot nhiều slice) | thêm `SKILL_NOT_FOUND/SKILL_CONFLICT/SKILL_GATE_CLOSED` vào `error_registry`, đổi `_skills_access.skill_errors` sang `workflow_problem` |
| P2 | contracts | **Hai bản schema spec kỹ năng**: `contracts/schemas/skill-spec.schema.json` (contract) vs `services/runtime/specs/schemas/skill_spec.schema.json` (validator đang chạy). Tôi dùng bản runtime (đường thực thi canonical) | hợp nhất 1 bản, bản còn lại `$ref` |
| P2 | runtime | `definition_hash`/semver cho **workflow** (T-26) và cho **skill** là hai hiện thực song song nếu T-26 không import `runtime/skills/versioning` | T-26 tái dùng module này |
| P3 | runtime | `dependents` quét `workflow_versions` không có index trên `skill_refs` (GIN) — hiện dữ liệu nhỏ | thêm GIN index khi số version lớn |
| P2 | test-infra | PG test port 5434 dùng chung bởi nhiều slice song song ⇒ `server closed the connection unexpectedly` lúc cao điểm (đã gặp 1 lần, chạy lại là xanh); còn **35 DB `agentos_t%` rác** từ các lần chạy trước | tăng `max_connections` hoặc mỗi slice một container; thêm bước dọn DB rác |

## 9 · CÒN LẠI (chưa làm — KHÔNG tuyên bố done phần này)

1. **E2E thật qua ingress kind** (§1 bước 7 / §5.8): **chưa chạy** — chặn bởi IR-S4 (router chưa vào `app.py`) + IR-S3 (quyền chưa vào registry). Thứ tự đúng: integration áp IR-S3/IR-S4 → `./scripts/deploy-fast.sh api worker` → `curl -sk --resolve agentos.test:8443:127.0.0.1 https://agentos.test:8443/api/skills` (401 ⇒ route OK + RBAC; 404 ⇒ sai prefix).
2. **Senior review (§8)**: chưa spawn reviewer (orchestrator stage D).
3. **Commit**: chưa commit (đúng brief — không commit trong stage; working tree còn file của ≥5 slice khác).
4. **B phê chuẩn AD-1…AD-12**, đặc biệt AD-5/AD-6 (ai được duyệt publish rộng) và AD-7 (department fail-closed).
5. **T-30/T-32** sẽ cần `usage` + `open_issues` trên `Skill` (tôi cố ý để trống, xem §5).
