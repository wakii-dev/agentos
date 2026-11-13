# v3-digital-workforce — Chặng 0b / agent `tests-b1` (T-33 codemod tên sạch, test backend `test_[m-r]*`) — DONE

> Ngày **2026-10-15** · Repo `/Users/koi/Documents/workspaces/agentos` · nhánh `main` · **chưa commit** (theo luật chặng)
> Vào: `contracts/naming-map.json` · `docs/_handoff/v3-digital-workforce-stage-0a-naming-done.md` · `…-0b-tests-a-done.md` · `…-0b-runtime-core-done.md`
> **Đọc trước khi chạy 0c: §5 (8 lệch biên tôi ĐÃ sửa — lớp lỗi, agent nửa khác chắc chắn cũng có) và §6 (việc BẮT BUỘC của T-33 schema: 23 seed `workers.skill_type` + 4 module migration đã bị xoá).**

---

## 1. Phạm vi + kết quả

| | |
|---|---|
| Phạm vi được giao | `services/tests/test_[m-r]*.py` — **168 file** |
| File đã sửa | **116** = 112 sửa nội dung + **4 đổi tên kèm sửa nội dung** |
| Đối xứng diff | `git diff HEAD --numstat -M` trên đúng 116 file: **2637 insertions = 2637 deletions · 0 dòng bất đối xứng** ⇒ **chỉ đổi tên, 0 logic thêm/bớt, 0 assertion bị nới** |
| File ngoài phạm vi bị chạm | **0** — bằng chứng cứng: cả 2 report của codemod ghi `OUT-OF-SCOPE=0` (`/tmp/t33b1/pass{1,2}.json`), và mọi path trong `git status` thuộc tôi đều khớp `^services/tests/test_[m-r][^/]*\.py$` |
| Công cụ | `scripts/codemod/apply_naming_map.py` (của agent `runtime-core`) — `--selftest` **42/42** trước khi tin |

---

## 2. Exit gate (output thật)

```
$ python3.12 -m compileall -q services/tests
exit=0   (không in gì)

$ grep -rnwE 'agent|agents|agent_id|agent_type|archetype' services/tests/test_[m-r]*.py
31 dòng — TẤT CẢ trong 1 file: services/tests/test_migration_archetype_rename.py   (keep, §4.1)

$ grep -rn 'an_khoa_agent_spec' services/tests/test_[m-r]*.py | wc -l
0            # 3 chỗ đã trỏ fixtures/an_khoa_skill_spec.json (tồn tại, skill_id/skill_type — khớp tests-a §6.3)

$ bash scripts/secret-scan.sh <116 file>
BLOCK=0  WARN=0  INFO=7 — CLEAN      (7 INFO là DSN mẫu/placeholder có sẵn)
```

**Keep còn lại ngoài file §4.1** (grep brand/env): `AGENTOPS_TEST_PG_URL` ×30 · `AGENTOPS_VAULT_KEY` ×9 — carve-out ADR-0069 §6. `agentops_test_rename_` ×1 nằm trong chính file §4.1.

### Gate phụ tôi thêm — compileall KHÔNG bắt được lệch tên liên module/wire

| Kiểm (cách dựng lại ở §8) | Kết quả |
|---|---|
| **Import verifier** (AST: mọi `from services.X import N` phải giải được tới module tồn tại + `N` bind top-level) | **12 vấn đề, 100% là module migration v2 đã bị T-33 schema XOÁ** — 6/12 **không chứa token `agent`** (`status_checks`, `runs_workflow_fk`) ⇒ chứng minh đây là lớp lỗi schema, không phải đổi tên (§6.1) |
| **Patch-target verifier** (chuỗi `"services.a.b.C.method"` trong `monkeypatch`/`patch` — lớp silent-wrong: sai tên + `raising=False` ⇒ no-op âm thầm) | **125 target · 0 lệch** (6 báo động là path 3 tầng `module.Class.method`, đã giải tay: `Interpreter.run_skill_spec` ✓ `interpreter.py:407`) |
| **Token oracle** (mọi token `worker*`/`skill*`: nếu production CHỈ có biến thể kia ⇒ lệch) | **2 false positive còn lại, có lý do** (§4.2) |
| **Route verifier** (371 route production dựng từ prefix `APIRouter` + decorator + `include_router`, so khớp theo template) | **0 path không khớp** — sau khi sửa 17 path ở §5.1–5.2 |
| **Permission / metric / OTel-attr verifier** | `0` chuỗi không tồn tại trong production (cả 3 lớp) |
| **Copy tiếng Việt** (chuỗi assert phải có nguyên văn trong production) | 6 chuỗi chốt đều verify: `Loại kỹ năng (skill_type)` · `Đội ngũ nhân viên số có sẵn (persona)` · `Tính năng đang chuẩn bị` · `Chuẩn hoá dữ liệu` · `Cần dạy` · `Dạy worker (ghi lại thao tác)` |
| **SQL vs DDL v3** (`_core_ddl_workforce.py`) | tên bảng/cột khớp 100%: `workers` · `worker_invocations`(20 cột) · `skills` · `skill_recordings.skill_id` · `session_worker_binding` · `contributions` · `worker_memory`. **Trừ** `workers.skill_type` → §6.2 |
| **Temporal wire** | activity name + task queue khớp production: `run_skill_spec` · `load_workflow_def` · `set_run_status` · `approval_is_terminal` · `finish_approval_step` · `record_governed_approval_step` · `"agentos-default"` |

