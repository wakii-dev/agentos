---
inclusion: always
---

# Harness-First — AgentOps LÀ AI Agent OS (kim chỉ nam dự án · frt-aix-bo)

> **North-star (đặt TRÊN mọi steering khác).** Loaded mỗi session. Đây là **kim chỉ nam**:
> mọi việc — trace, fix, feature, refactor, spec — PHẢI được nghĩ và làm như **kỹ thuật
> Harness (L3)** theo CASAN, KHÔNG phải patch nhỏ lẻ. Các steering còn lại
> (`architecture-conformance`, `teams-wizard-architecture`, `infrastructure`, `bmad`,
> `frontend`, `techdebt`) là **APPLICATION cụ thể** của nguyên tắc này.
> Vi phạm = **BLOCK**: nâng về tầng harness/generic, không ship bản vá cục bộ.
>
> **Sự cố gốc (2026-07-16):** một loạt bug intake (thiếu `from_ref`, join mất vế 2) bị
> tiếp cận như "sửa cho case chạy" / "chỉnh prompt cho LLM đúng hơn" — một vòng lặp
> không hồi kết (`intake-resolvable-inputs` gọi là *"make the LLM perfect — unwinnable loop"*).
> Bài học: dự án này là **Harness**, độ tin cậy đến từ **engineer khung quanh LLM**, không
> phải từ việc kỳ vọng LLM chính xác. Làm nhỏ lẻ = chữa triệu chứng, không chữa tầng.

## 0. Định nghĩa — Harness là gì (grounded CASAN)

- Trong **stack AI chủ quyền 4 lớp** (Hạ tầng · Mô hình · **Harness** · Tri thức), **L3 = Harness
  = chính nền tảng AgentOps** — lớp bọc kỹ thuật deterministic điều phối agent, enforce policy,
  quan sát, và quản trị vòng đời agent (`sovereign-ai-stack.html §L3`). Đây là **AI Agent OS**.
- **Harness Engineering là differentiator lõi của CASAN**, gồm **7 component** (mọi việc PHẢI
  map vào ≥1 trong số này — `casan-readiness-scorecard`):

  | # | Component | Vai trò | Code home (SoT: scorecard) |
  |---|-----------|---------|----------------------------|
  | 1 | **Context (Ngữ cảnh)** | ground input/state cho LLM bằng dữ liệu/DSL thật | `workflow.py` + DSL template vars |
  | 2 | **Tool (Công cụ)** | năng lực agent qua registry, không tự do vô hạn | tool registry per agent type |
  | 3 | **Validation (Kiểm định)** | verify output deterministic, fail-loud | `services/runtime/ai/eval/` + `grounding_verifier` |
  | 4 | **Security (Bảo mật)** | redact PII, vault secret trước khi vào LLM | `redactor.py` + `session_vault` |
  | 5 | **Governance (Quản trị)** | delegation L0–L5, policy gate, HITL | `governance_agent` + `policy_dsl` + `delegation_hint.py` |
  | 6 | **AgentOps** | observability, cost, audit mọi lần gọi | OTel + `ai_invocations` |
  | 7 | **Orchestration (Điều phối)** | wire DAG, durable execution | `dag_scheduler` + `router.py` + Temporal |

## 1. Invariant (kim chỉ nam — ghi nhớ)

1. **Identity: đây là Harness/AI Agent OS, không phải "một app dùng LLM".** Mọi capability là một
   **increment của harness**, không phải một tính năng rời.
2. **Reliability = engineer the harness, KHÔNG perfect the LLM.** LLM non-deterministic là mặc định.
   Độ tin cậy đến từ **grounding Context + Validation deterministic + HITL/Governance gate** bọc quanh
   nó — KHÔNG từ "prompt/ví dụ cho LLM đúng hơn". Nếu lời giải là "làm LLM chính xác hơn" → **sai tầng**.
3. **Mọi việc map vào ≥1 trong 7 component.** Trước khi build: xác định component; sửa ở **tầng
   component đó (generic)**, tái dùng **canonical path** của nó — KHÔNG nhét logic bespoke bên ngoài.
