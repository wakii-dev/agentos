# Coherence P3 — DONE (FE picker coverage — every common op friendly-editable, round-trip-safe)

> Stage P3 of teams/new coherence. Branch `harden/uc10-succeed`. FE-only. The deepEqual
> round-trip gate (`agentOpAdapter`) stays the FINAL AUTHORITY — an op that can't reproduce
> byte-identical STAYS read-only, never lossy. Reused `OpChainEditorCore` + the existing
> `FilterPicker`; no fork, no 3rd surface, no new endpoint. SDD: `docs/design/teams-wizard-coherence.html`
> (Stage P3 appended). **No commit** (orchestrator commits).

## 0. The ONE adapter, split for the LOC guardrail (NOT a fork)
`agentOpAdapter.ts` was 603 LOC (> 500 guardrail). Split into:
- **`agentOpAdapter.ts`** (375) — PUBLIC API + the canEdit GATES + the deepEqual round-trip (final authority) + `raiseOp` / `applyPickerEditToLowered` / `freshSpecOp` / `agentSpecColumns` / `roundTripCheck`. Re-exports `Verb` / `lowerVerbBack` / `raiseVerbParams` so every existing importer (container + tests) is unchanged.
- **`agentOpAdapterShapes.ts`** (NEW, 437) — the PURE verb↔run-time SHAPE mappers (`raiseX`/`lowerX` existing+new, `raiseVerbParams`/`lowerVerbBack`, `kindToVerb`/`transformRuleVerb`) + the cheap canEdit pre-filters. Leaf module (imports only `pickerShared` + types).
INV-2 honored: ONE public adapter, ONE round-trip gate; the split is internal implementation, not a 2nd edit surface.

## 1. New raise / lower / canEdit per op (byte-mirrors the BE)

| Verb | kind/rule | raise → picker shape | lower → run-time (canonical order) | canEdit (round-trip is final authority) |
|---|---|---|---|---|
| `filter` | transform rule `keep_rows`/`drop_rows` | `{mode, match, conditions[], predicate?}` (type→mode; `match` always surfaced) | `{type, conditions, match}` if conditions present, else raw `{type, predicate}` (P1 Depth-2, NO derived predicate) | keep_rows/drop_rows + non-empty object-only `conditions` + NO `predicate`; **match-less → read-only** (picker injects match); predicate-only → read-only |
| `merge` (concat) | op kind `merge` mode=concat | `{mode, expected_parts?, on_missing_part?, dedupe_key?, dedupe_strategy?}` (present fields only) | same order, present fields only (mirror `merge.py` + `params_merge` additionalProperties:false) | mode==='concat'; unknown sibling key → round-trip drops it → read-only. join → JoinPicker (unchanged) |
| `dedupe` | transform rule `dedupe` | `{key?, strategy?}` | `{type, key?, strategy?}` (present only) | `key` (if present) string[]; `strategy` ∈ keep_first/keep_last; bare `{type:dedupe}` editable; extra sibling/non-string key → read-only |
| `rename` | transform rule `rename` | `{map}` | `{type, map}` — map REBUILT from **string-valued** entries only (order-preserving) | map is an object; a non-string value is dropped on re-lower → round-trip catches → read-only |
| `cast` | transform rule `cast` | `{field, to_type, format?}` | `{type, field, to_type, format?}` | field/to_type are strings (empty allowed → fresh opens editable); extra sibling (on_error) or missing to_type → read-only |

`transformRuleVerb(rule)`: normalize→normalize, dedupe→dedupe, rename→rename, cast→cast, keep_rows/drop_rows→filter, else (derive/fill/unknown)→null (read-only). `kindToVerb` transform branch = `transformRuleVerb(rule) ?? 'filter'`.

**1:1 op→card preserved:** `canEditTransformOp` requires EXACTLY ONE editable rule. Multi-rule transforms (golden `[rename,cast,cast]`, synth clean `[drop_rows,dedupe]`) STAY read-only (consistent with pre-P3).