> **KHÔNG chạy được `pytest`** (kể cả `--collect-only`): repo không có venv; `python3.12` **thiếu toàn bộ** dependency tree (`psycopg`/`fastapi`/`temporalio`/`pandas`/`pytest` đều `ModuleNotFoundError`); bản duy nhất có `pytest` là `/usr/bin/python3` = **3.9.6**, vỡ ngay ở `conftest.py:24 → session_vault_bindings.py:20: ImportError: cannot import name 'StrEnum'` (3.11+). Đây là giới hạn **môi trường**, không phải thay đổi của tôi. 7 gate phụ ở trên là phần bù (bắt đúng các lớp lỗi mà `pytest` sẽ bắt: import, patch-target, route, SQL, wire, copy).

---

## 3. Cách áp map — 2 lượt theo scope, KHÔNG một lượt mù

Test **không** nằm trong `disambiguation.node_scope_paths`, nên mặc định mọi `agent*` → `worker*`. Áp mù là sai với test nói tiếng node (team proposal / skill_spec / intake). Luật tôi dùng: **scope(test) = scope của module production mà test nói tiếng của nó**, và **mọi token chia sẻ lấy đúng tên production đang có** (đọc cây thật, không đoán).

**Bản đồ dùng:** `contracts/naming-map.json` + **8 rule UPPER vá tạm trong bản copy `/tmp/t33b1/naming-map.patched.json`** (`--map`). Tôi **KHÔNG** sửa file gốc (nằm `exclude_paths`, không thuộc `FILES TO WRITE`, chủ sở hữu T-0). Đúng y lỗ hổng runtime-core §6.2 + tests-a §7 đã báo mà **map vẫn CHƯA được vá** (verify: `identifiers` hiện đi từ `ARCHETYPE` thẳng xuống `AGENTS`/`AGENT`, không có `AGENT_TYPE*`/`AGENT_SPEC*`):

```json
{"old":"AGENT_TYPES","new":"SKILL_TYPES"}  {"old":"AGENT_TYPE","new":"SKILL_TYPE"}
{"old":"AGENT_SPECS","new":"SKILL_SPECS"}  {"old":"AGENT_SPEC","new":"SKILL_SPEC"}
{"old":"AGENT_SCHEMA","new":"SKILL_SCHEMA"} {"old":"AGENT_RECORDINGS","new":"SKILL_RECORDINGS"}
{"old":"AGENT_INVOCATIONS","new":"WORKER_INVOCATIONS"} {"old":"AGENT_INVOCATION","new":"WORKER_INVOCATION"}
```
chèn **TRƯỚC** 3 rule `AGENTS`/`AGENT` cuối. Không có nó: `_AGENT_TYPES`→`_WORKER_TYPES` (production là **`_SKILL_TYPES`**), `PRICE_INTEL_AGENT_SPECS`→`*_WORKER_SPECS` (production là **`PRICE_INTEL_SKILL_SPECS`**), `AGENT_TYPE_PROPOSALS_PATH`→`WORKER_TYPE_…`. Verify sau khi vá: `_SKILL_TYPES` ✓ `PRICE_INTEL_SKILL_SPECS` ✓ `MARKETING_SKILL_SPECS` ✓ `_OP_KIND_TO_SKILL_TYPE` ✓ `PERSONA_BY_SKILL_TYPE` ✓ (đều tồn tại trong production).

