# Implementation Plan: Reuse Agent có sẵn ở bước Đề xuất (teams/new)

## Overview

Kế hoạch triển khai theo 6 giai đoạn: xác minh giả định → backend nguồn+endpoint → FE data layer → FE reducer (SoT) → FE UI dropdown → verify E2E + conformance gate. **Chưa code** — đây là kế hoạch. Trước khi bắt đầu: xác định BMAD roles (B/M/A/D) + Delegation Level (`bmad.md`); thay đổi có backend + FE, khả năng L3+ → cần human approval trước merge.

## Tasks

### Giai đoạn 0 — Chuẩn bị / xác minh giả định
- [x] 0.1 Đọc `routes_teams_specs.py` — có sẵn `PATCH /{sid}/agents/{aid}/spec` (body `{spec}`) thay nguyên spec + `trial_status={}`. → reuse endpoint này, KHÔNG mint write mới.
- [x] 0.2 Recording resolve theo `recording_id`+tenant (recording-first, `session_preflight`/`recording_fetch`) — reuse cùng tenant KHÔNG cần clone recording / draft binding.
- [x] 0.3 Cờ/scope qua `config.settings` (pydantic env `AGENTOPS_*`) — tái dùng, không mint cơ chế mới.

### Giai đoạn 1 — Backend: nguồn + endpoint list reuse
- [x] 1.1 Scope resolver `resolve_scope()` + config fields `agent_reuse_enabled`/`agent_reuse_scope` (`config.py`). (R4)
- [x] 1.2 Generic builder `list_reusable_agents` (`services/runtime/ai/agent_reuse.py`) từ `workflows.definition_json.steps[].config.agent_spec` + recording, lọc scope+archetype, loại candidate hỏng. (R5, R6.1, EH-2)
- [x] 1.3 Route `GET /v1/teams/reuse/agents?archetype=` (2-segment, không đụng `/{session_id}`), auth `current_principal` + tenant isolation theo scope. (R1.1, R5.3, R6.5)
- [x] 1.4 KHÔNG cần write mới — reuse `PATCH .../spec` (kết luận 0.1). (R2.1)
- [x] 1.5 Không cần migration/index mới (nguồn đã có). (R6.3)
- [x] 1.6 Unit test `services/tests/test_agent_reuse.py` (15 pass trên PG thật): scope/archetype filter, recording extraction, loại hỏng, query filter.

### Giai đoạn 2 — FE data layer
- [x] 2.1 Typed `listReusableAgents(archetype, q?)` + type `ReusableAgent` (`lib/api.ts`). (R6.4)
- [x] 2.2 Hook `useReusableAgents(archetype, enabled)` (TanStack Query, gated on open). (R1.1)

### Giai đoạn 3 — FE apply path (SoT via existing RELOAD, REFINED)
> Quyết định tinh chỉnh lúc implement: KHÔNG thêm reducer action mới. Reuse dùng lại
> `api.updateAgentSpec(sid, agentId, candidate.agent_spec)` → `reloadTeam()` (dispatch
> `RELOAD`) — cùng đường persist→reload của inline op-edit. Server ép `agent_id` = id đích
> (giữ node id, Property 1) + set `trial_status={}` (reset downstream, Property 3); RELOAD
> là writer duy nhất (Property 4). Tránh nhân bản logic merge/trial-reset của server (INV-1).
- [x] 3.1 `handleReuseAgent(agentId, candidate)` + `reuseApplyingId` UI flag trong `TeamCreation.tsx`. (R2.4, R2.5)
- [x] 3.2 Apply = `updateAgentSpec` → `reloadTeam`; lỗi → `toast.error(formatApiError)`. (R2.1–2.3, R2.6, EH-5)
- [x] 3.3 Property 1/3 phủ bởi test backend `_teams_spec` hiện có (ép agent_id + trial_status={}); logic parse/recording phủ bởi `test_agent_reuse.py`.