## 2. New pickers (`OpChainPickers3.tsx`, 323 LOC, `pickerShared.PickerProps`)
- **MergePicker** — expected_parts (number, empty→omit), on_missing_part (fail/warn/ignore), dedupe_key chips (choose-or-type), dedupe_strategy (none/keep_first/keep_last; shown only with a key). testids `op-merge-{expected,on-missing,dedupe-key,dedupe-key-add,dedupe-strategy}-{i}`.
- **DedupePicker** — key chips + strategy (keep_first/keep_last). testids `op-dedupe-{key,key-add,strategy}-{i}`.
- **RenamePicker** — per-row (old read-only + new input + remove) + add-row (old combobox + new + add) → avoids in-place key-edit map-collapse (mirrors GroupPicker add/remove). testids `op-rename-{old,new,remove,add-old,add-new,add-btn}-{i}`.
- **CastPicker** — field combobox + to_type (choose-or-type datalist for `decimal(18,2)`) + format. testids `op-cast-{field,to-type,format}-{i}`.
Wired into `OpChainEditorCore` switch (filter already wired). All semantic tokens, a11y labels/aria, i18n.

## 3. Container opens + freshSpecOp
- **`AGENT_EDITABLE_VERBS`** += `merge, dedupe, rename, cast, filter` (was normalize/derive/group/join/reconcile/pivot).
- **`VERB_EXPECTED_KIND`** += `dedupe→transform, rename→transform, cast→transform` (Record<Verb> TS-enforced; normalize/filter/merge already present).
- **`AGENT_ADD_OP_KINDS`** (opChainHelpers, NEW) = `ADD_OP_KINDS` + merge/dedupe/rename/cast — passed to the core via `addKinds` (agent-only; intake keeps `ADD_OP_KINDS` because `_build_transform_op` has no intake verb for these rule types).
- **`freshSpecOp`** now seeds every verb picker-editable (round-trips): merge `{mode:concat}`, dedupe `{rules:[{type:dedupe,key:[],strategy:keep_first}]}`, rename `{rules:[{type:rename,map:{}}]}`, cast `{rules:[{type:cast,field:'',to_type:''}]}`, **filter changed predicate→conditions** `{rules:[{type:drop_rows,conditions:[{column:'',op:contains,value:'',ci:true}],match:all}]}`. Seeds may be schema-incomplete until filled (refine-then-validate on save — same pattern as intake `makeOp`).
- `agentSpecColumns` also collects dedupe `key`, rename `map` keys/values, concat `dedupe_key` for column hints.

## 4. Round-trip test counts (exit gate #2)
- `agentOpAdapter.test.ts` → **94 tests** (was 66): +10 P3 identity fixtures (merge-concat full/bare/partial; dedupe key+strategy/bare; rename; cast no-format/with-format; filter drop-all/keep-any-multi) × (canEdit + byte-identical round-trip) + 3 real-edit canonical-order checks + 13 non-round-trippable read-only (match-less filter, empty/non-object conditions, both-conditions-and-predicate, dedupe non-string key/extra sibling/bad strategy, rename non-string value, cast missing to_type/extra sibling, concat unknown sibling, multi-rule). Existing C1–C23 corruption-guards intact; concat/dedupe locked tests updated to editable.
- `AgentOpChainContainer.test.tsx` → **10 tests** (was 8): concat index-7 now editable (+MergePicker mount), add-each-kind extended to merge/dedupe/rename/cast, +concat-merge edit boundary, +per-rule dedupe edit boundary (splice byte-exact).
- `AgentOperationsList.test.tsx` — concat-merge assertion updated to editable (it uses the shared `AgentOpChainContainer`).

