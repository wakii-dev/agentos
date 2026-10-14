# AgentOps — Product Vision & Core Concepts

> Source of truth cho mindset và hướng đi dự án. Mọi feature/plan phải align với document này.

## 0. North Star

AgentOps không phải một bộ workflow hardcode theo từng nghiệp vụ. AgentOps là **platform để user tự xây lực lượng Agent của họ**:

1. Platform team xây **Agent Type** và runtime/governance primitives. `Human` cũng là một Agent Type hạng nhất, không phải bước tay nằm ngoài workflow.
2. User tạo **Agent Instance** có tên riêng bắt đầu bằng `An`, không trùng theo naming scope đã được platform chốt, tự cấu hình rules, logic, endpoint, input/output và retry.
3. User kéo các Agent vào **Workflow**, tự connect thành DAG, test run, publish/version, clone/edit, schedule chạy tự động bằng Temporal.
4. Hệ thống vận hành **Run** có audit, approval, artifact, retry, schedule, tenant isolation.
5. Claude là **copilot xuyên suốt** quá trình tạo, kiểm thử, vận hành và cải tiến AgentOps; AI gợi ý và giải thích, còn platform schema/policy/human gate quyết định cái gì được lưu/chạy.

Khi một plan làm lệch 5 điểm trên, plan đó phải sửa trước khi implementation.

---

## 1. Tầm nhìn

**AgentOps** là platform AI Agentic **cấp doanh nghiệp cho toàn FPT Retail** — hạ tầng cho hành trình AI Transformation của tổ chức. Mọi user nghiệp vụ (kế toán, vận hành, nhân sự, chuỗi cung ứng, CSKH, mua hàng…) **tự tạo, cấu hình, kết nối và vận hành các AI Agent** — không cần lập trình. Platform cung cấp Agent Types (khung), user sinh ra Agent Instances (thực thể có tên, có config riêng), ghép thành Workflow, chạy tự động.

> **Phạm vi:** AgentOps là nền tảng **ngang** dùng chung toàn công ty. Tài chính / đối soát thuế là **domain pack #0 (MVP)** — bước khởi đầu chứng minh & tôi luyện nền tảng, mở đường cho mọi domain tiếp theo cùng dùng chung core. Core được thiết kế độc lập với domain để mọi nghiệp vụ cắm vào bình đẳng.

### 1.1 Domain pack model (extensibility)

Platform = **core ngang** + nhiều **domain pack dọc**. Mỗi domain pack mang phần đặc thù nghiệp vụ của mình, cắm vào cùng core:

- Agent Types dùng chung (transform/fetch/reconcile/detect/report/approval/action/mapping/notify/human…) + Agent Types riêng domain nếu cần.
- Templates / sample workflows của domain.
- **Fact-pack contract riêng** (schema số liệu để AI verbalize — finance khác HR khác CSKH).
- **Redaction policy riêng** — PII khác nhau theo domain (HR: lương/sức khỏe; CSKH: liên hệ/lịch sử mua; finance: MST/số tiền). "Số tiền không-PII" chỉ đúng với finance.
- **Eval golden set + KPI riêng**.

**Isolation 2 chiều:** pháp nhân (tenant) × domain (RBAC scope).
- **Pháp nhân** = {FPTShop, Long Châu} — security boundary từ identity, dữ liệu không được trộn (hard compliance).
- **Domain** = {`af` (kế toán-tài chính), `hr`, `legal`, `operation`, `hành chính`, `cơ sở vật chất`, …} — ownership/access scope. Đối soát thuế MVP thuộc domain `af`.

Pháp nhân và domain là **2 trục độc lập**: `longchau` là tenant, KHÔNG phải domain (template `longchau.*` cần re-tag thành `tenant=Long Châu × domain=af`). Một Run định danh bởi (pháp nhân, domain, sub-workflow, version). **Domain non-finance đầu tiên để mở rộng = HR.** Chi tiết: `docs/design/platform-domain-pack-extensibility-concept.html`.

**Naming scope:** finance MVP có thể giữ uniqueness toàn hệ thống để đơn giản hóa vận hành ban đầu. Trước khi mở nhiều domain pack, platform phải chốt naming key cho Agent `An ...` (global hay namespace theo tenant/domain) và encode nó vào Agent Catalog, API validation và DB constraint; không để UI tự suy đoán.

---

## 2. Phân tầng rõ ràng

