# v3-digital-workforce — Chặng 0b / agent `runtime-core` (T-33 codemod) — DONE

> Task: **T-33 codemod tên sạch cho `services/runtime`** (TRỪ `ai/**`, `migrate.py`, `migrations/**`, `migrations_*.py`)
> Ngày **2026-10-15** · Repo `/Users/koi/Documents/workspaces/agentos` · nhánh `main` · **chưa commit** (theo luật chặng)
> Vào: `contracts/naming-map.json` (áp CHÍNH XÁC) · `docs/_handoff/v3-digital-workforce-stage-0a-naming-done.md`
> **Đọc trước khi làm chặng sau: §5 (lỗ hổng bản đồ — PHẢI vá) và §6 (hợp đồng biên cho agent khác).**

---

## 1. Files đã viết

| Nhóm | Số | Ghi chú |
|---|---|---|
| **Công cụ mới** | 1 | `scripts/codemod/apply_naming_map.py` (449 dòng, ≤500 budget §6.2) — dùng chung cho mọi agent codemod |
| **Rename (git mv)** | 39 path | 15 phép rename của bản đồ, trong đó 2 là **thư mục** (`agents/`→`workers/`, `agent_types/`→`skill_types/`) nên kéo theo file con — xem §4 |
| **Sửa nội dung** | 248 file | `services/runtime/**` trong phạm vi |

**KHÔNG chạm** (đã verify `git diff --cached --name-only` không có path nào thuộc): `services/runtime/ai/**` · `migrate.py` · `migrations/**` · `migrations_*.py` · `services/api/**` · `services/tests/**` · `services/ui*/**` · `infra/**`.

> ⚠️ **Index (staging) là tài nguyên dùng chung, ĐANG biến động — đừng tin nó, hãy tin working tree.**
> Tôi có chạy `git add -A services/runtime` một lần để lấy `--stat` ⇒ staged luôn file đang-dở của agent
> `ai` và agent `migrations`; đã `git reset` đúng các path đó. Đến cuối phiên **một agent khác lại reset
> index**, nên thay đổi của tôi giờ ở trạng thái **unstaged** (` M` ×325, `R ` ×46 …). **Không mất gì**:
> `git diff --name-only HEAD -- services/runtime` (trừ các path ngoài phạm vi) = **246 file**, thư mục
> `workers/` + `skill_types/` tồn tại, `agents/` + `agent_types/` đã mất, và các bản sửa tay còn nguyên
> (vd `scoring/conversation.py:31` có `"agent": "worker"`). `services/runtime/ai/*.py` vẫn đủ **211** file
> như HEAD. **Orchestrator chạy `git add -A` ở chặng tích hợp là đủ** (git nhận rename theo độ giống nội
> dung lúc commit, không theo trạng thái index).
>
> Cũng lưu ý: có lúc `scripts/secret-scan.sh` **lỗi cú pháp dòng 628** vì một agent đang sửa dở file đó.
> Lần quét lấy bằng chứng ở §3 chạy khi `bash -n scripts/secret-scan.sh` đã sạch (exit 0).

---

## 2. Dùng `scripts/codemod/apply_naming_map.py` (mọi agent chặng 0b)

```bash
# 0. tự kiểm engine trước khi tin nó (42 ca, gồm mọi ca mép của bản đồ)
python3 scripts/codemod/apply_naming_map.py --selftest

# 1. xem trước, kèm số hit từng rule
python3 scripts/codemod/apply_naming_map.py \
  --paths 'services/api/**' --map contracts/naming-map.json --dry-run --stats

# 2. rename module/file (python_modules + file_renames) trong phạm vi --paths
python3 scripts/codemod/apply_naming_map.py --paths 'services/api/**' --git-mv

# 3. áp phép thay chữ
python3 scripts/codemod/apply_naming_map.py --paths 'services/api/**' \
  --report tmp/api-apply.json --stats
```

**Cờ cần biết**

