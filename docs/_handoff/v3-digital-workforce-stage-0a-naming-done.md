# v3-digital-workforce — Chặng 0a / agent `naming` — DONE

> Task: **T-0** (+ bản đồ tên máy-đọc cho codemod **T-33**) · Ngày **2026-10-15** · Repo `/Users/koi/Documents/workspaces/agentos`
> Plan: `docs/specs/v3-digital-workforce.html` (B duyệt 2026-10-14) · SoT quyết định: `docs/_handoff/v3-digital-workforce-decisions-2026-10-14.md`
> Đọc trước khi dùng: **§3 Thống kê phủ** (biết map phủ tới đâu) và **§4 Chỗ mơ hồ** (biết chỗ nào phải xác nhận trước khi codemod).

## 1. Files đã viết (đúng 3 file, không chạm file nào khác)

| File | Nội dung |
|---|---|
| `contracts/naming-map.json` | Bản đồ tên máy-đọc v2 → v3. **38 nhóm khoá**: `tables` (13) · `columns` (20) · `columns_dropped` · `columns_add_in_t33` · `enum_values` · `python_modules` (27) · `file_renames` (11) · `identifiers` (**53 rule có thứ tự**) · `otel_attributes` (13) · `api_paths` (28) · `jwt_claims` · `env_prefix` + `env_carve_out` · `metric_prefix` + `metric_carve_out` · `brand_tokens` · `permissions` (5) · `i18n_terms` (14) · `copy_jargon` · `keep` (24) · `exclude_paths` (8) · `apply_order` · `match_modes` · `disambiguation` |
| `docs/conventions/digital-workforce-glossary.md` | Glossary vi/en = SoT từ vựng (R-1, D-4): 17 khái niệm + 4 chế độ làm việc + từ cấm trong copy + luật đặt định danh + "dùng file này ở đâu" |
| `scripts/lint-copy-jargon.mjs` | Lint chuỗi hiển thị FE (R-1). Đọc từ cấm + danh sách chừa **từ naming-map.json** (một SoT, không hardcode). Có `--selftest` (20 ca) và nhận path để dùng trong pre-commit |

## 2. Exit gate (đã chạy, output thật)

```
$ python3 -m json.tool contracts/naming-map.json >/dev/null && echo "[gate 1] json OK"
[gate 1] json OK

$ node scripts/lint-copy-jargon.mjs --selftest
[copy-jargon] SELFTEST OK — 20/20 ca đạt (4 từ cấm: agent, archetype, op-chain, trợ lý; 24 token chừa).
```

Chạy thật trên cây nguồn (không thuộc exit gate, lấy số liệu): `node scripts/lint-copy-jargon.mjs`
→ quét **110 file** `services/ui-v2/src`, **25 vi phạm** (xem §6 nợ), exit 1 đúng như thiết kế.

## 3. Thống kê phủ — map so với code THẬT (grep/parse, không phán đoán)

