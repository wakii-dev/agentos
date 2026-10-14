# ADR-0058 — Agent = Nhân viên số (Digital Worker); node trong quy trình = Kỹ năng; org chart theo tổ chức thật; tên sạch từ đầu trong deployment mới

**Status:** Proposed — chờ B duyệt cùng `approve spec v3-digital-workforce`
**Date:** 2026-10-14 (vòng 3)
**Decider:** KhoiPD (B — Builder, CTO)
**Author (M — Maker):** agent (Claude Code)
**Approver (A):** **KhoiPD (CTO)** — ⬜ chờ ký **Responsible AI Checklist** (`docs/governance/responsible-ai-checklist.md`, validate bằng `services/runtime/ai/responsible_ai_check.py::validate_checklist`) trước merge. Miễn RAI phải ghi trong một ADR riêng (rules §11).
**BMAD Delegation Level:** **L3** (đổi invariant kiến trúc + mô hình dữ liệu lõi, ảnh hưởng mọi domain)
**Affected pillars / streams:** Pillar 03 (FE/UX) · Pillar 04 (BE platform: `services/runtime/agents/`, `services/runtime/agent_types/`, `services/runtime/ai/persona_registry.py`, migrations) · Pillar 06 (Governance: delegation L0–L5, audit)
**Related plan(s):** `docs/specs/v3-digital-workforce.html` (R-0…R-3b, T-0, T-1) · `docs/architecture/v3-digital-workforce-architecture.html` §1 (D1), §7–§11 · **ADR-0069** (deployment mới + schema sạch + ETL)
**Reuse strategy:** LEARN the pattern — "digital worker = danh tính + năng lực + ràng buộc; workflow = điều phối xác định" là định nghĩa hội tụ của ngành (Anthropic *Building effective agents*, Google ADK, Microsoft Agent Framework, UiPath Agents/Maestro, IBM watsonx Orchestrate). Không có thư viện để ADOPT; thay đổi nằm ở mô hình dữ liệu và từ vựng của chính AgentOS.

---

## Changelog

| Vòng | Ngày | Thay đổi |
|---|---|---|
| 1 | 2026-10-14 | Bản đầu: agent = nhân viên số, node = kỹ năng, org chart theo tổ chức thật; **không rename lõi** trong v3 (facade `/v3/workers`), A3 "rename ngay" bị loại. |
| 2 | 2026-10-14 | B chốt "đại phẫu rename lõi ngay, không để nợ" ⇒ A3 chuyển thành chosen; mâu thuẫn với Decision §5 của vòng 1. |
| **3** | **2026-10-14** | **v3 là HỆ THỐNG MỚI** (ADR-0069): không `RENAME` tại chỗ, không compat-view, không facade version — **schema mới đặt tên sạch từ đầu** trong deployment mới, dữ liệu v2 vào bằng ETL. Decision bên dưới được **viết lại thành MỘT quyết định duy nhất** (board review §8 dòng 37). B-P0-1 (rename đối đầu replay-DDL-mỗi-boot) và OQ-23 (cửa sổ bảo trì) **không còn**. Bỏ cột `archetype`; tên hiển thị run = "Ca làm"; `org_units` thay `departments.parent_slug`. |

## Context

Code v2 (đã đọc 2026-10-14): một quy trình = DAG nhiều node; mỗi node là một "agent" có persona "An X" (`services/runtime/ai/persona_registry.py` gán tên theo op kind), gắn đúng 1 archetype (`services/runtime/agents/registry.py::AgentSpec`), làm đúng 1 việc. Org chart (`services/api/routes_org_chart.py`) vẽ Phòng (7 category kỹ thuật) → Tổ (archetype) → Nhân viên.

Hệ quả nghiệp vụ: một quy trình 5 bước sinh ra 5 "nhân viên" không ai nhớ tên; người dùng không trả lời được "ai đang làm việc gì"; Portal v2 phải giấu khái niệm bằng chữ "trợ lý". Theo định nghĩa hội tụ của ngành, node đó là **tool/skill đã cấu hình** (không model tự quyết, không mục tiêu riêng, không trí nhớ), không phải agent.

**Sự thật về code đã verify (board review §8):** registry archetype hiện có **14 base** — `services/tests/test_org_chart.py:54-56` assert `len(archetypes) == 14` (board review ghi thêm 3 archetype mở rộng đăng ký lúc import ⇒ tổng 17; con số 17 trích từ board review, M chỉ verify được 14). `departments.slug` là **PRIMARY KEY toàn cục, không scope tenant** (`services/runtime/migrations/sot_closeout.py:73-84`) ⇒ không thể gắn cây `parent_slug` đa tenant lên chính bảng đó. Bảng audit lời gọi model là **`ai_invocations`** (không phải `agent_invocations`); cột người/khởi tạo run là **`initiator`** (`services/runtime/migrations/base_schema.py:44`), không phải `requested_by`.

