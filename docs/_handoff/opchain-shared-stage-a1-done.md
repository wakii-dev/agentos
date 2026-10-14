# Op-Chain Shared Editor — Stage A1 DONE

> Agent-side adoption of the A0 core. New `AgentOpChainContainer` wires THIS agent's
> `agent_spec.operations[]` to the SHARED `OpChainEditorCore` (UNCHANGED) via the SHARED
> `agentOpAdapter` (UNFORKED), adding full add / remove / reorder. `AgentOpChainView` is now
> a thin wrapper over it — ONE shared op-chain surface (teams-wizard-architecture.md INV-2).
> Controlled: the parent persists via the EXISTING `PATCH /spec` — no new endpoint, no
> `/intake/*`. SDD: `docs/design/opchain-shared-editor.html` (§ Stage A1). NOT committed.

## Files created / modified

| File | Status |
|------|--------|
| `services/ui/src/components/builder/AgentOpChainContainer.tsx` | **NEW** (175 LOC) — controlled per-agent adapter: verdict snapshot, `handlePatch/handleAdd/handleRemove/handleMove`, 1:1 CoreOp mapping, `headerHint` no-formula note; wires `OpChainEditorCore`. |
| `services/ui/src/components/builder/AgentOpChainView.tsx` | **REWRITTEN** (27 LOC) — thin wrapper → `<AgentOpChainContainer/>`; prop `onChangeOp(i,next)` → `onOperationsChange(nextOps)`. |
| `services/ui/src/components/builder/agentOpAdapter.ts` | **+`freshSpecOp(verb)`** exported (minimal lowered seed). raise/lower/canEdit/`Verb`/`agentSpecColumns` UNCHANGED. |
| `services/ui/src/components/builder/AgentSpecForm.tsx` | Callsite → `onOperationsChange`; dropped the now-redundant `<h4>Các bước xử lý</h4>` (core renders the op-chain heading). |
| `services/ui/src/__tests__/AgentOpChainContainer.test.tsx` | **NEW** (8 tests). |
| `services/ui/src/__tests__/AgentOpChainView.test.tsx` | **MIGRATED** to the core contract (`op-row-${i}`/`op-summary-${i}`). |
| `services/ui/src/__tests__/AgentSpecForm.test.tsx` | **MIGRATED** — 10 assertion blocks (`agent-op-editable/readonly-${i}` → core contract); `agent-op-no-formula` preserved. |
| `services/ui/src/components/builder/agentOpAdapter.test.ts` | **+2 freshSpecOp tests**. |
| `OpChainEditorCore` · `IntakeOpChainContainer` · `OpChainEditor` · pickers · `opChainHelpers` · `agentOpAdapter` raise·lower·canEdit · `IntakePanel` | **UNCHANGED** (core public API untouched; intake contract 100% green). |

## `AgentOpChainContainerProps` — FINAL shape

```ts
export interface AgentOpChainContainerProps {
  spec: AgentSpec;
  disabled?: boolean;
  onOperationsChange: (nextOps: SpecOperation[]) => void; // parent persists (PATCH /spec)
  readOnly?: boolean;
}
```

`AgentOpChainView` final props (the named mount AgentSpecForm uses):
```ts
{ spec: AgentSpec; disabled?: boolean; onOperationsChange: (nextOps: SpecOperation[]) => void }
```

## `freshSpecOp` helper (in the SHARED `agentOpAdapter.ts`)

```ts
export function freshSpecOp(verb: string): SpecOperation;
// verb → lowered kind: filter→transform · join→merge · group→aggregate ·
//   derive→derive_column · normalize→transform · reconcile→reconcile · pivot→pivot
// id: `op_${verb}_${seq}_${rand}` (fresh + unique each call; matches /^op_/)
// EDITABLE-on-add (empty seed round-trips canEditAsPicker): join · reconcile · pivot
// READ-ONLY-on-add (refined in the advanced editor): filter · group · derive · normalize
```

The fresh-op lowered-shape knowledge lives in the SHARED adapter (DRY — the container never
hand-builds a lowered op). We never seed a placeholder column to fake editability — the
`canEditAsPicker` round-trip gate stays the final authority.

## Verdict-snapshot behavior — PRESERVED (mirrors the old AgentOpChainView)

- `useRef<Map<string, OpVerdict>>` keyed by `op.id` (fallback `idx_${i}_${op.kind}`), decided
  at FIRST sight (the BE-produced shape), NEVER re-derived from a transiently-empty field
  mid-edit → clearing a column does NOT flip the card to read-only / unmount the picker.
