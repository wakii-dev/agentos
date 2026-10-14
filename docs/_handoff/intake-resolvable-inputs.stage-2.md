# Stage 2 — Frontend: surface + resolve the degraded draft (DONE)

> Spec: `docs/specs/intake-resolvable-inputs.html` (Phase 2 / T-4..T-6).
> Branch: `feat/khoipd-intake-resolvable-inputs` (Stage 1 backend DONE — see `.stage-1.md`).
> Scope: **frontend only** — surface the Stage-1 `unresolved[]` in a "Cần bạn xác nhận" panel,
> resolve each gap through the SHARED edit surface (INV-2), and BLOCK activation while any gap
> remains (R-5). No backend change; reuses the existing `POST /intake/confirm` for write-back.

---

## 0. What this stage adds (over the Stage-1 backend)

`build_from_mapped` degrades a resolvable gap to a DRAFT + a FLAT `unresolved[]` instead of
dead-ending. Stage 2 makes that visible + fixable in the wizard, and turns the finance-safety
wall from "build refuses" into "activate refuses (with an in-UI fix in between)":

- **T-4** `DraftState.unresolved[]` + `resolutions{}` — the SINGLE SoT (INV-1) for the block.
- **T-5** `union` merge is now picker-editable in the ONE shared `OpChainEditorCore` (INV-2),
  round-trip-safe per the `agentOpAdapter` deepEqual gate.
- **T-6** the "Cần bạn xác nhận" panel + the R-5 activation block, wired to the SoT.

---

## 1. T-4 — reducer state / actions (`draftReducer.ts`)

Already present from the prior attempt; **verified + newly tested** this stage.

- `DraftState.unresolved: Unresolved[]` — the SoT the activation block reads (INV-1); replaced
  wholesale by `SET_UNRESOLVED` (shrinks toward `[]` as gaps resolve). NO sidecar `useState`.
- `DraftState.resolutions: Record<number, Resolution>` — durable audit of picks, keyed by
  `transform_index`. `Resolution` is a discriminated union on `field`:
  `{field:'from_ref', from_ref}` | `{field:'union_columns', union_columns[], as?}`.
- Actions: `SET_UNRESOLVED{unresolved}` (replace list) · `SET_RESOLUTION{transformIndex, resolution}`
  (record ONE pick; does NOT touch `unresolved` — the container shrinks that after rebuild).