| Hạng mục | Hiện trạng đếm được | Trong map | Còn lại |
|---|---|---|---|
| **Bảng** mang tên cũ (`agents`, 11 bảng `agent_*`, `session_agent_binding`) | 12 / 106 bảng parse được từ `migrations*` | **12/12** (+ `departments` → `org_units` theo SDD 2.3) | 0 |
| **Cột** mang tên cũ (cặp `table.column`) | 20 cặp · 6 tên distinct (`agent_id` ở 14 bảng, `archetype`, `assigned_agent_id`, `captured_by_agent_id`, `from_agent_id`, `to_agent_id`) | **20/20** (19 rename + 1 **drop** `agents.archetype`) | 0 |
| **Module / file** Python mang tên cũ | 92 path (`find services scripts infra apps -name '*agent*' -o -name '*archetype*'`) | **0 chưa map** sau khi trừ `exclude_paths` + `services/tests/**` + `keep` | 0 |
| **Route** mang tên cũ (đã nối prefix router) | 47 | **47/47** (prefix-match, dài nhất trước) | 0 |
| **Permission** | 5 (`agent_type.{propose,review,list}`, `agents.admin`, `archetypes.admin`) trong 54 | **5/5** | 0 |
| **OTel attribute** `agent.*` | 13 | **13/13** | 0 |
| **Env `AGENTOPS_*`** | **204** tên distinct trong `*.py`, **222** nếu tính yaml/sh/json/Dockerfile | 1 rule prefix + **2 carve-out** (ADR-0069 §6) | 0 |
| **Metric `agentops_*`** | **124** series distinct trong `*.py`, **147** nếu tính infra/scripts | 1 rule prefix + **1 carve-out** `agentops_llm_decision_total` | 0 |
| **JWT claim** | `agent_id` (đọc cơ hội ở `auth.py:394`, realm **không** có mapper) | `agent_id → worker_id` + ghi rõ là **mapper MỚI** | 0 |
| **Token định danh** (mô phỏng áp cả 57 rule theo thứ tự) | **704** token py + **11** token ts mang `agent`/`archetype` | còn sót **17**, **100% là keep có chủ ý** (7× `user_agent`, 5× `agentic*`, 3× carve-out, `AgentKind` chỉ trong comment, `AGENTICALLY` trong docstring) | 0 ngoài ý muốn |
| **Copy FE** (R-1) | 110 file ui-v2 | 4 từ cấm là **dữ liệu** trong map; lint đọc từ đó | 25 vi phạm **có sẵn** (§6) |

Cách kiểm lại (một lệnh mỗi dòng, không cần phán đoán người):

```bash
python3 -m json.tool contracts/naming-map.json >/dev/null          # map hợp lệ
node scripts/lint-copy-jargon.mjs --selftest                        # lint đúng (20 ca)
grep -rhoE "CREATE TABLE (IF NOT EXISTS )?[a-z_]+" services/runtime/migrations* services/runtime/migrations/ | sort -u | grep -c agent   # 12
grep -rhoE '"agent\.[a-z_.]+"' services --include=*.py | sort -u | wc -l                                                                  # 13
grep -rhoE '\bAGENTOPS_[A-Z0-9_]+' services --include=*.py | sort -u | wc -l                                                              # 204
grep -rhoE '\bagentops_[a-z0-9_]+' services --include=*.py | sort -u | wc -l                                                              # 124
```

## 4. Chỗ mơ hồ + lựa chọn đã chốt (đọc trước khi codemod)

### 4.1 Hai nghĩa của `agent` — đây là rủi ro silent-wrong lớn nhất của chặng 0

`agent` trong v2 vừa là **hàng sổ danh tính** (bảng `agents`) vừa là **node trong DAG quy trình** (`agent_spec`).
Map tách bằng: `columns` (khoá theo `table.column`, thẩm quyền cao nhất cho DB/ETL) + `identifiers` có `paths`
(ngữ cảnh node) + khối `disambiguation` (quy tắc 4 bước, không quyết được thì **DỪNG, hỏi B**).

| Cột v2 | Chốt | Bằng chứng |
|---|---|---|
| `agents.agent_id` | `workers.worker_id` | D-4b |
| `agents.archetype` | **XOÁ** (không map) | OQ-22, ADR-0058 §6, SDD 2.3 ("KHÔNG có cột archetype trên workers") |
| `agent_recordings.agent_id` | `skill_recordings.skill_id` | D-4b "recording thuộc kỹ năng" + SDD 2.3 (`skill_id REFERENCES skills(id)`) — **thắng cả FK thật tới `agents(agent_id)`** ở v2 |
| `ai_invocations.agent_id` | `skill_id` (+ `worker_id` **thêm mới** ở T-33) | `services/runtime/ai/audit.py:95` lấy từ `meta["agent_id"]` của node đang chạy, ghi cạnh `step_id`; ADR-0058 §7d đòi cặp worker+skill |
| `contributions.agent_id` | `worker_id` | `services/runtime/agents/runtime.py:581` ghi `spec.agent_id` của `AgentSpec` (hàng sổ), vd `governance_finance_v1`; node đã có `step_id` |
| `human_tasks.agent_id` | `skill_id` (+ `worker_id` **thêm mới**) | `services/runtime/replay_engine.py:451-461` truyền id chủ recording kèm `recording_id`+`step_seq` |
| `recording_sessions_live.agent_id` | `skill_id` | cùng neo với `skill_recordings` |
| `session_agent_binding.agent_id` / `workflow_session_bindings.agent_id` | `worker_id` | D-4b chốt tên bảng `session_worker_binding` ⇒ cột theo bảng; bảng thứ hai suy theo cùng neo |
| `handoff_events.from/to_agent_id`, `tasks.assigned_agent_id`, `business_outcomes.captured_by_agent_id` | `*_worker_id` | FK/semantics hàng sổ |

