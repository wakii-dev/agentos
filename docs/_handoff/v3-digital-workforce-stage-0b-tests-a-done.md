# v3-digital-workforce — Chặng 0b / agent `tests-a` (T-33 codemod tên sạch, nửa đầu test backend) — DONE

> Ngày **2026-10-15** · Repo `/Users/koi/Documents/workspaces/agentos` · nhánh `main`
> Đọc trước: `docs/_handoff/v3-digital-workforce-stage-0a-naming-done.md` · SoT tên: `contracts/naming-map.json`
> **Phải đọc trước khi chạy chặng 0c: §5 (6 lỗi biên ĐANG CÓ trong production) và §6 (hợp đồng với agent nửa `m-z`).**

## 1. Phạm vi + kết quả

| | |
|---|---|
| Phạm vi được giao | `services/tests/test_[0-9a-l]*.py` (348 file) · `services/tests/conftest.py` · `services/tests/fixtures/**` |
| File đã sửa | **199** = 179 sửa nội dung + 20 đổi tên kèm sửa nội dung (`git status --porcelain`: 179 ` M`, 20 `RM`) · `git diff HEAD --shortstat`: **202 files changed, 2927 insertions(+), 2927 deletions(-)** — đối xứng tuyệt đối ⇒ chỉ đổi tên, không thêm/bớt logic |
| File ngoài phạm vi bị chạm | **0** — verify: `git status --porcelain services/tests` ⇒ mọi path thuộc `test_[0-9a-l]*` ∪ 20 file đã rename ∪ `conftest.py` ∪ `fixtures/**`; không có `test_[m-z]*` nào (trừ chính file tôi rename sang `test_skill*`/`test_worker*`) |
| Chưa commit | theo luật chặng (orchestrator commit sau exit gate) |
| `scripts/codemod/apply_naming_map.py` | **KHÔNG tồn tại** trong repo ⇒ không dùng, cũng không tạo (đúng yêu cầu). Engine chạy tạm ngoài repo `/tmp/t33/*.py`, không để lại file nào trong repo |

## 2. Exit gate (output thật)

```
$ python3 -m compileall -q services/tests
(no output) OK

$ grep tên cũ trong phạm vi (390 file, loại keep + docs/** theo exclude_paths)
files scanned: 390
KEEP (allowed): {'AGENTOPS_TEST_PG_URL': 30, 'AgentKind': 9, 'agentops.test': 8,
                 'docs/path': 4, 'AGENTOPS_VAULT_KEY': 3, 'agentops_llm_decision_total': 2}
FAIL: 0

$ kiểm biên import (AST: mọi `from services.X import NAME` mang tên mới phải tồn tại thật)
checked 358 files · problems: 0

$ kiểm biên token (token v2 từng là tên production ⇒ tên v3 phải có trong production thật)
BOUNDARY DRIFT: 1  →  v2 agent_01 -> worker_01 (production có skill_01)
   = dữ liệu test (`skill_spec.skill_id = "worker_01"` là slug của node id `worker-01`),
     khớp ngẫu nhiên với một ví dụ trong docstring `specs/ids.py` ⇒ KHÔNG phải biên thật

$ kiểm biên copy tiếng Việt (chuỗi test assert phải tồn tại nguyên văn trong production)
files: 375 · copy mismatches: 0

$ bash scripts/secret-scan.sh <toàn bộ 202 file>
BLOCK=0  WARN=0  INFO=56 — CLEAN
```

**Keep còn lại đều đúng chủ ý:** `AGENTOPS_TEST_PG_URL` + `AGENTOPS_VAULT_KEY` (carve-out ADR-0069 §6) · `agentops_llm_decision_total` (metric carve-out) · `agentops.test` (host v2) · `AgentKind` (comment lịch sử, enum đã REMOVED) · 4 đường dẫn `docs/**` (exclude_paths — file tài liệu giữ tên v2).

## 3. Cách áp map (3 điểm lệch apply_order — cố ý, có lý do)