- `HYDRATE` restores `unresolved` + `resolutions` (payload optional → falls back to state).
- **NEW pure predicate** `activateBlockedByUnresolved(unresolved) => length > 0` — the R-5 SoT
  the activate button + its test both read (mirrors `evaluatePublishGate`'s pure-helper pattern).

---

## 2. T-5 — union editable in the shared core (`agentOpAdapter*` + core + pickers)

- `Verb` gained `'union'`; `kindToVerb` maps `merge` mode==='union' → `'union'` (else join/concat).
- `raiseUnion` / `lowerUnion` (in `agentOpAdapterShapes.ts`): the UnionPicker shape
  `{mode:'union', union_columns[], as?}`. `as` is **present-only** (empty ⇒ dropped) — matches
  the extractor/BE convention (empty `as` ⇒ "reuse union_columns[0]" at run time).
- `canEditUnion` (final authority = deepEqual round-trip): a **bare draft**
  `{mode:'union', union_columns:[]}` round-trips (so the user can FILL it), while a union with
  any EXTRA sibling (`key_normalize`/`dedupe_key`) FAILS the round-trip → read-only (honest;
  advanced editor handles it).
- `OpChainEditorCore` renders `<UnionPicker>` for `verb==='union'`; `IntakeOpChainContainer`
  maps `merge` mode==='union' → the `union` editor kind.
- **`UnionPicker`** (`OpChainPickers3.tsx`): one key column per source (`union_columns`, aligned
  to input order) + optional output name; columns from samples with FREE-TEXT fallback
  (`ColumnCombobox`, so an absent sample — OQ-3 — never blocks the resolve).
- **AgentOpChainContainer** (per-agent Đặc tả lane): added `union` to `VERB_EXPECTED_KIND`
  (→ 'merge', fixes the `Record<Verb,string>` exhaustiveness type error the `Verb` widening
  introduced) AND to `AGENT_EDITABLE_VERBS` (so a union op in an agent spec is editable too —
  the shared adapter serves BOTH lanes, INV-2).
- **i18n gap closed** (T-5 leftover): `team_creation.intake.union.{help,sourceKey,as,asPlaceholder}`
  were `defaultMessage`-only; now in BOTH `en.json` + `vi.json` (balanced 2025==2025).

**Round-trip note:** `edit → lower → raise === original` holds for every clean union (bare or
filled, incl. `as`); the deepEqual gate is order-insensitive (key-set + value equality) so key
order never affects editability. Extra sibling ⇒ read-only (no silent lossy save — the !248 guard).

---

## 3. T-6 — "Cần bạn xác nhận" panel + activation block

### New component `teamCreation/UnresolvedPanel.tsx` (presentational, controlled)
Renders `DraftState.unresolved` (the prop, never its own copy — INV-1). Per entry (co-located by
`step_id`):
- **`source_choice`** → a labelled `<select>` of `options` (source DISPLAY-names); a11y =
  visible `<label htmlFor>` **and** `aria-label`. Current value read from `intake.transforms[i].from_ref`.
  Change → `onResolveSource(u, chosenDisplayName)`.
- **`op_param`** (union) → the ONE shared **`OpChainEditorCore`** mounted (`readOnly` chrome, so
  no add/move/remove — the UnionPicker stays interactive) on that single union step, co-located.
  Patch → `onResolveUnion(u, params)`. **NOT** `IntakeOpChainContainer` (its `commitOps` would send
  an intake with only that one transform → drop the rest); the core is presentational so the host
  writes back the FULL intake. Still the shared core (INV-2 satisfied), not a fork.
- **unknown kind** → fail-safe generic "cần xử lý" note (never silently passes the gate).
- Empty list ⇒ renders `null`.

### Host wiring (`IntakePanel.tsx`) — the SoT feed + write-back
- New props: `unresolved`, `onUnresolvedChange`, `onResolutionRecorded`.
- Every intake response pushes the current gap list to the SoT via `onUnresolvedChange`:
  `runIntake` (fresh extract → `[]`, build not run yet), `restoreOrRun` (persisted
  `spec.unresolved` on re-open), `handleConfirm` ("Dựng đội"), `handleEditorConfirmed` (a picker
  rebuild — the callback widened to `(built, issues, definition, unresolved)`), `changeSourceKind`.
- `resolveGap(u, resolution)` — the write-back: clones `rawIntake.transforms[i]`, sets
  `from_ref` (source_choice) or `params.union_columns`/`as` (union), re-POSTs the WHOLE mutated
  intake via the existing `POST /intake/confirm` (`build_from_mapped` rebuilds from
  `intake.transforms[].from_ref` + `.params` and returns a SMALLER `unresolved`), then
  `onUnresolvedChange(res.unresolved)` (SET_UNRESOLVED) + `onResolutionRecorded` (SET_RESOLUTION).
  A dedicated `resolving` flag drives the panel spinner + disables the source select (no extra
  SoT copy). Renders `<UnresolvedPanel>` above the full op-chain editor.

### Activation block (`TeamCreation.tsx`, R-5)
- `unresolvedBlocksActivate = activateBlockedByUnresolved(unresolved)`; added to the activate
  button `disabled`/`aria-disabled` (alongside publish + contract gates — ALL three must pass)
  and a defensive guard in `requestActivate`.
- A clear reason block (`data-testid="activate-unresolved-blocked"`, count + "ở Cổng vào").
- **Resume-fold**: the team-detail resume payload does NOT carry the gaps (they live on the
  intake spec), so the resume effect fires a best-effort `GET /intake` → `SET_UNRESOLVED`. This
  keeps activation blocked when a degraded draft is resumed straight to Activate (where the
  IntakePanel — which mounts only in `recruit` — is not present).

### `api.ts` types (present from prior attempt; verified)
`Unresolved` (FLAT: `{step_id, transform_index, kind, label, field, options}`) threaded onto
`IntakeResponse` / `IntakeConfirmResponse` / `IntakeSpecRestore` / `IntakeDryRunResult` — all `?`,
typed, no `(api as any)`.

---

## 4. Boundary shapes verified (§5.3)

| Producer → Consumer | Field(s) | Verdict |
|---|---|---|
| BE `unresolved` FLAT dict → FE `Unresolved` | step_id str · transform_index int · kind enum · label str(vi) · field enum · options str[] | OK (matches Stage-1 §6 field-for-field) |
| container `onConfirmed` → IntakePanel host | widened `(built, issues, definition, unresolved)` | OK (host takes 4; `OpChainEditor.test.tsx` updated to 4-arg) |
| IntakePanel → TeamCreation | `onUnresolvedChange(Unresolved[])` / `onResolutionRecorded(idx, Resolution)` | OK (dispatch SET_UNRESOLVED / SET_RESOLUTION) |
| resolve write-back → BE build | source_choice ⇒ `transforms[i].from_ref` (DISPLAY-name); union ⇒ `transforms[i].params.union_columns`(+`as`) | OK (traced E2E: pick → mutate rawIntake → POST /confirm → shrunk unresolved → SoT → panel/gate shrink) |
| reducer `Verb` widen → `Record<Verb,string>` | `union` key required | OK (added to AgentOpChainContainer maps; tsc clean on all changed files) |

---

## 5. Verification results

- **vitest (full):** `123 files, 1373 tests — ALL PASS`. New tests:
  - `agentOpAdapter.union.test.ts` (5) — bare-draft editable, identity round-trip incl. `as`,
    fill lowers to BE shape, empty-`as` dropped, extra-sibling read-only.
  - `draftReducer.test.ts` (+5) — SET_UNRESOLVED replace/shrink, SET_RESOLUTION records w/o
    touching unresolved, `activateBlockedByUnresolved` ⟺ non-empty, HYDRATE restore, full
    resolve-loop → `[]` → activate unblocked.
  - `UnresolvedPanel.test.tsx` (4) — empty ⇒ null, source `<select>` + options + a11y name,
    op_param mounts the shared core (`op-union-0`), select change → `onResolveSource(u, name)`,
    union type → `onResolveUnion(u, params{mode:'union',…})`.
  - Fixed pre-existing `OpChainEditor.test.tsx` for the widened 4-arg `onConfirmed`.
- **eslint --quiet** on all changed/new FE files: **CLEAN** (semantic tokens only, router nav,
  typed api, a11y — frontend.md P0/P1 pass).
- **tsc --noEmit:** clean on ALL intake-resolvable-inputs files. 6 residual errors are
  **pre-existing** in UNTOUCHED test files (`api.test.ts` WorkflowSchedule.cron, `BuilderToolbar`,
  `useCatalogHooks`) → logged **TD-0021** (vitest uses esbuild → tests unaffected).

---

## 6. INV-2 caveats + autonomous decisions

- **Asymmetric join (`left_on`/`right_on`) stays READ-ONLY.** It has no round-trip-safe picker
  field (the JoinPicker's symmetric `on` can't represent it) AND the Stage-1 `unresolved` contract
  never emits an asymmetric-join gap (`field` is only `from_ref`|`union_columns`). So "editable IF
  clean, else read-only + note" resolves to read-only by design — the advanced editor handles it
  (consistent with `canEditJoin`/`canEditReconcile` for asymmetric keys). Not on the resolve path.
- **op_param mounts `OpChainEditorCore`, not `IntakeOpChainContainer`.** The container's
  `commitOps` sends `{intake:{…, transforms: itsLocalOps}}`; a single-op instance would DROP the
  other transforms. The presentational core lets the host write back the FULL intake. Still the
  shared core (INV-2), not a fork.
- **Two surfaces show the union** (the focused panel mount + the full op-chain editor below). Both
  are the SAME shared core writing the SAME `rawIntake` + re-POSTing → one SoT, consistent. The
  panel gives a co-located focused affordance; the full editor stays for advanced editing.
- **`resolutions` is a FE audit only** (Stage-1 persists `unresolved`, not `resolutions`). On
  resume it hydrates `[]`/`{}` if absent; the gate reads `unresolved` (restored via GET /intake),
  so a resumed degraded draft stays blocked regardless. Editing the union via the MAIN editor
  shrinks `unresolved` (via `handleEditorConfirmed`) without recording a Resolution — acceptable
  (audit is best-effort; the gate is `unresolved`).
- **P3 edge:** the panel's union editor is not disabled while a resolve is in flight (only the
  source `<select>` is). The BE rebuild is authoritative (returns the true `unresolved`); rapid
  double-edit at worst causes one extra rebuild. Not fixed (P3).