| Layer | Ai quản lý | Ví dụ |
|-------|-----------|-------|
| **Agent Type** | Platform (dev team) | `transform`, `fetch`, `reconcile`, `detect`, `report`, `approval`, `action`, `mapping`, `notify`, `governance_gate`, `human` |
| **Agent Instance** | User | "An Quang" (fetch.cqt), "An Cao" (transform.bi), "An Hoa" (reconcile.bi_cqt) |
| **Workflow** | User | "Đối soát thuế CQT vs BI" — ghép 11 agents thành DAG |
| **Run** | System (trigger manual/schedule) | 1 lần chạy workflow với input cụ thể |

**Nguyên tắc vàng:** Business rules, endpoints, filter logic, retry config — tất cả nằm trong **Agent Instance config** do user quản lý. Source code KHÔNG chứa business rules.

**Bình đẳng Agent:** trong graph AgentOps, Agent máy, Agent AI, Agent API và Agent người đều là Agent Type/Agent Instance có config, input/output, audit, versioning và workflow edges như nhau. Khác biệt nằm ở executor và tool surface: `human` chờ người upload/download/review/bổ sung context/ra quyết định qua task UI + Temporal signal; các type tự động chạy bằng runtime tương ứng. Human step không bị hardcode thành ngoại lệ ngoài DAG. Approval/reject cũng là governed Human decision work item khi policy yêu cầu actor/evidence/audit/non-bypass.

**Decision compass:** khi cần chọn giữa "ship nhanh một flow hardcode" và "mở surface để user tự cấu hình Agent/Workflow an toàn", ưu tiên surface platform có schema, validation, tenant/RBAC, test run và versioning. Demo có thể seed sẵn agent/workflow, nhưng product direction không được quay lại hardcode nghiệp vụ.

---

## 3. Agent Instance

- Mỗi agent có **tên riêng** bắt đầu bằng "An" (An Quang, An Minh, An Thu...). Finance MVP có thể giữ tên không trùng toàn hệ thống; target enterprise dùng naming scope do platform chốt trước khi multi-domain rollout.
- Mỗi agent thuộc 1 Agent Type → kế thừa `config_schema` (JSON Schema) từ type.
- `human` Agent Type có schema/tool surface cho task assignee/role, instructions, required input/output, upload/download artifact slots, review fields, context request, SLA/reminder/escalation và resume signal vào workflow.
- User **tự cấu hình** mọi thứ qua UI:
  - Rules / filters (column, match, values, action)
  - Logic (tolerance, classification rules, detectors)
  - Endpoints (URL, method, timeout)
  - Retry policy (max attempts, backoff, timeout — wire vào Temporal)
  - Input/output schema
- Agent có lifecycle: draft → active → deprecated → archived.

---

## 4. Workflow

- User **kéo thả agents** trên Builder canvas, connect thành DAG.
- Mỗi connection = dependency (agent B chờ agent A xong mới chạy).
- Parallel branches tự nhiên (agents không depend nhau chạy song song).
- Workflow có:
  - **Test run** — chạy thử với sample data, xem output từng agent.
  - **Schedule** — trigger tự động theo cron/interval (Temporal schedule).
  - **Retry config** — per-agent hoặc per-workflow, wire vào Temporal retry policy.
  - **Clone** — nhân bản workflow thành bản mới để tuỳ chỉnh.
  - **Versioning** — mỗi lần publish = version mới, rollback được.
- Workflow là governance boundary chính cho publish/version/schedule/audit. Một requirement lớn có thể được biểu diễn bằng nhiều phase trong một workflow; chỉ tách thành workflow khác khi lifecycle/governance/outcome thực sự cần tách.

---

## 5. AI Agentic (LLM — Claude)

Claude (đã kết nối) hỗ trợ user xuyên suốt:

- **Tạo Agent**: chọn Agent Type phù hợp, gợi ý tên `An ...` chưa trùng, gợi ý config dựa trên mô tả tiếng Việt ("Tôi muốn lọc bỏ dòng có tên SP chứa 'vật phẩm'") → sinh filter rule để user duyệt.
- **Cấu hình Agent**: giải thích schema, đề xuất rules/logic/endpoint/retry policy, phát hiện config thiếu hoặc rủi ro trước khi save/test.
- **Tạo Workflow**: từ mô tả nghiệp vụ → gợi ý DAG (agents nào, connect thế nào), hoặc đề xuất nối các Agent đã có trong catalog.
- **Requirement Intake**: user upload/paste BRD, SOP hoặc yêu cầu nghiệp vụ → AI trích xuất nguồn dữ liệu/rule/gap, đề xuất Agent drafts + Workflow draft + Human tasks + test plan để user review trước khi save.
- **Vòng đời Workflow**: hỗ trợ clone/edit/version diff, sinh test-run checklist/fixture, gợi ý schedule và Temporal retry config có giải thích.
- **Debug Run**: khi agent fail → Claude phân tích log/fact context, gợi ý fix config hoặc rerun path; không tự sửa production config hay tự approve action.
- **Explain**: giải thích output, approval context, report summary, so sánh kết quả giữa các run.
- **Trong quá trình sử dụng**: chat assistant luôn available, context-aware (biết user đang ở trang nào, workflow nào, agent nào), nhưng vẫn bị ràng buộc bởi tenant/RBAC/schema/audit.

**AI posture:** AI không thay Agent Type registry, validation, Temporal policy hay human approval. AI giúp user author nhanh hơn, hiểu hệ thống hơn, và sửa config có kiểm soát hơn.

---

## 6. Runtime (Temporal)

- Mỗi workflow run = 1 Temporal workflow execution.
- Mỗi agent step = 1 Temporal activity.
- Retry policy từ agent config → inject vào activity options.
- Schedule = Temporal schedule (cron expression từ UI).
- Long-running approval = Temporal signal/wait.

---

## 7. Data Architecture

| Data | Storage | Lý do |
|------|---------|-------|
| Agent Types + config_schema | Code (registry) | Platform-defined, ít thay đổi |
| Agent Instances + config | **Database (PostgreSQL)** | User-managed, CRUD, versioned |
| Workflows (DAG definition) | **Database** | User-managed, versioned, clone-able |
| Workflow Runs + artifacts | Database + Object Storage (MinIO) | Audit trail, large files |
| Templates (seed/sample) | File JSON (bootstrap) | Seed data, import vào DB on first boot |

**Hiện trạng:** Agent instances + workflows vẫn ở file JSON. Cần migrate sang DB.

---

## 8. UI Flows (target state)

1. **Agent Catalog** → xem tất cả agents, filter by type/status, search by name
2. **Create Agent** → chọn type gồm cả `human` → đặt tên (An ...) → config form (dynamic from schema) → AI assist → save
3. **Workflow Builder** → kéo agents từ catalog vào canvas → connect → config per-step → test run → publish
4. **Workflow List** → xem, clone, edit, schedule, view runs
5. **Run Detail** → DAG view với agent names + status, click agent → detail panel (input/output/log)
6. **AI Chat** → sidebar/modal, context-aware, available everywhere
7. **Human Task Inbox** → nhận task từ `human` Agent, upload/download artifact, review kết quả, bổ sung context, submit/resume workflow
8. **Team Creation — AI-Native Workflow Creation** → 6-phase directive-first flow:
   - **Recruit**: Upload requirement doc (.docx/.pdf) or describe in NL → AI parses + analyzes
   - **Propose**: AI suggests team composition (match existing archetypes + suggest new types)
   - **Orchestrate**: AI generates collaboration flow (DSL v2 graph), user refines via directives
   - **Train**: Configure each agent via NL directives (not forms) — 6 op types supported
   - **Trial**: Dry-run with AI-generated sample data, per-agent pass/warning/fail results
   - **Activate**: Deploy with NL→cron schedule, department RBAC scope, audit trail
   - Entry path: `/teams/new`
   - Key components: `TeamCreation.tsx`, `DirectivePanel.tsx`, `AgentProfilePanel.tsx`
   - Reference: `docs/requirements/prd-ai-native-workflow-creation.html`

---

## 9. Anti-patterns (KHÔNG làm)

- ❌ Hardcode business rules trong source code
- ❌ Agent config trong file JSON trên filesystem (phải DB)
- ❌ Workflow definition chỉ ở file (phải DB + versioning)
- ❌ UI chỉ show technical IDs — phải show agent display_name
- ❌ Builder chỉ là DAG editor — phải show full config per agent
- ❌ Tách rời AI khỏi flow — AI phải embedded trong mọi bước
- ❌ Dùng AI output như config/action đã được tin cậy sẵn — mọi draft phải qua schema/policy/test/human gate
- ❌ Để AI chỉ hỗ trợ run summary mà bỏ Agent authoring, schedule/retry, clone/edit lifecycle
- ❌ Xử lý upload/review/context của con người bằng logic đặc biệt ngoài Agent Type + Workflow DAG

