# ADR-0058 — Agent = Nhân viên số (Digital Worker); node trong quy trình = Kỹ năng; org chart theo tổ chức thật

**Status:** Proposed — chờ B (KhoiPD) duyệt cùng `approve spec v3-digital-workforce`
**Date:** 2026-10-14
**Decider:** KhoiPD (B — Builder)
**Author (M — Maker):** agent (Claude Code)
**Approver (A):** ⬜ chờ
**BMAD Delegation Level:** **L3** (đổi invariant kiến trúc §3.1 + schema `agents`/`workflows`, ảnh hưởng mọi domain)
**Affected pillars / streams:** Pillar 03 (FE/UX) · Pillar 04 (BE platform: `agents/`, `agent_types/`, `ai/persona_registry.py`, migrations) · Pillar 06 (Governance: delegation L0–L5, audit)
**Related plan(s):** `docs/specs/v3-digital-workforce.html` (R-0, R-1, R-2, R-3, R-3b, T-0, T-1) · `docs/architecture/v3-digital-workforce-architecture.html` §1 (D1), §7–§11
**Reuse strategy:** LEARN the pattern — mô hình "digital worker = danh tính + năng lực + ràng buộc; workflow = điều phối xác định" là định nghĩa hội tụ của ngành (Anthropic *Building effective agents*, Google ADK, Microsoft Agent Framework, UiPath Agents/Maestro, IBM watsonx Orchestrate). Không có thư viện nào để ADOPT; thay đổi nằm ở mô hình dữ liệu và từ vựng của chính AgentOS.

---

## Context

Code hiện tại (đã đọc 2026-10-14): một quy trình = DAG nhiều node; mỗi node là một "agent" có persona "An X" (`services/runtime/ai/persona_registry.py` gán tên theo op kind), gắn đúng 1 archetype (`services/runtime/agents/registry.py::AgentSpec`), làm đúng 1 việc. Rule `.kiro/steering/rules.md` §3.1 ghi "persona kế thừa archetype"; org chart (`services/api/routes_org_chart.py`) vẽ Phòng (7 category kỹ thuật) → Tổ (archetype) → Nhân viên.

Hệ quả nghiệp vụ: một quy trình 5 bước sinh ra 5 "nhân viên" không ai nhớ tên; người dùng không trả lời được "ai đang làm việc gì"; Portal v2 phải giấu khái niệm bằng chữ "trợ lý". Theo định nghĩa hội tụ của ngành, node đó là **tool/skill đã cấu hình** (không model tự quyết, không mục tiêu riêng, không trí nhớ), không phải agent.

B chốt 2026-10-14 (xem spec §Changelog): **Agent và Nhân viên số là một thứ nhìn từ hai phía** — Agent là tên kỹ thuật (platform, CASAN, audit), Nhân viên số là tên sản phẩm. Org chart phải theo **tổ chức thật** của công ty, không theo category kỹ thuật.

## Decision

1. **Agent (= Nhân viên số)** là thực thể có danh tính: đúng một persona "An X", một **chức danh** (`job_roles`, mới), thuộc một **bộ phận** trong cây tổ chức thật (`departments` có `parent_slug`, `tenant_id`, đồng bộ HRM/SSO), có **quản lý là người thật** (`manager_sub`) hoặc chủ sở hữu (`owner_sub`) với nhân viên số cá nhân, có cấp ủy quyền L0–L5, nơi làm việc (cluster | Bàn làm việc), trí nhớ, budget. Agent **sở hữu nhiều quy trình** (`workflows.agent_id`). Agent là chủ thể của policy và audit.
2. **Kỹ năng (skill)** = node trong quy trình = một archetype đã cấu hình tham số, **1 archetype = 1 việc**, **không có tên người**. Rule §3.1 "1 persona = 1 archetype = 1 job" **được giữ ở tầng kỹ năng** nhưng chữ *persona* dời lên tầng agent. `persona_registry.py` MUST ngừng gán tên theo op kind.
3. **Quy trình (workflow)** giữ nguyên là DAG kỹ năng chạy trên Temporal; chạy song song hay nối tiếp là chuyện bên trong quy trình.
4. **Org chart** MUST vẽ theo tổ chức thật: Pháp nhân → Khối/Phòng ban → Bộ phận → Chức danh → Nhân viên số. 7 category kỹ thuật (`agent_types/category_labels.py`) chỉ còn là nhóm trong catalog kỹ năng, không hiện trên org chart.
5. **Không rename lõi** trong v3: bảng `agents`, registry archetype, `agent_spec` schema giữ tên (English identifiers, ~8.7k token); thay đổi là **mở rộng cột + đổi nghĩa + facade `/v3/workers`**. Rename lõi (nếu có) là ADR riêng sau go-live.
6. Năm luật vận hành (MUST): (a) một agent một persona, một quản lý người thật; (b) kỹ năng không tên người, không lên org chart; (c) L của agent = max L của kỹ năng nó dùng, không vượt trần chức danh, cổng duyệt vẫn ở từng bước có hiệu ứng (`agents/delegation_hint.py::requires_human_approval`); (d) audit/chi phí ghi theo cặp agent + skill; (e) nhân viên số cá nhân chỉ chủ sở hữu thấy và dùng sổ tay cá nhân của chủ; nhân viên số dùng chung dùng persona chức danh.

## Cập nhật quyết định (B, 2026-10-14)