**Cần T-33 xác nhận:** 4 dòng có ghi "(+ thêm mới)" và 2 dòng suy-theo-neo (`recording_sessions_live`,
`workflow_session_bindings`). Nếu T-33 chọn khác ⇒ sửa `contracts/naming-map.json` **trước** khi codemod chạy,
không sửa rời trong migration.

### 4.2 Các lựa chọn khác đã chốt (và vì sao)

| # | Mơ hồ | Chốt | Vì sao |
|---|---|---|---|
| 1 | `AgentSpec` (class) ↔ `agent_spec` (khoá JSON/DB) | class (py) → **`Worker`**; token snake → **`skill_spec`**; FE `AgentSpecForm` → `SkillSpecForm` | Đúng chữ D-4b + SDD 2.4. Đã verify `AgentSpec` là model hàng sổ (`registry.py:169` có `agent_id`/`capabilities`/`display_name`/`archetype`), còn `validate_agent_spec` (`specs/validator.py:372`) nhận **dict node** |
| 2 | `AgentFamily` (4 family) | **`SkillFamily`**, `archetype_to_family` → `skill_type_to_family` | Family suy từ **archetype** = loại kỹ năng, không phân loại nhân viên số (`agents/__init__.py:51`) |
| 3 | `chat_agent*` (bề mặt hội thoại) | **`chat_worker*`** | Chat do một nhân viên số phục vụ. Rule đặt **trước** rule node-scope, nếu không thành `chat_skill` ⇒ lệch `python_modules` + registry `CONVERSATIONAL_SURFACES` (rules §4.5) |
| 4 | `/runs/{id}/agent-work` | **`/runs/{id}/skill-work`** | Payload là đồ thị node (`_build_nodes_from_invocations/definition/steps`, `routes_runs_reports.py`) |
| 5 | `/reuse/agents` | **`/reuse/skills`** | `ai/agent_reuse.py` docstring: quét `definition_json.steps[].config.agent_spec` ⇒ tái dùng **spec node** |
| 6 | Router recording `/v1/agents/{agent_id}/recordings/…` | **`/skills/{skill_id}/recordings/…`** | `routes_recording.py:27` + `routes_recording_library.py:36` prefix `/v1/agents`; recording thuộc kỹ năng. 4 module con (`_discard`, `_versions`, `_columns`, `_params`) được `include_router` vào 2 router này ⇒ phủ bằng 1 entry prefix |
| 7 | `agentic_enrich` | **KHÔNG đổi** (`keep`) | Là **op kind nằm trong dữ liệu** `workflow_versions.definition_json` (`operations/__init__.py:34`). Đổi tên = migrate dữ liệu ⇒ ngoài thẩm quyền T-0; T-33/T-41 quyết, cần thì thêm vào `enum_values` |
| 8 | `AgentKind` | **KHÔNG đổi** (`keep`) | Enum đã bị XOÁ ở v2, chỉ còn trong **comment lịch sử** (`registry.py:30,56,99`; `routes_agents_admin.py:44`). Đổi thành `WorkerKind` sẽ viết lại lịch sử sai. T-33 xoá/viết lại comment |
| 9 | `agent_cards` (`ai/team_compose.py:374`) | **`skill_cards`** | Là card UI dựng từ spec node, **không** phải "Agent Card" của A2A ⇒ `keep` của `agent_card` phải so khớp **theo biên snake**, không phải substring |
| 10 | `services/runtime/migrations/**` | **exclude_paths** (không codemod) | SDD 2.3: T-33 **thay thế** bằng `migrations/agentos_core.py`. Codemod DDL v2 sẽ sinh bảng tên mới nhưng shape v2 ⇒ xung đột lúc boot (đúng lớp lỗi B-P0-1) |
| 11 | Brand `agentops` → `agentos` | Có trong map (`brand_tokens`), chạy **trước** `identifiers` | Nếu chạy sau, `AgentOps` thành `WorkerOps`. Đã kiểm bằng mô phỏng: `AGENTOPS_AGENT_REUSE_ENABLED` → `AGENTOS_WORKER_REUSE_ENABLED` ✓ |
| 12 | `user_agent` / `User-Agent` | `keep` (7 token) | Chuẩn HTTP. Rule snake `agent` sẽ khớp `user_agent` nếu không có bộ bảo vệ ⇒ **bắt buộc** dựng `keep` trước khi thay |