**Lượt 1 — node scope (21 file, 1020 phép thay).** Nối thêm 21 path test vào `paths` của 3 rule node (`agent_id→skill_id`, `agents→skills`, `agent→skill`):

```
test_routes_teams.py · test_routes_teams_chat.py · test_routes_teams_graph_operations.py
test_routes_teams_spec_directive.py · test_routes_teams_trial_lifecycle_pg.py
test_routes_teams_trial_readiness.py · test_routes_intake.py · test_real_trial_r11_r07.py
test_operation_synthesizer.py · test_orchestration_designer.py · test_recording_fetch_run_form.py
test_recording_binding_propagation.py · test_recording_run_params.py · test_report_builder_delivery.py
test_report_output_validation.py · test_report_projection.py · test_report_template.py
test_report_delivery.py · test_resolution_backend.py · test_run_agent_spec_detailed.py · test_op_family.py
```
Căn cứ chọn (không phán đoán): (a) module chủ đề nằm trong `node_scope_paths` (`routes_teams*`, `routes_builder*`, `runtime/ai/**`, `runtime/specs/**`); (b) grep context thấy token trần là dict `agent_spec`/card proposal/op-chain; (c) điểm scope bằng **oracle production** — nhóm này có **0 token chỉ-tồn-tại-dạng-worker**.

**Lượt 2 — hàng sổ (167 file quét, 95 đổi, 2281 phép thay),** `--exclude test_migration_archetype_rename.py`, `--git-mv`.

**Cố ý loại khỏi node list dù có import node:** `test_persona_registry.py`, `test_marketing/price_intel/pure_llm_personas.py`, `test_org_chart.py`, `test_mre_risk_gating.py`, `test_platform_context.py`, `test_provisional_recording_binding.py` — oracle cho thấy chúng mang **2–5 token chỉ-dạng-worker** (`register_*_workers`, `worker_registry`, `worker_seed`, `governance_worker`, `risky_worker_human_review_v1`, `list_workers`). Chạy node sẽ biến `register_finance_agents` → `register_finance_skills` (production: `register_finance_workers`). Token node lẻ trong các file này được xử bằng oracle (§5.3).

---

## 4. Keep có chủ ý (liệt kê đầy đủ cho gate)

### 4.1 `test_migration_archetype_rename.py` — 31 dòng token v2, **KHÔNG codemod** (loại bằng `--exclude`)

File test **đúng một migration v2 đã bị XOÁ**: `services/runtime/migrations/agents_rename_kind_to_archetype` (có ở `HEAD`, mất ở working tree). Nội dung là **DDL v2**: `CREATE TABLE public.agents (agent_id text primary key, kind text)` → rename `kind`→`archetype`, `idx_agents_archetype`. Đổi tên sẽ **sai về sự thật** (nó kiểm shape v2) và trỏ tới module v3 không tồn tại. Cùng lý do map đặt `services/runtime/migrations/**` vào `exclude_paths` ("DDL v2 phải giữ tên v2"). ⇒ **T-33 schema quyết xoá file test hay viết lại cho `agentos_core.py`** (§6.1).

### 4.2 Hai false positive của token oracle — đã kiểm từng chỗ, giữ nguyên

| Chỗ | Giữ | Bằng chứng |
|---|---|---|
| `test_mre_risk_gating.py:92,94` `worker_spec` | **`worker_spec`** | biến **cục bộ** giữ hàng sổ `Worker` do `r.find_by_capability(cap)[0]` / `risk_gate.resolve_spec` trả về — KHÔNG phải dict `skill_spec` của node. Không có biên production nào mang tên này. |
| `test_recording_versioning.py:100` `worker_id="worker_1"` | **`worker_id=`** | production `replay_engine.py:230` khai đúng kwarg **`worker_id`**. Chỉ giá trị chuỗi `"worker_1"` trùng ngẫu nhiên một ví dụ docstring `skill_1` — cùng lớp false positive tests-a gặp với `worker_01`. |

---

## 5. 8 lệch biên tôi đã BẮT & SỬA ngoài phép thay chữ (§13.3 — sửa một lần cả lớp)

