---
inclusion: always
---

# Teams/new Wizard Architecture — One Workflow, One Shared Edit Surface (frt-aix-bo)

> **↑ Application của north-star `harness-first.md`** (Harness / AI Agent OS) — 1 shared edit surface = ứng dụng của component **Orchestration + Context** ở tầng wizard. Map việc vào component harness TRƯỚC khi áp rule dưới.

> **Hard rule** — trọng số ngang `architecture-conformance.md` và `security-precommit.md`. Loaded mỗi session.
> Chạy **Conformance gate (§3)** TRƯỚC khi đụng wizard teams/new (recruit → propose → orchestrate → trial → activate) HOẶC bất kỳ op-chain edit surface nào, VÀ trước khi tuyên bố done.
> Vi phạm = **BLOCK**: fix ở **shared tier**, không ship per-step one-off.
>
> **Sự cố gốc:** 2026-06-21 — wizard mọc **BA** op-chain edit surface khác nhau (`OpChainEditor` ở Phân tích = friendly; `AgentOperationsList` ở Đề xuất = chỉ-mô-tả; `AgentSpecForm`/`AgentOpChainView` ở Đặc tả = quá kỹ thuật). User sửa được op-chain ở step 1 nhưng không sửa có-nghĩa ở step 2–3. Root cause: UI per-step mọc ad-hoc thay vì MỘT shared component — vi phạm DRY + design-pattern + invariant "user sửa qua form" của `architecture-conformance.md §1`.

## 1. Invariant (ghi nhớ — hai cái)

### INV-1 — 5 step là MỘT workflow; output step N = input step N+1
- Wizard là MỘT workflow, KHÔNG phải 5 màn độc lập. `recruit` (Phân tích) → `propose` (Đề xuất) → `orchestrate` → `trial` → `activate`. Mỗi step CONSUME output step trước và PRODUCE input step sau.
- **KHÔNG fork theo entry-mode** (`teams-unified-flow` R-01/R-02, 2026-06-22): chrome step-tab nay là MỘT `<nav>` bấm-được chung cho mọi trạng thái — ternary `isConversational ? <ol read-only> : <nav>` đã gỡ, field `DraftState.entryMode` drop hẳn (pre-golive, no back-compat). Chat là trợ lý thường trực ở mọi bước (R-11), không phải một "mode". *(Lưu ý: op-provenance `entry_mode` 'intake'/'analysis' trong `work_chain`/`OpProvenance` là thứ KHÁC — GIỮ.)*
- **`DraftState` (`services/ui/src/pages-next/teamCreation/draftReducer.ts`) là SINGLE SOURCE OF TRUTH** cho mọi thứ durable: `analysis → agents + graph → graph edits → trialResults → activationResult`. Là WRITER DUY NHẤT (một pure reducer, mọi merge rule sống ở đó). Persist server-side; re-hydrate khi resume qua `HYDRATE`.
- Chain phải **liền mạch + kế thừa từng step**. Sửa step sớm → invalidate downstream (`proposeStale`; trial high-water reset khi `PROPOSE`). Tôn trọng nó.

### INV-2 — MỘT shared op-chain edit surface, dùng ở mọi step
- Op-chain ("Các bước xử lý") sửa qua **MỘT shared, data-agnostic presentational component** (`OpChainEditorCore`) + thin per-step **Container** adapter. Shape mapping (op ↔ picker verb, round-trip-safe) sống ở **MỘT shared adapter** `services/ui/src/components/builder/agentOpAdapter.ts`.
- Op-chain có hai data shape theo step — cùng MỘT core sửa:
  - TRƯỚC khi team build (Phân tích/intake): một `intake.transforms[]` team-wide.
  - SAU khi team build (Đề xuất →): per-agent `agent_spec.operations[]` (chỉ ops của ĐÚNG agent đó — không splice cả team chain).
- Form sửa là **surface sửa lỗi của user** (`architecture-conformance.md §1`): giữ friendly. Field kỹ thuật (inputs/outputs/schema/acceptance/raw) thuộc **advanced** disclosure (`agent-spec-advanced`), không bao giờ là surface chính.

## 2. Anti-pattern CẤM (BLOCK)

