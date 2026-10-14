# Op-Chain Shared Editor — Stage A2 DONE

> Friendly-first agent edit surface + Đề xuất real param edits, BOTH through the ONE SHARED
> `AgentOpChainContainer` → `OpChainEditorCore` → `agentOpAdapter` (all reused UNCHANGED — no
> fork, no new endpoint, no parallel state). SDD: `docs/design/opchain-shared-editor.html`
> (§ Stage A2). NOT committed (orchestrator commits after a security scan).

## Files created / modified

| File | Status |
|------|--------|
| `services/ui/src/components/builder/AgentSpecAdvanced.tsx` | **NEW** (200 LOC) — the `agent-spec-advanced` disclosure: inputs · outputs · tools · iteration · RAW `OperationRowEditor` list (+ add-operation) · acceptance_criteria. Presentational: reads parent `spec`, writes via parent `patch(updater)` — **no own state** (the form's local `spec` stays SoT). |
| `services/ui/src/components/builder/AgentSpecForm.tsx` | **REWRITTEN** (391 → 235 LOC) — friendly-first. Switched mount `AgentOpChainView` → `AgentOpChainContainer` directly. Save + live/server (422) validation + saved-notice unchanged. |
| `services/ui/src/pages-next/teamCreation/AgentOperationsList.tsx` | **REWRITTEN** (198 → 127 LOC) — renders `AgentOpChainContainer` (real param edits, self-save) + fetch-source affordance + open-editor button. Dropped the description-only inline editor and the now-unused `operationLine` export. |
| `services/ui/src/__tests__/AgentSpecForm.test.tsx` | **UPDATED** (26 → 27 tests) — +friendly-first DOM-order test; `openAdvanced()` helper before interacting with the now-collapsed technical fields. |
| `services/ui/src/__tests__/AgentOperationsList.test.tsx` | **REWRITTEN** (5 tests) — container contract: a real reconcile param edit persists the re-lowered ops via `updateAgentSpec` + calls `onSaved`; summaries render; read-only-no-session + graceful degrade. |
| `services/ui/src/__tests__/TeamCreation.test.tsx` | **UPDATED** — propose-card ops assertions moved to the core contract (`op-row`/`op-summary` scoped `within(agent-operations-a1)`); +`within` import. |
| `AgentOpChainContainer` · `OpChainEditorCore` · `agentOpAdapter` · pickers · `IntakePanel` · `OpChainEditor` | **UNCHANGED** (the ONE shared surface untouched; intake contract 100% green). |

## AgentSpecForm — new section order (friendly-first)

1. **Identity** — name (`spec-name`) + mission (`spec-mission`). OUTSIDE advanced.
2. **Op-chain core** — `<AgentOpChainContainer spec disabled={inputDisabled} onOperationsChange={(ops)=>patch(s=>({...s, operations: ops}))}/>` → renders `data-testid="op-chain-editor"`. The PRIMARY friendly surface, right after Identity. OUTSIDE/ABOVE advanced.
3. **Advanced** — `<AgentSpecAdvanced spec disabled={inputDisabled} patch={patch}/>` → `<details data-testid="agent-spec-advanced">` with inputs / outputs / tools / iteration / raw operations / acceptance.
4. Live + server (422) validation hints, save error, saved notice, **Save** button — unchanged.

DOM-order proof: a vitest assertion checks `op-chain-editor` precedes `agent-spec-advanced` (`compareDocumentPosition & DOCUMENT_POSITION_FOLLOWING`) and that `input-name-0`/`output-name-0`/`operation-row-0` are `contains()`-ed by advanced. Static: `AgentOpChainContainer` mounts at L183, `AgentSpecAdvanced` at L191.

## How Đề xuất self-saves through the container (A2b)

```tsx
<AgentOpChainContainer
  spec={spec}
  readOnly={!sessionId}          // empty session → read-only summaries, no add/remove
  onOperationsChange={async (ops) => {
    setSaving(true); setError(null);
    try { await api.updateAgentSpec(sessionId, agentId, { ...spec, operations: ops }); onSaved?.(); }
    catch (e) { setError(formatApiError(e, intl)); }   // fail-loud (not the literal bare await)
    finally { setSaving(false); }
  }}
/>
```

- `onSaved` is the existing `reloadTeam` (mounted in `TeamCreation.tsx` ~L2410 with `onSaved={reloadTeam}`) — the RELOAD path.
- **No new endpoint** — the same `PATCH /v1/teams/{sid}/agents/{aid}/spec` (`api.updateAgentSpec`) AgentSpecForm uses.
- Read-only ops → friendly `describeOp` summaries (the core renders them). `fetch` ops keep the `FetchSourcePicker`/`ApiSourceConfig` source switch (rendered as a sibling — it is a data-source selector, not an op-chain param edit). `onOpenEditor` "open full editor" button kept. No operations → render nothing.

## New i18n keys (en + vi)

**NONE.** Stage A2 added zero i18n keys — all UI copy reuses existing keys (`agent_spec.section.*`, `agent_spec.opchain.advanced`, `agent_spec.opchain.no_formula`, `team_creation.operations.title`, `team_creation.operations.open_editor`, the core's `team_creation.intake.opChain.*`). `en.json` = `vi.json` = **1820 keys** (balanced; `missingVi []`, `missingEn []`).

## AgentOpChainView — now production-unused (A3 cleanup note)

AgentSpecForm was the last production importer of `AgentOpChainView`; it now mounts `AgentOpChainContainer` directly. `AgentOpChainView` is referenced ONLY by (a) its own file, (b) a header comment in `AgentOpChainContainer.tsx`, (c) its own test `AgentOpChainView.test.tsx`. **A3 may delete `AgentOpChainView.tsx` + `AgentOpChainView.test.tsx`** (kept green here; deleting is out of A2 scope).

## Test counts

- **Gate-2 contract set** (AgentSpecForm · AgentProfilePanel · AgentOperationsList · AgentOpChainContainer): **43 passed / 0 failed (4 files)**.
  - `AgentSpecForm.test.tsx` — **27** (26 + friendly-first DOM-order). Every behavioral assertion kept (editable vs read-only ops, save, 422 fail-closed, live validation, snapshot, sparse-spec reconcile).
  - `AgentProfilePanel.test.tsx` — **3** (unchanged-green; it mounts AgentSpecForm).
  - `AgentOperationsList.test.tsx` — **5** (rewritten to the container contract).
  - `AgentOpChainContainer.test.tsx` — **8** (unchanged-green, not weakened).
- **Full suite: 703 passed / 0 failed (75 files).** (`agentOpAdapter` · `agentOpAdapter.reconcile` · `OpChainEditor` · `AgentOpChainView` · `IntakePanel` · `TeamCreation` all green.)
- `npx tsc --noEmit` → exit 0.
- LOC (source): AgentSpecForm **235** · AgentSpecAdvanced **200** · AgentOperationsList **127** — each ≤ 500.
- raw-palette grep on changed source files → **0 matches**.

## Context7 versions verified (W1)

- **react-intl `7.1.0`** — `<FormattedMessage id defaultMessage values/>` + `useIntl().formatMessage({id, defaultMessage})` are the current, non-deprecated API (verified `/formatjs/formatjs` → react-intl `components.mdx` + `api.mdx`). Matches every call site; no deprecated `injectIntl`/HOC introduced.
- **react `19.2.6`** — native uncontrolled `<details>`/`<summary>` is the current disclosure idiom (no new prop; A0/A1 verified the React 19 component idioms). No new i18n keys → no message-shape change.

## teams-wizard-architecture.md §3 gate — ALL YES

1. **Shared core + Container, not a per-step editor?** YES — A2a (Đặc tả) and A2b (Đề xuất) both mount the SAME `AgentOpChainContainer` → `OpChainEditorCore`; `agentOpAdapter` unforked; no new editor.
2. **Single durable store, no parallel state?** YES — AgentSpecForm's local `spec` (→ DraftState on save) stays SoT; `AgentSpecAdvanced` writes via the parent's `patch`; Đề xuất is controlled by the `/propose` spec prop + reload — no sidecar copy.
3. **Step chain holds (output→input, resume/HYDRATE)?** YES — edits flow up → persist via the existing `PATCH /spec` → reload; full suite incl. TeamCreation integration green (propose card traced E2E).
4. **Friendly-first, consistent across Phân tích / Đề xuất / Đặc tả?** YES — all three use the ONE shared core; Đặc tả leads with identity + the friendly op-chain, all technical fields behind `agent-spec-advanced`; Đề xuất now edits params for real (no longer description-only).
5. **Reuse endpoints + shared adapter?** YES — no new endpoint, no `/intake/*`; persist via the existing `updateAgentSpec`; shared adapter + core reused unchanged.
6. **Structurally compared to canonical refs?** YES — matched `AgentOpChainContainerProps`, `OpChainEditorCore` testids/DOM order, the AgentSpecForm canonical surface; traced a reconcile `left` edit E2E (Đề xuất) → re-lowered `left_ref` → `updateAgentSpec`.

## STOP — not committed (orchestrator commits after a security scan).