| Cờ | Dùng khi |
|---|---|
| `--paths <glob>` | lặp được; `a/**` = mọi thứ dưới `a/`; thư mục cũng nhận |
| `--exclude <glob>` | loại trừ **thêm** (cộng với `exclude_paths` của bản đồ, luôn áp) |
| `--exclude-node-scope <glob>` | file nằm trong `node_scope_paths` nhưng **thực chất là hàng sổ** ⇒ bỏ rule node, rơi về rule worker. Mỗi lần dùng PHẢI ghi lý do + bằng chứng vào handoff (xem §5.1) |
| `--groups g1,g2` | chạy một phần (mặc định: đủ 8 nhóm, đúng `apply_order`) |
| `--git-mv` | thực hiện rename; thư mục trước file, **tự ánh xạ lại tiền tố** nên file con dưới thư mục vừa di chuyển không bị bỏ sót |
| `--show-data-groups` | in `tables`/`columns`/`enum_values` (hợp đồng DDL/ETL) — **script KHÔNG bao giờ tự áp** chúng |
| `--dry-run`, `--stats`, `--report <json>` | xem trước / đếm theo rule / lưu báo cáo |

**Ngữ nghĩa (đã ghim bằng selftest)** — một lượt quét, mọi nhóm nối thành MỘT regex alternation theo `apply_order`; `re` lấy match **trái nhất**, cùng vị trí thì lấy **alternative đầu tiên**:

- `keep` đứng đầu ⇒ luôn thắng (dài nhất tại vị trí đó, đúng match-mode của token, phân biệt hoa/thường) ⇒ `user_agent`, `agent_card`, `agentic_enrich`, `AgentKind`, `agentgateway`, `agentops.test`, 3 carve-out ADR-0069 §6 an toàn.
- Cùng vị trí ⇒ nhóm sớm thắng: `AgentOps` dính `brand_tokens` trước rule `Agent` ⇒ `AgentOS`, không thành `WorkerOps`. `AGENTOPS_AGENT_REUSE_ENABLED` → `AGENTOS_WORKER_REUSE_ENABLED`.
- Bắt đầu sớm hơn ⇒ thắng: `/admin/archetypes` dính `api_paths` từ ký tự `/` (vị trí 0) ⇒ `/admin/skill-types` (**kebab**, đúng URL §13.1), chứ không bị rule `archetypes` ở vị trí 7 kéo thành `/admin/skill_types`. **Đây là cách xung đột "identifiers (`apply_order` §4) chạy trước api_paths (§5)" được giải mà không phải sửa bản đồ** — không có nó thì mọi route kebab sẽ sai.
- Một lượt quét ⇒ đầu ra **không bị quét lại** ⇒ không thay-dây-chuyền.
- `enum_values` / `tables` / `columns` **không** là phép thay chữ (chặn bằng `ap.error`): áp mù `enum_values` sẽ đổi `workflows.status` "active" → "published" ở mọi nơi. Tên bảng/cột trong câu SQL của mã nguồn đã được `identifiers` phủ.

Lệnh tôi đã dùng cho chặng này:

```bash
python3 scripts/codemod/apply_naming_map.py --paths 'services/runtime/**' \
  --exclude 'services/runtime/ai/**' --exclude 'services/runtime/migrate.py' \
  --exclude-node-scope 'services/runtime/specs/worker_invocation_writes.py' \
  --git-mv --stats
# → quét 441 file · đổi 248 file · 2842 phép thay · 15 rename
```

---

## 3. Exit gate (output thật)

```
$ python3 -m compileall -q services/runtime
exit=0

$ grep -rnwE 'agent|agents|agent_id|agent_type' services/runtime --include=*.py \
    | grep -v -E 'runtime/(ai|migrations)'
services/runtime/browser_session.py:107:  # … gate by user-agent and refuse          ← keep (HTTP User-Agent)
services/runtime/scoring/conversation.py:27:  # Khoá của map là TOKEN NGƯỜI DÙNG GHI…   ← comment của §5.4
services/runtime/scoring/conversation.py:28:  # "nv:", "cskh:"), KHÔNG phải tên nội bộ… ← comment của §5.4
services/runtime/scoring/conversation.py:31:  "worker": "worker", "agent": "worker", …  ← CỐ Ý, §5.4
```

**4 hit, 0 hit ngoài ý muốn**: 1 `keep` HTTP (User-Agent) + 3 do quyết định §5.4.

> Lần đo đầu còn 2 hit nữa ở `services/runtime/migrate.py:10,58` (ngữ văn `agents.archetype` / `agent ALTERs`)
> — **ngoài `FILES TO WRITE` của tôi**. Đo lại cuối phiên: agent T-33 schema đã sửa file đó
> (`git status` → ` M services/runtime/migrate.py`) ⇒ hết. **§6.1 vẫn phải đọc**: `migrations_phase4b/4c/run.py`
> thì **chưa** sửa import.