- ❌ **Editor op-chain per-step/per-screen** (component thứ 2, 3 sửa op với capability level khác core). Ba surface là sự cố gốc.
- ❌ **"Editor" chỉ-mô-tả/read-only** nơi user thực sự cần đổi param (key/column/tolerance). Nếu một step cho "sửa", phải dùng core.
- ❌ **State field song song** nhân bản thứ `DraftState` đã sở hữu (lớp drift F-30/F-31). Thêm vào reducer hoặc derive — không bao giờ sidecar `useState`.
- ❌ **Tách một step** khỏi workflow (sửa trong step mà không flow kết quả về qua reducer/server persist để step sau kế thừa).
- ❌ **Form sửa kỹ-thuật-trước** (raw inputs/outputs/schema/acceptance làm surface chính) cho step end-user. Friendly trước; kỹ thuật sau "nâng cao".
- ❌ Mọc **function/component one-off "vì có việc"** khi shared module đã/đáng tồn tại. Extract/reuse shared tier (DRY).
- ❌ **Endpoint op-chain mới** khi `/intake/*`, `updateAgentSpec`, `/trial` đã đủ — reuse endpoint workflow hiện có.
- ❌ **Reverse-map op → picker bằng field-whitelist.** Editability PHẢI gate bằng deepEqual round-trip toàn-`params` (xem §4) — whitelist từng gây silent data corruption (no-op save drop/reorder sibling key, sự cố `!248`).

## 3. Conformance gate (YES tất cả; bất kỳ NO → STOP, fix ở shared/workflow tier)

1. UI sửa op-chain của tôi có đi qua **shared `OpChainEditorCore` + một Container** (reuse `agentOpAdapter`), KHÔNG phải editor per-step mới?
2. **`DraftState` có là store durable DUY NHẤT** tôi đọc/ghi cho data workflow — không `useState` song song, và thay đổi có flow về để step sau kế thừa?
3. Nếu đụng một step, tôi đã verify **chain từng-step vẫn giữ** (output→input; stale/reset honored; resume/HYDRATE còn chạy)?
4. Surface sửa của end-user có **friendly-first**, field kỹ thuật trong advanced — nhất quán giữa Phân tích / Đề xuất / Đặc tả?
5. Tôi đã **reuse** endpoint + shared adapter hiện có thay vì mint mới one-off?
6. Tôi đã **so cấu trúc** UI với canonical references (§4) trước "done"?

## 4. Canonical references (phải KHỚP code — verify trước khi sửa)

- **Workflow SoT:** `services/ui/src/pages-next/teamCreation/draftReducer.ts` (`PHASES`, `DraftState`, actions, `mergeAgents`, `TEAM_BUILT`, `proposeStale`).
- **Shared edit core:** `services/ui/src/pages-next/teamCreation/OpChainEditorCore.tsx` (presentational, data-agnostic) — dùng qua Container:
  - *Container Phân tích/intake:* `pages-next/teamCreation/IntakeOpChainContainer.tsx`.
  - *Container Đặc tả/per-agent:* `components/builder/AgentOpChainContainer.tsx` (thay `AgentOpChainView.tsx` đã xóa).
- **Shared shape-adapter:** `components/builder/agentOpAdapter.ts` (`raiseOp` / `lowerVerbBack` / `canEditAsPicker`). `canEditAsPicker` = **deepEqual round-trip toàn-`params`, order-sensitive** — final authority cho editability; **KHÔNG** field-whitelist. Bất kỳ khác biệt (kể cả BE-default injection như `join_how=inner`) ⇒ read-only, không silent edit.
- **Pickers:** `pages-next/teamCreation/OpChainPickers*.tsx`.
- **Container/host wiring:** `pages-next/TeamCreation.tsx` (render phases; auto-propose one-shot `pendingAutoProposeRef`; `recruitAdvanceRef`), `components/builder/AgentSpecForm.tsx` + `AgentProfilePanel.tsx` (Đặc tả).

## 5. Khi nghi ngờ — hỏi, đừng đoán

Nếu chỗ đặt shared chưa rõ, **HỎI human** (rẻ hơn một lần redo sai kiến trúc). Nêu pattern tôi tin áp dụng (Presentational core + Container, DraftState SoT) và confirm trước khi build. *Feature* goal được approve **KHÔNG override** các *architecture* invariant — màn nhìn nhất quán dựng trên editor per-step fork là defect, không phải done.