4. **Fix ở harness/generic tier — KHÔNG nhỏ lẻ per-case.** Một use case fail = **generic gap** ở một
   component; fix ở đó với use case làm **test**, không thêm shortcut riêng (kế thừa + nâng
   `architecture-conformance §2` thành north-star).
5. **CASAN alignment — hướng Cấp 5 Native.** Mỗi việc phải **nâng (hoặc ít nhất không hạ)** điểm CASAN
   của component nó chạm, và để lại **Outcome đo được** (accuracy/cost/latency/MTTR). Deploy qua
   `casan-assess` (xem `bmad.md §3`).

## 2. Anti-pattern CẤM (BLOCK)

- ❌ **Patch nhỏ lẻ per-case** / một `if` cục bộ thay vì sửa component harness ở tầng generic.
- ❌ **"Làm LLM hoàn hảo"** (thêm prompt/ví dụ/mandatory-instruction) để đóng 1 case, thay vì bọc bằng
  **Context grounding + Validation deterministic**. Prompt là gợi ý, KHÔNG phải cơ chế đảm bảo.
- ❌ **Logic bespoke ngoài 7 component** — vd suy diễn rời trong builder thay vì lớp **Context**; một
  check lẻ thay vì lớp **Validation** (`eval/`/`contract_validator`/golden-gate).
- ❌ **Build capability mà không định vị component harness** → ownership mờ, không đo được, không tái dùng.
- ❌ **Silent-wrong** ở bất kỳ boundary nào (bind sai nguồn, mất vế join, drop data) — Harness phải
  **fail-loud hoặc degrade-to-resolvable**, không bao giờ đoán im lặng.
- ❌ **Làm xong mà không nâng CASAN maturity / không có Outcome** — "chạy được" là cần, KHÔNG đủ.

## 3. Conformance gate (YES tất cả trước khi build VÀ trước khi tuyên bố done; bất kỳ NO → STOP)

1. Việc này thuộc **component harness nào** (Context/Tool/Validation/Security/Governance/AgentOps/
   Orchestration)? Không map được → dừng, hỏi B.
2. Độ tin cậy đến từ **harness** (grounding + verify + HITL) hay từ **"LLM đúng hơn"**? Nếu là cái sau
   → redesign về harness.
3. Fix ở **tầng component (generic)**, tái dùng **canonical path** của component — KHÔNG per-case/bespoke?
4. Mọi boundary **fail-loud hoặc degrade-to-resolvable** — KHÔNG silent-wrong?
5. Có **nâng/không hạ CASAN score** của component + để lại **Outcome đo được**?
6. Đã soi qua **steering-application** liên quan (`architecture-conformance`, `teams-wizard`,
   `infrastructure`, `bmad`, `frontend`) như trường hợp cụ thể của nguyên tắc này?

## 4. Canonical references

- **Harness def + inventory 16 component:** `docs/architecture/sovereign-ai-stack.html §L3`.
- **7 Harness component + code home (SoT bảng §0):** `docs/architecture/agentops-casan-readiness-scorecard.html`.
- **CASAN 8 axes / 5 levels / assess:** `docs/architecture/agentops-casan-roadmap-to-level-5.html`,
  `docs/sales/casan-diagnostic-40q.md`, `scripts/casan-assess.py` (deploy gate, `bmad.md §3`).
- **Overview cập nhật theo code:** `docs/agentops-platform-architecture.html`.
- **Steering-application (trường hợp cụ thể của north-star này):**
  `architecture-conformance.md` (generic-tier, no per-case) · `teams-wizard-architecture.md` (1 shared
  edit surface) · `infrastructure.md` (prod-like, PG-only) · `bmad.md` (B/M/A/D + delegation) ·
  `frontend.md` (token/router/typed-api) · `techdebt.md` (ledger, không rải nợ).

## 5. Khi nghi ngờ — hỏi B, đừng đoán

Không rõ việc thuộc component nào, hay không rõ cách nâng nó ở tầng generic → **HỎI B (KhoiPD)** trước
khi build (rẻ hơn một lần redo sai tầng). Nêu component + canonical path mình tin là đúng và confirm.
Một *feature* goal được approve **KHÔNG override** north-star này — feature xanh trên một bản vá nhỏ lẻ,
ngoài harness, là **defect kiến trúc**, không phải done.
