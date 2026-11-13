# v3-digital-workforce — Chặng 0b / agent `migrations` (T-33) — DONE

> Task: **T-33** (schema mới AgentOS, một chủ DDL) · Ngày **2026-10-15** · Repo `/Users/koi/Documents/workspaces/agentos`
> Plan: `docs/specs/v3-digital-workforce.html` (B duyệt 2026-10-14) · Thiết kế: SDD **ch.2.3** (+ ch.1.9, ch.5.3) · ADR-0058, **ADR-0069** · Bản đồ tên: `contracts/naming-map.json`
> Đọc trước khi dùng: **§4 Lệch & quyết định tự chọn** (có 1 deviation phải đóng trước go-live) và **§5 Hợp đồng ở biên** (việc bắt buộc của chặng tích hợp / T-26 / T-2).

## 1. Exit gate — output thật

```
[gate 1] grep -r 'RENAME' services/runtime/migrations services/runtime/migrations_*.py services/runtime/migrate.py | wc -l
RENAME occurrences = 0

[gate 2] python3 -c 'import services.runtime.migrate'
import services.runtime.migrate OK

[gate 3] migrate ×2 trên DB TRẮNG (DB tạm agentos_mig_check, PG cluster ns ho-agentops-infra qua port-forward,
         creds lấy từ Secret postgres-postgresql, KHÔNG in ra; DB đã DROP sau khi chạy)
--- run 1 ---  INFO agentos.migrate migrate: OK — schema up to date (version=unknown)
--- run 2 ---  INFO agentos.migrate migrate: OK — schema up to date (version=unknown)
public tables: 117
columns like '%agent%': 0
old-name tables (agent*/departments): 0
ledger rows (schema_migrations): 2

[gate 4] scan bảo mật (chỉ file của chặng này)
BLOCK=0  WARN=0  INFO=0 — CLEAN

[gate 5] scripts/lint-guardrails.sh --staged → 0 dòng liên quan migrations
         (os.environ/os.getenv: PASS · CORS: PASS · SQLite: PASS · bare except: 0 trong file của tôi)

[gate 6] size budget (500 LOC): file lớn nhất là migrations/__init__.py = 451
```

**Kiểm hành vi (không chỉ DDL chạy được):**

```
OK  immutability trigger fired: workflow_versions is immutable (id=wv_t)
OK  non-definition UPDATE allowed (changelog)
OK  runs.workflow_version_id FK rejects a dangling version
OK  edge_jobs rejects kind='op' (no interpreter on the machine)
OK  edge_jobs accepts kind='replay_web'
OK  run_steps typed machine columns: ('dev_1', 'ej_1', 'wk_t', 'degraded')
```

Đối tượng đã verify trên DB thật: `chk_edge_jobs_kind · chk_edge_jobs_status · chk_issues_kind · chk_issues_status ·
chk_run_steps_status · chk_runs_status · chk_skills_status · chk_skills_visibility · chk_workers_level ·
chk_workers_status · chk_workers_visibility · chk_workers_workplace · chk_workflows_status · chk_workflows_visibility`;
`uq_workflow_versions = UNIQUE (workflow_id, version)`, `uq_run_steps`, `uq_edge_jobs_run_step`;
trigger `workflow_versions_immutable`, `trg_workers_updated_at`, `trg_tasks_updated_at`;
FK của `runs` → `workflows(id)`, `workflow_versions(id)`, `workers(worker_id)`, `runs(run_id)`;
`workers.archetype` **không tồn tại**.

## 2. Một chủ DDL + danh sách bảng cuối

`services/runtime/migrations/agentos_core.py::apply_postgres` chạy **ĐẦU TIÊN** trong `_apply_all` (và trong
`migrations_run.apply_up`), nên mọi bước sau có thể tham chiếu FK tới `workers`/`runs`/`workflows`. Nội dung DDL tách
3 file private **chỉ vì trần 500 LOC** (đúng khuôn `base_schema` / `_steps_core` của repo) — vẫn **một chủ, một đường**:

| File | Nội dung |
|---|---|
| `migrations/agentos_core.py` (134) | entrypoint + thứ tự áp + `OWNED_TABLES` (23 bảng) |
| `migrations/_core_ddl_workforce.py` (337) | `org_units` · `job_roles` · `workers` · `capabilities` · `worker_capabilities` · `worker_invocations` · `skill_types` · `skills` · `skill_versions` · `skill_recordings` · `skill_recording_versions` |
| `migrations/_core_ddl_lifecycle.py` (268) | `workflows` · `workflow_versions` (+ trigger bất biến) · `workflow_schedules` · `runs` · `run_steps` · `issues` · `upgrade_proposals` |
| `migrations/_core_ddl_edge.py` (133) | `edge_devices` · `edge_pairings` · `edge_jobs` · `edge_device_denylist` · `edge_policy_packs` |
| `migrations/_status_vocab.py` (224) | **một nguồn vocabulary** (26 bảng × cột) → sinh ra cả CHECK trong DDL lẫn validate ở application (B-P0-2) |

**23 bảng `OWNED_TABLES`** (không module nào khác được CREATE/ALTER):
`org_units, job_roles, workers, capabilities, worker_capabilities, worker_invocations, skill_types, skills,
skill_versions, skill_recordings, skill_recording_versions, workflows, workflow_versions, workflow_schedules, runs,
run_steps, issues, upgrade_proposals, edge_devices, edge_pairings, edge_jobs, edge_device_denylist, edge_policy_packs`.

**Bảng/cột đổi tên ngoài agentos_core** (theo `tables`/`columns` của map — chủ sở hữu giữ nguyên):

| v2 | v3 | File chủ |
|---|---|---|
| `session_agent_binding(agent_id)` | `session_worker_binding(worker_id)` | `base_schema.py` |
| `contributions.agent_id` | `contributions.worker_id` | `base_schema.py` + `phase4/postgres.sql` |
| `handoff_events.from/to_agent_id` | `from/to_worker_id` | `base_schema.py` + `phase4/postgres.sql` |
| `tasks.assigned_agent_id` → FK `agents` | `assigned_worker_id` → FK `workers(worker_id)` | `phase4/phase4b_tasks_extend.sql` |
| `business_outcomes.captured_by_agent_id` | `captured_by_worker_id` | `value_metrics.py` + `phase4/casan_business_outcomes.sql` |
| `agent_memory/_episodic/_semantic/_procedural` | `worker_memory/_episodic/_semantic/_procedural` | `worker_memory.py` (đổi tên file) |
| `agent_type_proposals` | `skill_type_proposals` | `skill_type_proposals.py` (đổi tên file) |
| `agent_token_budget` (`level='agent'`) | `worker_token_budget` (`level='worker'`) | `worker_token_budget.py` (đổi tên file) |
| `agent_archetypes` | `skill_types` (DDL → agentos_core, **seed** ở lại) | `sot_closeout.py` |
| `departments` | `org_units` (tenant-scoped + `parent_id`) | `agentos_core` (xem §5.1) |
| `human_tasks.agent_id` | `skill_id` **+ `worker_id` mới** | `human_tasks.py` |
| `ai_invocations.agent_id` | `skill_id` **+ `worker_id` mới** | `migrations_ai.py` |
| `recording_sessions_live.agent_id` | `skill_id` | `recording_sessions_live.py` |
| `workflow_session_bindings.agent_id` | `worker_id` | `workflow_session_bindings.py` |
| `user_domain_assignments.archetype` | `skill_type` | `user_domain_assignments.py` |
| `agent_invocations` (mọi ALTER/FK/backfill) | `worker_invocations` | `audit_core_tenant.py`, `audit_core_fk.py`, `policy_decisions_tenant.py`, `cross_domain_orchestration.py` |