### Gate phụ (tôi thêm, vì compileall KHÔNG bắt lỗi tên liên module)

| Kiểm | Kết quả |
|---|---|
| `ruff check --select F` trên `services/runtime` | **7 = 7** (bằng y nguyên baseline `HEAD` sạch, đo bằng `git worktree add --detach tmp/wt-base HEAD`) ⇒ **0 undefined-name / import vỡ net-new** |
| Verifier import liên module (tự viết, AST: mọi `from services.* import X` có giải được tới module tồn tại + X bind ở top-level) | **0 vấn đề có nguồn trong phạm vi tôi**. Baseline sạch = 3 (đều ngoài phạm vi) |
| `apply_naming_map.py --selftest` | **42/42 đạt** |
| `scripts/secret-scan.sh --staged` + full-content 49 file mới/đổi tên + script codemod | **BLOCK=0 WARN=0 — CLEAN**. 8 `INFO` trong file của tôi là **có sẵn, không do thay đổi này** (verify: quét từng file ở `git show HEAD:<file>` ra đúng 8 INFO y hệt) — đều là chuỗi mẫu DSN `postgresql://<user>:<pass>@…` trong message lỗi (`_store_base.py:167`, `store.py:184`, `session_vault.py:81`), gán từ **lời gọi hàm** bị regex `generic-secret-assignment` bắt (`browser_worker.py:106`, `keycloak_client.py:372,402`, `social_connector/live_adapter.py:102`), và 1 số điện thoại tổng hợp (`onboarding/eval_set_generator.py:82`) |
| Số lần `register_archetype(`/`register_skill_type(` trong package | **19 = 19** ⇒ nội dung registry không đổi, chỉ đổi tên |

> Verifier import là file tạm, **đã xoá** sau khi dùng (`tmp/verify_imports.py`). Cách dựng lại: parse AST mọi `.py` dưới `services/`, với mỗi `ImportFrom` giải `level` tương đối → đường dẫn module, rồi check tên có trong binding top-level của module đích (bỏ qua module có `import *`). Dùng lại ở chặng 0c **sau khi** mọi agent xong là cách rẻ nhất để bắt lệch tên giữa các scope.

---

## 4. Rename đã thực hiện (39 path)

| Nguồn (trong `services/runtime/`) | Đích |
|---|---|
| `agents/` → `workers/` | kéo theo **25** file con, trong đó 4 đổi tên riêng: `agent_seed.py`→`worker_seed.py` · `fetch_agent.py`→`fetch_worker.py` · `governance_agent.py`→`governance_worker.py` · `mapping_agent.py`→`mapping_worker.py` |
| `agent_types/` → `skill_types/` | kéo theo **10** file con, trong đó 5 đổi tên riêng: `archetype_seed.py`→`skill_type_seed.py` · `archetype_store.py`→`skill_type_store.py` · `dataset_sink_archetype.py`→`dataset_sink_skill_type.py` · `dataset_source_archetype.py`→`dataset_source_skill_type.py` · `extractor_archetype.py`→`extractor_skill_type.py` |
| `agent_observability.py` | `worker_observability.py` |
| `specs/agent_invocation_writes.py` | `specs/worker_invocation_writes.py` |
| `specs/run_agent_spec_exec.py` | `specs/run_skill_spec_exec.py` |
| `specs/schemas/agent_spec.schema.json` | `specs/schemas/skill_spec.schema.json` |

Mọi `file_renames`/`python_modules` thuộc scope khác (`services/api/**`, `services/runtime/ai/**`, `infra/**`, `scripts/check-marketplace-agent.mjs`) **đã bị `--exclude` loại** ⇒ không đụng.

---

## 5. Lỗi đã bắt & sửa NGOÀI phép thay chữ (§13.3) — đều là silent-wrong ở biên

> Mọi lỗi dưới đây compileall **vẫn xanh**. Soi ra bằng cách đọc diff theo nhóm + đối chiếu **cả hai phía** hợp đồng (§8.5), không phải bằng chạy test.

### 5.1 [P0] Biên node ↔ hàng sổ: `specs/` vừa là node vừa là hàng sổ

