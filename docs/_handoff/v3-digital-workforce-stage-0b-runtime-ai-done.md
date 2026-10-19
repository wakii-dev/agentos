# v3-digital-workforce — Chặng 0b / agent `cm-runtime-ai` (T-33) — DONE

> Task: **T-33 codemod tên sạch cho `services/runtime/ai/**`** · Ngày **2026-10-15** · Repo `/Users/koi/Documents/workspaces/agentos`
> Đọc vào: `contracts/naming-map.json` · `docs/_handoff/v3-digital-workforce-stage-0a-naming-done.md` · rules §0/§3/§13
> Đọc trước khi dùng: **§4 Hợp đồng ở biên** (ai/** giờ CHỜ gì từ cây khác) và **§5 Quyết định tự chọn + §6 Cần B/T-33 quyết**.
> Phạm vi ghi: **CHỈ `services/runtime/ai/**`** (+ file handoff này). `scripts/codemod/apply_naming_map.py` **chưa tồn tại** ⇒ tự codemod bằng ĐÚNG map, **không tạo file script đó** (driver tạm sống ở `tmp/`, đã xoá — xem §7).

## 1. Exit gate (output thật, chạy lần cuối)

```
===== GATE 1: compileall =====
$ python3 -m compileall -q services/runtime/ai
compileall: exit=0 OK

===== GATE 2: tên cũ còn lại (match semantics của map, 'keep' đã mask) =====
leftover v2 tokens: 14 in 1 distinct names
  14  departments     services/runtime/ai/kb_scope.py:{108,210,232,237,420} ·
                      kb_answer_stages.py:171 · eval/kb_golden_synth_pack.py:{65,96,158,177,268} ·
                      eval/kb_golden_synth.py:187
stale v2 FILE names: 0

===== GATE 3: import sweep (mạnh hơn compileall — cây sibling đã landed) =====
total=210 ok=202 fail_in_my_scope=0 fail_other_tree_v2_path=3 fail_py39_vs_py312=5

===== Scan bảo mật (§9) trên 131 file đã đổi =====
BLOCK=0  WARN=0  INFO=0 — CLEAN
```

**`departments` là ngoại lệ DUY NHẤT và CÓ CHỦ Ý** — đây **không phải** bảng `departments → org_units`
mà là **claim JWT/Keycloak**: `kb_scope.py:108` ("``department_codes`` comes from the ``departments``
claim (ADR-0054 §3)"), mapper thật ở `infra/keycloak/agentos-realm.template.json:116-121`
(`"claim.name": "departments"`), đọc ở `services/api/auth.py:175,333`. Map chỉ rename **bảng**, không
rename claim (`jwt_claims` chỉ có `agent_id → worker_id`). Nếu T-33 đổi cả claim ⇒ phải đổi ĐỒNG THỜI
realm + `auth.py` + `kb_scope.py` + golden pack (xem §6 OQ-4).

**8 import fail — 0 thuộc phạm vi tôi** (phân loại bằng `traceback.extract_tb` → file sinh lỗi):
- **3** lỗi do cây khác còn tên v2: `services/api/teams_draft_mutations.py:15`
  (`from services.runtime.ai.agent_identity import …`) ⇒ kéo theo `chat_worker`,
  `chat_worker_tools`, `chat_requirement_change`. **Không phải bug của ai/**.
- **5** lỗi môi trường: máy chỉ có **Python 3.9.6**, repo target **py312** (`pyproject.toml:12`).
  `dataclass(slots=True)` (3.10+) ở `services/runtime/reconciliation/provenance.py` và union
  `tuple[... | None]` runtime ở `services/runtime/ai/_intake_extract.py:5`. File sau **byte-identical
  với HEAD** (`git diff --stat` rỗng) ⇒ lỗi **có sẵn**, không do thay đổi này.

## 2. Đã đổi gì (129 file: 120 M + 9 rename)

| Hạng mục | Số | Ghi chú |
|---|---|---|
| Replacement cơ học theo map | **2 568** / 46 rule | theo đúng `apply_order`: keep → brand/env/metric → api_paths → roster-override → `identifiers` tuần tự |
| Sửa mạo từ tiếng Anh ("an skill" → "a skill") | **49** | artifact của swap token; 0 còn lại |
| Copy tiếng Việt theo glossary | **25 dòng / 13 file** | §5 D-9 |
| Sửa tay có chủ đích | **17 site** | §5 D-3/D-7/D-8/D-11 + 2 doubled-noun + 1 lệch thụt dòng |
| **Rename file** (`python_modules`) | **9** | `_agent_factory→_skill_factory` · `_intake_agent_type→_intake_skill_type` · `agent_identity→skill_identity` · `agent_reuse→skill_reuse` · `persona_registry→skill_labels` · `chat_agent{,_contract,_guard,_tools}→chat_worker{,_contract,_guard,_tools}` |

Top rule đã nổ: `agent→skill` 948 · `agent_id→skill_id` 494 · `archetype→skill_type` 226 ·
`agent_spec→skill_spec` 177 · `agents→skills` 171 · `agent_specs→skill_specs` 140 ·
`brand agentops→agentos` 53 · `AGENT_SPECS→SKILL_SPECS` 42 · `chat_agent→chat_worker` 20 ·
`op_to_agent→op_to_skill` 15 · `persona_registry→skill_labels` 13.

**Env / metric / brand** (carve-out ADR-0069 §6 giữ nguyên): `AGENTOPS_→AGENTOS_` 14 ·
`agentops_→agentos_` 35 · `agentops→agentos` 53 (logger name 44 cái: `agentops.ai.*`/`agentops.runtime.*`
→ `agentos.*`) · `AgentOps→AgentOS` 4. **Giữ**: `AGENTOPS_TEST_PG_URL` ×2, `AGENTOPS_VAULT_KEY` ×1,
`agentops_llm_decision_total` ×1, `agentops.test` ×4.

**SQL (thẩm quyền = khối `columns`, KHÔNG phải rule node-scope)** — đúng 3 chỗ trong ai/**:

| File:dòng | v2 | v3 | Căn cứ |
|---|---|---|---|
| `platform_context.py:96-99` | `FROM agents a LEFT JOIN agent_capabilities ac ON ac.agent_id = a.agent_id`, `a.agent_id`, `ac.capability_name` | `FROM workers a LEFT JOIN worker_capabilities ac ON ac.worker_id = a.worker_id`, `a.worker_id`, `ac.capability` | `tables`, `columns[agents.agent_id→worker_id]`, `columns[agent_capabilities.capability_name→capability]` — **hàng sổ danh tính, KHÔNG phải node** |
| `trial_recording.py:185` | `FROM agent_recordings` | `FROM skill_recordings` | `tables` (cột dùng: `id`,`tenant_id`,`recorded_steps`,`test_result` — không đổi) |
| `audit.py:123,142` | `INSERT INTO ai_invocations (… step_id, agent_id, …)` | `… step_id, skill_id, …` | `columns[ai_invocations.agent_id→skill_id]`; bảng `ai_invocations` **GIỮ TÊN** (D-4b) |

`api_paths`: `/v1/runs→/runs` ×4, `/v1/workflows→/workflows` ×1, `/v1/teams/…/agents/{aid}/spec` →
`/teams/{session_id}/skills/{skill_id}/spec` ×1 (sửa tay). **KHÔNG** đụng `/v1/` của bên thứ ba
(`api.anthropic.com/v1/messages`, ollama `/v1/chat/completions`, `api.frankfurter.dev/v1/latest`) — xem §5 D-4.

`builtin_usecase*_team.py` (7 file): **shape persona=1 archetype=1 job giữ nguyên**, chỉ đổi từ vựng —
`_spec(skill_id, name, skill_type, mission, inputs, output, operations)`, entry trả
`{skill_id, name, skill_type, mission, inputs, outputs, operations, acceptance_criteria}`; wiring vẫn
bằng edge + `inputs[].source`.

## 3. Canonical path (rules §3) — còn nguyên, chỉ đổi tên

| Vai trò | v3 | Verify |
|---|---|---|
| ONE op→skill wrapper (DUY NHẤT) | `ai/_skill_factory.py::op_to_skill` | `grep "def op_to_skill\|op_to_skill("` → 1 def + 3 call: `team_compose.py:136,162` (classic lane), `_intake_build_transforms.py:644` (intake lane) |
| Classic lane | `team_compose.py::compose_team_from_analysis` · `team_composer.py::propose_team` (thin shim) | còn nguyên |
| Intake lane | `intake_builder.py::build_from_mapped` | còn nguyên |
| LLM free-decompose (KHÔNG mở rộng) | `spec_generator.py::generate_skill_specs` | chỉ đổi tên, không thêm call site |
| Guard surface registry (§4.5) | `ai/guard/__init__.py:42` → `"services.runtime.ai.chat_worker_guard"` | khớp file đã rename ⇒ `services/tests/test_guard_surfaces.py` (đọc registry động) vẫn ép được guard |

Import nội bộ ai/**: **0 unresolved** (AST scan 210 module, đối chiếu với file có thật).

## 4. Hợp đồng ở biên — ai/** giờ CHỜ gì từ cây khác (stage sau PHẢI khớp)

### 4.1 Module/symbol cây khác (đã viết theo tên MỚI trong ai/**)

| ai/** import | Phải tồn tại | Trạng thái |
|---|---|---|
| `services.runtime.workers.registry::worker_registry` | từ `agents/registry.py::agent_registry` | ✅ `services/runtime/workers/` đã landed |
| `services.runtime.workers.bootstrap_finance::register_finance_workers` | từ `register_finance_agents` | ✅ dir có |
| `services.runtime.workers.patterns.planner_executor_critic::PlannerExecutorCritic` | tên class không đổi | ✅ |
| thuộc tính model hàng sổ: `spec.worker_id`, `spec.skill_type` | `AgentSpec→Worker`, `.agent_id→.worker_id`, `.archetype→.skill_type` | ⚠️ **cần xác nhận** `Worker.skill_type` có giữ (xem §6 OQ-1) |
| `services.runtime.skill_types::{list_skill_types, SKILL_TYPE_OP_FAMILY}` | từ `agent_types::{list_archetypes, ARCHETYPE_OP_FAMILY}` | ✅ `services/runtime/skill_types/` đã landed |
| `services.runtime.skill_types::{get_config_schema, get_category, flow_execution_summary}` · `.proposals::propose_type` | không đổi tên | ✅ |
| `services.runtime.specs.validator::validate_skill_spec` | từ `validate_agent_spec` (7 call site) | cây `specs/**` cùng node-scope |
| `services.runtime.specs.ids::slug_skill_id` | từ `slug_agent_id` (4 call site) | cùng trên |

### 4.2 9 module ai/** đã rename — **12 importer ngoài cây CHƯA sửa** (sẽ gãy)

```
services/api/teams_draft_mutations.py:15   from services.runtime.ai.agent_identity import (…)      ← ĐANG gãy (gate 3)
services/api/teams_draft_mutations.py:329  from services.runtime.ai._agent_factory import op_to_agent
services/api/routes_teams_specs.py:99      from services.runtime.ai.agent_reuse import resolve_scope, list_reusable_agents
services/api/routes_teams_chat.py:297      from services.runtime.ai.chat_agent import run_chat_turn
services/api/routes_org_chart.py:44        from ..runtime.ai.persona_registry import resolve_persona
services/runtime/specs/validator.py:262    from ..ai.persona_registry import canonical_persona_conflicts   (nếu chưa đổi)
services/runtime/workers/bootstrap_{finance,enterprise,marketing,price_intel,pure_llm}.py
                                           from services.runtime.ai.persona_registry import register_persona
services/tests/{test_org_chart,test_structured_field_extraction,test_routes_teams_chat,
                test_work_chain,test_teams_conversational_entry,test_persona_registry,
                test_teams_draft_coherence}.py
services/tests/test_guard_surfaces.py:26   OUTPUT_GUARD_MODULES = {…}  ← hardcode module path, phải đổi tay
```
Tên mới: `_skill_factory::op_to_skill` · `skill_identity` · `skill_reuse::{resolve_scope, list_reusable_skills}` ·
`skill_labels::{register_persona, resolve_persona, canonical_persona_conflicts}` (tên symbol persona **không** đổi) ·
`chat_worker::run_chat_turn` · `chat_worker_tools::BUILD_TEAM_TOOL`.

### 4.3 Hợp đồng DỮ LIỆU (JSON key / enum / tool name) — đã đổi ở phía ai/**

| Hợp đồng | v2 → v3 | Phía bên kia |
|---|---|---|
| session/draft key | `agent_specs → skill_specs`; `team_proposal.agents → team_proposal.skills` | `services/api/{routes_teams_*,teams_draft_*,teams_session_store,_intake_*,_teams_*}.py` + `services/ui-v2/src/components/wizard/wizardResume.ts` + **ETL T-41** (session cũ trong DB) |
| directive op type | `add_agent→add_skill`, `remove_agent→remove_skill`; payload `agent→skill`, `agent_id→skill_id`, `from_agent_id→from_skill_id` | `services/api/routes_teams_graph_operations.py:28` (whitelist), `teams_draft_mutations.py:353,357` |
| LLM tool name | `list_agent_types→list_skill_types`, `list_agents→**list_workers**`, `edit_agent_operations→edit_skill_operations` | chỉ trong ai/** (`platform_context.py` ↔ `chat_worker_contract.py`) — **đã so khớp 2 phía** |
| tool result key | `{"agent_types":…}→{"skill_types":…}`, `{"agents":…}→{"workers":…}` | như trên |
| **DSL `inputs[].source`** | `"agent" → "skill"` | ✅ **ĐÃ VERIFY 2 PHÍA**: `services/runtime/specs/schemas/skill_spec.schema.json:31` enum = `["user","skill","fetch","upload","const"]`; `specs/dag_validator.py:171` `external_sources` không chứa giá trị này (logic bù) ⇒ đổi tên trung tính hành vi; `grep '== "agent"'` toàn repo = **0** |
| `per_agent` (dry-run payload) | **ai/** không sinh key này** (chỉ `per_op`/`per_step`/`per_query`) | `services/api/_intake_dry_run*.py` + `ui-v2/src/lib/types.ts:379` tự quyết |

### 4.4 DB mà ai/** sẽ đọc (T-33 phải tạo)

`workers(worker_id, display_name, description, risk_level, status[, skill_type?])` ·
`worker_capabilities(worker_id, capability, priority)` · `skill_recordings(id, tenant_id, recorded_steps, test_result)` ·
`ai_invocations(…, step_id, skill_id, …)` (+ `worker_id` mới theo `columns_add_in_t33` — **ai/** CHƯA ghi cột đó**, xem §6 OQ-2).

## 5. Quyết định tự chọn (Autonomous Decisions) — có bằng chứng, cần map owner fold-back

| # | Vấn đề | Chốt | Vì sao |
|---|---|---|---|
| **D-1** | `identifiers` chỉ có rule **chữ thường** kèm `paths` (node-scope); biến thể **HOA/Camel** (`AGENT_SPECS`, `_OP_KIND_TO_AGENT_TYPE`, `Agent`) không có `paths` ⇒ rơi vào fallback hàng sổ `AGENT→WORKER` / `Agent→Worker` | Áp **đối ứng theo case** trong ai/**: `AGENT_TYPE[_PROPOSALS]/AGENT_TYPES→SKILL_TYPE*`, `AGENT_SPEC(S)→SKILL_SPEC(S)`, `AGENT_ID(S)→SKILL_ID(S)`, `AGENTS→SKILLS`, `AGENT→SKILL`, camel `Agent(s)→Skill(s)` | Trong ai/** khái niệm là **node = kỹ năng** (`disambiguation.node_scope_paths`). Map thành WORKER sẽ silent-wrong (vd `_OP_KIND_TO_WORKER_TYPE` cho map op→loại kỹ năng). **Đề nghị bổ sung 9+2 rule này vào `naming-map.json`** |
| **D-2** | Rule rộng `agent→skill` trong ai/** cũng quét các site **hàng sổ** | Override **trước** rule node-scope, đúng 12 mục: `agent_registry→worker_registry` (9) · `register_finance_agents→register_finance_workers` (2) · `agent_capabilities→worker_capabilities` (2) · `_load_agents→_load_workers` · `list_agents→list_workers` (3) · `exec_list_agents→exec_list_workers` · `_agent_lines→_worker_lines` · 5 module path `agents.{registry,bootstrap_finance,patterns}` | `disambiguation` bước (3): id/đối tượng đến từ registry/FK `agents` ⇒ worker. Bằng chứng từng site: `platform_context.py:86-137` (đọc bảng hàng sổ), `activate_flow.py:164-171`, `spec_workflow.py:77-85` |
| **D-3** | `agents.archetype` **bị DROP** (`columns_dropped`, SDD 2.3 "KHÔNG có cột archetype trên workers") nhưng `platform_context._load_workers` SELECT nó | SELECT `a.skill_type` + **comment loud** nêu rõ cột có thể KHÔNG tồn tại, T-33 sở hữu quyết định; nhánh `except _SOURCE_ERRORS` sẵn có ⇒ **degrade-to-resolvable** (log warning + fallback registry), không silent-wrong | Hai lựa chọn (giữ `archetype` / đổi `skill_type`) **hành vi runtime giống nhau**; chọn tên v3 để từ vựng nhất quán + gate sạch, nhưng **ghi rõ bất định** thay vì khẳng định cột tồn tại (§13.1.5) |
| **D-4** | `api_paths` có rule `"/v1/": "/"` | Chỉ áp cho **resource của mình** (`/v1/teams/`, `/v1/workflows`, `/v1/runs`) | Blanket sẽ phá URL bên thứ ba: `api.anthropic.com/v1/messages` (`llm_service.py:490`), ollama `/v1/chat/completions` (`llm_openai_compat.py:10`), `api.frankfurter.dev/v1/latest` (`builtin_usecase7_team.py:30`) |
| **D-5** | `enum_values.workflows.status: active→published` | **KHÔNG áp** (`activate_flow.py:654` giữ `status = 'active'`) | Đổi **giá trị dữ liệu** = đổi hành vi (khác tập row), thuộc T-33 (DDL) + T-41 (ETL); deliverable chặng này là "module/identifier/SQL/env/metric/claim", không có enum value. ⇒ **§6 OQ-3** |
| **D-6** | `departments` | Giữ | Là **claim**, không phải bảng (bằng chứng §1) |
| **D-7** | `AgentIOFlow.tsx` (4 site comment) | **Viết lại comment**, không rename | Component chỉ tồn tại ở `services/ui/**` (legacy, `exclude_paths`, OQ-38 "không port"); ui-v2 **không có** counterpart (`grep IOFlow services/ui-v2` = 0) ⇒ rename thành `SkillIOFlow` là **bịa file không tồn tại** (§13.1.5). Giữ sự thật ("needs-detail check của FE builder v2, legacy, chưa port") mà bỏ tên dangling |
| **D-8** | `updateAgentSpec` (hàm FE, nhắc trong docstring py) | `updateSkillSpec` | Rule py `AgentSpec→Worker` sẽ ra `updateWorker` (sai); rule ts đúng là `AgentSpec→SkillSpec` |
| **D-9** | Copy tiếng Việt sau swap token đọc sai ("đội ngũ skill", "Skill xử lý dữ liệu") | Theo **glossary**: worker="Nhân viên số", skill="Kỹ năng", skill_type="Loại kỹ năng". 25 dòng/13 file: `platform_context`(9), `chat_worker_contract`(3), `chat_worker`(2), `chat_worker_tools`(2), `_intake_retention`(3), `job_analyzer_mock`(2), `intake_mapper`(2), `guard/surface_copy`(1), `spec_generator`(1), `spec_edit_proposer`(2), `intake_from_columns`(1), `directive_parser_mock`(1), `skill_reuse`(1) | Prompt/tool-description là **grounding của LLM**: tên tool mới (`list_workers`) phải khớp mô tả ⇒ nếu để "skill" trong câu tiếng Việt thì vừa sai glossary vừa lệch grounding. **Kèm**: bỏ từ cấm **"trợ lý"** trong `guard/surface_copy.py:30` (R-1) |
| **D-10** | Từ vựng **người dùng nhập** (không phải định danh): regex mock parser + hint list | Thêm `kỹ năng` vào alternation `(?:skill|kỹ năng|bước|step)` (`directive_parser_mock.py:227,229,241`); `_DECOMPOSE_HINTS` đổi 4 cụm Việt → "nhiều kỹ năng / tách kỹ năng / kỹ năng riêng / kỹ năng độc lập", giữ 4 cụm Anh | v2 bắt chữ "agent" vì **đó là từ vựng sản phẩm v2**; v3 người Việt gõ "kỹ năng". Không thêm ⇒ "thêm kỹ năng X" rơi vào regex 2 và lấy tên sai ⇒ **mất năng lực v2 đã có** (không phải feature mới) |
| **D-11** | `agent_reuse_scope` (settings attr, chỉ trong docstring của tôi) | `skill_reuse_scope` | Theo rule node-scope. ⚠️ **Lệch cây khác**: `services/api/config.py:431` (roster scope) sẽ thành `worker_reuse_scope`, `routes_teams_specs.py:101` (node scope) đọc `skill_reuse_scope`, env là `AGENTOS_WORKER_REUSE_SCOPE` (0a §4.2 #11) ⇒ **§6 OQ-5** |
| **D-12** | "an agent" → "an skill" (49 site) | Pass sửa mạo từ `a/an/A/An` + {skill*,worker*} | Artifact cơ học; 0 còn lại (`grep -i "\ban (skill\|worker)"` = 0). ⚠️ **Cây khác có cùng artifact** — vd `services/api/auth.py:106,390` "an worker_id" ⇒ orchestrator nên chạy pass tương tự cho `services/{api,runtime}/**` |

## 6. Cần B / T-33 quyết (KHÔNG tự làm — ngoài thẩm quyền chặng này)

| # | Việc | Bằng chứng | Đề xuất |
|---|---|---|---|
| **OQ-1** | `worker_registry.lookup(spec["skill_id"])` — registry **hàng sổ** đang được tra bằng **id node** | `spec_workflow.py:77-85` (`spec` là `skill_spec` dict; `disambiguation` bước 2 ⇒ `skill_id`); cùng lớp với `platform_context.py:131` (`spec.worker_id` từ registry) | Hành vi này **có sẵn ở v2** (node spec id = persona id). v3: hoặc registry nhận cả 2 khoá, hoặc node spec mang thêm `worker_id`. Quyết ở T-33/T-41 rồi sửa 1 chỗ |
| **OQ-2** | `columns_add_in_t33`: `ai_invocations.worker_id`, `human_tasks.worker_id` | `audit.py:95,123` chỉ ghi `skill_id` (+`step_id`) | T-33 tạo cột; nếu muốn ghi cặp worker+skill (ADR-0058 §7d) thì cần **thay đổi hành vi** ở `audit.py` — ngoài scope "không đổi hành vi" của chặng này |
| **OQ-3** | `workflows.status: active→published` | `activate_flow.py:654` `SELECT * FROM workflows WHERE id = ? AND status = 'active'` | T-33 chốt enum; khi đó sửa **đồng thời** DDL + ETL + 1 dòng SQL này |
| **OQ-4** | Claim `departments` có đổi theo bảng `org_units` không | realm `agentos-realm.template.json:116-121`, `auth.py:175,333`, `kb_scope.py` | Nếu đổi: realm + auth + kb_scope + golden pack trong **cùng một MR** |
| **OQ-5** | 1 hợp đồng, 3 tên: `skill_reuse_scope` (ai/) vs `worker_reuse_scope` (config.py roster-scope) vs env `AGENTOS_WORKER_REUSE_SCOPE` | D-11 | Chốt **một** tên, thêm vào `identifiers` để mọi cây ra cùng kết quả |
| **OQ-6 [P1]** | **Lỗ hổng map**: `disambiguation.node_scope_paths` cho cây api chỉ có `routes_teams*.py` + `routes_builder*.py`, nhưng **31 file `services/api/*.py` khác** mang token node-semantic (`agent_spec(s)`, `op_to_agent`, `add_agent`, `per_agent`) ⇒ sẽ bị codemod thành `worker_*` và **lệch key với ai/**| `_dataset_read_access, _intake_activate_bridge, _intake_column_gate, _intake_definition, _intake_dry_run{,_exec,_fixtures}, _intake_golden, _intake_join_uniqueness, _intake_routes_dry_run, _provisional_recording_binding, _runs_dag_builders, _runs_helpers, _source_sample_resolver, _teams_{contract,coverage_policy,decompose,spec,trial_binding,trial_fixtures,trial_session_map}, _v2_shapes, config_flags, errors, routes_{agents,intake,runs,workflows}, teams_draft_mutations, teams_draft_read_helpers, teams_session_store` (+ `services/runtime/scoring/pipeline.py`) | **Bổ sung glob vào `node_scope_paths`** trước khi chạy codemod cây api, nếu không sẽ sinh đúng lớp bug §8.5 (test 2 phía xanh, runtime gãy) |

## 7. Việc KHÔNG làm (đúng phạm vi)

- **Không** tạo `scripts/codemod/apply_naming_map.py` (prompt cấm; chưa có agent nào tạo). Driver tạm
  (`tmp/codemod_runtime_ai.py`, `tmp/verify_runtime_ai_names.py`, `tmp/fix_articles.py`) — `tmp/` gitignored
  (`.gitignore:42`), **đã xoá sau khi chạy gate**.
- **Không** chạm `contracts/naming-map.json` (của T-0) — mọi đề nghị sửa map ở §5/§6.
- **Không** chạm `services/api/**`, `services/runtime/{workers,skill_types,specs,migrations*}/**`,
  `services/tests/**`, `services/ui{,-v2}/**` — §4 là danh sách việc cho chủ sở hữu từng cây.
- **Không** ghi `docs/techdebt/TECHDEBT.md` (task khoá đúng `services/runtime/ai/**`) ⇒ orchestrator ghi
  **OQ-5** (P2, 1 hợp đồng 3 tên) và **OQ-6** (P1, lỗ hổng map) vào ledger ở chặng tích hợp.
- **Không** commit (luật chặng). Index: đã `git add` **đúng 18 path** của 9 rename (một agent khác đã
  `git reset` làm mất pairing rename giữa chặng); 7/9 git nhận `R`, 2/9 hiện `D+A` vì file nhỏ + đổi
  nhiều (`-M20%` ⇒ đủ 9 rename). Nội dung đã kiểm: `_intake_skill_type.py` 13 dòng, `skill_identity.py` 36 dòng.

## 8. Lệnh kiểm lại (một lệnh/dòng, không cần phán đoán người)

```bash
python3 -m compileall -q services/runtime/ai                       # exit 0
grep -rnc "def op_to_skill\|op_to_skill(" services/runtime/ai --include=*.py | grep -v ":0"  # 4 = 1 def + 3 call
grep -rn "chat_worker_guard" services/runtime/ai/guard/__init__.py # registry khớp file
grep -rc "agent_id\|archetype\|agent_spec" services/runtime/ai --include=*.py | grep -v ":0"   # rỗng
grep -rn '== "agent"' services --include=*.py | grep -v tests      # rỗng (DSL source đã 2 phía)
bash scripts/secret-scan.sh $(git status --porcelain services/runtime/ai | awk '{print $NF}')  # CLEAN
```