### 4.3 Lệch so với prompt chặng (giữ theo spec, ghi lại để B thấy)

| Prompt chặng | Spec/ADR | Chốt |
|---|---|---|
| Glossary ghi "Bàn làm việc/**Desk**" | D-4 hàng 7: Bàn làm việc / **Workstation** | Dùng **Workstation** (spec thắng) |
| Lint cấm **3** từ (`agent`, `archetype`, `op-chain`) | R-1 acceptance: **4** từ, thêm **"trợ lý"** | Cấm **4** từ. Lý do: R-1 là tiêu chí đã duyệt; "trợ lý" chính là cách v2 *giấu* chữ agent. Hệ quả: 25 vi phạm có sẵn (§6) |

## 5. Khuôn + hợp đồng cho stage sau

### 5.0 Đối chiếu biên với agent `contracts` (T-34) — chạy song song cùng chặng 0a

Đã đọc output của T-34 đang staged và so **hai phía** (map của tôi ↔ hợp đồng của họ): **khớp**.

| Kiểm | Kết quả |
|---|---|
| Path trong `contracts/openapi/agentos-core.yaml` | `/workers`, `/workers/{worker_id}`, `/skills`, `/skills/{skill_id}`, `/runs`, `/devices`, `/issues`, `/catalog` — **không tiền tố version** ⇒ khớp `api_paths` + ADR-0069 §3 |
| `contracts/schemas/skill-spec.schema.json` | `title: SkillSpec`, props `skill_id` · `skill_type` · `operations` ⇒ khớp rule `agent_spec→skill_spec`, `agent_type→skill_type`, node `agent_id→skill_id` |
| Token tên cũ trong `contracts/**` | Chỉ còn trong **description/doc comment** mô tả v2 ("Replaces v2 `agent_id`", "There is no `archetype` column", "what v2 called a node `agent_spec`") — không có field nào tên cũ. Gate R-2b grep `services/` + `apps/` nên không chạm; nếu T-20 mở rộng gate sang `contracts/**` thì phải allowlist phần description |
| `skill_id` pattern | T-34 để `minLength/maxLength` (slug tự do); `worker_id` = `^wk_[0-9a-f]{8,32}$` ⇒ khớp SDD 2.3 (`'wk_' + hex`) |

**Chưa khớp hoàn toàn (N-5):** tên file schema — `contracts/schemas/skill-spec.schema.json` (kebab, T-34) và
`services/runtime/specs/schemas/skill_spec.schema.json` (snake, theo convention thư mục đó, trong `file_renames`).
Cùng một hợp đồng, hai tên file. T-34 + T-33 chốt một hướng khi codemod chạy.