Engine áp đúng `contracts/naming-map.json` (keep → brand/env/metric → identifiers theo thứ tự mảng → otel/api/perm → python_modules/file_renames), với **3 tinh chỉnh**; cả 3 là lỗi lớp (class-level), nên ghi vào map cho mọi agent codemod khác (§7):

1. **`keep` phải áp LẠI sau `brand_tokens`.** Áp một lần ở đầu là sai: `AgentOps` → (brand) `AgentOS` → (camel `Agent`→`Worker`) **`WorkerOS`**. Tôi đã tạo đúng lỗi này ở lần áp đầu, phát hiện bằng gate biên, revert sạch (`git checkout -- services/tests`) rồi sửa engine thành 2 pha bảo vệ. Verify: `AgentOps can see it` → `AgentOS can see it`; `AGENTOPS_TEST_PG_URL` → không đổi.
2. **Bảng tường minh chạy TRƯỚC `identifiers`** (`python_modules`, `api_paths`, `otel_attributes`, `permissions`). Map đặt chúng ở bước 5–6, tức là SAU các rule rộng phụ thuộc scope ⇒ một file scope `node` sẽ biến `"/admin/agents"` thành `"/admin/skills"` và `services.runtime.agents` thành `services.runtime.skills`. Đổi thứ tự cho kết quả **đúng theo map** trong mọi scope.
3. **Case-lift các rule cụ thể sang UPPER.** Map chỉ có `AGENT`/`AGENTS`/`ARCHETYPE`/`ARCHETYPES`; thiếu `AGENT_TYPE(S)`, `AGENT_SPEC(S)`, `AGENT_ID`, `AGENT_RECORDINGS`… ⇒ rule rộng `AGENT→WORKER` sẽ ăn mất hằng số (`KNOWN_AGENT_TYPES` → `KNOWN_WORKER_TYPES`, `USECASE6_AGENT_SPECS` → `USECASE6_WORKER_SPECS`). Lift giữ nguyên thứ tự + semantics của rule gốc. *(Production cũng từng sinh `_WORKER_TYPES` trong `skill_types/__init__.py` vì lỗ này, sau đó đã tự sửa về `_SKILL_TYPES` — tức lift là hướng đúng.)*

**Thêm: rule fragment cho path f-string.** `api_paths` là template literal (`/runs/{run_id}/agent-work`) nên không khớp f-string trong test. Đã thêm đúng 6 fragment cùng ngữ nghĩa prefix: `/agent-work`→`/skill-work` · `/bind-agent`→`/bind-worker` · `/internal/agent-invocations`→`/internal/worker-invocations` · `/teams/…/agents/`→`/skills/` · `/runs/…/agents/X/rerun`→`/skills/X/rerun` · `/v1/agents/`→`/skills/`; cuối cùng strip `/v1/`,`/v3/` (ADR-0069 §3).

## 4. Quyết định `agent` → `skill` hay `worker` (nguồn: production THẬT, không đoán)

Test không nằm trong `disambiguation.node_scope_paths`, nên luật tôi dùng là: **scope(test) = scope của module production mà test nói tiếng của nó**, và với mọi token chia sẻ thì **lấy chính tên production đang có** (các agent 0b khác chạy song song và đã codemod `services/{runtime,api}` — tôi đọc cây thật thay vì dự đoán). Bảng symbol biên được **suy tự động** từ production (45 symbol import + 43 token forced).