**Mới của T-33 (ngoài rename):** `job_roles` · cây `org_units` (+`parent_id`, `uq(tenant_id,slug)`) · `skills` ·
`skill_versions` · `skill_recording_versions` · `issues` · `upgrade_proposals` · `edge_*` (5 bảng, `kind` **không có
`'op'`**) · `marketplace_install_entities` (**lineage**: install materialize gì → upgrade/uninstall biết phải xử lý
gì; `marketplace_install` thêm `status`/`previous_install_id`/`upgraded_from_version`/`uninstalled_at`, unique
`(tenant,listing)` thành **partial WHERE status='installed'` nên reinstall/upgrade giữ được lịch sử) ·
`worker_invocations.tenant_id` + `skill_id` · `ai_invocations.worker_id` · `human_tasks.worker_id` ·
`workers.{job_role_id,org_unit_id,owner_sub,manager_sub,visibility,workplace,delegation_level}` ·
`run_steps.{tenant_id,worker_id,skill_id,device_id,edge_job_id}` (typed, **không** nhét `log_json`) ·
`runs.{workflow_version_id,worker_id,parent_run_id,trace_id,tenant_id}`.

## 3. Bước lịch sử đã xoá (11 module + 1 cơ chế)

| File đã xoá | Vì sao vô nghĩa với DB mới |
|---|---|
| `agents_rename_kind_to_archetype.py` | **RENAME COLUMN** `kind→archetype`. DB mới sinh ra đã đúng tên; đây cũng là nguồn duy nhất của gate `RENAME` |
| `agents_drop_type_id.py` | **DROP COLUMN** `type_id`. Cột đó không được tạo nữa |
| `agent_recordings.py` | Bảng gộp vào `agentos_core::skill_recordings` (một chủ) |
| `agent_invocations_output.py` | `ADD COLUMN output_json` — nay khai inline |
| `agent_invocations_agent_id_nullable.py` | `DROP NOT NULL` trên `agent_id` (TD-0154) — **trái SDD 2.3**, xem §5.3 |
| `run_steps_unique.py` | dedup phantom + unique index — nay là `CONSTRAINT uq_run_steps` inline |
| `run_steps_io_log.py` | `ADD COLUMN inputs_json/log_json` — nay inline |
| `runs_workflow_fk.py` | FK có điều kiện trên DB bẩn — nay FK khai inline |
| `runs_tenant_backfill.py` | backfill `tenant_id` từ `inputs_json->>'chain'` — nay stamp lúc tạo run |
| `workflows_tenant.py` | `ADD COLUMN tenant_id` — nay inline |
| `departments_longchau_cleanup.py` | DELETE một hàng mà v3 **không bao giờ seed** |
| `status_checks.py` | Cơ chế `ADD CONSTRAINT … NOT VALID` + `VALIDATE` có guard, chỉ cần cho DB bẩn. v3 khai CHECK **inline, có tên**, từ `_status_vocab`. `chk_approvals_status` chuyển vào `base_schema`; `chk_ai_invocations_status` vào `migrations_ai` |

**Trong `index_hygiene.py`:** xoá khối dedup index trùng của `contributions` (nơi chứa `ALTER INDEX … RENAME`). Gốc
của vấn đề là 3 chỗ tạo cùng một index dưới **tên khác nhau** → v3 cho cả 3 dùng **tên canonical**
(`idx_contributions_run`, `idx_contributions_worker`) nên `IF NOT EXISTS` làm 2 chỗ sau thành no-op, không còn
bản trùng để dọn. Module giữ lại đúng 2 index còn thiếu thật.

**Trong `audit_core_fk.py`:** xoá `_RECONCILE_PD_ORPHANS` (UPDATE sửa 5 hàng orphan của DB live v2).

**Sửa thêm một lớp lỗi (không phải per-case):** 6 wrapper trong `_steps_platform.py` nạp module con bằng
**đường dẫn file** (`importlib.util.spec_from_file_location`) → module không có parent package, nên ngay khi một
module con dùng relative import (vd `._status_vocab`) sẽ `ImportError: attempted relative import with no known parent
package` **lúc migrate**. Lỗi này xuất hiện thật ở run 1 (`human_tasks`). Đã chuyển **cả 6** sang import package
(`from .x import apply_postgres`) — fix theo nhóm, không vá một ca (§13.3).

## 4. Lệch so với tài liệu + quyết định tự chọn (Autonomous Decisions)

### 4.1 ⚠️ Deviation PHẢI đóng trước go-live — `runs.workflow_version_id` còn NULLABLE

SDD ch.1.9 đòi **`NOT NULL`**. Tôi tạo **FK thật** nhưng **nullable**, vì người ghi (resolve + ghim version lúc tạo
run) là **T-26**, mà T-26 **phụ thuộc T-33** — ship `NOT NULL` ngay sẽ làm **mọi `store.create_run` fail** trước khi
writer của nó tồn tại, và luật §13.1.4 là *đổi hợp đồng ở biên thì phải đổi cả hai phía trong cùng task* (phía code
ngoài phạm vi file của chặng này).

**Cách đóng (một dòng, trong file của T-33):**
```sql
ALTER TABLE runs ALTER COLUMN workflow_version_id SET NOT NULL;
```
→ T-26 thêm vào `migrations/_core_ddl_lifecycle.py` **ngay sau** khi `create_run` ghim version. Đã ghi comment tại
chỗ trong DDL. **v3 không được mở cho người dùng khi một ca làm còn có thể tồn tại mà không ghim phiên bản.**

### 4.2 Các lệch khác (đã quyết, có bằng chứng)

| # | Vấn đề | Chốt | Bằng chứng / lý do |
|---|---|---|---|
| D-1 | SDD 2.3: `workers.visibility NOT NULL DEFAULT 'shared'` nhưng CHECK là `('personal','department','tenant','ho')` — **default không nằm trong tập của chính nó** | `DEFAULT 'personal'` | Run thật bắt được: `CheckViolation … chk_workers_visibility` khi seed sentinel `__governance__`. `personal` = least-privilege, khớp `skills`/`workflows` và khớp hợp đồng `POST /workers` của SDD 2.6 ("personal: owner = caller"). Đã thêm 1 kiểm tra: **0 default nào nằm ngoài CHECK set của nó** trên toàn bộ DDL |
| D-2 | SDD 2.3: `skill_recordings.recording_id` là PK | Giữ PK là **`id`** | `columns` của map **không** đổi tên `agent_recordings.id`; mọi reader/writer đã codemod (`routes_recording*`, `replay_engine`) vẫn `WHERE id = %s`. Quan hệ của SDD giữ nguyên qua FK `skill_recording_versions.recording_id → skill_recordings(id)` |
| D-3 | SDD 2.3: `worker_invocations.id BIGSERIAL` PK | Giữ PK là **`invocation_id` TEXT** | Mọi writer upsert `ON CONFLICT (invocation_id)` (`worker_invocation_writes.py:99`, `workers/runtime.py:561`, `activities/governance.py:88`) và `policy_decisions`/`handoff_events` FK tới nó |
| D-4 | SDD 2.3: `chk_worker_invocations_status IN ('success','failure','denied')` | Tập **union**: `queued, running, succeeded, success, failed, failure, denied` | B-P0-2 đòi "đủ mọi trạng thái code v3 ghi". Đã verify writer: `'queued'` (`_run_lifecycle_service.py:156`), `'running'`, `'succeeded'` (`routes_internal.py:67`, `activities/governance.py:89`), `ReplayResult.status ∈ {'success','failed'}` (`replay_engine.py:98`). Nợ P2 ở §6 để chuẩn hoá writer rồi thu hẹp |
| D-5 | Cột v2 không nằm trong SDD | **Giữ**, kèm comment `-- carried` | `columns_dropped` của map chỉ có **1** mục (`agents.archetype`) ⇒ mọi cột khác không bị rename thì theo nguyên trạng. Bỏ chúng = silent-wrong ở biên DB↔code (code đã codemod nhưng **chưa** được tái cấu trúc) |
| D-6 | `tenant_id`/`granted_by`/`owner_sub` là `NOT NULL` trong SDD nhưng writer kế thừa không truyền | `NOT NULL DEFAULT ''` | Đúng khuôn đã có trong repo (`sessions.tenant_id NOT NULL DEFAULT '__legacy__'`, `audit_events.tenant_id NOT NULL DEFAULT ''`); cột vẫn tồn tại + non-null như SDD đòi, `''` = untagged và bị mọi read theo tenant lọc ra |
| D-7 | Không áp CHECK định dạng `'wk_' + hex` cho `workers.worker_id` | Không áp | `seed_bootstrap_workers` ghi id của registry (`human_approver`, `governance_finance_v1`) ⇒ CHECK sẽ chặn seed. Pattern `^wk_[0-9a-f]{8,32}$` của `contracts/openapi` áp cho **id mới sinh**, không phải ràng buộc DB |
| D-8 | `seed_workflow_templates` ghi `status='active'` | Đổi thành `'published'` | `'active'` không có trong vocabulary workflow của v3; đúng `enum_values.workflows.status` của map |
| D-9 | `migrations_phase3.PHASE3_DDL` | **Rỗng** (DDL chuyển vào agentos_core), giữ `apply_phase3`/`ensure_phase3` làm no-op | Call site `migrate.py` + API lifespan nằm ngoài phạm vi file; giữ API để không phá họ. Chặng tích hợp có thể bỏ call site rồi xoá module |
| D-10 | Partition tháng + DETACH cho bảng ghi nhiều | **Không làm ở chặng này** | `PARTITION BY RANGE` đòi khoá phân vùng có trong **mọi** unique constraint, nhưng `worker_invocations.invocation_id` là PK **và** là đích FK của `policy_decisions`/`handoff_events`, `edge_jobs` có `uq_edge_jobs_run_step` ⇒ partition sẽ phá các khoá đó. SDD 2.3 giao việc này cho module mới `services/runtime/housekeeping/` (ngoài phạm vi file). Hai hướng khả thi ghi ở §6 |
| D-11 | "permission mới" của T-33 | **Không cần DDL** | `rbac_permissions` seed **từ registry code** (`services.api.permissions.PERMISSIONS`, xem `migrations/rbac_permissions.py::_seed_rows`). Thêm danh sách thứ hai ở migration = fork SoT ⇒ không làm. Việc khai `skill.* / workflow.* / issue.* / catalog.read / devices.*` thuộc `services/api/permissions.py` (ngoài phạm vi) — xem §5.4 |

## 5. Hợp đồng ở biên — việc BẮT BUỘC của chặng khác

### 5.1 `departments` → `org_units` — code đọc bảng cũ sẽ không thấy bảng (P0 của chặng tích hợp)

Map `tables` đổi `departments → org_units`, nhưng `identifiers` **không** có rule nào đổi token `departments`, nên các
agent codemod **không** sửa phần đọc/ghi. Đã verify còn dùng tên cũ:

```
services/runtime/departments_store.py:124  SELECT * FROM departments
services/runtime/departments_store.py:137  SELECT * FROM departments WHERE slug = %s
services/runtime/departments_store.py:146  INSERT INTO departments …
services/runtime/departments_store.py:172  UPDATE departments SET …
```

`org_units` đã **mang đủ cột kế thừa** (`domain`, `domain_filters`, `icon`, `display_order`, `enabled`) nên chỉ cần
đổi tên bảng trong 4 câu trên + thêm `tenant_id` vào điều kiện, và `INSERT` phải cấp `id` (`'ou_' + hex`) vì PK là
`id`, slug chỉ `UNIQUE (tenant_id, slug)` (fact-fix #7). `seed_departments()` ở `sot_closeout.py` **được giữ** (là
danh sách fail-safe in-memory mà `departments_store` import) nhưng **không còn seed vào DB** — cây tổ chức thật là
**T-1**.

### 5.2 `skill_types` cần seed để FK của `skills` dùng được

`skills.skill_type` là FK → `skill_types(type_id)`. Seed chạy trong `sot_closeout._seed` qua
`skill_types.skill_type_seed.skill_type_seed_rows()` (đã verify tồn tại). Nếu T-31/T-27 thêm loại mới, ghi vào
`skill_types` với `origin='proposal'` + `approved_by/at` (không giữ trong RAM như v2).

### 5.3 `worker_invocations.worker_id` là `NOT NULL` + FK → `workers` (TD-0154 **không** port)

SDD 2.3 + ADR-0058: mọi lần gọi kỹ năng phải thuộc một nhân viên số **có trong hàng sổ**. v2 từng `DROP NOT NULL` để
node động (`file_giao_dich`, `transform_*`) ghi được invocation — v3 **không** nới schema. Hệ quả cho T-2/T-26:
`specs/worker_invocation_writes.py` phải bảo đảm worker tồn tại **trước** khi ghi (hoặc dùng sentinel đã seed như
`__governance__`). Nếu chặng 0c thấy invocation bị drop ⇒ **generic gap ở tầng ghi**, fix ở đó, **không** nới CHECK/FK.

### 5.4 Permission mới (R-22) — file ngoài phạm vi

Khai trong `services/api/permissions.py` (rồi `rbac_permissions` tự seed, không cần migration):
`skill.create/edit/publish/deprecate/delete/clone` · `workflow.create/edit/publish/deprecate/delete/clone/transfer` ·
`issue.report/triage` · `catalog.read` · `devices.read/manage`. Tên đã rename của v2 (`skill_type.propose/review/list`,
`workers.admin`, `skill_types.admin`) do agent codemod `services/api/**` xử lý.

### 5.5 Symbol đã đổi trong gói migrations (ai import thì sửa theo)

| Cũ | Mới |
|---|---|
| `migrations._apply_agent_memory_postgres` | `_apply_worker_memory_postgres` |
| `migrations._apply_agent_type_proposals_postgres` | `_apply_skill_type_proposals_postgres` |
| `migrations_run.seed_bootstrap_agents` | `seed_bootstrap_workers` |
| `migrations.status_checks` · `migrations.agent_recordings` · `migrations.run_steps_unique` · `migrations.workflows_tenant` · `migrations.runs_workflow_fk` · `migrations.runs_tenant_backfill` · `migrations.run_steps_io_log` · `migrations.agent_invocations_output` · `migrations.agent_invocations_agent_id_nullable` · `migrations.agents_drop_type_id` · `migrations.agents_rename_kind_to_archetype` · `migrations.departments_longchau_cleanup` | **đã xoá** |
| `_apply_workflows_tenant_postgres` · `_apply_runs_tenant_backfill_postgres` · `_apply_runs_workflow_fk_postgres` · `_apply_agent_invocations_output_postgres` · `_apply_run_steps_unique_postgres` · `_apply_run_steps_io_log_postgres` · `_apply_agents_drop_type_id_postgres` · `_apply_agents_rename_kind_to_archetype_postgres` · `_apply_status_checks_postgres` · `_apply_agent_recordings_postgres` · `_apply_departments_longchau_cleanup_postgres` | **đã xoá** |

`assert_required_schema` nay còn kiểm **FORBIDDEN_COLUMNS**: `workers.archetype` phải **không** tồn tại — canary cho
"một `CREATE TABLE` hình v2 đã thắng cuộc đua". Thêm 22 bảng core vào `REQUIRED_TABLES` + 3 cột core vào
`REQUIRED_COLUMNS` ⇒ migrate xanh **không thể** ship schema thiếu.

### 5.6 Test cần cập nhật (chặng tích hợp — `services/tests/**` ngoài phạm vi)

Đã thấy các test đã được agent khác `git mv` sang tên mới (`test_worker_memory*.py`, `test_skill_type_proposals.py`,
`test_worker_invocations_dynamic_fk_pg.py`, `test_worker_sot_seed.py` …). Hai nhóm cần sửa **nội dung** theo schema mới:

1. `test_worker_invocations_dynamic_fk_pg.py` — dựa trên `agent_id` NULLABLE (TD-0154), nay là `NOT NULL` + FK (§5.3).
2. `test_worker_sot_seed.py` / `test_sot_closeout_a1.py` — `departments` DDL + seed không còn ở `sot_closeout`;
   `agent_archetypes` nay là `skill_types` do `agentos_core` tạo.

**Test NÊN thêm (SDD 2.9 yêu cầu, file ngoài phạm vi):** `test_status_vocab.py` — mỗi CHECK trong DB có tên `chk_*`
và tập giá trị **== `_status_vocab.VOCAB`** (đỏ khi hai bên lệch); cộng một assert "mọi `DEFAULT` nằm trong CHECK set
của chính nó" (chính kiểm tra này bắt được D-1). Và `test_run_record_typed.py` theo SDD.

## 6. Nợ kỹ thuật (ghi cho ledger ở chặng tích hợp — `docs/techdebt/TECHDEBT.md` ngoài phạm vi)

| Sev | Mô tả | Fix đề xuất |
|---|---|---|
| **P1** | `runs.workflow_version_id` còn NULLABLE (§4.1) | T-26 `SET NOT NULL` sau khi `create_run` ghim version; **chặn go-live** |
| **P1** | `departments_store.py` còn đọc bảng `departments` đã không tồn tại (§5.1) | Đổi 4 câu SQL sang `org_units` + tenant scope + cấp `id` |
| P2 | `worker_invocations.status` phải chấp nhận cả `succeeded/success` và `failed/failure` (D-4) | Chuẩn hoá `replay_engine` (`success`→`succeeded`, dùng `denied` thay vì nuốt) rồi thu hẹp tuple trong `_status_vocab` |
| P2 | Chưa partition/retention cho `worker_invocations` · `edge_jobs` · `intent_event` · `tool_invocations` · `cross_tenant_access_log` · `brain_access_log` (D-10) | `services/runtime/housekeeping/`: (a) đổi khoá sang composite có cột partition, hoặc (b) dùng bảng rollup ngày + xoá theo lịch, **không** quay lại MV không-tenant |
| P2 | `worker_token_budget` **chưa được wire** vào `_apply_all` (nguyên trạng từ v2; `cost_optimization/token_budget.py:78` nói "persists to worker_token_budget") | Wire khi tính năng budget bật, hoặc xoá bảng nếu bỏ |
| P2 | `audit_core_fk.py` vẫn dùng FK **có điều kiện** (đếm orphan rồi skip) dù DB mới luôn rỗng | Khai các FK này inline ở `base_schema`/`phase4` rồi xoá module (lưu ý: writer v2 có ghi `''` vào `run_id`, cần kiểm trước) |
| P3 | `migrations_phase3` chỉ còn seed template; `apply_phase3`/`ensure_phase3` là no-op (D-9) | Bỏ call site ở `migrate.py` + API lifespan, đổi tên module thành `workflow_template_seed.py` |
| P3 | `skill_recordings` mang cả `recorded_by` (v2) và `created_by` (SDD), cả `version` và `current_version` | T-31 chọn một bộ khi làm copy-on-write, rồi bỏ cột dư |

## 7. Việc KHÔNG làm (đúng phạm vi file được giao)

- Không chạm `services/runtime/workers/**`, `skill_types/**`, `ai/**`, `specs/**`, `store.py`, `departments_store.py`
  (các agent codemod khác, cùng map).
- Không chạm `services/api/**` (permissions, routes) · `services/tests/**` · `contracts/**` · `infra/**`.
- Không tạo `services/runtime/status_vocab.py` (ngoài phạm vi): vocabulary sống ở
  `migrations/_status_vocab.py`. **Khi tạo file ngoài kia, nó phải re-export từ đây** — một nguồn, không chép.
- Không tạo `services/runtime/housekeeping/**`, không viết ETL (`etl_v2/**`, T-41).
- Không commit (theo luật chặng). Index hiện chứa đúng **56 path** của chặng này; đã khôi phục nguyên trạng staging
  của các agent khác sau khi `git add -A` vô tình chạm vào (46 rename dưới `services/runtime` đã staged lại, 325
  thay đổi nội dung của họ vẫn unstaged như trước).