> Cả 8 lớp **compileall vẫn xanh**, token oracle **không** thấy (vì cả 2 biến thể đều tồn tại trong production). Bắt được nhờ đọc **cả hai phía** hợp đồng + 2 verifier tôi tự viết. **Agent nửa `a-l` và `s-z` gần như chắc chắn có cùng các lớp này — nên chạy lại 2 verifier ở §8 trên nửa của họ.**

### 5.1 [P0] `api_paths` là **template literal** ⇒ mọi path có **id cụ thể hoặc f-string** rơi vào rule rộng `/agents→/workers` — 17 path sai

Lớp lỗi: map có `/v1/agents/{agent_id}/...` và `/runs/{run_id}/agents/{agent_id}/rerun`, nhưng test viết `f"/runs/{run_id}/workers/reconcile_bi_cqt_v1/rerun"` hoặc `"/workers/an_truy/recordings/rec1/discard"` ⇒ không khớp template ⇒ rule `/agents`→`/workers` thắng. **Tất cả phải là `/skills/`.**

| Sửa | Số | Production (verify) |
|---|---|---|
| `/teams/{sid}/workers/{id}/spec` → `/skills/` | 6 | `routes_teams_specs.py:36 @router.get("/{session_id}/skills/{skill_id}/spec")` + prefix `/teams` |
| `/workers/<id>/recordings/…` → `/skills/` | 12 | `routes_recording.py:27` + `routes_recording_library.py:36` + `routes_ws_tickets.py:21` đều `APIRouter(prefix="/skills")` |
| `/runs/{run_id}/workers/<id>/rerun` → `/skills/` | 5 | `routes_runs.py:314 @router.post("/runs/{run_id}/skills/{skill_id}/rerun")` |

**Verify đóng lớp:** route verifier (371 pattern production, so theo template, id cụ thể được khớp vào `{}`) → **0 path không khớp**. Giữ đúng `/workers` (đã kiểm từng cái): `"/workers"`, `"/workers/{worker_id}"`, `"/workers/{worker_id}/config"`, `/workers/nonexistent*` — khớp `routes_workers.py:89,101,125,208,310,372`.

> ⚠️ tests-a §3 đã thêm 6 "fragment rule" cho đúng lớp này nhưng **không đủ** cho id cụ thể. Đề nghị map ghi hẳn **dạng fragment** (§7).

### 5.2 [P0] Khoá định danh của dict `skill_spec` phải là `skill_id` ở MỌI scope (runtime-core §5.3, lặp lại trong test)

Rule `agent_spec→skill_spec` là `scope: all`, nhưng `agent_id`→`skill_id` chỉ trong 4 glob node ⇒ file hàng sổ sinh cặp **tự mâu thuẫn** `skill_spec` + `worker_id`. Schema `specs/schemas/skill_spec.schema.json` `required: ["skill_id", …]`, `additionalProperties:false` ⇒ **fail `validate_skill_spec`**.

Sửa **15 vùng / 8 file** (quét theo lớp "dict có `worker_id` + `operations`/`inputs`/`outputs`/`skill_type`", không vá từng mẫu): `test_op_pivot.py` · `test_op_unpivot.py` · `test_ops_chunked.py` · `test_rc6_recording_bind_trial.py`(2) · `test_recording_fetch.py`(7) · `test_run_step_io_log.py` · `test_platform_context.py`.
Kéo theo (cùng nguyên nhân): `_FETCH_WORKER/_CLEAN_WORKER` → `_FETCH_SKILL/_CLEAN_SKILL` (giá trị `"skill_fetch"`/`"skill_clean"`); `_skill_spec(worker_id)` → `(skill_id)`, `f"Worker {…}"` → `f"Skill {…}"`, caller `"skill_n1"/"skill_n2"`.
**Verify:** quét lại "trong 8 dòng quanh `skill_spec` có khoá `"worker_id"`" → **0**.
**Giữ đúng `worker_id`** (đã kiểm): `test_phase3_crud.py` (API `/workers` CRUD trả `worker_id`), `test_phase4a_registry.py:195` (required field hàng sổ), `replay(worker_id=)`, `job.worker_id`, `ei.value.worker_id`, mọi SQL `workers`/`worker_invocations`/`contributions`.

### 5.3 [P0] `inputs[].source` là **giá trị enum trong dữ liệu** — `"worker"` không có trong enum