## 5. Exit-gate evidence
1. **#1** `tsc --noEmit` → **0**.
2. **#2** `vitest agentOpAdapter.test.ts + AgentOpChainContainer.test.tsx` → **104 passed** (round-trip identity per new op + non-round-trippable read-only).
3. **#3** full UI suite → **74 files, 738 passed, 0 failed**.
4. **#4** i18n balance → **en 1844, vi 1844, 0 0** (+24 keys each, balanced).
5. **#5** raw-palette grep on changed files → **0** (PALETTE_CLEAN); `wc -l` changed: OpChainPickers3 323, OpChainEditorCore 291, AgentOpChainContainer 184, agentOpAdapter 375, agentOpAdapterShapes 437, opChainHelpers 325 — all **< 500**.
- **W1 Context7** (`/reactjs/react.dev`): controlled `<input value onChange>`, controlled `<select>`, `useId` (a11y), `useState` are current React 19 APIs — **no new dep, no deprecated pattern**.

## 6. teams-wizard-architecture §3 — verdict: YES (all 6)
1. **Shared core + Container (reuse adapter), no per-step editor?** YES — reused `OpChainEditorCore` + existing `FilterPicker`; new pickers plug into the SAME switch; the adapter is ONE (internal file split, no fork).
2. **DraftState the only durable store, flows forward?** YES — edits only `spec.operations[]` via `onOperationsChange` → parent persists PATCH /spec; the only `useState` is add-row drafts (UI affordance, like GroupPicker), not a durable duplicate.
3. **Step-by-step chain still holds?** YES — P3 is FE editability only; no reducer / stale / resume change.
4. **Friendly-first, technical in advanced?** YES — picker for every common op; predicate/raw stays the read-only escape-hatch.
5. **Reuse endpoints + shared adapter, no one-off?** YES — no new endpoint; raise/lower in the ONE adapter; pickers via `PickerProps`.
6. **Structurally compared to canonical refs?** YES — matches `agentOpAdapter` round-trip pattern + `OpChainPickers*` + `AgentOpChainContainer`.

architecture-conformance §3: no per-case symbol; all generic (merge/dedupe/rename/cast/filter are universal op shapes; use cases only in tests).

## 7. P4 note (next stage — lineage UI + friendly advanced)
- **Lineage:** P2 stamps `provenance.{intake_idx, entry_mode}` on chain ops; P4 renders "← từ Phân tích: [op gốc]" in Đề xuất/Đặc tả from provenance, and shows Tổ/vai trò in Phân tích (drop the fake `PERSONA_BY_OP` employee names). The op-chain editor (P3) is provenance-agnostic — P4 adds the lineage chrome around the SAME card.
- **Friendly advanced:** `OpParamsEditor` per-kind friendly; the advanced/raw disclosure should appear ONLY when an op genuinely can't be picker-edited (now a SMALLER set after P3 — predicate filters, multi-rule transforms, asymmetric join/reconcile, derive/fill rule types, fetch/report/detect/llm_generate). Verify the advanced surface shrinks accordingly.
- **No P3 carry-over debt:** round-trip gate is the editability source of truth; P4 must not weaken it to "show a picker" for a non-round-trippable op.

## Scope checklist
- [x] (1) filter (conditions) raise/lower + canEdit — reuse FilterPicker; predicate-only/match-less/non-object → read-only.
- [x] (2) merge-concat raise/lower + canEdit + MergePicker + core wire.
- [x] (3) dedupe/rename/cast raise/lower + canEdit + rule-pickers + core wire.
- [x] (4) AGENT_EDITABLE_VERBS + VERB_EXPECTED_KIND opened; freshSpecOp seeds all new kinds picker-editable; AGENT_ADD_OP_KINDS menu (agent-only).
- [x] (5) round-trip identity test per new op + non-round-trippable read-only; deepEqual gate unchanged (final authority).
- [x] tsc 0; targeted 104; full 738/0; i18n balanced; palette 0; files <500; W1 Context7; W2 SDD Stage P3.

## STOP — no commit (orchestrator commits P3).
