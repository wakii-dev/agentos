# Op-Chain Shared Editor — Stage A0 DONE

> Pure refactor. Extracted the ONE shared op-chain edit surface (`OpChainEditorCore`)
> + the intake `IntakeOpChainContainer` out of `OpChainEditor.tsx`. Intake behaviour
> byte-identical; `OpChainEditor` import path + public props unchanged.
> SDD: `docs/design/opchain-shared-editor.html`.

## Files created / modified

| File | Status |
|------|--------|
| `services/ui/src/pages-next/teamCreation/OpChainEditorCore.tsx` | **NEW** (286 LOC) — data-agnostic presentational core |
| `services/ui/src/pages-next/teamCreation/IntakeOpChainContainer.tsx` | **NEW** (375 LOC) — intake state + API wiring + slot injectors; defines `editorKind`, `reindexMappedAfterRemoval` |
| `services/ui/src/pages-next/teamCreation/OpChainEditor.tsx` | **THINNED** (20 LOC) — wrapper: `OpChainEditor(props) => <IntakeOpChainContainer {...props}/>`; re-exports `reindexMappedAfterRemoval` + `OpChainEditorProps` |
| `docs/design/opchain-shared-editor.html` | **NEW** — shared SDD for all 4 stages |
| `services/ui/src/pages-next/teamCreation/IntakePanel.tsx` | **UNCHANGED** — still `import { OpChainEditor } from './OpChainEditor'` |
| tests / pickers / OpRowParts / opChainHelpers / agentOpAdapter | **UNCHANGED** |

## FINAL shipped core API (A1 wires the agent container against THIS)

```ts
// from '@/pages-next/teamCreation/OpChainEditorCore'
export type AddOpKind = OpKindOption; // re-uses opChainHelpers.OpKindOption

export interface CoreOp {
  key: string;                       // stable React key (intake: `${op.op}-${i}`)
  verb: string | null;               // picker kind/verb; null => read-only summary card
  params: Record<string, unknown>;   // picker-facing (verb-shaped) params
  description?: string;
  badge: string;                     // op.op (intake) / op.kind (agent)
  editable: boolean;                 // intake: always true; agent: canEditAsPicker(op)
  summary?: string;                  // read-only text for a non-editable op (agent)
  columns?: string[];                // per-op picker suggestions; falls back to props.columns
}

export interface OpChainEditorCoreProps {
  ops: CoreOp[];
  columns: string[];                                  // default picker suggestions
  onPatch: (index: number, params: Record<string, unknown>) => void;
  onAdd: (kind: AddOpKind) => void;
  onRemove: (index: number) => void;
  onMove: (from: number, to: number) => void;
  readOnly?: boolean;                                 // hides move/remove + AddOpControl
  confirming?: boolean;
  error?: string | null;
  reorderError?: string | null;
  refIssues?: { consumer: number; refKey: string }[];
  addKinds?: AddOpKind[];                             // default = ADD_OP_KINDS
  onUploadHint?: (index: number) => void;             // picker → host upload affordance
  headerHint?: React.ReactNode;                       // after heading
  renderOpLead?: (index: number, op: CoreOp) => React.ReactNode;   // before picker
  renderOpExtras?: (index: number, op: CoreOp) => React.ReactNode; // after picker
  footer?: React.ReactNode;                           // after AddOpControl
}

export function OpChainEditorCore(props: OpChainEditorCoreProps): JSX.Element;
```

### Verb → picker map owned by the core (the EXACT switch)
`join`→JoinPicker · `group`→GroupPicker · `reconcile`→ReconcilePicker · `filter`→FilterPicker
(these 4 receive `onUploadHint`) · `derive`→DerivePicker · `pivot`→PivotPicker ·
`normalize`→NormalizePicker (no onUploadHint) · `other`→RawParams (no columns/onUploadHint).
`!editable || verb===null` → read-only `<p data-testid="op-summary-${i}">{summary}</p>`.

### Per-op card DOM (byte-identical testids/classNames/order)
`<li data-testid="op-row-${i}" data-kind={verb??'readonly'}>` → header (`${i+1}.` · `<Badge>{badge}</Badge>`
· description · `op-move-up-${i}`/`op-move-down-${i}`/`op-remove-${i}`) → `renderOpLead(i,op)` →
picker (or summary) → `renderOpExtras(i,op)`. Section: `op-chain-editor` → heading
`op-chain-heading` (+ confirming `Loader2`) → `headerHint` → `op-chain-error` → `op-chain-reorder-error`
→ `op-chain-ref-issues`(`op-chain-ref-issue-${c}`) → `<ol op-chain-list>` (+ `op-chain-empty`) →
`AddOpControl`(`op-add`/`op-add-menu`/`op-add-kind-${op}`) → `footer`.

## How the intake EXTRAS are injected (render slots — A1 omits all of them)