| Token | Chốt | Bằng chứng (production, đã verify) |
|---|---|---|
| `bind_agent` · `unbind_agent` · `bound_agents` · `caller_agent_id` | `*_worker` | `session_vault_bindings.py:105,125,136` · `session_vault.py:154` |
| `service_eligible_bindings(agent_ids=)` | `worker_ids` | `session_vault_bindings.py:171-172` |
| `_session_agent_map` | `_session_worker_map` | producer `runtime/workflow.py:880`, consumer `activities/live_fetch.py:37` |
| `browser_recording_agent_ids` | `browser_recording_worker_ids` | `session_preflight.py:38,49` |
| `per_agent` (payload dry-run) | `per_skill` | `api/_intake_dry_run.py` (3 chỗ) |
| `llm_agents` | `llm_workers` | **producer** `skill_types/__init__.py:247` (xem lỗi B1) |
| `FF_RERUN_AGENT` · `ff_rerun_agent_enabled` · `ff.rerun_agent` | `*_SKILL` / `ff_rerun_skill_*` | `api/config_flags.py:48-62` (endpoint là `/runs/{id}/skills/{sid}/rerun`) |
| `proposal["agents"]` · `agent_spec` | `["skills"]` · `skill_spec` | producer `ai/team_compose.py:392`, consumer `api/_teams_trial_binding.py:82,228` |
| `skill_spec.<id>` | `skill_id` | producer `ai/_skill_factory.py:96` + `contracts/schemas/skill-spec.schema.json` (`required: skill_id`, `additionalProperties:false`) |
| `skill_recordings.<id>` (SQL) | `skill_id` | `api/routes_recording.py:528`, `routes_recording_versions.py:114` (20× `skill_id`; xem lỗi B5) |
| bảng `agents`/`agent_invocations`/`session_agent_binding`/`workflow_session_bindings`/`contributions` | `workers`/`worker_invocations`/`session_worker_binding`/… cột `worker_id` | `workflow_session_bindings.py` (toàn bộ `worker_id`), `routes_runs_reports.py:288` |
| mã lỗi `AGENT_*` | `WORKER_NOT_FOUND`, `WORKER_NAME_INVALID`, `WORKER_SKILL_TYPE_UNKNOWN`, `WORKER_CONFIG_INVALID`, `WORKER_DUPLICATE` | `api/error_registry.py:165-175` — **khớp 5/5** với assert trong `test_error_contract_slice4.py` |
| `"khuôn mẫu agent"` (chuỗi assert) | **`"loại kỹ năng"`** | production đổi CẢ COPY: `chat_agent.py:208` (base) → `chat_worker.py:208` (live). Rename thuần không suy ra được ⇒ sửa tay, có bằng chứng |

**Scope theo dòng (2 file mixed):** `test_af_bugs_rootcause.py` (mặc định roster cho `bind_worker`; node cho dòng 95–141 = team proposal) và `test_d4_workflow_scoped_bindings.py` (mặc định roster cho `session_worker_binding`/`workers`; node cho dòng 108–131 = workflow definition). Verify bằng diff: trong cùng file, `vault.bind_worker(...)` và `"skill_spec": {"skill_id": ...}` cùng đúng.

**Sửa cả nhóm, không vá mẫu (§13.3):** quét toàn bộ test (cả nửa m-z) tìm lớp lỗi "dict `skill_spec` mang khoá `worker_id`" ⇒ **13 vùng** trong 3 file (`test_browser_recording_preflight.py`, `test_d4_workflow_scoped_bindings.py`, `test_skill_work_planned_graph.py`), sửa bằng một phép biến đổi theo vùng ngoặc cân bằng; kiểm lại còn **0**. Cùng cách: 3 khối SQL `skill_recordings` → cột `skill_id`; 12 lỗi mạo từ `an skill/worker` → `a skill/worker` ở 9 file.

## 5. [P1] 6 lỗi BIÊN ĐANG CÓ trong production (do codemod song song, KHÔNG phải do nửa test) — 0c phải xử

Tôi **không sửa** (ngoài phạm vi file được giao) và **không giấu** bằng cách uốn test theo hành vi sai (§13.3). Test của tôi theo **producer/hợp đồng**, nên các lỗi này sẽ fail-loud ở `pytest` chặng 0c:

| # | Lỗi | Producer | Consumer | Hệ quả |
|---|---|---|---|---|
| **B1** | khoá `llm_*` của `flow_execution_summary` | `runtime/skill_types/__init__.py:247` ghi **`llm_workers`** | `runtime/ai/activate_flow.py:442` đọc **`llm_skills`** | `KeyError` khi activate có HITL LLM |
| **B2** | khoá map session→id trong workflow inputs | `runtime/workflow.py:880` ghi **`_session_worker_map`** | `runtime/ai/trial_recording.py:101` ghi **`_session_skill_map`**, `activities/live_fetch.py:37` chỉ đọc `_session_worker_map` | lane **trial/recording** mất binding ⇒ fetch sai/fallback |
| **B3** | method vault | `runtime/session_vault_bindings.py:105,125` định nghĩa **`bind_worker` / `unbind_worker`** | `api/routes_recording.py:253,296` gọi **`_vault.bind_skill(...)`**, `api/routes_recording_discard.py:63` gọi **`vault.unbind_skill(...)`** | `AttributeError` khi bind/unbind session cho recording (3 call site). *(`caller_skill_id` đã được sửa về `caller_worker_id` — còn 0 chỗ sai.)* |
| **B4** | khoá id trong `config.skill_spec` | `runtime/ai/_skill_factory.py:96` ghi **`skill_id`** (+ hợp đồng T-34 `required: skill_id`) | `api/_runs_dag_builders.py:175` đọc **`spec.get("worker_id")`** | `skill_spec_id` luôn rỗng ⇒ node team-built không khớp invocation (mất slug-tolerant match) |
| **B5** | cột bảng `skill_recordings` | 20 chỗ dùng **`skill_id`** (đúng `columns` của map) | `runtime/browser_worker.py:282` còn **`worker_id`** | replay/browser đọc cột không tồn tại |
| **B6** | route vs handler | route `@router.get("/runs/{run_id}/skill-work")` | handler `get_run_worker_work` (`api/routes_runs_reports.py:102-103`) | chỉ là lệch danh pháp (P2), nhưng `api_paths` và `identifiers` của map đang nói hai thứ khác nhau — chốt một hướng rồi sửa cả 2 nửa |

> Khuyến nghị: B1–B5 chốt theo **producer + hợp đồng T-34** (⇒ `llm_skills`? xem lưu ý) và sửa consumer. Riêng B1 lưu ý: tên đúng ngữ nghĩa là `llm_skills` (đếm *loại kỹ năng* gọi LLM) nhưng producer đang là `llm_workers`; nếu 0c đổi producer sang `llm_skills` thì phải sửa kèm **2 dòng test** của tôi (`test_skill_type_facets.py` ~:58,67,76 và `test_activate_flow.py` ~:85).

## 6. Hợp đồng với agent nửa `m-z` (bắt buộc khớp, nếu không 0c sẽ đỏ)

1. **`conftest.py` — `TestSessionVault` double đã đổi theo production**: `bind_worker` · `unbind_worker` · `bound_workers` · `mark_service_eligible(worker_id=)` · `service_eligible_bindings(worker_ids=)` → trả `{"session_key", "worker_id"}` · `get(..., caller_worker_id=)` · `inherit_bindings` trả khoá `worker_bindings`. Test nửa m-z gọi các method này (vd `test_session_vault_surface_characterization.py:142-146`) **phải dùng đúng tên trên**.
2. **`conftest.py` đặt `AGENTOS_DB_URL`** (không còn `AGENTOPS_DB_URL`) + template PG `agentos_flip_tmpl`, DB mỗi worker `agentos_flip_<worker>`. Carve-out **giữ**: `AGENTOPS_TEST_PG_URL`, `AGENTOPS_VAULT_KEY`. Production đã đọc `AGENTOS_DB_URL` (`api/config.py:536`, `runtime/store.py`) ⇒ khớp.
3. **Fixture đổi tên file: `services/tests/fixtures/an_khoa_agent_spec.json` → `an_khoa_skill_spec.json`** (nội dung cũng đã sang `skill_id`/`skill_type` theo hợp đồng T-34). **8 file nửa m-z còn trỏ đường dẫn cũ** ⇒ sẽ `FileNotFoundError` cho tới khi agent m-z áp rule `agent_spec→skill_spec` lên literal: `test_persona_registry.py` · `test_routes_teams.py` · `test_routes_teams_spec_directive.py` · `test_sample_data_generator.py` · `test_spec_workflow.py` · `test_structured_field_extraction.py` · `test_temporal_ai_generated.py` · `test_work_chain.py`.
4. **API fixture dùng chung đã đổi**: `fixtures/usecases/_harness.py` → `build_team(skill_specs=…)`, `UsecaseGolden.skill_specs`, `UsecaseGolden.min_skills` (cũ: `agent_specs`, `min_agents`); `fixtures/golden_tax.py` → `GOLDEN_TAX_SKILL_SPEC`. Đã kiểm: nửa m-z **không** gọi các tên này (chỉ import `GOLDEN`, `build_team`, `run_team`, `assert_golden*` — không đổi).
5. **20 file đã `git mv`** (comment ở nửa m-z trỏ tới tên cũ sẽ tự khớp sau khi họ áp map, vd `test_org_chart.py:55` → `test_skill_types_registry`):