---

## 10. Review Checklist

Mọi plan lớn nên tự trả lời:

1. Surface này thuộc Agent Type, Agent Instance, Workflow hay Run?
2. User có tự cấu hình được rules/logic/endpoint/retry hay lại bị hardcode?
3. Tên Agent `An ...`, naming scope/uniqueness, tenant/RBAC, versioning và audit có được giữ không?
4. Workflow có đường test run, edit/clone, schedule/Temporal retry phù hợp không?
5. AI hỗ trợ ở bước nào, và schema/policy/human gate nào chặn AI đi quá quyền?
6. Nếu có việc của con người, nó đã thành `human` Agent Type với task UI/artifact/audit/signal contract chưa?

---

## 11. Roadmap Phases

| Phase | Focus | Status |
|-------|-------|--------|
| 1 | Agent Type registry + config_schema + runtime refactor | ✅ Done |
| 2 | Builder UI (dynamic form, DAG, test run) | 🔄 Partial |
| 3 | DB migration (agents + workflows → PostgreSQL) | ❌ Not started |
| 4 | Agent CRUD UI (create/edit/delete agents) | ❌ Not started |
| 5 | Schedule + retry config UI | ❌ Not started |
| 6 | AI Agentic integration (Claude chat in-app) | ❌ Not started |
| 7 | Multi-tenant, RBAC per agent/workflow | ❌ Not started |
| — | **AI-Native Workflow Creation** | ✅ Done (2026-05-24) |

### AI-Native Workflow Creation — ✅ DONE (2026-05-24)

Delivered as cross-cutting feature spanning Phases 2/5/6/7:
- **Directive-first builder** (Phase 2+6): NL directives → graph mutations, 6 op types, undo/redo
- **AI-driven team composition** (Phase 6): Requirement → AI team proposal → orchestration graph
- **Domain-agnostic onboarding** (Phase 1+6): Finance + HR via same code path, 5/5 Long Châu docs parsed
- **Schedule + RBAC** (Phase 5+7): NL→cron, department scope, tenant isolation

Reference: [`docs/requirements/prd-ai-native-workflow-creation.html`](../requirements/prd-ai-native-workflow-creation.html) | [`docs/_handoff/ai-team-stage-5-done.md`](../_handoff/ai-team-stage-5-done.md)

---

## 12. AI-Native Positioning (2026-05 Update)

### 12.1 Generation Classification

| Gen | Term | Trait | AgentOps stance |
|-----|------|-------|-----------------|
| 1 | AI Assistant | Reactive Q&A | Obsolete — do not use this term |
| 2 | AI Copilot | Inline suggestions, human does work | Obsolete — do not use this term |
| 3 | Agentic AI | Autonomous multi-step, tool use, HITL | Platform capability layer |
| 4 | **AI-Native Platform** | System designed for AI workforce, human = governor | **AgentOps target** |

**Rule**: Remove "copilot", "assistant", "helper" from all user-facing copy. Claude integration in §5 is an **Agentic AI capability** powering the platform, not a copilot.

### 12.2 Directive-First Interaction Model

Users interact via **directives** (natural language commands), not forms:

- **Pattern**: User issues directive → AI executes → Preview shown → User approves/reverts
- **Scope**: All operations — reorder steps, add/remove agents, change rules, set schedule, assign permissions
- **Fallback**: Form-based editing remains available for power users, but directive is primary
- **Audit**: Every directive = 1 audit entry with before/after snapshot

### 12.3 AI Workforce Metaphor

The platform mental model for non-technical users:

- Enterprise **recruits** AI Employee teams (not "creates workflows")
- Each Agent is a **named employee** (An...) with mission, rules, KPIs
- Workflow = **team collaboration** (not "DAG")
- Run = **shift** (not "execution")
- Requirement doc = **Job Description** for the AI team
- Publish = **Activate** (team starts working)

### 12.4 Requirement-to-Workforce Flow

New capability: user uploads business requirement → platform generates operating AI team:

1. **Recruit** — Upload requirement or describe in natural language
2. **Propose** — AI suggests team composition (match existing types + suggest new)
3. **Orchestrate** — AI generates collaboration flow, user refines via directives
4. **Train** — Configure each agent via directives (not forms)
5. **Trial** — Dry-run with AI-generated sample data
6. **Activate** — Deploy with schedule, RBAC scope, notifications

Detail: `docs/requirements/prd-ai-native-workflow-creation.html`