| Slot | Intake injects | Agent (A1) |
|------|----------------|------------|
| `headerHint` | `<p data-testid="op-chain-no-columns">` when no sampled columns | omit |
| `renderOpLead(i)` | `<OrgLine testid="op-org-${i}"/>` + `<JoinSuggest/>` (join/reconcile only) | omit (or a per-agent lead) |
| `renderOpExtras(i)` | `<MissingColumnWarn testid="op-missing-cols-${i}"/>` + `<SampleUploader/>` (when no cols sampled or first step) | omit |
| `footer` | `<DryRunPanel/>` | omit (or per-agent dry-run) |
| `onUploadHint(i)` | clicks the i-th SampleUploader (container-scoped opener map + cached registrar) | omit |
| per-op `CoreOp.columns` | `columnSuggestions(sampleCols, perOp, i)` | omit → uses `props.columns = agentSpecColumns(spec)` |

## A1 wiring recipe (per-agent `agent_spec.operations[]`)

1. Build `coreOps` from the agent spec via `agentOpAdapter.raiseOp(op)` → one or more `RaisedOp`
   rows. Map each: `verb: raised.verb`, `params: raised.intake.params`, `badge: op.kind`,
   `editable: raised.editable`, `summary: describeOp(op)` (read-only rows), `key: stable id`.
   Do NOT set `CoreOp.columns` — pass top-level `columns={agentSpecColumns(spec)}`.
2. `onPatch(i, params)` → `applyPickerEditToLowered(op, verb, params, ruleIndex)` then persist via
   the EXISTING `PATCH /v1/teams/{session}/agents/{id}/spec` (NO `/intake/*`, NO session sample upload).
3. `onAdd/onRemove/onMove` → mutate `spec.operations` + persist via the same spec PATCH.
4. Omit `renderOpLead/renderOpExtras/headerHint/footer/onUploadHint` (no intake sampling on the agent side).
5. A non-editable op (`canEditAsPicker===false`) → `editable:false` → core renders the read-only summary card.

## Test counts after Stage A0

- Contract (6 files): **127 passed / 0 failed** — `OpChainEditor.test.tsx`, `agentOpAdapter.test.ts`,
  `AgentSpecForm.test.tsx`, `AgentOpChainView.test.tsx`, `AgentOperationsList.test.tsx`,
  `agentOpAdapter.reconcile.test.ts`.
- Integration (transitive mount): **68 passed / 0 failed** — `IntakePanel.test.tsx`, `TeamCreation.test.tsx`.
- `npx tsc --noEmit` → exit 0.
- `wc -l`: OpChainEditor 20 · OpChainEditorCore 286 · IntakeOpChainContainer 375 (all ≤ 500).
- raw-palette grep on the 3 changed files → 0 matches.

## Context7 versions verified (W1)

- **react `19.2.6`** — render props are the current React 19 idiom (reactjs/react.dev → Children,
  "Passing information to render props": `renderRow={(id,index)=>…}` called as `renderRow(rowId,index)`);
  `ref`-as-prop, no `forwardRef`. NOT deprecated.
- **@tanstack/react-query `5.75.0`** — v5 unified object signature `useQuery({ queryKey, queryFn, staleTime })`;
  positional `useQuery(key, fn)` removed. The existing `useQuery(['archetypes'])` is already v5-correct and kept verbatim.

## teams-wizard-architecture.md §3 gate — ALL YES

1. Shared `OpChainEditorCore` + Container, not a per-step editor — **YES** (CoreOp fits `raiseOp().intake` so A1 reuses the core + `agentOpAdapter`, unforked).
2. Single durable store, no parallel `useState` — **YES** (intake working copy moved verbatim; no new field; `/intake/confirm` output→input unchanged).
3. Step chain holds / resume / HYDRATE — **YES** (`IntakePanel` still keys by `${sessionId}:${intakeVersion}`; 68 integration tests pass).
4. Friendly-first, consistent surface — **YES** (byte-identical friendly pickers; now the SHARED surface A1/A2 reuse).
5. Reuse endpoints + shared adapter — **YES** (no new endpoint; pickers/OpRowParts/opChainHelpers reused; CoreOp fits the adapter).
6. Structurally compared to canonical refs — **YES** (matched source testids/classNames/DOM order, PickerProps/IntakeTransform, agentOpAdapter RaisedOp/Verb).

## Autonomous decisions (recorded in SDD §Autonomous Decisions)

- OrgLine injected in `renderOpLead` (pre-picker) — preserves today's DOM order (target-API note said extras; byte-identical wins).
- Added `CoreOp.columns?` (per-op suggestions), `headerHint`, `onUploadHint` beyond the literal target API — all optional, omitted by A1, backward-compatible.
- Core imports `type IntakeTransform` (type-only, erased — no runtime `@/lib/api`).
- Transitive: pickers module loads `@/lib/api` because `JoinSuggest` is co-located there; the core does not DIRECTLY import api/JoinSuggest. Splitting JoinSuggest out is out of A0 scope.

## STOP — not committed (orchestrator commits after a security scan).