`skill_spec.schema.json` → `enum: ["user","skill","fetch","upload","const"]`. Codemod hàng sổ sinh `"source": "worker"` ⇒ spec **fail validate**. Sửa **3 chỗ** → `"skill"` (`test_op_pivot` · `test_op_unpivot` · `test_ops_chunked`). Cùng lớp runtime-core §5.2 (họ sửa 4 chỗ trong `workers/bootstrap_*`).

### 5.4 [P0] Khoá team proposal là `"skills"`, không `"workers"` — 4 chỗ / 2 file

Producer `ai/team_compose.py:392` ghi `"skills": skill_cards`; consumer `ai/platform_draft_tools.py:40,51` đọc `proposal.get("skills")` và **trả** `"skills"`. File hàng sổ nên codemod ra `"workers"`:
`test_rc6_recording_bind_trial.py:89` (`_proposal()` → `team_proposal=` ở :167) · `test_platform_context.py:194,211,216` (`team_proposal` + projection `get_current_draft`).
**Giữ đúng `"workers"`** `test_platform_context.py:138,139,147,148` — đó là output tool `list_workers`: `platform_context.py:455 return {"workers": workers, "count": …}`, phần tử mang `worker_id` ✓.

### 5.5 [P1] Token chỉ tồn tại dạng `skill` trong production — 7 chỗ (oracle bắt)

| Sửa | Production |
|---|---|
| `FF_RERUN_WORKER` → **`FF_RERUN_SKILL`** (5) | `api/config_flags.py:57,64` + `ff_rerun_skill_enabled/_source` |
| `edit_worker_operations` → `edit_skill_operations` (3) | `platform_draft_tools.py:62` · `chat_worker_tools.py:429` |
| `"add_worker"/"remove_worker"` → `add_skill`/`remove_skill` | `teams_draft_mutations.py:353,357` |
| tool input `{"worker_id":"a1"}` → `{"skill_id":…}` | `chat_worker_tools.py:176` đọc `tool_input["skill_id"]` |
| `build_portal_worker` → `build_portal_skill` (2) | `ai/_intake_build_parts.py` |
| `"rerun_run_worker"` → `"rerun_run_skill"` | `routes_runs.py:315 async def rerun_run_skill` |

### 5.6 [P1] Camel node-scope thiếu trong map: `AgentSpec` → `Worker` sai trong ngữ cảnh node

Map chỉ có `AgentSpec→Worker` (py) và `AgentSpec→SkillSpec` (**ts**) ⇒ file node `.py` ra `Worker`. Sửa trong `test_routes_teams.py` (endpoint `/teams/{sid}/skills/{id}/spec`): `class TestWorkerRead/TestWorkerEdit` → **`TestSkillSpecRead`/`TestSkillSpecEdit`**, comment `# ── 10. Worker spec read / edit` → `Skill spec read / edit`. Đúng đề nghị tests-a §7 item 2 (vẫn chưa vào map).

### 5.7 [P1] Copy tiếng Việt production đổi CẢ CHỮ — rename thuần không suy ra được (3 chuỗi)

`test_platform_context.py`: `"Khuôn mẫu agent (archetype)"` → **`"Loại kỹ năng (skill_type)"`** · `"Đội ngũ agent có sẵn (persona)"` → **`"Đội ngũ nhân viên số có sẵn (persona)"`** · substring `"Khuôn mẫu agent"` → **`"Loại kỹ năng"`**. Nguồn: `ai/platform_context.py:211,213` (`_SECTIONS`). Cùng lớp tests-a gặp với `"khuôn mẫu agent"`→`"loại kỹ năng"` ở `chat_worker.py`.

### 5.8 [P3] Mạo từ vỡ do đổi tên — 13 chỗ / 10 file

`an agent` → `an worker`/`an skill` ⇒ sai ngữ pháp. Sửa generic `\ban (?=[Ww]orker|[Ss]kill)` → `a `: `test_phase4b_tasks` · `test_rbac_role_reconciliation`(2) · `test_run_start_binding` · `test_routes_teams` · `test_marketing_personas` · `test_phase4a_registry`(2) · `test_price_intel_personas` · `test_routes_intake`(2) · `test_routes_teams_spec_directive` · `test_runtime_session_read`. Verify: `grep -cE '\ban (Worker|Skill|worker|skill)'` → **0**.