- Cache RESETS when `spec.agent_id` changes (the panel is re-pointed, not remounted).
- The picker VALUE uses LIVE raised params (`raiseOp(currentOp)`); verb+editable come from the
  snapshot. `VERB_EXPECTED_KIND` drift guard kept (a stale-cache verb/kind mismatch → read-only).
- Editable iff `raiseOp(op)` yields a SINGLE editable row whose verb ∈ {normalize, derive,
  group, join, reconcile, pivot}. `disabled`/`readOnly` → all summaries (snapshot retained).

## Test counts

- **Gate-2 contract set (the 6 named files): 132 passed / 0 failed.**
  - `AgentOpChainContainer.test.tsx` — **NEW, 8** (per-kind editable/readonly · add each kind ·
    remove/reorder · round-trip identity (edit→edit-back) · self-save `updateAgentSpec`+RELOAD ·
    readOnly · no-formula headerHint).
  - `AgentOpChainView.test.tsx` — **migrated, 4** (every behavioral assertion kept; reconcile
    round-trip preserves `key_normalize`).
  - `AgentSpecForm.test.tsx` — **migrated, 26** (10 assertion blocks moved to `op-row`/`op-summary`;
    `agent-op-no-formula` preserved via headerHint; the clear-mid-edit snapshot test still proves
    the picker stays mounted).
  - `agentOpAdapter.test.ts` — **+2** (freshSpecOp: fresh id/correct kind; seeded join/reconcile/
    pivot round-trip through `canEditAsPicker`). All prior !248-class read-only cases unchanged-green.
  - `agentOpAdapter.reconcile.test.ts` — **UNCHANGED-green** (pure adapter, not weakened).
  - `OpChainEditor.test.tsx` — **UNCHANGED-green** (intake contract 100%).
- **Full suite: 702 passed / 0 failed (75 files).** (A0 baseline: 127 contract + 68 integration.)
- `npx tsc --noEmit` → exit 0.

## Context7 versions verified (W1)

- **react 19.x** — `ref`-as-prop (no `forwardRef`), controlled `value`/`onChange`, and
  `useRef`-as-render-cache are the current idiom (`/reactjs/react.dev`: React 19 blog +
  `useRef.md`). No deprecated APIs in the container.
- **@tanstack/react-query** — NOT used in A1 (the container is controlled; the parent persists).
  A0's pins (react 19.2.6 / react-query 5.75.0) stand.

## teams-wizard-architecture.md §3 gate — ALL YES

1. Shared core + Container, not a per-step editor — **YES** (reuses `OpChainEditorCore`
   UNCHANGED + `agentOpAdapter` unforked; `AgentOpChainView` is now a thin wrapper).
2. Single durable store, no parallel state — **YES** (controlled; `spec.operations[]` is SoT;
   the only ref is the verdict SNAPSHOT cache — UI stability, not a parallel ops copy).
3. Step chain holds / resume / HYDRATE — **YES** (edits flow up → parent `PATCH /spec`; save
   path unchanged; full suite incl. TeamCreation green).
4. Friendly-first, consistent surface — **YES** (same friendly pickers + read-only summary;
   raw edit stays behind `agent-spec-advanced`).
5. Reuse endpoints + shared adapter — **YES** (no new endpoint, no `/intake/*`; persist via
   existing `updateAgentSpec`; `freshSpecOp` added to the SHARED adapter).
6. Structurally compared to canonical refs — **YES** (matched `CoreOp`/props + DOM testids,
   adapter raise/lower/`Verb`, old view verdict-snapshot/drift-guard; traced a reconcile edit
   E2E through the container to the re-lowered op).

## A2 wiring note (next stage)

- **AgentSpecForm friendly-first:** the Operations section now leads with the shared core
  (heading + pickers + add/remove/reorder) and keeps the raw editor behind `agent-spec-advanced`.
  A2 can make the friendly surface the unmistakable primary (framing/spacing) and keep advanced
  collapsed by default — no structural change needed, the surface is already shared.
- **`AgentOperationsList` (the Đề xuất card) opens the container:** today it renders read-only
  `operationLine()` + inline description edit + an "open editor" button. A2 mounts
  `AgentOpChainContainer` there with the SELF-SAVE wrapper proven by the new container test:
  ```tsx
  <AgentOpChainContainer
    spec={spec}
    onOperationsChange={(ops) =>
      api.updateAgentSpec(sessionId, agentId, { ...spec, operations: ops }).then(() => reload())
    }
  />
  ```
  No new endpoint — `updateAgentSpec` (PATCH /spec) is the same persistence path AgentSpecForm
  uses. The container is controlled + reusable, so Đề xuất and Đặc tả share ONE editor.

## STOP — not committed (orchestrator commits after a security scan).