B chốt: **Agent và Nhân viên số là một thứ nhìn từ hai phía** — Agent là tên kỹ thuật (platform, CASAN, audit), Nhân viên số là tên sản phẩm. Org chart phải theo **tổ chức thật** của công ty, không theo category kỹ thuật.

## Decision

1. **Agent (= Nhân viên số)** là thực thể có danh tính: đúng một persona "An X", một **chức danh** (`job_roles`), thuộc một **đơn vị tổ chức** trong cây tổ chức thật (`org_units`, scope theo `tenant_id`, có `parent_id`, đồng bộ/seed từ HRM-SSO khi có), có **quản lý là người thật** (`manager_sub`) hoặc chủ sở hữu (`owner_sub`) với nhân viên số cá nhân, có cấp ủy quyền L0–L5, nơi làm việc (cluster | Bàn làm việc), trí nhớ, budget. Agent **sở hữu nhiều quy trình**. Agent là chủ thể của policy và audit.
2. **Kỹ năng (skill)** = node trong quy trình = một **loại kỹ năng** (skill type) đã cấu hình tham số, **1 loại = 1 việc**, **không có tên người**. Luật "1 persona = 1 loại = 1 job" được giữ ở **tầng kỹ năng**, nhưng chữ *persona* dời lên **tầng agent**. Logic gán tên theo op kind (`persona_registry.py` của v2) **KHÔNG** được port sang deployment mới.
3. **Quy trình (workflow)** giữ nguyên là DAG kỹ năng chạy trên Temporal; song song hay nối tiếp là chuyện bên trong quy trình. **Tên hiển thị của một lần chạy = "Ca làm"** (EN: "Shift"); định danh kỹ thuật vẫn là `runs` / `run_id`.
4. **Org chart** MUST vẽ theo tổ chức thật: Pháp nhân → Khối/Phòng ban → Bộ phận → Chức danh → Nhân viên số. 7 category kỹ thuật chỉ còn là nhóm trong **catalog kỹ năng**, không hiện trên org chart.
5. **Tên sạch từ đầu, KHÔNG rename tại chỗ** (thay §5 của vòng 1 và "đại phẫu rename" của vòng 2): deployment mới (ADR-0069) tạo schema mới với tên đích — `workers`, `skills`, `skill_types`, `job_roles`, `org_units`, `workflows`, `runs`, `worker_invocations` (có `tenant_id` + `skill_id`), `worker_memory*`, `worker_token_budget`, `skill_recordings`, `session_worker_binding` — và **không** `RENAME`, **không** compat-view, **không** alias, **không** facade `/v3/*`. API theo resource, **không tiền tố version**: `/workers`, `/skills`, `/skill-types`, `/runs`. Claim JWT/mapper Keycloak dùng `worker_id` (claim **mới** — board review §8 dòng 8: realm/provision hiện **0 hit** `agent_id`, `services/api/auth.py` fallback theo `azp`). Dữ liệu v2 vào bằng **ETL idempotent có đối soát** (ADR-0069), nên tên cũ `agents`/`agent_*` chỉ còn tồn tại ở **phía nguồn** của ETL.
6. **Bỏ cột `archetype` trên `workers`.** Loại kỹ năng được phép của một chức danh do `job_roles.default_skill_types` quyết định; một agent dùng nhiều loại kỹ năng qua các quy trình nó sở hữu.
7. Năm luật vận hành (MUST): (a) một agent một persona, một quản lý người thật; (b) kỹ năng không tên người, không lên org chart; (c) L của agent = max L của kỹ năng nó dùng, không vượt trần chức danh, cổng duyệt vẫn ở từng bước có hiệu ứng (khuôn `services/runtime/agents/delegation_hint.py::requires_human_approval`); (d) audit/chi phí ghi theo cặp **agent + skill** (`worker_invocations.skill_id`); (e) nhân viên số cá nhân chỉ chủ sở hữu thấy và dùng sổ tay cá nhân của chủ (ADR-0065); nhân viên số dùng chung dùng persona chức danh.

## Consequences

### Positive
- Người dùng nghiệp vụ nhìn thấy "ai làm gì, tốn bao nhiêu" đúng theo sơ đồ tổ chức họ đã quen; CASAN delegation L0–L5 gắn đúng chủ thể.
- Một agent học thêm quy trình mới mà không sinh thêm "người"; A2A (ADR-0062) và Cowork (ADR-0059) có chủ thể danh tính rõ để cấp card/thiết bị.
- **Không có lớp nợ rename**: không migration `RENAME`, không 27 constraint/index phải đổi tên, không guard thứ tự DDL đối đầu cơ chế replay-mọi-boot (B-P0-1 biến mất), không compat-view phải xoá sau cutover.

### Negative
- Phải viết **ETL + đối soát** cho mọi bảng mang nghĩa mới (ADR-0069) thay vì "đổi tên rồi chạy tiếp"; sai sót ETL là rủi ro dữ liệu, cần số dòng + checksum.
- Hai hệ chạy song song một thời gian (v2 chỉ-đọc dần): hai dashboard, hai bộ chart, hai realm — chi phí vận hành tạm thời (tắt v2 sau bộ phận cuối + 30 ngày).
- Wizard "dạy việc", org chart, i18n phải viết theo từ vựng mới ngay từ đầu trên `services/ui-v2`.

