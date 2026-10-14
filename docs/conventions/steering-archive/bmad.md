---
inclusion: always
---

# BMAD Operating Model — Daily Workflow Steering (frt-aix-bo)

> **↑ Application của north-star `harness-first.md`** (Harness / AI Agent OS) — B/M/A/D + delegation L0–L5 = ứng dụng của component **Governance**; `casan-assess` là deploy gate của north-star. Xác định role + component trước khi build.

> **Hard rule** — Loaded mỗi session. Distilled từ `docs/governance/bmad-operating-model.md`.
> L3+ change merge không có human-approval = **compliance violation (BLOCK)**.
>
> **Ngăn lỗi:** ownership không rõ; AI (M) quyết kiến trúc không có human (B); deploy không qua casan-assess.

## 1. Invariant — Roles (xác định cho MỌI change)

- **B (Builder):** Human — vision, constraints, architecture. Sở hữu **WHAT/WHY**.
- **M (Maker):** AI — analysis, code/test/doc gen. Thực thi **HOW**.
- **A (Approver):** Human — review output AI. Gate quality qua RAI checklist.
- **D (Driver):** AgentOps Engineer — ship, monitor, rollback.

## 2. Anti-pattern CẤM (BLOCK)

- ❌ Skip **A (approval)** cho L3+ change — compliance violation.
- ❌ **M (AI)** quyết architecture không có **B (human)** input.
- ❌ **D (operator)** deploy không có `casan-assess` pass.
- ❌ Không xác định **BMAD roles** trước khi bắt đầu — ownership mờ.

## 3. Conformance gate

- **Trước task:** xác định B/M/A/D. Check **Delegation Level** (enforced bởi `services/runtime/agents/delegation_hint.py`): L0–L2 approval recommended; **L3+ human approval REQUIRED trước merge**.
- **Merge:** L0–L2 standard PR review (A async OK); **L3+** → A hoàn tất Responsible AI Checklist (`docs/governance/responsible-ai-checklist.md`) trước merge.
- **Deploy:** D sở hữu quyết định. *Pre:* `scripts/casan-assess.py --floor 3.5` pass + RAI checklist (L3+). *Post:* D monitor dashboard 30 phút (soak).

## 4. Canonical references

- `docs/governance/bmad-operating-model.md`, `docs/governance/responsible-ai-checklist.md`.
- `services/runtime/agents/delegation_hint.py`, `scripts/casan-assess.py`, `scripts/measure-bmad-kpi.py`.
- **KPI:** ≥60% task AI-first (M = first-pass executor), đo bằng `scripts/measure-bmad-kpi.py` (rolling 30d) → report weekly #agentops-metrics.

## 5. Khi nghi ngờ — hỏi, đừng đoán

Roles / Delegation Level chưa rõ → **hỏi B** trước khi M bắt tay.