`node_scope_paths` của bản đồ khai `services/runtime/specs/**` là **node scope**, nhưng `specs/agent_invocation_writes.py` là **hàng sổ**: nó ghi `agent_invocations` với FK → `agents(agent_id)` (`:71-82` `SELECT 1 FROM agents WHERE agent_id=?`), và chính bản đồ đặt tên mới cho nó là `worker_invocation_writes.py`. Áp rule node sẽ sinh `SELECT 1 FROM workers WHERE skill_id=?` — **câu SQL vỡ** (`workers` không có `skill_id`), trái `columns["agents.agent_id"]="worker_id"` (thẩm quyền cao nhất).

- **Sửa:** chạy codemod với `--exclude-node-scope 'services/runtime/specs/worker_invocation_writes.py'`.
- **Hệ quả kéo theo (đã sửa):** caller `run_skill_spec_exec.py:240` thành `_record_invocation_start(..., skill_id=skill_id, ...)` còn callee khai `worker_id` ⇒ **TypeError lúc chạy**. Đã đổi call site thành `worker_id=skill_id` + comment nêu rõ đây là biên node→FK hàng sổ (TD-0154: bind khi node id trùng một worker đã đăng ký, else NULL). Hành vi giữ nguyên v2.

### 5.2 [P0] `inputs[].source` là **giá trị enum trong dữ liệu**, hai bên ra hai tên

`skill_spec.schema.json` (node scope) ⇒ enum thành `["user","skill","fetch","upload","const"]`, nhưng producer `workers/bootstrap_{price_intel,marketing}.py` (không thuộc node scope) ra `"source": "worker"` ⇒ **4 spec mẫu fail `validate_skill_spec`**. Agent `ai` (node scope) ra `"skill"` (verify: `ai/builtin_usecase4_team.py:140`).

- **Sửa:** 4 chỗ `"source": "worker"` → `"source": "skill"`. Căn cứ: `disambiguation` quy tắc (2) — giá trị thuộc **input descriptor của một `skill_spec`** ⇒ node ⇒ `skill`; và phía schema + phía `ai` đều là `skill`.
- `dag_validator.py:171 external_sources = {"user","upload","recording","live","api"}` không chứa token này ⇒ nhánh xử lý không đổi hành vi.

### 5.3 [P0] Khoá định danh của dict `skill_spec` — 10 file, MỘT nguyên nhân

Rule `agent_spec → skill_spec` là `scope: all` (áp mọi nơi), nhưng `agent_id` trần chỉ thành `skill_id` trong 4 glob `node_scope_paths`. Ở **mọi file khác đọc/ghi một dict skill_spec** (`activities/**`, `workflow.py`, `executor.py`, `session_*.py`, `cross_domain/**`, `workers/bootstrap_*.py`) kết quả là cặp **tự mâu thuẫn** `skill_spec` + `worker_id`, trong khi trường định danh của skill-spec là `skill_id` (`specs/schemas/skill_spec.schema.json:7 required`, khớp `contracts/schemas/skill-spec.schema.json` của T-34).

Hệ quả thật (trước khi sửa):

| Chỗ | Hậu quả |
|---|---|
| `session_requirements.py:344` · `session_binding_resolver.py:102` | trả `None` ⇒ **không thu được session cần bind** ⇒ run chạy mà không có login session (silent-wrong) |
| `activities/api_fetch.py:442` | luôn rơi fallback ⇒ `_op_ref()` sai ⇒ **tra credential trong session vault trượt** |
| `activities/recording_fetch.py:202` | `None` ⇒ `_session_key_for_worker` luôn `None` ⇒ replay không tìm được session |
| `workflow.py:1354` · `executor.py:513` | audit pre-action nhận `""` ⇒ **mất id trong cổng governance** |
| `cross_domain/compile.py:281` | `spec["worker_id"]` ⇒ **KeyError** (fail-loud) |
| `cross_domain/compile.py:141` + `workers/bootstrap_{price_intel,marketing,pure_llm}.py` | producer ghi khoá `"worker_id"` ⇒ spec **thiếu `skill_id` required** ⇒ fail validate |

