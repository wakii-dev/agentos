# Coherence P6c-FE — Done (FE debt for consistency)

> Branch: `harden/uc10-succeed` · Scope: `services/ui` only (parallel with BE; no conflict) · **No commit/push.**

## Scope (W3 completeness)

| Deliverable | Status |
|---|---|
| 1. Fix `OperationKind` TS union drift vs schema | ✅ |
| 2. Split `AgentProfilePanel.tsx` (573 → <500), each new file <500, behavior-preserving | ✅ |
| Consolidate duplicate `GROUP_LABELS` → existing SoT (no 2nd mapping) | ✅ |
| Keep all testids + `AgentSpecForm` mount + tabs working | ✅ |
| W2 SDD: append "Stage P6c-FE" to `docs/design/teams-wizard-coherence.html` | ✅ |

## 1. Union change

`services/ui/src/types/agent-spec.ts` — `OperationKind` was missing 3 members. Added so it matches `services/runtime/specs/schemas/operation_kinds.schema.json` `operation.kind` enum **exactly**:

```
BEFORE: merge | transform | reconcile | detect | report | fetch | aggregate           (7)
AFTER:  merge | transform | reconcile | detect | report | fetch | aggregate
        | derive_column | pivot | llm_generate                                         (10)
```

- Schema enum: `["merge","transform","reconcile","detect","report","fetch","aggregate","derive_column","pivot","llm_generate"]`
- **Nothing relied on the narrow union incorrectly**: the only reference is `agent-spec.ts` itself (`kind: OperationKind | string`). No exhaustive `switch` / `Record<OperationKind,…>` elsewhere (grep "OperationKind" = 2 hits, both in `agent-spec.ts`). Widening a `| string` union is non-breaking; `tsc --noEmit` = 0 confirms.

## 2. Components extracted (behavior-preserving mechanical split)

`AgentProfilePanel.tsx` 573 LOC → **container** 312 LOC + 3 new sibling files:

| File | Role | LOC |
|---|---|---|
| `components/builder/AgentProfilePanel.tsx` | Container: state + chat handlers + spec-fetch effect + `handleRegenerate`; mounts the 3 sub-components | **312** |
| `components/builder/AgentProfileChat.tsx` (new) | Presentational chat ("Chỉnh sửa bằng chỉ thị") — `ChatKind`/`ChatMsg`/`CHAT_KIND_ICON`/`SpecDiffView` + render + auto-scroll | **148** |
| `components/builder/AgentSourceSection.tsx` (new) | Self-contained "Nguồn dữ liệu" section (SOURCE_LABEL/ICON, teach button, per-source notes) | **123** |
| `components/builder/AgentSpecTab.tsx` (new) | "Đặc tả" tab body (no-session / R-1 degrade / `AgentSpecForm`) | **92** |

**Key behavior-preservation decision — chat stays in the container:** Radix `TabsContent` unmounts the inactive tab by default. The original kept chat state in the parent (outside `TabsContent`), so the transcript survives a Hồ sơ ↔ Đặc tả switch. Moving chat **state** into a child rendered inside the profile tab would clear the transcript on tab switch = behavior change. So `AgentProfileChat` is **presentational** (receives `messages/input/sending` + callbacks); `chatInput/chatMessages/sending` + `handleSend/handleApprove/handleDiscard` + the reset effect remain in the container. Container chat logic is byte-identical to the original; only JSX relocated.

**Consolidations (DRY, no 2nd mapping):**
- `GROUP_LABELS` (panel-local) was a duplicate of `ARCHETYPE_GROUP_KEY` in `components/neon-flow/statusVisual.ts` (identical, only key-order differs). Replaced the badge label with the SoT helper `archetypeGroupLabel(agent.archetype, intl)` — the same fn the Đề xuất badge + orchestration diagram use. The duplicate map is deleted.
  - Did **not** pass `displayName` (would require `useAgentTypes`→`useQuery`, but `AgentProfilePanel.test` renders with no `QueryClientProvider` → would break). For every curated archetype the label is identical to before. Only delta: archetypes outside the curated set fall back via the SoT (raw id) instead of the old misleading "Processing" — intentional consistency.
- Local `AgentData` interface (also a duplicate, identical shape) → now imported from `pages-next/teamCreation/draftReducer` (the documented SoT). It was not exported, so no external consumer affected.

## Exit-gate outputs

**Gate 1 — `cd services/ui && npx tsc --noEmit`**
```
TSC_EXIT=0
```

**Gate 2 — `cd services/ui && npx vitest run` (×2, rule out flake)**
```
Run 1:  Test Files  74 passed (74)   Tests  741 passed (741)   VITEST_EXIT=0
Run 2:  Test Files  74 passed (74)   Tests  741 passed (741)   VITEST_EXIT=0
```
0 failed both runs. Includes `AgentProfilePanel.test.tsx` (3) + `TeamCreation.test.tsx` (61).

**Gate 3 — `wc -l` + token-palette grep on changed files**
```
312  AgentProfilePanel.tsx
148  AgentProfileChat.tsx
123  AgentSourceSection.tsx
 92  AgentSpecTab.tsx
```
Each < 500 (was 573). Token-palette grep (raw `(bg|text|border|ring|…)-(red|green|blue|…)-\d{2,3}`) on the changed `.tsx` files → **0 matches**.

**Gate 4 — OperationKind union == schema enum**
- TS union: `merge, transform, reconcile, detect, report, fetch, aggregate, derive_column, pivot, llm_generate`
- Schema enum: `merge, transform, reconcile, detect, report, fetch, aggregate, derive_column, pivot, llm_generate`
- **Match exactly** (10 members, same order).

## Flake observation

No failing/intermittent test observed across the 2 full runs (741/741 both times). The P6a-flagged 1/3 intermittent FE flake did **not** reproduce here.

One **non-failing** noise observed (pre-existing, unrelated to changed files): `src/__tests__/a11y-admin.test.tsx > A11y: Admin Departments` emits a React `act(...)` warning ("An update to DepartmentsV2 inside a test was not wrapped in act(...)"). The test still passes both runs — it is a `console.error` warning, not a failure, and is unrelated to this stage's files (`DepartmentsV2`, admin a11y). Flagging for a future a11y-admin owner to wrap the state update in `act()`.

## Files touched (services/ui + docs only — no services/api / services/runtime)
- `services/ui/src/types/agent-spec.ts` (M)
- `services/ui/src/components/builder/AgentProfilePanel.tsx` (M)
- `services/ui/src/components/builder/AgentProfileChat.tsx` (new)
- `services/ui/src/components/builder/AgentSourceSection.tsx` (new)
- `services/ui/src/components/builder/AgentSpecTab.tsx` (new)
- `docs/design/teams-wizard-coherence.html` (M — SDD Stage P6c-FE)
- `docs/_handoff/coherence-p6c-fe-done.md` (new — this file)

STOP — no commit, no push.