---

## 6. Việc BẮT BUỘC của chặng sau (tôi KHÔNG sửa — ngoài `FILES TO WRITE`, và là lỗi tầng khác)

### 6.1 [P0] T-33 **schema**: 4 module migration v2 đã bị XOÁ ⇒ 12 import vỡ (6 trong số đó KHÔNG liên quan đổi tên)

`git status` cho thấy T-33 schema đã `D` các module này (còn ở `HEAD`, mất ở working tree), thay bằng `migrations/agentos_core.py` + `_core_ddl_{workforce,edge,lifecycle}.py`:

| Module đã xoá | Test còn trỏ (nửa của tôi) | Có token `agent`? |
|---|---|---|
| `migrations/agents_rename_kind_to_archetype.py` | `test_migration_archetype_rename.py:68,91,130` | có (file §4.1) |
| `migrations/agent_recordings.py` (`POSTGRES_AGENT_RECORDINGS`) | `test_provisional_recording_binding.py:16` · `test_recording_params.py:62` | có |
| `migrations/status_checks.py` | `test_migration_index_status_logic.py:36` · `test_migration_pg_integration.py:243,265,285,304,328` | **KHÔNG** |
| `migrations/runs_workflow_fk.py` | `test_phase1_tenant_schema_invariant.py:244` | **KHÔNG** |

**Quyết định của tôi + lý do:** 2 import `agent_recordings`/`POSTGRES_AGENT_RECORDINGS` tôi **trả về tên v2** (codemod đã đổi thành `migrations.skill_recordings` — một module **chưa từng tồn tại**). Căn cứ: `migrations/**` nằm `exclude_paths` ("giữ tên v2"), nên tên v2 trỏ tới một artifact **thật đã từng có** và báo lỗi giống y 6 ca không-token ở trên ⇒ cùng một lớp, cùng một người sửa, không bịa tên (§13.1.5). `test_migration_archetype_rename.py` giữ nguyên toàn bộ (§4.1).
**T-33 schema phải chốt:** giữ module nào (sửa import) vs xoá/viết lại test nào cho `agentos_core.py`. (Trùng tests-a **A-3**.)

### 6.2 [P0] T-33 **schema**: v3 bỏ cột `workers.skill_type` ⇒ **23 seed INSERT** trong 18 file của tôi sẽ vỡ

`_core_ddl_workforce.py:93` ghi rõ: *"deliberately NO `archetype` column"* — bảng `workers` v3 **không có** `skill_type`/`archetype` (ADR-0058 §6, OQ-22, `columns_dropped`). Nhưng 23 câu `INSERT INTO workers (worker_id, skill_type…)` vẫn dùng cột đó:

```
test_ma0_idempotency(2) ma0_runtime ma1_registry_binding ma2_contributions ma3b_dag ma4_governance
mre_risk_gating mrm_cache_fidelity_singleflight multi_tenant_isolation phase1_tenant_schema_invariant
phase2_integrity_tenant phase4a_registry(2) phase4b_tasks(4) phase4c_policy rc6_recording_bind_trial
recording_discard recording_session_capture rerun_skill
```
**Đổi tên thuần KHÔNG giải quyết được** — phải viết lại seed theo `job_roles.default_skill_types` (SDD 2.3). Tôi giữ tên `skill_type` cho **nhất quán toàn repo** (tests-a làm y vậy — **A-2**), một dòng ledger cho schema. **Tổng 2 nửa: tests-a 1 ca + tôi 23 ca.**

### 6.3 Hợp đồng biên của tôi — agent khác phải khớp

| Phía tôi (đã chốt theo production) | Ai phải khớp |
|---|---|
| `"skills"` là khoá team proposal ở MỌI test (kể cả file hàng sổ) | nửa `a-l`/`s-z`: grep `"workers"` mà member có `skill_spec`/`config_draft` ⇒ sai |
| Dict `skill_spec` ⇒ khoá `skill_id`; hàng sổ/SQL/kwarg ⇒ `worker_id` | như trên (§5.2) |
| `inputs[].source` ∈ `{user,skill,fetch,upload,const}` — **không có `worker`** | như trên (§5.3) |
| Path recording = `/skills/{skill_id}/recordings/…`; rerun = `/runs/{run_id}/skills/{skill_id}/rerun`; spec = `/teams/{sid}/skills/{id}/spec` | như trên (§5.1) |
| `FF_RERUN_SKILL` (không `FF_RERUN_WORKER`) | nửa khác nếu có test flag rerun |
| `migrations.*` giữ tên **v2** trong test | nửa khác (tests-a đã đổi `migrations.skill_type_proposals` — **cần soát lại**, xem §7 item 5) |
| `test_mapping_worker.py` · `test_multiworker_patterns.py` · `test_rerun_skill.py` · `test_run_skill_spec_detailed.py` (tên mới) | comment ở nửa khác trỏ tên cũ sẽ tự khớp sau khi họ áp map |