### 5.1 Luật dùng map

- **Thứ tự áp dụng** (`apply_order`) là **bắt buộc**: keep → exclude_paths → brand/env/metric → `identifiers` **theo đúng thứ tự mảng** → otel/api/perm/claim/enum → `python_modules`/`file_renames` → tables/columns.
- **3 match mode** (`match_modes`): `snake` (biên không-alnum, nên `validate_agent_spec` khớp `agent_spec`, `agentic`/`agentops` **không** khớp `agent`), `camel` (literal theo đoạn CamelCase), `literal`.
- **Rule có `paths`** chỉ áp trong ngữ cảnh node. Rule `agent → skill` (node scope) **rộng**: mỗi agent codemod phải soi `git diff` từng file (§13.3), token nào thật là danh tính thì đã có rule riêng đứng trước.
- **Ai dùng gì**: §6 của glossary có bảng "dùng file này ở đâu" cho T-33 / T-34 / T-20 / T-41 / FE.
- **Sửa map = sửa cả glossary trong cùng MR** (hai file phải khớp, ghi trong header glossary).

## 6. Nợ / việc mở (ghi lại, KHÔNG tự sửa ngoài scope)

| # | Việc | Đề xuất |
|---|---|---|
| N-1 | **25 chuỗi copy ui-v2 còn "trợ lý"** (17 file: wizard 14, KB 2, Login, GuardAdmin, `lib/kbLabels.ts`) — vi phạm **có sẵn**, không do thay đổi này | T-3/T-4/T-37 đổi sang "Nhân viên số" khi viết FE AgentOS. **Chưa** gắn lint vào `.githooks/pre-commit` vì sẽ chặn mọi commit ⇒ gắn sau khi copy đã sạch (hoặc gắn ở chế độ path-scoped) |
| N-2 | `services/ui/**` (legacy, ~4,6k token tên cũ) nằm trong repo `agentos` nhưng **không port** (OQ-38) | **Cần B quyết**: xoá khỏi repo `agentos`, hay allowlist vĩnh viễn trong gate T-20? Đang để trong `exclude_paths` kèm ghi chú |
| N-3 | `agentic_enrich` là op kind trong dữ liệu | T-33/T-41 quyết có đổi tên + map `enum_values` hay giữ; nếu giữ thì allowlist trong T-20 |
| N-4 | 4 cột cần **thêm mới** để giữ cặp worker+skill (`ai_invocations.worker_id`, `human_tasks.worker_id`, `worker_invocations.skill_id`, `worker_invocations.tenant_id`) | Đã ghi ở `columns_add_in_t33`; T-33 hiện thực |
| N-5 | `services/runtime/specs/schemas/agent_spec.schema.json` → `skill_spec.schema.json` (snake, theo convention thư mục đó) nhưng spec gọi contract mới là `skill-spec.schema.json` (kebab, trong `contracts/`) | T-34 sở hữu `contracts/**`: giữ **một** nội dung schema, hai vị trí khác convention tên — xác nhận khi viết T-34 |
| N-6 | Chưa ghi dòng nào vào `docs/techdebt/TECHDEBT.md` | Task này bị khoá đúng 3 file ⇒ orchestrator ghi N-1/N-2 vào ledger ở chặng tích hợp |

## 7. Việc KHÔNG làm trong task này (đúng phạm vi)

- Không viết ADR-0058 (đã tồn tại, `docs/roadmap/decisions/0058-*.md`, Status Proposed — task chỉ tiêu thụ).
- Không sửa `scripts/lint-guardrails.sh` / `.githooks/pre-commit` (gate tên sạch = **T-20**).
- Không chạm `contracts/**` ngoài `naming-map.json` (hợp đồng = **T-34**; `scripts/contracts/` đã có `.venv` của agent đó).
- Không chạm migration/schema (**T-33**), không chạy codemod (chặng 0b).
- Không commit (theo luật chặng: commit sau exit gate của orchestrator).