- **Sửa một lần, theo luật generic:** *khoá/trường định danh của một dict `skill_spec` là `skill_id`; hàng sổ (`Worker` registry row, cột DB) giữ `worker_id`.* Áp cho cả producer lẫn consumer. Chỗ giá trị node chảy vào tham số/khoá payload **tên theo hàng sổ** (`evaluate_pre_action(worker_id=…)`, `"worker_id"` trong payload audit, `KB_SYNC_WORKER_ID`) thì **giữ tên tham số** — đúng như v2 (v2 dùng `agent_id` cho cả hai vai) ⇒ 0 đổi hành vi.
- **Verify sạch:** `grep -rnE '_SPEC\["worker_id"\]|s\["worker_id"\]|spec\.get\("worker_id"\)|skill_spec[^=]{0,12}\.get\("worker_id"\)|spec\["worker_id"\]'` → trống.
- **Giữ đúng `worker_id`** (đã kiểm từng chỗ, là hàng sổ/cột DB, KHÔNG sửa): `memory/store.py`, `memory/typed_store.py`, `runtime_session_client.py`, `events.py`, `replay_engine.py`, `workers/pre_action.py`, `session_vault_bindings.py`, `analytics/bottleneck_queries.py`, `cross_domain/enterprise_service.py:271-275` (đọc `spec.worker_id` của object `Worker`), `workers/bootstrap_{finance,enterprise}.py` (hàng sổ: `display_name`/`capabilities`/`owner_role`/`risk_level`), `cross_domain/compile.py:196` (hàng chứng thực const, ghi đúng persona).

### 5.4 [P1] `scoring/conversation.py::_ROLE_MAP` — khoá là **token người dùng ghi**, không phải tên nội bộ

`_ROLE_MAP` chuẩn hoá nhãn người nói trong **bản ghi hội thoại CSKH** (`"agent:"`, `"nv:"`, `"cskh:"`, `"sale:"`…). Codemod đổi **khoá** `"agent"` → `"worker"` ⇒ dòng ghi `agent:` **không còn được nhận** ⇒ lượt bị bỏ ⇒ điểm QA đổi âm thầm. Chữ "agent" ở đây là **nhân viên CSKH (người)**, miền khác hẳn `agent` của nền tảng.

- **Sửa:** giữ `"agent"` làm **alias đầu vào** trỏ sang canonical mới: `"worker": "worker", "agent": "worker", "nhanvien": "worker", …`. Giá trị canonical + mọi phép so sánh (`last_speaker`, `n_worker`) đã đổi đồng bộ ⇒ 0 mất hành vi.
- `ConversationFacts` **không** serialize qua `asdict` (đã kiểm); `last_speaker` chỉ đi vào prompt (`scoring/evaluate.py:162`) ⇒ không phải hợp đồng dữ liệu.

### 5.5 [P1] Lỗ hổng bản đồ: token **HOA** và **ngữ văn** mang nghĩa "kỹ năng" rơi vào rule hàng sổ

`identifiers` có `ARCHETYPES`/`ARCHETYPE` hoa, nhưng **không có** `AGENT_TYPES`/`AGENT_TYPE`/`AGENT_SPECS` hoa ⇒ rơi xuống `AGENT → WORKER`:

| Baseline | Codemod ra | Đúng phải là |
|---|---|---|
| `_AGENT_TYPES` (13 hit) | `_WORKER_TYPES` | `_SKILL_TYPES` — registry **loại kỹ năng**, nằm trong package `skill_types`, `list_skill_types()` đọc nó |
| `_AGENT_SCHEMA_FILE` (4) | `_WORKER_SCHEMA_FILE` | `_SKILL_SCHEMA_FILE` — trỏ `skill_spec.schema.json` |
| `PRICE_INTEL_AGENT_SPECS` / `MARKETING_AGENT_SPECS` (8) | `*_WORKER_SPECS` | `*_SKILL_SPECS` — danh sách **skill spec** |
| `_OP_KIND_TO_AGENT_TYPE` (1, comment) | `_OP_KIND_TO_WORKER_TYPE` | `_OP_KIND_TO_SKILL_TYPE` |
| ngữ văn `agent type(s)` / `agent spec(s)` / `agent-fidelity` (20) | `worker type` / `worker-fidelity` | `skill type` / `skill-fidelity` |