### 6.4 4 file đã `git mv` (map **không** có entry cho `services/tests/**` ⇒ làm tay, suy từ tên production)

| Cũ | Mới | Căn cứ |
|---|---|---|
| `test_mapping_agent.py` | `test_mapping_worker.py` | `python_modules`: `agents/mapping_agent.py` → `workers/mapping_worker.py` |
| `test_multiagent_patterns.py` | `test_multiworker_patterns.py` | `multiagent` không khớp rule snake nào; production docstring đã là **"multi-worker pattern"** (`workers/patterns/debate.py:1`, `planner_executor_critic.py:1`, `model_router.py:49`, `workers/runtime.py:1`) |
| `test_rerun_agent.py` | `test_rerun_skill.py` | `FF_RERUN_SKILL` + route `/runs/{id}/skills/{sid}/rerun` + handler `rerun_run_skill` |
| `test_run_agent_spec_detailed.py` | `test_run_skill_spec_detailed.py` | `python_modules`: `specs/run_agent_spec_exec.py` → `specs/run_skill_spec_exec.py` |

---

## 7. Đề nghị sửa `contracts/naming-map.json` (chủ sở hữu T-0) — **map VẪN chưa được vá** dù 2 agent đã báo

1. **8 rule UPPER** ở §3 (runtime-core §6.2 + tests-a §7 item 1 — **chưa vào map**, tôi phải vá bản copy). Không có nó mọi agent sau lại tự sinh `_WORKER_TYPES`/`*_WORKER_SPECS`.
2. **Camel node-scope** `AgentSpec→SkillSpec` cho `.py` trong `node_scope_paths` (§5.6; tests-a §7 item 2 — chưa vào map).
3. **`api_paths` cần dạng fragment**, không chỉ template: `/agents/{id}/recordings` → `/skills/{id}/recordings`, `/teams/{s}/agents/{a}` → `/teams/{s}/skills/{a}`, `/runs/{r}/agents/{a}/rerun` → `/runs/{r}/skills/{a}/rerun`. Template hiện tại **không khớp f-string lẫn id cụ thể** ⇒ §5.1 (17 path). tests-a thêm fragment ngoài map, tôi phải tự bắt lại — **cùng lỗi, 2 lần** ⇒ phải vá ở map.
4. Ghi vào `node_scope_paths` note: **khoá định danh của dict `skill_spec` là `skill_id` ở MỌI path**; và **`inputs[].source` không bao giờ là `worker`** (`enum_values`).
5. **`migrations/**` keep v2 kể cả khi được tham chiếu TỪ ngoài** (test). Nên thêm `keep` có điều kiện hoặc ghi rõ trong `exclude_paths.why`, kèm soát lại chỗ tests-a đã đổi `migrations.agent_type_proposals` → `migrations.skill_type_proposals`.
6. `departments`→`org_units` vẫn chỉ có ở `tables`, không có entry `identifiers`/`api_paths` ⇒ tôi **không đổi** (giống tests-a A-5). Nhưng production **đã có** route root `departments` **và** `workforce` ⇒ T-33 chốt một hướng.

---

## 8. Cách dựng lại 2 verifier (dùng cho 0c / nửa khác — rẻ và bắt đúng lớp lỗi)