### Giai đoạn 4 — FE UI dropdown
- [x] 4.1 Component `ReuseAgentPicker.tsx` (DropdownMenu radix → a11y keyboard/focus, semantic token, aria-label). (R1.3, R6.4)
- [x] 4.2 Gắn picker vào agent card ở propose (`TeamCreation.tsx`, sau `AgentOperationsList`), stopPropagation để không mở panel. (R1.1)
- [x] 4.3 Trạng thái loading/rỗng + ẩn khi `disabled`; fetch gated on open. (R1.2, R1.5, EH-4)
- [x] 4.4 onSelect → `handleReuseAgent` (updateAgentSpec → reloadTeam) + toast lỗi. (R2.4, R2.5, EH-5)
- [x] 4.5 i18n `en`==`vi` cân bằng 9 khóa `team_creation.reuse.*`.
- [x] 4.6 Agent reuse dùng chung card/`AgentOperationsList`/`OpChainEditorCore` — không nhánh riêng. (R3.1, R3.2)

### Giai đoạn 5 — Verify
- [x] 5.1 Backend unit 15/15 pass trên PG thật (port-forward postgres-postgresql, `PYTHONUTF8=1`).
- [x] 5.2 Route đăng ký xác nhận in-process: `/v1/teams/reuse/agents` có trong router.
- [x] 5.3 FE: `tsc` sạch cho file mới; `eslint --quiet` sạch; `TeamCreation.test.tsx` 64/64; `ReuseAgentPicker.test.tsx` 4/4.
- [ ] 5.4 **PENDING** E2E-on-kind (deploy-fast + curl ingress + UI flow) — bị chặn bởi WSL bash relay lỗi trên máy hiện tại; chạy ở môi trường dev chuẩn (deploy.md §11). Xem handoff.
- [ ] 5.5 **PENDING** đổi `AGENTOPS_AGENT_REUSE_SCOPE` verify lọc qua UI (cần deploy `--helm`).
- [x] 5.6 i18n balanced; palette net-zero (semantic token only); eslint sạch.

### Giai đoạn 6 — Conformance gate
- [x] 6.1 architecture-conformance §3: builder generic (`agent_reuse.py`), không tên use case, correctness qua sửa+trial.
- [x] 6.2 teams-wizard §3: dùng shared card + spec-edit path (RELOAD writer duy nhất), op-chain qua `OpChainEditorCore`, resume/HYDRATE giữ nguyên.
- [x] 6.3 infrastructure: Postgres-only, config env, không migration mới.
- [x] 6.4 Ledger: TD-0013 (SQLite path) + TD-0014 (Windows utf-8 migration read) đã ghi.

## Task Dependency Graph

```json
{
  "waves": [
    { "wave": 1, "tasks": ["0.1", "0.2", "0.3"], "depends_on": [] },
    { "wave": 2, "tasks": ["1.1", "3.1"], "depends_on": ["0.1", "0.2", "0.3"] },
    { "wave": 3, "tasks": ["1.2", "3.2"], "depends_on": ["1.1", "3.1"] },
    { "wave": 4, "tasks": ["1.3", "1.4", "1.5", "3.3"], "depends_on": ["1.2", "3.2"] },
    { "wave": 5, "tasks": ["1.6", "2.1"], "depends_on": ["1.3", "1.4"] },
    { "wave": 6, "tasks": ["2.2"], "depends_on": ["2.1"] },
    { "wave": 7, "tasks": ["4.1"], "depends_on": ["1.3", "2.2", "3.2"] },
    { "wave": 8, "tasks": ["4.2", "4.3", "4.4", "4.5", "4.6"], "depends_on": ["4.1"] },
    { "wave": 9, "tasks": ["5.1", "5.2", "5.3", "5.4", "5.5", "5.6"], "depends_on": ["1.6", "4.6"] },
    { "wave": 10, "tasks": ["6.1", "6.2", "6.3", "6.4"], "depends_on": ["5.6"] }
  ]
}
```

## Notes

Ngoài scope (đừng làm trong feature này):
- "Thêm agent có sẵn" (roster tăng) + wiring DAG node mới → spec riêng sau.
- Xử lý recording không hợp → bước Thử nghiệm lo.
- Kiểu tham chiếu (reference) + versioning → không làm.