- **Sửa trong phạm vi tôi:** 26 symbol + 20 chỗ ngữ văn → dạng `skill`. Căn cứ đối chiếu: agent `ai` gặp **đúng lỗ hổng này** và cũng tự chốt `_OP_KIND_TO_SKILL_TYPE` (`ai/_intake_build_transforms.py:38`) ⇒ hai scope **đã hội tụ về `skill`**.
- Cũng sửa 52 chỗ mạo từ lệch do đổi tên (`an agent` → `an worker`/`an skill` → `a worker`/`a skill`). Agent khác gặp y hệt (thấy `tmp/fix_articles.py` của họ).
- **⚠️ ĐÂY LÀ VIỆC CỦA ROOT LAYER, TÔI KHÔNG SỞ HỮU FILE:** `contracts/naming-map.json` nằm trong `exclude_paths` và không thuộc `FILES TO WRITE` của tôi ⇒ **xem §6.2, orchestrator/agent `naming` phải vá bản đồ** để `services/tests/**`, `services/iso42001/**` hội tụ cùng tên.

### 5.6 [P2] `skill_spec.schema.json` `title` sai vì file `.json` không nhận rule `scope: py|ts`

`"title": "Agent spec"` → rule `Agent` camel (`scope: all`) ⇒ `"Worker spec"`. Rule đúng (`AgentSpec → SkillSpec`) là `scope: ts`, không áp cho `.json`. Đã sửa thành `"Skill spec"` (khớp `title: SkillSpec` của `contracts/schemas/skill-spec.schema.json`). **Bài học cho agent khác: mọi file `.json`/`.yaml` chỉ nhận rule `scope: all` ⇒ phải soi tay.**

---

## 6. Việc BẮT BUỘC của chặng sau

### 6.1 `services/runtime/migrate.py` + `migrations_*.py` — T-33 schema

`migrations_phase4b.py:23`, `migrations_phase4c.py:23`, `migrations_run.py:26` đang `from services.runtime.agents.db import connect`, và `migrations_run.py:101` `from services.runtime.agents.registry import agent_registry`. Module đó **đã thành `services.runtime.workers`** ⇒ các file này **vỡ import lúc chạy** (compileall vẫn xanh). `migrate.py:10,58` còn ngữ văn `agents.archetype` / `agent ALTERs`.

Đúng thiết kế: SDD 2.3 cho T-33 **thay thế** toàn bộ bằng `migrations/agentos_core.py` (đã thấy file đó xuất hiện trong cây) ⇒ nếu các file v2 bị xoá thì tự hết. Nếu **giữ** file nào thì phải sửa import sang `workers`.

### 6.2 Vá `contracts/naming-map.json` (agent `naming` / orchestrator) — rule còn thiếu

Chèn vào `identifiers` **TRƯỚC** 3 rule `AGENTS`/`AGENT` cuối (dài/cụ thể trước):

```json
{ "old": "AGENT_TYPES",  "new": "SKILL_TYPES",  "scope": "all", "match": "snake" },
{ "old": "AGENT_TYPE",   "new": "SKILL_TYPE",   "scope": "all", "match": "snake" },
{ "old": "AGENT_SPECS",  "new": "SKILL_SPECS",  "scope": "all", "match": "snake" },
{ "old": "AGENT_SPEC",   "new": "SKILL_SPEC",   "scope": "all", "match": "snake" },
{ "old": "AGENT_SCHEMA", "new": "SKILL_SCHEMA", "scope": "all", "match": "snake" }
```

Thêm ghi chú cho `node_scope_paths`: **trường định danh của một dict `skill_spec` là `skill_id` ở MỌI path** (§5.3), và `services/runtime/specs/worker_invocation_writes.py` là **ngoại lệ hàng sổ** (§5.1). Sau khi vá, chạy lại `--selftest` rồi `--dry-run` trên các scope đã xong để xác nhận idempotent.

### 6.3 Hợp đồng biên cho từng agent (đọc **cả hai phía** trước khi sửa, §8.5)