- **Import verifier:** parse AST mọi `.py` test; với mỗi `ImportFrom`/`Import` bắt đầu `services.`, giải module → path (`x/y.py` hoặc `x/y/__init__.py`); nếu có, thu mọi binding top-level (def/class/assign/AnnAssign/import) rồi check từng tên được import; bỏ qua module có `import *`. Tên không thấy thì thử coi là **submodule**.
- **Patch-target verifier:** quét chuỗi khớp `^services\.[\w.]+$` trong mọi dòng; giải 2 tầng (module + attr), còn lại giải tay 3 tầng (`module.Class.method`). Đây là lớp **silent-wrong**: `monkeypatch.setattr(..., raising=False)` với tên sai sẽ **no-op im lặng**.
- **Token oracle:** dựng `Counter` mọi identifier trong `services/{runtime,api,ui-v2}` (trừ `runtime/migrations`, `etl_v2`); với mỗi token test chứa `worker|skill`, nếu **production có 0** mà biến thể đổi `worker↔skill` **có >0** ⇒ báo. Rẻ, bắt gần hết §5.5.
- **Route verifier:** dựng 371 pattern từ `APIRouter(prefix=)` + decorator + `include_router(prefix=)` (**nhớ include lồng**: `routes_teams_directives.py:34` prefix `/teams` mount `routes_teams_graph_operations`), đổi `{x}`→`[^/]+` rồi match mọi path literal trong test. Đây là cái duy nhất bắt được §5.1.
- Báo cáo codemod lưu ở `/tmp/t33b1/pass{1,2}-*.json` (có `changed`, `hits` theo rule); map đã vá ở `/tmp/t33b1/naming-map.{patched,node}.json` — **file tạm, không nằm trong repo**.

---

## 9. Nợ / việc mở (ledger ở chặng tích hợp — task này khoá file)

| # | Sev | Việc | Bằng chứng |
|---|---|---|---|
| B1-1 | **P0** | 23 seed `INSERT INTO workers (…skill_type…)` trong 18 file — v3 bỏ cột | §6.2, `_core_ddl_workforce.py:93` |
| B1-2 | **P0** | 12 import trỏ module migration v2 đã xoá (6 không liên quan đổi tên) | §6.1, import verifier |
| B1-3 | **P0** | `contracts/naming-map.json` thiếu 8 rule UPPER + camel node + fragment `api_paths` — **2 agent đã báo, chưa vá** ⇒ agent thứ 3 (tôi) lại phải vá bản copy | §3, §7 |
| B1-4 | P2 | `test_migration_archetype_rename.py` test một migration đã bị xoá ⇒ chết hẳn; giữ tên v2 tạm | §4.1 |
| B1-5 | P2 | `AGENT_TYPE_PROPOSALS_PATH` → `SKILL_TYPE_PROPOSALS_PATH`: env **chết**, không production nào đọc (trùng tests-a A-4) | grep production = 0 |
| B1-6 | P2 | Không chạy được `pytest` trong môi trường này (3.12 thiếu dependency; 3.9 vỡ `StrEnum`) ⇒ 0c phải chạy bộ test thật sau khi dựng venv/PG | §2 |
| B1-7 | P3 | `useAgentWork`→`useWorkerWork`, `AgentWorkDAG`→`WorkerWorkDAG`, `RerunAgentModal`→`RerunWorkerModal` trong **comment** trỏ component FE không còn trong `ui-v2` (trùng tests-a A-7) | grep ui-v2 = 0 |
| B1-8 | P3 | `AgentKind` còn 1 chỗ (`test_phase4a_registry.py`, comment lịch sử — `keep` theo map) | grep = 1 |
| B1-9 | P3 | `departments` vs `workforce`: cả hai là route root production, map chỉ có `tables` entry | §7 item 6 |

---

## 10. Việc KHÔNG làm (đúng phạm vi)

- Không chạm `services/tests/test_[0-9a-l]*.py` / `test_[s-z]*.py`, `conftest.py`, `fixtures/**`, `services/{runtime,api,ui,ui-v2}/**`, `contracts/**`, `scripts/**`, `infra/**`, `docs/**` (ngoài file handoff này). **Verify: cả 2 report codemod `OUT-OF-SCOPE=0`.**
- **Không sửa `contracts/naming-map.json`** dù phát hiện 6 thiếu sót — vá trong bản copy `/tmp` qua `--map`, escalate ở §7.
- Không áp `tables`/`columns`/`enum_values` như phép thay chữ (script chặn cứng).
- Không nới/skip/xfail assertion nào, không sửa test để khớp hành vi sai — **bằng chứng: diff 2637+/2637− đối xứng tuyệt đối, 0 dòng bất đối xứng**.
- Không commit, không push.