```
test_agent_invocations_dynamic_fk_pg.py → test_worker_invocations_dynamic_fk_pg.py
test_agent_memory.py                    → test_worker_memory.py
test_agent_memory_types.py              → test_worker_memory_types.py
test_agent_registry_phase4.py           → test_worker_registry_phase4.py
test_agent_roster_resilient_load_pg.py  → test_worker_roster_resilient_load_pg.py
test_agent_sot_seed.py                  → test_worker_sot_seed.py
test_agent_reuse.py                     → test_skill_reuse.py
test_agent_spec_validator.py            → test_skill_spec_validator.py
test_agent_type_facets.py               → test_skill_type_facets.py
test_agent_type_proposals.py            → test_skill_type_proposals.py
test_agent_types_fetch_extended.py      → test_skill_types_fetch_extended.py
test_agent_types_locale.py              → test_skill_types_locale.py
test_agent_types_registry.py            → test_skill_types_registry.py
test_agent_work_planned_graph.py        → test_skill_work_planned_graph.py
test_agent_work_routes.py               → test_skill_work_routes.py
test_archetype_backfill.py              → test_skill_type_backfill.py
test_archetype_family_and_enrich_closeout.py → test_skill_type_family_and_enrich_closeout.py
test_chat_agent.py                      → test_chat_worker.py
test_db_insert_agent.py                 → test_db_insert_skill.py
fixtures/an_khoa_agent_spec.json        → fixtures/an_khoa_skill_spec.json
```
`test_agentic_enrich.py` **giữ tên** (`agentic` thuộc `keep`). Production `runtime/memory/store.py:140` đã trỏ đúng `test_worker_memory` ⇒ khớp rename của tôi.

## 7. Đề nghị sửa `contracts/naming-map.json` (chủ sở hữu T-0) — lỗi lớp, không vá riêng

1. Thêm **UPPER variant** cho mọi rule snake cụ thể: `AGENT_TYPE(S)`→`SKILL_TYPE(S)`, `AGENT_SPEC(S)`→`SKILL_SPEC(S)`, `AGENT_ID`→(node `SKILL_ID`/roster `WORKER_ID`), `AGENT_RECORDINGS`→`SKILL_RECORDINGS`, `AGENT_INVOCATION(S)`→`WORKER_INVOCATION(S)`.
2. Thêm **camel node-scope**: hiện chỉ có `Agent`→`Worker`; thiếu biến thể node `Agent`→`Skill` (⇒ "Agent specification" trong ngữ cảnh node thành "Worker specification").
3. Ghi rõ **`keep` là bất biến áp liên tục**, đặc biệt **sau `brand_tokens`** (nếu không: `AgentOps`→`AgentOS`→`WorkerOS`).
4. `apply_order`: đưa `python_modules` · `api_paths` · `otel_attributes` · `permissions` **lên trước** `identifiers`.
5. `api_paths` cần ghi chú **dạng fragment** cho f-string (6 fragment ở §3).
6. `departments`→`org_units` chỉ nằm trong `tables`, **không** có entry `identifiers`/`api_paths` ⇒ tôi **không đổi** (xem §8).
7. Chốt B6: `api_paths` nói `/skill-work` nhưng `identifiers` (roster) sinh handler `get_run_worker_work`.