| Agent | Phía tôi (đã đổi) | Họ phải khớp |
|---|---|---|
| **tests** | `__agentopsRecordStep` → `__agentosRecordStep`, `__agentopsRecorderActive` → `__agentosRecorderActive` (`recording_engine.py` — **tên global inject vào trang**, cả `expose_function` lẫn JS gọi đều đã đổi đồng bộ) | `services/tests/test_recording_*.py` (**3** file: `_recorder_hardening`, `_selector_retarget`, `_date_capture`) còn `expose_function("__agentopsRecordStep")` ⇒ **replay/record test sẽ fail** tới khi áp cùng map |
| **tests** | `specs/formula_lineage.py::FRAME_ATTR = "agentos_column_lineage"` | `test_dynamic_formula_excel_export.py:165` assert khoá **cũ** `is None` ⇒ sau rename test **xanh giả** (vacuous). Phải đổi sang khoá mới |
| **tests** | `PRICE_INTEL_SKILL_SPECS`, `MARKETING_SKILL_SPECS`, `_SKILL_TYPES`, `PURE_LLM_DEFAULT_SPECS` | `test_price_intel_personas.py`, `test_marketing_personas.py`, `test_pure_llm_personas.py`, `test_routes_mcp_and_proposals.py`, `test_sot_closeout_a1.py` — **cần §6.2 trước**, nếu không họ sẽ viết `*_WORKER_SPECS`/`_WORKER_TYPES` |
| **chưa ai nhận** | `_SKILL_TYPES` | `services/iso42001/operations/clause_b_metadata.py` import `_AGENT_TYPES`. **`services/iso42001/**` không nằm trong scope agent nào đã nêu** ⇒ orchestrator phải giao |
| **api** | `admin_flags.py` gọi `ff_rerun_worker_enabled` / `ff_rerun_worker_source`; `user_domain_assignments_store.py` import `services.api.role_skill_types` | ✅ đã khớp lúc tôi đo lần cuối (verifier = 0) |
| **ai** | `specs/validator.py` + 5 `workers/bootstrap_*.py` import `services.runtime.ai.skill_labels` | ✅ đã khớp |
| **ui-v2** | `analytics/bottleneck_scorer.py:171` trả `kind="worker"` (v2: `"agent"`) | FE switch trên `kind` phải đổi |
| **ui-v2 / BFF** | `session_remediation.py:169` `owner_kind: Literal["worker"]` — **discriminator của Pydantic union**, persist trong `session_remediation_store` | payload FE gửi `owner_kind` phải là `"worker"` |

### 6.4 Hợp đồng **dữ liệu / wire** cho T-41 (ETL) và T-35 (deploy)

Brand `agentops` → `agentos` (ADR-0069 §1/§6) đổi vài định danh **không chỉ là tên biến**:

| Hằng | File | Loại | Việc |
|---|---|---|---|
| `_REMOTE_ENCODING = b"binary/agentos-remote-ref-gzip"` | payload codec | **marker wire của Temporal payload** | AgentOS là Temporal mới ⇒ không có history v2. Codec server (`AGENTOS_CODEC_SERVER_ORIGINS`) phải cùng marker |
| `TABLE_REF_KIND = "agentos.table_ref/v1"`, `FRAME_ENVELOPE_KIND = "agentos.frame_envelope/v1"` | envelope bảng/frame | **marker persist** (definition_json / object store) | T-41 dịch khi ETL |
| `owner_kind="worker"` (§6.3), `BudgetLevel.WORKER="worker"` (`enum_values.worker_token_budget.level`), `SessionRunGate.WORKER`, policy input key `"worker"` + path `worker.risk_level` (`workers/runtime.py:471` ↔ `policy_registry.py:93-94`) | enum/discriminator/DSL | **giá trị persist** | T-41 dịch; policy lưu trong `governance_policy_store` phải đổi path |
| `RAW_DATASET_GRANT_ISSUER = "agentos.authorization_boundary"` | grant issuer | có thể persist trong hàng grant | T-41 kiểm |
| `b"agentos/reconciliation-cursor/v1"` | HMAC domain-separator | chỉ cursor phân trang ngắn hạn | rủi ro thấp, cursor đang bay sẽ vô hiệu |
| `"/var/lib/agentos/session-vault"`, `f"/tmp/agentos-runs/{run_id}"` | đường dẫn FS mặc định | state trên PVC | T-35 đặt PVC/env khớp |
| `ho-agentops` → **`ho-agentos`** (realm Keycloak, `keycloak.ho-agentos-infra.svc…`, `get_tracer("ho-agentos")`, client `agentos-admin`, `agentos-runtime-<chain>`, span `agentos.runtime.step`) | default trong code | **⚠️ `brand_rules` của bản đồ nói namespace là `agentos` + `agentos-infra`, KHÔNG phải `ho-agentos*`** — `brand_tokens` chỉ đổi `agentops`→`agentos` nên tiền tố `ho-` còn nguyên | **T-35 quyết:** nếu ns thật là `agentos-infra` thì các default này cần đợt sửa riêng + realm template `infra/keycloak/agentos-realm.template.json` phải khớp. Tôi **không đoán topology deploy** |
| `agentops_*` → `agentos_*` (61 series distinct trong phạm vi) + `agent.*` → `worker.*` (13 OTel attr) | metric / span attr | dashboard + alert | agent `infra` đang sửa `infra/grafana/**` — phải khớp. Carve-out `agentops_llm_decision_total` không có trong phạm vi tôi |

