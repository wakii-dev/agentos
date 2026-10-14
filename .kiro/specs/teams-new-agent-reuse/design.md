# Design Document

## Overview

Thêm một **edit affordance dạng dropdown** trên mỗi agent card ở bước **Đề xuất**. Dropdown gọi một endpoint READ mới trả về danh sách "agent reuse-able" (dựng từ các workflow đã activate, lọc theo scope env). Khi user chọn, FE dispatch một reducer action mới để **clone** agent nguồn vào slot hiện tại của `DraftState`, rồi persist server-side. Không thêm bước thứ 6, không fork state, không editor op-chain mới.

```
Bước Đề xuất (propose)
  ┌──────────────────────────────────────────────┐
  │ Agent card (archetype = fetch)                │
  │   [tên][mission][ops...]                       │
  │   ▼ Dropdown "Dùng agent có sẵn" ── GET /teams/reusable-agents?archetype=fetch
  │        • An Phết — WF "Đối soát CQT" — tải file report.frt.vn — đã dạy · 4 thao tác
  │        • An Tải  — WF "BI Report"    — tải BI export         — đã dạy · 3 thao tác
  │   (chọn) ── dispatch REPLACE_AGENT_WITH_REUSED ──► DraftState.agents[slot] = clone
  │                                          └─► POST persist (spec-edit + draft binding)
  └──────────────────────────────────────────────┘
```

Truy vết dữ liệu (đã xác minh trong code):
- Op-chain của agent build KHÔNG ở bảng `agents` registry (chỉ có agent_id/display_name/archetype/owner_role). Nó ở `workflows.definition_json.steps[].config.agent_spec` sau activate.
- Recording durable ở `agent_recordings`; binding workflow↔agent↔recording ở `workflow_session_bindings` (resolve qua `workflows.activated_by_session`).
- Tenant/owner: `workflows.tenant_id`, `workflows.created_by`.

## Architecture

Tuân thủ pipeline tổng quát: auto-build vẫn là điểm khởi đầu; reuse là **edit trên team đề xuất** (đúng model "review + sửa từng agent"). Ba lớp:

1. **Backend đọc nguồn (generic builder):** duyệt workflow đã activate → trích agent build (spec + recording) → lọc theo scope env + archetype → trả candidate list.
2. **Backend áp dụng (reuse endpoint hiện có nếu đủ):** ghi `agent_spec` mới cho slot + copy recording binding sang draft scope.
3. **Frontend:** dropdown presentational → reducer action (SoT) → persist → hydrate như agent thường.

Không đường xử lý per-case; use case chỉ là test.

## Components and Interfaces

### Backend

**BE-1. Scope resolver** (vd `services/api/config.py` hoặc helper cạnh route)
- Đọc `AGENTOPS_AGENT_REUSE_SCOPE` một lần → `Platform|tenant|user`, default `tenant`, validate; `AGENTOPS_AGENT_REUSE_ENABLED` default `true`.

**BE-2. Reuse candidate builder** (module generic, KHÔNG tên use case)
- Input: `archetype`, principal (tenant/user), scope.
- Duyệt `workflows` status `active`, lọc theo scope (`tenant_id`/`created_by`), đọc `definition_json.steps[].config.agent_spec`, lấy step có archetype khớp.
- Resolve recording: qua `activated_by_session` → `workflow_session_bindings` (published) và/hoặc `agent_recordings` (status active/tested).

**BE-3. Route `GET /teams/reusable-agents`**
- Đăng ký **không** prefix `/api/` (ingress strip — `deploy.md §4`); FE gọi `/api/teams/reusable-agents`.
- Query: `archetype` (bắt buộc), `q` (optional search).
- Auth: `require_permission(...)` nhóm đọc phù hợp; tenant isolation theo scope.

**BE-4. Áp dụng thay thế**
- Ưu tiên tái dùng spec-edit hiện có (`routes_teams_specs.py` — xác nhận method PUT/PATCH + payload ở giai đoạn implement).
- Copy recording binding → `workflow_session_bindings` scope `draft` (tái dùng đúng hàm mà "dạy agent" dùng).
- Chỉ mint `POST /{session_id}/agents/{agent_id}/reuse` mỏng NẾU spec-edit hiện có không đủ để làm nguyên tử "replace + copy binding".

### Frontend

**FE-1. `ReuseAgentPicker.tsx`** (presentational dropdown)
- Props: `archetype`, `candidates`, `onSelect(candidate)`, `loading`, `disabled`. Semantic token, `aria-label`, focus trap nếu popover.

**FE-2. Data layer**
- `services/ui/src/lib/api.js`: thêm typed `listReusableAgents(archetype, q?)` (KHÔNG raw fetch).
- Hook `useReusableAgents(archetype)` (TanStack Query), enabled khi feature bật + phase propose.

**FE-3. Gắn vào card**
- Header agent card ở propose (`components/builder/AgentSpecForm.tsx` / `AgentProfilePanel.tsx`), tách khỏi surface op-chain.