## 8. Nợ / việc mở (không tự sửa ngoài scope — §10)

| # | Việc | Đề xuất |
|---|---|---|
| A-1 | `AGENTOS_DB_URL`, `AGENTOS_TEST_DB_URL`, `AGENTOS_DB_POOL_ENABLED`, `AGENTOS_AI_SYNTHETIC_ONLY`, `AGENTOS_EMBEDDING_*`… — env đã đổi tên trong test | T-35/0c phải cấp tên mới trong overlay/`env.ci`; carve-out chỉ còn 2 tên (`AGENTOPS_TEST_PG_URL`, `AGENTOPS_VAULT_KEY`) |
| A-2 | `test_inbox_tenant_scope.py:94` seed `INSERT INTO workers (worker_id, skill_type)` | v3 **bỏ cột archetype trên workers** (ADR-0058 §6, OQ-22) ⇒ T-33 schema phải viết lại seed này (đổi tên thuần không giải quyết được) |
| A-3 | `test_skill_type_proposals.py` import `services.runtime.migrations.skill_type_proposals` | `migrations/**` nằm trong `exclude_paths` và bị T-33 **thay thế** bằng `migrations/agentos_core.py` ⇒ T-33 quyết giữ module hay viết lại test |
| A-4 | `AGENT_TYPE_PROPOSALS_PATH` → `SKILL_TYPE_PROPOSALS_PATH` | env **chết**: không chỗ nào trong production (base lẫn live) đọc nó; chỉ test set. Xoá khi dọn |
| A-5 | `departments` (map: `tables` → `org_units`) | chưa có entry `identifiers`/`api_paths` ⇒ để nguyên trong test; T-33 chốt tên bảng + route rồi mới codemod (6 file, trong đó `test_error_contract_routes_departments.py` thuộc nửa a-l) |
| A-6 | `enum_values.workflows.status: active→published` | **KHÔNG áp** — đổi giá trị dữ liệu, không phải đổi tên; thuộc T-33/T-41 (áp mù sẽ sửa sai hàng trăm chuỗi `"active"` không liên quan) |
| A-7 | `WorkerWorkNode` / `AgentDetailPanel` trong comment test | trỏ tới component FE không còn tồn tại trong `ui-v2` ⇒ T-3/T-37 chốt tên FE rồi sửa comment |
| A-8 | `tmp/wt-base` (worktree base) **bị tiến trình khác xoá giữa phiên** | tôi dựng lại base read-only bằng `git archive HEAD … → /tmp/t33/base` (không đổi trạng thái repo). Nếu 0c cần so baseline: dùng `git archive`, đừng tạo worktree dùng chung |
| A-9 | Copy tiếng Việt trong backend `.py` | `copy_jargon.scan_roots` chỉ có `services/ui-v2/src` ⇒ chuỗi backend (vd `"khuôn mẫu agent"`→`"loại kỹ năng"`) đang được đổi thủ công, không có gate. Mở rộng gate hoặc ghi rõ ngoài phạm vi R-1 |

## 9. Việc KHÔNG làm (đúng phạm vi)

- Không chạm `services/tests/test_[m-z]*.py` (agent khác), `services/{runtime,api,ui,ui-v2}/**`, `contracts/**`, `scripts/**`, `docs/**` (ngoài file handoff này).
- Không tạo `scripts/codemod/apply_naming_map.py` (prompt: dùng nếu có — không có).
- Không sửa `contracts/naming-map.json` dù phát hiện 7 thiếu sót (§7) — thuộc T-0; đã ghi lại đầy đủ để sửa một lần ở đúng tầng.
- Không chạy `pytest` (cần `AGENTOPS_TEST_PG_URL` + production đang được codemod song song ⇒ chưa phải thời điểm; exit gate của chặng là `compileall` + grep, bộ test đầy đủ chạy ở 0c).
- Không commit, không push.