---

## 7. Nợ / việc mở (ghi ledger ở chặng tích hợp — task này khoá file)

| # | Sev | Việc | Bằng chứng |
|---|---|---|---|
| T-1 | P2 | **Đỏ sẵn, KHÔNG do nhánh này**: `activities/recording_fetch.py:222,226` F821 `_resolved_recording_params` / `_runtime_param_values` undefined | reproduce trên baseline `HEAD` sạch (`git worktree`): ruff F = **7 trước = 7 sau** |
| T-2 | P3 | **Đọc chết sẵn có**: `operations/extract.py:50` `ctx.extra.get("worker_id")` — v2 là `ctx.extra.get("agent_id")` mà **không producer nào** set khoá đó (`run_skill_spec_exec.py:259` chỉ set `run_id`/`step_id`/`store`/`run_inputs`) ⇒ luôn `None`, bị `_metadata` lọc bỏ. Rename giữ nguyên "chết" ⇒ 0 đổi hành vi | grep producer trên baseline = 0 |
| T-3 | P3 | `AgentKind` còn **15** chỗ (`keep` theo bản đồ — enum đã xoá ở v2, chỉ còn comment + 1 log string `workers/registry.py:87`). Bản đồ ghi "T-33 viết lại/xoá comment, KHÔNG rename" ⇒ **tôi KHÔNG sửa** (giữ `keep` là giữ; viết lại logic chuẩn hoá giá trị `kind` cũ là **đổi hành vi**, ngoài scope codemod). T-33 schema / T-41 quyết có còn cần nhánh normalise legacy không | `grep -c AgentKind` = 15 |
| T-4 | P3 | `agentic_enrich` còn **15** chỗ (`keep`, N-3 của chặng 0a) — op kind nằm trong **dữ liệu** `definition_json`. T-33/T-41 quyết đổi tên + `enum_values` hay giữ | — |
| T-5 | P3 | `$id` của `skill_spec.schema.json` vẫn `https://frt-aix-bo/specs/skill_spec.schema.json` — `frt-aix-bo` là tên repo **v2**, không có trong `brand_tokens`. Không có `$ref` tuyệt đối nào trỏ vào nó (ref trong repo là tương đối) ⇒ vô hại, nhưng nên chuẩn hoá cùng T-34 (gắn với **N-5** chặng 0a: cùng một hợp đồng, hai tên file `skill-spec.schema.json` kebab vs `skill_spec.schema.json` snake) | `head -6` file |
| T-6 | P3 | Fallback slug khi spec không có id: `specs/fetch_sources.py:62` và `activities/api_fetch.py:442` dùng `"skill"` (v2: `"agent"`). `_op_ref()` của api_fetch là **khoá tra credential trong vault** ⇒ entry nào từng lưu bằng fallback cũ sẽ mồ côi. Deploy mới + ETL nên chấp nhận được; tôi chọn `"skill"` cho **nhất quán với `fetch_sources.py`** (cùng mục đích, node scope) | diff 2 file |

---

## 8. Việc KHÔNG làm (đúng phạm vi)

- Không chạm `services/runtime/ai/**`, `migrate.py`, `migrations/**`, `migrations_*.py`, `services/api/**`, `services/tests/**`, `services/ui*/**`, `infra/**`, `services/iso42001/**`.
- **Không sửa `contracts/naming-map.json`** dù đã tìm ra 5 rule thiếu (§6.2) — không thuộc `FILES TO WRITE`, và nó nằm trong `exclude_paths`. Escalate thay vì tự sửa.
- Không áp `tables`/`columns`/`columns_dropped`/`enum_values` như phép thay chữ (hợp đồng DDL/ETL của T-33 schema + T-41); script **chặn cứng** việc này.
- Không chạy pytest (PG-only, cần `AGENTOPS_TEST_PG_URL` + nhiều scope khác đang dở ⇒ sẽ đỏ hàng loạt vì lý do không thuộc tôi). Thay bằng 5 gate ở §3 đều **so với baseline**.
- Không gắn lint/gate tên cũ vào `.githooks/pre-commit` (= **T-20**).
- Không commit, không push.