**FE-4. Apply path — reuse the existing persist→reload flow (REFINED, no new reducer action)**
- Discovery during implementation: the FE already has `api.updateAgentSpec(sessionId, agentId, spec)` → `PATCH /v1/teams/{sid}/agents/{aid}/spec`, and `reloadTeam()` (dispatch `RELOAD`). This is the SAME path the inline op-edit uses (`AgentOperationsList onSaved={reloadTeam}`).
- So reuse APPLIES as: `updateAgentSpec(sessionId, agentId, candidate.agent_spec)` → `reloadTeam()`. No bespoke `REPLACE_AGENT_WITH_REUSED` reducer action.
- Why this is more correct than a new action:
  - `prepare_spec_edit` (server) FORCES `new_spec.agent_id = <target canonical id>` → the target agent_id / graph node id is preserved automatically (Property 1) without client id-juggling.
  - The server sets `trial_status={}` on every spec edit → the persisted trial verdict is invalidated; on the next `HYDRATE` the publish gate hydrates closed (Property 3). A bespoke reducer reset would DUPLICATE this server-side rule (drift risk, INV-1).
  - `RELOAD` is already the reducer writer that merges agents (preserving recording_id, F-31) — one writer, no parallel `useState` (Property 4).
- Host wiring (`TeamCreation.tsx`): a `handleReuseAgent(agentId, candidate)` callback + a per-agent `reuseApplyingId` UI flag (transient, not durable state); errors revert nothing (no optimistic local mutation) and surface via `toast.error(formatApiError(...))` (EH-5).

## Data Models

### `ReusableAgentCandidate` (response item của BE-3)
```jsonc
{
  "reuse_id": "<workflow_id>::<node_id>",     // định danh ổn định
  "display_name": "An Phết",
  "archetype": "fetch",
  "mission": "Tải file đối soát từ report.frt.vn",
  "source_workflow": { "id": "wf_...", "name": "Đối soát CQT" },
  "op_count": 4,
  "has_recording": true,
  "recording_id": "rec_...",                   // null nếu không có
  "agent_spec": { /* operations[], inputs/outputs... */ }
}
```

### FE apply (REFINED — no bespoke payload type)
The FE feeds `candidate.agent_spec` straight into `api.updateAgentSpec(...)`; there is
no separate `ReusedAgentPayload` type. `ReusableAgent` (in `lib/api.ts`) is the only new
FE type — its `agent_spec` field IS the whole-spec replacement.

### DB
- **Không migration schema mới**: nguồn đã có (`workflows`, `agent_recordings`, `workflow_session_bindings`).
- Nếu cần tối ưu đọc reuse theo tenant → thêm index **idempotent** (`CREATE INDEX IF NOT EXISTS`). Postgres-only, `psycopg`.

## Correctness Properties

### Property 1: id ổn định
Sau REPLACE, `agents[slot].id` không đổi ⇒ mọi edge trong `graph` trỏ tới slot vẫn hợp lệ.
**Validates: Requirements 2.2**

### Property 2: đã dạy suy ra từ recording
`recording_id` hợp lệ (không `rec_pending_*`) ⇒ `isTaught()`=true ⇒ `needsTeaching()`=false. Không stamp cờ "taught" rời.
**Validates: Requirements 2.3**

### Property 3: downstream honesty
Sau REPLACE, không tồn tại `trialResults`/`trialModeGreen` cũ ⇒ publish gate không thể mở bằng green của team trước.
**Validates: Requirements 2.6**

### Property 4: một writer
Mọi thay đổi durable đi qua `draftReducer`; không `useState` song song giữ agent reuse.
**Validates: Requirements 2.4, 6.2**

### Property 5: round-trip persist
REPLACE → persist → `HYDRATE` tái tạo đúng agent đã reuse (spec + recording) sau F5.
**Validates: Requirements 2.5**

### Property 6: scope isolation
Candidate list ⊆ tập cho phép bởi scope env ∩ RBAC của caller.
**Validates: Requirements 4.2, 4.3, 4.4, 5.3, 6.5**

## Error Handling

- **EH-1:** endpoint reuse lỗi/loading → dropdown hiển thị trạng thái loading/empty, KHÔNG chặn phần còn lại của card.
- **EH-2:** candidate thiếu `agent_spec.operations` (workflow cũ hỏng dữ liệu) → loại khỏi list, không đưa vào dropdown.
- **EH-3:** recording nguồn không hợp với nguồn dữ liệu mới → KHÔNG xử lý ở đây; để bước Thử nghiệm fail-loud + CTA hiện có (ngoài scope).
- **EH-4:** feature tắt (`AGENTOPS_AGENT_REUSE_ENABLED=false`) → endpoint trả rỗng/không đăng ký + FE ẩn dropdown.
- **EH-5:** persist thất bại → giữ optimistic hay revert? → revert reducer về trạng thái trước REPLACE + toast lỗi (typed api layer).

## Testing Strategy

- **Backend unit:** scope filter (Platform/tenant/user), archetype filter, shape response, RBAC deny, loại candidate hỏng (EH-2).
- **Reducer unit:** CP-1..CP-4 (giữ id/edges; recording→needsTeaching=false; reset downstream; không set proposeStale).
- **E2E qua kind** (`deploy.md §11`, KHÔNG uvicorn/pytest đơn lẻ): tạo đội → propose → chọn agent có sẵn → verify thay + "đã dạy" + ops đúng → Thử nghiệm chạy lại → resume F5 giữ nguyên → đổi scope env verify lọc.
- Gate FE: eslint diff-scoped pass, palette net-zero, i18n `en`==`vi`.

## Câu hỏi mở cho lúc implement
1. Method/route chính xác của spec-edit (`routes_teams_specs.py`) — quyết định reuse endpoint cũ hay cần `POST .../reuse` mỏng.
2. Hàm copy recording binding vào draft scope mà "dạy agent" đang dùng — tái dùng đúng nó.
3. Cờ bật feature nên đi kèm response nào của team để FE biết render dropdown (tránh gọi thừa).