### Neutral
- Từ "agent" vẫn tồn tại ở tầng kỹ thuật tổng quát (A2A "agent card", "AI agent") và trong v2; chỉ **mô hình dữ liệu và sản phẩm của AgentOS** dùng "Nhân viên số / kỹ năng".

## Alternatives Considered

| # | Alternative | Why rejected |
|---|-------------|--------------|
| A1 | Giữ "agent = node" như v2, chỉ đổi nhãn UI | Không giải quyết "5 nhân viên cho 1 quy trình"; lệch định nghĩa agent của ngành; không có chủ thể cho A2A/Cowork. |
| A2 | Digital Worker = 1 workflow | Worker không học được quy trình thứ hai; danh tính gắn vào một SOP; không có hồ sơ nhân sự. |
| A3 | **Rename tại chỗ** trên DB v2 (`agents`→`workers`…) | B-P0-1: repo replay toàn bộ DDL idempotent mỗi boot (`services/runtime/migrations/__init__.py:271-290` đã có bình luận về chính lỗi thứ tự này cho `kind→archetype`) ⇒ guard sai thứ tự làm mất worker; 26 FK/ALTER lịch sử + 27 constraint/index tên cũ; cần cửa sổ bảo trì (OQ-23). Deployment mới (ADR-0069) đạt đúng mục tiêu "tên sạch" mà không mang rủi ro này. |
| A4 | Org chart theo 7 category kỹ thuật (như v2) | Không phản ánh tổ chức thật, nghiệp vụ không dùng được. |
| A5 | Giữ facade `/v3/workers` trên schema cũ | Hai từ vựng song song mãi mãi; mọi truy vấn/audit vẫn mang tên cũ; trái "API theo resource, không tiền tố version" (ADR-0069). |

## Implementation Tasks

### Backend (deployment mới)
- `services/runtime/migrations/` (deployment mới) — schema sạch: `job_roles`, `org_units` (tenant-scoped, `parent_id`), `workers` (+ `job_role_id`, `org_unit_id`, `manager_sub`, `owner_sub`, `visibility`, `workplace`, `status`; **không** `archetype`), `skills`/`skill_types`, `workflows` (+ `worker_id`), `runs`, `run_steps` (+ `skill_id`), `worker_invocations` (+ `tenant_id`, `skill_id`). Idempotent (`IF NOT EXISTS`), chạy 2 lần không lỗi; status set khai trong một chỗ (khuôn `services/runtime/migrations/status_checks.py`).
- `services/api/routes_workers.py` (mới) — `/workers`, `/skills`, `/skill-types` (không tiền tố version); `services/api/routes_org_chart.py` (khuôn) — org chart theo `org_units` + `job_roles`.
- `services/runtime/workers/` (mới, khuôn `services/runtime/agents/`) — `Worker`/`SkillSpec`; **không** port `persona_registry.py` gán tên theo op kind.
- ETL + bản đồ nguồn→đích (`agents`→`workers`, `ai_invocations.initiator` → `runs.initiator`, …): ADR-0069.

### Frontend (`services/ui-v2/src/`)
- `pages/Workforce.tsx` (mới) + `lib/nav.ts` (hiện có) — hồ sơ Nhân viên số; wizard "dạy việc" chọn agent trước; nhãn "Ca làm" cho run (i18n `vi` + `en` cân bằng).

### Tests
- `services/tests/test_workers_contract.py` (mới): 1 agent sở hữu 2 workflow; node không còn persona người; org chart theo `org_units` 3 tầng; migration chạy 2 lần; **đỏ-khi-gỡ**: không tồn tại cột `workers.archetype`.

### Documentation
- `.kiro/steering/rules.md` §3.1/§3.9 (repo mới) — cập nhật invariant; `docs/conventions/digital-workforce-glossary.md` (mới) — Nhân viên số · Kỹ năng · Quy trình · **Ca làm**.

## References

- SoT quyết định: `docs/_handoff/v3-digital-workforce-decisions-2026-10-14.md` §2, §8
- Board review: `docs/architecture/v3-digital-workforce-board-review.html` §8 dòng 7, 8, 10, 32, 37 · B-P0-1
- Spec: `docs/specs/v3-digital-workforce.html` · Kiến trúc: `docs/architecture/v3-digital-workforce-architecture.html` §1 (D1)
- Related ADRs: **0069** (deployment mới + ETL), 0010 (delegation L0–L5), 0024 (multi-agent patterns), 0053 (MCP action pattern), 0057 (self-hosted model), 0062 (A2A), 0065 (sổ tay cá nhân)
- External: Anthropic "Building effective agents"; Google ADK LlmAgent/WorkflowAgent; Microsoft Agent Framework; UiPath Maestro; IBM watsonx Orchestrate