---

## 7. Files (Stage-2)

**NEW:** `services/ui/src/pages-next/teamCreation/UnresolvedPanel.tsx` ·
`services/ui/src/__tests__/UnresolvedPanel.test.tsx` ·
`services/ui/src/__tests__/agentOpAdapter.union.test.ts`

**MODIFIED (this stage):** `pages-next/teamCreation/IntakePanel.tsx` (+SoT feed, resolveGap,
panel mount) · `pages-next/TeamCreation.tsx` (destructure `unresolved`, IntakePanel props,
resume-fold, activate block) · `components/builder/AgentOpChainContainer.tsx` (`union` in the two
verb maps) · `i18n/en.json`+`vi.json` (union + unresolved + activate keys) ·
`__tests__/OpChainEditor.test.tsx` (4-arg onConfirmed) · `__tests__/draftReducer.test.ts` (+5) ·
`docs/techdebt/TECHDEBT.md` (TD-0021).

**MODIFIED (prior attempt, verified this stage):** `lib/api.ts` (`Unresolved` type) ·
`draftReducer.ts` (unresolved/resolutions/actions/HYDRATE — + `activateBlockedByUnresolved` added
this stage) · `agentOpAdapter.ts` · `agentOpAdapterShapes.ts` · `OpChainEditorCore.tsx` ·
`OpChainPickers3.tsx` (UnionPicker) · `IntakeOpChainContainer.tsx` · `OpRowParts.tsx` ·
`opChainHelpers.ts`.

## 8. Not committed / pushed (per task). Next: Stage 3 (E2E on local kind — re-drive
`ts_c2fb248f8803`: draft appears → resolve 4 sources + union in UI → build ok → activate unblocks)
+ senior review + secret scan (spec T-7/T-8).