- **Đại phẫu rename lõi ngay trong v3, không để nợ** (OQ-4). Thay thế mục Decision §5: v3 MUST rename toàn bộ định danh lõi theo bản đồ spec D-4b: `agents`→`workers`, `agent_id`→`worker_id` (kể cả claim JWT, mapper Keycloak), `services/runtime/agents/`→`workers/`, `AgentSpec`→`Worker`, node `agent_spec`→`skill_spec`, registry `agent_types`→`skill_types`, `agent_archetypes`→`skill_types`, `agent_type_proposals`→`skill_type_proposals`, `agent_invocations`→`worker_invocations` (+`skill_id`), `agent_memory*`→`worker_memory*`, `agent_token_budget`→`worker_token_budget`, `agent_recordings`→`skill_recordings`, `session_agent_binding`→`session_worker_binding`, API `/agents`→`/workers`, `/archetypes`→`/skill-types`, FE/i18n/docs tương ứng. Migration `RENAME` idempotent; **không** alias/compat view sau cutover; gate `grep` = 0. Brand hạ tầng `agentops-*`/`AGENTOPS_*` **giữ nguyên** (B 2026-10-14: "trong ruột tự hiểu"); chỉ đổi domain hướng người dùng sang AgentOS (spec T-24).
- Alternative A3 ("rename lõi ngay") chuyển từ *rejected* sang **chosen**; rủi ro giảm bằng codemod + 4 MR theo tầng + full test/e2e (spec T-20).
- Cây tổ chức: AgentOS giữ cây `departments` riêng làm SoT, seed/sync từ claim SSO Inside khi có (OQ-11).

## Consequences

### Positive
- Người dùng nghiệp vụ nhìn thấy "ai làm gì, tốn bao nhiêu" đúng theo sơ đồ tổ chức họ đã quen; CASAN delegation L0–L5 gắn đúng chủ thể.
- Một agent học thêm quy trình mới mà không sinh thêm "người"; A2A (§11) và Cowork (§2) có chủ thể danh tính rõ để cấp card/thiết bị.
- Không rename lõi ⇒ không đụng 12 bảng `agent_*` và test hiện có.

### Negative
- Migration `agents` (bỏ ràng buộc 1 archetype, thêm 7 cột), `job_roles`, `departments.parent_slug`, `workflows.agent_id`; seed lại persona bootstrap (`bootstrap_finance.py` An Quang/An Lan…) thành agent mẫu thuộc bộ phận thật.
- `routes_org_chart.py`, trang `/agents/org` legacy, wizard teams/new (đổi nghĩa "tạo đội" → "dạy một nhân viên số một quy trình") phải sửa; i18n legacy 184 key chứa "agent".
- rules.md §3.1 và §3.9 phải cập nhật trong cùng MR.

### Neutral
- Từ "agent" vẫn tồn tại ở tầng kỹ thuật và thương hiệu AgentOps; chỉ tầng sản phẩm dùng "Nhân viên số".

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | Giữ "agent = node" như hiện tại, chỉ đổi nhãn UI | Không giải quyết "5 nhân viên cho 1 quy trình"; lệch định nghĩa agent của ngành; không có chủ thể cho A2A/Cowork. |
| A2 | Digital Worker = 1 workflow | Worker không học được quy trình thứ hai; danh tính gắn vào một SOP; không có hồ sơ nhân sự. |
| A3 | Rename toàn bộ lõi `agent*` → `worker*` ngay trong v3 | ~8.7k identifier, 12 bảng, 44 migration; rủi ro cao, không tăng giá trị cho người dùng. |
| A4 | Org chart theo 7 category kỹ thuật (như v2) | B bác 2026-10-14: không phản ánh tổ chức thật, nghiệp vụ không dùng được. |

## Implementation Tasks

### Backend (`services/api/`, `services/runtime/`)
- `services/runtime/migrations/` — migration idempotent: `job_roles`; `agents` + `job_role_id`, `department_slug`, `manager_sub`, `owner_sub`, `visibility`, `workplace`, `status`; `departments` + `parent_slug`, `tenant_id`, `head_sub`, mã HRM; `workflows.agent_id`; `run_steps`/`agent_invocations` + `skill_id` (spec T-1).
- `services/runtime/agents/registry.py::AgentSpec` — bỏ ràng buộc 1 archetype; thêm field mới.
- `services/runtime/ai/persona_registry.py` — ngừng gán persona theo op kind; node nhận nhãn kỹ năng.
- `services/api/routes_v3_workers.py` (mới) + `services/api/routes_org_chart.py` — org chart 3 tầng theo cây tổ chức.
- `services/runtime/agents/bootstrap_finance.py` — persona mẫu thành agent mẫu thuộc bộ phận thật.

### Frontend (`services/ui-v2/src/`)
- `pages/Workforce.tsx` (mới), `lib/nav.ts` — hồ sơ Nhân viên số; wizard "dạy việc" chọn agent trước (spec T-3, T-4).

### Tests
- `services/tests/test_v3_workers_contract.py` (mới): 1 agent sở hữu 2 workflow; node không còn persona; org chart 3 tầng; migration chạy 2 lần.

### Documentation
- `.kiro/steering/rules.md` §3.1, §3.9 — cập nhật invariant; `docs/conventions/digital-workforce-glossary.md` (mới).

## References

- Spec: `docs/specs/v3-digital-workforce.html` · Kiến trúc: `docs/architecture/v3-digital-workforce-architecture.html` §1 (D1 hierarchy theo layer)
- Related ADRs: 0010 (AI delegation L0–L5), 0024 (multi-agent patterns), 0053 (MCP action pattern), 0057 (self-hosted model)
- External: Anthropic "Building effective agents" (workflow vs agent); Google ADK LlmAgent/WorkflowAgent; Microsoft Agent Framework; UiPath Maestro; IBM watsonx Orchestrate.
